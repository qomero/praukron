"""Records and the code they reference, found from a question (AC-T-CIL-RETR-01)."""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, layout, recall  # noqa: E402
from test_code_lookup import ASSUMPTIONS  # noqa: E402
from test_code_references import reference  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402


def run(root: Path, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["-C", str(root), *argv])
    return code, out.getvalue(), err.getvalue()


def target(item: dict) -> str:
    """A result's name: a record's id, or a file's path and symbol."""
    if "id" in item:
        return item["id"]
    return f"{item.get('path', '')}#{item['symbol']}" if item.get("symbol") else item["path"]


class RecallCase(FixtureCase):
    """The fixture's tasks: T-ONE (DONE, "Lay the foundation"), T-TWO and
    T-THREE (TODO), all governed by ADR-001 "Do the simple thing"; T-THREE's
    criterion is about a roof that keeps rain out."""

    references = ""

    def setUp(self) -> None:
        super().setUp()
        authority = self.root / layout.AUTHORITY_DIR
        (authority / "ASSUMPTIONS.md").write_text(ASSUMPTIONS, encoding="utf-8")
        (authority / "CODE.md").write_text("# Code references\n\n" + self.references, encoding="utf-8")

    def found(self, *query: str) -> dict:
        code, out, err = run(self.root, "retrieve", *query, "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)


class TestOrdinaryWords(RecallCase):
    """AC-T-CIL-RETR-01-01: a question that names no file or symbol finds the
    records first and returns the files and symbols they reference."""

    references = "\n".join([
        reference("CR-T-THREE-01", "T-THREE", "src/house/roof.py", Symbol="Roof.seal", Kind="method"),
        reference("CR-T-ONE-01", "T-ONE", "src/ledger/money.py", Relation="creates"),
        reference("CR-T-TWO-01", "T-TWO", "src/house/walls.py"),
    ])

    def test_a_criterion_in_words_brings_its_tasks_code(self):
        pack = self.found("where does rain meet the roof?")
        # The record is found and loaded: its contract is in the pack.
        self.assertIn(("AC-T-THREE-01", "words"), [(r["entity"], r["why"]) for r in pack["routed"]])
        self.assertIn(("ACCEPTANCE", "AC-T-THREE"), [(i["kind"], i["id"]) for i in pack["items"]])
        results = pack["found"]["results"]
        names = [target(r) for r in results]
        self.assertIn("AC-T-THREE-01", names)
        roof = results[names.index("src/house/roof.py#Roof.seal")]
        self.assertEqual((roof["kind"], roof["tasks"], roof["references"]),
                         ("symbol", ["T-THREE"], ["CR-T-THREE-01"]))
        # Only the code the matched records reach, not every reference.
        self.assertNotIn("src/ledger/money.py", names)
        self.assertNotIn("src/house/walls.py", names)
        # Before the index fallback: the question was answered from the records.
        self.assertNotIn("INDEX", [i["kind"] for i in pack["items"]])

    def test_tasks_decisions_and_assumptions_in_words(self):
        by_question = {
            "lay the foundation": ("T-ONE", "TASK", "src/ledger/money.py"),
            "the simple thing": ("ADR-001", "DECISION", "src/house/walls.py"),
            "ledger currency": ("A-1", "ASSUMPTION", "src/ledger/money.py"),
        }
        for question, (record, kind, path) in by_question.items():
            with self.subTest(question=question):
                pack = self.found(question)
                self.assertIn((kind, record), [(i["kind"], i["id"]) for i in pack["items"]])
                names = [target(r) for r in pack["found"]["results"]]
                self.assertIn(record, names)
                self.assertIn(path, names)
                # Within a rank, records come before code.
                for rank in recall.RANKS:
                    kinds = [r["kind"] in ("file", "symbol") for r in pack["found"]["results"]
                             if r["rank"] == rank]
                    self.assertEqual(kinds, sorted(kinds), rank)

    def test_the_text_lists_records_and_code(self):
        code, text, err = run(self.root, "retrieve", "where does rain meet the roof?")
        self.assertEqual(code, 0, err)
        self.assertIn("## FOUND · records the question matches, and the code they reference", text)
        self.assertIn("criterion AC-T-THREE-01 [NOT_RUN]", text)
        self.assertIn("symbol src/house/roof.py#Roof.seal · production · T-THREE — CODE.md#CR-T-THREE-01", text)

    def test_a_named_assumption_is_loaded(self):
        pack = self.found("is A-1 still open?")
        self.assertEqual(pack["routed"], [{"entity": "A-1", "why": "named"}])
        self.assertEqual([(i["kind"], i["id"]) for i in pack["items"]], [("ASSUMPTION", "A-1")])
        self.assertEqual(pack["found"]["results"][0]["rank"], "exact")

    def test_a_question_matching_nothing_keeps_the_index(self):
        pack = self.found("zebra quokka")
        self.assertEqual([i["kind"] for i in pack["items"]], ["INDEX"])
        self.assertNotIn("found", pack)

    def test_a_named_task_keeps_its_packet(self):
        pack = self.found("T-THREE")
        self.assertEqual(pack["routed"][0], {"entity": "T-THREE", "why": "named"})
        [listed] = pack["references"]
        self.assertEqual(listed["task"], "T-THREE")
        # Nothing past what the question names: the output is as it was.
        self.assertNotIn("found", pack)
        code, text, err = run(self.root, "retrieve", "T-THREE")
        self.assertNotIn("## FOUND", text)


class TestIdentifiersAreNotWords(RecallCase):
    """The parts of an identifier or a path are never matched as words: a
    question that only names records answers exactly as it did without this
    search (review of AC-T-CIL-RETR-01-01)."""

    references = "\n".join([
        reference("CR-T-SEARCH-GRAPH-01", "T-SEARCH-GRAPH", "src/graph/search.py"),
        reference("CR-T-GRAPH-SEARCH-01-01", "T-GRAPH-SEARCH-01", "src/praukron/scope.py",
                  Symbol="Scope.capture", Kind="method"),
    ])

    def setUp(self) -> None:
        super().setUp()
        path = self.root / layout.AUTHORITY_DIR / "TASKS.md"
        text = path.read_text(encoding="utf-8")
        for task_id, title in (("T-GRAPH-SEARCH-01", "Index the store"),
                               ("T-SEARCH-GRAPH", "Search the graph")):
            text += (f"\n## {task_id}: {title}\n- Status: TODO\n- Module: M-FOUNDATION\n"
                     "- Validation: UNTESTED\n- Dependencies: none\n- Owner: unassigned\n"
                     "- Evidence: —\n- Governed by: ADR-001\n")
        path.write_text(text, encoding="utf-8")

    def without_search(self, *argv: str) -> str:
        nothing = {"terms": [], "order": list(recall.RANKS), "total": 0, "results": [], "rest": None,
                   "matched": [], "tests": 0}
        with mock.patch.object(recall, "search", return_value=nothing):
            code, out, err = run(self.root, *argv)
        self.assertEqual(code, 0, err)
        return out

    def test_the_words_of_a_task_id_are_not_matched(self):
        # The same words, asked in words, do reach the other task.
        asked = self.found("search the graph")
        self.assertIn(("TASK", "T-SEARCH-GRAPH"), [(i["kind"], i["id"]) for i in asked["items"]])
        for argv in (("retrieve", "T-GRAPH-SEARCH-01"), ("retrieve", "T-GRAPH-SEARCH-01", "--json"),
                     ("retrieve", "why is T-GRAPH-SEARCH-01 blocked?")):
            with self.subTest(argv=argv):
                code, out, err = run(self.root, *argv)
                self.assertEqual(code, 0, err)
                self.assertEqual(out, self.without_search(*argv))
        self.assertEqual(recall.terms("T-GRAPH-SEARCH-01 ADR-001 AC-T-ONE-01 A-1 R-7 P1 gate G1"), [])

    def test_a_named_path_loads_no_record_through_its_words(self):
        pack = self.found("src/praukron/scope.py")
        self.assertEqual(pack["found"]["terms"], [])
        self.assertNotIn("words", [r["why"] for r in pack["routed"]])
        self.assertNotIn("T-SEARCH-GRAPH", [target(r) for r in pack["found"]["results"]])
        results = {target(r): r["rank"] for r in pack["found"]["results"]}
        # Only the named file's own references, ranked exact; no record is loaded.
        self.assertEqual(results, {"src/praukron/scope.py#Scope.capture": "exact"})
        self.assertNotIn("TASK", [i["kind"] for i in pack["items"]])
        self.assertEqual(recall.terms("src/graph/search.py#Search.run, Graph.search"), [])


class TestRanking(RecallCase):
    """AC-T-CIL-RETR-01-02: exact, verified, revision, active, governance,
    then historical and indirect."""

    def setUp(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        super().setUp()

        def git(*argv: str) -> str:
            return subprocess.run(["git", "-C", str(self.root), *argv], check=True,
                                  capture_output=True, text=True).stdout.strip()

        git("init", "-q")
        git("config", "user.email", "test@example.com")
        git("config", "user.name", "test")
        git("config", "commit.gpgsign", "false")
        git("add", "-A")
        git("commit", "-q", "-m", "fixture")
        head = git("rev-parse", "HEAD")
        references = "\n".join([
            # T-ONE is DONE; T-THREE is open.
            reference("CR-T-ONE-01", "T-ONE", "src/old.py"),
            reference("CR-T-ONE-02", "T-ONE", "src/verified.py", Verification="verified"),
            reference("CR-T-ONE-03", "T-ONE", "src/revision.py", Revision=head[:12]),
            reference("CR-T-ONE-04", "T-ONE", "src/elsewhere.py", Revision="0" * 40),
            reference("CR-T-ONE-05", "T-ONE", "src/dropped.py", Verification="verified",
                      Withdrawn="2026-01-03 the file was removed"),
            reference("CR-T-THREE-01", "T-THREE", "src/active.py"),
            reference("CR-T-THREE-02", "T-THREE", "src/named.py"),
        ])
        (self.root / layout.AUTHORITY_DIR / "CODE.md").write_text(
            "# Code references\n\n" + references, encoding="utf-8")

    def test_ranks_follow_the_criterion(self):
        pack = self.found("src/named.py and the roof that keeps rain out of the foundation")
        results = pack["found"]["results"]
        ranks = {target(r): r["rank"] for r in results}
        self.assertEqual(pack["found"]["order"],
                         ["exact", "verified", "revision", "active", "governance", "historical"])
        expected = {
            "src/named.py": "exact",
            "src/verified.py": "verified",
            "src/revision.py": "revision",
            "src/active.py": "active",
            "AC-T-THREE-01": "governance",
            "AC-T-ONE-01": "governance",
            # A closed task, a reference of it unverified and at no revision of
            # this history, a withdrawn reference, and a task reached only
            # through its criterion.
            "T-ONE": "historical",
            "src/old.py": "historical",
            "src/elsewhere.py": "historical",
            "src/dropped.py": "historical",
            "T-THREE": "historical",
        }
        self.assertEqual({name: ranks.get(name) for name in expected}, expected)
        order = [recall.RANKS.index(r["rank"]) for r in results]
        self.assertEqual(order, sorted(order))
        names = [target(r) for r in results]
        for earlier, later in (("src/named.py", "src/verified.py"), ("src/verified.py", "src/revision.py"),
                               ("src/revision.py", "src/active.py"), ("src/active.py", "AC-T-THREE-01"),
                               ("AC-T-THREE-01", "T-ONE"), ("AC-T-ONE-01", "src/old.py")):
            self.assertLess(names.index(earlier), names.index(later), (earlier, later))

    def test_the_order_is_deterministic(self):
        query = "the roof that keeps rain out of the foundation"
        first = self.found(query)["found"]
        self.assertEqual(self.found(query)["found"], first)
        # Ties within a rank: records before code, better match first, then kind and identifier.
        historical = [target(r) for r in first["results"] if r["rank"] == "historical"]
        files = [n for n in historical if n.startswith("src/")]
        self.assertEqual(files, sorted(files))
        self.assertLess(historical.index("T-ONE"), historical.index(files[0]))


class TestTestsLabelled(RecallCase):
    """AC-T-CIL-RETR-01-03: tests are labelled apart from production code and kept."""

    references = "\n".join([
        reference("CR-T-THREE-01", "T-THREE", "src/house/roof.py"),
        reference("CR-T-THREE-02", "T-THREE", "tests/test_roof.py", Relation="verifies"),
        reference("CR-T-THREE-03", "T-THREE", "src/house/roof_check.py", Class="test",
                  Relation="verifies"),
        reference("CR-T-THREE-04", "T-THREE", "web/roof.spec.ts", Relation="verifies"),
        reference("CR-T-THREE-05", "T-THREE", "docs/roof.md", Class="docs", Relation="documents"),
    ])

    def test_tests_are_kept_and_labelled(self):
        found = self.found("what keeps the rain off the roof?")["found"]
        roles = {target(r): r.get("role") for r in found["results"] if r["kind"] in ("file", "symbol")}
        self.assertEqual(roles, {
            "src/house/roof.py": "production",
            "tests/test_roof.py": "test",
            "src/house/roof_check.py": "test",
            "web/roof.spec.ts": "test",
            "docs/roof.md": "docs",
        })
        self.assertEqual(found["tests"], 3)
        code, text, err = run(self.root, "retrieve", "what keeps the rain off the roof?")
        self.assertEqual(code, 0, err)
        self.assertIn("file tests/test_roof.py · TEST · T-THREE", text)
        self.assertIn("file src/house/roof.py · production · T-THREE", text)

    def test_the_path_rule(self):
        for path in ("tests/a.py", "pkg/test/a.go", "a/__tests__/b.js", "test_a.py", "a_test.go",
                     "a.test.ts", "a.spec.js", "conftest.py"):
            self.assertTrue(recall.is_test(path), path)
        for path in ("src/latest.py", "src/contest.py", "testing_tools.md", "src/attest/a.py"):
            self.assertFalse(recall.is_test(path), path)
        # A recorded class decides: an unclassified path rule never overrides it.
        self.assertFalse(recall.is_test("tests/fixture.json", "config"))
        self.assertTrue(recall.is_test("src/a.py", "test"))


class TestBounded(RecallCase):
    references = "\n".join(
        reference(f"CR-T-THREE-{n:02d}", "T-THREE", f"src/roof/part_{n:03d}.py") for n in range(1, 61))

    def test_results_are_bounded(self):
        found = self.found("what keeps the rain off the roof?")["found"]
        self.assertEqual(len(found["results"]), recall.RESULTS)
        self.assertEqual(found["total"], recall.RESULTS + found["rest"])


def standard(name: str) -> bool:
    """A top-level module of this interpreter's standard library.

    `sys.stdlib_module_names` is new in Python 3.10, so the module is located
    instead: built in, frozen, or a file under the standard library directory
    and not under `site-packages`. Where the list exists, it must agree.
    """
    if name in sys.builtin_module_names:
        found = True
    else:
        spec = importlib.util.find_spec(name)
        origin = spec.origin if spec is not None else None
        if origin in ("built-in", "frozen"):
            found = True
        elif origin is None:
            found = False
        else:
            where = Path(origin).resolve()
            roots = {Path(sysconfig.get_paths()[key]).resolve() for key in ("stdlib", "platstdlib")}
            if os.name == "nt":
                # Windows keeps the standard library's extension modules in DLLs.
                roots.add((Path(sys.base_prefix) / "DLLs").resolve())
            found = (any(root in where.parents for root in roots)
                     and "site-packages" not in where.parts and "dist-packages" not in where.parts)
    listed = getattr(sys, "stdlib_module_names", None)
    if listed is not None:
        return found and (name in listed or name == "__future__")
    return found


class TestStandardLibraryOnly(unittest.TestCase):
    """AC-T-CIL-RETR-01-04: the search reads as standard library only, with no
    embeddings and no vector store."""

    def imports(self, path: Path) -> tuple[set[str], set[str]]:
        """Absolute top-level modules, and the sibling modules imported relatively."""
        absolute, relative = set(), set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                absolute |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    relative |= ({node.module.split(".")[0]} if node.module
                                 else {alias.name for alias in node.names})
                else:
                    absolute.add(node.module.split(".")[0])
        return absolute, relative

    def test_imports(self):
        package = SRC / "praukron"
        own, siblings = self.imports(package / "recall.py")
        # The search module itself: no database, no numeric or model library.
        self.assertFalse(own & {"sqlite3", "dbm", "shelve", "pickle"}, own)
        seen, queue, every = set(), ["recall"], set()
        while queue:
            name = queue.pop()
            if name in seen:
                continue
            seen.add(name)
            absolute, relative = self.imports(package / f"{name}.py")
            every |= absolute
            queue += [r for r in relative if (package / f"{r}.py").is_file()]
        outside = {m for m in every if not standard(m)}
        self.assertEqual(outside, set())
        words = " ".join(sorted(every | seen)).lower()
        for banned in ("embed", "vector", "faiss", "numpy", "sklearn", "torch", "annoy", "chroma"):
            self.assertNotIn(banned, words)


if __name__ == "__main__":
    unittest.main()
