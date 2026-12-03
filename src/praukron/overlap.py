"""Overlapping work between active tasks, as information: `praukron engine overlap`.

Two tasks in progress may plan to change, or have changed, the same file or
symbol, or code that depends on each other. This module says so and nothing
more: it never refuses, locks, assigns or schedules anything, and no write
command reads it. Whether two tasks really collide is for the reader.

The answer is derived from records that already exist and is never stored:

- The active tasks are those with status `WIP`.
- Each active task's current references count, planned and observed alike;
  a withdrawn reference, one in another repository and one naming no valid
  path are left out. An observed reference recorded with unresolved
  attribution counts and keeps that label.
- Direct file overlap: two active tasks reference the same path (a renamed
  file's former path counts as its path). One finding per pair of tasks and
  path, naming both tasks and the references behind each side.
- Direct symbol overlap: in that same file, the two tasks name the same
  symbol, or one names a symbol that encloses the other's (`Catalog` and
  `Catalog.add`). One finding per pair of tasks and pair of symbols.
- Potential dependency overlap, derived from the graph index: code one
  active task references calls, imports, inherits or refers to code another
  active task references, by one resolved edge, matched by the rules of
  `impact`. One finding per ordered pair of tasks, labelled `derived`, with
  the edges that show it. Code both tasks reference directly is reported
  as a direct overlap, not again here.
- Without a readable index the direct overlaps are still reported, and the
  answer says dependency overlap is unknown. That is a normal state.

Reads the index with `sqlite3` alone, through `codemap`; it never loads the
graph library and never refreshes the index. Standard library only. Nothing
here writes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import codemap, compile as compiler, impact, refs
from .model import Project, Reference

ACTIVE = ("WIP",)

PURPOSE = ("Information only: where active tasks plan to change, or have changed, the same code or code "
           "that depends on each other. Nothing is refused, locked, assigned or scheduled because of it; "
           "read each finding and coordinate the work, or record a conclusion in the chronicle.")

DIRECT = "direct"
DERIVED = "derived"


def _encloses(a: str, b: str) -> bool:
    return a == b or b.startswith(a + ".") or a.startswith(b + ".")


def _paths(reference: Reference) -> List[str]:
    return [p for p in (reference.path, reference.was) if p]


def _side(reference: Reference) -> Dict[str, Any]:
    return {**refs.entry(reference), "label": codemap.reference_source(reference)}


def _counted(reference: Reference) -> bool:
    # Withdrawn and superseded references are already left out by `refs.is_current`.
    return reference.artifact is not None and reference.repository is None


def _direct(order: List[str], own: Dict[str, List[Reference]]) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for i, first in enumerate(order):
        for second in order[i + 1:]:
            files: Dict[str, Tuple[List[Reference], List[Reference]]] = {}
            for a in own[first]:
                for b in own[second]:
                    for path in sorted(set(_paths(a)) & set(_paths(b))):
                        left, right = files.setdefault(path, ([], []))
                        if a not in left:
                            left.append(a)
                        if b not in right:
                            right.append(b)
            for path in sorted(files):
                left, right = files[path]
                findings.append({
                    "kind": "file", "label": DIRECT, "tasks": [first, second], "path": path,
                    "references": {first: [_side(r) for r in left], second: [_side(r) for r in right]},
                })
                seen = set()
                for a in left:
                    for b in right:
                        if not (a.symbol and b.symbol and _encloses(a.symbol, b.symbol)):
                            continue
                        key = (a.symbol, b.symbol)
                        if key in seen:
                            continue
                        seen.add(key)
                        findings.append({
                            "kind": "symbol", "label": DIRECT, "tasks": [first, second], "path": path,
                            "symbols": {first: a.symbol, second: b.symbol},
                            "references": {first: [_side(r) for r in left if r.symbol == a.symbol],
                                           second: [_side(r) for r in right if r.symbol == b.symbol]},
                        })
    return findings


def _dependency(index: codemap.Index, root: Path, order: List[str],
                own: Dict[str, List[Reference]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(findings, references no node matched) from one resolved edge between two tasks' code."""
    graph = impact._Graph(index)
    starts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    unmatched: List[Dict[str, Any]] = []
    for task_id in order:
        nodes: Dict[str, Dict[str, Any]] = {}
        for reference in own[task_id]:
            found = codemap.match(index, root, reference.path, reference.symbol, reference.repository)
            if not found.get("matched"):
                unmatched.append({"task": task_id, "reference": reference.id, "reason": found["reason"],
                                  "text": codemap.REASONS[found["reason"]]})
                continue
            for node in found["nodes"]:
                nodes.setdefault(node["id"], {"node": node, "touchedBy": []})["touchedBy"].append(reference.id)
        starts[task_id] = nodes
    chains = {task_id: [(r, impact._chains(index, root, r)) for r in own[task_id]] for task_id in order}
    findings: List[Dict[str, Any]] = []
    for depended in order:
        reached, _ = impact._reach(graph, starts[depended], 1, False)
        for dependent in order:
            if dependent == depended:
                continue
            edges: Dict[Tuple[str, str], Dict[str, Any]] = {}
            behind: List[Reference] = []
            for entry in reached.values():
                if entry["depth"] == 0:  # the depended-on task's own code; `_reach` stops at one edge
                    continue
                on = [r for r, c in chains[dependent] if _lies_on_only(entry, r, c, chains[depended])]
                if not on:
                    continue
                step = entry["steps"][0]
                edges.setdefault((step["from"]["id"], step["to"]["id"]), {
                    "from": step["from"], "to": step["to"], "kind": step["kind"],
                    "confidence": impact._mark(step["confidence"]), "at": step["at"],
                    "dependedOnBy": entry["touchedBy"]})
                behind.extend(r for r in on if r not in behind)
            if not edges:
                continue
            found_edges = sorted(edges.values(), key=lambda e: (e["from"]["id"], e["to"]["id"]))
            findings.append({
                "kind": "dependency", "label": DERIVED, "tasks": [dependent, depended],
                "text": f"code {dependent} references depends on code {depended} references",
                "edges": found_edges,
                "references": {dependent: [_side(r) for r in behind],
                               depended: [_side(r) for r in own[depended]
                                          if any(r.id in e["dependedOnBy"] for e in found_edges)]},
            })
    return findings, unmatched


def _lies_on_only(entry: Dict[str, Any], reference: Reference, chains: Optional[List[str]],
                  depended: List[Tuple[Reference, Optional[List[str]]]]) -> bool:
    """The reference lies on a reached node that the depended-on task does not itself reference."""
    node = entry["node"]
    if not impact._lies_on(node, reference.path, chains):
        return False
    return not any(impact._lies_on(node, r.path, c) for r, c in depended)


def overlap(project: Project, root: Path, db: Path, library: bool) -> Dict[str, Any]:
    """Answer `praukron engine overlap`. `db` is the index file and `library` whether a
    graph library was found; the `engine` command gives both, so the library is never loaded."""
    every = compiler.compiled_references(project)
    superseded = refs.replaced_by(every)
    current = [r for r in every if refs.is_current(r, superseded) and _counted(r)]
    active = [t for t in project.tasks if t.status in ACTIVE]
    order = [t.id for t in active]
    own = {task_id: [r for r in current if r.task == task_id] for task_id in order}
    direct = _direct(order, own)
    index, graph_state = codemap._graph_state(root, db, library)
    try:
        if index is None:
            dependency: Dict[str, Any] = {
                "state": "unknown", "findings": [], "unmatched": [],
                "text": "unknown: no graph index could be read, so whether one active task's code depends on "
                        "another's is not known; only direct overlaps are reported"}
        else:
            findings, unmatched = _dependency(index, root, order, own)
            dependency = {
                "state": DERIVED, "findings": findings, "unmatched": unmatched,
                "text": "derived from the graph index: one resolved edge between code two active tasks "
                        "reference; a potential overlap, not a recorded one"}
    finally:
        if index is not None:
            index.close()
    return {
        "kind": "overlap", "purpose": PURPOSE, "verdict": None, "graph": graph_state,
        "active": [{"id": t.id, "title": t.title, "status": t.status, "references": len(own[t.id])}
                   for t in active],
        "direct": direct, "dependency": dependency,
        "counts": {
            "active": len(active),
            "file": sum(1 for f in direct if f["kind"] == "file"),
            "symbol": sum(1 for f in direct if f["kind"] == "symbol"),
            "dependency": len(dependency["findings"]),
            "dependencyState": dependency["state"],
        },
    }


# Text ----------------------------------------------------------------------


def _ids(sides: List[Dict[str, Any]]) -> str:
    return ", ".join(s["id"] for s in sides)


def render(result: Dict[str, Any]) -> str:
    counts = result["counts"]
    lines = [f"Overlap between active tasks ({counts['active']} WIP)", "", result["purpose"], ""]
    if counts["active"] < 2:
        lines.append("Fewer than two active tasks: nothing to compare.")
    for finding in result["direct"]:
        first, second = finding["tasks"]
        sides = finding["references"]
        if finding["kind"] == "file":
            lines.append(f"direct file overlap: {first} and {second} both reference {finding['path']} "
                         f"({_ids(sides[first])}; {_ids(sides[second])})")
        else:
            symbols = finding["symbols"]
            lines.append(f"direct symbol overlap: {first} ({finding['path']}#{symbols[first]}) and "
                         f"{second} ({finding['path']}#{symbols[second]})")
    dependency = result["dependency"]
    if dependency["state"] == "unknown":
        lines.append(f"dependency overlap: {dependency['text']}")
    else:
        for finding in dependency["findings"]:
            dependent, depended = finding["tasks"]
            lines.append(f"potential dependency overlap (derived): {dependent} depends on {depended}")
            for edge in finding["edges"]:
                lines.append(f"  {impact._name(edge['from'])} -[{edge['kind']} {edge['confidence']}]-> "
                             f"{impact._name(edge['to'])} at {edge['at']}")
        for item in dependency["unmatched"]:
            lines.append(f"dependency unknown for {item['reference']} ({item['task']}): {item['text']}")
    if counts["active"] >= 2 and not result["direct"] and not dependency["findings"]:
        lines.append("No overlap found in the references"
                     + (" and the graph index." if dependency["state"] == DERIVED else "."))
    return "\n".join(lines) + "\n"
