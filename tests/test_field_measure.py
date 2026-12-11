"""The field measurement script counts what the chronicle records and
reproduces its figures from the raw outputs alone (T-FIELD-MEASURE-01)."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("field_measure", ROOT / "scripts" / "field_measure.py")
fm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fm)

TASKS = """# Tasks

## T-ONE-01: First
- Status: DONE
- Module: M-X
- AC: AC-T-ONE-01

## T-TWO-01: Second
- Status: WITHDRAWN
- Module: M-X
- AC: AC-T-TWO-01
"""

ACCEPTANCE = """# Acceptance

## Acceptance Change Requests

### ACR-001 — AC-T-ONE-01-01
- Task: T-ONE-01
- Decision: ACCEPTED

## AC-T-ONE-01 — First

- `AC-T-ONE-01-01` — Given a, When b,
  Then c. `TEST` · `{one}`
- `AC-T-ONE-01-02` — Given d, When e, Then f. `TEST` · `PASS`

## AC-T-TWO-01 — Second

- `AC-T-TWO-01-01` — Given g, When h, Then i. `INSPECTION` · `NOT_RUN`
"""

COORDINATION = """# Coordination

## BR-01: First
- Task: T-ONE-01
- Review round: 2 (changes requested, then approved)

## BR-02: Second
- Task: T-TWO-01
"""


def chronicle(root: Path, one: str, status: str = "DONE") -> Path:
    path = root / ".praukron" / "chronicle"
    path.mkdir(parents=True, exist_ok=True)
    (path / "TASKS.md").write_text(TASKS.replace("- Status: DONE", f"- Status: {status}", 1), encoding="utf-8")
    (path / "ACCEPTANCE.md").write_text(ACCEPTANCE.format(one=one), encoding="utf-8")
    (path / "COORDINATION.md").write_text(COORDINATION, encoding="utf-8")
    return path


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


class ParsingTest(unittest.TestCase):
    def test_records_are_counted_per_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            counted = fm.drift(chronicle(Path(tmp), "PASS"), None)
        one, two = counted["tasks"]
        self.assertEqual((one["status"], one["criteria"], one["pass"], one["acrs"]), ("DONE", 2, 2, 1))
        self.assertEqual((one["briefs"], one["review_rounds"]), (1, 2))
        self.assertEqual((two["status"], two["criteria"], two["not_run"]), ("WITHDRAWN", 1, 1))
        self.assertEqual(counted["briefs_without_rounds"], 1)
        self.assertEqual(counted["unattributed"], {"criteria": 0, "acrs": 0, "briefs": 0})
        # Without history the history indicators are not observable, not zero.
        self.assertIsNone(one["failed_then_passed"])
        self.assertIsNone(one["reopened"])

    def test_raw_rows_hold_ordinals_not_task_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            counted = fm.drift(chronicle(Path(tmp), "PASS"), None)
        self.assertNotIn("T-ONE", json.dumps(counted["tasks"]))

    def test_sample_follows_a_rule(self) -> None:
        ids = [f"T-{n:03d}" for n in range(20)]
        self.assertEqual(fm.sample(ids), fm.sample(list(reversed(ids))))
        self.assertEqual(len(fm.sample(ids)), fm.SAMPLE_SIZE)

    def test_tokens_round_up(self) -> None:
        self.assertEqual([fm.tokens(n) for n in (0, 1, 4, 5)], [0, 1, 1, 2])


@unittest.skipUnless(shutil.which("git"), "git is required")
class HistoryTest(unittest.TestCase):
    def test_failure_before_pass_and_reopening_come_from_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            git(root, "init", "-q", "-b", "main")
            path = chronicle(root, "FAIL", status="WIP")
            git(root, "add", "-A")
            git(root, "commit", "-qm", "fail")
            chronicle(root, "PASS", status="DONE")
            git(root, "commit", "-qam", "pass")
            chronicle(root, "PASS", status="WIP")
            git(root, "commit", "-qam", "reopen")
            counted = fm.drift(path, fm.history(root))
        one = counted["tasks"][0]
        self.assertEqual(one["failed_then_passed"], 1)
        self.assertTrue(one["reopened"])
        self.assertEqual(counted["history"]["commits"], 3)


class ReportTest(unittest.TestCase):
    def raw(self) -> dict:
        with tempfile.TemporaryDirectory() as tmp:
            counted = fm.drift(chronicle(Path(tmp), "PASS"), None)
        run = {"bytes": 4000, "seconds": [0.2, 0.3, 0.25], "stable": True, "exit": 0}
        return {"schema": fm.SCHEMA, "label": "Z", "date": "2026-12-12", "original_version": "4.6.0",
                "runtime_version": "4.7.0", "copy": "rsync", "token_rule": fm.TOKEN_RULE, "runs": 3,
                "chronicle": {"files": 3, "bytes": 400000},
                "code": {"files": 10, "bytes": 800000, "binary": {"files": 1, "bytes": 9}},
                "orientation": {"index": dict(run, forced=False), "context": run,
                                "context_task": [dict(run, task=0)], "retrieve_task": [dict(run, task=0)]},
                "drift": counted}

    def test_figures_are_reproduced_from_raw_alone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw"
            raw.mkdir()
            (raw / "Z.json").write_text(json.dumps(self.raw()))
            self.assertEqual(fm.main(["report", "--raw", str(raw)]), 0)
            self.assertEqual(fm.main(["report", "--raw", str(raw), "--check"]), 0)
            figures = json.loads((Path(tmp) / "figures.json").read_text())
            (raw / "Z.json").write_text(json.dumps(dict(self.raw(), chronicle={"files": 3, "bytes": 1})))
            self.assertEqual(fm.main(["report", "--raw", str(raw), "--check"]), 1)
        repo = figures["repositories"][0]
        self.assertEqual(repo["orientation"]["start_tokens"], 3000)
        self.assertEqual(repo["orientation"]["start_share_of_chronicle"], 0.03)
        self.assertEqual(repo["drift"]["acrs"]["count"], 1)
        self.assertEqual(repo["drift"]["withdrawn"], {"count": 1, "rate": 0.5})
        self.assertEqual(repo["drift"]["review_rounds"]["count"], 2)
        self.assertIsNone(repo["drift"]["failed_then_passed"])


if __name__ == "__main__":
    unittest.main()
