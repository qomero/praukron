"""Attribute a capture's changed lines to symbols (SPEC §2.9, ADR-092).

For each changed Python file, the old text (at the capture's base) and the new
text (at its head, or in the working tree) are parsed with the standard
library's `ast` and compared line by line. A function, async function, class
or method whose source range intersects a changed line is a changed symbol:
present only in the new text it `creates`, only in the old text it `deletes`,
in both it `modifies`. Its name is the qualified name inside the file
(`Class.method`, nested names joined with `.`), taken from the parsed source,
so a recorded name always exists at the revision it is recorded against.

TypeScript, TSX, JavaScript, Rust, Go, C and C++ files are read the same
way when the optional graph library is present (`outline_extractor`): the
library outlines each side with its tree-sitter grammars, and its functions,
methods, classes, structs, interfaces, traits, type aliases and enums take the
place of the `ast` definitions. Without the library those files have no
extractor, as before.

Source text is untrusted data: it is parsed, never imported, compiled or run.
Nothing here writes; `scope.plan` turns the result into records. Any failure
leaves the file without symbols and says why, so capture never blocks a write.
"""

from __future__ import annotations

import ast
import bisect
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# A file larger than this on either side it is needed is not read or parsed.
MAX_FILE_BYTES = 512 * 1024
# A capture with more changed Python files than this extracts no symbols.
MAX_FILES = 200
# A capture reads at most this much Python source for symbols, both sides of
# every file counted; files are taken in path order until the next would pass it.
MAX_CAPTURE_BYTES = 4 * 1024 * 1024
# A capture writes at most this many symbol records, a file's symbols all or none.
MAX_RECORDS = 200
SUFFIXES = (".py", ".pyi")
# Read through the graph library's outline when it is present.
OUTLINED_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".rs", ".go",
                     ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".hxx")
PYTHON_SOURCE = "Python ast"
OUTLINE_SOURCE = "graph library outline"
# The outline's kinds that are recorded, as reference kinds; the rest
# (namespaces and modules, macros, constants, variables) are not. A struct, a
# C union or an enum is recorded as a type, a trait as an interface.
OUTLINE_KINDS = {"function": "function", "method": "method", "class": "class", "interface": "interface",
                 "type": "type", "enum": "type", "struct": "type", "trait": "interface"}
NO_EXTRACTOR = "no deterministic symbol extractor for this file type"
# The nodes that can hold a statement, and so a definition.
_BLOCKS = (ast.stmt, ast.excepthandler, *((ast.match_case,) if hasattr(ast, "match_case") else ()))


@dataclass(frozen=True)
class Symbol:
    """One symbol in one text: qualified name, kind and 1-based line range."""

    name: str
    kind: str
    start: int
    end: int


@dataclass(frozen=True)
class Changed:
    """One changed symbol of a file: its relation and the range on its side."""

    name: str
    kind: str
    relation: str
    start: int
    end: int
    # True when the name was read from the base text (a deleted symbol).
    from_base: bool = False
    # What read the definitions, for the record's evidence.
    source: str = PYTHON_SOURCE


class Unresolved(Exception):
    """Why a file's symbols could not be resolved."""


def is_python(path: str) -> bool:
    return path.endswith(SUFFIXES)


def is_outlined(path: str) -> bool:
    """A TypeScript, TSX, JavaScript, Rust, Go, C or C++ file, read through the graph library's outline."""
    return path.endswith(OUTLINED_SUFFIXES)


def extract(source: bytes) -> dict[str, Symbol]:
    """Every function, class and method in `source`, by qualified name.

    A name defined twice in one scope (a property setter, a definition in each
    branch of an `if`) is one symbol whose range spans every definition, so a
    change to either is a change to it. Raises Unresolved when the text does
    not parse.
    """
    try:
        tree = ast.parse(source, type_comments=False)
    except SyntaxError as error:
        raise Unresolved(f"does not parse: {error.msg} at line {error.lineno}") from error
    except (ValueError, RecursionError, MemoryError) as error:
        raise Unresolved(f"does not parse: {type(error).__name__}") from error
    found: dict[str, Symbol] = {}

    def visit(node: ast.AST, prefix: str, in_class: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                kind = "class" if isinstance(child, ast.ClassDef) else ("method" if in_class else "function")
                start = min([child.lineno, *(d.lineno for d in child.decorator_list)])
                end = child.end_lineno or child.lineno
                known = found.get(name)
                if known is not None:
                    start, end = min(start, known.start), max(end, known.end)
                    kind = known.kind
                found[name] = Symbol(name, kind, start, end)
                visit(child, name + ".", isinstance(child, ast.ClassDef))
            elif isinstance(child, _BLOCKS):
                # Definitions inside `if`, `try`, `with` and the like keep the enclosing scope.
                # A definition is always a statement, so expressions are never walked.
                visit(child, prefix, in_class)

    try:
        visit(tree, "", False)
    except RecursionError as error:
        raise Unresolved("does not parse: nesting too deep") from error
    return found


def _merge(found: dict[str, Symbol], name: str, kind: str, start: int, end: int) -> None:
    """Add a definition; a name defined again widens the first one's range and keeps its kind."""
    known = found.get(name)
    if known is not None:
        start, end, kind = min(start, known.start), max(end, known.end), known.kind
    found[name] = Symbol(name, kind, start, end)


def outline_extractor(outline: Callable[[str, bytes], dict], path: str) -> Callable[[bytes], dict[str, Symbol]]:
    """An extractor for one TypeScript, TSX, JavaScript, Rust, Go, C or C++ file, over the library's outline.

    `outline(path, source)` is the library's (`engine.Library.outline`). Its
    functions, methods, classes, structs, interfaces, traits, type aliases and
    enums are kept by qualified name; a struct or an enum is recorded as a
    type, a trait as an interface. A name defined more than once (an overload
    and its implementation, a Rust method of the same name in two `impl`
    blocks of one type, C++ overloads, or a C++ method declared in its class
    and defined outside it) is one symbol whose range spans every definition,
    as in Python. Raises Unresolved when the library fails,
    the grammar meets a syntax error, the library bounded its reading, or the
    outline is malformed.
    """

    def extract_outlined(source: bytes) -> dict[str, Symbol]:
        try:
            result = outline(path, source)
        except Exception as error:
            raise Unresolved(f"the graph library could not outline it: {error}") from error
        if result.get("has_errors"):
            raise Unresolved("does not parse: the grammar found a syntax error")
        if result.get("limited"):
            raise Unresolved("the graph library bounded its reading, so a definition may be missing")
        items = result.get("symbols")
        if not isinstance(items, list):
            raise Unresolved("the graph library returned a malformed outline")
        found: dict[str, Symbol] = {}
        for item in items:
            if not isinstance(item, dict):
                raise Unresolved("the graph library returned a malformed outline")
            kind = OUTLINE_KINDS.get(item.get("kind"))
            if kind is None:
                continue
            name, start, end = item.get("qname"), item.get("start_line"), item.get("end_line")
            if not (isinstance(name, str) and name and not name.isspace()
                    and isinstance(start, int) and isinstance(end, int) and 1 <= start <= end):
                raise Unresolved("the graph library returned a malformed outline")
            _merge(found, name, kind, start, end)
        return found

    return extract_outlined


Ranges = list  # sorted, non-overlapping (start, end) line ranges, 1-based and inclusive

_HUNK = re.compile(rb"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_ESCAPES = {ord("a"): 7, ord("b"): 8, ord("t"): 9, ord("n"): 10, ord("v"): 11, ord("f"): 12, ord("r"): 13,
            ord('"'): 34, ord("\\"): 92}


def _unquote(raw: bytes) -> bytes:
    """A path as Git prints it in a patch header, C-style quoted or not."""
    if not (raw.startswith(b'"') and raw.endswith(b'"') and len(raw) >= 2):
        return raw
    body, out, i = raw[1:-1], bytearray(), 0
    while i < len(body):
        byte = body[i]
        if byte == 92 and i + 1 < len(body):
            nxt = body[i + 1]
            if 48 <= nxt <= 55:
                out.append(int(body[i + 1:i + 4], 8))
                i += 4
                continue
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
            continue
        out.append(byte)
        i += 1
    return bytes(out)


def hunks(patch: bytes) -> dict[str, tuple[Ranges, Ranges]]:
    """The changed line ranges of each file in a `git diff -U0` patch, by new path.

    Each hunk header gives the old side's range and the new side's; a side
    with a count of zero changed no line there. Hunk bodies are skipped by
    their counts, so a changed line that looks like a header is never read as
    one. Paths are relative to the diff's root, `b/` prefix removed.
    """
    found: dict[str, tuple[Ranges, Ranges]] = {}
    current: tuple[Ranges, Ranges] | None = None
    remaining = 0
    for line in patch.split(b"\n"):
        if remaining:
            if not line.startswith(b"\\"):
                remaining -= 1
            continue
        if line.startswith(b"+++ "):
            target = _unquote(line[4:])
            current = None
            if target.startswith(b"b/"):
                current = found.setdefault(target[2:].decode("utf-8", "replace"), ([], []))
            continue
        match = _HUNK.match(line)
        if match and current is not None:
            a, b, c, d = (int(g) if g is not None else 1 for g in match.groups())
            if b:
                current[0].append((a, a + b - 1))
            if d:
                current[1].append((c, c + d - 1))
            remaining = b + d
    return found


def _touches(symbol: Symbol, ranges: Ranges) -> bool:
    """Whether a range overlaps the symbol's lines, by bisection.

    Git's ranges for one side are sorted and do not overlap, so their ends
    rise with their starts: the last range starting at or before the
    symbol's end is the only one that can reach back into it.
    """
    i = bisect.bisect_right(ranges, (symbol.end, float("inf")))
    return i > 0 and ranges[i - 1][1] >= symbol.start


def changed(old: bytes | None, new: bytes | None, old_ranges: Ranges = (), new_ranges: Ranges = (), *,
            extractor: Callable[[bytes], dict[str, Symbol]] = extract,
            source: str = PYTHON_SOURCE) -> list[Changed]:
    """The symbols a change from `old` to `new` touches; None means the side is absent.

    `extractor` reads each side's definitions (Python's `extract` unless
    given), and `source` names it in each result.

    `old_ranges` and `new_ranges` are the changed lines on each side, as Git
    reports them. A symbol only in the new text is created and one only in the
    old text deleted whatever the ranges; one in both is modified when a
    changed line on either side falls in its range. Raises Unresolved when a
    side that is needed does not parse.
    """
    try:
        before = extractor(old) if old is not None else {}
    except Unresolved as error:
        raise Unresolved(f"{error} at the base revision") from error
    try:
        after = extractor(new) if new is not None else {}
    except Unresolved as error:
        raise Unresolved(f"{error} at the head") from error
    old_lines, new_lines = sorted(old_ranges), sorted(new_ranges)
    result: list[Changed] = []
    for name, symbol in after.items():
        if name not in before:
            result.append(Changed(name, symbol.kind, "creates", symbol.start, symbol.end, source=source))
        elif _touches(symbol, new_lines) or _touches(before[name], old_lines):
            result.append(Changed(name, symbol.kind, "modifies", symbol.start, symbol.end, source=source))
    for name, symbol in before.items():
        if name not in after:
            result.append(Changed(name, symbol.kind, "deletes", symbol.start, symbol.end, from_base=True,
                                  source=source))
    return sorted(result, key=lambda c: (c.from_base, c.start, c.name))


def blob_sizes(git, root: Path, specs: list[str]) -> dict[str, int | None]:
    """Each `rev:path` blob's size, or None when it is absent or not a file; one Git call."""
    if not specs:
        return {}
    request = b"".join(s.encode("utf-8") + b"\n" for s in specs)
    out: dict[str, int | None] = {}
    checked = git(root, "cat-file", "--batch-check=%(objecttype) %(objectsize)", stdin=request).split(b"\n")
    for spec, line in zip(specs, checked):
        parts = line.split()
        out[spec] = int(parts[1]) if len(parts) == 2 and parts[0] == b"blob" else None
    return out


def read_blobs(git, root: Path, specs: list[str]) -> dict[str, bytes | None]:
    """Each `rev:path` blob's bytes, or None when absent; one Git call whatever their number."""
    out: dict[str, bytes | None] = {}
    if not specs:
        return out
    data = git(root, "cat-file", "--batch", stdin=b"".join(s.encode("utf-8") + b"\n" for s in specs))
    at = 0
    for spec in specs:
        end = data.index(b"\n", at)
        header = data[at:end].split()
        at = end + 1
        if len(header) != 3:
            out[spec] = None
            continue
        size = int(header[2])
        out[spec] = data[at:at + size]
        at += size + 1
    return out


def file_size(path: Path) -> int | None:
    """A working-tree file's size, or None when it is absent or not a regular file."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        return path.stat().st_size
    except OSError:
        return None


def read_file(path: Path) -> bytes | None:
    """A working-tree file's bytes, or None when it cannot be read."""
    try:
        return path.read_bytes()
    except OSError:
        return None
