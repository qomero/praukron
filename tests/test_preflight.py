"""The read-only check before an agent starts (AC-T-PREFLIGHT-01)."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, layout  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

BRIEFS = """# Coordination

## CV-01: Worker rules
- Status: ACTIVE
- Roles: builder

Run the whole suite.

## BR-01: Build on it
- Task: T-TWO
- Status: ACTIVE
- Conventions: CV-01

Keep it small.

## BR-02: Finished earlier
- Task: T-TWO
- Status: CLOSED
- Conventions: CV-01

Done.

## BR-03: Another task
- Task: T-THREE
- Status: ACTIVE
- Conventions: CV-01

Later.
"""


def _git(root: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    return subprocess.run(["git", *args], cwd=root, env=env, check=True, capture_output=True, text=True).stdout


class PreflightCase(FixtureCase):
    def run_cli(self, *args: str, root: Path | None = None) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["-C", str(root or self.root), "preflight", *args])
        return code, out.getvalue(), err.getvalue()

    def reasons(self, *args: str) -> tuple[int, list[dict], dict]:
        code, out, _ = self.run_cli(*args, "--json")
        self.assertEqual(len(out.splitlines()), 1, out)
        report = json.loads(out)
        return code, report["reasons"], report

    def commit(self, message: str = "chronicle") -> None:
        if not (self.root / ".git").is_dir():
            _git(self.root, "init", "-q")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", message)

    def write_briefs(self) -> None:
        (self.root / layout.AUTHORITY_DIR / "COORDINATION.md").write_text(BRIEFS, encoding="utf-8")


class TestTaskAndContractExist(PreflightCase):
    """AC-T-PREFLIGHT-01-01."""

    def test_missing_task_in_the_working_chronicle(self) -> None:
        code, reasons, _ = self.reasons("T-NOPE")
        self.assertEqual(code, 1)
        self.assertEqual([(r["code"], r.get("where")) for r in reasons], [("unknown-task", "working")])
        self.assertIn("working chronicle", reasons[0]["message"])

    def test_missing_contract_in_the_working_chronicle(self) -> None:
        self.rewrite("ACCEPTANCE.md", "## AC-T-TWO — Build on it", "## AC-T-TWOX — Build on it")
        code, reasons, _ = self.reasons("T-TWO")
        self.assertEqual(code, 1)
        self.assertEqual([(r["code"], r.get("where")) for r in reasons], [("no-contract", "working")])

    def test_task_missing_at_the_base_revision(self) -> None:
        # The case of the issue: a commit that names a task which is not in it.
        self.rewrite("TASKS.md", "## T-THREE: Finish later", "## T-THREEX: Finish later")
        self.commit()
        self.rewrite("TASKS.md", "## T-THREEX: Finish later", "## T-THREE: Finish later")
        code, reasons, _ = self.reasons("T-THREE", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertIn(("unknown-task", "HEAD"), [(r["code"], r.get("where")) for r in reasons])
        self.assertNotIn(("unknown-task", "working"), [(r["code"], r.get("where")) for r in reasons])
        self.assertIn("at HEAD", next(r for r in reasons if r["code"] == "unknown-task")["message"])

    def test_contract_missing_at_the_base_revision(self) -> None:
        self.rewrite("ACCEPTANCE.md", "## AC-T-TWO — Build on it", "## AC-T-TWOX — Build on it")
        self.commit()
        self.rewrite("ACCEPTANCE.md", "## AC-T-TWOX — Build on it", "## AC-T-TWO — Build on it")
        code, reasons, _ = self.reasons("T-TWO", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertEqual([(r["code"], r.get("where")) for r in reasons], [("no-contract", "HEAD")])

    def test_untracked_chronicle_is_a_note_not_a_refusal(self) -> None:
        (self.root / ".gitignore").write_text(".praukron/\n", encoding="utf-8")
        self.commit()
        code, out, _ = self.run_cli("T-TWO", "--base", "HEAD")
        self.assertEqual(code, 0, out)
        self.assertIn("not tracked at HEAD", out)
        code, reasons, report = self.reasons("T-NOPE", "--base", "HEAD")
        self.assertEqual([(r["code"], r.get("where")) for r in reasons], [("unknown-task", "working")])
        self.assertEqual(len(report["notes"]), 1)

    def test_unknown_revision_and_no_work_tree_are_errors(self) -> None:
        code, out, err = self.run_cli("T-TWO", "--base", "HEAD")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("not-a-work-tree", err)
        self.assertNotIn("Traceback", err)
        self.commit()
        code, out, err = self.run_cli("T-TWO", "--base", "no-such-revision", "--json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["error"]["code"], "unknown-revision")
        self.assertIn("unknown revision: no-such-revision", err)

    def test_base_reads_git_without_checking_out(self) -> None:
        self.commit()
        first = _git(self.root, "rev-parse", "HEAD").strip()
        self.rewrite("TASKS.md", "## T-THREE: Finish later", "## T-THREEX: Finish later")
        self.commit("rename")
        self.rewrite("TASKS.md", "## T-THREEX: Finish later", "## T-THREE: Finish later")
        code, reasons, _ = self.reasons("T-THREE", "--role", "reviewer", "--base", first)
        self.assertEqual((code, reasons), (0, []))
        self.assertEqual(_git(self.root, "rev-parse", "HEAD").strip() != first, True)


class TestStateFitsRole(PreflightCase):
    """AC-T-PREFLIGHT-01-02."""

    def test_builder_refused_on_done_task(self) -> None:
        code, reasons, _ = self.reasons("T-ONE")
        self.assertEqual(code, 1)
        self.assertEqual([(r["code"], r["state"]) for r in reasons], [("task-done", "DONE")])

    def test_builder_and_reviewer_refused_on_withdrawn_task(self) -> None:
        self.rewrite("TASKS.md", "- Status: TODO\n- Module: M-FOUNDATION\n- Validation: UNTESTED\n- Dependencies: T-ONE",
                     "- Status: WITHDRAWN\n- Module: M-FOUNDATION\n- Validation: UNTESTED\n- Dependencies: T-ONE")
        for role in ("builder", "reviewer"):
            code, reasons, _ = self.reasons("T-TWO", "--role", role)
            self.assertEqual(code, 1)
            self.assertEqual([r["code"] for r in reasons], ["task-withdrawn"], role)
            self.assertIn("WITHDRAWN", reasons[0]["message"])

    def test_builder_refused_on_unfinished_dependency(self) -> None:
        code, reasons, _ = self.reasons("T-THREE")
        self.assertEqual(code, 1)
        self.assertEqual([(r["code"], r["dependency"], r["state"]) for r in reasons],
                         [("dependency-not-done", "T-TWO", "TODO")])
        self.assertIn("T-TWO, which is TODO", reasons[0]["message"])

    def test_unclaimed_todo_task_and_reviewer_on_done_task_pass(self) -> None:
        self.assertEqual(self.reasons("T-TWO")[:2], (0, []))
        self.assertEqual(self.reasons("T-ONE", "--role", "reviewer")[:2], (0, []))
        self.assertEqual(self.reasons("T-THREE", "--role", "reviewer")[:2], (0, []))


class TestBrief(PreflightCase):
    """AC-T-PREFLIGHT-01-03."""

    def test_without_the_flag_a_missing_brief_is_not_a_refusal(self) -> None:
        self.assertEqual(self.reasons("T-TWO")[:2], (0, []))

    def test_flag_requires_an_open_brief_naming_the_task(self) -> None:
        code, reasons, _ = self.reasons("T-TWO", "--brief")
        self.assertEqual((code, [r["code"] for r in reasons]), (1, ["no-brief"]))
        self.write_briefs()
        self.assertEqual(self.reasons("T-TWO", "--brief")[:2], (0, []))
        self.assertEqual(self.reasons("T-TWO", "--brief", "BR-01")[:2], (0, []))

    def test_named_brief_must_exist_be_open_and_name_the_task(self) -> None:
        self.write_briefs()
        cases = {"BR-09": ["unknown-brief"], "BR-02": ["brief-closed"], "BR-03": ["brief-other-task"]}
        for brief, expected in cases.items():
            code, reasons, _ = self.reasons("T-TWO", "--brief", brief)
            self.assertEqual((code, [r["code"] for r in reasons]), (1, expected), brief)
        _, reasons, _ = self.reasons("T-TWO", "--brief", "BR-03")
        self.assertIn("names T-THREE", reasons[0]["message"])

    def test_only_closed_briefs_do_not_satisfy_the_flag(self) -> None:
        self.write_briefs()
        text = (self.root / layout.AUTHORITY_DIR / "COORDINATION.md").read_text(encoding="utf-8")
        (self.root / layout.AUTHORITY_DIR / "COORDINATION.md").write_text(
            text.replace("- Task: T-TWO\n- Status: ACTIVE", "- Task: T-TWO\n- Status: CLOSED"), encoding="utf-8")
        self.assertEqual([r["code"] for r in self.reasons("T-TWO", "--brief")[1]], ["no-brief"])


class TestCriteriaMatch(PreflightCase):
    """AC-T-PREFLIGHT-01-04."""

    def test_reworded_criterion_is_named_with_both_sides(self) -> None:
        self.commit()
        self.rewrite("ACCEPTANCE.md", "Then they stand.", "Then they stand tall.")
        code, reasons, _ = self.reasons("T-TWO", "--base", "HEAD")
        self.assertEqual(code, 1)
        self.assertEqual(len(reasons), 1)
        reason = reasons[0]
        self.assertEqual((reason["code"], reason["criterion"]), ("criterion-differs", "AC-T-TWO-01"))
        self.assertEqual(reason["base"]["text"], "Given a foundation, When walls go up, Then they stand.")
        self.assertEqual(reason["working"]["text"], "Given a foundation, When walls go up, Then they stand tall.")
        code, out, _ = self.run_cli("T-TWO", "--base", "HEAD")
        self.assertIn("HEAD: Given a foundation, When walls go up, Then they stand. `TEST`", out)
        self.assertIn("working: Given a foundation, When walls go up, Then they stand tall. `TEST`", out)

    def test_class_change_and_added_criterion_are_named(self) -> None:
        self.commit()
        self.rewrite("ACCEPTANCE.md", "Then they stand.\n  `TEST`", "Then they stand.\n  `RUNTIME`")
        self.rewrite("ACCEPTANCE.md", "## AC-T-THREE", "- `AC-T-TWO-02` — Given walls, When it rains, Then they stay dry.\n"
                     "  `TEST` · `NOT_RUN`\n\n## AC-T-THREE")
        _, reasons, _ = self.reasons("T-TWO", "--base", "HEAD")
        found = {r["criterion"]: r for r in reasons}
        self.assertEqual(set(found), {"AC-T-TWO-01", "AC-T-TWO-02"})
        self.assertEqual((found["AC-T-TWO-01"]["base"]["class"], found["AC-T-TWO-01"]["working"]["class"]),
                         ("TEST", "RUNTIME"))
        self.assertIsNone(found["AC-T-TWO-02"]["base"])

    def test_state_and_evidence_may_differ(self) -> None:
        self.commit()
        self.rewrite("ACCEPTANCE.md", "Then they stand.\n  `TEST` · `NOT_RUN`",
                     "Then they stand.\n  `TEST` · `PASS`\n  - Evidence: They stood.")
        self.assertEqual(self.reasons("T-TWO", "--base", "HEAD")[:2], (0, []))


class TestReadOnlyAndComplete(PreflightCase):
    """AC-T-PREFLIGHT-01-05."""

    def checksums(self) -> dict[str, str]:
        return {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(self.root.rglob("*")) if path.is_file()}

    def test_passing_and_refusing_runs_change_no_file(self) -> None:
        self.write_briefs()
        self.commit()
        self.rewrite("ACCEPTANCE.md", "Then they stand.", "Then they stand tall.")
        before = self.checksums()
        self.assertIn(".git/index", before)
        runs = [("T-TWO", "--role", "reviewer"), ("T-TWO", "--brief", "BR-01"),
                ("T-THREE", "--base", "HEAD", "--brief", "BR-01"), ("T-NOPE", "--base", "HEAD", "--json"),
                ("T-TWO", "--base", "HEAD", "--json")]
        codes = [self.run_cli(*args)[0] for args in runs]
        self.assertEqual(codes, [0, 0, 1, 1, 1])
        self.assertEqual(self.checksums(), before)
        self.assertFalse((self.root / layout.AUTHORITY_DIR / "INDEX.md").exists())

    def test_every_reason_in_one_run_and_json_matches_plain(self) -> None:
        self.write_briefs()
        self.commit()
        self.rewrite("ACCEPTANCE.md", "Then it keeps rain out.", "Then it keeps all rain out.")
        args = ("T-THREE", "--base", "HEAD", "--brief", "BR-01")
        code, reasons, report = self.reasons(*args)
        self.assertEqual(code, 1)
        self.assertEqual([r["code"] for r in reasons], ["dependency-not-done", "brief-other-task", "criterion-differs"])
        self.assertEqual({k: report[k] for k in ("ok", "task", "role", "base")},
                         {"ok": False, "task": "T-THREE", "role": "builder", "base": "HEAD"})
        plain_code, out, _ = self.run_cli(*args)
        self.assertEqual(plain_code, code)
        self.assertEqual(re.findall(r"^  ([a-z-]+): ", out, re.M), [r["code"] for r in reasons])
        for reason in reasons:
            self.assertIn(reason["message"], out)

    def test_exit_zero_only_without_reasons(self) -> None:
        code, out, _ = self.run_cli("T-TWO")
        self.assertEqual(code, 0)
        self.assertIn(": ok", out)
        self.assertEqual(json.loads(self.run_cli("T-TWO", "--json")[1])["ok"], True)


class TestDocuments(unittest.TestCase):
    """AC-T-PREFLIGHT-01-06."""

    def read(self, name: str) -> str:
        return " ".join((ROOT / name).read_text(encoding="utf-8").split())

    def test_coordinator_workflow_runs_it_before_starting_an_agent(self) -> None:
        text = self.read(".praukron/commands/pkr-coordinate.md")
        self.assertIn("preflight", text)
        self.assertRegex(text, r"preflight[^.]*before starting an agent")

    def test_spec_and_guide_describe_it_and_its_limit(self) -> None:
        for name in ("docs/SPEC.md", "docs/GUIDE.md"):
            text = self.read(name)
            self.assertIn("praukron preflight <task>", text, name)
            self.assertIn("does not detect a live session in a worktree", text, name)
            for code in ("unknown-task", "no-contract", "task-done", "dependency-not-done",
                         "brief-other-task", "criterion-differs"):
                self.assertIn(code, text, f"{name}: {code}")

    def test_readme_command_table_lists_it(self) -> None:
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertRegex(text, r"\n\| `[^`]*preflight[^`]*` \|")


if __name__ == "__main__":
    unittest.main()
