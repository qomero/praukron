"""The one governed write into the chronicle: appending the owner's responses.

`RESPONSES.md` is the owner's words, append-only (ADR-054). This module is the
only code that writes it, and the dashboard's write-back goes through it too
(ADR-055). A write is checked before it happens, made atomically, validated
after it lands, and undone byte for byte if it introduced an error. Nothing
else in the chronicle is touched; compiled views are refreshed afterwards.
"""

from __future__ import annotations

import datetime as _dt
import ctypes
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

from . import compile as compiler
from .layout import AUTHORITY_DIR, COMPILED_DIR
from .model import GITHUB_LOGIN, RESPONSE_ACTIONS, RESPONSE_STATUS, TYPED_VIA, VERIFY

FILE = "RESPONSES.md"
HEADER = (
    "# Owner responses\n\n"
    "What the owner said, verbatim. Append-only: an agent never edits, reorders,\n"
    "normalizes, or clears an entry.\n"
)
_LOCK = "respond.lock"
_STALE_SECONDS = 60
_STAGING: ContextVar[dict[Path, Path] | None] = ContextVar("replacement_staging", default=None)


class RespondError(Exception):
    """A response was refused, or a write failed and was undone."""


def identity() -> str:
    """Return the active GitHub CLI login, or refuse an unauthenticated write."""
    gh = shutil.which("gh")
    if gh is None:
        raise RespondError("the GitHub CLI is not installed: a response records who gave it as the "
                           "active `gh` login (install gh and run `gh auth login`)")
    try:
        result = subprocess.run([gh, "api", "user", "--jq", ".login"], capture_output=True,
                                text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as failure:
        raise RespondError(f"could not ask gh who is logged in: {failure}") from failure
    login = result.stdout.strip()
    if result.returncode != 0 or not GITHUB_LOGIN.match(login):
        raise RespondError("no GitHub login: run `gh auth login`; a response records who gave it "
                           "as the active `gh` login")
    return login


@dataclass(frozen=True)
class Lock:
    """The lock identity this process created."""

    path: Path
    pid: int
    token: str

    def release(self) -> None:
        try:
            owner = self.path.read_text(encoding="utf-8").strip().split()
        except FileNotFoundError:
            return
        if owner == [str(self.pid), self.token]:
            self.path.unlink(missing_ok=True)


@dataclass
class Item:
    target: str
    action: str
    text: str


def _pid_alive(pid: int) -> bool:
    """Whether a process still owns a valid lock PID."""
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.CloseHandle.restype = wintypes.BOOL
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5  # ERROR_ACCESS_DENIED: it is still running.
    try:
        code = wintypes.DWORD()
        return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
    finally:
        kernel32.CloseHandle(handle)


def _owner(path: Path) -> tuple[int, str] | None:
    try:
        pid, token = path.read_text(encoding="utf-8").strip().split()
        return int(pid), token
    except (FileNotFoundError, OSError, UnicodeDecodeError, ValueError):
        return None


def _lock(root: Path) -> Lock:
    """An exclusive lock beside the compiled views, never inside the chronicle."""
    directory = root / COMPILED_DIR
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / _LOCK
    deadline = time.monotonic() + 10
    while True:
        pid, token = os.getpid(), secrets.token_hex(16)
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            try:
                os.write(handle, f"{pid} {token}\n".encode())
                os.fsync(handle)
            finally:
                os.close(handle)
            return Lock(path, pid, token)
        except FileExistsError:
            try:
                owner = _owner(path)
                stale = time.time() - path.stat().st_mtime > _STALE_SECONDS
                if owner is not None and not _pid_alive(owner[0]):
                    path.unlink()
                    continue
                if owner is None and stale:
                    path.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise RespondError("another write is in progress; try again")
            time.sleep(0.05)


def recover_archive(root: Path) -> bool:
    """Compatibility name for recovery of any interrupted write."""
    from .mutate import recover_write

    return recover_write(root)


@contextmanager
def _staging_paths(paths: dict[Path, Path]):
    """Use only staging names already persisted in the transaction's recovery record."""
    token = _STAGING.set(paths)
    try:
        yield
    finally:
        _STAGING.reset(token)


def _replace(path: Path, data: bytes) -> None:
    """Write through a temporary file in the same directory, then swap it in."""
    temporary = (_STAGING.get() or {}).get(path.resolve())
    if temporary is None:
        handle, temporary = tempfile.mkstemp(prefix=".respond-", dir=path.parent)
    else:
        handle = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise


def _entry(number: int, item: Item, by: str, date: str, via: str, delegated=None) -> str:
    quoted = "\n".join(f"> {line}" if line else ">" for line in item.text.split("\n"))
    extra = ""
    if delegated is not None:
        # Who acted, on whose authority and under which grant: never the owner's own VERIFY.
        delegate, grant = delegated
        extra = (f"- Delegate: {delegate}\n- On authority of: {grant.granted_by}\n"
                 f"- Grant: {grant.id}\n")
    return (f"\n## R-{number}: {item.target} {item.action}\n- By: {by}\n- Date: {date}\n"
            f"- Via: {via}\n{extra}\n{quoted}\n")


def _breaks(value: str, allowed: str = "") -> bool:
    """Whether a value holds a character a reader could take as a line break, or any
    other control character: str.splitlines() and the parser split on more than LF."""
    return any(unicodedata.category(c) in ("Cc", "Zl", "Zp") and c not in allowed for c in value)


def _check(project, items: list[Item], verify: bool, delegate: str | None = None,
           date: str | None = None) -> dict:
    """Refuse what may not be recorded; returns the grant each delegated VERIFY rests on."""
    grants: dict = {}
    if delegate is not None:
        from .authority import AuthorityError, check_delegated_verify

        for item in items:
            if item.action != VERIFY:
                raise RespondError("--delegate applies only to VERIFY")
            task = project.task(item.target)
            if task is None or not task.owner_held:
                raise RespondError(f"VERIFY applies only to an Authority: owner task, not {item.target}")
            try:
                grants[item.target] = check_delegated_verify(project, task, delegate, date)
            except AuthorityError as error:
                raise RespondError(str(error)) from error
        verify = True
    for item in items:
        if item.action not in RESPONSE_ACTIONS:
            raise RespondError(f"{item.action} is not one of {', '.join(RESPONSE_ACTIONS)}")
        if item.action == VERIFY:
            task = project.task(item.target)
            if task is None or not task.owner_held:
                raise RespondError(f"VERIFY applies only to an Authority: owner task, not {item.target}")
            if not verify:
                raise RespondError("VERIFY is recorded only interactively: from `praukron dashboard --serve` "
                                   "or `praukron respond` at a terminal, never by an agent")
        if item.target.startswith("A-"):
            if project.assumption(item.target) is None:
                raise RespondError(f"{item.target} is not an assumption in ASSUMPTIONS.md")
        elif item.target.startswith("T-"):
            if project.task(item.target) is None:
                raise RespondError(f"{item.target} is not a task in TASKS.md")
            if item.action in RESPONSE_STATUS:
                raise RespondError(f"{item.action} applies to assumptions; a task takes GUIDE")
        else:
            raise RespondError(f"{item.target} is neither an assumption nor a task")
        if not item.text.strip():
            raise RespondError(f"the response to {item.target} has no text")
    return grants


def _decision_text(root: Path, decision) -> str:
    """An ADR's `Decision`: its `- Decision:` field, or else its `## Decision` section."""
    from .parse import _fields

    try:
        text = (root / AUTHORITY_DIR / decision.source.file).read_text(encoding="utf-8")
    except OSError:
        return ""
    field = (_fields(text).get("Decision") or "").strip()
    if field:
        return field
    section = re.search(r"(?ms)^## Decision[ \t]*\n(.*?)(?=^## |\Z)", text)
    return " ".join(section.group(1).split()) if section else ""


def grilling_preview(root: Path, target: str) -> list[str] | None:
    """What the owner reads before typing the answer to a grilling ticket.

    Returns None when the target is not a grilling ticket, so `--confirm`
    behaves as it always did. Refuses, writing nothing, unless the ticket is
    WIP and at least one proposed ADR names it in `Affects`; otherwise returns
    the lines to print: the ticket's title and each such ADR's id, title and
    Decision."""
    project = compiler.load(root)
    task = project.task(target.strip())
    if task is None or task.ticket != "grilling":
        return None
    if task.status != "WIP":
        raise RespondError(f"{task.id} is {task.status}, not WIP: the ticket must be claimed first; "
                           "nothing was recorded")
    pattern = rf"(?<![A-Za-z0-9-]){re.escape(task.id)}(?![A-Za-z0-9])"
    proposed = [d for d in project.decisions
                if d.status.strip().upper().startswith("PROPOSED")
                and any(re.search(pattern, item) for item in d.affects)]
    if not proposed:
        raise RespondError(f"no ADR with Status: PROPOSED names {task.id} in Affects: record the recommended "
                           "answers as a proposed ADR first; nothing was recorded")
    lines = [f"{task.id}: {task.title}"]
    for decision in proposed:
        lines.append(f"{decision.id}: {decision.title}")
        lines.append(f"  Decision: {_decision_text(root, decision) or 'not stated'}")
    return lines


def _errors(project) -> set[tuple[str, str, str]]:
    from .mutate import _errors as errors

    return errors(project)


def refresh(root: Path) -> None:
    """Recompile every view after recording the owner's response."""
    from .mutate import refresh as refresh_views

    refresh_views(root)


def append(root: Path, items: list[Item], via: str = "cli", date: str | None = None,
           recompile: bool = True, verify: bool = False, approve_only: bool = False,
           delegate: str | None = None, typed: bool = False) -> list[str]:
    """Append every item as one batch, or none of them. Returns the new ids.

    With `delegate`, each item is a VERIFY an agent records on the owner's
    authority: refused unless a grant of `verify` in AUTHORITY.md covers the
    task and names that agent, and never when that agent built the task.

    `typed` is set only by `praukron respond` at a terminal after the owner
    typed the target to confirm; only then may `via` be the typed
    confirmation that closes a grilling ticket (TYPED_VIA)."""
    if not items:
        raise RespondError("nothing to record")
    for name, value in (("--via", via), ("--delegate", delegate), ("--date", date)):
        if value is not None and _breaks(value):
            raise RespondError(f"{name} must be one line without control characters")
    for item in items:
        if _breaks(item.target) or _breaks(item.action):
            raise RespondError("a target and an action are one line without control characters")
        # A CRLF ends a line as LF does when the file is read; nothing else may end one.
        if _breaks(item.text.replace("\r\n", "\n"), allowed="\n\t"):
            raise RespondError(f"the response to {item.target.strip()} holds a control character or a line "
                               "break other than a newline; nothing was recorded")
    if " ".join(via.split()).lower() == TYPED_VIA and not (typed and delegate is None):
        raise RespondError(f"Via '{TYPED_VIA}' is recorded only by `praukron respond <task> GUIDE --confirm` "
                           "at a terminal, never relayed or piped")
    items = [Item(i.target.strip(), i.action.strip().upper(), i.text.rstrip("\n")) for i in items]
    if delegate is not None and date not in (None, _dt.date.today().isoformat()):
        raise RespondError("a delegated VERIFY is dated today: --date is not accepted with --delegate")
    date = date or _dt.date.today().isoformat()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise RespondError(f"{date} is not a YYYY-MM-DD date")
    lock = _lock(root)
    try:
        if recover_archive(root):
            raise RespondError("an interrupted archive was rolled back; try again")
        project = compiler.load(root)
        if approve_only:
            from .mission import approval_actions

            eligible = approval_actions(compiler.as_json(project))
            seen = set()
            for item in items:
                if eligible.get(item.target) != item.action or item.target in seen:
                    raise RespondError(f"{item.target}: no longer available for approval; reload Review. Nothing was recorded.")
                seen.add(item.target)
        if delegate is not None:
            delegate = delegate.strip()
            via = f"delegate ({via})"
        grants = _check(project, items, verify, delegate, date)
        by = identity()
        if approve_only and not project.is_owner(by):
            for item in items:
                if item.action == VERIFY:
                    raise RespondError(f"{item.target}: verification requires a GitHub login named in Owners. Nothing was recorded.")
        before = _errors(project)
        path = root / AUTHORITY_DIR / FILE
        existed = path.is_file()
        original = path.read_bytes() if existed else None
        text = original.decode() if original is not None else HEADER
        if not text.endswith("\n"):
            text += "\n"
        start = max([int(r.id.split("-")[1]) for r in project.responses] or [0]) + 1
        ids = [f"R-{start + n}" for n in range(len(items))]
        text += "".join(_entry(start + n, item, by, date, via,
                               (delegate, grants[item.target]) if delegate is not None else None)
                        for n, item in enumerate(items))
        try:
            _replace(path, text.encode())
        except OSError as failure:
            # The swap is atomic: a failed write leaves the file as it was.
            raise RespondError(f"nothing was recorded: {failure}") from failure
        try:
            introduced = _errors(compiler.load(root)) - before
        except Exception as failure:  # the new text does not even parse
            introduced = {("unreadable", FILE, str(failure))}
        if introduced:
            if existed:
                _replace(path, original)
            elif path.exists():
                path.unlink()
            detail = "; ".join(f"{code}: {message}" for code, _, message in sorted(introduced))
            raise RespondError(f"nothing was recorded: {detail}")
    finally:
        lock.release()
    if recompile:
        refresh(root)
    return ids


__all__ = ["FILE", "Item", "RespondError", "append", "recover_archive", "refresh"]
