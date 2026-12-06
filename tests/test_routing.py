"""Routing by intent and fallback through the sources (T-CIL-PROV-04).

A task id, a decision id, a file path or an exact `path#symbol` is answered
from the records without asking the graph; any other question walks the
sources in the decided order, leaving each that cannot answer and saying why.
No native build: the graph library is the Python simulation of
`test_engine.py` over the store of `test_code_map.py`.
"""

from __future__ import annotations

import itertools
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import compile as compiler, engine, sources  # noqa: E402
from test_engine import FakeLibrary, run  # noqa: E402
from test_sources import HAS_GIT, KNOWN, SourceCase  # noqa: E402

# The engine build the fixture index was written for: same schema.
INFO = {"library": "praukron_graph", "version": "0.1.0", "abi": 1, "engine": "crowbett/codegraph",
        "engine_commit": KNOWN, "schema_version": 21}


def tree(*roots: dict, truncated: bool = False) -> dict:
    """A call tree as the engine returns it."""
    found = {"direction": "callers", "depth": 1, "roots": list(roots), "nodes": len(roots)}
    if truncated:
        found["truncated"] = True
    return found


def sym(root: Path, name: str, qname: str, path: str, line: int, **extra: object) -> dict:
    return {"id": line, "name": name, "kind": "function", "qname": qname, "repo": "shop",
            "file": f"{root.as_posix()}/{path}", "line": line, "end_line": line + 1, **extra}


class RouteCase(SourceCase):
    def setUp(self) -> None:
        super().setUp()
        self.with_index()

    def engine(self, answer=None, **options: object) -> FakeLibrary:
        options.setdefault("info", dict(INFO))
        fake = self.with_fake(FakeLibrary(**options))
        if answer is not None:
            fake.answer = answer
        return fake

    def project(self):
        return compiler.load(self.root)

    def route(self, operation: str, subject: str, **options: object) -> dict:
        options.setdefault("engine_api", engine)
        options.setdefault("project", self.project)
        return sources.route(self.root, operation, subject, db=self.db, **options)

    def routed(self, *argv: str) -> dict:
        code, out, err = run(self.root, "engine", "query", *argv, "--json")
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out)

    def steps(self, result: dict) -> dict:
        return {step["source"]: step for step in result["steps"]}


class TestIntent(RouteCase):
    """AC-T-CIL-PROV-04-01."""

    SUBJECTS = {"T-ONE": sources.TASK, "ADR-001": sources.DECISION, "pkg/util.py": sources.FILE,
                "pkg\\util.py": sources.FILE, "docs/guide.md": sources.FILE,
                "pkg/service.py#Catalog.add": sources.SYMBOL}

    def test_records_answer_and_no_graph_source_is_touched(self) -> None:
        graph = mock.Mock(name="engine")
        untouchable = AssertionError("the graph was touched")
        with mock.patch.object(sources.search, "_connect", side_effect=untouchable), \
                mock.patch.object(sources, "_ask_engine", side_effect=untouchable), \
                mock.patch.object(sources, "_ask_definitions", side_effect=untouchable), \
                mock.patch.object(sources, "_ask_search", side_effect=untouchable), \
                mock.patch.object(sources, "index_state", side_effect=untouchable), \
                mock.patch.object(sources, "_schema", side_effect=untouchable):
            for subject, kind in self.SUBJECTS.items():
                with self.subTest(subject=subject):
                    for operation in sources.OPERATIONS:
                        result = self.route(operation, subject, engine_api=graph)
                        self.assertEqual(result["intent"], kind)
                        self.assertFalse(result["graphAsked"])
                        self.assertFalse(result["graphUsed"])
                        self.assertEqual([s["source"] for s in result["steps"]], [sources.REFERENCES])
                        self.assertEqual(result["answeredBy"], sources.REFERENCES)
                        self.assertEqual(result["answer"]["status"], sources.OK)
                        self.assertTrue(result["answer"]["items"])
        self.assertEqual(graph.mock_calls, [])

    def test_each_answer_is_the_records_of_what_was_named(self) -> None:
        ids = lambda result: {i["id"] for i in result["answer"]["items"]}  # noqa: E731
        task = self.route("references", "T-ONE")
        self.assertEqual(ids(task), {f"CR-T-ONE-0{n}" for n in range(1, 8)})
        self.assertEqual(task["record"]["id"], "T-ONE")
        decision = self.route("callers", "ADR-001")
        self.assertTrue({"CR-T-ONE-01", "CR-T-ONE-07"} <= ids(decision))
        self.assertEqual(decision["record"]["kind"], sources.DECISION)
        self.assertEqual(ids(self.route("callers", "pkg/service.py#Catalog.add")), {"CR-T-ONE-01", "CR-T-ONE-07"})
        self.assertIn("CR-T-ONE-03", ids(self.route("definition", "pkg/util.py")))

    def test_a_bare_symbol_or_words_walk_the_sources(self) -> None:
        self.assertEqual(sources.intent(self.root, "main.py"), sources.FILE)  # a file at the root
        for subject in ("normalize", "Catalog.add", "pkg.util::normalize", "fix the T-ONE bug", "#x"):
            with self.subTest(subject=subject):
                self.assertEqual(sources.intent(self.root, subject), sources.STRUCTURAL)

    def test_from_the_command_line_with_a_working_library_no_graph_request_is_made(self) -> None:
        fake = self.engine(lambda request: self.fail(f"the engine was asked {request}"))
        for subject in self.SUBJECTS:
            with self.subTest(subject=subject):
                result = self.routed("callers", subject)
                self.assertFalse(result["graphAsked"])
                self.assertEqual(result["answeredBy"], sources.REFERENCES)
        self.assertEqual(fake.requests, [])


class TestFallback(RouteCase):
    """AC-T-CIL-PROV-04-02."""

    def assert_left(self, result: dict, source: str, reason: str, called: bool) -> None:
        step = self.steps(result)[source]
        self.assertEqual((step["reason"], step["called"]), (reason, called), step)
        later = result["steps"][[s["source"] for s in result["steps"]].index(source) + 1:]
        self.assertTrue(later, "no source was asked after it")
        self.assertTrue(any(s["called"] for s in later))

    def test_an_absent_library_is_left_for_the_index(self) -> None:
        result = self.route("definition", "normalize")
        self.assert_left(result, sources.ENGINE, sources.LEFT_UNAVAILABLE, True)
        self.assertEqual(self.steps(result)[sources.ENGINE]["status"], sources.ABSENT)
        self.assertEqual(result["answeredBy"], sources.DEFINITIONS)
        self.assertTrue(result["graphUsed"])

    def test_an_engine_that_fails_is_left(self) -> None:
        for fake in ({"raise_in": "def"}, {"fail": {"def": "the store is corrupt"}}, {"open_fails": True}):
            with self.subTest(fake=fake), mock.patch.object(engine, "_cdll",
                                                            lambda path, o=fake: FakeLibrary(info=dict(INFO), **o)):
                os.environ[engine.ENV_VAR] = str(self.db)  # any existing file: the loader is patched
                result = self.route("definition", "normalize")
                self.assert_left(result, sources.ENGINE, sources.LEFT_ERROR, True)
                self.assertEqual(result["answeredBy"], sources.DEFINITIONS)

    def test_an_operation_a_source_lacks_is_left_unasked(self) -> None:
        result = self.route("callers", "normalize")
        for source in (sources.AGENT, sources.DEFINITIONS, sources.REFERENCES):
            self.assertEqual(self.steps(result)[source]["reason"], sources.LEFT_UNSUPPORTED)
            self.assertFalse(self.steps(result)[source]["called"])
        self.assert_left(result, sources.REFERENCES, sources.LEFT_UNSUPPORTED, False)

    def test_an_incompatible_index_is_left_unasked(self) -> None:
        fake = self.engine(info=dict(INFO, schema_version=9))
        result = self.route("definition", "normalize")
        for source in sources.GRAPH:
            self.assertEqual(self.steps(result)[source]["reason"], sources.LEFT_INCOMPATIBLE)
            self.assertIn("schema 21", self.steps(result)[source]["detail"])
        self.assert_left(result, sources.DEFINITIONS, sources.LEFT_INCOMPATIBLE, False)
        self.assertEqual(fake.requests, [])
        self.assertEqual(result["answeredBy"], sources.SEARCH)

    def test_an_engine_that_finds_nothing_is_left(self) -> None:
        self.engine(lambda request: {})
        result = self.route("definition", "normalize")
        self.assert_left(result, sources.ENGINE, sources.LEFT_EMPTY, True)
        self.assertEqual(result["answeredBy"], sources.DEFINITIONS)

    def test_a_missing_index_is_left(self) -> None:
        self.db.unlink()
        result = self.route("definition", "normalize")
        self.assert_left(result, sources.ENGINE, sources.LEFT_UNAVAILABLE, False)
        self.assertEqual(result["answeredBy"], sources.SEARCH)

    @unittest.skipUnless(HAS_GIT, "git is not installed")
    def test_a_stale_index_is_left_unasked(self) -> None:
        self.commit()
        fake = self.engine(lambda request: self.fail("a stale index was read"))
        head, tree_now = sources.search.head_commit(self.root), sources.worktree_fingerprint(self.root)
        self.assertIsNotNone(sources.record_index(self.root, self.db, INFO, head, tree_now, existed=False))
        self.assertEqual(self.steps(self.route("definition", "normalize"))[sources.ENGINE]["freshness"], sources.FRESH)
        fake.requests.clear()
        (self.root / "pkg/util.py").write_text("def normalize(text):\n    return text\n", encoding="utf-8")
        result = self.route("definition", "normalize")
        for source in sources.GRAPH:
            self.assertEqual(self.steps(result)[source]["reason"], sources.LEFT_STALE)
        self.assert_left(result, sources.ENGINE, sources.LEFT_STALE, False)
        self.assertEqual([r for r in fake.requests if r["op"] == "def"], [])
        self.assertEqual(result["answeredBy"], sources.SEARCH)


class TestObservable(RouteCase):
    """AC-T-CIL-PROV-04-03."""

    def test_each_source_asked_says_why_it_was_left_and_what_it_cost_and_added(self) -> None:
        root = self.root
        self.engine(lambda request: [sym(root, "slug", "pkg.util.slug", "pkg/util.py", 5)])
        ticks = itertools.count(0, 0.25)
        result = self.route("definition", "normalize", clock=lambda: next(ticks))
        steps = self.steps(result)
        self.assertEqual([s["source"] for s in result["steps"]], [sources.ENGINE, sources.AGENT, sources.DEFINITIONS])
        first, later = steps[sources.ENGINE], steps[sources.DEFINITIONS]
        self.assertEqual((first["reason"], first["called"]), (sources.LEFT_PARTIAL, True))
        self.assertEqual(steps[sources.AGENT]["reason"], sources.LEFT_UNSUPPORTED)
        self.assertEqual(later["reason"], sources.ANSWERED)
        for step in (first, later):
            self.assertEqual(step["latencyMs"], 250.0)
            self.assertGreater(step["outputBytes"], 0)
        self.assertEqual(later["outputBytes"],
                         len(json.dumps(result["answer"]["items"], ensure_ascii=False).encode("utf-8")))
        self.assertEqual(first["addedArtifacts"], [f"{root.as_posix()}/pkg/util.py#pkg.util.slug:5"])
        self.assertEqual((later["added"], later["addedArtifacts"]), (1, ["pkg/util.py#pkg.util.normalize:1"]))

    def test_what_an_earlier_source_found_is_not_counted_again(self) -> None:
        found = {"path": "pkg/util.py", "qname": "pkg.util.normalize", "line": 1}
        self.engine(lambda request: [dict(found), {"path": "pkg/x.py", "qname": "x.normalize", "line": 3,
                                                   "truncated": True}])
        result = self.route("definition", "normalize")
        steps = self.steps(result)
        self.assertEqual(steps[sources.ENGINE]["added"], 2)
        self.assertEqual((steps[sources.DEFINITIONS]["total"], steps[sources.DEFINITIONS]["added"]), (1, 0))

    def test_the_command_line_shows_each_source_asked(self) -> None:
        with mock.patch.object(engine, "_cdll", lambda path: FakeLibrary(info=dict(INFO), raise_in="def")):
            os.environ[engine.ENV_VAR] = str(self.db)
            result = self.routed("definition", "normalize")
            code, text, err = run(self.root, "engine", "query", "definition", "normalize")
        for step in result["steps"]:
            self.assertTrue({"source", "reason", "detail", "latencyMs", "outputBytes", "added",
                             "addedArtifacts", "called", "status"} <= set(step))
        self.assertEqual(self.steps(result)[sources.ENGINE]["reason"], sources.LEFT_ERROR)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("1 engine", text)
        self.assertRegex(text, r"engine\s+error: .*boom")
        self.assertRegex(text, r"definitions\s+answered · [0-9.]+ ms · [0-9]+ B · 1 artifacts, 1 added")


class TestLastResort(RouteCase):
    """AC-T-CIL-PROV-04-04."""

    def test_without_a_graph_answer_the_search_answers_and_says_so(self) -> None:
        for operation in ("callers", "callees", "definition", "references"):
            with self.subTest(operation=operation):
                self.db.unlink() if self.db.exists() else None
                result = self.route(operation, "normalize")
                self.assertEqual(result["answeredBy"], sources.SEARCH)
                self.assertFalse(result["graphUsed"])
                self.assertIn(sources.NOT_USED, result["note"])
                self.assertEqual(result["answer"]["source"], sources.SEARCH)
                self.assertTrue(result["answer"]["items"])
                self.assertEqual(result["steps"][-1]["operation"], sources.SEARCH_OP)

    def test_from_the_command_line_too(self) -> None:
        self.engine(lambda request: {})
        result = self.routed("callers", "normalize")
        self.assertEqual((result["answeredBy"], result["graphAsked"], result["graphUsed"]),
                         (sources.SEARCH, True, False))
        code, text, _ = run(self.root, "engine", "query", "callers", "normalize")
        self.assertEqual(code, 0)
        self.assertIn("answered by search", text)
        self.assertIn("graph data was not used", text)

    def test_a_graph_answer_says_nothing_of_the_kind(self) -> None:
        result = self.route("definition", "normalize")
        self.assertTrue(result["graphUsed"])
        self.assertIsNone(result["note"])


class TestStopEarly(RouteCase):
    """AC-T-CIL-PROV-04-05."""

    def test_a_whole_answer_ends_the_walk(self) -> None:
        root = self.root
        whole = tree(sym(root, "normalize", "pkg.util.normalize", "pkg/util.py", 1,
                         children=[sym(root, "slug", "pkg.util.slug", "pkg/util.py", 5, site="pkg/util.py:6")]))
        self.engine(lambda request: whole if request["op"] == "callers" else self.fail(request))
        with mock.patch.object(sources, "ask", wraps=sources.ask) as asked:
            result = self.route("callers", "normalize")
        self.assertEqual([c.args[1] for c in asked.call_args_list], [sources.ENGINE])
        self.assertEqual([s["source"] for s in result["steps"]], [sources.ENGINE])
        self.assertEqual((result["answeredBy"], result["partial"], result["graphUsed"]), (sources.ENGINE, False, True))

    def test_the_index_answering_ends_the_walk_before_the_search(self) -> None:
        with mock.patch.object(sources, "ask", wraps=sources.ask) as asked:
            result = self.route("definition", "normalize")
        self.assertEqual([c.args[1] for c in asked.call_args_list], [sources.ENGINE, sources.DEFINITIONS])
        self.assertNotIn(sources.SEARCH, [s["source"] for s in result["steps"]])

    def test_an_unresolved_relationship_does_not_end_it(self) -> None:
        root = self.root
        open_end = tree(sym(root, "normalize", "pkg.util.normalize", "pkg/util.py", 1,
                            children=[{"external": "self.items.append", "site": "pkg/util.py:2"}]))
        self.engine(lambda request: open_end)
        result = self.route("callers", "normalize")
        step = self.steps(result)[sources.ENGINE]
        self.assertEqual(step["reason"], sources.LEFT_PARTIAL)
        self.assertEqual(step["partialBecause"], [sources.UNRESOLVED_EDGE])
        self.assertTrue(self.steps(result)[sources.SEARCH]["called"])


class TestPartial(RouteCase):
    """AC-T-CIL-PROV-04-06."""

    def test_an_answer_that_misses_what_was_named_is_partial_and_the_next_is_asked(self) -> None:
        root = self.root
        self.engine(lambda request: [sym(root, "slug", "pkg.util.slug", "pkg/util.py", 5)])
        result = self.route("definition", "normalize")
        step = self.steps(result)[sources.ENGINE]
        self.assertEqual((step["reason"], step["partialBecause"]), (sources.LEFT_PARTIAL, [sources.NO_MATCH]))
        self.assertTrue(self.steps(result)[sources.DEFINITIONS]["called"])
        self.assertEqual((result["answeredBy"], result["partial"]), (sources.DEFINITIONS, False))

    def test_an_answer_the_source_calls_incomplete_is_partial_and_the_next_is_asked(self) -> None:
        root = self.root
        cut = tree(sym(root, "ghost_fn", "pkg.ghost_fn", "pkg/ghost.py", 1, more=3), truncated=True)
        self.engine(lambda request: cut)
        with mock.patch.object(sources, "ask", wraps=sources.ask) as asked:
            result = self.route("callers", "ghost_fn")
        self.assertEqual([c.args[1] for c in asked.call_args_list], [sources.ENGINE, sources.SEARCH])
        self.assertEqual(self.steps(result)[sources.ENGINE]["partialBecause"], [sources.INCOMPLETE])
        self.assertEqual(self.steps(result)[sources.SEARCH]["reason"], sources.LEFT_EMPTY)
        self.assertEqual((result["answeredBy"], result["partial"], result["partialReasons"]),
                         (sources.ENGINE, True, [sources.INCOMPLETE]))

    def test_routed_callees_keep_the_engines_exact_edge_over_the_fallback_search(self) -> None:
        root = self.root
        exact = sym(root, "slug", "pkg.util.slug", "pkg/util.py", 5, confidence="exact")
        open_end = tree(sym(root, "normalize", "pkg.util.normalize", "pkg/util.py", 1,
                            children=[exact, {"external": "text.strip", "site": "pkg/util.py:2"}]))
        self.engine(lambda request: open_end)
        alone = self.route("callees", "normalize")
        steps = self.steps(alone)
        search = steps[sources.SEARCH]
        # The search was asked, found the definition of normalize itself, and is not the answer.
        self.assertTrue(search["called"])
        self.assertGreater(search["total"], 0)
        self.assertEqual(search["reason"], sources.NOT_CHOSEN)
        self.assertEqual((alone["answeredBy"], alone["partial"], alone["partialReasons"]),
                         (sources.ENGINE, True, [sources.UNRESOLVED_EDGE]))
        self.assertTrue(alone["graphUsed"])
        self.assertIsNone(alone["note"])
        named = {a.get("qname") for a in sources.artifacts(alone["answer"]["items"]) if isinstance(a, dict)}
        self.assertIn("pkg.util.slug", named)
        # The routed answer is the one the engine gives when asked alone.
        only = sources.ask(self.root, sources.ENGINE, "callees", "normalize", engine_api=engine,
                           project=self.project, db=self.db)
        self.assertEqual(alone["answer"]["items"], only.as_dict()["items"])

    def test_with_no_earlier_answer_the_search_still_answers(self) -> None:
        self.engine(lambda request: tree())
        result = self.route("callees", "normalize")
        self.assertEqual(self.steps(result)[sources.ENGINE]["reason"], sources.LEFT_EMPTY)
        self.assertEqual(self.steps(result)[sources.SEARCH]["reason"], sources.ANSWERED)
        self.assertEqual((result["answeredBy"], result["partial"], result["graphUsed"]),
                         (sources.SEARCH, False, False))
        self.assertIn("built-in search answered", result["note"])

    def test_a_search_asked_for_is_answered_by_the_search(self) -> None:
        self.engine(lambda request: tree())
        result = self.route("search", "normalize")
        self.assertEqual(self.steps(result)[sources.SEARCH]["reason"], sources.ANSWERED)
        self.assertEqual((result["answeredBy"], result["partial"]), (sources.SEARCH, False))

    def test_a_cut_answer_is_partial(self) -> None:
        result = self.route("definition", "value", limit=1)  # two definitions, one shown
        step = self.steps(result)[sources.DEFINITIONS]
        self.assertEqual((step["reason"], step["partialBecause"]), (sources.LEFT_PARTIAL, [sources.INCOMPLETE]))
        self.assertTrue(self.steps(result)[sources.SEARCH]["called"])

    def test_references_with_more_sites_than_shown_are_partial(self) -> None:
        root = self.root
        found = {"targets": [sym(root, "normalize", "pkg.util.normalize", "pkg/util.py", 1)],
                 "refs": [{"file": f"{root.as_posix()}/pkg/util.py", "line": 6, "kind": "call",
                           "confidence": "exact", "from": "pkg.util.slug", "text": "normalize(text)"}],
                 "total": 4}
        self.engine(lambda request: found)
        result = self.route("references", "normalize")
        self.assertEqual(self.steps(result)[sources.ENGINE]["partialBecause"], [sources.INCOMPLETE])
        self.assertTrue(self.steps(result)[sources.AGENT]["called"])


if __name__ == "__main__":
    unittest.main()
