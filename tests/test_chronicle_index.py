"""The derived SQLite index of the chronicle (T-CHRONICLE-INDEX-01)."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from praukron import chronicle_index, cli, compile as compiler, layout  # noqa: E402
from praukron.model import Source  # noqa: E402
from praukron.mutate import record_revision  # noqa: E402

import synth_chronicle  # noqa: E402

CODE = ("# Code references\n\n## CR-T-P1-01-01: the core\n- Task: T-P1-01\n- Path: src/app/core.py\n"
        "- Symbol: Core.run\n- Kind: method\n- Relation: modifies\n- Scope: observed\n- Verification: unverified\n"
        "- Authorization: proposed\n- Source: git_diff\n- Recorded: 2026-10-01 · agent/builder\n")


def build(base: Path, name: str = "chronicle") -> Path:
    root = synth_chronicle.build(base / name, phases_count=3, tasks_per_phase=3, pnone_tasks=2)
    authority = root / layout.AUTHORITY_DIR
    (authority / "CODE.md").write_text(CODE, encoding="utf-8")
    tasks = authority / "TASKS.md"
    tasks.write_text(tasks.read_text(encoding="utf-8").replace(
        "## T-P1-02: ", "## T-P1-02: ", 1).replace("- AC: AC-T-P1-02\n", "- AC: AC-T-P1-02\n- Files: src/app/util.py\n", 1),
        encoding="utf-8")
    return root


def run(root: Path, *argv: str, stdin: str | None = None) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    old = sys.stdin
    try:
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["-C", str(root), *argv])
    finally:
        sys.stdin = old
    return code, out.getvalue(), err.getvalue()


def compiled(root: Path) -> None:
    compiler.write(root, compiler.load(root))


class IndexCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="praukron-index-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = build(self.base)
        self.db = self.root / layout.COMPILED_DIR / chronicle_index.FILE

    def content(self, root: Path | None = None):
        return chronicle_index.content((root or self.root) / layout.COMPILED_DIR / chronicle_index.FILE)


class TestRows(IndexCase):
    """Criterion 01: one row per record section, the relations, derived from the Markdown alone."""

    def setUp(self) -> None:
        super().setUp()
        compiled(self.root)
        self.project = compiler.load(self.root)
        self.rows = self.content()

    def test_written_with_sqlite_beside_project_json(self) -> None:
        self.assertTrue(self.db.is_file())
        with contextlib.closing(sqlite3.connect(self.db)) as con:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertTrue({"meta", "files", "records", "dependencies", "governing", "criteria", "refs",
                         "search"} <= tables)

    def test_every_record_section_is_one_row_with_its_revision(self) -> None:
        records = {(r[0], r[2]): r for r in self.rows["records"]}
        for task in self.project.tasks:
            row = records[(task.source.file, task.id)]
            _, _, record_id, kind, anchor, level, revision, fields, body = row
            self.assertEqual((kind, anchor, level), ("task", task.id, 2))
            self.assertEqual(revision, record_revision(self.root, task.source))
            self.assertEqual(json.loads(fields)["Status"], task.status)
            self.assertTrue(body.startswith(f"## {task.id}: "))
        for contract in self.project.contracts.values():
            self.assertIn((contract.source.file, contract.id), records)
        decision = records[("ADR/ADR-001.md", "ADR-001")]
        self.assertEqual((decision[3], decision[5]), ("decision", 1))
        self.assertEqual(records[("CODE.md", "CR-T-P1-01-01")][3], "reference")
        files = {r[0] for r in self.rows["records"]}
        self.assertNotIn("INDEX.md", files)
        self.assertEqual(files, set(chronicle_index.record_files(self.root / layout.AUTHORITY_DIR)))

    def test_relations_match_the_loaded_project(self) -> None:
        deps = [tuple(r[1:]) for r in self.rows["dependencies"]]
        self.assertEqual(deps, [(t.id, d) for t in self.project.tasks for d in t.dependencies])
        governing = {tuple(r[1:]) for r in self.rows["governing"]}
        self.assertIn(("T-P1-01", "ADR-001", "task"), governing)
        self.assertIn(("T-P1-01", "ADR-001", "affects"), governing)
        criteria = {r[2]: r for r in self.rows["criteria"]}
        self.assertEqual(criteria["AC-T-P1-01-01"][1:7],
                         ("AC-T-P1-01", "AC-T-P1-01-01", "T-P1-01", "TEST", "PASS", "ACCEPTANCE.md"))

    def test_references_and_search_index_hold_what_project_json_carried(self) -> None:
        data = compiler.as_json(self.project)
        self.assertEqual(chronicle_index.references(self.root), data["references"])
        self.assertEqual(chronicle_index.search_index(self.root), data["searchIndex"])
        ids = [r["id"] for r in data["references"]]
        self.assertIn("CR-T-P1-01-01", ids)
        self.assertIn("T-P1-02#Files:src/app/util.py", ids)

    def test_full_text_search_where_sqlite_has_it(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db)) as con:
            mode = dict(con.execute("SELECT key, value FROM meta"))["search"]
            if mode == "fts5":
                hits = [r[0] for r in con.execute(
                    "SELECT s.id FROM search_fts f JOIN search s ON s.seq = f.rowid "
                    "WHERE search_fts MATCH 'simple'")]
                self.assertIn("ADR-001", hits)
            else:
                self.assertEqual(mode, "table")

    def test_deleting_it_and_compiling_again_gives_the_same_content(self) -> None:
        before = self.content()
        self.db.unlink()
        compiled(self.root)
        self.assertEqual(self.content(), before)


class TestIncremental(IndexCase):
    """Criterion 02: only changed files are parsed again; the result equals a full rebuild."""

    def setUp(self) -> None:
        super().setUp()
        compiled(self.root)
        chronicle_index.PARSED.clear()

    def full_rebuild(self) -> dict:
        other = self.base / "rebuilt"
        shutil.copytree(self.root / ".praukron" / "chronicle", other / ".praukron" / "chronicle")
        compiled(other)
        return self.content(other)

    def test_a_direct_edit_parses_only_that_file(self) -> None:
        trace = self.root / layout.AUTHORITY_DIR / "TRACE.md"
        trace.write_text(trace.read_text(encoding="utf-8") +
                         "\n## EV-NEW: A new event\n- Type: command\n- Task: T-P1-01\n- Outcome: success\n",
                         encoding="utf-8")
        compiled(self.root)
        self.assertEqual(chronicle_index.PARSED, ["TRACE.md"])
        self.assertEqual(self.content(), self.full_rebuild())

    def test_a_structured_write_parses_only_the_files_it_changed(self) -> None:
        code, out, _ = run(self.root, "journal", "append", "--input", "-",
                           stdin=json.dumps({"title": "Indexed", "body": "One entry."}))
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(chronicle_index.PARSED), ["JOURNAL.md"])
        self.assertEqual(self.content(), self.full_rebuild())

    def test_unchanged_chronicle_parses_nothing(self) -> None:
        compiled(self.root)
        self.assertEqual(chronicle_index.PARSED, [])

    def test_removed_and_added_files_follow(self) -> None:
        adr = self.root / layout.AUTHORITY_DIR / "ADR" / "ADR-002.md"
        adr.write_text("# ADR-002: Another\n- Date: 2026-01-02\n- Status: ACCEPTED\n- Supersedes: none\n"
                       "- Affects: T-P1-01\n- Context: c.\n- Decision: d.\n", encoding="utf-8")
        compiled(self.root)
        self.assertEqual(chronicle_index.PARSED, ["ADR/ADR-002.md"])
        self.assertEqual(self.content(), self.full_rebuild())
        adr.unlink()
        shutil.rmtree(self.base / "rebuilt")
        compiled(self.root)
        self.assertNotIn("ADR/ADR-002.md", {r[0] for r in self.content()["records"]})
        self.assertEqual(self.content(), self.full_rebuild())


class TestProjectJson(IndexCase):
    """Criterion 03: project.json without references and searchIndex, naming the index."""

    def test_keys(self) -> None:
        compiled(self.root)
        project = compiler.load(self.root)
        data = compiler.as_json(project)
        written = json.loads((self.root / layout.COMPILED_DIR / "project.json").read_text(encoding="utf-8"))
        self.assertNotIn("references", written)
        self.assertNotIn("searchIndex", written)
        self.assertEqual(written["chronicleIndex"], {
            "file": f"{layout.COMPILED_DIR}/chronicle.db",
            "references": len(data["references"]), "searchIndex": len(data["searchIndex"])})
        expected = [k for k in data if k not in ("references", "searchIndex")]
        self.assertEqual([k for k in written if k != "chronicleIndex"], expected)
        for key in expected:
            self.assertEqual(written[key], json.loads(json.dumps(data[key])), key)
        self.assertEqual(list(written).index("chronicleIndex"), list(data).index("references"))


class TestRobustness(IndexCase):
    """Criterion 04: a missing, stale or corrupt index is rebuilt or bypassed, never authority."""

    def setUp(self) -> None:
        super().setUp()
        compiled(self.root)
        self.expected = compiler.as_json(compiler.load(self.root))["references"]

    def write_journal(self, title: str) -> tuple[int, str, str]:
        return run(self.root, "journal", "append", "--input", "-",
                   stdin=json.dumps({"title": title, "body": "Entry."}))

    def test_missing_index_is_rebuilt_by_a_reader(self) -> None:
        self.db.unlink()
        self.assertEqual(chronicle_index.references(self.root), self.expected)
        self.assertTrue(chronicle_index.fresh(self.root))

    def test_stale_index_is_seen_and_rebuilt(self) -> None:
        code = self.root / layout.AUTHORITY_DIR / "CODE.md"
        code.write_text(code.read_text(encoding="utf-8").replace("src/app/core.py", "src/app/renamed.py"),
                        encoding="utf-8")
        self.assertFalse(chronicle_index.fresh(self.root))
        paths = [r.get("path") for r in chronicle_index.references(self.root)]
        self.assertIn("src/app/renamed.py", paths)
        self.assertTrue(chronicle_index.fresh(self.root))

    def test_corrupt_index_never_refuses_a_write_and_is_rebuilt(self) -> None:
        self.db.write_bytes(b"not a database at all" * 100)
        code, out, err = self.write_journal("After corruption")
        self.assertEqual(code, 0, out + err)
        self.assertTrue(json.loads(out)["ok"])
        self.assertTrue(chronicle_index.fresh(self.root))
        self.assertEqual(run(self.root, "compile")[0], 0)

    def test_an_edited_index_is_not_authority(self) -> None:
        with contextlib.closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE records SET body = 'forged' WHERE id = 'T-P1-01'")
            con.execute("UPDATE refs SET data = '{}'")
            con.commit()
        self.assertFalse(chronicle_index.fresh(self.root))
        code, before, _ = run(self.root, "explain", "T-P1-01")
        self.assertEqual(code, 0)
        self.assertNotIn("forged", before)
        compiled(self.root)
        bodies = {r[2]: r[8] for r in self.content()["records"]}
        self.assertTrue(bodies["T-P1-01"].startswith("## T-P1-01: "))
        self.assertEqual(chronicle_index.references(self.root), self.expected)

    def test_without_sqlite_the_index_is_bypassed(self) -> None:
        self.db.unlink()
        with mock.patch.object(chronicle_index, "sqlite3", None):
            code, out, err = self.write_journal("Without SQLite")
            self.assertEqual(code, 0, out + err)
            self.assertEqual(chronicle_index.references(self.root), self.expected)
            self.assertEqual(len(chronicle_index.search_index(self.root)),
                             len(compiler.as_json(compiler.load(self.root))["searchIndex"]))
            self.assertIn("CODE.md", {r["file"] for r in chronicle_index.records(self.root)})
        self.assertFalse(self.db.exists())

    def test_a_failing_sqlite_is_reported_and_bypassed(self) -> None:
        def broken(*args, **kwargs):
            raise sqlite3.OperationalError("disk I/O error")

        with mock.patch.object(chronicle_index.sqlite3, "connect", broken):
            code, out, err = self.write_journal("With a failing SQLite")
            self.assertEqual(code, 0, out + err)
            self.assertIn("the chronicle index was not written", err)
            self.assertEqual(run(self.root, "compile")[0], 0)
            self.assertEqual(chronicle_index.references(self.root), self.expected)
        self.assertFalse(list(self.db.parent.glob(".chronicle.db.*")))

    def test_compile_marks_the_page_stale_when_only_indexed_content_changes(self) -> None:
        page = self.root / layout.COMPILED_DIR / "dashboard.html"
        self.assertEqual(run(self.root, "dashboard")[0], 0)
        fresh_page = page.read_text(encoding="utf-8")
        code = self.root / layout.AUTHORITY_DIR / "CODE.md"
        # A reference's recorded time is held only in the index, not in project.json.
        code.write_text(code.read_text(encoding="utf-8").replace("2026-10-01 · agent", "2026-10-02 · agent"),
                        encoding="utf-8")
        before = (self.root / layout.COMPILED_DIR / "project.json").read_bytes()
        self.assertEqual(run(self.root, "compile")[0], 0)
        self.assertEqual((self.root / layout.COMPILED_DIR / "project.json").read_bytes(), before)
        self.assertNotEqual(page.read_text(encoding="utf-8"), fresh_page)


if __name__ == "__main__":
    unittest.main()
