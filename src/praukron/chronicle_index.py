"""A derived SQLite index of the chronicle, written by compile.

The Markdown under the chronicle is the only authority. This index,
`<compiled>/chronicle.db`, is derived from it, disposable, and never edited:
deleting it and compiling again gives the same content. It holds one row per
record section, the relations between records, the task-code references and
the search index, the last two of which project.json no longer carries.

It is written with the standard library's `sqlite3` alone, refreshed by file
hash (a file whose bytes are unchanged is not parsed again), and replaced
atomically. A missing, stale or corrupt index is rebuilt from the Markdown or,
when SQLite cannot be used, bypassed: readers then derive the same rows from
the Markdown in memory. It is never authority, and a write never fails on it.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import sys
import types
import typing
import zlib
from contextlib import closing
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable

try:
    import sqlite3
except ImportError:  # a Python built without it: every reader bypasses the index
    sqlite3 = None  # type: ignore[assignment]

from .layout import AUTHORITY_DIR, COMPILED_DIR

FILE = "chronicle.db"
SCHEMA = "2"

# Record files by name, at the chronicle's top or in an archived phase.
KINDS = {
    "TASKS.md": "task", "ACCEPTANCE.md": "contract", "PHASES.md": "phase", "MODULES.md": "module",
    "ASSUMPTIONS.md": "assumption", "RESPONSES.md": "response", "TRACE.md": "event",
    "TECH_DEBT.md": "debt", "COORDINATION.md": "convention", "CODE.md": "reference",
    "JOURNAL.md": "journal", "AUTHORITY.md": "grant", "HANDOFF.md": "handoff",
    "THESIS.md": "thesis", "INTENT.md": "intent",
}
# Where the heading itself is the record's id, as the write commands name it.
WHOLE_HEADING = {"JOURNAL.md", "HANDOFF.md"}

_TABLES = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE files(file TEXT PRIMARY KEY, sha256 TEXT NOT NULL);
CREATE TABLE records(file TEXT NOT NULL, seq INTEGER NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL,
  anchor TEXT NOT NULL, level INTEGER NOT NULL, revision TEXT NOT NULL, fields TEXT NOT NULL,
  body TEXT NOT NULL, PRIMARY KEY(file, seq));
CREATE INDEX records_id ON records(id);
CREATE TABLE dependencies(seq INTEGER PRIMARY KEY, task TEXT NOT NULL, depends_on TEXT NOT NULL);
CREATE TABLE governing(seq INTEGER PRIMARY KEY, task TEXT NOT NULL, decision TEXT NOT NULL, via TEXT NOT NULL);
CREATE TABLE criteria(seq INTEGER PRIMARY KEY, contract TEXT NOT NULL, criterion TEXT NOT NULL,
  task TEXT, class TEXT, state TEXT, file TEXT NOT NULL);
CREATE TABLE refs(seq INTEGER PRIMARY KEY, id TEXT NOT NULL, task TEXT NOT NULL, path TEXT, symbol TEXT,
  data TEXT NOT NULL);
CREATE INDEX refs_task ON refs(task);
CREATE TABLE search(seq INTEGER PRIMARY KEY, kind TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL,
  destination TEXT NOT NULL, source TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE project(fingerprint TEXT NOT NULL, sha256 TEXT NOT NULL, data BLOB NOT NULL);
"""
_FTS = "CREATE VIRTUAL TABLE search_fts USING fts5(text, content='search', content_rowid='seq')"
# The relation tables, each rewritten only when its rows change.
RELATIONS = ("dependencies", "governing", "criteria", "refs", "search")
COLUMNS = {"dependencies": "task, depends_on", "governing": "task, decision, via",
           "criteria": "contract, criterion, task, class, state, file",
           "refs": "id, task, path, symbol, data",
           "search": "kind, id, title, destination, source, text"}
_RECORDS = "SELECT file, seq, id, kind, anchor, level, revision, fields, body FROM records ORDER BY file, seq"

_HEADING = re.compile(rb"(?m)^(#{2,3}) ([^\r\n]+?)[ \t]*\r?$")
_TITLE = re.compile(r"(?m)^# ([^\r\n]+?)\s*$")
_FIELD = re.compile(r"(?m)^- ([A-Za-z][A-Za-z ]*?): ?(.*?)\s*$")


def path(root: Path) -> Path:
    return root / COMPILED_DIR / FILE


# ---------------------------------------------------------------- record sections


def record_files(authority: Path) -> list[str]:
    """Every authored record file, archives included; never the generated INDEX.md."""
    found = []
    if not authority.is_dir():
        return found
    for item in authority.rglob("*.md"):
        relative = item.relative_to(authority).as_posix()
        parts = PurePosixPath(relative).parts
        if item.name in KINDS or (len(parts) >= 2 and parts[-2] == "ADR" and item.name.startswith("ADR-")):
            found.append(relative)
    return sorted(found)


def _revision(data: bytes) -> str:
    # The same hash the write commands give a record section.
    return hashlib.sha256(data.rstrip(b"\r\n")).hexdigest()[:16]


def _fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for match in _FIELD.finditer(text):
        fields.setdefault(match.group(1), match.group(2))
    return fields


def _kind(name: str, level: int, record_id: str) -> str:
    base = PurePosixPath(name).name
    if base == "COORDINATION.md" and record_id.startswith("BR-"):
        return "brief"
    if base == "ACCEPTANCE.md" and record_id.startswith("ACR-"):
        return "change-request"
    if base == "PHASES.md" and record_id.startswith("Gate "):
        return "gate"
    return KINDS.get(base, "decision")


def sections(name: str, data: bytes) -> list[dict[str, Any]]:
    """One row per record section of one file: its `##` and `###` headings, or
    the whole file when it has none (a decision, the thesis, the intent)."""
    base = PurePosixPath(name).name
    headings = [] if base not in KINDS else list(_HEADING.finditer(data))
    rows = []
    if not headings:
        text = data.decode("utf-8")
        title = _TITLE.search(text)
        heading = title.group(1) if title else PurePosixPath(name).stem
        record_id = re.split(r": | — ", heading, maxsplit=1)[0] if base not in KINDS else PurePosixPath(name).stem
        return [{"id": record_id, "kind": KINDS.get(base, "decision"), "anchor": record_id, "level": 1,
                 "revision": _revision(data), "fields": _fields(text), "body": text}]
    for match in headings:
        level = len(match.group(1))
        following = re.compile(rb"(?m)^#{1,%d} " % level).search(data, match.end())
        span = data[match.start():following.start() if following else len(data)]
        heading = match.group(2).decode("utf-8").strip()
        record_id = heading if base in WHOLE_HEADING else re.split(r": | — ", heading, maxsplit=1)[0]
        text = span.decode("utf-8")
        rows.append({"id": record_id, "kind": _kind(name, level, record_id), "anchor": record_id,
                     "level": level, "revision": _revision(span), "fields": _fields(text), "body": text})
    return rows


# ---------------------------------------------------------------- relations


def relations(project, data: dict) -> dict[str, list[tuple]]:
    """The rows of every relation table, from the loaded project and its compiled data."""
    from .compile import compiled_references

    deps = [(t.id, d) for t in project.tasks for d in t.dependencies]
    governing = [(t.id, d, "task") for t in project.tasks for d in t.decisions]
    governing += [(t, d.id, "affects") for d in project.decisions for t in d.affects]
    by_contract: dict[str, str] = {}
    for task in project.tasks:
        if task.contract:
            by_contract.setdefault(task.contract, task.id)
    criteria = [(c.id, cr.id, by_contract.get(c.id), cr.evidence_class, cr.state, c.source.file)
                for c in project.contracts.values() for cr in c.criteria]
    references = data["references"] if "references" in data else [
        r.as_json() for r in compiled_references(project)]
    refs = [(r["id"], r["task"], r.get("path"), r.get("symbol"), _dump(r)) for r in references]
    if "searchIndex" in data:
        entries = data["searchIndex"]
    else:
        from . import compile as compiler, mission
        entries = mission.search_index(compiler.as_json(project))
    search = [(e["kind"], e["id"], e["title"], e["destination"], e["source"], e["text"]) for e in entries]
    return {"dependencies": deps, "governing": governing, "criteria": criteria, "refs": refs, "search": search}


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _digest(rows: Iterable[tuple]) -> str:
    sha = hashlib.sha256()
    for row in rows:
        sha.update(_dump(row).encode("utf-8"))
        sha.update(b"\n")
    return sha.hexdigest()


# ---------------------------------------------------------------- writing


def _fts_available(con) -> bool:
    try:
        con.execute("CREATE VIRTUAL TABLE temp.probe USING fts5(x)")
        con.execute("DROP TABLE temp.probe")
        return True
    except sqlite3.Error:
        return False


def _usable(con) -> bool:
    """Whether an index can be refreshed in place: its schema is this one, SQLite
    finds it sound, and every table still holds what was written to it. An index
    edited by hand fails the last check and is rebuilt from the Markdown."""
    try:
        meta = dict(con.execute("SELECT key, value FROM meta"))
        ok = con.execute("PRAGMA quick_check").fetchone()
        if meta.get("schema") != SCHEMA or not ok or ok[0] != "ok":
            return False
        if meta.get("digest:records") != _digest(con.execute(_RECORDS)):
            return False
        return all(meta.get(f"digest:{t}") == _digest(con.execute(f"SELECT {COLUMNS[t]} FROM {t} ORDER BY seq"))
                   for t in RELATIONS)
    except (sqlite3.Error, ValueError):
        return False


def _create(con) -> None:
    con.executescript(_TABLES)
    fts = _fts_available(con)
    if fts:
        con.execute(_FTS)
    con.executemany("INSERT INTO meta(key, value) VALUES (?, ?)",
                    [("schema", SCHEMA), ("search", "fts5" if fts else "table")])


# Parsed files, for tests: the incremental refresh parses only changed files.
PARSED: list[str] = []


def _refresh(con, authority: Path, captured: dict[str, bytes], rows: dict[str, list[tuple]],
             counts: dict[str, int]) -> None:
    stored = dict(con.execute("SELECT file, sha256 FROM files"))
    current = {}
    for name in record_files(authority):
        data = captured[name] if name in captured else (authority / name).read_bytes()
        current[name] = (hashlib.sha256(data).hexdigest(), data)
    for name in set(stored) - set(current):
        con.execute("DELETE FROM records WHERE file = ?", (name,))
        con.execute("DELETE FROM files WHERE file = ?", (name,))
    for name, (sha, data) in sorted(current.items()):
        if stored.get(name) == sha:
            continue
        PARSED.append(name)
        con.execute("DELETE FROM records WHERE file = ?", (name,))
        con.executemany(
            "INSERT INTO records(file, seq, id, kind, anchor, level, revision, fields, body) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(name, seq, r["id"], r["kind"], r["anchor"], r["level"], r["revision"], _dump(r["fields"]), r["body"])
             for seq, r in enumerate(sections(name, data))])
        con.execute("INSERT OR REPLACE INTO files(file, sha256) VALUES (?, ?)", (name, sha))
    meta = dict(con.execute("SELECT key, value FROM meta"))
    for table in RELATIONS:
        digest = _digest(rows[table])
        if meta.get(f"digest:{table}") == digest:
            continue
        con.execute(f"DELETE FROM {table}")
        marks = ", ".join("?" * len(rows[table][0])) if rows[table] else ""
        if rows[table]:
            con.executemany(f"INSERT INTO {table}(seq, {COLUMNS[table]}) VALUES (?, {marks})",
                            [(seq, *row) for seq, row in enumerate(rows[table])])
        if table == "search" and meta.get("search") == "fts5":
            con.execute("INSERT INTO search_fts(search_fts) VALUES ('rebuild')")
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (f"digest:{table}", digest))
    con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('digest:records', ?)",
                (_digest(con.execute(_RECORDS)),))
    after = dict(con.execute("SELECT key, value FROM meta"))
    for key, value in (("references", counts["references"]), ("searchIndex", counts["searchIndex"]),
                       ("digest", _digest([(after.get("digest:refs"), after.get("digest:search"))]))):
        con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, str(value)))


def write(root: Path, project, data: dict) -> Path | None:
    """Refresh the index from the Markdown and replace it atomically.

    Returns its path, or None when SQLite could not be used: the index is then
    bypassed, and nothing that called this fails because of it."""
    if sqlite3 is None:
        return None
    target = path(root)
    temporary = target.with_name(f".{FILE}.{os.getpid()}.tmp")
    authority = root / AUTHORITY_DIR
    try:
        rows = relations(project, data)
        counts = {"references": len(rows["refs"]), "searchIndex": len(rows["search"])}
        target.parent.mkdir(parents=True, exist_ok=True)
        _discard(temporary)
        # Every connection is closed before the copy is discarded or put in
        # place: Windows refuses to replace or delete a file that is open.
        con = None
        try:
            if target.is_file():
                try:
                    temporary.write_bytes(target.read_bytes())
                    con = sqlite3.connect(temporary)
                    if not _usable(con):
                        con.close()
                        con = None
                except (sqlite3.Error, OSError):
                    if con is not None:
                        con.close()
                    con = None
                if con is None:
                    _discard(temporary)
            if con is None:
                con = sqlite3.connect(temporary)
                _quick(con)
                _create(con)
            else:
                _quick(con)
            _refresh(con, authority, getattr(project, "record_bytes", {}) or {}, rows, counts)
            _store(con, project, root)
            con.commit()
        finally:
            if con is not None:
                con.close()
        os.replace(temporary, target)
        return target
    except (sqlite3.Error, OSError, UnicodeDecodeError, ValueError) as error:
        _discard(temporary)
        print(f"praukron: the chronicle index was not written ({error}); "
              f"readers derive it from the Markdown instead.", file=sys.stderr)
        return None


def _quick(con) -> None:
    # A temporary copy, replaced atomically when done: no journal is needed.
    con.commit()
    con.execute("PRAGMA journal_mode = OFF")
    con.execute("PRAGMA synchronous = OFF")


def _discard(file: Path) -> None:
    for item in (file, file.with_name(file.name + "-journal")):
        try:
            item.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def digest(root: Path) -> str | None:
    """The digest of the references and search index the index holds, or None."""
    if sqlite3 is None or not path(root).is_file():
        return None
    try:
        con = sqlite3.connect(f"{path(root).as_uri()}?mode=ro", uri=True)
        try:
            found = con.execute("SELECT value FROM meta WHERE key = 'digest'").fetchone()
        finally:
            con.close()
        return found[0] if found else None
    except sqlite3.Error:
        return None


# ---------------------------------------------------------------- reading


def fresh(root: Path) -> bool:
    """Whether the index exists, is readable, and was built from the record
    files as they are on disk now."""
    if sqlite3 is None or not path(root).is_file():
        return False
    authority = root / AUTHORITY_DIR
    try:
        con = sqlite3.connect(f"{path(root).as_uri()}?mode=ro", uri=True)
        try:
            if not _usable(con):
                return False
            stored = dict(con.execute("SELECT file, sha256 FROM files"))
        finally:
            con.close()
    except sqlite3.Error:
        return False
    names = record_files(authority)
    if set(names) != set(stored):
        return False
    return all(hashlib.sha256((authority / n).read_bytes()).hexdigest() == stored[n] for n in names)


def _connect(root: Path):
    """A read-only connection to a fresh index, rebuilt first when it is missing,
    stale or corrupt; None when SQLite cannot be used (the index is bypassed)."""
    if sqlite3 is None:
        return None
    if not fresh(root):
        from . import compile as compiler

        project = compiler.load(root)
        if write(root, project, compiler.as_json(project)) is None:
            return None
    try:
        return sqlite3.connect(f"{path(root).as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        return None


def _derived(root: Path) -> tuple[Any, dict]:
    from . import compile as compiler

    project = compiler.load(root)
    return project, compiler.as_json(project)


def references(root: Path) -> list[dict]:
    """The compiled task-code references, as project.json carried them before."""
    con = _connect(root)
    if con is not None:
        try:
            return [json.loads(row[0]) for row in con.execute("SELECT data FROM refs ORDER BY seq")]
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return _derived(root)[1]["references"]


def search_index(root: Path) -> list[dict]:
    """The search index, as project.json carried it before."""
    con = _connect(root)
    if con is not None:
        try:
            keys = ("kind", "id", "title", "destination", "source", "text")
            return [dict(zip(keys, row)) for row in con.execute(
                f"SELECT {', '.join(keys)} FROM search ORDER BY seq")]
        except sqlite3.Error:
            pass
        finally:
            con.close()
    return _derived(root)[1]["searchIndex"]


def records(root: Path) -> list[dict]:
    """Every record section, in file then section order."""
    con = _connect(root)
    if con is not None:
        try:
            return [{"file": f, "id": i, "kind": k, "anchor": a, "level": lv, "revision": r,
                     "fields": json.loads(fd), "body": b}
                    for f, i, k, a, lv, r, fd, b in con.execute(
                        "SELECT file, id, kind, anchor, level, revision, fields, body FROM records "
                        "ORDER BY file, seq")]
        except sqlite3.Error:
            pass
        finally:
            con.close()
    authority = root / AUTHORITY_DIR
    return [{"file": name, **row} for name in record_files(authority)
            for row in sections(name, (authority / name).read_bytes())]


def content(file: Path) -> dict[str, list[tuple]]:
    """Every table's rows in a fixed order, to compare two indexes by content."""
    con = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)
    try:
        tables = ["meta", "files", "records", *RELATIONS]
        order = {"meta": "key", "files": "file", "records": "file, seq"}
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY {order.get(t, 'seq')}").fetchall() for t in tables}
    finally:
        con.close()


# ---------------------------------------------------------------- the parsed project
#
# `context`, `retrieve` and `explain` take their parsed records from here: the
# project compile loaded, stored with a fingerprint of everything it was parsed
# from. A reader that finds the fingerprint unchanged decodes the project
# instead of parsing the Markdown again; any other reader parses the Markdown.
# Either way the records are the same, so routing, selection and output are too.


def fingerprint(root: Path) -> tuple[str, dict[str, bytes]]:
    """A digest of every file the parsers read, of where the project is, and of
    the code that parses it; with the bytes of each file, by chronicle path.

    Every file under the chronicle counts, archives and their order files
    included; only the generated INDEX.md, which nothing parses, is left out."""
    authority = root / AUTHORITY_DIR
    sha = hashlib.sha256()
    for part in (SCHEMA, str(root), _code_digest()):
        sha.update(part.encode("utf-8") + b"\0")
    found: dict[str, bytes] = {}
    if authority.is_dir():
        for item in sorted(authority.rglob("*")):
            relative = item.relative_to(authority).as_posix()
            if relative == "INDEX.md" or not item.is_file():
                continue
            data = item.read_bytes()
            found[relative] = data
            sha.update(relative.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0")
            sha.update(data)
    return sha.hexdigest(), found


_CODE: list[str] = []


def _code_digest() -> str:
    # A change to any parser invalidates every stored project.
    if not _CODE:
        sha = hashlib.sha256()
        here = Path(__file__).resolve().parent
        for item in sorted(here.glob("*.py")):
            sha.update(item.name.encode("utf-8") + b"\0" + item.read_bytes())
        _CODE.append(sha.hexdigest())
    return _CODE[0]


# Fields of the project that are not stored: the bytes are read back from the
# files the fingerprint covers, and the fingerprint is the reader's own.
_UNSTORED = ("record_bytes", "fingerprint")


def _encode(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [_encode(getattr(value, f.name)) for f in dataclasses.fields(value) if f.name not in _UNSTORED]
    if isinstance(value, (list, tuple)):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise ValueError("a mapping with a key that is not text cannot be stored")
        return {key: _encode(item) for key, item in value.items()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise ValueError(f"a {type(value).__name__} cannot be stored")


_DECODERS: dict[Any, Callable[[Any], Any]] = {}


def _same(value: Any) -> Any:
    return value


def _decoder(hint: Any) -> Callable[[Any], Any]:
    """A function that rebuilds a value of type `hint` from its stored form."""
    try:
        return _DECODERS[hint]
    except (KeyError, TypeError):
        pass
    origin, args = typing.get_origin(hint), typing.get_args(hint)
    if dataclasses.is_dataclass(hint):
        hints = typing.get_type_hints(hint)
        names = [f.name for f in dataclasses.fields(hint) if f.name not in _UNSTORED]
        parts = [_decoder(hints[name]) for name in names]
        plain = [n for n, part in enumerate(parts) if part is not _same]
        if not plain:
            def build(value: Any, cls=hint, names=names) -> Any:
                return cls(**dict(zip(names, value)))
        else:
            def build(value: Any, cls=hint, names=names, parts=parts) -> Any:
                return cls(**{name: part(item) for name, part, item in zip(names, parts, value)})
        found = build
    elif origin in (typing.Union, types.UnionType):
        options = [a for a in args if a is not type(None)]
        inner = _decoder(options[0]) if len(options) == 1 else None
        if inner is None:
            if any(_decoder(a) is not _same for a in options):
                raise ValueError(f"cannot store a value of type {hint}")
            found = _same
        elif inner is _same:
            found = _same
        else:
            found = lambda value, inner=inner: None if value is None else inner(value)  # noqa: E731
    elif origin is list:
        inner = _decoder(args[0]) if args else _same
        found = _same if inner is _same else (lambda value, inner=inner: [inner(v) for v in value])
    elif origin is tuple:
        inner = _decoder(args[0]) if args else _same
        found = lambda value, inner=inner: tuple(inner(v) for v in value)  # noqa: E731
    elif origin is dict:
        inner = _decoder(args[1]) if args else _same
        found = _same if inner is _same else (
            lambda value, inner=inner: {k: inner(v) for k, v in value.items()})
    elif origin is typing.Literal or hint in (str, int, float, bool, dict, list, Any, type(None)):
        found = _same
    else:
        raise ValueError(f"cannot store a value of type {hint}")
    _DECODERS[hint] = found
    return found


def _pack(project) -> bytes:
    from .model import Project

    stored = {"project": _encode(project), "bytes": sorted(project.record_bytes)}
    data = zlib.compress(_dump(stored).encode("utf-8"), 1)
    # Stored only when it decodes to the very project it came from.
    again = _unpack(data, dict(project.record_bytes), Project)
    if again != project or again.journal_validation != project.journal_validation:
        raise ValueError("the project does not decode to itself")
    return data


def _unpack(data: bytes, contents: dict[str, bytes], cls):
    stored = json.loads(zlib.decompress(data))
    project = _decoder(cls)(stored["project"])
    project.record_bytes = {name: contents[name] for name in stored["bytes"]}
    return project


def _store(con, project, root: Path) -> None:
    """Store the parsed project, when it was parsed from the files as they are
    now: the fingerprint taken before parsing must still hold."""
    con.execute("DELETE FROM project")
    stamp = getattr(project, "fingerprint", None)
    if not stamp or fingerprint(root)[0] != stamp:
        return
    try:
        data = _pack(project)
    except (ValueError, TypeError, KeyError) as error:
        print(f"praukron: the parsed project was not stored in the chronicle index ({error}); "
              f"context, retrieve and explain parse the Markdown instead.", file=sys.stderr)
        return
    con.execute("INSERT INTO project(fingerprint, sha256, data) VALUES (?, ?, ?)",
                (stamp, hashlib.sha256(data).hexdigest(), data))


# How the last `project()` call was answered, for tests and the benchmark.
ANSWERED: list[str] = []


def project(root: Path):
    """The parsed project the index holds, when it was parsed from the files
    exactly as they are now; None otherwise, and then the caller parses the
    Markdown. Never rebuilds the index, and never fails on it: a missing, stale
    or corrupt index only means the Markdown is parsed."""
    from .model import Project

    file = path(root)
    if sqlite3 is None or not file.is_file():
        ANSWERED.append("markdown: no index")
        return None
    try:
        with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as con:
            schema = con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            row = con.execute("SELECT fingerprint, sha256, data FROM project").fetchone() \
                if schema and schema[0] == SCHEMA else None
    except sqlite3.Error:
        ANSWERED.append("markdown: unreadable index")
        return None
    if row is None:
        ANSWERED.append("markdown: no stored project")
        return None
    stamp, digest_, data = row
    current, contents = fingerprint(root)
    if stamp != current:
        ANSWERED.append("markdown: stale index")
        return None
    if not isinstance(data, bytes) or hashlib.sha256(data).hexdigest() != digest_:
        ANSWERED.append("markdown: corrupt index")
        return None
    try:
        found = _unpack(data, contents, Project)
    except (ValueError, TypeError, KeyError, IndexError, zlib.error):
        ANSWERED.append("markdown: corrupt index")
        return None
    found.fingerprint = current
    ANSWERED.append("index")
    return found
