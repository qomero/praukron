"""Writes and answers are unchanged by the chronicle index (T-CHRONICLE-INDEX-01).

The baseline was recorded on the code before the index existed. A difference
here means a write command, or how context, retrieve or explain choose and
print records, changed. Since T-CHRONICLE-INDEX-02 those three take their
parsed records from the index, so the same baseline also holds the index path
to the Markdown path's answers.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import parity_chronicle  # noqa: E402
from praukron import chronicle_index  # noqa: E402


class ParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(parity_chronicle.BASELINE.read_text(encoding="utf-8"))
        del chronicle_index.ANSWERED[:]
        cls.results = parity_chronicle.run()
        cls.answered = list(chronicle_index.ANSWERED)

    def test_compile_leaves_the_same_chronicle(self):
        self.assertEqual(self.baseline["compile"], self.results["compile"])

    def test_every_write_gives_the_same_reply_and_chronicle_bytes(self):
        self.assertEqual(len(self.baseline["writes"]), len(self.results["writes"]))
        for before, after in zip(self.baseline["writes"], self.results["writes"]):
            with self.subTest(write=before["name"]):
                self.assertEqual(before, after)

    def test_every_answer_is_byte_identical(self):
        self.assertEqual(len(self.baseline["questions"]), len(self.results["questions"]))
        for before, after in zip(self.baseline["questions"], self.results["questions"]):
            with self.subTest(question=" ".join(before["argv"])):
                self.assertEqual(before, after)

    def test_context_retrieve_and_explain_answered_from_the_index(self):
        asked = [q for q in parity_chronicle.QUESTIONS if q[0] in ("context", "retrieve", "explain")]
        self.assertEqual(self.answered, ["index"] * len(asked))

    def test_the_dashboard_page_renders_the_same(self):
        self.assertEqual(self.baseline["dashboard"], self.results["dashboard"])


class LineEndingTests(unittest.TestCase):
    """The comparison sets aside one thing: the line ending a system gives the
    text files compile generates. An authored file is compared byte for byte."""

    def digests(self, linesep: str, index: bytes, tasks: bytes) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as scratch:
            authority = Path(scratch) / ".praukron" / "chronicle"
            authority.mkdir(parents=True)
            (authority / "INDEX.md").write_bytes(index)
            (authority / "TASKS.md").write_bytes(tasks)
            with mock.patch.object(parity_chronicle.os, "linesep", linesep):
                return parity_chronicle._chronicle(Path(scratch))

    def test_a_generated_file_is_the_same_with_either_line_ending(self):
        unix = self.digests("\n", b"# Index\n\nNow.\n", b"## T-1: One\n")
        windows = self.digests("\r\n", b"# Index\r\n\r\nNow.\r\n", b"## T-1: One\n")
        self.assertEqual(unix, windows)

    def test_a_changed_generated_file_is_still_a_difference(self):
        unix = self.digests("\n", b"# Index\n\nNow.\n", b"## T-1: One\n")
        windows = self.digests("\r\n", b"# Index\r\n\r\nThen.\r\n", b"## T-1: One\n")
        self.assertNotEqual(unix["INDEX.md"], windows["INDEX.md"])

    def test_an_authored_file_is_compared_byte_for_byte(self):
        for linesep in ("\n", "\r\n"):
            with self.subTest(linesep=linesep):
                written = self.digests(linesep, b"# Index\n", b"## T-1: One\n")
                changed = self.digests(linesep, b"# Index\n", b"## T-1: One\r\n")
                self.assertNotEqual(written["TASKS.md"], changed["TASKS.md"])


if __name__ == "__main__":
    unittest.main()
