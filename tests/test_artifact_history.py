"""Artifact history across renames and deletions (AC-T-CIL-SCOPE-03).

Every test builds its own temporary Git repository from synthetic sources;
none touches the repository the suite runs in. A lookup is read through the
command line, as JSON and as text, the way an agent reads it.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, ref, scope  # noqa: E402
from test_scope_capture import GIT, ScopeCase  # noqa: E402

# Long enough that Git's rename detection pairs a lightly edited copy.
LEDGER = "".join(f"def entry_{n}(value):\n    return value + {n}\n\n\n" for n in range(12))


class HistoryCase(ScopeCase):
    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["-C", str(self.root), *argv])
        return code, out.getvalue(), err.getvalue()

    def lookup(self, target: str) -> dict:
        code, out, err = self.run_cli("refs", target, "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def text(self, target: str) -> str:
        code, out, err = self.run_cli("refs", target)
        self.assertEqual(code, 0, err)
        return out

    def plan_reference(self, path: str, symbol: str | None = None, task: str = "T-THREE") -> str:
        payload = {"task": task, "title": f"Planned {path}", "path": path, "relation": "modifies",
                   "scope": "planned", "source": "agent", "recordedBy": "agent/planner"}
        if symbol:
            payload.update({"symbol": symbol, "kind": "function"})
        result = ref.add(self.root, payload)
        self.assertTrue(result["ok"], result)
        return result["recordId"]

    def capture(self, task: str, base: str, head: str) -> dict:
        result = scope.capture(self.root, task, base, head)
        self.assertTrue(result["ok"], result)
        return result

    def records(self, task: str = "T-TWO") -> dict[str, object]:
        return {(f"{r.path}#{r.symbol}" if r.symbol else r.path): r
                for r in self.project().references if r.task == task and r.scope == "observed"}


@unittest.skipIf(GIT is None, "git is not installed")
class TestRenamedFile(HistoryCase):
    """AC-T-CIL-SCOPE-03-01."""

    def test_old_path_references_stay_retrievable_and_link_to_the_new_path(self):
        base = self.repository({"src/ledger.py": LEDGER, "README.md": "readme\n"})
        earlier = self.plan_reference("src/ledger.py")
        earlier_symbol = self.plan_reference("src/ledger.py", "entry_3")
        self.git("mv", "src/ledger.py", "src/books.py")
        self.write("src/books.py", LEDGER.replace("value + 3", "value + 33"))
        head = self.commit("rename the ledger")
        self.capture("T-TWO", base, head)
        records = self.records()
        renamed = records["src/books.py"]
        self.assertEqual(renamed.was, "src/ledger.py")
        # The evidence names the commit range and Git's own report of the rename.
        self.assertIn(head[:12], renamed.evidence)
        self.assertRegex(renamed.evidence, r"renamed from src/ledger\.py \(git diff -M: R0[0-9]{2}\)")
        # The modified symbol keeps its earlier artifact: Git shows the file, the extractor the name.
        self.assertEqual(records["src/books.py#entry_3"].was, "src/ledger.py#entry_3")

        old = self.lookup("src/ledger.py")
        self.assertEqual([r["id"] for r in old["references"]], [earlier, earlier_symbol])
        self.assertEqual([t["id"] for t in old["tasks"]], ["T-THREE"])
        self.assertFalse(old["deleted"])
        self.assertEqual(len(old["renamedTo"]), 1)
        link = old["renamedTo"][0]
        self.assertEqual((link["path"], link["reference"], link["task"], link["revision"]),
                         ("src/books.py", renamed.id, "T-TWO", head))
        self.assertEqual(link["evidence"], renamed.evidence)

        new = self.lookup("src/books.py")
        self.assertEqual(len(new["renamedFrom"]), 1)
        back = new["renamedFrom"][0]
        self.assertEqual((back["path"], back["reference"]), ("src/ledger.py", renamed.id))
        self.assertEqual(back["references"], [earlier, earlier_symbol])

        symbol = self.lookup("src/ledger.py#entry_3")
        self.assertEqual([r["id"] for r in symbol["references"]], [earlier_symbol])
        self.assertIn(("src/books.py#entry_3", records["src/books.py#entry_3"].id),
                      [(l["path"], l["reference"]) for l in symbol["renamedTo"]])

        text = self.text("src/ledger.py")
        self.assertIn(f"renamed to src/books.py — {renamed.id} (T-TWO) · evidence: ", text)
        self.assertIn(earlier, text)
        self.assertIn(f"renamed from src/ledger.py — {renamed.id}", self.text("src/books.py"))

    def test_a_path_never_renamed_has_no_link(self):
        base = self.repository({"src/ledger.py": LEDGER})
        self.write("src/ledger.py", LEDGER.replace("value + 3", "value + 33"))
        self.capture("T-TWO", base, self.commit("edit"))
        result = self.lookup("src/ledger.py")
        self.assertEqual((result["renamedTo"], result["renamedFrom"], result["deleted"]), ([], [], False))


@unittest.skipIf(GIT is None, "git is not installed")
class TestDeletedArtifact(HistoryCase):
    """AC-T-CIL-SCOPE-03-02."""

    def test_a_deleted_file_and_symbol_keep_their_references_and_tasks(self):
        base = self.repository({"src/gone.py": "class Old:\n    def run(self):\n        pass\n",
                                "README.md": "readme\n"})
        planned_file = self.plan_reference("src/gone.py")
        planned_symbol = self.plan_reference("src/gone.py", "Old.run")
        (self.root / "src/gone.py").unlink()
        self.capture("T-TWO", base, self.commit("drop gone"))
        deletion = self.records()["src/gone.py"]
        self.assertEqual((deletion.relation, deletion.lifecycle), ("deletes", "deleted"))

        found = self.lookup("src/gone.py")
        self.assertTrue(found["deleted"])
        self.assertEqual(found["deletedBy"], deletion.id)
        ids = [r["id"] for r in found["references"]]
        self.assertIn(planned_file, ids)
        self.assertIn(planned_symbol, ids)
        self.assertEqual(sorted(t["id"] for t in found["tasks"]), ["T-THREE", "T-TWO"])

        symbol = self.lookup("src/gone.py#Old.run")
        self.assertTrue(symbol["deleted"])
        self.assertEqual(symbol["deletedBy"], self.records()["src/gone.py#Old.run"].id)
        self.assertIn(planned_symbol, [r["id"] for r in symbol["references"]])
        self.assertIn("T-THREE", [t["id"] for t in symbol["tasks"]])
        self.assertIn(f"DELETED — recorded by {deletion.id}", self.text("src/gone.py"))

    def test_a_symbol_of_a_deleted_file_is_deleted_until_the_file_returns(self):
        base = self.repository({"src/widget.js": "export function Widget() {}\n", "README.md": "readme\n"})
        planned = self.plan_reference("src/widget.js", "Widget")
        (self.root / "src/widget.js").unlink()
        gone = self.commit("drop widget")
        self.capture("T-TWO", base, gone)
        found = self.lookup("src/widget.js#Widget")
        self.assertTrue(found["deleted"])
        self.assertEqual(found["deletedBy"], self.records()["src/widget.js"].id)
        self.assertEqual([r["id"] for r in found["references"]], [planned])
        # A later capture that creates the file again clears the mark.
        self.write("src/widget.js", "export function Widget() { return 1 }\n")
        self.capture("T-THREE", gone, self.commit("restore widget"))
        self.assertFalse(self.lookup("src/widget.js")["deleted"])
        self.assertFalse(self.lookup("src/widget.js#Widget")["deleted"])

    def test_a_file_that_was_only_changed_is_not_deleted(self):
        base = self.repository({"src/kept.py": "def a():\n    return 1\n"})
        self.write("src/kept.py", "def a():\n    return 2\n")
        self.capture("T-TWO", base, self.commit("edit"))
        self.assertFalse(self.lookup("src/kept.py")["deleted"])
        self.assertIsNone(self.lookup("src/kept.py#a")["deletedBy"])


@unittest.skipIf(GIT is None, "git is not installed")
class TestSameNameOnly(HistoryCase):
    """AC-T-CIL-SCOPE-03-03."""

    def test_two_files_sharing_only_a_name_stay_separate_and_record_it(self):
        base = self.repository({"src/one/util.py": "def first():\n    return 'one'\n" * 1,
                                "src/other.py": "x = 1\n", "README.md": "readme\n"})
        (self.root / "src/one/util.py").unlink()
        (self.root / "src/other.py").unlink()
        self.write("src/two/util.py", "class Unrelated:\n    size = 99\n")
        self.write("src/fresh.py", "y = 2\n")
        self.capture("T-TWO", base, self.commit("replace util"))
        records = self.records()
        old, new = records["src/one/util.py"], records["src/two/util.py"]
        self.assertNotEqual(old.id, new.id)
        self.assertIsNone(new.was)
        self.assertEqual((old.relation, new.relation), ("deletes", "creates"))
        self.assertIn("identity not shown", old.uncertainty)
        self.assertIn("src/two/util.py", old.uncertainty)
        self.assertIn("src/one/util.py", new.uncertainty)
        # Files that share nothing but the change are not doubted.
        self.assertIsNone(records["src/other.py"].uncertainty)
        self.assertIsNone(records["src/fresh.py"].uncertainty)

        found = self.lookup("src/one/util.py")
        self.assertEqual(found["renamedTo"], [])
        files = [r for r in found["references"] if r["symbol"] is None]
        self.assertEqual([r["id"] for r in files], [old.id])
        self.assertIn("identity not shown", files[0]["uncertainty"])
        self.assertEqual(self.lookup("src/two/util.py")["renamedFrom"], [])
        self.assertIn("UNCERTAIN: identity not shown", self.text("src/two/util.py"))


@unittest.skipIf(GIT is None, "git is not installed")
class TestIdentityNotShown(HistoryCase):
    """AC-T-CIL-SCOPE-03-04."""

    def test_a_split_symbol_stays_separate_from_its_parts(self):
        base = self.repository({"src/job.py": "def process(rows):\n    load(rows)\n    save(rows)\n",
                                "README.md": "readme\n"})
        self.write("src/job.py", "def load(rows):\n    return rows\n\n\ndef save(rows):\n    return None\n")
        self.capture("T-TWO", base, self.commit("split"))
        records = self.records()
        parts = [records[k] for k in ("src/job.py#process", "src/job.py#load", "src/job.py#save")]
        self.assertEqual([p.relation for p in parts], ["deletes", "creates", "creates"])
        for part in parts:
            with self.subTest(symbol=part.symbol):
                self.assertIsNone(part.was)
                self.assertIn("identity not shown", part.uncertainty)
        self.assertIn("src/job.py#load", parts[0].uncertainty)
        self.assertIn("src/job.py#save", parts[0].uncertainty)
        self.assertIn("src/job.py#process", parts[1].uncertainty)
        found = self.lookup("src/job.py#process")
        self.assertTrue(found["deleted"])
        self.assertEqual(found["renamedTo"], [])

    def test_merged_symbols_stay_separate_from_the_merge(self):
        base = self.repository({"src/m.py": "def a():\n    return 1\n\n\ndef b():\n    return 2\n"})
        self.write("src/m.py", "def ab():\n    return 3\n")
        self.capture("T-TWO", base, self.commit("merge"))
        records = self.records()
        self.assertEqual({k for k in records if "#" in k}, {"src/m.py#a", "src/m.py#b", "src/m.py#ab"})
        merged = records["src/m.py#ab"]
        self.assertIn("src/m.py#a", merged.uncertainty)
        self.assertIn("src/m.py#b", merged.uncertainty)
        self.assertIn("src/m.py#ab", records["src/m.py#a"].uncertainty)
        self.assertIsNone(merged.was)

    def test_a_symbol_moved_to_another_file_stays_two_records(self):
        base = self.repository({"src/a.py": "def helper(v):\n    return v\n\n\ndef stay():\n    return 0\n",
                                "src/b.py": "def other():\n    return 1\n"})
        self.write("src/a.py", "def stay():\n    return 0\n")
        self.write("src/b.py", "def other():\n    return 1\n\n\ndef helper(v):\n    return v\n")
        self.capture("T-TWO", base, self.commit("move helper"))
        records = self.records()
        gone, made = records["src/a.py#helper"], records["src/b.py#helper"]
        self.assertEqual((gone.relation, made.relation), ("deletes", "creates"))
        self.assertIsNone(made.was)
        self.assertIn("src/b.py#helper", gone.uncertainty)
        self.assertIn("src/a.py#helper", made.uncertainty)
        self.assertEqual(self.lookup("src/a.py#helper")["renamedTo"], [])
        self.assertIn("UNCERTAIN: identity not shown", self.text("src/b.py#helper"))

    def test_two_branches_that_changed_one_artifact_stay_separate(self):
        base = self.repository({"src/m.py": "def a():\n    return 1\n", "README.md": "readme\n"})
        self.git("checkout", "-q", "-b", "other")
        self.write("src/m.py", "def a():\n    return 2\n")
        theirs = self.commit("their change")
        self.git("checkout", "-q", "-")
        self.write("src/m.py", "def a():\n    return 3\n")
        ours = self.commit("our change")
        self.capture("T-TWO", base, ours)
        self.capture("T-THREE", base, theirs)
        first, second = self.records("T-TWO"), self.records("T-THREE")
        self.assertIsNone(first["src/m.py"].uncertainty)
        for key in ("src/m.py", "src/m.py#a"):
            with self.subTest(artifact=key):
                self.assertNotEqual(first[key].id, second[key].id)
                self.assertIn(first[key].id, second[key].uncertainty)
                self.assertIn(ours[:12], second[key].uncertainty)
        found = self.lookup("src/m.py")
        by_id = {r["id"]: r for r in found["references"]}
        # Each side shows the doubt: the later record holds it, the earlier is named in it.
        self.assertIn("identity not shown", by_id[second["src/m.py"].id]["uncertainty"])
        self.assertEqual(by_id[first["src/m.py"].id]["uncertainWith"], [second["src/m.py"].id])
        self.assertIn(f"UNCERTAIN: identity not shown, see {second['src/m.py'].id}", self.text("src/m.py"))

    def test_a_later_change_on_the_same_line_is_not_doubted(self):
        base = self.repository({"src/m.py": "def a():\n    return 1\n"})
        self.write("src/m.py", "def a():\n    return 2\n")
        first = self.commit("first")
        self.capture("T-TWO", base, first)
        self.write("src/m.py", "def a():\n    return 3\n")
        self.capture("T-THREE", first, self.commit("second"))
        for key, record in self.records("T-THREE").items():
            with self.subTest(artifact=key):
                self.assertIsNone(record.uncertainty)


if __name__ == "__main__":
    unittest.main()
