"""Compare a task's observed scope with its planned scope (SPEC §2.9, T-CIL-SCOPE-04).

The comparison reads the compiled references only and writes nothing. Each
artifact that the task's current planned or observed references name is
reported at most once, under exactly one kind of `KINDS`. An artifact the
plan names only with a relation that changes nothing (`reads`,
`depends_on`, ...) and that nothing observed is no difference, and is not
reported.

A finding is informational. A difference is a deviation, never a violation:
a finding is a violation only when it cites what the change breaks. The one
citation the records can carry is a planned reference of the task to the
same artifact (or its file) that the owner set `Authorization: rejected` or
`revoked` with `Authorized by` naming an ACCEPTED ADR; such a reference is
not part of the plan.

Rules, applied to each artifact (repository, path, symbol) in a fixed order:

- Observed only as unresolved attribution: `unresolved-attribution`.
- Observed only with relations that change nothing: `potential-indirect-impact`.
- Observed changed while the task records no planned scope at all:
  `insufficient-scope-information`.
- Observed deleted: `expected-modification` when the plan deletes the
  artifact, or, for a symbol, plans a change to its whole file; otherwise
  `unexpected-deletion`.
- Observed changed, and the plan names the artifact with a change (or as a
  `Files:` anchor), or names its file, or for a file names a symbol in it:
  `expected-modification`.
- A symbol observed changed in a file whose plan names only other symbols:
  `symbol-level-scope-deviation`.
- Observed created, and the plan does not name it: `newly-introduced-artifact`.
- Any other observed change: `unplanned-modification`.
- Planned with a change and not observed: `insufficient-scope-information`
  when nothing is observed for the task, the artifact is in another
  repository, or its file changed but no symbol of it was captured;
  otherwise `expected-artifact-not-modified`.

An observed reference whose `Was` names the earlier path (a rename) counts for
that earlier artifact too. Findings are ordered by repository, path, symbol
and kind, so the same chronicle gives the same answer.
"""

from __future__ import annotations

from . import compile as compiler, refs
from .analytics import _pointer
from .model import Project, Reference

# Kind identifier, and the words the criterion and the text use for it.
KINDS = (
    ("expected-modification", "expected modification"),
    ("newly-introduced-artifact", "newly introduced artifact"),
    ("unplanned-modification", "unplanned modification"),
    ("expected-artifact-not-modified", "expected artifact not modified"),
    ("unexpected-deletion", "unexpected deletion"),
    ("symbol-level-scope-deviation", "symbol-level scope deviation"),
    ("unresolved-attribution", "unresolved attribution"),
    ("insufficient-scope-information", "insufficient scope information"),
    ("potential-indirect-impact", "potential indirect impact"),
)
LABELS = dict(KINDS)
_ORDER = {kind: index for index, (kind, _) in enumerate(KINDS)}
# The one kind that is not a deviation from the plan.
EXPECTED = "expected-modification"
CHANGES = ("creates", "modifies", "deletes")
# A planned reference the owner refused is not part of the plan.
REFUSED = ("rejected", "revoked")
# Kinds whose finding is a change the task made outside its plan; only these
# can be a violation, and only with a citation.
_OUTSIDE = ("unplanned-modification", "newly-introduced-artifact", "unexpected-deletion",
            "symbol-level-scope-deviation")

Key = tuple  # (repository, path, symbol)


def _changes(reference: Reference) -> bool:
    """A planned reference that says the task changes the artifact; a `Files:`
    anchor, which records no relation, counts as one."""
    return reference.relation in CHANGES or (reference.legacy and reference.relation is None)


def _was(reference: Reference) -> Key | None:
    if not reference.was:
        return None
    path, _, symbol = reference.was.partition("#")
    return (reference.repository, path, symbol or None) if path else None


def _artifact(key: Key) -> dict:
    found = {"repository": key[0], "path": key[1], "symbol": key[2]}
    return {name: value for name, value in found.items() if value is not None}


def _brief(reference: Reference) -> dict:
    found = {"id": reference.id, "relation": reference.relation, "authorization": reference.authorization}
    return {name: value for name, value in found.items() if value is not None}


def _file(key: Key) -> Key:
    return (key[0], key[1], None)


class Index:
    """What every task's comparison looks up, read from the references and
    decisions once, so comparing all tasks costs one pass and not one per task."""

    def __init__(self, project: Project, references: list[Reference]) -> None:
        self.superseded = refs.replaced_by(references)
        self.successors = set(self.superseded.values())
        self.by_id: dict[str, Reference] = {}
        self.by_task: dict[str, list[Reference]] = {}
        for reference in references:
            self.by_id[reference.id] = reference
            self.by_task.setdefault(reference.task, []).append(reference)
        self.accepted = {d.id: d for d in project.decisions if d.status == "ACCEPTED"}


def compare(project: Project, task_id: str, references: list[Reference] | None = None, *,
            every_artifact: bool = False, index: Index | None = None) -> dict:
    """The comparison of one task's current planned and observed references.

    When the task records no planned scope, or nothing observed, the side that
    has references cannot be compared at all. Unless `every_artifact` is
    given, that side is then one `insufficient-scope-information` finding with
    `notCompared` (`side` and `count`), not one finding per artifact: the
    compiled model and the dashboard stay bounded by the comparable work.
    Every other kind is always reported per artifact.

    A caller that compares many tasks passes one `index` of the references."""
    if index is None:
        index = Index(project, compiler.compiled_references(project) if references is None else references)
    held = [r for r in index.by_task.get(task_id, ()) if refs.is_current(r, index.superseded)]
    planned_all = [r for r in held if r.scope == "planned"]
    refused = [r for r in planned_all if r.authorization in REFUSED]
    planned = [r for r in planned_all if r.authorization not in REFUSED and r.artifact is not None]
    observed = [r for r in held if r.scope == "observed" and r.artifact is not None]
    accepted = index.accepted

    plan: dict[Key, list[Reference]] = {}
    for reference in planned:
        plan.setdefault(reference.artifact, []).append(reference)
    seen: dict[Key, list[Reference]] = {}
    doubtful: dict[Key, list[Reference]] = {}
    earlier: dict[Key, Key] = {}
    for reference in observed:
        target = doubtful if refs.unattributed(reference) else seen
        target.setdefault(reference.artifact, []).append(reference)
        was = _was(reference)
        if was and was != reference.artifact:
            earlier.setdefault(reference.artifact, was)

    def planned_for(key: Key) -> list[Reference]:
        found = list(plan.get(key, []))
        if key in earlier:
            found += plan.get(earlier[key], [])
        return found

    # Symbols the plan names with a change, by file.
    planned_symbols: dict[Key, set[str]] = {}
    for key, held_refs in plan.items():
        if key[2] is not None and any(_changes(r) for r in held_refs):
            planned_symbols.setdefault(_file(key), set()).add(key[2])
    for new, old in earlier.items():
        if old in plan and old[2] is not None and any(_changes(r) for r in plan[old]):
            planned_symbols.setdefault(_file(new), set()).add(old[2])

    findings: list[dict] = []

    def report(kind: str, key: Key, reason: str, planned_refs=(), observed_refs=()) -> dict:
        finding = {"kind": kind, "label": LABELS[kind], "deviation": kind != EXPECTED,
                   "artifact": _artifact(key), "reason": reason,
                   "planned": [_brief(r) for r in planned_refs],
                   "observed": [_brief(r) for r in observed_refs]}
        findings.append(finding)
        return finding

    has_plan = bool(planned_all)
    for key in sorted(set(seen) | set(doubtful), key=_sort_key):
        made = seen.get(key, [])
        if not made:
            report("unresolved-attribution", key, "the change is recorded as unresolved attribution: it is "
                   "not shown to be this task's", planned_for(key), doubtful[key])
            continue
        changed = [r for r in made if r.relation in CHANGES]
        if not changed:
            relations = ", ".join(sorted({r.relation or "no relation" for r in made}))
            report("potential-indirect-impact", key, f"observed as {relations}: the task's work reaches it "
                   "without changing it", planned_for(key), made)
            continue
        if not has_plan:
            report("insufficient-scope-information", key, "the task records no planned scope to compare with",
                   (), changed)
            continue
        relations = {r.relation for r in changed}
        exact = [r for r in planned_for(key) if _changes(r)]
        whole = [r for r in planned_for(_file(key)) if _changes(r)] if key[2] is not None else []
        inside = planned_symbols.get(_file(key), set()) if key[2] is None else set()
        if "deletes" in relations:
            if any(r.relation == "deletes" for r in exact) or whole:
                report(EXPECTED, key, "the plan deletes it" if exact else "the plan changes its file",
                       exact or whole, changed)
            else:
                finding = report("unexpected-deletion", key, _deletion_reason(exact, planned_for(key)),
                                 planned_for(key), changed)
                _cite(finding, key, refused, accepted)
            continue
        if exact or whole or inside:
            reason = ("the plan names it" if exact else "the plan changes its file" if whole
                      else "the plan changes symbols in it")
            report(EXPECTED, key, reason, exact or whole or [r for s in sorted(inside)
                                                             for r in planned_for((key[0], key[1], s))], changed)
            continue
        if key[2] is not None and planned_symbols.get(_file(key)):
            others = ", ".join(sorted(planned_symbols[_file(key)]))
            finding = report("symbol-level-scope-deviation", key,
                             f"the plan names other symbols in {key[1]}: {others}", (), changed)
        elif "creates" in relations and not planned_for(key):
            finding = report("newly-introduced-artifact", key, "created, and the plan does not name it", (), changed)
        else:
            named = planned_for(key)
            reason = ("the plan names it only as " + ", ".join(sorted({r.relation or "no relation" for r in named}))
                      if named else "the plan does not name it or its file")
            finding = report("unplanned-modification", key, reason, named, changed)
        _cite(finding, key, refused, accepted)

    observed_keys = set(seen) | set(doubtful) | {earlier[k] for k in earlier}
    observed_files = {_file(k) for k in seen} | {_file(earlier[k]) for k in earlier if k in seen}
    symbols_captured = {_file(k) for k in seen if k[2] is not None}
    symbols_captured |= {_file(earlier[k]) for k in earlier if k in seen and earlier[k][2] is not None}
    for key in sorted(plan, key=_sort_key):
        changing = [r for r in plan[key] if r.relation in CHANGES]
        if not changing or key in observed_keys:
            continue
        if not observed:
            reason = "no observed scope is recorded for the task: its change has not been captured"
            kind = "insufficient-scope-information"
        elif key[0] is not None:
            reason = f"it is in repository {key[0]}; a capture sees only this repository"
            kind = "insufficient-scope-information"
        elif key[2] is None and any(_file(k) == key for k in observed_keys):
            continue  # a symbol of the file was observed: the file changed
        elif key[2] is not None and _file(key) in observed_files and _file(key) not in symbols_captured:
            reason = f"{key[1]} changed, but no symbol of it was captured"
            kind = "insufficient-scope-information"
        else:
            reason = "planned " + ", ".join(sorted({r.relation for r in changing})) + "; no change to it is observed"
            kind = "expected-artifact-not-modified"
        report(kind, key, reason, changing)

    findings.sort(key=lambda f: (_sort_key((f["artifact"].get("repository"), f["artifact"].get("path"),
                                            f["artifact"].get("symbol"))), _ORDER[f["kind"]]))
    if not every_artifact and (not has_plan or not observed):
        findings = _collapsed(findings, "observed" if not has_plan else "planned")
    counts = {kind: 0 for kind, _ in KINDS}
    for finding in findings:
        counts[finding["kind"]] += 1
    return {
        "task": task_id,
        "planned": len(planned_all),
        "observed": len(observed),
        "findings": findings,
        "counts": {kind: n for kind, n in counts.items() if n},
        "deviations": sum(1 for f in findings if f["deviation"]),
        "extensions": extensions(index, task_id),
    }


def _collapsed(findings: list[dict], side: str) -> list[dict]:
    """The per-artifact insufficient findings of one side, as one finding for the task."""
    kind = "insufficient-scope-information"
    held = [f for f in findings if f["kind"] == kind]
    if not held:
        return findings
    reason = ("the task records no planned scope to compare with" if side == "observed"
              else "no observed scope is recorded for the task: its change has not been captured")
    one = {"kind": kind, "label": LABELS[kind], "deviation": True, "artifact": {},
           "reason": f"{reason}; {len(held)} {side} artifact{'' if len(held) == 1 else 's'} not compared",
           "planned": [], "observed": [], "notCompared": {"side": side, "count": len(held)}}
    return [one] + [f for f in findings if f["kind"] != kind]


def _deletion_reason(exact: list[Reference], named: list[Reference]) -> str:
    if exact:
        # A `Files:` anchor records no relation: it only names the file.
        return "the plan " + ", ".join(sorted({r.relation or "names" for r in exact})) + " it, and it was deleted"
    if named:
        return "the plan names it only as " + ", ".join(sorted({r.relation or "no relation" for r in named}))
    return "the plan does not name it or its file"


def _cite(finding: dict, key: Key, refused: list[Reference], accepted: dict) -> None:
    """Make the finding a violation only when it cites an accepted ADR it breaks."""
    if finding["kind"] not in _OUTSIDE:
        return
    for reference in refused:
        if reference.artifact in (key, _file(key)) and reference.authorized_by in accepted:
            decision = accepted[reference.authorized_by]
            finding["violation"] = {
                "breaks": decision.id, "authority": _pointer(decision.source),
                "reference": reference.id, "authorization": reference.authorization,
            }
            return


def _sort_key(key: Key) -> tuple:
    return tuple("" if part is None else part for part in key)


def extensions(index: Index, task_id: str) -> list[dict]:
    """The task's scope extensions, oldest first: each reason, the artifacts it
    added, and where each stands now. An extension is `proposed` while any
    artifact it added is; `authorized` once every one is."""
    superseded, by_id = index.superseded, index.by_id
    groups: dict[str, list[Reference]] = {}
    for reference in index.by_task.get(task_id, ()):
        # A successor carries its extension on; only the record the request wrote starts an entry.
        if reference.extension and reference.id not in index.successors:
            groups.setdefault(reference.extension, []).append(reference)
    found = []
    for reason, written in groups.items():
        artifacts = []
        for reference in written:
            current, seen = reference, {reference.id}
            while current.id in superseded and superseded[current.id] in by_id and superseded[current.id] not in seen:
                current = by_id[superseded[current.id]]
                seen.add(current.id)
            state = "withdrawn" if current.withdrawn else (current.authorization or "proposed")
            artifacts.append({"id": reference.id, "current": current.id, **_artifact(reference.artifact or
                              (reference.repository, reference.path, reference.symbol)),
                              "relation": reference.relation, "state": state})
        states = {a["state"] for a in artifacts}
        status = (states.pop() if len(states) == 1 else "proposed" if "proposed" in states else "mixed")
        found.append({"reason": reason, "status": status, "recorded": written[0].recorded,
                      "artifacts": artifacts})
    return found


def compiled(project: Project, references: list[Reference] | None = None) -> dict[str, dict]:
    """The comparison of each task with at least one current authored reference,
    for the compiled model the dashboard reads; a task without one is left out."""
    every = compiler.compiled_references(project) if references is None else references
    index = Index(project, every)
    tasks = dict.fromkeys(r.task for r in every
                          if not r.legacy and (refs.is_current(r, index.superseded) or r.extension))
    return {task_id: compare(project, task_id, index=index) for task_id in tasks}


def _name(artifact: dict) -> str:
    text = artifact.get("path", "")
    if artifact.get("symbol"):
        text += "#" + artifact["symbol"]
    if artifact.get("repository"):
        text += f" ({artifact['repository']})"
    return text


def render(result: dict) -> str:
    """The comparison as text: one line per finding, then the extensions."""
    lines = [f"{result['task']} — planned {result['planned']}, observed {result['observed']}: "
             f"{len(result['findings'])} findings, {result['deviations']} of them deviations from the plan"]
    for finding in result["findings"]:
        line = (f"  {finding['label']}: {_name(finding['artifact'])} — {finding['reason']}" if finding["artifact"]
                else f"  {finding['label']}: {finding['reason']}")
        ids = [r["id"] for r in finding["planned"]] + [r["id"] for r in finding["observed"]]
        if ids:
            line += f" ({', '.join(ids)})"
        if "violation" in finding:
            cited = finding["violation"]
            line += (f" — VIOLATION: breaks {cited['breaks']} ({cited['authority']}), "
                     f"{cited['reference']} {cited['authorization']}")
        lines.append(line)
    if not result["findings"]:
        lines.append("  No planned or observed artifact to compare.")
    if result["extensions"]:
        lines.append("  Scope extensions:")
        for extension in result["extensions"]:
            lines.append(f"    {extension['status']}: {extension['reason']} ({extension['recorded']})")
            for item in extension["artifacts"]:
                lines.append(f"      {item['relation']} {_name(item)} — {item['state']} ({item['current']})")
    return "\n".join(lines) + "\n"


def command(root, args) -> int:
    import json
    import sys

    project = compiler.load(root)
    if project.task(args.task) is None:
        message = f"unknown-task: {args.task}: no such task"
        if args.json:
            print(json.dumps({"ok": False, "error": {"code": "unknown-task", "message": message}}, ensure_ascii=False))
        else:
            print(f"error: {message}", file=sys.stderr)
        return 1
    result = compare(project, args.task, every_artifact=getattr(args, "every_artifact", False))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        sys.stdout.write(render(result))
    return 0
