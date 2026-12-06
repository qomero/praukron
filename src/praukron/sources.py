"""The sources of structural answers: one shape, one status, and the index's freshness.

Praukron answers structural questions about code from several sources, asked
in a decided order (ADR-104, ADR-128):

1. `engine`: edges the embedded engine resolved, through the graph library;
2. `agent-relations`: relations agents recorded, as task-code references whose
   `Source:` is `agent`;
3. `definitions`: the definitions the engine's index holds, read with
   `sqlite3` alone;
4. `task-code-references`: every task-code reference the chronicle records;
5. `search`: the built-in last fallback search.

It defines what every answer looks like (`Answer`), what each source can do
(`SUPPORTS`), whether each is available, how fresh the engine's index is, and
what the engine can do (`capabilities`). `ask` asks one named source; `route`
chooses: a task id, a decision id, a file path or an exact `path#symbol` is
answered from the records and task-code references without asking the graph,
and any other question walks the sources in order, leaving each that cannot
answer and recording why. It never refreshes an index, never loads the graph
library itself (the caller hands in the `engine` module), and never writes to
the chronicle.

An answer is `complete` only when its source states a basis for that, which is
recorded with it. A source asked for an operation it lacks answers
`unsupported`, with no relationship. Every diagnostic passes through `redact`,
which removes the values of environment variables and anything shaped like a
credential or token.

Standard library only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from . import layout, search

ENGINE = "engine"
AGENT = "agent-relations"
DEFINITIONS = "definitions"
REFERENCES = "task-code-references"
SEARCH = "search"
# The decided order in which the sources are asked.
ORDER = (ENGINE, AGENT, DEFINITIONS, REFERENCES, SEARCH)
DESCRIPTIONS = {
    ENGINE: "edges the embedded engine resolved",
    AGENT: "relations recorded by agents",
    DEFINITIONS: "definitions in the engine's index",
    REFERENCES: "task-code references in the chronicle",
    SEARCH: "the built-in search",
}

CALLERS, CALLEES, DEFINITION, REFERENCES_OP, SEARCH_OP = "callers", "callees", "definition", "references", "search"
OPERATIONS = (CALLERS, CALLEES, DEFINITION, REFERENCES_OP, SEARCH_OP)
# What each source can answer. Anything else is `unsupported`.
SUPPORTS: Dict[str, frozenset] = {
    ENGINE: frozenset({CALLERS, CALLEES, DEFINITION, REFERENCES_OP}),
    AGENT: frozenset({REFERENCES_OP}),
    DEFINITIONS: frozenset({DEFINITION}),
    REFERENCES: frozenset({REFERENCES_OP}),
    SEARCH: frozenset({SEARCH_OP}),
}
# The graph library's own name for each operation.
_ENGINE_OPS = {CALLERS: "callers", CALLEES: "callees", DEFINITION: "def", REFERENCES_OP: "refs"}

# Status of one answer.
OK = "ok"
UNSUPPORTED = "unsupported"
ABSENT = "absent"            # no graph library is present
LOAD_FAILED = "load-failed"  # a library is named or present but cannot be used
CALL_FAILED = "call-failed"  # the library failed inside a call
UNAVAILABLE = "unavailable"  # the source cannot answer here, such as without an index
STATUSES = (OK, UNSUPPORTED, ABSENT, LOAD_FAILED, CALL_FAILED, UNAVAILABLE)

COMPLETE, PARTIAL, UNKNOWN = "complete", "partial", "unknown"

# The sources that read the engine or its index: "the graph".
GRAPH = (ENGINE, DEFINITIONS)
DECISION_ID = re.compile(r"ADR-[0-9]+")

# Freshness of the index.
FRESH, STALE, INDEXING = "fresh", "stale", "indexing"
FRESHNESS = (FRESH, STALE, INDEXING, UNAVAILABLE, UNKNOWN)

SUPPORTED, NOT_SUPPORTED = "supported", "unsupported"
INCREMENTAL, BRANCHES, WORKTREE = "incremental", "branchIsolation", "workingTree"
CAPABILITY_NAMES = {
    INCREMENTAL: "incremental indexing",
    BRANCHES: "branch isolation",
    WORKTREE: "indexing an uncommitted working tree",
}

INDEXING_FILE = "indexing.json"
_INDEX_DIR = f"{layout.HOME_DIR}/engine"
_INDEX_FILE = "graph.db"
_GIT_TIMEOUT = 20

# What is known of each engine build, read from its source at that commit;
# any other build is `unknown` on every point. Nothing is assumed.
_ENGINE_SOURCE = "crowbett/codegraph 0dbef57e, src/index.rs and src/store.rs, read on 2026-12-02"
KNOWN_ENGINES: Dict[tuple, Dict[str, Dict[str, str]]] = {
    (1, "0dbef57e463cd7511376487146b875fb91b4050d"): {
        INCREMENTAL: {"state": SUPPORTED, "basis": (
            f"{_ENGINE_SOURCE}: a run compares each file's size and modification time, then its content hash, "
            "and re-parses only the files that changed; interface 1 exposes it as `refresh` and as `index` "
            "without `full`")},
        BRANCHES: {"state": NOT_SUPPORTED, "basis": (
            f"{_ENGINE_SOURCE}: the store keeps one entry per repository root with its last indexing time and "
            "no branch or commit, so one index holds whatever was checked out when it last ran")},
        WORKTREE: {"state": SUPPORTED, "basis": (
            f"{_ENGINE_SOURCE}: it walks the files on disk, honouring .gitignore and skipping hidden entries, "
            "so uncommitted changes to the files it reads are indexed")},
    },
}


# Redaction --------------------------------------------------------------------

_SECRET_PATTERNS = (
    (re.compile(r"(?i)\b(bearer|basic|token)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 <redacted>"),
    # name=value and name: value where the name says what it holds
    (re.compile(r"(?i)\b([A-Za-z0-9_.-]*(?:token|secret|passw(?:or)?d|passwd|api[_-]?key|credential|auth|cookie|"
                r"session)[A-Za-z0-9_.-]*)(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"), r"\1\2<redacted>"),
    # credentials in a URL
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@"), r"\1<redacted>@"),
    # well-known token shapes
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{16,}|"
                r"xox[abprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|glpat-[A-Za-z0-9_-]{20})\b"), "<redacted>"),
)
_MIN_VALUE = 4
_MIN_WORD = 8
_ELLIPSIS = "…"


def _worth(value: str) -> bool:
    # A short plain word ("open", "true") is not told apart from prose.
    return len(value) >= (_MIN_WORD if value.isalpha() else _MIN_VALUE)


def redact(text: object, environ: Optional[Mapping[str, str]] = None) -> str:
    """`text` with no environment value, credential or token in it.

    Each environment value (a plain word from eight characters, anything else
    from four) is replaced by `$NAME`, longest first, as is the start of one
    that a shortened message cuts off; then anything shaped like a credential
    or a token."""
    environ = os.environ if environ is None else environ
    line = str(text)
    values = sorted(((value, name) for name, value in environ.items() if value and _worth(value)),
                    key=lambda pair: -len(pair[0]))
    if line.endswith(_ELLIPSIS):
        body = line[:-len(_ELLIPSIS)]
        for value, name in values:
            cut = next((n for n in range(min(len(value), len(body)), _MIN_VALUE - 1, -1)
                        if body.endswith(value[:n])), 0)
            if cut and cut < len(value):
                line = body[:-cut] + f"${name}" + _ELLIPSIS
                break
    for value, name in values:
        if value in line:
            line = line.replace(value, f"${name}")
    for pattern, replacement in _SECRET_PATTERNS:
        line = pattern.sub(replacement, line)
    return line


# The answer -------------------------------------------------------------------


@dataclass
class Answer:
    """One structural answer from one source, in the one shape every source shares."""

    source: str
    operation: str
    subject: str
    status: str
    items: List[Any] = field(default_factory=list)
    completeness: str = UNKNOWN
    basis: Optional[str] = None
    truncated: bool = False
    engine_commit: Optional[str] = None
    interface_version: Optional[int] = None
    indexed_revision: Optional[str] = None
    diagnostics: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "order": ORDER.index(self.source) + 1,
            "operation": self.operation,
            "subject": self.subject,
            "status": self.status,
            "engineCommit": self.engine_commit,
            "interfaceVersion": self.interface_version,
            "indexedRevision": self.indexed_revision,
            "completeness": self.completeness,
            "completenessBasis": self.basis,
            "truncated": self.truncated,
            "total": len(self.items),
            "items": self.items,
            "diagnostics": self.diagnostics,
        }


def normalize(source: str, operation: str, subject: str, items: Optional[Sequence[Any]] = None, *,
              status: str = OK, basis: Optional[str] = None, limit: Optional[int] = None,
              engine: Optional[Mapping[str, Any]] = None, indexed_revision: Optional[str] = None,
              diagnostics: Sequence[object] = (), environ: Optional[Mapping[str, str]] = None) -> Answer:
    """Put one answer into the shared shape.

    `basis` is the source's own statement of why the answer is complete;
    without one it is never `complete`. `limit` cuts the items and records the
    cut. `engine` is the graph library's info, required when the source is the
    engine and the answer is `ok`. Only an `ok` answer keeps its items."""
    if source not in ORDER:
        raise ValueError(f"unknown source {source!r}")
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    notes = [redact(d, environ) for d in diagnostics]
    if operation not in SUPPORTS[source]:
        return unsupported(source, operation, subject, engine=engine, indexed_revision=indexed_revision)
    engine_commit = interface = None
    if source == ENGINE and engine:
        engine_commit, interface = engine.get("engine_commit"), engine.get("abi")
    if source == ENGINE and status == OK and not (engine_commit and interface is not None):
        raise ValueError("an engine answer names the engine commit and the interface version")
    found = list(items or []) if status == OK else []
    truncated = False
    if limit is not None and len(found) > limit:
        found, truncated = found[:limit], True
    if status != OK:
        completeness, basis = UNKNOWN, None
    elif truncated:
        completeness = PARTIAL
    elif basis:
        completeness = COMPLETE
    else:
        completeness = UNKNOWN
    return Answer(source=source, operation=operation, subject=subject, status=status, items=found,
                  completeness=completeness, basis=basis if completeness == COMPLETE else None,
                  truncated=truncated, engine_commit=engine_commit, interface_version=interface,
                  indexed_revision=indexed_revision, diagnostics=notes)


def unsupported(source: str, operation: str, subject: str, engine: Optional[Mapping[str, Any]] = None,
                indexed_revision: Optional[str] = None) -> Answer:
    """The answer of a source that lacks `operation`: no relationship at all."""
    answer = Answer(source=source, operation=operation, subject=subject, status=UNSUPPORTED,
                    indexed_revision=indexed_revision,
                    diagnostics=[f"{source} cannot answer `{operation}`; it answers "
                                 + ", ".join(f"`{o}`" for o in OPERATIONS if o in SUPPORTS[source])])
    if source == ENGINE and engine:
        answer.engine_commit, answer.interface_version = engine.get("engine_commit"), engine.get("abi")
    return answer


# The index --------------------------------------------------------------------


def index_path(root: Path) -> Path:
    return root / _INDEX_DIR / _INDEX_FILE


def _iso(seconds: Optional[float]) -> Optional[str]:
    if not seconds:
        return None
    return dt.datetime.fromtimestamp(seconds, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(root: Path, *argv: str) -> Optional[bytes]:
    git = search._git()
    if git is None:
        return None
    try:
        done = subprocess.run([git, "-C", str(root), *argv], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=_GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def _hidden(path: str) -> bool:
    return any(part.startswith(".") for part in path.split("/") if part)


def worktree_fingerprint(root: Path) -> Optional[str]:
    """A digest of the working tree's changes against HEAD, as the engine reads them.

    Every changed, added, deleted or untracked file outside hidden directories
    and outside what Git ignores (the files the engine walks), with its size
    and modification time, so that any later edit changes the digest. A clean
    tree has the digest of nothing. None where Git cannot say."""
    out = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=no")
    if out is None:
        return None
    tokens = out.decode("utf-8", "surrogateescape").split("\0")
    lines, position = [], 0
    while position < len(tokens):
        token = tokens[position]
        position += 1
        if len(token) < 4:
            continue
        code, path = token[:2], token[3:]
        paths = [path]
        if "R" in code or "C" in code:
            if position < len(tokens):
                paths.append(tokens[position])
            position += 1
        for name in paths:
            if not name or name.startswith("../") or _hidden(name):
                continue
            try:
                info = (root / name).stat()
                stamp = f"{info.st_size}:{info.st_mtime_ns}"
            except OSError:
                stamp = "gone"
            lines.append(f"{code}\0{name}\0{stamp}")
    digest = hashlib.sha256("\n".join(sorted(lines)).encode("utf-8", "surrogateescape"))
    return digest.hexdigest()


CLEAN_TREE = hashlib.sha256(b"").hexdigest()


def _store_time(db: Path, root: Path) -> Optional[int]:
    """The engine's own last indexing time; `sqlite3.Error` when unreadable."""
    conn = search._connect(db)
    try:
        return max((r[2] for r in search._repos(conn, root) if r[2]), default=None)
    finally:
        conn.close()


def indexing_now(root: Path) -> Optional[Dict[str, Any]]:
    """The marker of an indexing run in progress, while its process lives."""
    marker = root / _INDEX_DIR / INDEXING_FILE
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        pid = int(data["pid"])
        started = _iso(marker.stat().st_mtime)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not _process_lives(pid):
        return None
    return {"pid": pid, "startedAt": started}


_ON_WINDOWS = os.name == "nt"
_ERROR_ACCESS_DENIED = 5
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259


def _process_lives(pid: int) -> bool:
    """Whether process `pid` exists and has not exited. Sends nothing to it."""
    if _ON_WINDOWS:
        # On Windows `os.kill(pid, 0)` is not a probe: it sends CTRL_C_EVENT to
        # a live process and fails with a plain OSError for an ended one.
        return _windows_process_lives(pid)
    try:
        os.kill(pid, 0)  # signal 0 on POSIX checks existence and sends nothing
    except ProcessLookupError:
        return False
    except OSError:
        pass  # it lives under another user
    return True


def _kernel32() -> Any:
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    # Handles are pointer-sized: without these declarations ctypes would pass
    # and return them as 32-bit ints and truncate them on 64-bit Windows.
    kernel32.OpenProcess.argtypes = (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong))
    kernel32.GetExitCodeProcess.restype = ctypes.c_int
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.CloseHandle.restype = ctypes.c_int
    return kernel32


def _windows_process_lives(pid: int, kernel32: Any = None,
                           last_error: Optional[Callable[[], int]] = None) -> bool:
    """Ask Windows whether `pid` exists and has not exited, standard library only.

    Access denied means the process lives under another user. Any other failure
    to open it (ERROR_INVALID_PARAMETER for a process that has ended) reads as
    ended, so a stale marker never reads as indexing for ever."""
    import ctypes

    if pid <= 0:
        return False
    kernel32 = _kernel32() if kernel32 is None else kernel32
    last_error = ctypes.get_last_error if last_error is None else last_error  # type: ignore[attr-defined]
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return last_error() == _ERROR_ACCESS_DENIED
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True  # opened but unreadable: it exists, as under another user
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def index_state(root: Path, db: Optional[Path] = None,
                capability: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    """The index as fresh, stale, indexing, unavailable or unknown, with the
    revision it was built at and the times it was created and last refreshed.

    Fresh needs a build recorded at the current commit and a working tree that
    has not changed since; a tree that had uncommitted changes when it was
    indexed is fresh only where the engine is known to index them. Reads only:
    nothing here refreshes the index."""
    db = index_path(root) if db is None else db
    state: Dict[str, Any] = {"path": search._relative(root, db), "present": db.is_file(), "freshness": UNKNOWN,
                             "reason": None, "revision": None, "createdAt": None, "refreshedAt": None}

    def done(freshness: str, reason: str) -> Dict[str, Any]:
        state["freshness"], state["reason"] = freshness, redact(reason)
        return state

    running = indexing_now(root)
    if running is not None:
        return done(INDEXING, f"an indexing run started at {running.get('startedAt') or 'an unknown time'} "
                              "is in progress")
    if not db.is_file():
        return done(UNAVAILABLE, "there is no index; `praukron engine index` builds it")
    try:
        built = _store_time(db, root)
    except sqlite3.Error as error:
        return done(UNAVAILABLE, f"the index cannot be read: {error}")
    record = search.read_build(db)
    state["refreshedAt"] = _iso(built)
    if not built or record.get("indexedAt") != built:
        return done(UNKNOWN, "no revision is recorded for this build of the index")
    commit = record.get("commit")
    state["revision"] = commit if isinstance(commit, str) and commit else None
    state["createdAt"] = record.get("createdAt") if isinstance(record.get("createdAt"), str) else None
    if state["revision"] is None:
        return done(UNKNOWN, "Git could not name the commit when the index was built")
    head = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    head_text = head.decode("utf-8", "replace").strip() if head else ""
    if not head_text:
        return done(UNKNOWN, "Git cannot name the current commit")
    if head_text != state["revision"]:
        return done(STALE, f"built at {state['revision'][:12]}; {head_text[:12]} is checked out")
    recorded = record.get("worktree")
    if not isinstance(recorded, str):
        return done(UNKNOWN, "the state of the working tree was not recorded when the index was built")
    now = worktree_fingerprint(root)
    if now is None:
        return done(UNKNOWN, "Git cannot list the changes in the working tree")
    if now != recorded:
        return done(STALE, "the working tree changed after the index was built")
    if now != CLEAN_TREE:
        known = (capability or {}).get(WORKTREE, {}).get("state")
        if known != SUPPORTED:
            return done(UNKNOWN, "the working tree has uncommitted changes and it is not known "
                                 "whether this engine indexes them")
        return done(FRESH, "built at the current commit, with the uncommitted changes still as they were")
    return done(FRESH, "built at the current commit, and the working tree has no change since")


def capabilities(info: Optional[Mapping[str, Any]]) -> Dict[str, Dict[str, str]]:
    """Incremental indexing, branch isolation and indexing an uncommitted
    working tree, each supported, unsupported or unknown, with how it was
    established. Only an engine build read at its source is known."""
    if not info:
        return {name: {"state": UNKNOWN, "basis": "no graph library was loaded, so no engine build is known"}
                for name in CAPABILITY_NAMES}
    key = (info.get("abi"), info.get("engine_commit"))
    known = KNOWN_ENGINES.get(key)
    if known is None:
        commit = str(info.get("engine_commit") or "an unnamed commit")[:12]
        return {name: {"state": UNKNOWN, "basis": f"engine {commit} with interface {info.get('abi')} has not "
                                                  "been read, and nothing is assumed of it"}
                for name in CAPABILITY_NAMES}
    return {name: dict(known[name]) for name in CAPABILITY_NAMES}


def record_index(root: Path, db: Path, library: Optional[Mapping[str, Any]], head_before: Optional[str],
                 tree_before: Optional[str], existed: bool) -> Optional[Dict[str, Any]]:
    """After `praukron engine index`: the revision, the working tree and the
    times beside the store, in `build.json`.

    The revision and the tree are those seen before the run, kept only when
    they are the same after it. Never fails the index."""
    previous = search.read_build(db)
    record = search.record_build(root, db)
    if record is None:
        return None
    head_after = search.head_commit(root)
    tree_after = worktree_fingerprint(root)
    if head_before != head_after:
        record["commit"] = None
    record["worktree"] = tree_before if tree_before is not None and tree_before == tree_after else None
    created = previous.get("createdAt") if existed else None
    record["createdAt"] = created if isinstance(created, str) else _iso(record.get("indexedAt"))
    if library:
        record["library"] = {k: library.get(k) for k in ("version", "abi", "engine_commit", "schema_version")}
    target = db.parent / search.BUILD_FILE
    try:
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(record) + "\n", encoding="utf-8")
        os.replace(temporary, target)
    except OSError:
        return None
    return record


# Availability -----------------------------------------------------------------


def _search_step(root: Path, db: Path) -> str:
    if search.fts5_missing() is None and db.is_file():
        return search.INDEX
    return search.RIPGREP if search.ripgrep() else search.SCAN


def overview(root: Path, engine_state: Dict[str, Any], db: Optional[Path] = None) -> Dict[str, Any]:
    """The sources in the order they are asked, each available or not with its
    version, the index's freshness and the engine's capabilities.

    `engine_state` says what is known of the graph library: `available`,
    `info` (its own report) and `reason` when it is not available."""
    db = index_path(root) if db is None else db
    info = engine_state.get("info")
    caps = capabilities(info)
    index = index_state(root, db, caps)
    own = f"Praukron {layout.version()}"
    readable = index["present"] and index["freshness"] != UNAVAILABLE
    schema = _schema(db) if readable else None
    rows = []
    for name in ORDER:
        if name == ENGINE:
            available = bool(engine_state.get("available")) and readable
            reason = engine_state.get("reason") or (None if readable else index["reason"])
            version = (f"graph library {info.get('version')}, interface {info.get('abi')}, "
                       f"engine {str(info.get('engine_commit'))[:12]}") if info else None
        elif name == DEFINITIONS:
            available, reason = readable, None if readable else index["reason"]
            version = f"index schema {schema}" if schema else None
        elif name == SEARCH:
            available, reason = True, None
            version = f"{own}, answering from {search.STEP_NAMES[_search_step(root, db)]}"
        else:
            available, reason, version = True, None, own
        row = {"source": name, "order": ORDER.index(name) + 1, "description": DESCRIPTIONS[name],
               "available": available, "version": version, "operations": sorted(SUPPORTS[name])}
        if reason and not available:
            row["reason"] = redact(reason)
        rows.append(row)
    return {"sources": rows, "index": index, "capabilities": caps}


def _schema(db: Path) -> Optional[str]:
    try:
        conn = search._connect(db)
        try:
            row = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return str(row[0]) if row else None


def recorded_engine(root: Path, db: Optional[Path] = None) -> Dict[str, Any]:
    """What the last `praukron engine index` recorded of the graph library, for
    readers that never load it (the dashboard)."""
    db = index_path(root) if db is None else db
    library = search.read_build(db).get("library") if db.is_file() else None
    if isinstance(library, dict) and library.get("abi") is not None:
        return {"available": True, "info": library, "recorded": True}
    return {"available": False, "info": None, "recorded": True,
            "reason": "no graph library is recorded for the index; `praukron engine status` checks it"}


def render_overview(state: Dict[str, Any]) -> List[str]:
    lines = ["Sources, in the order they are asked"]
    width = max(len(name) for name in ORDER)
    for row in state["sources"]:
        mark = "available" if row["available"] else f"unavailable: {row.get('reason') or 'no reason given'}"
        version = f" · {row['version']}" if row.get("version") else ""
        lines.append(f"  {row['order']} {row['source'].ljust(width)}  {mark}{version}")
    index = state["index"]
    lines.append(f"Index           {index['freshness']}: {index['reason']}")
    if index["present"]:
        lines.append(f"  revision      {index['revision'] or 'unknown'} · created {index['createdAt'] or 'unknown'}"
                     f" · refreshed {index['refreshedAt'] or 'unknown'}")
    lines.append("Engine capabilities")
    for name, label in CAPABILITY_NAMES.items():
        cap = state["capabilities"][name]
        lines.append(f"  {label}: {cap['state']} ({cap['basis']})")
    return lines


# Asking one source ------------------------------------------------------------


def _revision(root: Path, db: Path) -> Optional[str]:
    if not db.is_file():
        return None
    try:
        built = _store_time(db, root)
    except sqlite3.Error:
        return None
    record = search.read_build(db)
    commit = record.get("commit") if built and record.get("indexedAt") == built else None
    return commit if isinstance(commit, str) and commit else None


def ask(root: Path, source: str, operation: str, subject: str, *, limit: int = 20,
        engine_api: Any = None, project: Optional[Callable[[], Any]] = None,
        db: Optional[Path] = None) -> Answer:
    """Ask one named source one question. Never raises for a fault in the
    source, and never refreshes an index.

    `engine_api` is the `engine` module, handed in so that only the engine
    command loads the library. `project` loads the chronicle when a source
    reads task-code references."""
    if source not in ORDER:
        raise ValueError(f"unknown source {source!r}; the sources are {', '.join(ORDER)}")
    db = index_path(root) if db is None else db
    revision = _revision(root, db)
    if operation not in SUPPORTS[source]:
        return unsupported(source, operation, subject, indexed_revision=revision)
    try:
        if source in (ENGINE, DEFINITIONS) and intent(root, subject) in (FILE, SYMBOL):
            # A path is checked as a reference path is, though these sources read
            # only the index: one outside the repository is refused (T-CIL-SEC-01).
            from . import refs

            refs.parse_target(subject.replace("\\", "/"), root)
        if source == ENGINE:
            return _ask_engine(root, engine_api, operation, subject, limit, db, revision)
        if source == DEFINITIONS:
            return _ask_definitions(root, subject, limit, db, revision)
        if source in (AGENT, REFERENCES):
            return _ask_references(project, source, subject, limit, revision, root)
        return _ask_search(root, subject, limit, db, revision)
    except Exception as error:  # a fault in a source never ends the command
        return normalize(source, operation, subject, status=UNAVAILABLE, indexed_revision=revision,
                         diagnostics=[f"{source} failed: {_one_line(error)}"])


def _one_line(text: object) -> str:
    line = " ".join(str(text).split())
    return line if len(line) <= 400 else line[:399] + "…"


def _ask_engine(root: Path, api: Any, operation: str, subject: str, limit: int, db: Path,
                revision: Optional[str]) -> Answer:
    def failed(status: str, reason: str, info: Optional[Mapping[str, Any]] = None) -> Answer:
        return normalize(ENGINE, operation, subject, status=status, engine=info, indexed_revision=revision,
                         diagnostics=[reason])

    if api is None:
        return failed(ABSENT, "no graph library is present")
    where = api.locate(root)
    if where.missing:
        return failed(LOAD_FAILED, where.missing)
    if not where.present:
        return failed(ABSENT, "no graph library is present; Praukron works without it")
    try:
        library = api.load(where.path)
    except Exception as error:
        return failed(LOAD_FAILED, _one_line(error))
    if not db.is_file():
        return failed(UNAVAILABLE, "there is no index; `praukron engine index` builds it", library.info)
    request: Dict[str, Any] = {"op": _ENGINE_OPS[operation], "symbol": subject}
    if operation == REFERENCES_OP:
        request["limit"] = limit + 1  # one more than shown, so that a cut is seen
    try:
        with library.open(db) as store:
            result = store.call(request)
    except Exception as error:
        return failed(CALL_FAILED, _one_line(error), library.info)
    items = result if isinstance(result, list) else ([] if result in (None, {}) else [result])
    return normalize(ENGINE, operation, subject, items, limit=limit, engine=library.info,
                     indexed_revision=revision)


def _ask_definitions(root: Path, subject: str, limit: int, db: Path, revision: Optional[str]) -> Answer:
    if not db.is_file():
        return normalize(DEFINITIONS, DEFINITION, subject, status=UNAVAILABLE, indexed_revision=revision,
                         diagnostics=["there is no index; `praukron engine index` builds it"])
    name = subject.rpartition("#")[2] or subject
    leaf = name.replace("::", ".").rpartition(".")[2]
    conn = search._connect(db)
    try:
        rows = conn.execute(
            "SELECT f.path, s.name, s.qname, s.kind, s.start_line, s.end_line FROM symbols s "
            "JOIN files f ON f.id = s.file_id WHERE s.name = ? ORDER BY f.path, s.start_line", (leaf,)).fetchall()
    finally:
        conn.close()
    items = [{"path": r[0], "name": r[1], "qname": r[2], "kind": r[3], "lines": [r[4], r[5]]} for r in rows
             if leaf == name or r[2].replace("::", ".").endswith(name.replace("::", "."))]
    return normalize(DEFINITIONS, DEFINITION, subject, items, limit=limit, indexed_revision=revision,
                     basis="every definition of that name the index holds was read; the index may be stale")


def _ask_references(project: Optional[Callable[[], Any]], source: str, subject: str, limit: int,
                    revision: Optional[str], root: Optional[Path] = None) -> Answer:
    from . import compile as compiler, refs

    if project is None:
        raise ValueError("the chronicle is needed to read task-code references")
    loaded = project()
    references = compiler.compiled_references(loaded)
    task = loaded.task(subject)
    if task is not None:
        found = [r for r in references if r.task == task.id]
    elif DECISION_ID.fullmatch(subject):
        # A decision's code is the code of the tasks it governs or affects.
        governed = {t.id for t in loaded.tasks if subject in (t.decisions or [])}
        decision = next((d for d in loaded.decisions if d.id == subject), None)
        if decision is not None:
            governed.update(a for a in decision.affects or [] if loaded.task(a) is not None)
        found = [r for r in references if r.task in governed]
    else:
        path, symbol = refs.parse_target(subject, root)
        found = [r for r in references if r.artifact is not None and r.repository is None and r.path == path
                 and (symbol is None or r.symbol == symbol)]
    if source == AGENT:
        found = [r for r in found if r.provenance == "agent"]
    items = [refs.entry(r) for r in found]
    basis = ("every reference recorded in the chronicle was read" if source == REFERENCES
             else "every reference an agent recorded in the chronicle was read")
    return normalize(source, REFERENCES_OP, subject, items, limit=limit, basis=basis, indexed_revision=None)


def _ask_search(root: Path, subject: str, limit: int, db: Path, revision: Optional[str]) -> Answer:
    answer = search.search(root, db, subject, limit=limit)
    found = answer.results
    basis = None
    if answer.source in (search.RIPGREP, search.SCAN):
        basis = ("the files as they are now were read in full, apart from hidden files and files Git ignores")
    notes = [f"{u['step']}: {u['reason']}" for u in answer.unavailable]
    result = normalize(SEARCH, SEARCH_OP, subject, found, basis=basis,
                       indexed_revision=revision if answer.source == search.INDEX else None, diagnostics=notes)
    if answer.total > len(found):
        result.truncated, result.completeness, result.basis = True, PARTIAL, None
    return result


def render_answer(answer: Answer) -> str:
    return _render_answer(answer.as_dict())


def _render_answer(data: Dict[str, Any]) -> str:
    lines =[f"{data['source']} · {data['operation']} {data['subject']}: {data['status']}"]
    if data["engineCommit"]:
        lines.append(f"  engine {data['engineCommit'][:12]} · interface {data['interfaceVersion']}")
    lines.append(f"  indexed revision {data['indexedRevision'] or 'none'} · {data['completeness']}"
                 + (f" ({data['completenessBasis']})" if data["completenessBasis"] else "")
                 + (" · truncated" if data["truncated"] else ""))
    for item in data["items"]:
        lines.append(f"  - {json.dumps(item, ensure_ascii=False, sort_keys=True)}")
    for note in data["diagnostics"]:
        lines.append(f"  ! {note}")
    return "\n".join(lines) + "\n"


# Routing ----------------------------------------------------------------------

# What a question names.
TASK, DECISION, FILE, SYMBOL, STRUCTURAL = "task", "decision", "file", "symbol", "structural"
INTENTS = (TASK, DECISION, FILE, SYMBOL, STRUCTURAL)
_TASK_ID = re.compile(r"T-[A-Za-z0-9.\-]*[A-Za-z0-9]")

# Why a source was left, or that it answered.
ANSWERED = "answered"
LEFT_UNSUPPORTED, LEFT_UNAVAILABLE, LEFT_ERROR = "unsupported", "unavailable", "error"
LEFT_STALE, LEFT_INDEXING, LEFT_INCOMPATIBLE = "stale", "indexing", "incompatible"
LEFT_EMPTY, LEFT_PARTIAL = "empty", "partial"
# A fallback search that found something, kept out of the answer because an
# earlier source answered the operation asked, in part.
NOT_CHOSEN = "not-chosen"
REASONS = (ANSWERED, LEFT_UNSUPPORTED, LEFT_UNAVAILABLE, LEFT_ERROR, LEFT_STALE, LEFT_INDEXING,
           LEFT_INCOMPATIBLE, LEFT_EMPTY, LEFT_PARTIAL, NOT_CHOSEN)

# Why an answer is partial.
NO_MATCH = "no artifact matches the symbol or path the query named"
INCOMPLETE = "the source says its answer is incomplete"
UNRESOLVED_EDGE = "a relationship in it is unresolved"

NOT_USED = "graph data was not used"

# Keys under which an answer nests further artifacts (the engine's call trees
# and references, and the shapes of the other sources).
_NESTED = ("roots", "children", "targets", "refs", "results", "items")
_NAME_KEYS = ("qname", "qualifiedName", "symbol", "name")
_PATH_KEYS = ("path", "file")
_FILE_LEVEL = "<file level>"


def intent(root: Path, subject: str) -> str:
    """What `subject` names: a task id, a decision id, a file path, an exact
    `path#symbol`, or anything else (a bare symbol or words), which is
    structural. Reads nothing but whether the path is a file."""
    if _TASK_ID.fullmatch(subject):
        return TASK
    if DECISION_ID.fullmatch(subject):
        return DECISION
    target = subject.replace("\\", "/")
    path, mark, symbol = target.partition("#")
    if mark:
        return SYMBOL if path.strip() and symbol.strip() else STRUCTURAL
    if "/" in target:
        return FILE
    try:
        return FILE if target.strip() and (root / target).is_file() else STRUCTURAL
    except (OSError, ValueError):
        return STRUCTURAL


def _dicts(value: Any):
    """Every mapping in `value`, nested ones included."""
    if isinstance(value, dict):
        yield value
        for inner in value.values():
            yield from _dicts(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _dicts(inner)


def _is_artifact(item: Any) -> bool:
    if not isinstance(item, dict):
        return item is not None
    return any(isinstance(item.get(k), (str, int)) and item.get(k) != ""
               for k in _NAME_KEYS + _PATH_KEYS + ("id", "external"))


def artifacts(items: Sequence[Any]) -> List[Any]:
    """The artifacts of an answer: each item that names code, and those nested
    in it, such as the roots and children of a call tree or the targets and
    sites of references. A wrapper that names nothing is not one."""
    found: List[Any] = []
    for item in items:
        if isinstance(item, dict):
            if _is_artifact(item):
                found.append(item)
            for key in _NESTED:
                if isinstance(item.get(key), list):
                    found.extend(artifacts(item[key]))
        elif item is not None:
            found.append(item)
    return found


def artifact_key(item: Any) -> str:
    """One artifact's identity, so that what a later source adds can be told."""
    if not isinstance(item, dict):
        return json.dumps(item, sort_keys=True, default=str)
    if isinstance(item.get("id"), str) and item["id"]:
        return item["id"]
    path = next((item[k] for k in _PATH_KEYS if isinstance(item.get(k), str) and item[k]), "")
    name = next((item[k] for k in _NAME_KEYS + ("external", "from") if isinstance(item.get(k), str) and item[k]), "")
    line = item.get("line", item.get("start_line", item.get("lines")))
    if isinstance(line, list):  # [start, end]: the start, as other sources name a line
        line = line[0] if line else None
    if not (path or name):
        return json.dumps(item, sort_keys=True, default=str)
    return f"{str(path).replace(chr(92), '/')}#{name}" + (f":{line}" if line not in (None, "") else "")


def _matches(item: Any, subject: str, source: str) -> bool:
    wanted = subject.replace("::", ".").replace("\\", "/").strip()
    if not isinstance(item, dict):
        return str(item) == subject
    for key in _NAME_KEYS:
        value = item.get(key)
        if isinstance(value, str):
            value = value.replace("::", ".")
            if value == wanted or value.endswith("." + wanted):
                return True
    for key in _PATH_KEYS:
        value = item.get(key)
        if isinstance(value, str):
            value = value.replace("\\", "/")
            if value == wanted or value.endswith("/" + wanted):
                return True
    if source == SEARCH:  # a search matches words, not identities
        text = " ".join(str(item.get(k) or "") for k in ("name", "qualifiedName", "path", "text")).lower()
        return any(word.lower() in text for word in search._words(subject))
    return False


def _unresolved(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    external = item.get("external")
    return ((isinstance(external, str) and bool(external) and external != _FILE_LEVEL)
            or ("to" in item and item["to"] is None) or item.get("resolved") is False
            or item.get("unresolved") is True)


def _says_incomplete(answer: Answer) -> bool:
    if answer.completeness == PARTIAL or answer.truncated:
        return True
    for item in _dicts(answer.items):
        if item.get("truncated") is True or item.get("incomplete") is True or item.get("complete") is False:
            return True
        more = item.get("more")
        if isinstance(more, int) and not isinstance(more, bool) and more > 0:
            return True
        total, sites = item.get("total"), item.get("refs")
        if isinstance(total, int) and isinstance(sites, list) and total > len(sites):
            return True
    return False


def partial_reasons(answer: Answer, found: Sequence[Any], subject: str) -> List[str]:
    """Why a non-empty answer is partial; none when it is whole."""
    reasons = []
    if not any(_matches(item, subject, answer.source) for item in found):
        reasons.append(NO_MATCH)
    if _says_incomplete(answer):
        reasons.append(INCOMPLETE)
    if any(_unresolved(item) for item in found):
        reasons.append(UNRESOLVED_EDGE)
    return reasons


def _library_info(root: Path, api: Any) -> Optional[Mapping[str, Any]]:
    if api is None:
        return None
    try:
        where = api.locate(root)
        if where.missing or not where.present:
            return None
        return api.load(where.path).info
    except Exception:  # `ask` reports the fault when the engine is asked
        return None


def _graph_gate(root: Path, db: Path, api: Any, state: Dict[str, Any]) -> Optional[tuple]:
    """Why the index cannot be used, as (reason, detail); None when it can.
    Reads the index's freshness and schema once per walk; refreshes nothing."""
    if "index" not in state:
        info = _library_info(root, api) or recorded_engine(root, db).get("info")
        state["info"] = info if isinstance(info, Mapping) else None
        state["index"] = index_state(root, db, capabilities(state["info"]))
        state["schema"] = _schema(db) if db.is_file() else None
    index = state["index"]
    freshness = index["freshness"]
    if freshness == STALE:
        return LEFT_STALE, index["reason"]
    if freshness == INDEXING:
        return LEFT_INDEXING, index["reason"]
    if freshness == UNAVAILABLE:
        return LEFT_UNAVAILABLE, index["reason"]
    expected = (state["info"] or {}).get("schema_version")
    if expected is not None and state["schema"] is not None and str(expected) != str(state["schema"]):
        return LEFT_INCOMPATIBLE, (f"the index has schema {state['schema']}; the graph library reads "
                                   f"schema {expected}")
    return None


def _step(source: str, operation: str) -> Dict[str, Any]:
    return {"source": source, "order": ORDER.index(source) + 1, "operation": operation, "called": False,
            "status": None, "reason": None, "detail": None, "latencyMs": 0.0, "outputBytes": 0,
            "total": 0, "added": 0, "addedArtifacts": []}


def _measure(step: Dict[str, Any], answer: Answer, elapsed: float, seen: Dict[str, None],
             limit: int) -> List[Any]:
    step["called"], step["status"] = True, answer.status
    step["latencyMs"] = round(max(elapsed, 0.0) * 1000, 3)
    step["outputBytes"] = (len(json.dumps(answer.items, ensure_ascii=False, default=str).encode("utf-8"))
                           if answer.items else 0)
    found = artifacts(answer.items)
    keys = list(dict.fromkeys(artifact_key(item) for item in found))
    new = [key for key in keys if key not in seen]
    seen.update((key, None) for key in new)
    step["total"], step["added"], step["addedArtifacts"] = len(keys), len(new), new[:limit]
    if answer.status != OK:
        step["reason"] = LEFT_ERROR if answer.status == CALL_FAILED else LEFT_UNAVAILABLE
        step["detail"] = "; ".join(answer.diagnostics) or None
    return found


def route(root: Path, operation: str, subject: str, *, limit: int = 20, engine_api: Any = None,
          project: Optional[Callable[[], Any]] = None, db: Optional[Path] = None,
          clock: Callable[[], float] = time.perf_counter) -> Dict[str, Any]:
    """Choose the source of an answer, and say how it was chosen.

    A task id, a decision id, a file path or an exact `path#symbol` is answered
    from the records and the task-code references; the graph is not asked.
    Anything else walks the sources in the decided order. A source that lacks
    the operation, cannot be used, fails, reads a stale or incompatible index,
    or finds nothing is left and the next is asked; the built-in search is the
    last, asked to search. A non-empty answer that matches what was named,
    says it is whole and leaves no relationship unresolved ends the walk; any
    other non-empty answer is partial and the walk goes on. When the operation
    is not a search and an earlier source answered it in part, the search the
    walk ends on is recorded but not chosen: the first partial answer stays
    the answer, since a search does not answer the operation. Each source asked
    is recorded with why it was left, its latency, its output size and the
    artifacts it added. Never raises for a fault in a source and never
    refreshes an index."""
    if operation not in OPERATIONS:
        raise ValueError(f"unknown operation {operation!r}; the operations are {', '.join(OPERATIONS)}")
    db = index_path(root) if db is None else db
    loaded: Dict[str, Any] = {}

    def chronicle() -> Any:
        if "project" not in loaded:
            loaded["project"] = project()  # type: ignore[misc]
        return loaded["project"]

    reader = None if project is None else chronicle
    kind = intent(root, subject)
    result: Dict[str, Any] = {
        "routed": True, "operation": operation, "subject": subject, "intent": kind, "order": list(ORDER),
        "steps": [], "answeredBy": None, "partial": False, "partialReasons": [], "graphAsked": False,
        "graphUsed": False, "note": None, "answer": None,
    }
    steps: List[Dict[str, Any]] = result["steps"]
    seen: Dict[str, None] = {}
    if kind != STRUCTURAL:
        target = subject if kind in (TASK, DECISION) else subject.replace("\\", "/")
        step = _step(REFERENCES, REFERENCES_OP)
        started = clock()
        try:
            answer = _ask_references(reader, REFERENCES, target, limit, None, root)
        except Exception as error:  # a fault in a source never ends the command
            answer = normalize(REFERENCES, REFERENCES_OP, target, status=UNAVAILABLE,
                               diagnostics=[f"{REFERENCES} failed: {_one_line(error)}"])
        found = _measure(step, answer, clock() - started, seen, limit)
        if answer.status == OK:
            step["reason"] = ANSWERED if found else LEFT_EMPTY
        steps.append(step)
        result.update(answeredBy=REFERENCES if found and answer.status == OK else None,
                      answer=answer.as_dict(), record=_record(reader, kind, target),
                      note=f"a {kind} is answered from the records and task-code references; "
                           f"the graph was not asked, so {NOT_USED}")
        return result

    state: Dict[str, Any] = {}
    chosen: Optional[Answer] = None
    first_partial: Optional[tuple] = None
    last: Optional[Answer] = None
    for source in ORDER:
        op = SEARCH_OP if source == SEARCH else operation  # the last resort searches
        step = _step(source, op)
        steps.append(step)
        if op not in SUPPORTS[source]:
            step.update(status=UNSUPPORTED, reason=LEFT_UNSUPPORTED,
                        detail=unsupported(source, op, subject).diagnostics[0])
            continue
        if source in GRAPH:
            try:
                gate = _graph_gate(root, db, engine_api, state)
            except Exception as error:  # reading the index's state never ends the command
                gate = (LEFT_ERROR, _one_line(error))
            if "index" in state:
                step["freshness"] = state["index"]["freshness"]
            if gate is not None:
                step.update(status=UNAVAILABLE, reason=gate[0], detail=redact(gate[1]))
                continue
            result["graphAsked"] = True
        started = clock()
        answer = ask(root, source, op, subject, limit=limit, engine_api=engine_api, project=reader, db=db)
        found = _measure(step, answer, clock() - started, seen, limit)
        last = answer
        if answer.status != OK:
            continue
        if not found:
            step["reason"] = LEFT_EMPTY
            continue
        why = partial_reasons(answer, found, subject)
        if op != operation and first_partial is not None:
            # The fallback search does not answer the operation an earlier source answered in part.
            step.update(reason=NOT_CHOSEN, detail=(
                f"{first_partial[0].source} answered {operation} in part; a search does not answer it"))
            continue
        if why:
            step.update(reason=LEFT_PARTIAL, detail="; ".join(why))
            step["partialBecause"] = why
            if first_partial is None:
                first_partial = (answer, why)
            continue
        step["reason"] = ANSWERED
        chosen = answer
        break

    if chosen is not None:
        final: Optional[Answer] = chosen
    elif first_partial is not None:
        final = first_partial[0]
        result.update(partial=True, partialReasons=list(first_partial[1]))
    else:
        final = last
    answered = final.source if final is not None and (chosen is not None or first_partial is not None) else None
    result.update(answeredBy=answered, graphUsed=answered in GRAPH,
                  answer=final.as_dict() if final is not None else None)
    if answered == SEARCH:
        result["note"] = f"{NOT_USED}: no graph source answered, so the built-in search answered"
    elif answered is None:
        result["note"] = f"{NOT_USED}: no source answered"
    elif answered not in GRAPH:
        result["note"] = f"{NOT_USED}: no graph source answered, so {answered} answered"
    return result


def _record(reader: Optional[Callable[[], Any]], kind: str, target: str) -> Optional[Dict[str, Any]]:
    """The task or decision a question names, as its record states it."""
    if reader is None or kind not in (TASK, DECISION):
        return None
    try:
        loaded = reader()
        if kind == TASK:
            found = loaded.task(target)
        else:
            found = next((d for d in loaded.decisions if d.id == target), None)
    except Exception:  # the answer already carries the fault
        return None
    if found is None:
        return {"kind": kind, "id": target, "missing": True}
    return {"kind": kind, "id": found.id, "title": found.title, "status": found.status}


def render_route(result: Dict[str, Any]) -> str:
    head = f"Routed {result['operation']} {result['subject']} · {result['intent']}: "
    if result["answeredBy"]:
        head += f"answered by {result['answeredBy']}" + (" (partial)" if result["partial"] else "")
    else:
        head += "no source answered"
    lines = [head]
    record = result.get("record")
    if record and not record.get("missing"):
        lines.append(f"  {record['id']} {record['title']} · {record['status']}")
    width = max(len(name) for name in ORDER)
    for step in result["steps"]:
        line = f"  {step['order']} {step['source'].ljust(width)}  {step['reason']}"
        if step.get("detail"):
            line += f": {step['detail']}"
        if step["called"]:
            line += (f" · {step['latencyMs']} ms · {step['outputBytes']} B · {step['total']} artifacts, "
                     f"{step['added']} added")
        lines.append(line)
    if result["note"]:
        lines.append(f"  {result['note']}")
    text = "\n".join(lines) + "\n"
    if result["answer"] is not None:
        text += _render_answer(result["answer"])
    return text
