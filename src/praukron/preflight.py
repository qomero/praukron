"""A read-only check before an agent starts on a task.

`praukron preflight <task>` reads the working chronicle and, with `--base`,
the chronicle as Git holds it at a revision. It never writes: not the
chronicle, not the compiled views, not the index, not a cache. Every reason it
finds is reported in one run. It does not detect a live session in a worktree.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from types import MappingProxyType

from . import compile as compiler
from .layout import AUTHORITY_DIR
from .model import Project
from .parse import ParseError
from .snapshot import Snapshot

ROLES = ("builder", "reviewer")
CODES = (
    "unknown-task", "no-contract", "unreadable-at-base",
    "task-done", "task-withdrawn", "dependency-not-done",
    "no-brief", "unknown-brief", "brief-closed", "brief-other-task",
    "criterion-differs",
)


class PreflightError(Exception):
    """A run that cannot be checked at all, as opposed to a refusal."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Result:
    task: str
    role: str
    base: str | None
    reasons: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.reasons

    def refuse(self, code: str, message: str, **detail) -> None:
        self.reasons.append({"code": code, "message": message, **detail})

    def as_json(self) -> dict:
        return {"ok": self.ok, "task": self.task, "role": self.role, "base": self.base,
                "reasons": self.reasons, "notes": self.notes}


def _git(cwd: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    # Optional locks off: a read must not refresh the index on the way.
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0"}
    try:
        return subprocess.run(["git", *args], cwd=cwd, input=stdin, capture_output=True, env=env, check=False)
    except FileNotFoundError:
        raise PreflightError("no-git", "--base needs Git, and no git command was found") from None


def _base_snapshot(root: Path, revision: str) -> tuple[str, Snapshot | None]:
    """The commit `revision` names and the chronicle at it, or None when Git does not track it there."""
    inside = _git(root, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.strip() != b"true":
        raise PreflightError("not-a-work-tree", f"--base needs a Git work tree, and {root} is not in one")
    commit = _git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}")
    if commit.returncode != 0:
        raise PreflightError("unknown-revision", f"unknown revision: {revision}")
    oid = commit.stdout.decode().strip()
    prefix = _git(root, "rev-parse", "--show-prefix").stdout.decode().strip()
    authority = f"{prefix}{AUTHORITY_DIR}"
    listing = _git(root, "ls-tree", "-r", "-z", "--full-tree", oid, "--", authority)
    if listing.returncode != 0:
        raise PreflightError("unknown-revision", f"cannot list {authority} at {revision}")
    blobs: dict[str, str] = {}
    for entry in listing.stdout.split(b"\0"):
        if not entry:
            continue
        meta, _, path = entry.partition(b"\t")
        mode, kind, blob = meta.decode().split()
        if kind != "blob" or mode == "120000":
            continue
        blobs[PurePosixPath(path.decode("utf-8")).relative_to(authority).as_posix()] = blob
    if "TASKS.md" not in blobs:
        return oid, None
    names = sorted(blobs)
    batch = _git(root, "cat-file", "--batch", stdin="".join(f"{blobs[n]}\n" for n in names).encode())
    if batch.returncode != 0:
        raise PreflightError("unknown-revision", f"cannot read {authority} at {revision}")
    files, directories, out, at = {}, {""}, batch.stdout, 0
    for name in names:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        files[name] = out[end + 1:end + 1 + size]
        at = end + 1 + size + 1
        parent = PurePosixPath(name).parent
        while parent.as_posix() != ".":
            directories.add(parent.as_posix())
            parent = parent.parent
    return oid, Snapshot(MappingProxyType(files), frozenset(directories))


def _criteria(project: Project, task_id: str) -> dict[str, tuple[str, str]] | None:
    task = project.task(task_id)
    contract = project.contracts.get(task.contract or "") if task else None
    if contract is None:
        return None
    return {c.id: (c.text, c.evidence_class) for c in contract.criteria}


def _exists(result: Result, project: Project, where: str) -> bool:
    """Refuse when the task or its contract is missing; True when both are there.

    `where` is "working" or the revision given to --base."""
    place = "the working chronicle" if where == "working" else f"the chronicle at {where}"
    task = project.task(result.task)
    if task is None:
        result.refuse("unknown-task", f"{result.task} is not a task in {place}", where=where)
        return False
    if project.contracts.get(task.contract or "") is None:
        named = f" (it names {task.contract})" if task.contract else ""
        result.refuse("no-contract", f"{result.task} has no acceptance contract in {place}{named}", where=where)
        return False
    return True


def _state(result: Result, project: Project) -> None:
    task = project.task(result.task)
    if task is None:
        return
    if task.status == "WITHDRAWN":
        result.refuse("task-withdrawn", f"{task.id} is WITHDRAWN; no {result.role} works on it", state=task.status)
        return
    if result.role != "builder":
        return
    if task.status == "DONE":
        result.refuse("task-done", f"{task.id} is DONE; a builder does not start on it", state=task.status)
    for dependency in task.dependencies:
        other = project.task(dependency)
        status = other.status if other else None
        if status != "DONE":
            shown = status or "not a task"
            result.refuse("dependency-not-done", f"{task.id} depends on {dependency}, which is {shown}",
                          dependency=dependency, state=status)


def _brief(result: Result, project: Project, wanted: str) -> None:
    if not wanted:
        if not any(b.task == result.task and b.status != "CLOSED" for b in project.briefs):
            result.refuse("no-brief", f"no brief that is not CLOSED names {result.task}")
        return
    brief = next((b for b in project.briefs if b.id == wanted), None)
    if brief is None:
        result.refuse("unknown-brief", f"{wanted} is not a brief", brief=wanted)
        return
    if brief.status == "CLOSED":
        result.refuse("brief-closed", f"{wanted} is CLOSED", brief=wanted)
    if brief.task != result.task:
        result.refuse("brief-other-task", f"{wanted} names {brief.task}, not {result.task}",
                      brief=wanted, names=brief.task)


def _compare(result: Result, base: dict[str, tuple[str, str]], working: dict[str, tuple[str, str]],
             revision: str) -> None:
    for criterion_id in list(dict.fromkeys([*base, *working])):
        before, now = base.get(criterion_id), working.get(criterion_id)
        if before == now:
            continue
        result.refuse(
            "criterion-differs", f"{criterion_id} differs between {revision} and the working chronicle",
            criterion=criterion_id,
            base=None if before is None else {"text": before[0], "class": before[1]},
            working=None if now is None else {"text": now[0], "class": now[1]},
        )


def check(root: Path, task_id: str, *, role: str = "builder", base: str | None = None,
          brief: str | None = None) -> Result:
    """Every reason not to start `role` on `task_id`. Reads only; raises PreflightError when it cannot check."""
    result = Result(task_id, role, base)
    project = compiler.load(root)
    working_ok = _exists(result, project, "working")
    at_base = None
    if base is not None:
        _, snapshot = _base_snapshot(root, base)
        if snapshot is None:
            result.notes.append(f"the chronicle is not tracked at {base}; checked the working chronicle only")
        else:
            try:
                at_base = compiler.load(root, authority=snapshot.path())
            except ParseError as error:
                result.refuse("unreadable-at-base", f"cannot read the chronicle at {base}: {error}", where=base)
            else:
                if not _exists(result, at_base, base):
                    at_base = None
    _state(result, project)
    if brief is not None:
        _brief(result, project, brief)
    if at_base is not None and working_ok:
        _compare(result, _criteria(at_base, task_id), _criteria(project, task_id), base)
    return result


def _side(value: dict | None) -> str:
    return "(absent)" if value is None else f"{value['text']} `{value['class']}`"


def render(result: Result) -> str:
    head = f"preflight {result.task} as {result.role}" + (f" against {result.base}" if result.base else "")
    lines = [f"{head}: {'ok' if result.ok else f'refused, {len(result.reasons)} reason(s)'}"]
    lines += [f"  note: {note}" for note in result.notes]
    for reason in result.reasons:
        lines.append(f"  {reason['code']}: {reason['message']}")
        if reason["code"] == "criterion-differs":
            lines.append(f"    {result.base}: {_side(reason['base'])}")
            lines.append(f"    working: {_side(reason['working'])}")
    return "\n".join(lines) + "\n"
