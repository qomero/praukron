"""Packets and command JSON keep non-ASCII text as written (T-PACKET-UTF8-01)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, respond  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402

TITLE = "Duyệt nền móng"
RESPONSE = "Đồng ý, duyệt bản này — tiếp tục"
JOURNAL_TITLE = "Đã kiểm thử"
JOURNAL_BODY = "Mọi bài kiểm thử đều qua."
WORDS = (TITLE, RESPONSE, JOURNAL_TITLE, JOURNAL_BODY)
ENTRY = Path(cli.__file__).resolve().parents[2] / ".praukron" / "praukron"


class VietnameseCase(FixtureCase):
    """A chronicle with Vietnamese text in a task title, a response and a journal entry."""

    def setUp(self) -> None:
        super().setUp()
        self.rewrite("TASKS.md", "T-ONE: Lay the foundation", f"T-ONE: {TITLE}")
        with mock.patch.object(respond, "identity", return_value="owner"):
            code, _ = self.run_cli("respond", "T-ONE", "GUIDE", stdin=RESPONSE)
        self.assertEqual(code, 0)
        code, reply = self.run_cli("journal", "append", "--input", "-",
                                   stdin=json.dumps({"title": JOURNAL_TITLE, "body": JOURNAL_BODY}))
        self.assertEqual(code, 0, reply)
        self.journal_reply = reply

    def run_cli(self, *args: str, stdin: str = "") -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(stdin)):
            code = cli.main(["-C", str(self.root), *args])
        return code, out.getvalue()

    def assertAsWritten(self, output: str, *texts: str) -> object:
        self.assertNotIn("\\u", output)
        for text in texts:
            self.assertIn(text, output)
        value = json.loads(output)
        # The same values an escaped print would parse to.
        self.assertEqual(value, json.loads(json.dumps(value, ensure_ascii=True)))
        return value


class TestPacketsPrintTextAsWritten(VietnameseCase):
    """AC-T-PACKET-UTF8-01-01."""

    def test_context_packet(self) -> None:
        for args in (("context", "T-ONE"), ("context", "T-ONE", "--pretty")):
            with self.subTest(args=args):
                code, output = self.run_cli(*args)
                self.assertEqual(code, 0)
                packet = self.assertAsWritten(output, TITLE, RESPONSE)
                self.assertEqual(packet["task"]["title"], TITLE)
                self.assertEqual([r["text"] for r in packet["responses"]], [RESPONSE])

    def test_context_orientation(self) -> None:
        code, output = self.run_cli("context")
        self.assertEqual(code, 0)
        self.assertNotIn("\\u", output)
        json.loads(output)

    def test_retrieve_json(self) -> None:
        for query in (("T-ONE",), ("show", "the", "journal")):
            with self.subTest(query=query):
                code, output = self.run_cli("retrieve", *query, "--json")
                self.assertEqual(code, 0)
                self.assertAsWritten(output)
        _, output = self.run_cli("retrieve", "T-ONE", "--json")
        self.assertIn(TITLE, output)

    def test_explain_json(self) -> None:
        code, output = self.run_cli("explain", "T-ONE", "--json")
        self.assertEqual(code, 0)
        detail = self.assertAsWritten(output, TITLE)
        self.assertEqual(detail["title"], TITLE)

    def test_structured_write_replies(self) -> None:
        reply = self.assertAsWritten(self.journal_reply, JOURNAL_TITLE)
        self.assertEqual(reply["recordId"].split(" — ", 1)[1], JOURNAL_TITLE)
        # A refusal carries the text it refused, as written.
        code, output = self.run_cli("journal", "append", "--input", "-",
                                    stdin=json.dumps({"title": JOURNAL_TITLE, "body": JOURNAL_BODY}))
        self.assertEqual(code, 1)
        self.assertAsWritten(output)
        code, output = self.run_cli("task", "add", "--dry-run", "--input", "-", stdin=json.dumps({
            "id": "T-VN", "title": "Xuất tệp", "module": "M-FOUNDATION", "domain": "execution",
            "dependencies": [], "contract": {"id": "AC-T-VN", "title": "Xuất", "criteria": [
                {"text": "Given dữ liệu, When xuất, Then có tệp.", "class": "TEST"}]}}))
        self.assertEqual(code, 0, output)
        self.assertAsWritten(output)
        code, output = self.run_cli("journal", "append", "--schema")
        self.assertEqual(code, 0)
        self.assertAsWritten(output)


class TestWindowsOutput(VietnameseCase):
    """AC-T-PACKET-UTF8-01-03: a cp1252 console or pipe still receives UTF-8."""

    def test_in_process_cp1252_pipe(self) -> None:
        for args in (("context", "T-ONE"), ("explain", "T-ONE", "--json"), ("retrieve", "T-ONE", "--json")):
            with self.subTest(args=args):
                raw = io.BytesIO()
                pipe = io.TextIOWrapper(raw, encoding="cp1252")
                with mock.patch.object(sys, "stdout", pipe):
                    code = cli.main(["-C", str(self.root), *args])
                    pipe.flush()
                self.assertEqual(code, 0)
                output = raw.getvalue().decode("utf-8")
                self.assertIn(TITLE, output)
                json.loads(output)

    def test_process_under_a_cp1252_encoding(self) -> None:
        # What a Windows pipe or legacy console gives a process: a cp1252 stdout.
        env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
        result = subprocess.run([sys.executable, str(ENTRY), "-C", str(self.root), "context", "T-ONE"],
                                capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        packet = json.loads(result.stdout.decode("utf-8"))
        self.assertEqual(packet["task"]["title"], TITLE)
        self.assertEqual([r["text"] for r in packet["responses"]], [RESPONSE])

    @unittest.skipUnless(os.name == "nt", "a Windows console code page exists only on Windows")
    def test_windows_ansi_code_page(self) -> None:
        # No PYTHONIOENCODING: the pipe takes the machine's ANSI code page.
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8")}
        result = subprocess.run([sys.executable, str(ENTRY), "-C", str(self.root), "explain", "T-ONE", "--json"],
                                capture_output=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
        self.assertIn(TITLE.encode("utf-8"), result.stdout)
        self.assertEqual(json.loads(result.stdout.decode("utf-8"))["title"], TITLE)


if __name__ == "__main__":
    unittest.main(verbosity=2)
