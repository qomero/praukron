"""Writes and answers are unchanged by the chronicle index (T-CHRONICLE-INDEX-01).

The baseline was recorded on the code before the index existed. A difference
here means a write command, or how context, retrieve or explain choose and
print records, changed.
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import parity_chronicle  # noqa: E402


class ParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = json.loads(parity_chronicle.BASELINE.read_text(encoding="utf-8"))
        cls.results = parity_chronicle.run()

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

    def test_the_dashboard_page_renders_the_same(self):
        self.assertEqual(self.baseline["dashboard"], self.results["dashboard"])


if __name__ == "__main__":
    unittest.main()
