"""The built-in last fallback search beneath the code graph.

`praukron engine search` depends on nothing outside Praukron. It answers from
the first step that is available, in this order:

1. `index`: ranked full-text search with BM25 through the standard library's
   `sqlite3` and its FTS5, over the symbols the engine index already holds
   (its `symbols_fts` table). Each result carries its path, lines and kind, and
   the answer says when and at which commit the index was built. A result
   whose file changed after that is marked as older than the file.
2. `ripgrep`, where the machine has `rg`.
3. `scan`: a plain scan of the files in Python.

A step that cannot answer (no FTS5 in this Python's SQLite, no index, an index
this Praukron cannot read) is named with its reason, and the next one answers.
Exact strings (`--exact`) and patterns (`--regex`) are never answered from the
index: they go to ripgrep, else to the scan, which read the files as they are
now. By default both skip hidden files and files Git ignores; `--hidden` and
`--no-ignore` include them.

The index is opened read only and never refreshed or written here. Its build
commit is not in the store itself: `praukron engine index` records it beside
the store in `build.json`, with the store's own build time, and a search
trusts that commit only while the two times agree.

Standard library only.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

INDEX = "index"
RIPGREP = "ripgrep"
SCAN = "scan"
STEP_NAMES = {
    INDEX: "engine index (SQLite FTS5, BM25)",
    RIPGREP: "ripgrep",
    SCAN: "Python scan of the files",
}
RANKED, EXACT, PATTERN = "ranked", "exact", "pattern"
BUILD_FILE = "build.json"
DEFAULT_LIMIT = 20
_MAX_TEXT = 240
_BINARY_PROBE = 8192
_GIT_TIMEOUT = 20


class SearchError(Exception):
    """A query that cannot be searched, such as an invalid pattern."""


@dataclass
class Answer:
    query: str
    mode: str
    source: str = ""
    unavailable: List[Dict[str, str]] = field(default_factory=list)
    skipped: List[Dict[str, str]] = field(default_factory=list)
    index: Optional[Dict[str, Any]] = None
    results: List[Dict[str, Any]] = field(default_factory=list)
    total: int = 0

    def as_dict(self) -> Dict[str, Any]:
        document: Dict[str, Any] = {
            "query": self.query,
            "mode": self.mode,
            "source": self.source,
            "sourceName": STEP_NAMES.get(self.source, self.source),
            "skipped": self.skipped,
            "unavailable": self.unavailable,
        }
        if self.index is not None:
            document["index"] = self.index
        document["results"] = self.results
        document["total"] = self.total
        return document


# Availability ----------------------------------------------------------------


def fts5_missing() -> Optional[str]:
    """Why this Python's SQLite cannot run FTS5, or None when it can."""
    try:
        conn = sqlite3.connect(":memory:")
    except sqlite3.Error as error:  # pragma: no cover - sqlite3 always opens memory
        return f"SQLite cannot open: {error}"
    try:
        conn.execute("CREATE VIRTUAL TABLE probe USING fts5(text)")
    except sqlite3.Error as error:
        return f"this Python's SQLite {sqlite3.sqlite_version} has no FTS5 ({error})"
    finally:
        conn.close()
    return None


def ripgrep() -> Optional[List[str]]:
    """The command that runs ripgrep here, or None where the machine has none."""
    found = shutil.which("rg")
    return [found] if found else None


def _git() -> Optional[str]:
    return shutil.which("git")


# The index -------------------------------------------------------------------


def _connect(path: Path) -> sqlite3.Connection:
    """Read only. A store in WAL mode without its `-shm` file, or in a
    directory this user cannot write, opens as immutable instead."""
    uri = path.resolve().as_uri()
    failure: Optional[sqlite3.Error] = None
    for mode in ("mode=ro", "immutable=1"):
        conn = None
        try:
            conn = sqlite3.connect(f"{uri}?{mode}", uri=True)
            conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            return conn
        except sqlite3.Error as error:
            failure = error
            if conn is not None:
                conn.close()
    raise sqlite3.DatabaseError(f"cannot read it: {failure}")


def _same(a: object, b: Path) -> bool:
    try:
        return Path(str(a)).resolve() == b.resolve()
    except OSError:
        return False


def _relative(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def _iso(seconds: Optional[int]) -> Optional[str]:
    if not seconds:
        return None
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _repos(conn: sqlite3.Connection, root: Path) -> List[Tuple[int, str, int]]:
    rows = conn.execute("SELECT id, root, indexed_at FROM repos ORDER BY id").fetchall()
    own = [r for r in rows if _same(r[1], root)]
    # An index written on another machine names another root; with one
    # repository in it, that repository is this one.
    return own or rows


def read_build(db: Path) -> Dict[str, Any]:
    try:
        data = json.loads((db.parent / BUILD_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _index_state(db: Path, root: Path, built: int) -> Dict[str, Any]:
    record = read_build(db)
    commit = record.get("commit") if record.get("indexedAt") == built else None
    return {
        "path": _relative(root, db),
        "builtAt": _iso(built),
        "commit": commit if isinstance(commit, str) and commit else None,
    }


def _words(query: str) -> List[str]:
    return [w for w in query.split() if w]


def _fts_query(words: Sequence[str]) -> str:
    return " OR ".join('"' + w.replace('"', '""') + '"' for w in words)


def search_index(db: Path, root: Path, query: str, limit: int) -> Tuple[Dict[str, Any], List[Dict[str, Any]], int]:
    """Symbols ranked by BM25. Raises `Unavailable` when the step cannot answer."""
    if not db.is_file():
        raise Unavailable(f"no index at {_relative(root, db)}; `praukron engine index` builds one")
    try:
        conn = _connect(db)
    except sqlite3.Error as error:
        raise Unavailable(f"{_relative(root, db)}: {error}") from error
    try:
        try:
            table = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'symbols_fts'").fetchone()
            if table is None:
                raise Unavailable(f"{_relative(root, db)} has no full-text table of symbols")
            repos = _repos(conn, root)
        except sqlite3.Error as error:
            raise Unavailable(f"{_relative(root, db)} is not an index this Praukron can read: {error}") from error
        words = _words(query)
        if "trigram" in (table[0] or "").lower():
            words = [w for w in words if len(w) >= 3]
            if not words:
                raise Unavailable("the index matches words of three characters or more")
        ids = [r[0] for r in repos]
        built = max((r[2] for r in repos if r[2]), default=0)
        marks = ",".join("?" * len(ids)) or "NULL"
        sql = (
            "SELECT s.name, s.qname, s.kind, f.path, s.start_line, s.end_line, bm25(symbols_fts), "
            "f.size FROM symbols_fts JOIN symbols s ON s.id = symbols_fts.rowid "
            "JOIN files f ON f.id = s.file_id "
            f"WHERE symbols_fts MATCH ? AND f.repo_id IN ({marks}) "
            "ORDER BY bm25(symbols_fts), s.id"
        )
        try:
            rows = conn.execute(sql, (_fts_query(words), *ids)).fetchall()
        except sqlite3.Error as error:
            raise Unavailable(f"the full-text query failed: {error}") from error
    finally:
        conn.close()
    results = []
    for name, qname, kind, path, start, end, rank, size in rows[:limit]:
        item = {"name": name, "qualifiedName": qname, "kind": kind, "path": path,
                "lines": [start, end], "score": -float(rank)}
        changed = _changed(root, path, built, size)
        if changed:
            item["olderThanFile"] = True
            item["why"] = changed
        results.append(item)
    return _index_state(db, root, built), results, len(rows)


def _changed(root: Path, path: str, built: int, size: Optional[int]) -> Optional[str]:
    """Why the file at `path` is newer than the index, or None."""
    try:
        stat = (root / path).stat()
    except OSError:
        return "the file is gone since the index was built"
    if built and stat.st_mtime_ns > built * 1_000_000_000:
        return "the file changed after the index was built"
    if size is not None and stat.st_size != size:
        return "the file's size differs from the index"
    return None


class Unavailable(Exception):
    """A step that cannot answer, with its reason."""


# The files as they are now ---------------------------------------------------


@dataclass
class Matcher:
    mode: str
    query: str

    def __post_init__(self) -> None:
        if self.mode == PATTERN:
            try:
                self._pattern = re.compile(self.query)
            except re.error as error:
                raise SearchError(f"not a valid pattern: {error}") from error
        elif self.mode == RANKED:
            self._words = [w.casefold() for w in _words(self.query)]

    def hits(self, line: str) -> int:
        """How strongly a line matches: 0 for not at all."""
        if self.mode == EXACT:
            return 1 if self.query in line else 0
        if self.mode == PATTERN:
            return 1 if self._pattern.search(line) else 0
        folded = line.casefold()
        return sum(1 for w in self._words if w in folded)

    def ripgrep_args(self) -> List[str]:
        if self.mode == EXACT:
            return ["--fixed-strings", "--case-sensitive", "-e", self.query]
        if self.mode == PATTERN:
            return ["--case-sensitive", "-e", self.query]
        args = ["--fixed-strings", "--ignore-case"]
        for word in _words(self.query):
            args += ["-e", word]
        return args


def _line_text(raw: bytes) -> str:
    text = raw.rstrip(b"\r").decode("utf-8", "replace")
    return text if len(text) <= _MAX_TEXT else text[: _MAX_TEXT - 1] + "…"


def search_ripgrep(command: List[str], root: Path, matcher: Matcher, hidden: bool,
                   no_ignore: bool) -> List[Tuple[str, int, str]]:
    argv = [*command, "--null", "--line-number", "--with-filename", "--no-heading",
            "--color", "never", "--no-messages"]
    if hidden:
        argv.append("--hidden")
    if no_ignore:
        argv.append("--no-ignore")
    if hidden:
        argv += ["--glob", "!.git"]
    argv += matcher.ripgrep_args()
    try:
        done = subprocess.run(argv, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL)
    except OSError as error:
        raise Unavailable(f"ripgrep could not run: {error}") from error
    if done.returncode not in (0, 1) and not done.stdout:
        reason = " ".join(done.stderr.decode("utf-8", "replace").split()) or f"exit status {done.returncode}"
        raise Unavailable(f"ripgrep failed: {reason}")
    found = []
    for raw in done.stdout.split(b"\n"):
        if b"\0" not in raw:
            continue
        name, _, rest = raw.partition(b"\0")
        number, _, text = rest.partition(b":")
        if not number.isdigit():
            continue
        path = name.decode("utf-8", "replace").replace(os.sep, "/")
        if path.startswith("./"):
            path = path[2:]
        found.append((path, int(number), _line_text(text)))
    return found


def _hidden(relative: str) -> bool:
    return any(part.startswith(".") for part in relative.split("/"))


def _git_files(root: Path) -> Optional[List[str]]:
    """Files Git does not ignore, relative to `root`; None without Git or a repository."""
    git = _git()
    if git is None:
        return None
    try:
        done = subprocess.run([git, "-C", str(root), "ls-files", "-z", "--cached", "--others",
                               "--exclude-standard"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=_GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    names = {n.decode("utf-8", "replace") for n in done.stdout.split(b"\0") if n}
    return sorted(names)


def _walk(root: Path, hidden: bool) -> List[str]:
    found = []
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != ".git" and (hidden or not d.startswith(".")))
        base = Path(directory)
        for name in sorted(files):
            if hidden or not name.startswith("."):
                found.append(_relative(root, base / name))
    return found


def scan_files(root: Path, hidden: bool, no_ignore: bool) -> List[str]:
    """The files the scan reads: by default neither hidden nor ignored by Git."""
    listed = None if no_ignore else _git_files(root)
    if listed is None:
        return _walk(root, hidden)
    return [p for p in listed if (hidden or not _hidden(p)) and (root / p).is_file()]


def search_scan(root: Path, matcher: Matcher, hidden: bool, no_ignore: bool) -> List[Tuple[str, int, str]]:
    found = []
    for relative in scan_files(root, hidden, no_ignore):
        try:
            data = (root / relative).read_bytes()
        except OSError:
            continue
        if b"\0" in data[:_BINARY_PROBE]:
            continue
        for number, raw in enumerate(data.split(b"\n"), start=1):
            text = raw.rstrip(b"\r").decode("utf-8", "replace")
            if matcher.hits(text):
                found.append((relative, number, _line_text(raw)))
    return found


def _text_results(matcher: Matcher, found: Iterable[Tuple[str, int, str]], limit: int
                  ) -> Tuple[List[Dict[str, Any]], int]:
    rows = sorted(found, key=lambda r: (r[0], r[1]))
    if matcher.mode == RANKED:
        # More of the words on one line first; ties keep file and line order.
        rows.sort(key=lambda r: -matcher.hits(r[2]))
    return [{"path": p, "line": n, "text": t} for p, n, t in rows[:limit]], len(rows)


# The search ------------------------------------------------------------------


def search(root: Path, db: Path, query: str, mode: str = RANKED, limit: int = DEFAULT_LIMIT,
           hidden: bool = False, no_ignore: bool = False) -> Answer:
    query = query.strip()
    if not query:
        raise SearchError("nothing to search for")
    answer = Answer(query=query, mode=mode)
    matcher = Matcher(mode, query)
    if mode == RANKED:
        missing = fts5_missing()
        try:
            if missing:
                raise Unavailable(missing)
            answer.index, answer.results, answer.total = search_index(db, root, query, limit)
            answer.source = INDEX
            return answer
        except Unavailable as reason:
            answer.unavailable.append({"step": INDEX, "reason": str(reason)})
    else:
        answer.skipped.append({"step": INDEX, "reason": "exact strings and patterns are answered "
                                                        "from the files as they are now, never from the index"})
    command = ripgrep()
    if command is None:
        answer.unavailable.append({"step": RIPGREP, "reason": "the machine has no `rg` on its PATH"})
    else:
        try:
            found = search_ripgrep(command, root, matcher, hidden, no_ignore)
            answer.source = RIPGREP
            answer.results, answer.total = _text_results(matcher, found, limit)
            return answer
        except Unavailable as reason:
            answer.unavailable.append({"step": RIPGREP, "reason": str(reason)})
    answer.source = SCAN
    answer.results, answer.total = _text_results(matcher, search_scan(root, matcher, hidden, no_ignore), limit)
    return answer


# Recording the build commit --------------------------------------------------


def head_commit(root: Path) -> Optional[str]:
    git = _git()
    if git is None:
        return None
    try:
        done = subprocess.run([git, "-C", str(root), "rev-parse", "--verify", "-q", "HEAD"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                              timeout=_GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    commit = done.stdout.decode("utf-8", "replace").strip()
    return commit if done.returncode == 0 and commit else None


def record_build(root: Path, db: Path) -> Optional[Dict[str, Any]]:
    """After `praukron engine index`: the commit beside the store's build time.

    Never fails the index: a store it cannot read gets no build time, and the
    commit it records is then never trusted by a search."""
    if not db.is_file():
        return None
    built: Optional[int] = None
    try:
        conn = _connect(db)
        try:
            built = max((r[2] for r in _repos(conn, root) if r[2]), default=None)
        finally:
            conn.close()
    except sqlite3.Error:
        built = None
    record = {"indexedAt": built, "commit": head_commit(root)}
    target = db.parent / BUILD_FILE
    try:
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(record) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        return None
    return record


# Rendering -------------------------------------------------------------------


def render(answer: Dict[str, Any]) -> str:
    lines = []
    for step in answer["skipped"]:
        lines.append(f"Not used: {STEP_NAMES.get(step['step'], step['step'])}: {step['reason']}")
    for step in answer["unavailable"]:
        lines.append(f"Unavailable: {STEP_NAMES.get(step['step'], step['step'])}: {step['reason']}")
    lines.append(f"Source: {answer['sourceName']} · {answer['mode']} search for {answer['query']!r}")
    index = answer.get("index")
    if index:
        commit = index["commit"] or "an unrecorded commit"
        built = index["builtAt"] or "an unknown time"
        lines.append(f"Index: {index['path']}, built {built} at {commit}")
    if not answer["results"]:
        lines.append("No results.")
    for item in answer["results"]:
        if "kind" in item:
            start, end = item["lines"]
            span = f"{start}" if start == end else f"{start}-{end}"
            line = f"  {item['kind']:<10} {item['qualifiedName']}  {item['path']}:{span}"
            if item.get("olderThanFile"):
                line += f"  [index older than the file: {item['why']}]"
        else:
            line = f"  {item['path']}:{item['line']}: {item['text']}"
        lines.append(line)
    if answer["total"] > len(answer["results"]):
        lines.append(f"… {answer['total'] - len(answer['results'])} more; raise --limit to see them")
    return "\n".join(lines) + "\n"


def command(root: Path, db: Path, args: Any) -> int:
    mode = PATTERN if args.regex else EXACT if args.exact else RANKED
    try:
        answer = search(root, db, " ".join(args.query), mode=mode, limit=max(1, args.limit),
                        hidden=args.hidden, no_ignore=args.no_ignore)
    except SearchError as error:
        print(f"praukron engine search: {error}", file=sys.stderr)
        return 1
    document = answer.as_dict()
    if args.json:
        print(json.dumps(document, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(render(document))
    return 0
