"""`praukron engine overlap`: overlapping work between active tasks, as information.

The index is written by the test with `sqlite3` and the store's own schema, as
`tests/test_code_map.py` does. Its graph, callers first:

    pkg/service.py#Catalog.add -[call exact]-> pkg/util.py#normalize
    pkg/util.py#slug           -[call exact]-> pkg/util.py#normalize
    main.py#main               -[call likely]-> pkg/service.py#Catalog.add

T-TWO and T-THREE are WIP; T-ONE is DONE and T-FOUR is TODO, so neither of
those is compared.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, compile as compiler, engine, layout, mutate  # noqa: E402
from test_code_map import SOURCES, write_index  # noqa: E402
from test_code_references import chronicle_bytes, reference  # noqa: E402
from test_praukron import build_fixture  # noqa: E402

FOURTH_TASK = """
## T-FOUR: Paint it
- Status: TODO
- Module: M-FOUNDATION
- Validation: UNTESTED
- Dependencies: T-ONE
- Owner: unassigned
- AC: AC-T-FOUR
- Evidence: —
- Governed by: ADR-001
"""

FOURTH_CONTRACT = """
## AC-T-FOUR — Paint it

- `AC-T-FOUR-01` — Given walls, When paint goes on, Then it dries.
  `TEST` · `NOT_RUN`
"""


def run(root: Path, *argv: str, stdin: str | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin or "")):
        code = cli.main(["-C", str(root), *argv])
    return code, out.getvalue(), err.getvalue()


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class OverlapCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-overlap-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "shop")
        for path, text in SOURCES.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")
        self.authority = self.root / layout.AUTHORITY_DIR
        tasks = self.authority / "TASKS.md"
        text = tasks.read_text(encoding="utf-8")
        text = text.replace("## T-TWO: Build on it\n- Status: TODO", "## T-TWO: Build on it\n- Status: WIP")
        text = text.replace("## T-THREE: Finish later\n- Status: TODO\n- Module: M-FOUNDATION\n"
                            "- Validation: UNTESTED\n- Dependencies: T-TWO",
                            "## T-THREE: Finish later\n- Status: WIP\n- Module: M-FOUNDATION\n"
                            "- Validation: UNTESTED\n- Dependencies: T-ONE")
        tasks.write_text(text + FOURTH_TASK, encoding="utf-8")
        acceptance = self.authority / "ACCEPTANCE.md"
        acceptance.write_text(acceptance.read_text(encoding="utf-8") + FOURTH_CONTRACT, encoding="utf-8")
        self.assertEqual([t.id for t in compiler.load(self.root).tasks if t.status == "WIP"], ["T-TWO", "T-THREE"])
        self.db = engine.index_path(self.root)
        write_index(self.db, str(self.root), {p: len(t.encode("utf-8")) for p, t in SOURCES.items()})
        environ = mock.patch.dict(os.environ, {engine.ENV_VAR: ""})
        environ.start()
        self.addCleanup(environ.stop)
        loader = mock.patch.object(engine, "_cdll", side_effect=AssertionError("the library was loaded"))
        loader.start()
        self.addCleanup(loader.stop)

    def code(self, *records: str) -> None:
        (self.authority / "CODE.md").write_text("# Code references\n\n" + "\n".join(records), encoding="utf-8")

    def overlap(self) -> dict:
        before = tree(self.root)
        code, out, err = run(self.root, "engine", "overlap", "--json")
        self.assertEqual((code, err), (0, ""))
        # Nothing the answer computes is written: no chronicle change, no lock, no index refresh.
        self.assertEqual(tree(self.root), before)
        return json.loads(out)

    def text(self) -> str:
        code, out, err = run(self.root, "engine", "overlap")
        self.assertEqual((code, err), (0, ""))
        return out


class TestDirectOverlap(OverlapCase):
    """AC-T-CIL-GRAPH-02-01: direct file or symbol overlap names both WIP tasks."""

    def test_planned_same_file_is_a_file_overlap_naming_both_tasks(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/util.py", Symbol="slug", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Symbol="normalize", Kind="function"),
            reference("CR-T-ONE-01", "T-ONE", "pkg/util.py", Scope="observed", Source="git_diff"),
        )
        result = self.overlap()
        self.assertEqual([t["id"] for t in result["active"]], ["T-TWO", "T-THREE"])
        files = [f for f in result["direct"] if f["kind"] == "file"]
        self.assertEqual(len(files), 1)
        self.assertEqual((files[0]["tasks"], files[0]["path"], files[0]["label"]),
                         (["T-TWO", "T-THREE"], "pkg/util.py", "direct"))
        self.assertEqual([r["id"] for r in files[0]["references"]["T-TWO"]], ["CR-T-TWO-01"])
        self.assertEqual([r["id"] for r in files[0]["references"]["T-THREE"]], ["CR-T-THREE-01"])
        # Different symbols in one file: a file overlap, not a symbol overlap; DONE T-ONE is not compared.
        self.assertEqual([f for f in result["direct"] if f["kind"] == "symbol"], [])
        self.assertNotIn("T-ONE", json.dumps(result["direct"]))
        self.assertIn("direct file overlap: T-TWO and T-THREE both reference pkg/util.py", self.text())

    def test_observed_and_planned_same_symbol_is_a_symbol_overlap(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/service.py", Symbol="Catalog.add", Kind="method",
                      Scope="observed", Source="git_diff", Verification="verified"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/service.py", Symbol="Catalog", Kind="class"),
        )
        result = self.overlap()
        symbols = [f for f in result["direct"] if f["kind"] == "symbol"]
        self.assertEqual(len(symbols), 1)
        self.assertEqual(symbols[0]["tasks"], ["T-TWO", "T-THREE"])
        self.assertEqual(symbols[0]["symbols"], {"T-TWO": "Catalog.add", "T-THREE": "Catalog"})
        self.assertEqual(symbols[0]["references"]["T-TWO"][0]["scope"], "observed")
        self.assertEqual(symbols[0]["references"]["T-THREE"][0]["scope"], "planned")
        self.assertEqual(result["counts"]["symbol"], 1)
        self.assertIn("direct symbol overlap: T-TWO (pkg/service.py#Catalog.add) and T-THREE "
                      "(pkg/service.py#Catalog)", self.text())

    def test_withdrawn_superseded_and_other_repository_references_are_left_out(self):
        cases = {
            "withdrawn": [reference("CR-T-THREE-01", "T-THREE", "pkg/util.py",
                                    Withdrawn="2026-01-03 · no longer needed")],
            "superseded": [reference("CR-T-THREE-01", "T-THREE", "pkg/util.py"),
                           reference("CR-T-THREE-02", "T-THREE", "main.py", Replaces="CR-T-THREE-01")],
            "other repository": [reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Repository="billing")],
        }
        for name, records in cases.items():
            with self.subTest(name):
                self.code(reference("CR-T-TWO-01", "T-TWO", "pkg/util.py"), *records)
                self.assertEqual(self.overlap()["direct"], [])

    def test_a_renamed_files_former_path_counts_as_its_path(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/helpers.py", Scope="observed", Source="git_diff",
                      Was="pkg/util.py"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py"),
        )
        result = self.overlap()
        self.assertEqual([(f["kind"], f["tasks"], f["path"]) for f in result["direct"]],
                         [("file", ["T-TWO", "T-THREE"], "pkg/util.py")])
        self.assertEqual([r["id"] for r in result["direct"][0]["references"]["T-TWO"]], ["CR-T-TWO-01"])

    def test_tasks_not_in_progress_and_separate_files_are_not_reported(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/util.py"),
            reference("CR-T-THREE-01", "T-THREE", "main.py"),
            reference("CR-T-FOUR-01", "T-FOUR", "pkg/util.py"),
            reference("CR-T-ONE-01", "T-ONE", "main.py", Scope="observed", Source="git_diff"),
        )
        self.assertEqual(self.overlap()["direct"], [])


class TestDependencyOverlap(OverlapCase):
    """AC-T-CIL-GRAPH-02-02: dependency overlap from the index, derived; unknown with no index."""

    def records(self) -> None:
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "main.py", Symbol="main", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/service.py", Symbol="Catalog.add", Kind="method"),
        )

    def test_an_edge_between_two_tasks_code_is_a_derived_dependency_overlap(self):
        self.records()
        result = self.overlap()
        self.assertEqual(result["direct"], [])
        self.assertEqual(result["dependency"]["state"], "derived")
        findings = result["dependency"]["findings"]
        self.assertEqual(len(findings), 1)
        self.assertEqual((findings[0]["kind"], findings[0]["label"], findings[0]["tasks"]),
                         ("dependency", "derived", ["T-TWO", "T-THREE"]))
        edge = findings[0]["edges"][0]
        self.assertEqual((edge["from"]["symbol"], edge["to"]["symbol"], edge["kind"], edge["confidence"]),
                         ("main", "Catalog.add", "call", "likely"))
        self.assertEqual(result["counts"]["dependency"], 1)
        text = self.text()
        self.assertIn("potential dependency overlap (derived): T-TWO depends on T-THREE", text)

    def test_no_edge_no_dependency_finding(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "main.py", Symbol="main", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Symbol="slug", Kind="function"),
        )
        result = self.overlap()
        self.assertEqual((result["dependency"]["state"], result["dependency"]["findings"]), ("derived", []))

    def test_without_an_index_direct_overlap_stays_and_dependency_is_unknown(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "main.py", Symbol="main", Kind="function"),
            reference("CR-T-TWO-02", "T-TWO", "pkg/util.py"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/service.py", Symbol="Catalog.add", Kind="method"),
            reference("CR-T-THREE-02", "T-THREE", "pkg/util.py", Scope="observed", Source="git_diff"),
        )
        # With the index: main calls Catalog.add, and Catalog.add calls into pkg/util.py.
        self.assertEqual([f["tasks"] for f in self.overlap()["dependency"]["findings"]],
                         [["T-THREE", "T-TWO"], ["T-TWO", "T-THREE"]])
        self.db.unlink()
        result = self.overlap()
        self.assertFalse(self.db.exists())  # never built or refreshed
        self.assertEqual([(f["kind"], f["path"]) for f in result["direct"]], [("file", "pkg/util.py")])
        self.assertEqual(result["dependency"]["state"], "unknown")
        self.assertEqual(result["dependency"]["findings"], [])
        self.assertIn("unknown", result["dependency"]["text"])
        self.assertEqual(result["counts"]["dependencyState"], "unknown")
        text = self.text()
        self.assertIn("direct file overlap: T-TWO and T-THREE", text)
        self.assertIn("dependency overlap: unknown", text)

    def test_dependency_is_one_edge_not_a_longer_path(self):
        # main -> Catalog.add -> normalize: two edges apart, so no dependency overlap.
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "main.py", Symbol="main", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Symbol="normalize", Kind="function"),
        )
        result = self.overlap()
        self.assertEqual((result["dependency"]["state"], result["dependency"]["findings"]), ("derived", []))

    def test_code_both_tasks_reference_is_not_reported_again_as_dependency(self):
        # slug calls normalize; T-THREE references the whole file, so slug is its code too.
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/util.py", Symbol="slug", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py"),
        )
        result = self.overlap()
        self.assertEqual([(f["kind"], f["path"]) for f in result["direct"]], [("file", "pkg/util.py")])
        self.assertEqual(result["dependency"]["findings"], [])

    def test_the_index_is_read_not_refreshed(self):
        self.records()
        before = self.db.read_bytes()
        with mock.patch.object(engine, "load", side_effect=AssertionError("the library was loaded")):
            self.overlap()
        self.assertEqual(self.db.read_bytes(), before)


class TestInformationOnly(OverlapCase):
    """AC-T-CIL-GRAPH-02-03: with an overlap finding, claim, update and close are not refused; nothing is locked."""

    def write(self, task: str, changes: dict) -> dict:
        revision = mutate.section((self.authority / "TASKS.md").read_bytes(), task).revision
        payload = json.dumps({"id": task, "expectRevision": revision, "set": changes})
        code, out, err = run(self.root, "task", "update", "--input", "-", stdin=payload)
        result = json.loads(out)
        self.assertEqual((code, err), (0, ""), result)
        self.assertTrue(result["written"], result)
        return result

    def test_claim_update_and_close_with_overlap_present(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/util.py", Symbol="normalize", Kind="function"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Symbol="normalize", Kind="function"),
            reference("CR-T-FOUR-01", "T-FOUR", "pkg/util.py", Symbol="normalize", Kind="function"),
        )
        before = self.overlap()
        self.assertEqual({f["kind"] for f in before["direct"]}, {"file", "symbol"})
        # Claim a third task onto the same symbol: not refused.
        self.write("T-FOUR", {"status": "WIP", "owner": "agent", "claimed": "2026-12-03"})
        claimed = self.overlap()
        self.assertIn(["T-THREE", "T-FOUR"], [f["tasks"] for f in claimed["direct"]])
        # Update one side of the overlap: not refused.
        self.write("T-THREE", {"evidence": "Roof half on."})
        # Close the other side: not refused.
        acceptance = self.authority / "ACCEPTANCE.md"
        acceptance.write_text(acceptance.read_text(encoding="utf-8").replace(
            "Then they stand.\n  `TEST` · `NOT_RUN`", "Then they stand.\n  `TEST` · `PASS`"), encoding="utf-8")
        self.write("T-TWO", {"status": "DONE", "evidence": "Walls stand."})
        project = compiler.load(self.root)
        self.assertEqual([project.task(t).status for t in ("T-TWO", "T-THREE", "T-FOUR")], ["DONE", "WIP", "WIP"])
        after = self.overlap()
        self.assertEqual({tuple(f["tasks"]) for f in after["direct"]}, {("T-THREE", "T-FOUR")})
        # Nothing is locked: no file anywhere names a lock, a lease or an assignment.
        names = [p.name.lower() for p in self.root.rglob("*")]
        self.assertFalse([n for n in names if "lock" in n or "lease" in n], names)

    def test_the_overlap_answer_states_no_verdict(self):
        self.code(
            reference("CR-T-TWO-01", "T-TWO", "pkg/util.py"),
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py"),
        )
        result = self.overlap()
        self.assertIsNone(result["verdict"])
        self.assertIn("Nothing is refused, locked", result["purpose"])
        before = chronicle_bytes(self.root)
        self.text()
        self.assertEqual(chronicle_bytes(self.root), before)


if __name__ == "__main__":
    unittest.main()
