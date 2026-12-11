"""context, retrieve and explain take their records from the chronicle index (T-CHRONICLE-INDEX-02).

The index stores the project compile parsed, with a fingerprint of the files it
was parsed from. A reader whose files still match decodes it; any other reader
parses the Markdown. Both must answer byte for byte the same.
"""

from __future__ import annotations

import contextlib
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

from praukron import chronicle_index, cli, compile as compiler, layout  # noqa: E402

import synth_chronicle  # noqa: E402
from clock import fixed_today  # noqa: E402
from parity_chronicle import DAY  # noqa: E402

QUESTIONS = (
    ("context",),
    ("context", "T-P2-01"),
    ("context", "T-P2-02", "--text"),
    ("retrieve", "why is T-P3-02 blocked?"),
    ("retrieve", "--json", "what is the simple thing?"),
    ("retrieve", "ADR-001"),
    ("explain", "T-P3-01"),
    ("explain", "--json", "T-P1-02"),
)


def ask(root: Path, *argv: str) -> str:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["-C", str(root), *argv])
    return f"{code}\n{out.getvalue()}{err.getvalue()}"


def answers(root: Path) -> tuple[list[str], list[str]]:
    """Every question's answer, and how each found its project."""
    del chronicle_index.ANSWERED[:]
    found = [ask(root, *argv) for argv in QUESTIONS]
    return found, list(chronicle_index.ANSWERED)


def markdown(root: Path) -> list[str]:
    """The answers when the index is never consulted: the Markdown path."""
    with mock.patch.object(chronicle_index, "project", lambda root: None):
        return [ask(root, *argv) for argv in QUESTIONS]


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        clock = fixed_today(DAY)
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        ripgrep = mock.patch("praukron.search.ripgrep", lambda: None)
        ripgrep.start()
        self.addCleanup(ripgrep.stop)
        # Resolved as the command line resolves it: the fingerprint names the place.
        self.root = synth_chronicle.build(Path(self.scratch.name).resolve() / "chronicle", phases_count=3,
                                          tasks_per_phase=3, pnone_tasks=2)
        self.db = chronicle_index.path(self.root)
        ask(self.root, "compile")

    def assert_markdown(self, reason: str) -> None:
        expected = markdown(self.root)
        found, how = answers(self.root)
        self.assertEqual(found, expected)
        self.assertEqual(how, [f"markdown: {reason}"] * len(QUESTIONS))

    def test_answers_come_from_the_index_and_match_the_markdown_path(self):
        found, how = answers(self.root)
        self.assertEqual(how, ["index"] * len(QUESTIONS))
        self.assertEqual(found, markdown(self.root))

    def test_the_stored_project_is_the_parsed_one(self):
        parsed = compiler.load(self.root)
        stored = chronicle_index.project(self.root)
        self.assertIsNotNone(stored)
        self.assertEqual(stored, parsed)
        self.assertEqual(stored.journal_validation, parsed.journal_validation)
        self.assertEqual(stored.record_bytes, parsed.record_bytes)
        self.assertEqual(stored.fingerprint, parsed.fingerprint)

    def test_a_missing_index_is_answered_from_the_markdown(self):
        self.db.unlink()
        self.assert_markdown("no index")
        self.assertFalse(self.db.exists(), "a reader never rebuilds the index")

    def test_a_changed_record_file_makes_the_index_stale(self):
        tasks = self.root / layout.AUTHORITY_DIR / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("Việc", "Công việc", 1), encoding="utf-8")
        self.assert_markdown("stale index")
        self.assertIn('"C\\u00f4ng vi', "".join(markdown(self.root)))

    def test_a_new_or_removed_file_makes_the_index_stale(self):
        decision = self.root / layout.AUTHORITY_DIR / "ADR" / "ADR-001.md"
        moved = decision.read_bytes()
        decision.unlink()
        self.assert_markdown("stale index")
        decision.write_bytes(moved)
        found, how = answers(self.root)
        self.assertEqual(how, ["index"] * len(QUESTIONS), "the same files again match the stored project")
        (self.root / layout.AUTHORITY_DIR / "archive").mkdir(exist_ok=True)
        (self.root / layout.AUTHORITY_DIR / "archive" / "JOURNAL.order.json").write_text("{}", encoding="utf-8")
        self.assert_markdown("stale index")

    def test_the_generated_index_md_does_not_make_it_stale(self):
        index_md = self.root / layout.AUTHORITY_DIR / "INDEX.md"
        index_md.write_text(index_md.read_text(encoding="utf-8") + "\nchanged\n", encoding="utf-8")
        self.assertEqual(answers(self.root)[1], ["index"] * len(QUESTIONS))

    def test_other_parsing_code_makes_it_stale(self):
        with mock.patch.object(chronicle_index, "_CODE", ["another version of the parsers"]):
            self.assert_markdown("stale index")

    def test_a_project_somewhere_else_is_parsed_again(self):
        moved = Path(self.scratch.name).resolve() / "moved"
        self.root.rename(moved)
        self.root = moved
        self.assert_markdown("stale index")

    def test_a_file_that_is_not_sqlite_is_answered_from_the_markdown(self):
        self.db.write_bytes(b"not a database at all" * 100)
        self.assert_markdown("unreadable index")

    def test_an_index_from_an_older_schema_is_answered_from_the_markdown(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("UPDATE meta SET value = '1' WHERE key = 'schema'")
            con.commit()
        self.assert_markdown("no stored project")

    def test_a_changed_stored_project_is_answered_from_the_markdown(self):
        with closing(sqlite3.connect(self.db)) as con:
            data = con.execute("SELECT data FROM project").fetchone()[0]
            con.execute("UPDATE project SET data = ?", (data[:-7] + b"changed",))
            con.commit()
        self.assert_markdown("corrupt index")

    def test_a_stored_project_that_does_not_decode_is_answered_from_the_markdown(self):
        import hashlib
        import zlib

        for data in (b"not compressed", zlib.compress(b"{\"project\": [1, 2]}"), zlib.compress(b"[")):
            with self.subTest(data=data[:12]), closing(sqlite3.connect(self.db)) as con:
                con.execute("UPDATE project SET data = ?, sha256 = ?", (data, hashlib.sha256(data).hexdigest()))
                con.commit()
                self.assert_markdown("corrupt index")

    def test_an_index_without_a_stored_project_is_answered_from_the_markdown(self):
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("DELETE FROM project")
            con.commit()
        self.assert_markdown("no stored project")

    def test_without_sqlite_the_markdown_is_parsed(self):
        expected = markdown(self.root)
        with mock.patch.object(chronicle_index, "sqlite3", None):
            found, how = answers(self.root)
        self.assertEqual(found, expected)
        self.assertEqual(how, ["markdown: no index"] * len(QUESTIONS))

    def test_a_write_and_a_compile_store_the_project_again(self):
        payload = '{"title": "Stored again", "body": "After a write."}'
        with mock.patch("sys.stdin", io.StringIO(payload)):
            ask(self.root, "journal", "append", "--input", "-")
        found, how = answers(self.root)
        self.assertEqual(how, ["index"] * len(QUESTIONS))
        self.assertEqual(found, markdown(self.root))

    def test_a_file_changed_while_it_was_parsed_is_not_stored(self):
        project = compiler.load(self.root)
        handoff = self.root / layout.AUTHORITY_DIR / "HANDOFF.md"
        handoff.write_text(handoff.read_text(encoding="utf-8") + "\nLater.\n", encoding="utf-8")
        compiler.write(self.root, project)
        self.assert_markdown("no stored project")

    def test_a_captured_view_is_never_stored(self):
        from praukron.snapshot import Snapshot

        view = Snapshot.capture(self.root / layout.AUTHORITY_DIR)
        project = compiler.load(self.root, authority=view.path())
        self.assertIsNone(project.fingerprint)
        with contextlib.redirect_stdout(io.StringIO()):
            compiler.write(self.root, project)
        self.assert_markdown("no stored project")

    def test_word_questions_rank_the_same_on_both_paths(self):
        # Questions whose words match several records, so their order is the
        # ranking itself: the index path must not rank in any other way.
        # With FTS5 in the platform's SQLite and without it, the same.
        questions = [("retrieve", "--json", q) for q in (
            "a site that is built stands", "kiểm tra việc site built", "decision simple thing site")]
        with mock.patch.object(chronicle_index, "project", lambda root: None):
            expected = [ask(self.root, *argv) for argv in questions]
        self.assertTrue(any(answer.count('"words: ') > 1 for answer in expected),
                        "at least one question ranks several records matched in words")
        self.assertIn('"authority": "ACCEPTANCE.md#AC-T-', "".join(expected), "records carry their sources")
        for fts in (True, False):
            with self.subTest(fts5=fts):
                self.db.unlink()
                with mock.patch.object(chronicle_index, "_fts_available", lambda con, fts=fts: fts):
                    ask(self.root, "compile")
                with closing(sqlite3.connect(self.db)) as con:
                    search = con.execute("SELECT value FROM meta WHERE key = 'search'").fetchone()[0]
                self.assertEqual(search, "fts5" if fts else "table")
                del chronicle_index.ANSWERED[:]
                found = [ask(self.root, *argv) for argv in questions]
                self.assertEqual(chronicle_index.ANSWERED, ["index"] * len(questions))
                self.assertEqual(found, expected)


class CodecTests(unittest.TestCase):
    def test_a_value_that_cannot_be_stored_is_refused_not_stored_wrongly(self):
        with self.assertRaises(ValueError):
            chronicle_index._encode({1: "a key that is not text"})
        with self.assertRaises(ValueError):
            chronicle_index._encode(object())

    def test_a_project_that_does_not_decode_to_itself_is_not_stored(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = synth_chronicle.build(Path(scratch) / "c", phases_count=2, tasks_per_phase=2, pnone_tasks=1)
            project = compiler.load(root)
            # A tuple in a journal entry would come back as a list.
            project.journal[0]["tuple"] = ("a", "b")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                compiler.write(root, project)
            self.assertIn("was not stored", err.getvalue())
            self.assertIsNone(chronicle_index.project(root))
            self.assertEqual(chronicle_index.ANSWERED[-1], "markdown: no stored project")


if __name__ == "__main__":
    unittest.main()
