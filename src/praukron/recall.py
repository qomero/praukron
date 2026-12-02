"""Records and the code they reference, found from a question (SPEC §2.9).

`retrieve` routes a question through the index by the identifiers it names.
This module adds the other half: a question in ordinary words is matched
against task titles, decision titles, acceptance criteria and assumptions, and
the files and symbols those records reference come back with them. Records are
found first; code is reached only through them, or when the question names a
path or a qualified symbol exactly.

Matching is by words, from the compiled model only: no record file is read
here, no model is consulted, and nothing is stored. Standard library only: no
embeddings, no vector store, no full-text index.

Every result has one rank, the first that applies, in this order:

1. `exact`: the question names its identifier, its path or its qualified symbol.
2. `verified`: a current code reference recorded `Verification: verified`.
3. `revision`: a current code reference whose `Revision` is the head commit or
   an ancestor of it.
4. `active`: an open task, or a current code reference of an open task or
   with `Lifecycle: active`.
5. `governance`: a decision in force, an acceptance criterion, an assumption.
6. `historical`: everything else: closed tasks and their references,
   superseded or withdrawn references, decisions no longer in force, and tasks
   reached only through another record.

Within a rank, records come before code, the better word match first, and ties
are broken by kind and identifier, so the same question over the same records
always returns the same list. Tests are kept and labelled `test`, apart from
production code.
"""

from __future__ import annotations

import re
from pathlib import Path

from . import compile as compiler, refs
from .analytics import _pointer
from .model import Project, Reference

RANKS = ("exact", "verified", "revision", "active", "governance", "historical")
# How many results the pack carries before it says how many more there are.
RESULTS = 25
# How many word-matched records are loaded into the pack, most relevant first.
RECORDS = 6
# How many distinct revisions are checked against the head commit.
REVISIONS = 20

_KIND_ORDER = {"task": 0, "decision": 1, "criterion": 2, "assumption": 3, "file": 4, "symbol": 5}

# Words that route a question in `retrieve`, or that every question shares:
# they say how to ask, not what about.
_STOP = frozenset("""
a about above after all also an and any are as at be been before being below between both but by
can could did do does doing done for from had has have having how i if in into is it its itself just
me more most my no nor not now of off on once only or other our out over own same should so some
such than that the their them then there these they this those through to too under until up very
was we were what when where which while who whom why will with would you your
adr adrs blocked block code current decision decisions file files find gate handoff next phase
get make need new one project question record records show step symbol symbols task tasks tell two use used using work
""".split())

_WORD = re.compile(r"[A-Za-z0-9]+")


def _stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


# What a question names rather than says: record identifiers (`T-GRAPH-SEARCH-01`,
# `ADR-12`, `AC-T-1-01`, `A-3`, `R-7`, `P4`, `Gate G1`), and paths, `path#symbol`
# and dotted names (`src/a.py`, `Core.run`). Their parts are never ordinary
# words: a task id must not pull in every record that shares a word with it.
_NAMED = re.compile(
    r"\S*[/#\\]\S*"                                   # a path, or path#symbol
    r"|\b[A-Za-z_]\w*(?:\.\w+)+\b"                     # a file name or a dotted symbol
    r"|\b[A-Z][A-Z0-9]*-[A-Za-z0-9.\-]*[A-Za-z0-9]\b"  # a record identifier
    r"|\bP\d+\b"                                       # a phase
    r"|\b[Gg]ate\s+(?=[a-z\-]*[0-9A-Z])[A-Za-z0-9\-]+")  # a gate


def terms(query: str) -> list[str]:
    """The question's ordinary words, stemmed, in the order it names them:
    identifiers, paths and symbols it names are left out first."""
    found = (_stem(w.lower()) for w in _WORD.findall(_NAMED.sub(" ", query)))
    return list(dict.fromkeys(w for w in found if len(w) >= 3 and w not in _STOP and not w.isdigit()))


def _words(text: str) -> set[str]:
    return {_stem(w.lower()) for w in _WORD.findall(text or "")}


def _named(query: str, name: str | None) -> bool:
    """The question names `name` as a whole token, case and all."""
    if not name or name not in query:
        return False
    return re.search(r"(?<![\w./#-])" + re.escape(name) + r"(?![\w/#-])", query) is not None


_TEST_DIRS = frozenset({"test", "tests", "testing", "__tests__", "spec", "specs"})
_TEST_NAME = re.compile(r"^(test_.+|.+_test|.+\.test|.+\.spec|.+_spec|conftest)\.[A-Za-z0-9]+$")


def is_test(path: str | None, code_class: str | None = None) -> bool:
    """A test: by its recorded `Class`, or, when unclassified, by its path."""
    if code_class:
        return code_class == "test"
    if not path:
        return False
    parts = path.lower().split("/")
    return any(part in _TEST_DIRS for part in parts[:-1]) or _TEST_NAME.match(parts[-1]) is not None


def role(path: str | None, code_class: str | None) -> str:
    """`test`, the recorded class, `production` for an unclassified file, or
    `unclassified` for a bare symbol anchor, which names no file."""
    if is_test(path, code_class):
        return "test"
    if code_class:
        return code_class
    return "production" if path else "unclassified"


class _Revisions:
    """Whether a recorded revision is the head commit or an ancestor of it.

    Git is asked at most once per revision and at most `REVISIONS` times in all;
    without Git, nothing is compatible."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.head: str | None = None
        self.known: dict[str, bool] = {}
        self.ready = False

    def compatible(self, revision: str | None) -> bool:
        from . import scope

        if not revision:
            return False
        if revision in self.known:
            return self.known[revision]
        if not self.ready:
            self.ready = True
            # Outside a Git working tree no process is started at all.
            inside = any((folder / ".git").exists() for folder in (self.root, *self.root.parents))
            try:
                self.head = scope.head(self.root) if inside else None
            except scope.GitUnavailable:
                self.head = None
        answer = False
        if self.head is not None and len(self.known) < REVISIONS:
            try:
                answer = scope._is_ancestor(self.root, scope.resolve(self.root, revision), self.head)
            except scope.GitUnavailable:
                answer = False
        self.known[revision] = answer
        return answer


def _in_force(project: Project, decision) -> bool:
    replaced = any(decision.id in d.supersedes for d in project.decisions)
    return decision.status.upper() == "ACCEPTED" and not replaced


def _code_rank(reference: Reference, query: str, current: bool, open_task: bool,
               revisions: _Revisions) -> int:
    if reference.artifact is not None and reference.repository is None and (
            _named(query, reference.path) or _named(query, f"{reference.path}#{reference.symbol}")
            or (reference.symbol and "." in reference.symbol and _named(query, reference.symbol))):
        return 0
    if not current or reference.lifecycle == "deleted":
        return 5
    if reference.verification == "verified":
        return 1
    if revisions.compatible(reference.revision):
        return 2
    if open_task or reference.lifecycle == "active":
        return 3
    return 5


def search(project: Project, root: Path, query: str, limit: int = RESULTS) -> dict[str, object]:
    """Records the question matches or names, and the code they reference, ranked."""
    wanted = terms(query)
    tasks = {t.id: t for t in project.tasks}
    decisions = {d.id: d for d in project.decisions}
    records: dict[tuple[str, str], dict[str, object]] = {}

    def consider(kind: str, record_id: str, words: str, rank_if_found: int, **fields: object) -> None:
        matched = sorted(term for term in wanted if term in _words(words))
        exact = _named(query, record_id)
        if not (exact or matched):
            return
        records[(kind, record_id)] = {
            "kind": kind, "id": record_id, **fields,
            "rank": RANKS[0 if exact else rank_if_found],
            "match": "identifier" if exact else "words: " + ", ".join(matched),
            "score": len(matched),
        }

    for t in project.tasks:
        consider("task", t.id, t.title, 5 if t.closed else 3, title=t.title, status=t.status,
                 authority=_pointer(t.source))
    for d in project.decisions:
        consider("decision", d.id, d.title, 4 if _in_force(project, d) else 5, title=d.title,
                 status=d.status, authority=_pointer(d.source))
    for t in project.tasks:
        contract = project.contracts.get(t.contract or "")
        for c in contract.criteria if contract else []:
            consider("criterion", c.id, c.text, 4, text=c.text, state=c.state, task=t.id,
                     contract=contract.id, authority=_pointer(contract.source))
    for a in project.assumptions:
        consider("assumption", a.id, f"{a.title} {a.assumption or ''}", 4, title=a.title,
                 status=a.status, tasks=list(a.tasks), authority=_pointer(a.source))

    # The tasks whose code each matched record reaches.
    reach: dict[str, list[str]] = {}
    for (kind, record_id), record in records.items():
        if kind == "task":
            found = [record_id]
        elif kind == "decision":
            found = [t.id for t in project.tasks
                     if record_id in t.decisions or t.id in decisions[record_id].affects]
        elif kind == "criterion":
            found = [str(record["task"])]
        else:
            found = list(record["tasks"])
        for task_id in found:
            reach.setdefault(task_id, []).append(record_id)
    for task_id, via in reach.items():
        t = tasks.get(task_id)
        if ("task", task_id) not in records and t is not None:
            records[("task", task_id)] = {
                "kind": "task", "id": task_id, "title": t.title, "status": t.status,
                "authority": _pointer(t.source), "rank": RANKS[5],
                "match": "through " + ", ".join(sorted(set(via))), "score": 0}

    every = compiler.compiled_references(project)
    superseded = refs.replaced_by(every)
    revisions = _Revisions(root)
    # A reference ranks within its rank by how well the records that reach it match.
    score_of = {task_id: max(int(records[(k, i)]["score"]) for k, i in records
                             if i in via or (k, i) == ("task", task_id))
                for task_id, via in reach.items()}
    artifacts: dict[tuple[str | None, str | None, str | None], dict[str, object]] = {}
    for reference in every:
        named_here = reference.artifact is not None and reference.repository is None and (
            _named(query, reference.path) or (reference.symbol and "." in reference.symbol
                                              and _named(query, reference.symbol)))
        if reference.task not in reach and not named_here:
            continue
        t = tasks.get(reference.task)
        rank = _code_rank(reference, query, refs.is_current(reference, superseded),
                          t is not None and not t.closed, revisions)
        key = (reference.repository, reference.path, reference.symbol)
        found = artifacts.get(key)
        if found is None:
            found = artifacts[key] = {
                "kind": "symbol" if reference.symbol else "file",
                "path": reference.path, "symbol": reference.symbol,
                "repository": reference.repository,
                "role": role(reference.path, reference.code_class),
                "rank": RANKS[rank], "score": score_of.get(reference.task, 0),
                "references": [], "tasks": [],
                "authority": f"{reference.source.file}#{reference.source.anchor}"}
        if rank < RANKS.index(str(found["rank"])):
            found["rank"] = RANKS[rank]
            found["authority"] = f"{reference.source.file}#{reference.source.anchor}"
        if reference.code_class and found["role"] in ("production", "unclassified"):
            found["role"] = role(reference.path, reference.code_class)
        found["score"] = max(int(found["score"]), score_of.get(reference.task, 0))
        found["references"].append(reference.id)
        if reference.task not in found["tasks"]:
            found["tasks"].append(reference.task)

    def key(item: dict[str, object]) -> tuple:
        name = str(item.get("id") or f"{item.get('repository') or ''}:{item.get('path') or ''}"
                                     f"#{item.get('symbol') or ''}")
        return (RANKS.index(str(item["rank"])), _KIND_ORDER[str(item["kind"])] >= _KIND_ORDER["file"],
                -int(item["score"]), _KIND_ORDER[str(item["kind"])], name)

    ranked = sorted([*records.values(), *artifacts.values()], key=key)
    # Loaded into the pack: a criterion or assumption the question names (the
    # index routes the other identifiers), then the records matched in words
    # that match at least half as many words as the best one.
    best = max((int(r["score"]) for r in records.values()), default=0)
    matched = [r for r in ranked if r.get("match") == "identifier" and r["kind"] in ("criterion", "assumption")]
    matched += [r for r in ranked if str(r.get("match", "")).startswith("words: ")
                and 2 * int(r["score"]) >= best]
    for item in ranked:
        item.pop("score")
        for field in ("repository", "path", "symbol"):
            if field in item and item[field] is None:
                del item[field]
    return {
        "terms": wanted,
        "order": list(RANKS),
        "total": len(ranked),
        "results": ranked[:limit],
        "rest": len(ranked) - limit if len(ranked) > limit else None,
        "matched": [(str(r["kind"]), str(r["id"]), "named" if r["match"] == "identifier" else "words")
                    for r in matched][:RECORDS],
        "tests": sum(1 for r in ranked if r.get("role") == "test"),
    }


def line(item: dict[str, object]) -> str:
    """One result on one line."""
    if item["kind"] in ("file", "symbol"):
        target = item.get("path") or ""
        if item.get("symbol"):
            target = f"{target}#{item['symbol']}" if target else str(item["symbol"])
        label = "TEST" if item["role"] == "test" else str(item["role"])
        return (f"- [{item['rank']}] {item['kind']} {target} · {label} · "
                f"{', '.join(item['tasks'])} — {item['authority']}")
    words = item.get("title") or item.get("text") or ""
    words = words if len(str(words)) <= 100 else str(words)[:97] + "..."
    status = item.get("status") or item.get("state")
    return (f"- [{item['rank']}] {item['kind']} {item['id']}" + (f" [{status}]" if status else "")
            + f" {words} ({item['match']}) — {item['authority']}")


def render(found: dict[str, object]) -> list[str]:
    if not found["results"]:
        return []
    lines = ["## FOUND · records the question matches, and the code they reference",
             f"_ranked {', '.join(RANKS)}; terms: {', '.join(found['terms']) or 'none'}_", ""]
    lines += [line(item) for item in found["results"]]
    if found["rest"]:
        lines += ["", f"{found['rest']} more not shown."]
    return lines
