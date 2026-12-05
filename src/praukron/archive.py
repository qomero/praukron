"""Archive closed lifecycle records: the owner's command, never an agent's.

The one exception is the handoff write, which any agent runs: it moves the
older handoff sections, and nothing else, through `handoff_roll`.

DONE and WITHDRAWN tasks and contracts in a COMPLETE phase or P-NONE, plus
eligible closed assumptions, technical debt, and trace events, move verbatim into
`archive/<phase>/` (ADR-070). The CLOSED briefs, code references and owner
responses of the records that move go with them, and every handoff section but
the newest moves on any apply. Archived records stay
authority: the compiler reads them with the working files, so every command
sees the same project. Only where each record lives changes. `ADR/` never moves.

A task stays in the working files while anything open still points at it. The
move is refused unless validation is clean before it; it is made file by file
atomically, and undone byte for byte if the records read back differently or
validation finds a new error.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import re
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from functools import cached_property
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import Iterable, Protocol

from . import analytics, archive_recovery, compile as compiler, layout, validate
from .layout import ARCHIVE_DIR, AUTHORITY_DIR
from .model import DEBT_CLOSED, NO_PHASE, Project
from .mutate import (RespondError, _lock, _replace, _spans, _write_recovery, recover_archive,
                     staged_replacements)
from .parse import ParseError
from .snapshot import Snapshot

_TASK = re.compile(r"(T-[A-Za-z0-9.\-]+): ")
_CONTRACT = re.compile(r"(AC-[A-Za-z0-9.\-]+)(?: — |$)")
_ASSUMPTION = re.compile(r"(A-[A-Za-z0-9.\-]+): ")
_DEBT = re.compile(r"(TD-[A-Za-z0-9.\-]+): ")
_EVENT = re.compile(r"(EV-[A-Za-z0-9.\-]+): ")
_BRIEF = re.compile(r"(BR-[A-Za-z0-9.\-]+): ")
_REFERENCE = re.compile(r"(CR-T-[A-Za-z0-9.\-]+-[0-9]{2,}): ")
_RESPONSE = re.compile(r"(R-[0-9]+): ")

# A working file larger than this, from which a plan would move at least one
# record, is named by `status` and the generated index. It is a
# notice only: what moves is still decided by lifecycle, never by size.
NOTICE_BYTES = 256 * 1024


class ArchiveError(Exception):
    """An archive was refused, or a move failed and was undone."""

    def __init__(self, message: str, code: str = "archive-refused"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Selection:
    phase: str

    def check(self, project: Project) -> None:
        if self.phase == NO_PHASE:
            return
        phase = project.phase(self.phase)
        if phase is None:
            raise ArchiveError(f"{self.phase} is not a phase in PHASES.md", "unknown-phase")
        if phase.status != "COMPLETE":
            raise ArchiveError(f"{self.phase} is {phase.status}; only a COMPLETE phase is archived",
                               "incomplete-phase")

    def destination(self, name: str) -> str:
        return f"{ARCHIVE_DIR}/{self.phase}/{name}"


@dataclass(frozen=True)
class Candidate:
    id: str
    kind: str
    source: str
    destination: str
    reason: str | None = None

    @property
    def moves(self) -> bool:
        return self.reason is None

    def as_json(self) -> dict[str, object]:
        return {"id": self.id, "kind": self.kind, "source": self.source,
                "destination": self.destination, "action": "moves" if self.moves else "stays",
                "reason": self.reason}


@dataclass
class Plan:
    phase: str
    tasks: list[str] = field(default_factory=list)
    contracts: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    debts: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    briefs: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    responses: list[str] = field(default_factory=list)
    handoff: list[str] = field(default_factory=list)
    kept: list[tuple[str, str]] = field(default_factory=list)  # (task, why it stays)
    moved_bytes: int = 0
    candidates: list[Candidate] = field(default_factory=list)
    digest: str | None = None
    mode: str | None = None
    version: str | None = None
    operation: str = "archive"
    recovery: dict = field(default_factory=dict)
    snapshot: Snapshot | None = field(default=None, repr=False, compare=False)
    writes: dict[Path, str] = field(default_factory=dict, repr=False, compare=False)
    changed_files: list[str] = field(default_factory=list)
    created_files: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def record(self, kind: str, record_id: str) -> None:
        """List a moving record under its kind; journal entries are listed as candidates only."""
        listed = _LISTS.get(kind)
        if listed is not None:
            getattr(self, listed).append(record_id)

    def as_json(self) -> dict[str, object]:
        return {
            "phase": self.phase, "tasks": self.tasks, "contracts": self.contracts,
            "assumptions": self.assumptions, "debts": self.debts, "events": self.events,
            "briefs": self.briefs, "references": self.references, "responses": self.responses,
            "handoff": self.handoff,
            "kept": [{"task": t, "why": w} for t, w in self.kept], "movedBytes": self.moved_bytes,
            "candidates": [c.as_json() for c in self.candidates],
            "digest": self.digest, "mode": self.mode, "version": self.version,
            "changedFiles": self.changed_files, "createdFiles": self.created_files,
            "operation": self.operation, "recovery": self.recovery,
            "warnings": self.warnings,
        }

    def render(self, applied: bool) -> str:
        verb = "Moved" if applied else "Would move"
        target = (f"{AUTHORITY_DIR}/" if self.operation == "restore" else
                  f"{AUTHORITY_DIR}/{ARCHIVE_DIR}/{self.phase}/")
        moving = [candidate for candidate in self.candidates if candidate.moves]
        counts = ", ".join(
            f"{len(records)} {label}" for label, records in (
                ("tasks", self.tasks), ("contracts", self.contracts),
                ("assumptions", self.assumptions), ("debt", self.debts),
                ("events", self.events), ("briefs", self.briefs),
                ("code references", self.references), ("responses", self.responses),
                ("handoff sections", self.handoff),
            ) if records
        ) or "no records"
        lines = [f"{verb} {counts} ({len(moving)} records; {self.moved_bytes:,} bytes) "
                 f"of {self.phase} to {target}"]
        if self.tasks:
            lines.append("  tasks:     " + ", ".join(self.tasks))
        if self.contracts:
            lines.append("  contracts: " + ", ".join(self.contracts))
        if self.briefs:
            lines.append("  briefs:    " + ", ".join(self.briefs))
        if self.responses:
            lines.append("  responses: " + ", ".join(self.responses))
        # Code references and handoff sections are many: counted, not listed.
        for label, records, kind in (("code references", self.references, "reference"),
                                     ("handoff sections", self.handoff, "handoff")):
            if records:
                where = sorted({c.destination for c in self.candidates if c.kind == kind and c.moves})
                lines.append(f"  {label}: {len(records)} -> {', '.join(where)}")
        for task, why in self.kept:
            lines.append(f"  kept {task}: {why}")
        for candidate in self.candidates:
            if candidate.kind != "task" and not candidate.moves:
                # A record that only follows another stays with it: the owner's line says why.
                if candidate.kind in _FOLLOWERS and candidate.reason.endswith(_STAYS):
                    continue
                if candidate.kind == "handoff":
                    continue
                lines.append(f"  kept {candidate.id}: {candidate.reason}")
            elif candidate.kind not in ("task", "contract", *_FOLLOWERS, "handoff") and candidate.moves:
                lines.append(f"  {candidate.kind} {candidate.id}: {candidate.source} -> {candidate.destination}")
        if self.changed_files:
            lines.append("  files: " + ", ".join(self.changed_files))
        if self.created_files:
            lines.append("  created: " + ", ".join(self.created_files))
        if any(name.casefold() == _JOURNAL_ORDER.casefold() for name in self.changed_files):
            lines.append(f"  ordering metadata: {_JOURNAL_ORDER} (ADR-072)")
        if any(name.casefold() == _HANDOFF_ORDER.casefold() for name in self.changed_files):
            lines.append(f"  ordering metadata: {_HANDOFF_ORDER}")
        if self.digest:
            lines.append(f"Plan: {self.digest} (mode: {self.mode}, version: {self.version})")
        lines.extend(f"  warning: {message}" for message in self.warnings)
        lines.extend(archive_recovery.describe(self.recovery))
        return "\n".join(lines) + "\n"


@dataclass
class EligibilityContext:
    project: Project
    selection: Selection
    root: Path | None
    result: Plan
    snapshot: Snapshot | None = None

    def text(self, name: str) -> str:
        """Exact captured text for a rule's section and eligibility checks."""
        if self.snapshot is None:
            raise ArchiveError("section eligibility needs a chronicle snapshot")
        return self.snapshot.text(name)


def section_locations(text: str, pattern: re.Pattern[str] | None = None) -> dict[str, list[tuple[int, int]]]:
    """All locations per ID, or per full heading when pattern is None; duplicates survive."""
    found: dict[str, list[tuple[int, int]]] = {}
    for heading in _SECTION_HEADING.finditer(text):
        title = heading.group(1).strip()
        match = pattern.match(title) if pattern is not None else None
        if pattern is not None and match is None:
            continue
        key = match.group(1) if match is not None else title
        # Search from the heading's end; slicing the rest of the text per
        # heading is quadratic in the file's size.
        following = _SECTION_END.search(text, heading.end())
        end = following.start() if following else len(text)
        found.setdefault(key, []).append((heading.start(), end))
    return found


_SECTION_HEADING = re.compile(r"(?m)^## (.+)$")
_SECTION_END = re.compile(r"(?m)^#{1,2} ")


class IdRule:
    """Default locator for ID-keyed rule implementations."""

    pattern: re.Pattern[str]

    def sections(self, text: str) -> dict[str, list[tuple[int, int]]]:
        return section_locations(text, self.pattern)


class RecordRule(Protocol):
    """One record type's eligibility and section format; rules run in dependency order."""

    kind: str
    filename: str
    title: str

    def sections(self, text: str) -> dict[str, list[tuple[int, int]]]:
        """Exact-text offsets by ID/full heading; repeated locators must retain every span."""
        ...

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]: ...


class TaskRule(IdRule):
    kind, filename, pattern, title = "task", "TASKS.md", _TASK, "Tasks"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection = context.project, context.selection
        unresolved = set(analytics.unresolved_failures(project))
        waiting = {w["assumption"] for w in analytics.awaiting_reconciliation(project)}
        selected = [t for t in project.tasks
                    if t.phase == selection.phase and t.source.file == self.filename]
        eligible = {t.id for t in selected
                    if t.closed and _why_kept(project, t.id, unresolved, waiting) is None}
        if selection.phase == NO_PHASE:
            # Keep every task that a remaining working task depends on.  A
            # dependant can itself be held by another dependant, so calculate
            # the fixed point rather than moving only the first layer.
            while True:
                remaining = {
                    task_id for task_id in eligible
                    if all(task.id in eligible for task in project.tasks
                           if task.source.file == self.filename and task_id in task.dependencies)
                }
                if remaining == eligible:
                    break
                eligible = remaining
        for task in selected:
            why = "it is not DONE" if not task.closed else _why_kept(project, task.id, unresolved, waiting)
            if why is None and selection.phase == NO_PHASE:
                dependants = [t.id for t in project.tasks
                              if t.source.file == self.filename and task.id in t.dependencies
                              and t.id not in eligible]
                if dependants:
                    why = "working task(s) depend on it: " + ", ".join(dependants)
            yield Candidate(task.id, self.kind, self.filename, selection.destination(self.filename), why)


class ContractRule(IdRule):
    kind, filename, pattern, title = "contract", "ACCEPTANCE.md", _CONTRACT, "Acceptance"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection = context.project, context.selection
        moving = set(context.result.tasks)
        staying = [t for t in project.tasks if t.source.file == "TASKS.md" and t.id not in moving]
        relevant = {t.contract for t in project.tasks if t.phase == selection.phase}
        nested: set[str] = set()
        if context.root is not None:
            text = context.text(self.filename)
            nested = {i for i, spans in self.sections(text).items() for s, e in spans
                      if re.search(r"(?m)^### AC-", text[s:e])}
        # Follow moving-task order for compatibility with the original planner.
        order = list(dict.fromkeys(project.task(i).contract for i in context.result.tasks))
        order += [i for i in project.contracts if i in relevant and i not in order]
        for contract_id in order:
            contract = project.contracts.get(contract_id)
            if contract is None or contract.source.file != self.filename:
                continue
            why = None
            users = [t.id for t in staying if t.contract == contract.id]
            inheritors = [c.id for c in project.contracts.values()
                          if c.id != contract.id and contract.id in c.inherits]
            if users:
                why = "used by working task(s): " + ", ".join(users)
            elif inheritors:
                why = "inherited by contract(s): " + ", ".join(inheritors)
            elif contract.id in nested:
                why = "holds an inherited invariant"
            yield Candidate(contract.id, self.kind, self.filename, selection.destination(self.filename), why)


def latest_phase(project: Project, phases: Iterable[str]) -> str | None:
    """Latest named phase in PHASES.md order, with P-NONE ordered last."""
    named = list(dict.fromkeys(phases))
    if not named:
        return None
    order = {phase.id: index for index, phase in enumerate(project.phases)}
    return max(named, key=lambda phase: (phase == NO_PHASE, order.get(phase, -1), phase))


def _task_destination(project: Project, task_ids: Iterable[str]) -> str | None:
    return latest_phase(project, (task.phase for task_id in task_ids
                                  if (task := project.task(task_id)) is not None))


def _all_archived_or_moving(project: Project, task_ids: Iterable[str], moving: set[str]) -> str | None:
    for task_id in task_ids:
        task = project.task(task_id)
        if task is None:
            return f"task {task_id} does not exist"
        if task.source.file == "TASKS.md" and task_id not in moving:
            return f"task {task_id} is still working"
    return None


class AssumptionRule(IdRule):
    kind, filename, pattern, title = "assumption", "ASSUMPTIONS.md", _ASSUMPTION, "Assumptions"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection = context.project, context.selection
        waiting = {w["assumption"] for w in analytics.awaiting_reconciliation(project)}
        moving = set(context.result.tasks)
        for assumption in project.assumptions:
            if assumption.source.file != self.filename:
                continue
            task_ids = list(dict.fromkeys(
                [*assumption.tasks, *(reference for reference in assumption.references
                                      if reference.startswith("T-"))]
            ))
            destination_phase = _task_destination(project, task_ids)
            if destination_phase != selection.phase:
                continue
            why = None
            if assumption.status not in ("CONFIRMED", "REJECTED", "REVISED", "WITHDRAWN"):
                why = f"status is {assumption.status}"
            elif assumption.id in waiting:
                why = "a response awaits reconciliation"
            else:
                why = _all_archived_or_moving(project, task_ids, moving)
            yield Candidate(assumption.id, self.kind, self.filename,
                            selection.destination(self.filename), why)


class DebtRule(IdRule):
    kind, filename, pattern, title = "debt", "TECH_DEBT.md", _DEBT, "Technical debt"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection = context.project, context.selection
        moving = set(context.result.tasks)
        for debt in project.debts:
            if debt.source.file != self.filename:
                continue
            task_ids = [reference for reference in (*debt.introduced_by, *debt.linked_tasks)
                        if reference.startswith("T-")]
            destination_phase = _task_destination(project, task_ids)
            if destination_phase is None and selection.phase != NO_PHASE:
                continue
            if destination_phase is not None and destination_phase != selection.phase:
                continue
            why = None
            if debt.status not in DEBT_CLOSED:
                why = f"status is {debt.status}"
            elif not task_ids:
                why = "names no task"
            else:
                why = _all_archived_or_moving(project, task_ids, moving)
            yield Candidate(debt.id, self.kind, self.filename,
                            selection.destination(self.filename), why)


def _unresolved_retry_chain(project: Project) -> set[str]:
    """Every event connected through retries to an unresolved failure."""
    chain = set(analytics.unresolved_failures(project))
    changed = True
    while changed:
        changed = False
        for event in project.events:
            if event.id in chain or event.retry_of in chain:
                if event.id not in chain:
                    chain.add(event.id)
                    changed = True
                if event.retry_of and event.retry_of not in chain:
                    chain.add(event.retry_of)
                    changed = True
    return chain


class TraceRule(IdRule):
    kind, filename, pattern, title = "event", "TRACE.md", _EVENT, "Trace"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection = context.project, context.selection
        moving = set(context.result.tasks)
        unresolved = _unresolved_retry_chain(project)
        for event in project.events:
            if event.source.file != self.filename:
                continue
            task = project.task(event.task) if event.task else None
            destination_phase = task.phase if task is not None else NO_PHASE
            if destination_phase != selection.phase:
                continue
            why = None
            if event.id in unresolved:
                why = "part of an unresolved retry chain"
            elif event.task and task is None:
                why = f"task {event.task} does not exist"
            elif task is not None:
                why = _all_archived_or_moving(project, [task.id], moving)
            yield Candidate(event.id, self.kind, self.filename,
                            selection.destination(self.filename), why)


_LISTS = {"task": "tasks", "contract": "contracts", "assumption": "assumptions", "debt": "debts",
          "event": "events", "brief": "briefs", "reference": "references", "response": "responses",
          "handoff": "handoff"}
# Records that belong to another record and move only with it.
_FOLLOWERS = ("brief", "reference", "response")
_STAYS = "stays in the working files"
_NOT_HERE = object()


def _owner_state(context: EligibilityContext, owners: dict[str, Candidate], owner_id: str,
                 owner_file: str | None):
    """Whether a following record moves with `owner_id` in this run.

    None when the owner moves now, or already lives in this phase's archive;
    a reason when the owner stays; _NOT_HERE when the owner belongs to another
    phase or does not exist, so another selection decides.
    """
    owner = owners.get(owner_id)
    if owner is not None:
        return None if owner.moves else f"{owner_id} {_STAYS}"
    if owner_file is not None and owner_file.startswith(f"{ARCHIVE_DIR}/{context.selection.phase}/"):
        return None
    return _NOT_HERE


def _owners(context: EligibilityContext) -> dict[str, Candidate]:
    return {c.id: c for c in context.result.candidates if c.kind in ("task", "assumption")}


class BriefRule(IdRule):
    """A CLOSED brief moves with its task; conventions never move.

    An ACTIVE brief keeps its task in the working files (ADR-075), so it never
    reaches the archive.
    """

    kind, filename, pattern, title = "brief", "COORDINATION.md", _BRIEF, "Coordination"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, owners = context.project, _owners(context)
        for brief in project.briefs:
            if brief.source.file != self.filename:
                continue
            task = project.task(brief.task)
            why = _owner_state(context, owners, brief.task, task.source.file if task else None)
            if why is _NOT_HERE:
                continue
            if why is None and brief.status != "CLOSED":
                why = f"brief is {brief.status}"
            yield Candidate(brief.id, self.kind, self.filename,
                            context.selection.destination(self.filename), why)


class ReferenceRule(IdRule):
    """A task's code references move with the task."""

    kind, filename, pattern, title = "reference", "CODE.md", _REFERENCE, "Code references"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, owners = context.project, _owners(context)
        files = {task.id: task.source.file for task in project.tasks}
        for reference in project.references:
            if reference.source.file != self.filename:
                continue
            why = _owner_state(context, owners, reference.task, files.get(reference.task))
            if why is _NOT_HERE:
                continue
            yield Candidate(reference.id, self.kind, self.filename,
                            context.selection.destination(self.filename), why)


def _response_number(record_id: str, section: str = "") -> int:
    return int(record_id.split("-")[1])


class ResponseRule(IdRule):
    """An owner response moves with the record it answers once it no longer
    awaits reconciliation. Archive and restore keep number order."""

    kind, filename, pattern, title = "response", "RESPONSES.md", _RESPONSE, "Responses"

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, owners = context.project, _owners(context)
        waiting = {str(w["response"]) for w in analytics.awaiting_reconciliation(project)}
        files = {task.id: task.source.file for task in project.tasks}
        files.update((a.id, a.source.file) for a in project.assumptions)
        for response in project.responses:
            if response.source.file != self.filename:
                continue
            why = _owner_state(context, owners, response.target, files.get(response.target))
            if why is _NOT_HERE:
                continue
            if why is None and response.id in waiting:
                why = "it awaits reconciliation"
            yield Candidate(response.id, self.kind, self.filename,
                            context.selection.destination(self.filename), why)

    def place(self, archived: str, entries: list[tuple[str, str]], newline: str, order=None) -> str:
        return _merge(archived, self.sections(archived), entries, _response_number, newline)

    def restore(self, working: str, entries: list[tuple[str, str]], newline: str, snapshot) -> str:
        return _merge(working or f"# Responses{newline}", self.sections(working), entries,
                      _response_number, newline)


_HANDOFF_HEADING = re.compile(r"(?m)^## (.+)$")
_HANDOFF_ORDER = f"{ARCHIVE_DIR}/HANDOFF.order.json"


def _handoff_locations(text: str) -> dict[str, list[tuple[int, int]]]:
    """Each `## ` section of a handoff to the next `## ` heading, as the packet splits it.

    A repeated heading is keyed with its occurrence, `heading (2)`, so every
    section has one key and none is held back as ambiguous.
    """
    found: dict[str, list[tuple[int, int]]] = {}
    matches = list(_HANDOFF_HEADING.finditer(text))
    seen: dict[str, int] = {}
    for match, following in zip(matches, [*matches[1:], None]):
        heading = match.group(1).strip()
        seen[heading] = seen.get(heading, 0) + 1
        key = heading if seen[heading] == 1 else f"{heading} ({seen[heading]})"
        found[key] = [(match.start(), following.start() if following else len(text))]
    return found


def _section_digest(section: str) -> str:
    return hashlib.sha256(section.replace("\r\n", "\n").rstrip("\n").encode("utf-8")).hexdigest()


def _handoff_files(snapshot: Snapshot) -> dict[str, str]:
    """The working handoff, then every archived one, by captured name."""
    found = {}
    if snapshot.is_file("HANDOFF.md"):
        found[snapshot.resolve("HANDOFF.md")] = snapshot.text("HANDOFF.md")
    for name in sorted(snapshot.files):
        parts = PurePosixPath(name).parts
        if len(parts) == 3 and parts[0].casefold() == ARCHIVE_DIR and parts[2] == "HANDOFF.md":
            found[name] = snapshot.text(name)
    return found


@dataclass
class HandoffOrder:
    """Newest-first order of every handoff section, working and archived."""

    sequence: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @cached_property
    def ranks(self) -> dict[str, int]:
        return {digest: index for index, digest in enumerate(self.sequence)}

    def rank(self, key: str, section: str) -> int:
        return self.ranks.get(_section_digest(section), len(self.sequence))

    def text(self) -> str:
        return json.dumps({"version": 1, "sections": self.sequence}, indent=2) + "\n"


def handoff_order(files: dict[str, str], sidecar: bytes | None) -> HandoffOrder:
    """Where each handoff section stands, newest first.

    A handoff has no phase, so `archive/HANDOFF.order.json` records the order
    of every section by the digest of its text when sections move. Sections
    written since keep their place beside their working neighbours, newest at
    the top; an archived section the file does not name goes last.
    """
    state = HandoffOrder()
    sections = {name: [_section_digest(text[s:e]) for _, spans in sorted(
        _handoff_locations(text).items(), key=lambda item: item[1][0][0]) for s, e in spans]
        for name, text in files.items()}
    working = sections.get("HANDOFF.md", [])
    saved: list[str] = []
    if sidecar is not None:
        try:
            data = json.loads(sidecar.decode("utf-8"))
            if (not isinstance(data, dict) or data.get("version") != 1
                    or not isinstance(data.get("sections"), list)
                    or any(not isinstance(d, str) or not re.fullmatch(r"[0-9a-f]{64}", d)
                           for d in data["sections"])):
                raise ValueError("expected version 1 and a list of section digests")
            saved = data["sections"]
        except (ValueError, UnicodeError) as error:
            state.warnings.append(f"invalid {_HANDOFF_ORDER}: {error}; archived handoff sections "
                                  "it no longer orders go after the working ones")
    present = {d for digests in sections.values() for d in digests}
    order = list(dict.fromkeys(d for d in saved if d in present))
    known = set(order)
    for index, digest in enumerate(working):
        if digest in known:
            continue
        before = next((working[j] for j in range(index - 1, -1, -1) if working[j] in known), None)
        order.insert(order.index(before) + 1 if before is not None else 0, digest)
        known.add(digest)
    for name, digests in sections.items():
        for digest in digests:
            if digest not in known:
                order.append(digest)
                known.add(digest)
    state.sequence = order
    return state


def _snapshot_handoff_order(snapshot: Snapshot) -> HandoffOrder:
    return handoff_order(_handoff_files(snapshot), snapshot.original(_HANDOFF_ORDER))


def archived_handoff(authority: Path) -> list[tuple[str, str, str]]:
    """Every archived handoff section as (file, heading, text), newest first.

    Read from disk for `retrieve`, which reaches archived sections by heading
    or as part of the whole handoff.
    """
    base = authority / ARCHIVE_DIR
    files: dict[str, str] = {}
    working = authority / "HANDOFF.md"
    if working.is_file():
        files["HANDOFF.md"] = working.read_text(encoding="utf-8")
    if base.is_dir():
        for path in sorted(base.glob("*/HANDOFF.md")):
            files[path.relative_to(authority).as_posix()] = path.read_text(encoding="utf-8")
    if len(files) == (1 if "HANDOFF.md" in files else 0):
        return []
    sidecar = authority / _HANDOFF_ORDER
    order = handoff_order(files, sidecar.read_bytes() if sidecar.is_file() else None)
    found = []
    for name, text in files.items():
        if name == "HANDOFF.md":
            continue
        for _, spans in _handoff_locations(text).items():
            for start, end in spans:
                section = text[start:end]
                heading = _HANDOFF_HEADING.match(section).group(1).strip()
                found.append((order.rank(heading, section), name, heading, section))
    return [(name, heading, section) for _, name, heading, section in sorted(found, key=lambda f: f[0])]


class HandoffRule:
    """Every handoff section but the newest moves on any apply.

    A handoff is written newest on top, so the first `## ` section stays in
    HANDOFF.md and the rest move verbatim to the archive of the phase the
    apply names. They are placed, and restored, by HANDOFF.order.json.
    """

    kind, filename, title = "handoff", "HANDOFF.md", "Handoff"

    def sections(self, text: str) -> dict[str, list[tuple[int, int]]]:
        return _handoff_locations(text)

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        if context.snapshot is not None:
            if not context.snapshot.is_file(self.filename):
                return
            text = context.snapshot.text(self.filename)
        else:
            text = context.project.handoff
        ordered = sorted(self.sections(text).items(), key=lambda item: item[1][0][0])
        for index, (key, _) in enumerate(ordered):
            yield Candidate(key, self.kind, self.filename, context.selection.destination(self.filename),
                            "the newest section stays in the working file" if index == 0 else None)

    def place(self, archived: str, entries: list[tuple[str, str]], newline: str,
              order: HandoffOrder) -> str:
        return _merge(archived, self.sections(archived), entries, order.rank, newline)

    def restore(self, working: str, entries: list[tuple[str, str]], newline: str, snapshot) -> str:
        order = _snapshot_handoff_order(snapshot)
        return _merge(working or f"# Handoff{newline}", self.sections(working), entries, order.rank,
                      newline)


def handoff_roll(root: Path, snapshot: Snapshot) -> Plan:
    """Plan the move of every working handoff section but the newest, and nothing else.

    The handoff write calls this after putting its new section on top of the
    captured working file, so the new section is the one that stays. It uses
    the archive's own rule and writes: the moved sections keep their bytes,
    HANDOFF.order.json records the order, and `archive restore` returns them.
    A handoff has no phase, so they go to `archive/P-NONE/`, the archive of
    records without one, where `archive apply P-NONE` already puts them.
    """
    rule = next(r for r in RECORD_RULES if r.kind == "handoff")
    result = Plan(NO_PHASE, snapshot=snapshot, operation="handoff")
    context = EligibilityContext(None, Selection(NO_PHASE), root, result, snapshot)
    for candidate in rule.candidates(context):
        result.candidates.append(candidate)
        if candidate.moves:
            result.record(candidate.kind, candidate.id)
    result.writes = _prepare_writes(root, result)
    return result


def handoff_digests(snapshot: Snapshot) -> list[str]:
    """Every handoff section, working and archived, by digest."""
    return _handoff_sections(snapshot)


def section_digest(section: str) -> str:
    return _section_digest(section)


def _merge(text: str, located: dict[str, list[tuple[int, int]]], entries: list[tuple[str, str]],
           rank, newline: str) -> str:
    """Insert whole sections verbatim without moving those already there.

    Each new section goes before the first existing section that ranks after
    it, or at the end. A section keeps the blank lines that followed it, so a
    restore gives back the bytes an apply took; only a missing final line
    ending, or the blank line after an archive's header, is written.
    """
    existing = sorted(((rank(key, text[s:e]), s) for key, spans in located.items() for s, e in spans),
                      key=lambda item: item[1])
    inserts: dict[int | None, list[str]] = {}
    for key, section in sorted(entries, key=lambda entry: rank(*entry)):
        at = next((start for value, start in existing if value > rank(key, section)), None)
        inserts.setdefault(at, []).append(section if section.endswith("\n") else section + newline)
    tail = inserts.pop(None, [])
    if tail:
        if not text.endswith(newline * 2):
            text += newline if text.endswith("\n") else newline * 2
        text += "".join(tail)
    for at in sorted(inserts, reverse=True):
        prefix = text[:at]
        separator = "" if not prefix or prefix.endswith("\n") else newline
        text = prefix + separator + "".join(inserts[at]) + text[at:]
    return text


_JOURNAL = re.compile(r"(\d{4}-\d{2}-\d{2} — .+)")
_NAMED = re.compile(r"(?<![A-Za-z0-9_\-])((?:AC|ADR|TD|EV|A|T)-[A-Za-z0-9.\-]*[A-Za-z0-9])")
_NUMBERED = re.compile(r"(.*\D)(\d+)")
RANGE_BOUND = 100
_JOURNAL_ORDER = f"{ARCHIVE_DIR}/JOURNAL.order.json"


_RECORD_ORDER = f"{ARCHIVE_DIR}/RECORDS.order.json"


def _record_orders(snapshot) -> tuple[dict[str, list[str]], dict[str, dict[str, int]]]:
    """Where each record stood in its working file, and the line breaks after it
    when they were not one blank line, by file name."""
    raw = snapshot.original(_RECORD_ORDER)
    if raw is None:
        return {}, {}
    try:
        data = json.loads(raw.decode("utf-8"))
        files = data["files"] if isinstance(data, dict) and data.get("version") == 1 else None
        breaks = data.get("breaks", {}) if isinstance(files, dict) else None
        if (isinstance(files, dict) and all(isinstance(v, list) and all(isinstance(i, str) for i in v)
                                            for v in files.values())
                and isinstance(breaks, dict) and all(
                    isinstance(v, dict) and all(isinstance(n, int) for n in v.values())
                    for v in breaks.values())):
            return {k: list(v) for k, v in files.items()}, {k: dict(v) for k, v in breaks.items()}
    except (ValueError, UnicodeError, KeyError):
        pass
    return {}, {}


def _merged_order(saved: list[str], working: list[str]) -> list[str]:
    """Saved order with every working id placed after the one before it."""
    merged = [i for i in saved if i not in working or i in saved]
    previous = None
    for record_id in working:
        if record_id not in merged:
            merged.insert(merged.index(previous) + 1 if previous is not None else 0, record_id)
        previous = record_id
    return merged


def _record_order_text(orders: dict[str, list[str]], breaks: dict[str, dict[str, int]]) -> str:
    data = {"version": 1, "files": orders}
    if any(breaks.values()):
        data["breaks"] = {k: v for k, v in breaks.items() if v}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _breaks(section: str, newline: str) -> int:
    stripped = section.rstrip("\r\n")
    return section[len(stripped):].count("\n")


def _blocks(text: str, locate) -> dict[str, list[tuple[int, int]]]:
    """A file's records by id, and every other top heading by its line.

    A record ends at the next level-one or level-two heading. Text that is not
    one of the file's records (a level-one heading, a convention between
    briefs) is keyed by its heading line, which never looks like an id, so
    restore can put a record back before whatever followed it, record or not.
    """
    located = {key: list(spans) for key, spans in locate(text).items()}
    starts = {start for spans in located.values() for start, _ in spans}
    for heading in _SECTION_END.finditer(text):
        if heading.start() in starts:
            continue
        end = text.find("\n", heading.start())
        line = text[heading.start():end if end != -1 else len(text)].rstrip("\r")
        located.setdefault(line, []).append((heading.start(), heading.start()))
    return located


def _place_record(text: str, data: str, record_id: str, order: list[str], locate, newline: str,
                  breaks: int = 2) -> str | None:
    """Insert before the next block that followed it; None when none is present."""
    if record_id not in order:
        return None
    located = _blocks(text, locate)
    for after in order[order.index(record_id) + 1:]:
        spans = located.get(after)
        if spans and len(spans) == 1:
            start = spans[0][0]
            if not text[:start].endswith(newline) or breaks < 1:
                return None
            return text[:start] + data.rstrip("\r\n") + newline * breaks + text[start:]
    return None




@dataclass(frozen=True)
class JournalReference:
    """One id or range as an entry writes it, and the ids it stands for."""

    text: str
    ids: tuple[str, ...]
    problem: str | None = None


def journal_references(text: str) -> list[JournalReference]:
    """Every distinct id or range named in journal text, in order of first mention.

    `T-P0-01..05`, `ADR-003..005` and `T-P0-01..T-P0-05` span each id between
    their ends: both ends share the stem before a numeric tail of the same
    width, the lower end is not above the upper, and at most RANGE_BOUND ids are
    spanned. Any other range stands for no id and carries the problem instead.
    Every reader of journal references (archive eligibility, validation) goes
    through this function so they never disagree on what an entry names.
    """
    references = []
    for named in dict.fromkeys(_NAMED.findall(text)):
        if ".." not in named:
            references.append(JournalReference(named, (named,)))
            continue
        ids, problem = _expand_range(named)
        references.append(JournalReference(named, ids, problem))
    return references


def _expand_range(named: str) -> tuple[tuple[str, ...], str | None]:
    ends = named.split("..")
    if len(ends) != 2:
        return (), "it has more than two ends"
    low, high = _NUMBERED.fullmatch(ends[0]), ends[1]
    if low is None:
        return (), "its lower end has no numeric tail"
    stem, low_tail = low.groups()
    if _NAMED.fullmatch(high):
        upper = _NUMBERED.fullmatch(high)
        if upper is None:
            return (), "its upper end has no numeric tail"
        if upper.group(1) != stem:
            return (), "its ends have different prefixes"
        high = upper.group(2)
    elif not high.isdigit():
        return (), "its upper end is not numeric"
    if len(high) != len(low_tail):
        return (), "its ends have tails of different widths"
    first, last = int(low_tail), int(high)
    if first > last:
        return (), "its lower end is above the upper"
    if last - first + 1 > RANGE_BOUND:
        return (), f"it spans more than {RANGE_BOUND} ids"
    return tuple(f"{stem}{number:0{len(high)}d}" for number in range(first, last + 1)), None


class JournalRule:
    """A dated entry moves with the records it names (ADR-070).

    It moves when it names at least one archivable record and every one it names
    is archived or moving in this run, to the archive of the latest phase among
    them (PHASES.md order, P-NONE last). A range counts as each id it spans,
    and a range that spans nothing is an unknown id. ADR ids never count: ADRs are not
    archived, so an entry that names only ADRs names nothing to archive and
    stays. An id that resolves to no record keeps the entry, as does a heading
    that is not unique across the working file and every archive, because a
    move would be ambiguous. Entries move as exact byte spans and are placed in
    the archive by entry date and the persisted heading order for ties. The
    shared archive/JOURNAL.order.json (ADR-072) records working and archived headings,
    including entries that stay, before the first move can lose their order.
    It is ordering metadata, never an eligibility or plan cache. An entry whose
    last line has no line ending stays unless it lands at the end of an archive
    whose last entry is untouched.
    """

    kind, filename, title = "journal", "JOURNAL.md", "Journal"
    after_records = True  # plan() runs it after every other rule: it sees all their moves

    def sections(self, text: str) -> dict[str, list[tuple[int, int]]]:
        return section_locations(text)

    def candidates(self, context: EligibilityContext) -> Iterable[Candidate]:
        project, selection, snapshot = context.project, context.selection, context.snapshot
        if snapshot is None or not snapshot.is_file(self.filename):
            return
        text = snapshot.text(self.filename)
        locations = self.sections(text)
        counts = {h: len(spans) for h, spans in locations.items()}
        for name, other in _journal_files(snapshot).items():
            if name != snapshot.resolve(self.filename):
                for heading, spans in self.sections(other).items():
                    counts[heading] = counts.get(heading, 0) + len(spans)
        located = _locations(project)
        moving = {c.id for c in context.result.candidates if c.moves}
        entries: list[list] = []  # [heading, exact section, destination, reason], in working order
        for heading, spans in locations.items():
            if not _JOURNAL.match(heading):
                continue
            start, end = spans[0]
            phases, open_records, unknown = [], [], []
            references = journal_references(text[start:end])
            # An unreadable range is unknown, even when it starts with ADR- or its text is a record id.
            invalid = {reference.text for reference in references if reference.problem}
            for named in dict.fromkeys(named for reference in references
                                       for named in reference.ids or (reference.text,)):
                if named.startswith("ADR-") and named not in invalid:
                    continue
                if named in invalid or named not in located:
                    unknown.append(named)
                    continue
                file, owner = located[named]
                if owner in moving or named in moving:
                    phases.append(selection.phase)
                elif file.startswith(f"{ARCHIVE_DIR}/"):
                    phases.append(file.split("/")[1])
                else:
                    open_records.append(named)
            reason = None
            if counts[heading] > 1:
                reason = "duplicate heading; it is not archived ambiguously"
            elif unknown:
                reason = "names id(s) that resolve to no record: " + ", ".join(unknown)
            elif open_records:
                reason = "names record(s) not archived: " + ", ".join(open_records)
            elif not phases:
                reason = "names no archivable record"
            destination = (f"{ARCHIVE_DIR}/{latest_phase(project, phases)}/{self.filename}"
                           if reason is None else selection.destination(self.filename))
            entries.append([heading, text[start:end], destination, reason])
        newline = "\r\n" if "\r\n" in text else "\n"
        _settle(entries, snapshot, newline)
        for heading, _, destination, reason in entries:
            yield Candidate(heading, self.kind, self.filename, destination, reason)

    def place(self, archived: str, entries: list[tuple[str, str]], newline: str,
              order: dict[str, int]) -> str:
        """Insert whole sections, including trailing breaks, by the captured order."""
        for heading, section in entries:
            try:
                archived = _insert_entry(archived, heading, section, newline, order)
            except _Unplaceable as problem:
                raise ArchiveError(f"cannot place journal entry {heading}: {problem}") from problem
        return archived


    def restore(self, working: str, entries: list[tuple[str, str]], newline: str,
                order: dict[str, int]) -> str:
        """Return sections using the same stable order as archive placement."""
        text = working if working else f"# Journal{newline}"
        try:
            for heading, section in entries:
                text = _insert_entry(text, heading, section, newline, order)
        except _Unplaceable as problem:
            raise ArchiveError(f"cannot restore journal entry: {problem}", "restore-refused") from problem
        return text


def _journal_files(snapshot: Snapshot) -> dict[str, str]:
    """The working journal and every archived one, by captured name."""
    found = {}
    for name in snapshot.files:
        parts = PurePosixPath(name).parts
        if name.casefold() == "journal.md" or (
                len(parts) == 3 and parts[0].casefold() == ARCHIVE_DIR and parts[2].casefold() == "journal.md"):
            found[name] = snapshot.text(name)
    return found


def _journal_sections(text: str) -> list[tuple[str, int, int]]:
    return sorted(((h, s, e) for h, spans in section_locations(text).items() for s, e in spans), key=lambda e: e[1])


def _entry_date(heading: str) -> str:
    return heading[:10] if re.match(r"\d{4}-\d{2}-\d{2}", heading) else ""


_ORDER_REPAIR = ("Repair: recover the matching order file and journal headings from Git history or "
                 ".praukron/backup/<timestamp>/. After later edits, reconcile against that history; "
                 "do not undo unrelated work. If every date is wholly in one journal, "
                 "remove the sidecar and the next journal move rebuilds it. Never hand-edit the JSON.")


@dataclass
class _JournalOrderState:
    order: dict[str, int] = field(default_factory=dict)
    saved: list[str] = field(default_factory=list)
    blocked: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    history: list[str] = field(default_factory=list)
    files: dict[str, str] = field(default_factory=dict)
    sections: dict[str, list[tuple[str, int, int]]] = field(default_factory=dict)
    newline: str = "\n"


def _journal_order_state(snapshot: Snapshot) -> _JournalOrderState:
    """ADR-072: files govern observed ties; metadata remembers only separated ties.

    Diagnose drift without stopping unrelated moves. Incomplete metadata is
    never evidence for a cross-file tie, even when its JSON schema is valid.
    """
    sidecar = snapshot.original(_JOURNAL_ORDER)
    original = sidecar if sidecar is not None else snapshot.original("JOURNAL.md") or b""
    state = _JournalOrderState(newline="\r\n" if b"\r\n" in original else "\n")
    files = _journal_files(snapshot)
    state.files = files
    state.sections = {name: _journal_sections(text) for name, text in files.items()}
    sequences = [[h for h, _, _ in sections] for sections in state.sections.values()]
    working = next((i for i, name in enumerate(files) if name == snapshot.resolve("JOURNAL.md")), None)
    counts = state.counts
    for sequence in sequences:
        for heading in sequence:
            counts[heading] = counts.get(heading, 0) + 1
    # Duplicate headings stay and are reported by eligibility, not ordered as
    # if they identified one entry.
    sequences = [[h for h in sequence if counts[h] == 1] for sequence in sequences]
    saved = []
    if sidecar is not None:
        try:
            # Decode/parse once; even unusable bytes still supply line endings.
            # Serialization must not decode metadata already rejected here.
            data = json.loads(sidecar.decode("utf-8"))
            if (not isinstance(data, dict) or set(data) != {"version", "headings"}
                    or type(data["version"]) is not int or data["version"] != 1
                    or not isinstance(data["headings"], list)
                    or any(not isinstance(h, str) or not h or "\n" in h or "\r" in h
                           for h in data["headings"])
                    or len(set(data["headings"])) != len(data["headings"])):
                raise ValueError("expected version 1 and unique full headings")
            state.history = data["headings"]
            stale = [h for h in state.history if h not in counts]
            if stale:
                state.warnings.append("order file names headings absent from every journal "
                                      "(renamed or removed): " + ", ".join(stale) + ". " + _ORDER_REPAIR)
            saved = [h for h in data["headings"] if counts.get(h) == 1]
        except (ValueError, UnicodeError) as error:
            state.warnings.append(f"invalid {_JOURNAL_ORDER}: {error}. {_ORDER_REPAIR}")
    state.saved = saved
    owners = {h: i for i, sequence in enumerate(sequences) for h in sequence}
    dates: dict[str, list[str]] = {}
    # Group once by date; a per-date rescan of every sequence is quadratic in
    # the journal's length.
    local_by_date: list[dict[str, list[str]]] = []
    for sequence in sequences:
        local: dict[str, list[str]] = {}
        for heading in sequence:
            date = _entry_date(heading)
            dates.setdefault(date, []).append(heading)
            local.setdefault(date, []).append(heading)
        local_by_date.append(local)
    saved_by_date: dict[str, list[str]] = {}
    for heading in saved:
        saved_by_date.setdefault(_entry_date(heading), []).append(heading)
    positions = {h: i for i, h in enumerate(saved)}
    for date, headings in sorted(dates.items()):
        members = set(headings)
        missing = [h for h in headings if h not in positions]
        split = date and len({owners[h] for h in headings}) > 1
        lost = [h for h in missing if owners[h] != working]
        if split and lost:
            state.blocked[date] = (f"same-date journal order is unavailable across files for {date}; "
                                   f"missing archived headings: {', '.join(lost)}. {_ORDER_REPAIR}")
            continue
        # The owner distinguishes new working entries from lost archive history.
        # New working headings keep their neighbours. Only a working sequence
        # with no saved heading on this date defaults to after all known ties.
        appended = missing if split and not any(h in positions and owners[h] == working
                                                for h in headings) else []
        priority = {h: i for i, h in enumerate(dict.fromkeys([*(h for h in saved_by_date.get(date, ()) if h in members), *headings]))}
        following: dict[str, set[str]] = {h: set() for h in headings}
        incoming = dict.fromkeys(headings, 0)

        def edge(before, after):
            if after not in following[before]:
                following[before].add(after)
                incoming[after] += 1

        for grouped in local_by_date:
            local = grouped.get(date, [])
            for before, after in zip(local, local[1:]):
                edge(before, after)
            known = [h for h in local if h in positions]
            if any(positions[before] > positions[after] for before, after in zip(known, known[1:])):
                state.warnings.append(f"journal order for {date} differs from the sidecar; "
                                      "the file wins and the next journal move refreshes the sidecar (ADR-072)")
        # All cross-file relations survive; saved relations within a file yield
        # to that file. A cycle now means separated relations cannot reconcile.
        tied = saved_by_date.get(date, [])
        for i, before in enumerate(tied):
            for after in tied[i + 1:]:
                if owners[before] != owners[after]:
                    edge(before, after)
        if appended:
            for before in tied:
                edge(before, appended[0])
            for before, after in zip(appended, appended[1:]):
                edge(before, after)
        ready = [(priority[h], h) for h in headings if not incoming[h]]
        heapq.heapify(ready)
        ordered = []
        while ready:
            _, heading = heapq.heappop(ready)
            ordered.append(heading)
            for after in following[heading]:
                incoming[after] -= 1
                if not incoming[after]:
                    heapq.heappush(ready, (priority[after], after))
        if len(ordered) != len(headings):
            state.blocked[date] = f"journal order for {date} has conflicting cross-file ties. {_ORDER_REPAIR}"
        else:
            for heading in ordered:
                state.order[heading] = len(state.order)
    state.order = _file_order(state.order, sequences, owners, state.history)
    state.warnings.extend(state.blocked.values())
    return state


def _file_order(by_date: dict[str, int], sequences: list[list[str]], owners: dict[str, int],
                history: list[str]) -> dict[str, int]:
    """Rank entries where they stand in the files, not only by date.

    A journal is not always in date order: an entry can be written after later
    ones. Each file's sequence and the recorded history across files place it
    back exactly. Same-date ties keep their resolved order. When these relations
    cannot all hold, the date order stands as before.
    """
    following: dict[str, set[str]] = {h: set() for h in by_date}
    incoming = dict.fromkeys(by_date, 0)

    def edge(before, after):
        if before in by_date and after in by_date and before != after and after not in following[before]:
            following[before].add(after)
            incoming[after] += 1

    dated: dict[str, list[str]] = {}
    for heading in sorted(by_date, key=by_date.get):
        dated.setdefault(_entry_date(heading), []).append(heading)
    for chain in dated.values():
        for before, after in zip(chain, chain[1:]):
            edge(before, after)
    for sequence in sequences:
        for before, after in zip(sequence, sequence[1:]):
            edge(before, after)
    known = [h for h in history if h in by_date]
    for before, after in zip(known, known[1:]):
        if owners.get(before) != owners.get(after):
            edge(before, after)
    ready = [(by_date[h], h) for h in by_date if not incoming[h]]
    heapq.heapify(ready)
    ordered = []
    while ready:
        _, heading = heapq.heappop(ready)
        ordered.append(heading)
        for after in following[heading]:
            incoming[after] -= 1
            if not incoming[after]:
                heapq.heappush(ready, (by_date[after], after))
    if len(ordered) != len(by_date):
        return by_date
    return {heading: index for index, heading in enumerate(ordered)}


def _journal_order(snapshot: Snapshot, required: Iterable[str] | None = None) -> dict[str, int]:
    state = _journal_order_state(snapshot)
    dates = {_entry_date(h) for h in required} if required is not None else set(state.blocked)
    for date in dates:
        if date in state.blocked:
            raise ArchiveError(state.blocked[date], "invalid-journal-order")
    return state.order


def _journal_order_text(snapshot: Snapshot, order: dict[str, int]) -> str:
    state = _journal_order_state(snapshot)
    # An unrelated date can move while a broken tie stays. Preserve whatever
    # history that tie still has, without inventing its missing headings.
    # Headings keep the order they stand in across files, so an entry written
    # out of date order returns to its place.
    headings = [*sorted(order, key=order.get), *(h for h in state.history if _entry_date(h) in state.blocked)]
    return (json.dumps({"version": 1, "headings": headings}, ensure_ascii=False, indent=2)
            + "\n").replace("\n", state.newline)


class _Unplaceable(Exception):
    """Placing a section would alter authored bytes."""


def _insert_entry(text: str, heading: str, section: str, newline: str, order: dict[str, int]) -> str:
    """Insert verbatim by date and merged ties (ADR-072).

    Entries return where they stood in the files; date order applies only
    when a rank is unknown. Placement never changes section bytes. Observed same-date order wins over saved metadata.
    """
    existing = _journal_sections(text)
    if not existing:
        return text.rstrip("\r\n") + newline * 2 + section
    if heading in order and all(h in order for h, _, _ in existing):
        # Every rank is known: the file order places it exactly.
        key = lambda h: (order[h],)
    else:
        key = lambda h: (_entry_date(h), order.get(h, -1))
    earlier = [end for h, _, end in existing if key(h) < key(heading)]
    point = earlier[-1] if earlier else existing[0][1]
    if not text[:point].endswith("\n"):
        raise _Unplaceable("the archived entry before it has no final line ending")
    if not section.endswith("\n") and point < len(text):
        raise _Unplaceable("its last line has no line ending, so it can only be the last entry of an archive")
    return text[:point] + section + text[point:]


def _settle(entries: list[list], snapshot: Snapshot, newline: str) -> None:
    """Keep back entries whose placement would alter authored bytes."""
    state = _journal_order_state(snapshot)
    order = state.order
    placed: dict[str, str] = {}
    for entry in entries:
        if entry[3] is not None:
            continue
        if _entry_date(entry[0]) in state.blocked:
            entry[3] = state.blocked[_entry_date(entry[0])]
            continue
        name = entry[2]
        if name not in placed:
            placed[name] = (snapshot.text(name) if snapshot.is_file(name)
                            else f"# Journal{newline}{newline}")
        try:
            placed[name] = _insert_entry(placed[name], entry[0], entry[1], newline, order)
        except _Unplaceable as problem:
            entry[3] = str(problem)


def _journal_entries(snapshot: Snapshot) -> list[tuple[str, str]]:
    """Every journal section in the working file and every archive, to compare around a move."""
    found = []
    for text in _journal_files(snapshot).values():
        for heading, start, end in _journal_sections(text):
            found.append((heading, text[start:end]))
    return sorted(found)


def _locations(project: Project) -> dict[str, tuple[str, str]]:
    """Every archivable record id (and a contract's criteria) -> (file, owning id)."""
    found: dict[str, tuple[str, str]] = {}
    for group in (project.tasks, project.contracts.values(), project.debts, project.events,
                  project.assumptions):
        for item in group:
            found[item.id] = (item.source.file, item.id)
    for contract in project.contracts.values():
        for criterion in contract.criteria:
            found.setdefault(criterion.id, (contract.source.file, contract.id))
    return found


RECORD_RULES: tuple[RecordRule, ...] = (
    TaskRule(), ContractRule(), AssumptionRule(), DebtRule(), TraceRule(),
    BriefRule(), ReferenceRule(), ResponseRule(), HandoffRule(), JournalRule(),
)


def _why_kept(project: Project, task_id: str, unresolved: set[str], waiting: set[str]) -> str | None:
    # A task a coordinator still runs stays, with its ACTIVE brief (ADR-075).
    for b in project.briefs:
        if b.task == task_id and b.status == "ACTIVE":
            return f"brief {b.id} is ACTIVE"
    for a in project.assumptions:
        if task_id in a.tasks or task_id in a.references:
            if a.open:
                return f"assumption {a.id} is OPEN"
            if a.id in waiting:
                return f"a response to {a.id} awaits reconciliation"
    for d in project.debts_for(task_id):
        if d.status not in DEBT_CLOSED:
            return f"debt {d.id} is {d.status}"
    for e in project.events:
        if e.id in unresolved and (e.task == task_id or task_id in e.affects):
            return f"failure {e.id} is unresolved"
    return None


def archive_mode(root: Path, snapshot: Snapshot | None = None, destinations: Iterable[str] = ()) -> str:
    """Git recovery requires every captured and prospective file to be trackable."""
    names = snapshot.files if snapshot is not None else None
    return archive_recovery.mode(root, names, destinations)


def _inventory(snapshot: Snapshot, destinations: Iterable[str]) -> list[dict[str, str]]:
    entries = {name: {"path": name, "type": "directory"}
               for name in snapshot.directories if name}
    for name, data in snapshot.files.items():
        entries[name] = {"path": name, "type": "file", "sha256": hashlib.sha256(data).hexdigest()}
    for name in destinations:
        name = snapshot.resolve(name)
        entries.setdefault(name, {"path": name, "type": "absent"})
    return [entries[name] for name in sorted(entries)]


def _plan_digest(root: Path, result: Plan) -> str:
    payload = {
        "inventory": _inventory(result.snapshot, result.changed_files),
        "selection": asdict(Selection(result.phase)), "mode": result.mode, "version": result.version,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def plan(project: Project, phase_id: str, root: Path | None = None, *, snapshot: Snapshot | None = None) -> Plan:
    if root is not None and snapshot is None:
        root = root.resolve()
        with _locked(root):
            return _captured_plan(root, phase_id)[1]
    selection = Selection(phase_id)
    selection.check(project)
    result = Plan(phase_id, snapshot=snapshot)
    if snapshot is not None:
        result.warnings = [*_journal_order_state(snapshot).warnings,
                           *_snapshot_handoff_order(snapshot).warnings]
    context = EligibilityContext(project, selection, root, result, snapshot)
    for rule in sorted(RECORD_RULES, key=lambda r: getattr(r, "after_records", False)):
        locations = {}
        for candidate in rule.candidates(context):
            if snapshot is not None:
                if candidate.source not in locations:
                    locations[candidate.source] = rule.sections(context.text(candidate.source))
                count = len(locations[candidate.source].get(candidate.id, []))
                if count > 1:
                    candidate = replace(candidate, reason=f"duplicate section heading ({count} occurrences)")
            result.candidates.append(candidate)
            if candidate.moves:
                result.record(candidate.kind, candidate.id)
            elif candidate.kind == "task":
                result.kept.append((candidate.id, candidate.reason))
    if root is not None:
        result.writes = _prepare_writes(root, result)
        result.changed_files = sorted(p.relative_to(snapshot.authority).as_posix() for p in result.writes)
        result.created_files = [name for name in result.changed_files if not snapshot.is_file(name)]
        result.mode, result.version = archive_mode(root, snapshot, result.changed_files), layout.version()
        result.digest = _plan_digest(root, result)
    return result


def _prepare_writes(root: Path, result: Plan) -> dict[Path, str]:
    writes: dict[Path, str] = {}
    cuts: dict[str, list[tuple[int, int]]] = {}
    snapshot = result.snapshot
    authority = snapshot.authority
    result.moved_bytes = 0
    journal_moves = [c.id for c in result.candidates if c.kind == "journal" and c.moves]
    journal_order = _journal_order(snapshot, journal_moves) if journal_moves else None
    handoff_moves = any(c.kind == "handoff" and c.moves for c in result.candidates)
    handoff = _snapshot_handoff_order(snapshot) if handoff_moves else None
    orders = {"journal": journal_order, "handoff": handoff}
    for rule in RECORD_RULES:
        groups: dict[tuple[str, str], list[str]] = {}
        for candidate in result.candidates:
            if candidate.kind == rule.kind and candidate.moves:
                groups.setdefault((candidate.source, candidate.destination), []).append(candidate.id)
        for (source, destination), ids in groups.items():
            target = authority / snapshot.resolve(destination)
            text = snapshot.text(source)
            locations = rule.sections(text)
            archived_text = writes.get(target)
            if archived_text is None and snapshot.is_file(destination):
                archived_text = snapshot.text(destination)
            phase = PurePosixPath(destination).parent.name
            by = ("`praukron handoff set`" if result.operation == "handoff"
                  else "`praukron archive` (ADR-067)")
            header = (f"# {rule.title} · {phase} (archived)\n\n"
                      f"Moved verbatim from {source} by {by}. Still authority.\n")
            if hasattr(rule, "place"):
                for record_id in ids:
                    if len(locations.get(record_id, [])) != 1:
                        raise ArchiveError(f"no unique '## ' section found for {record_id}")
                newline = "\r\n" if "\r\n" in text else "\n"
                base = archived_text if archived_text is not None else header.replace("\n", newline)
                entries = [(i, text[slice(*locations[i][0])]) for i in ids]
                new_archive = rule.place(base, entries, newline, orders.get(rule.kind))
                size = sum(len(section.encode()) for _, section in entries)
            else:
                _, new_archive, size = _move(text, archived_text, ids, None, header, locations=locations)
            cuts.setdefault(source, []).extend(locations[i][0] for i in ids)
            result.moved_bytes += size
            writes[target] = new_archive
    for source, spans in cuts.items():
        working = authority / snapshot.resolve(source)
        if working in writes:
            raise ArchiveError(f"a destination is also a working source: {source}", "invalid-target")
        writes[working] = _cut(snapshot.text(source), spans)[0]
    record_sources = {c.source for c in result.candidates
                      if c.moves and c.kind not in ("journal", "handoff")}
    if record_sources:
        orders_saved, breaks_saved = _record_orders(snapshot)
        for source in sorted(record_sources):
            rule = next(r for r in RECORD_RULES if r.kind not in ("journal", "handoff")
                        and source.casefold() == r.filename.casefold())
            text = snapshot.text(source)
            newline = "\r\n" if "\r\n" in text else "\n"
            located = rule.sections(text)
            working_ids = [i for i, _ in sorted(_blocks(text, rule.sections).items(),
                                                key=lambda item: item[1][0][0])]
            orders_saved[rule.filename] = _merged_order(orders_saved.get(rule.filename, []), working_ids)
            file_breaks = breaks_saved.setdefault(rule.filename, {})
            for candidate in result.candidates:
                if candidate.moves and candidate.source == source and len(located.get(candidate.id, [])) == 1:
                    count = _breaks(text[slice(*located[candidate.id][0])], newline)
                    if count != 2:
                        file_breaks[candidate.id] = count
                    else:
                        file_breaks.pop(candidate.id, None)
        writes[authority / snapshot.resolve(_RECORD_ORDER)] = _record_order_text(orders_saved, breaks_saved)
    if journal_order is not None:
        writes[authority / snapshot.resolve(_JOURNAL_ORDER)] = _journal_order_text(snapshot, journal_order)
    if handoff is not None:
        newline = "\r\n" if b"\r\n" in (snapshot.original(_HANDOFF_ORDER) or b"") else "\n"
        writes[authority / snapshot.resolve(_HANDOFF_ORDER)] = handoff.text().replace("\n", newline)
    return writes


@contextmanager
def _locked(root: Path):
    compiled = root / layout.COMPILED_DIR
    existed = compiled.exists()
    try:
        lock = _lock(root)
    except RespondError as busy:
        raise ArchiveError(str(busy), "lock-busy") from busy
    try:
        yield
    finally:
        lock.release()
        if not existed:
            try:
                compiled.rmdir()
            except OSError:
                pass


def _captured_plan(root: Path, phase_id: str) -> tuple[Project, Plan]:
    snapshot = Snapshot.capture(root / AUTHORITY_DIR)
    project = compiler.load(root, authority=snapshot.path())
    return project, plan(project, phase_id, root, snapshot=snapshot)


def preview(root: Path, phase_id: str) -> Plan:
    """Capture under the lock; leave no recovery record, manifest or projections."""
    root = root.resolve()
    try:
        with _locked(root):
            project, result = _captured_plan(root, phase_id)
            _check_valid(project, result.snapshot)
            return result
    except (ParseError, OSError, UnicodeError) as error:
        raise ArchiveError(f"cannot plan archive: {error}", "plan-failed") from error


def _check_valid(project: Project, snapshot: Snapshot | None = None) -> None:
    errors = validate.errors(validate.check(project, snapshot=snapshot))
    if errors:
        raise ArchiveError(f"validate reports {len(errors)} errors; fix them before archiving",
                           "validation-failed")


def _cut(working: str, spans: list[tuple[int, int]]) -> tuple[str, list[str]]:
    kept, moved, last = [], [], 0
    for start, end in sorted(spans):
        if start < last:
            raise ArchiveError("moving sections overlap", "overlapping-sections")
        kept.append(working[last:start])
        moved.append(working[start:end].rstrip("\r\n"))
        last = end
    kept.append(working[last:])
    return "".join(kept), moved


def _move(working: str, archived: str | None, ids: list[str], pattern, header: str, *,
          locations: dict[str, list[tuple[int, int]]] | None = None) -> tuple[str, str, int]:
    """Cut uniquely located sections and append them to one destination."""
    locations = section_locations(working, pattern) if locations is None else locations
    for record_id in ids:
        if len(locations.get(record_id, [])) != 1:
            raise ArchiveError(f"no unique '## ' section found for {record_id}")
    kept, moved = _cut(working, [locations[i][0] for i in ids])
    newline = "\r\n" if "\r\n" in working else "\n"
    base = archived if archived is not None else header.replace("\n", newline)
    sections = (newline * 2).join(moved)
    archive_text = base.rstrip("\r\n") + newline * 2 + sections + newline
    return kept, archive_text, sum(len(m.encode()) for m in moved)


def _records(project: Project) -> dict[str, object]:
    """All archived record types as authored, without where they live."""
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k != "source"}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    return {
        "tasks": {t.id: strip(asdict(t)) for t in project.tasks},
        "contracts": {c.id: strip(asdict(c)) for c in project.contracts.values()},
        "assumptions": {a.id: strip(asdict(a)) for a in project.assumptions},
        "debts": {d.id: strip(asdict(d)) for d in project.debts},
        "events": {e.id: strip(asdict(e)) for e in project.events},
    }


def _followers(project: Project) -> dict[str, object]:
    """Briefs, conventions, code references and responses as authored, without where they live."""
    def strip(value):
        if isinstance(value, dict):
            return {k: strip(v) for k, v in value.items() if k != "source"}
        if isinstance(value, list):
            return [strip(v) for v in value]
        return value
    return {
        name: {r.id: strip(asdict(r)) for r in records}
        for name, records in (("briefs", project.briefs), ("conventions", project.conventions),
                              ("references", project.references), ("responses", project.responses))
    }


def _handoff_sections(snapshot: Snapshot) -> list[str]:
    """Every handoff section, working and archived, by digest, to compare around a move."""
    return sorted(_section_digest(text[s:e]) for text in _handoff_files(snapshot).values()
                  for spans in _handoff_locations(text).values() for s, e in spans)


def _execute(root: Path, project: Project, result: Plan, writes: dict[Path, bytes | None]) -> None:
    """Archive and restore share the same byte-exact, write-ahead transaction."""
    if result.mode == "git":
        archive_recovery.require_clean(root)
    if not writes:
        return
    authority = result.snapshot.authority
    originals = {path: result.snapshot.original(path.relative_to(authority).as_posix()) for path in writes}
    created = set()
    for path in writes:
        directory = path.parent
        while directory != authority:
            name = directory.relative_to(authority).as_posix()
            if result.snapshot.is_dir(name):
                break
            created.add(directory)
            directory = directory.parent
    created = sorted(created, key=lambda p: (len(p.parts), p.as_posix()))
    if result.mode == "git":
        result.recovery = archive_recovery.instructions(
            root, originals, result.phase, result.operation, directories=created, snapshot=result.snapshot)
    else:
        result.recovery = archive_recovery.backup(root, originals)
    before, journal_before = _records(project), _journal_entries(result.snapshot)
    followers_before, handoff_before = _followers(project), _handoff_sections(result.snapshot)
    order_path = authority / result.snapshot.resolve(_JOURNAL_ORDER)
    journal_moves = [c.id for c in result.candidates if c.kind == "journal" and c.moves]
    order_before = _journal_order(result.snapshot, journal_moves) if order_path in writes else None
    recovery = _write_recovery(root, originals, directories=created)
    try:
        for directory in created:
            directory.mkdir(exist_ok=True)
        with staged_replacements(root, recovery):
            for path, data in writes.items():
                if data is None:
                    path.unlink()
                else:
                    _replace(path, data)
        after = compiler.load(root)
        if _records(after) != before or _followers(after) != followers_before:
            raise ArchiveError("the records read back differently after the move")
        read_back = Snapshot.capture(result.snapshot.authority)
        if _handoff_sections(read_back) != handoff_before:
            raise ArchiveError("the handoff sections read back differently after the move")
        if _journal_entries(read_back) != journal_before:
            raise ArchiveError("the journal entries read back differently after the move")
        if order_before is not None and (not read_back.is_file(_JOURNAL_ORDER)
                                         or _journal_order(read_back, journal_moves) != order_before):
            raise ArchiveError("the journal order read back differently after the move")
        introduced = [finding for finding in validate.errors(validate.check(after, snapshot=read_back))
                      if finding.code != "interrupted-archive"]
        if introduced:
            raise ArchiveError("the move introduced validation errors: "
                               + "; ".join(f"{f.code}: {f.message}" for f in introduced))
        recovery.unlink()
    except Exception as failure:
        recover_archive(root)
        if isinstance(failure, ArchiveError):
            raise ArchiveError(f"nothing was moved: {failure}") from failure
        raise


@dataclass(frozen=True)
class _RestoreLocator:
    filename: str
    kind: str
    pattern: re.Pattern[str] | None = None

    def sections(self, text: str) -> dict[str, list[tuple[int, int]]]:
        return section_locations(text, self.pattern)


def _restore_rules() -> list:
    # Lifecycle records use the production rules; journal history only needs
    # a full-heading locator until its eligibility rule is installed.
    rules = {rule.filename: rule for rule in (_RestoreLocator("JOURNAL.md", "journal"), *RECORD_RULES)}
    return list(rules.values())


def _restore_writes(root: Path, phase_id: str, snapshot: Snapshot) -> tuple[Plan, dict[Path, bytes | None]]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.\-]*", phase_id) or ".." in phase_id:
        raise ArchiveError("invalid archive phase", "invalid-selection")
    authority = snapshot.authority
    directory = f"{ARCHIVE_DIR}/{phase_id}"
    if not snapshot.is_dir(directory):
        raise ArchiveError(f"no archive for {phase_id}", "unknown-archive")
    rules = {snapshot.resolve(f"{directory}/{rule.filename}"): rule for rule in _restore_rules()}
    result = Plan(phase_id, snapshot=snapshot, version=layout.version(), operation="restore")
    order_state = _journal_order_state(snapshot)
    result.warnings = order_state.warnings
    writes = {}
    for captured in snapshot.path(directory).iterdir():
        source = authority / captured.key
        rule = rules.get(captured.key)
        if rule is None or not captured.is_file():
            raise ArchiveError(f"unsupported archive path: {source.name}", "invalid-archive")
        target_name = snapshot.resolve(rule.filename)
        target = authority / target_name
        archived_bytes = captured.read_bytes()
        archived = archived_bytes.decode("utf-8")
        working = snapshot.original(rule.filename) or b""
        working_ids = set(rule.sections(working.decode("utf-8")))
        restored = []
        for record_id, spans in rule.sections(archived).items():
            # A handoff section has no id: its heading may repeat one in the working file.
            if (len(spans) != 1 or record_id in working_ids and rule.kind != "handoff"
                    or rule.kind == "journal" and order_state.counts.get(record_id, 0) != 1):
                raise ArchiveError(f"record already exists or has duplicate sections: {record_id}", "id-collision")
            working_ids.add(record_id)
            if rule.kind == "journal" and _entry_date(record_id) in order_state.blocked:
                result.candidates.append(Candidate(record_id, rule.kind, captured.key, target_name,
                                                   order_state.blocked[_entry_date(record_id)]))
                continue
            start, end = spans[0]
            data = archived[start:end].encode("utf-8")
            restored.append((start, data, record_id))
            result.moved_bytes += len(data)
            result.candidates.append(Candidate(record_id, rule.kind, captured.key, target_name))
            result.record(rule.kind, record_id)
        if restored and hasattr(rule, "restore") and rule.kind != "journal":
            # Responses return in number order, handoff sections by their recorded order.
            newline = "\r\n" if b"\r\n" in (working or archived_bytes) else "\n"
            entries = [(key, data.decode("utf-8")) for _, data, key in sorted(restored)]
            writes[target] = rule.restore(working.decode("utf-8"), entries, newline, snapshot).encode("utf-8")
            writes[source] = None
        elif restored and hasattr(rule, "restore"):
            newline = "\r\n" if b"\r\n" in (working or archived_bytes) else "\n"
            entries = [(heading, data.decode("utf-8")) for _, data, heading in sorted(restored)]
            order = _journal_order(snapshot, [heading for heading, _ in entries])
            writes[target] = rule.restore(working.decode("utf-8"), entries, newline, order).encode("utf-8")
            spans = [rule.sections(archived)[heading][0] for heading, _ in entries]
            kept = _cut(archived, spans)[0]
            writes[source] = kept.encode("utf-8") if rule.sections(kept) else None
            writes[authority / snapshot.resolve(_JOURNAL_ORDER)] = _journal_order_text(snapshot, order).encode("utf-8")
        elif restored:
            newline = b"\r\n" if b"\r\n" in (working or archived_bytes) else b"\n"
            combined = working
            saved_orders, saved_breaks = _record_orders(snapshot)
            record_order = saved_orders.get(rule.filename, [])
            for _, data, record_id in sorted(restored):
                placed = _place_record(combined.decode("utf-8"), data.decode("utf-8").replace("\r\n", "\n")
                                       .replace("\n", newline.decode()), record_id, record_order,
                                       rule.sections, newline.decode(),
                                       saved_breaks.get(rule.filename, {}).get(record_id, 2))
                if placed is not None:
                    combined = placed.encode("utf-8")
                    continue
                if combined and not combined.endswith(newline * 2):
                    combined += newline if combined.endswith(newline) else newline * 2
                combined += data.replace(b"\r\n", b"\n").replace(b"\n", newline)
            writes[target] = combined
            writes[source] = None
    if not writes and not result.candidates:
        raise ArchiveError(f"no records in archive for {phase_id}", "unknown-archive")
    result.changed_files = sorted(p.relative_to(authority).as_posix() for p in writes)
    result.created_files = [name for name in result.changed_files if not snapshot.is_file(name)]
    result.mode = archive_mode(root, snapshot, result.changed_files)
    return result, writes


def restore(root: Path, phase_id: str, dry_run: bool = False) -> Plan:
    """Owner-only return of archived records, without rechecking eligibility."""
    root = root.resolve()
    with _locked(root):
        if recover_archive(root):
            raise ArchiveError("an interrupted archive was rolled back; try again", "recovered-write")
        snapshot = Snapshot.capture(root / AUTHORITY_DIR)
        result, writes = _restore_writes(root, phase_id, snapshot)
        project = compiler.load(root, authority=snapshot.path())
        # A returned record may repair a reference the current loader cannot
        # resolve yet. Validate the proposed state before backing up or writing.
        files = dict(snapshot.files)
        for path, data in writes.items():
            name = path.relative_to(snapshot.authority).as_posix()
            if data is None:
                files.pop(name, None)
            else:
                files[name] = data
        proposed = replace(snapshot, files=MappingProxyType(files))
        _check_valid(compiler.load(root, authority=proposed.path()), proposed)
        if not dry_run:
            _execute(root, project, result, writes)
        return result


def archive(root: Path, phase_id: str, dry_run: bool = False, *, digest: str | None = None) -> Plan:
    root = root.resolve()
    with _locked(root):
        if recover_archive(root):
            raise ArchiveError("an interrupted archive was rolled back; try again", "recovered-write")
        try:
            project, result = _captured_plan(root, phase_id)
        except (ArchiveError, ParseError, OSError, UnicodeError) as error:
            if digest is not None:
                raise ArchiveError("plan no longer matches the chronicle; run archive plan again",
                                   "stale-plan") from error
            raise
        if digest is not None and digest != result.digest:
            raise ArchiveError("plan no longer matches the chronicle; run archive plan again", "stale-plan")
        _check_valid(project, result.snapshot)
        if not dry_run:
            _execute(root, project, result, {p: text.encode("utf-8") for p, text in result.writes.items()})
        return result

@dataclass(frozen=True)
class Due:
    """A working file over NOTICE_BYTES that an archive plan would shrink."""

    file: str
    size: int
    phases: tuple[str, ...]

    @property
    def command(self) -> str:
        return f"praukron archive plan {self.phases[0]}"

    def line(self) -> str:
        return (f"{self.file} is {self.size:,} bytes, over {NOTICE_BYTES:,}; records can move for "
                f"{', '.join(self.phases)}. The owner runs `{self.command}`, then "
                f"`praukron archive apply {self.phases[0]} --plan <digest>`.")

    def as_json(self) -> dict[str, object]:
        return {"file": self.file, "bytes": self.size, "threshold": NOTICE_BYTES,
                "phases": list(self.phases), "command": self.command}


def due(project: Project, root: Path | str) -> list[Due]:
    """Which working files are over NOTICE_BYTES and have a record a plan would move.

    It reads nothing when no file is over the threshold: one stat per record
    file. Otherwise it plans each COMPLETE phase and P-NONE from the loaded
    project, without a snapshot, locks or writes; only an oversized JOURNAL.md
    reads the journals, as journal eligibility needs their text. It never
    moves anything: only `archive apply` does, on the owner's command.
    """
    authority = Path(root) / AUTHORITY_DIR
    sizes: dict[str, int] = {}
    for rule in RECORD_RULES:
        try:
            size = (authority / rule.filename).stat().st_size
        except OSError:
            continue
        if size > NOTICE_BYTES:
            sizes[rule.filename] = size
    if not sizes:
        return []
    journals = None
    if "JOURNAL.md" in sizes:
        try:
            journals = Snapshot.capture_journals(authority)
        except (OSError, UnicodeError):
            journals = None
    journal_rule = next(rule for rule in RECORD_RULES if rule.kind == "journal")
    phases = [phase.id for phase in project.phases if phase.status == "COMPLETE"] + [NO_PHASE]
    found: dict[str, list[str]] = {name: [] for name in sizes}
    for phase in phases:
        try:
            result = plan(project, phase)
            if journals is not None:
                context = EligibilityContext(project, Selection(phase), None, result, journals)
                result.candidates.extend(journal_rule.candidates(context))
        except (ArchiveError, KeyError, ValueError):
            continue
        for candidate in result.candidates:
            if candidate.moves and candidate.source in found and phase not in found[candidate.source]:
                found[candidate.source].append(phase)
    return [Due(name, size, tuple(found[name])) for name, size in sizes.items() if found[name]]


__all__ = ["ArchiveError", "Candidate", "EligibilityContext", "Plan", "RecordRule",
           "RECORD_RULES", "IdRule", "Selection", "Snapshot", "latest_phase", "section_locations",
           "archive", "archive_mode", "due", "Due", "NOTICE_BYTES", "plan", "preview", "restore",
           "handoff_roll", "handoff_digests", "section_digest"]
