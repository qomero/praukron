"""Cross-document validation.

Errors are structural facts that make compiled state untrustworthy. Warnings
are conditions worth seeing that do not. Neither is a matter of taste: a
reviewer's preference never becomes a finding here.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import freeze, layers
from .layout import ARCHIVE_DIR, AUTHORITY_DIR, RECOVERY_DIR
from .snapshot import Snapshot
from .model import (
    ASSUMPTION_STATUSES,
    BRIEF_STATUSES,
    CONVENTION_STATUSES,
    COORDINATION_ROLES,
    CRITERION_STATES,
    IMPACTS,
    MAP_KINDS,
    NOTIFY_CHANNELS,
    OWNER_TICKETS,
    TICKET_TYPES,
    POLICY_GROUPS,
    RESPONSE_ACTIONS,
    RESPONSE_STATUS,
    GITHUB_LOGIN,
    TASK_AUTHORITIES,
    VERIFY,
    DEBT_STATUSES,
    DECISION_ORIGINS,
    DOMAINS,
    TRIGGER_STATES,
    EVENT_OUTCOMES,
    EVENT_TYPES,
    EVIDENCE_CLASSES,
    GATE_STATUSES,
    NO_PHASE,
    PHASE_STATUSES,
    REFERENCE_AUTHORIZATIONS,
    REFERENCE_CLASSES,
    REFERENCE_KINDS,
    REFERENCE_LIFECYCLES,
    REFERENCE_RELATIONS,
    REFERENCE_SCOPES,
    REFERENCE_SOURCES,
    REFERENCE_VERIFICATIONS,
    STATUSES,
    VALIDATIONS,
    VALIDATION_STATES,
    VERIFIED_STATES,
    Finding,
    Project,
    reference_path_problem,
)


def _cycles(project: Project) -> list[list[str]]:
    """Every dependency cycle, each reported once from its lowest member."""
    graph = {task.id: task.dependencies for task in project.tasks}
    found: list[list[str]] = []
    seen_signatures: set[frozenset[str]] = set()
    state: dict[str, int] = {}

    def walk(node: str, trail: list[str]) -> None:
        state[node] = 1
        for dependency in graph.get(node, []):
            if dependency not in graph:
                continue
            if state.get(dependency) == 1:
                cycle = trail[trail.index(dependency) :] + [dependency]
                signature = frozenset(cycle)
                if signature not in seen_signatures:
                    seen_signatures.add(signature)
                    found.append(cycle)
            elif state.get(dependency, 0) == 0:
                walk(dependency, [*trail, dependency])
        state[node] = 2

    for task_id in graph:
        if state.get(task_id, 0) == 0:
            walk(task_id, [task_id])
    return found


# A backticked, repository-relative file path: at least one directory, and a
# last segment with an extension. Branch names (`feature/work`), commands, and
# directories do not match, which keeps the check quiet about prose.
_CITED_PATH = re.compile(r"`((?:[\w.\-]+/)+[\w\-][\w.\-]*\.[A-Za-z0-9]+)`")


def stale_references(project: Project) -> list[Finding]:
    """Paths the current-state documents cite that no longer exist.

    Handoff and intent are prose, so nothing else resolves what they point at;
    the continuity pilot found a handoff sending agents to a moved path. This
    This prose-path check reads the filesystem and only warns.
    """
    root = Path(project.root)
    authority = root / AUTHORITY_DIR
    findings: list[Finding] = []
    for name, text in (("HANDOFF.md", project.handoff), ("INTENT.md", project.intent)):
        seen: set[str] = set()
        for cited in _CITED_PATH.findall(text):
            if cited in seen or cited.startswith("../") or "//" in cited:
                continue
            seen.add(cited)
            if not ((root / cited).exists() or (authority / cited).exists()):
                findings.append(
                    Finding("warning", "stale-reference", f"cites `{cited}`, which does not exist", name)
                )
    return findings


# Values that look like credentials. A trace is evidence for review; it must
# never become the place a token is published (ADR-045).
_SECRET = re.compile(
    r"(ghp_|gho_|ghs_|github_pat_|xox[abprs]-|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_\-]{16,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:password|passwd|secret|token|api[_-]?key)\s*[=:]\s*\S+)",
    re.IGNORECASE,
)
_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2})?(\.\d+)?(Z|[+-]\d{2}:?\d{2})?)?$")


def domain_findings(project: Project) -> list[Finding]:
    """Domain validity and execution structure (ADR-045)."""
    findings: list[Finding] = []
    exit_authorities = {p.exit_authority: p.id for p in project.phases if p.exit_authority}
    for task in project.tasks:
        where = f"{task.source.file}#{task.id}"
        if task.declared_domain and task.declared_domain not in DOMAINS:
            findings.append(Finding(
                "error", "invalid-domain",
                f"'{task.declared_domain}' is not a domain; use execution or operations", where,
            ))
        elif task.domain_source == "unresolved":
            findings.append(Finding(
                "warning", "ambiguous-domain",
                "phase-independent task with no Domain; counted as execution until one is declared",
                where,
            ))
        if not task.execution and not task.phase_independent:
            findings.append(Finding(
                "warning", "operations-in-phase",
                f"operations task names phase {task.phase}; it is not counted in that phase's progress",
                where,
            ))
        if not task.execution and task.id in exit_authorities:
            findings.append(Finding(
                "warning", "operations-exit-authority",
                f"operations task is the exit authority of {exit_authorities[task.id]}", where,
            ))
    return findings


def trace_findings(project: Project) -> list[Finding]:
    """Trace consistency. Strict about the trace's own structure, lenient about
    what it names, so a project can start recording without its history first
    being perfect."""
    findings: list[Finding] = []
    ids: set[str] = set()
    known = (
        {t.id for t in project.tasks}
        | {g.id for g in project.gates}
        | {p.id for p in project.phases}
        | {d.id for d in project.decisions}
        | set(project.contracts)
        | {c.id for contract in project.contracts.values() for c in contract.criteria}
        | {a.id for a in project.assumptions}
        | {d.id for d in project.debts}
        | {e.id for e in project.events}
    )
    event_ids = {e.id for e in project.events}
    for event in project.events:
        where = f"{event.source.file}#{event.id}"
        if event.id in ids:
            findings.append(Finding("error", "duplicate-event", f"event {event.id} is defined more than once", where))
        ids.add(event.id)
        if event.type not in EVENT_TYPES:
            findings.append(Finding("error", "invalid-event-type", f"'{event.type}' is not an event type", where))
        if event.outcome not in EVENT_OUTCOMES:
            findings.append(Finding("error", "invalid-event-outcome", f"'{event.outcome}' is not an outcome", where))
        for field_name, reference in (("Parent", event.parent), ("Retry of", event.retry_of)):
            if reference and reference not in event_ids:
                findings.append(Finding(
                    "error", "unknown-event-reference", f"{field_name} names {reference}, which is not an event", where,
                ))
            if reference == event.id:
                findings.append(Finding("error", "self-referencing-event", f"{field_name} names the event itself", where))
        if event.task and event.task not in {t.id for t in project.tasks}:
            findings.append(Finding("warning", "unknown-event-task", f"names task {event.task}, which does not exist", where))
        for reference in event.affects:
            if reference not in known:
                findings.append(Finding("warning", "unknown-event-affects", f"affects {reference}, which is not in the chronicle", where))
        if event.time and not _TIME.match(event.time):
            findings.append(Finding("warning", "invalid-event-time", f"'{event.time}' is not an ISO date or time", where))
        text = " ".join(filter(None, (
            event.title, event.tool, event.target, event.error, event.artifact, event.evidence, event.agent,
        )))
        if _SECRET.search(text):
            findings.append(Finding(
                "warning", "possible-secret", "event text looks like it contains a credential; remove it", where,
            ))
    return findings


def debt_findings(project: Project) -> list[Finding]:
    """Technical debt lifecycle and lineage (ADR-046)."""
    findings: list[Finding] = []
    task_ids = {t.id for t in project.tasks}
    decision_ids = {d.id for d in project.decisions}
    seen: set[str] = set()
    for debt in project.debts:
        where = f"{debt.source.file}#{debt.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, message, where))

        def warn(code: str, message: str) -> None:
            findings.append(Finding("warning", code, message, where))

        if debt.id in seen:
            error("duplicate-debt", f"debt {debt.id} is defined more than once")
        seen.add(debt.id)
        if debt.status not in DEBT_STATUSES:
            error("invalid-debt-status", f"'{debt.status}' is not a debt status")
        if debt.trigger_state not in TRIGGER_STATES:
            error("invalid-trigger-state", f"'{debt.trigger_state}' is not a trigger state")
        if not debt.debt:
            error("debt-without-description", "debt states no Debt")
        if not debt.exit_condition:
            error("debt-without-exit", "debt states no Exit condition, so it can never be resolved")
        if not debt.trigger and debt.status not in ("OPEN", "RESOLVED", "INVALIDATED"):
            warn("debt-without-trigger", "carried debt states no Trigger for when it stops being acceptable")
        if debt.status == "SCHEDULED" and not debt.linked_tasks:
            error("scheduled-debt-without-task", "SCHEDULED debt links no repayment task")
        if debt.closed and not debt.resolution:
            error("closed-debt-without-resolution", f"{debt.status} debt records no Resolution")
        for reference in debt.introduced_by:
            if reference.startswith("ADR-") and reference not in decision_ids:
                error("unknown-debt-reference", f"introduced by {reference}, which has no ADR file")
            elif reference.startswith("T-") and reference not in task_ids:
                error("unknown-debt-reference", f"introduced by {reference}, which is not a task")
        for task_id in debt.linked_tasks:
            if task_id not in task_ids:
                error("unknown-debt-reference", f"links {task_id}, which is not a task")
        if debt.status == "RESOLVED":
            open_tasks = [t for t in debt.linked_tasks if project.task(t) and not project.task(t).closed]
            if open_tasks:
                warn("resolved-debt-open-task", f"RESOLVED while {', '.join(open_tasks)} is still open")
        if debt.trigger_state == "REACHED" and debt.status in ("OPEN", "ACCEPTED"):
            warn("debt-trigger-reached", "trigger reached but no repayment is scheduled")
    return findings


# Past this a record costs more than the packet it rides in should (ADR-075).
COORDINATION_TOKENS = 2000


def coordination_findings(project: Project) -> list[Finding]:
    """Conventions and briefs in COORDINATION.md and what they refer to (ADR-075)."""
    findings: list[Finding] = []
    task_ids = {t.id for t in project.tasks}
    conventions = {c.id: c for c in project.conventions}
    seen: set[str] = set()
    active: dict[str, str] = {}
    for record in [*project.conventions, *project.briefs]:
        where = f"{record.source.file}#{record.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, message, where))

        def warn(code: str, message: str) -> None:
            findings.append(Finding("warning", code, message, where))

        if record.id in seen:
            error("duplicate-coordination-record", f"{record.id} is defined more than once")
        seen.add(record.id)
        if _SECRET.search(record.text):
            warn("possible-secret", "record text looks like it contains a credential; name where it is found instead")
        if (len(record.text) + 3) // 4 > COORDINATION_TOKENS:
            warn("long-coordination-record",
                 f"{record.id} exceeds {COORDINATION_TOKENS:,} estimated tokens; every packet that "
                 "carries it pays for it, so keep it to what the contract does not say")
        if record.id.startswith("CV-"):
            if record.source.file.startswith(f"{ARCHIVE_DIR}/"):
                error("archived-convention",
                      "conventions never move to an archive; return it to COORDINATION.md")
            if record.status not in CONVENTION_STATUSES:
                error("invalid-convention-status", f"'{record.status}' is not a convention status")
            for role in record.roles:
                if role not in COORDINATION_ROLES:
                    error("invalid-convention-role", f"'{role}' is not a coordination role")
            continue
        if record.status not in BRIEF_STATUSES:
            error("invalid-brief-status", f"'{record.status}' is not a brief status")
        elif record.status == "ACTIVE" and record.source.file.startswith(f"{ARCHIVE_DIR}/"):
            error("archived-active-brief", "an ACTIVE brief keeps its task in the working files; "
                  "only a CLOSED brief moves to an archive")
        task = project.task(record.task)
        if record.task not in task_ids:
            error("unknown-brief-task", f"briefs {record.task}, which is not a task")
        elif record.status == "ACTIVE" and task is not None and task.closed:
            warn("active-brief-done-task", f"{record.task} is {task.status}; close the brief")
        if record.status == "ACTIVE":
            if record.task in active:
                error("multiple-active-briefs",
                      f"{record.task} already has ACTIVE brief {active[record.task]}")
            active.setdefault(record.task, record.id)
        if record.conventions is None:
            error("brief-without-conventions",
                  "brief has no Conventions field; list the CV ids it rests on, or write 'none'")
        for convention_id in record.conventions or []:
            convention = conventions.get(convention_id)
            if convention is None:
                error("unknown-brief-convention", f"rests on {convention_id}, which is not a convention")
            elif record.status == "ACTIVE" and convention.status != "ACTIVE":
                error("retired-brief-convention", f"rests on {convention_id}, which is {convention.status}")
    return findings


_REFERENCE_VALUES = (
    ("Relation", "relation", REFERENCE_RELATIONS),
    ("Scope", "scope", REFERENCE_SCOPES),
    ("Verification", "verification", REFERENCE_VERIFICATIONS),
    ("Authorization", "authorization", REFERENCE_AUTHORIZATIONS),
    ("Source", "provenance", REFERENCE_SOURCES),
    ("Kind", "kind", REFERENCE_KINDS),
    ("Class", "code_class", REFERENCE_CLASSES),
    ("Lifecycle", "lifecycle", REFERENCE_LIFECYCLES),
)


def reference_findings(project: Project) -> list[Finding]:
    """Task-code references in CODE.md (SPEC §2.9). Anchors on tasks are not
    checked here: they were valid before references existed and stay so."""
    findings: list[Finding] = []
    task_ids = {t.id for t in project.tasks}
    reference_ids = {r.id for r in project.references}
    replaced = {r.replaces for r in project.references if r.replaces}
    responses = {r.id for r in project.responses}
    accepted = {d.id for d in project.decisions if d.status == "ACCEPTED"}
    seen: set[str] = set()
    repeated: dict[tuple, str] = {}
    for reference in project.references:
        where = f"{reference.source.file}#{reference.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, f"{reference.id}: {message}", where))

        if reference.id in seen:
            error("duplicate-reference", "the reference is defined more than once")
        seen.add(reference.id)
        if reference.task not in task_ids:
            error("unknown-reference-task", f"names task {reference.task}, which is not a task")
        elif not re.fullmatch(rf"CR-{re.escape(reference.task)}-[0-9]{{2,}}", reference.id):
            error("invalid-reference-value",
                  f"the identifier must be CR-{reference.task}-<nn> for Task {reference.task}")
        problem = reference_path_problem(reference.path)
        if problem:
            error("invalid-reference-path", f"Path '{reference.path}': {problem}; it is not compiled")
        for label, attribute, allowed in _REFERENCE_VALUES:
            value = getattr(reference, attribute)
            if value is not None and value not in allowed:
                error("invalid-reference-value",
                      f"{label} '{value}' is not one of {', '.join(allowed)}")
        if reference.confidence is not None and reference.confidence_value is None:
            error("invalid-reference-value",
                  f"Confidence '{reference.confidence}' is not a number from 0 to 1")
        if reference.lines is not None and not re.fullmatch(r"[0-9]+-[0-9]+", reference.lines):
            error("invalid-reference-value", f"Lines '{reference.lines}' is not start-end")
        if reference.symbol and not reference.kind:
            error("symbol-without-kind", "names a Symbol but no Kind")
        if reference.authorization == "authorized" and not (
                reference.authorized_by in responses or reference.authorized_by in accepted):
            error("authorized-without-authority",
                  "is authorized, but Authorized by names no owner response or accepted ADR"
                  if reference.authorized_by else "is authorized with no Authorized by")
        if reference.provenance == "graph_provider" and not reference.provider:
            error("provider-missing", "Source is graph_provider but no Provider is named")
        if reference.replaces and reference.replaces not in reference_ids:
            error("unknown-replaced-reference", f"replaces {reference.replaces}, which is not a reference")
        artifact = reference.artifact
        if artifact is not None and reference.id not in replaced:
            key = (reference.task, artifact, reference.relation, reference.scope)
            if key in repeated and repeated[key] != reference.id:
                findings.append(Finding(
                    "warning", "repeated-reference",
                    f"{reference.id}: records the same task, artifact, relation and scope as "
                    f"{repeated[key]}; replace or withdraw one", where))
            repeated.setdefault(key, reference.id)
        text = " ".join(filter(None, (
            reference.title, reference.path, reference.symbol, reference.evidence,
            reference.withdrawn, reference.recorded, reference.provider,
        )))
        if _SECRET.search(text):
            findings.append(Finding(
                "warning", "possible-secret",
                f"{reference.id}: record text looks like it contains a credential; name where it is found instead",
                where))
    findings += _verified_unattributed(project)
    return findings


def _verified_unattributed(project: Project) -> list[Finding]:
    """Captures written before T-SCOPE-ATTRIB-01: unresolved attribution recorded as verified.

    A warning, never an error, so an installed chronicle keeps validating; one
    per task, at its first such record."""
    replaced = {r.replaces for r in project.references if r.replaces and not r.legacy}
    by_task: dict[str, list] = {}
    for reference in project.references:
        if (reference.scope == "observed" and reference.lifecycle == "unresolved"
                and reference.verification == "verified"
                and reference.provenance in ("git_diff", "static_analysis")
                and reference.id not in replaced and not reference.withdrawn):
            by_task.setdefault(reference.task, []).append(reference)
    findings = []
    for task_id, held in by_task.items():
        count = len(held)
        findings.append(Finding(
            "warning", "unattributed-verified-references",
            f"{task_id}: {count} current {'reference is' if count == 1 else 'references are'} unresolved "
            f"attribution but recorded Verification verified ({', '.join(r.id for r in held[:3])}"
            f"{', …' if count > 3 else ''}); the task is not shown to have made these changes. Settle them with "
            f"a named capture over the task's own range (`praukron scope capture {task_id} --base <rev> "
            f"--head <rev>`) or with `praukron ref set` on each record (confirm with evidence, or withdraw)",
            f"{held[0].source.file}#{held[0].id}"))
    return findings


_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def authority_findings(project: Project) -> list[Finding]:
    """Grants in AUTHORITY.md, verifications made under them, DELEGATE_VERIFIED."""
    from .authority import IN_PERSON, PROJECT_SCOPE, built, capability, same_name

    findings: list[Finding] = []
    known = ({t.id for t in project.tasks} | {m.id for m in project.modules}
             | {p.id for p in project.phases})
    seen: set[str] = set()
    for g in project.grants:
        where = f"{g.source.file}#{g.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, f"{g.id}: {message}", where))

        if g.id in seen:
            error("duplicate-grant", "the grant is defined more than once")
        seen.add(g.id)
        found = capability(g.capability)
        if found is None or found.kind != "grant":
            error("unknown-capability", f"'{g.capability}' is not a capability that can be granted")
        if not g.scope:
            error("grant-without-scope", "states no Scope; the whole project is never assumed: write "
                                         "`project` or name tasks, modules or phases")
        elif any(s.lower() == PROJECT_SCOPE for s in g.scope) and len(g.scope) > 1:
            error("invalid-grant-scope", "Scope is either `project` or a list of tasks, modules and phases")
        elif not g.whole_project:
            unknown = [s for s in g.scope if s not in known]
            if unknown:
                error("invalid-grant-scope", f"Scope names {', '.join(unknown)}, which is not a task, module or phase")
        if not g.delegate:
            error("incomplete-grant", "names no Delegate")
        if not g.granted_by:
            error("incomplete-grant", "names no Granted by")
        elif not project.is_owner(g.granted_by):
            error("grant-not-from-owner", f"Granted by {g.granted_by}, who is not named in an ACCEPTED ADR's Owners")
        if not g.date or not _DAY.match(g.date):
            error("incomplete-grant", "has no Date as YYYY-MM-DD")
        if g.until is not None and (not _DAY.match(g.until) or (g.date and g.until < g.date)):
            error("invalid-grant-until", f"Until '{g.until}' is not a YYYY-MM-DD date on or after its Date")
        if g.via not in IN_PERSON:
            error("grant-not-in-person", f"Via '{g.via}' is not {' or '.join(IN_PERSON)}: a grant arrives only "
                                         "from the owner in person")
        if g.revoked or g.revoked_by or g.revoked_via:
            if not (g.revoked and _DAY.match(g.revoked)) or (g.date and g.revoked < g.date):
                error("invalid-revocation", "Revoked is not a YYYY-MM-DD date on or after its Date")
            if not g.revoked_by or not project.is_owner(g.revoked_by):
                error("revocation-not-from-owner", "Revoked by names no login in an ACCEPTED ADR's Owners")
            if g.revoked_via not in IN_PERSON:
                error("revocation-not-in-person", f"Revoked via '{g.revoked_via}' is not {' or '.join(IN_PERSON)}")

    for r in project.responses:
        if not r.delegated:
            continue
        where = f"{r.source.file}#{r.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, f"{r.id}: {message}", where))

        task = project.task(r.target)
        g = project.grant(r.grant or "")
        if r.action != VERIFY:
            error("invalid-delegation", "only VERIFY is recorded on the owner's authority")
        if not r.delegate or not r.grant:
            error("invalid-delegation", "a delegated VERIFY names both its Delegate and its Grant")
        if r.grant and g is None:
            error("unknown-delegation", f"rests on {r.grant}, which is not a grant in AUTHORITY.md")
            continue
        if g is None or task is None:
            continue
        if g.capability != "verify":
            error("delegation-wrong-capability", f"{g.id} grants {g.capability}, not verify")
        if not same_name(g.delegate, r.delegate):
            error("delegation-wrong-delegate", f"{g.id} is for {g.delegate}, not {r.delegate}")
        if not g.covers(task):
            error("delegation-does-not-cover", f"{g.id} does not cover {task.id}")
        if not (r.date and g.in_force_on(r.date)):
            error("delegation-not-in-force", f"{g.id} was not in force on {r.date}")
        if r.on_authority_of and g.granted_by and not same_name(r.on_authority_of, g.granted_by):
            error("invalid-delegation", f"On authority of {r.on_authority_of}, but {g.id} was granted by {g.granted_by}")
        if r.delegate and built(task, r.delegate):
            error("delegate-built-task", f"{r.delegate} built {task.id} (Owner: {task.owner}); "
                                         "the one who verifies is never the one who built")

    for task in project.tasks:
        if task.validation != "DELEGATE_VERIFIED":
            continue
        where = f"{task.source.file}#{task.id}"
        if not project.verified_by_delegate(task.id):
            findings.append(Finding("error", "delegate-verification-without-response",
                                    "DELEGATE_VERIFIED needs a VERIFY a delegate recorded under a grant "
                                    f"(`praukron respond {task.id} VERIFY --delegate <agent>`)", where))
        elif project.verified_by_owner(task.id):
            findings.append(Finding("warning", "delegate-verification-superseded",
                                    "the owner has since verified in person; set Validation to HUMAN_VERIFIED",
                                    where))
    return findings


_RECORD_ID = re.compile(r"^(ADR-[0-9]+|AC-[A-Za-z0-9.\-]+|T-[A-Za-z0-9.\-]+)$")


def assumption_findings(project: Project) -> list[Finding]:
    """Assumptions, owner responses, owner-held tasks, and the policy (ADR-054, ADR-057)."""
    findings: list[Finding] = []
    task_ids = {t.id for t in project.tasks}
    decision_ids = {d.id for d in project.decisions}
    criterion_ids = {c.id for contract in project.contracts.values() for c in contract.criteria}
    contract_ids = set(project.contracts)
    assumption_ids = {a.id for a in project.assumptions}
    responses = {r.id: r for r in project.responses}
    policy = project.policy

    def known(reference: str) -> bool:
        if reference.startswith("ADR-"):
            return reference in decision_ids
        if reference.startswith("AC-"):
            return reference in criterion_ids or reference in contract_ids
        return reference in task_ids

    seen: set[str] = set()
    for a in project.assumptions:
        where = f"{a.source.file}#{a.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, message, where))

        if a.id in seen:
            error("duplicate-assumption", f"assumption {a.id} is defined more than once")
        seen.add(a.id)
        if a.status not in ASSUMPTION_STATUSES:
            error("invalid-assumption-status", f"'{a.status}' is not an assumption status")
        if a.impact not in IMPACTS:
            error("invalid-impact", f"'{a.impact}' is not LOW, MEDIUM, or HIGH")
        if not a.tasks:
            error("assumption-without-task", "assumption names no task")
        for task_id in a.tasks:
            if task_id not in task_ids:
                error("unknown-assumption-reference", f"names task {task_id}, which does not exist")
        for reference in a.references:
            if not known(reference):
                error("unknown-assumption-reference", f"applied in {reference}, which does not exist")
        for reference in a.reconciled_by:
            if _RECORD_ID.match(reference) and not known(reference):
                error("unknown-assumption-reference", f"reconciled by {reference}, which does not exist")
        for response_id in a.responses:
            response = responses.get(response_id)
            if response is None:
                error("unknown-response-reference", f"lists response {response_id}, which does not exist")
            elif response.target != a.id:
                error("unknown-response-reference",
                      f"lists {response_id}, which answers {response.target}, not {a.id}")
        wanted = {v: k for k, v in RESPONSE_STATUS.items()}.get(a.status)
        if wanted and not any(r.action == wanted for r in project.responses_to(a.id)):
            error("status-without-response",
                  f"{a.status} but RESPONSES.md holds no {wanted} for {a.id}")
        if a.status in ("REVISED", "REJECTED", "WITHDRAWN") and not a.reconciled_by:
            error("missing-reconciliation", f"{a.status} but names nothing in Reconciled by")
        if a.permissions and a.impact != "HIGH":
            error("permission-not-high", "a permission assumption must be Impact: HIGH")
        if a.permissions and "permission" in policy.reserved:
            source = policy.decision or "the default policy"
            error("reserved-assumption",
                  f"assumes a permission choice, which {source} reserves for the owner")

    # Order is checked within each file: an archive holds the responses that
    # moved with their records, so numbers interleave across files.
    previous: dict[str, int] = {}
    seen_responses: set[str] = set()
    for r in project.responses:
        where = f"{r.source.file}#{r.id}"

        def error(code: str, message: str) -> None:
            findings.append(Finding("error", code, message, where))

        if r.id in seen_responses:
            error("duplicate-response", f"response {r.id} is defined more than once")
        seen_responses.add(r.id)
        number = int(r.id.split("-")[1])
        last = previous.get(r.source.file, 0)
        if number <= last:
            findings.append(Finding("warning", "response-order",
                                    f"{r.id} follows R-{last}; responses are append-only", where))
        previous[r.source.file] = max(last, number)
        if r.action not in RESPONSE_ACTIONS:
            error("invalid-response-action", f"'{r.action}' is not CONFIRM, REVISE, REJECT, GUIDE, or VERIFY")
        if r.target.startswith("A-"):
            if r.target not in assumption_ids:
                error("unknown-response-target", f"answers {r.target}, which does not exist")
            elif r.action == VERIFY:
                error("invalid-response-action", "VERIFY applies only to an Authority: owner task")
        elif r.target.startswith("T-"):
            if r.target not in task_ids:
                error("unknown-response-target", f"answers {r.target}, which does not exist")
            elif r.action in RESPONSE_STATUS:
                error("invalid-response-action", f"{r.action} applies to assumptions; a task takes GUIDE")
            elif r.action == VERIFY and not project.task(r.target).owner_held:
                error("invalid-response-action", "VERIFY applies only to an Authority: owner task")
        elif r.action == VERIFY:
            error("invalid-response-action", "VERIFY applies only to an Authority: owner task")
        else:
            error("unknown-response-target", f"'{r.target}' is neither an assumption nor a task")
        for field, value in (("By", r.by), ("Date", r.date), ("Via", r.via)):
            if not value:
                error("incomplete-response", f"response records no {field}")
        if not r.text.strip():
            error("incomplete-response", "response holds no quoted text")

    findings += _map_findings(project)
    for task in project.tasks:
        if task.authority is None:
            continue
        where = f"{task.source.file}#{task.id}"
        if task.authority not in TASK_AUTHORITIES:
            findings.append(Finding("error", "invalid-task-authority",
                                    f"'{task.authority}' is not a task authority; use owner", where))
        elif task.done and task.validation not in VERIFIED_STATES:
            findings.append(Finding("error", "owner-task-not-verified",
                                    "an Authority: owner task is DONE only with HUMAN_VERIFIED "
                                    "or DELEGATE_VERIFIED", where))
        if task.owner_held and task.validation == "HUMAN_VERIFIED" and not project.verified_by_owner(task.id):
            command = f".praukron/praukron respond {task.id} verify"
            windows_command = f".praukron/praukron.cmd respond {task.id} verify"
            findings.append(Finding("error", "verification-without-owner",
                                    "HUMAN_VERIFIED needs a VERIFY from a named owner; "
                                    "owner action: from the project root, run "
                                    f"`{command}` interactively "
                                    f"(Windows: `{windows_command}`). "
                                    "The active gh login must be named in an ACCEPTED ADR's Owners field; "
                                    "establish that owner declaration first if missing. "
                                    "Only the owner may do this, never an agent.", where,
                                    owner_action=(command, windows_command)))

    for task in project.tasks:
        if task.validation == "HUMAN_VERIFIED" and project.ticket(task) == "grilling":
            if not project.confirmed_by_owner(task.id):
                # One fixed message, so a later answer to the ticket is not read as a new error.
                findings.append(Finding(
                    "error", "grilling-verified-without-confirmation",
                    "a grilling ticket is HUMAN_VERIFIED only on the owner's typed confirmation, a GUIDE answer "
                    f"a login named in Owners typed with `praukron respond {task.id} GUIDE --confirm`; "
                    "this ticket has none",
                    f"{task.source.file}#{task.id}"))

    findings += authority_findings(project)

    named_owners = [decision for decision in project.decisions if decision.owners is not None]
    for decision in named_owners:
        where = f"{decision.source.file}#{decision.id}"
        invalid = [owner for owner in decision.owners if not GITHUB_LOGIN.match(owner)]
        if not decision.owners:
            findings.append(Finding("error", "invalid-owners", "Owners names no GitHub login", where))
        if invalid:
            findings.append(Finding("error", "invalid-owners",
                                    f"Owners contains invalid GitHub login(s): {', '.join(invalid)}", where))
    if (any(task.owner_held for task in project.tasks) or any(response.action == VERIFY for response in project.responses)) \
            and not project.owners_decision:
        findings.append(Finding("warning", "owners-missing",
                                "Authority: owner work exists but no ACCEPTED ADR names Owners", "ADR/"))

    for decision in project.decisions:
        if (decision.policy or "").lower() != "assumptions":
            continue
        where = f"{decision.source.file}#{decision.id}"
        if decision.reserved is None:
            findings.append(Finding("error", "incomplete-policy", "policy ADR states no Reserved", where))
        for group in decision.reserved or []:
            if group not in POLICY_GROUPS and group != "none":
                findings.append(Finding("error", "invalid-policy-group",
                                        f"'{group}' is not one of {', '.join(POLICY_GROUPS)}", where))
        if decision.notify and decision.notify not in NOTIFY_CHANNELS:
            findings.append(Finding("error", "invalid-policy-notify",
                                    f"'{decision.notify}' is not host or none", where))
    return findings


def journal_findings(project: Project, snapshot: Snapshot | None = None) -> list[Finding]:
    """ADR-072 diagnostics warn without blocking unrelated record writes.

    Archive/restore use this same analysis to keep only the affected journal
    entries. A captured/proposed authority must never be checked against disk.
    """
    from .archive import (_JOURNAL, _JOURNAL_ORDER, _ORDER_REPAIR, _journal_order_state,
                          journal_references)

    if snapshot is None and project.journal_validation is not None:
        return list(project.journal_validation)
    try:
        captured = snapshot if snapshot is not None else Snapshot.capture_journals(
            Path(project.root) / AUTHORITY_DIR)
        state = _journal_order_state(captured)
    except (OSError, UnicodeError) as error:
        findings = [Finding("warning", "invalid-journal-order", f"cannot read journal input: {error}. {_ORDER_REPAIR}",
                            _JOURNAL_ORDER)]
    else:
        findings = [Finding("warning", "invalid-journal-order", message, _JOURNAL_ORDER)
                    for message in dict.fromkeys(state.warnings)]
        findings.extend(Finding("warning", "duplicate-journal-heading",
                                f"heading appears {count} times across working/archived journals: {heading}; "
                                "reconcile the duplicate before restoring it", f"JOURNAL.md#{heading}")
                        for heading, count in state.counts.items() if count > 1)
        known = ({task.id for task in project.tasks} | set(project.contracts)
                 | {criterion.id for contract in project.contracts.values()
                    for criterion in contract.criteria}
                 | {decision.id for decision in project.decisions}
                 | {assumption.id for assumption in project.assumptions}
                 | {debt.id for debt in project.debts}
                 | {event.id for event in project.events})
        for name, text in state.files.items():
            for heading, start, end in state.sections[name]:
                where = f"{name}#{heading}"
                if name.casefold().startswith(f"{ARCHIVE_DIR}/") and not _JOURNAL.fullmatch(heading):
                    findings.append(Finding("error", "invalid-journal-heading",
                                            "archived journal heading must read '## YYYY-MM-DD — <title>'", where))
                reported = set()
                for reference in journal_references(text[start:end]):
                    if reference.problem:
                        findings.append(Finding("warning", "unknown-journal-reference",
                                                f"names {reference.text}, which is not a valid range: "
                                                f"{reference.problem}", where))
                        continue
                    span = "" if reference.ids == (reference.text,) else f" (in {reference.text})"
                    for named in reference.ids:
                        if named not in known and named not in reported:
                            reported.add(named)
                            findings.append(Finding("warning", "unknown-journal-reference",
                                                    f"names {named}{span}, which does not exist", where))
    if snapshot is None:
        project.journal_validation = list(findings)
    return findings


def archive_findings(project: Project, snapshot: Snapshot | None = None) -> list[Finding]:
    """Archive paths and placement that the normal record parsers cannot express."""
    from .archive import RECORD_RULES

    allowed = {rule.filename.casefold(): rule.filename for rule in RECORD_RULES}
    findings: list[Finding] = []
    if snapshot is not None:
        names = [(name, snapshot.resolve(f"{ARCHIVE_DIR}/{name.split('/')[1]}/"
                                        f"{allowed.get(name.split('/')[2].casefold(), '')}") == name)
                 for name in snapshot.files
                 if len(name.split("/")) == 3
                 and name.split("/")[0].casefold() == ARCHIVE_DIR
                 and name.split("/")[2].casefold().endswith(".md")]
        # Anything else inside archive/<phase>/ is refused by restore: other
        # extensions, nested files and empty directories. Names only, no bytes.
        refused = {"/".join(name.split("/")[:3]) for name in [*snapshot.files, *snapshot.directories]
                   if len(name.split("/")) > 3 and name.split("/")[0].casefold() == ARCHIVE_DIR}
        refused |= {name for name in snapshot.files
                    if len(name.split("/")) == 3 and name.split("/")[0].casefold() == ARCHIVE_DIR
                    and not name.split("/")[2].casefold().endswith(".md")}
        refused |= {name for name in snapshot.directories
                    if len(name.split("/")) == 3 and name.split("/")[0].casefold() == ARCHIVE_DIR}
    else:
        refused = set()
        names = []
        archive_root = Path(project.root) / AUTHORITY_DIR / ARCHIVE_DIR
        try:
            phases = tuple(archive_root.iterdir())
        except FileNotFoundError:
            phases = ()
        except OSError as error:
            findings.append(Finding("error", "invalid-archive-input",
                                    f"cannot inspect archive inputs: {error}", ARCHIVE_DIR))
            phases = ()
        for phase in phases:
            try:
                records = tuple(phase.iterdir())
            except NotADirectoryError:
                continue
            except OSError as error:
                where = phase.relative_to(archive_root.parent).as_posix()
                findings.append(Finding("error", "invalid-archive-input",
                                        f"cannot inspect archive inputs: {error}", where))
                continue
            for record in records:
                try:
                    if record.suffix.casefold() != ".md" or record.is_dir():
                        refused.add(record.relative_to(archive_root.parent).as_posix())
                        continue
                    if record.is_file():
                        expected = phase / allowed.get(record.name.casefold(), "")
                        names.append((record.relative_to(archive_root.parent).as_posix(),
                                      expected.is_file() and expected.samefile(record)))
                except OSError as error:
                    where = record.relative_to(archive_root.parent).as_posix()
                    findings.append(Finding("error", "invalid-archive-input",
                                            f"cannot inspect archive inputs: {error}", where))
    for name in sorted(refused):
        findings.append(Finding("warning", "unsupported-archive-path",
                                "restore refuses this path (unsupported archive path); remove it or move it "
                                "out of archive/ before relying on restore", name))
    for name, parsed in names:
        parts = name.split("/")
        expected = allowed.get(parts[2].casefold())
        if expected is None:
            findings.append(Finding("error", "invalid-archive-file",
                                    "archive files must be known record files under archive/<phase>/", name))
        elif not parsed:
            findings.append(Finding("warning", "case-mismatched-archive-filename",
                                    f"loader expects archive/<phase>/{expected}; this file is ignored", name))
    for task in project.tasks:
        parts = task.source.file.split("/")
        if len(parts) == 3 and parts[0].casefold() == ARCHIVE_DIR and parts[1] != task.phase:
            findings.append(Finding("warning", "wrong-archive-phase",
                                    f"task phase is {task.phase}, but it is stored in archive/{parts[1]}",
                                    f"{task.source.file}#{task.id}"))
    return findings


def check(project: Project, *, snapshot: Snapshot | None = None) -> list[Finding]:
    findings: list[Finding] = []

    recovery = Path(project.root) / RECOVERY_DIR
    for record in sorted(recovery.glob("archive-*.json")):
        findings.append(Finding(
            "error", "interrupted-archive",
            "an interrupted archive recovery record remains; run archive or respond to roll it back",
            record.relative_to(project.root).as_posix(),
        ))

    for record in sorted(recovery.glob("write-*.json")):
        findings.append(Finding(
            "error", "interrupted-write",
            "an interrupted write recovery record remains; run a write command to roll it back",
            record.relative_to(project.root).as_posix(),
        ))

    def error(code: str, message: str, where: str) -> None:
        findings.append(Finding("error", code, message, where))

    def warn(code: str, message: str, where: str) -> None:
        findings.append(Finding("warning", code, message, where))

    seen: set[str] = set()
    phase_ids = {phase.id for phase in project.phases} | {NO_PHASE}
    decision_ids = {decision.id for decision in project.decisions}
    task_ids = {task.id for task in project.tasks}
    module_ids = {module.id for module in project.modules}

    # The hierarchy (ADR-035): one thesis, modules in known phases, and tasks
    # owned by modules. A chronicle that has not adopted it yet stays readable
    # and compilable, with the conversion made visible (ADR-036).
    thesis_at = f"{project.thesis.source.file}#{project.thesis.source.anchor}"
    from .i18n import CATALOGUES
    if project.thesis.language and project.thesis.language not in CATALOGUES:
        warn("unsupported-language", f"dashboard language '{project.thesis.language}' is unsupported; using English", thesis_at)
    if not project.thesis.statement:
        if project.uses_modules:
            error("missing-thesis", "modules exist but THESIS.md has no Statement", thesis_at)
        elif project.tasks:
            warn("missing-thesis",
                 "no product thesis; author THESIS.md before converting tasks to modules",
                 thesis_at)
    seen_modules: set[str] = set()
    for module in project.modules:
        where = f"{module.source.file}#{module.id}"
        if module.id in seen_modules:
            error("duplicate-module", f"module {module.id} is defined more than once", where)
        seen_modules.add(module.id)
        if module.phase not in phase_ids:
            error("unknown-module-phase", f"module names unknown phase '{module.phase}'", where)

    for task in project.tasks:
        where = f"{task.source.file}#{task.id}"
        if task.module:
            if task.module not in module_ids:
                error("unknown-module", f"task names unknown module '{task.module}'", where)
            if task.legacy_phase:
                error("duplicate-phase-authority",
                      "task authors both Module and Phase; its phase comes from its module",
                      where)
        else:
            warn("legacy-task-phase",
                 f"task names phase {task.legacy_phase} directly; convert it to a Module", where)
        if task.id in seen:
            error("duplicate-task", f"task {task.id} is defined more than once", where)
        seen.add(task.id)

        if task.status not in STATUSES:
            error("invalid-status", f"'{task.status}' is not a known status", where)
        if task.validation not in VALIDATION_STATES:
            error(
                "invalid-validation",
                f"'{task.validation}' is not a known validation state",
                where,
            )
        if not task.module and task.phase not in phase_ids:
            error("unknown-phase", f"task names unknown phase '{task.phase}'", where)

        for dependency in task.dependencies:
            if dependency not in task_ids:
                error(
                    "unknown-dependency",
                    f"depends on {dependency}, which does not exist",
                    where,
                )
        for decision in task.decisions:
            if decision not in decision_ids:
                error(
                    "unknown-decision",
                    f"governed by {decision}, which has no ADR file",
                    where,
                )
        # WITHDRAWN is honest only with the decision that withdrew or
        # superseded the work; the field means nothing on any other status.
        if task.withdrawn and not task.withdrawn_by:
            error("withdrawn-without-decision",
                  "WITHDRAWN names no decision; add 'Withdrawn by: <ADR id>'", where)
        for decision in task.withdrawn_by:
            if decision not in decision_ids:
                error("unknown-decision",
                      f"withdrawn by {decision}, which has no ADR file", where)
        if task.withdrawn_by and not task.withdrawn:
            warn("withdrawn-by-not-withdrawn",
                 f"names 'Withdrawn by' but is {task.status}", where)
        if not task.closed:
            for dependency in task.dependencies:
                known = project.task(dependency)
                if known is not None and known.withdrawn:
                    warn("withdrawn-dependency",
                         f"depends on {dependency}, withdrawn by "
                         f"{', '.join(known.withdrawn_by) or 'no decision'}; it will not be done, "
                         "so this task waits until the dependency is removed or replaced", where)

        if not task.contract:
            error("missing-contract", "task has no AC reference", where)
        elif task.contract not in project.contracts:
            error(
                "unknown-contract",
                f"AC reference {task.contract} has no contract",
                where,
            )
        elif not project.contracts[task.contract].criteria:
            severity = error if task.done else warn
            severity(
                "empty-contract",
                f"contract {task.contract} states no criteria, so it sets no bar",
                where,
            )
        elif task.done:
            unresolved = [
                criterion.id
                for criterion in project.mandatory_criteria(task)
                if criterion.state != "PASS"
            ]
            if unresolved:
                error(
                    "unresolved-acceptance",
                    f"DONE with {len(unresolved)} unmet criteria: "
                    f"{', '.join(unresolved[:4])}",
                    where,
                )

        if not task.closed and task.evidence:
            warn("premature-evidence", f"{task.status} task carries evidence", where)
        if task.schedule.start and not (task.schedule.end or task.schedule.estimate):
            warn(
                "partial-schedule",
                "scheduled task has no estimate or end date",
                where,
            )

    criterion_ids: set[str] = set()
    referenced = {task.contract for task in project.tasks}
    for contract in project.contracts.values():
        where = f"{contract.source.file}#{contract.id}"
        for inherited in contract.inherits:
            if inherited not in project.contracts:
                error(
                    "unknown-inheritance",
                    f"inherits {inherited}, which is not defined",
                    where,
                )
        for criterion in contract.criteria:
            if criterion.id in criterion_ids:
                error(
                    "duplicate-criterion",
                    f"criterion {criterion.id} is defined more than once",
                    where,
                )
            criterion_ids.add(criterion.id)
            if criterion.evidence_class not in EVIDENCE_CLASSES:
                error(
                    "invalid-evidence-class",
                    f"'{criterion.evidence_class}' is not a known evidence class",
                    where,
                )
            if criterion.state not in CRITERION_STATES:
                error(
                    "invalid-criterion-state",
                    f"'{criterion.state}' is not a known criterion state",
                    where,
                )
        if not contract.is_global and contract.id not in referenced:
            warn("orphan-contract", "contract is referenced by no task", where)

    for cycle in _cycles(project):
        error(
            "dependency-cycle",
            " → ".join(cycle),
            f"{project.tasks[0].source.file}#{cycle[0]}" if project.tasks else "TASKS.md",
        )

    for phase in project.phases:
        where = f"{phase.source.file}#{phase.id}"
        if phase.status not in PHASE_STATUSES:
            error("invalid-phase-status", f"'{phase.status}' is not a known status", where)
        if phase.exit_authority and phase.exit_authority not in task_ids:
            error(
                "missing-exit-authority",
                f"exit authority {phase.exit_authority} is not a task",
                where,
            )
        if not phase.exit_authority and phase.status in {"ACTIVE", "EXIT_PENDING"}:
            warn("no-exit-authority", "active phase has no exit authority", where)
        authority_task = project.task(phase.exit_authority) if phase.exit_authority else None
        if authority_task is not None and authority_task.withdrawn and phase.status != "COMPLETE":
            warn("withdrawn-exit-authority",
                 f"exit authority {phase.exit_authority} is WITHDRAWN; name another task", where)

    for gate in project.gates:
        where = f"{gate.source.file}#{gate.id}"
        if gate.status not in GATE_STATUSES:
            error("invalid-gate-status", f"'{gate.status}' is not GREEN or RED", where)
        for reference in gate.verified_by:
            known = reference in project.contracts or reference in criterion_ids
            if not known:
                error(
                    "unknown-gate-reference",
                    f"verified by {reference}, which does not exist",
                    where,
                )

    for milestone in project.milestones:
        if milestone.task and milestone.task not in task_ids:
            error(
                "unknown-milestone-task",
                f"milestone names {milestone.task}, which does not exist",
                f"{milestone.source.file}#{milestone.id}",
            )

    # A reconstructed decision claims something the chronicle never observed.
    # It must say what it was inferred from, and it binds work only once a
    # person has confirmed it (ADR-037).
    for decision in project.decisions:
        where = f"{decision.source.file}#{decision.id}"
        if decision.origin not in DECISION_ORIGINS:
            error(
                "invalid-origin",
                f"'{decision.origin}' is not a known decision origin",
                where,
            )
        if not decision.reconstructed:
            continue
        if not decision.evidence:
            error(
                "reconstruction-without-evidence",
                "reconstructed decision cites no Evidence it was inferred from",
                where,
            )
        if decision.status == "ACCEPTED" and not decision.authority:
            error(
                "unconfirmed-reconstruction",
                "reconstructed decision is ACCEPTED but names no confirming Authority",
                where,
            )

    active = [phase for phase in project.phases if phase.status == "ACTIVE"]
    if len(active) > 1:
        error(
            "multiple-active-phases",
            f"{len(active)} phases are ACTIVE: {', '.join(p.id for p in active)}",
            "PHASES.md",
        )

    findings.extend(domain_findings(project))
    findings.extend(trace_findings(project))
    findings.extend(debt_findings(project))
    findings.extend(assumption_findings(project))
    findings.extend(coordination_findings(project))
    findings.extend(reference_findings(project))
    # The layer record alone; what the code does against it is a finding of the map.
    findings.extend(layers.findings(project))
    findings.extend(freeze.findings(project))
    findings.extend(stale_references(project))
    findings.extend(journal_findings(project, snapshot))
    findings.extend(archive_findings(project, snapshot))
    return findings


def errors(findings: list[Finding]) -> list[Finding]:
    return [finding for finding in findings if finding.severity == "error"]


def _map_findings(project: Project) -> list[Finding]:
    """`Map:` on a module and `Ticket:` on its tasks; silent where neither is authored."""
    findings: list[Finding] = []
    for module in project.modules:
        if module.map is not None and module.map not in MAP_KINDS:
            findings.append(Finding("error", "invalid-module-map",
                                    f"Map '{module.map}' is not one of {', '.join(MAP_KINDS)}",
                                    f"{module.source.file}#{module.id}"))
    for task in project.tasks:
        if task.ticket is None:
            continue
        where = f"{task.source.file}#{task.id}"
        module = project.module(task.module or "")
        if task.ticket not in TICKET_TYPES:
            findings.append(Finding("error", "invalid-ticket",
                                    f"Ticket '{task.ticket}' is not one of {', '.join(TICKET_TYPES)}", where))
        elif module is None or not module.is_map:
            findings.append(Finding("error", "ticket-outside-map",
                                    f"a Ticket belongs only to a task of a module marked Map: {MAP_KINDS[0]}", where))
        elif task.ticket in OWNER_TICKETS and not task.owner_held:
            findings.append(Finding("error", "ticket-needs-owner",
                                    f"a {task.ticket} ticket is Authority: owner", where))
    return findings
