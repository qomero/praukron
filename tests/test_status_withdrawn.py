"""A status for work withdrawn or superseded on purpose (AC-T-STATUS-WITHDRAWN-01)."""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import (  # noqa: E402
    analytics, cli, compile as compiler, dashboard, index, layout, mermaid, mutate, validate, views,
)
from test_praukron import FixtureCase  # noqa: E402

WITHDRAW_TWO = ("- Status: TODO\n- Module: M-FOUNDATION\n- Validation: UNTESTED\n- Dependencies: T-ONE\n",
                "- Status: WITHDRAWN\n- Module: M-FOUNDATION\n- Validation: UNTESTED\n- Dependencies: T-ONE\n")


class WithdrawnCase(FixtureCase):
    """T-TWO is withdrawn by ADR-001; T-THREE depends on it."""

    def withdraw(self, by: str | None = "ADR-001") -> None:
        old, new = WITHDRAW_TWO
        self.rewrite("TASKS.md", old, new)
        if by:
            self.rewrite("TASKS.md", "- AC: AC-T-TWO\n", f"- AC: AC-T-TWO\n- Withdrawn by: {by}\n")

    def compiled(self) -> dict:
        return compiler.as_json(self.project)


class TestWithdrawnStatus(WithdrawnCase):
    def test_parses_with_its_decision(self):
        self.withdraw()
        task = self.project.task("T-TWO")
        self.assertEqual(task.status, "WITHDRAWN")
        self.assertEqual(task.withdrawn_by, ["ADR-001"])
        self.assertTrue(task.withdrawn and task.closed and not task.done)

    def test_validate_refuses_the_status_without_a_named_decision(self):
        self.withdraw(by=None)
        errors = {f.code for f in validate.check(self.project) if f.severity == "error"}
        self.assertIn("withdrawn-without-decision", errors)

    def test_validate_refuses_an_unknown_decision(self):
        self.withdraw(by="ADR-999")
        findings = [f for f in validate.check(self.project) if f.severity == "error"]
        self.assertTrue(any(f.code == "unknown-decision" and "ADR-999" in f.message for f in findings), findings)

    def test_validate_accepts_it_with_a_decision_and_says_the_dependent_waits(self):
        self.withdraw()
        findings = validate.check(self.project)
        self.assertFalse([f for f in findings if f.severity == "error"], findings)
        warned = [f for f in findings if f.code == "withdrawn-dependency"]
        self.assertEqual(len(warned), 1)
        self.assertIn("T-THREE", warned[0].where)
        self.assertIn("T-TWO", warned[0].message)
        self.assertIn("ADR-001", warned[0].message)

    def test_field_without_the_status_is_warned(self):
        self.rewrite("TASKS.md", "- AC: AC-T-TWO\n", "- AC: AC-T-TWO\n- Withdrawn by: ADR-001\n")
        self.assertIn("withdrawn-by-not-withdrawn", self.codes())

    def test_not_open_blocked_late_or_counted_in_status(self):
        self.rewrite("TASKS.md", "- AC: AC-T-TWO\n", "- AC: AC-T-TWO\n- Schedule: start=2020-01-01 end=2020-01-02\n")
        self.withdraw()
        report = analytics.report(self.project)
        self.assertNotIn("T-TWO", report.ready)
        self.assertNotIn("T-TWO", report.blocked)
        self.assertNotIn("T-TWO", report.critical_path)
        self.assertNotIn("T-TWO", [s["id"] for s in report.scheduled])
        self.assertNotIn("T-TWO", report.unscheduled)
        self.assertFalse([o for o in report.obstacles if o.subject == "T-TWO"])
        for obstacle in report.obstacles:
            if obstacle.type == "PHASE_BLOCKER":
                self.assertNotIn("T-TWO", obstacle.blockers)
        metrics = report.metrics()
        # T-ONE done, T-THREE open; T-TWO is in neither figure.
        self.assertEqual(metrics["taskCompletion"], {"done": 1, "total": 2, "fraction": 0.5})
        self.assertEqual(metrics["statusBreakdown"].get("WITHDRAWN"), 1)
        self.assertEqual(report.phase_progress["P1"].total, 2)
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["-C", str(self.root), "status"])
        text = out.getvalue()
        self.assertIn("tasks        1 / 2 execution", text)
        self.assertIn("withdrawn    1 task, not counted: T-TWO (ADR-001)", text)
        ready = next(line for line in text.splitlines() if line.strip().startswith("Ready"))
        self.assertNotIn("T-TWO", ready)

    def test_dependent_is_held_and_says_why(self):
        self.withdraw()
        report = analytics.report(self.project)
        self.assertIn("T-THREE", report.blocked)
        obstacle = next(o for o in report.obstacles if o.subject == "T-THREE" and o.type == "DEPENDENCY_BLOCKER")
        self.assertIn("WITHDRAWN by ADR-001", obstacle.detail)
        packet = analytics.context(self.project, "T-THREE")
        self.assertIn("WITHDRAWN by ADR-001", json.dumps(packet["blockers"]))
        own = analytics.context(self.project, "T-TWO")
        self.assertTrue(own["task"]["closed"])
        self.assertEqual(own["task"]["withdrawnBy"], ["ADR-001"])
        self.assertIn("WITHDRAWN", own["note"])

    def test_index_and_compiled_output(self):
        self.withdraw()
        data = self.compiled()
        task = next(t for t in data["tasks"] if t["id"] == "T-TWO")
        self.assertEqual(task["withdrawnBy"], ["ADR-001"])
        self.assertFalse(task["ready"] or task["blocked"])
        self.assertNotIn("T-TWO", data["criticalPath"])
        text = index.render(self.project, analytics.report(self.project), self.root)
        # T-TWO appears only as the phase's exit authority, shown WITHDRAWN.
        self.assertIn("T-TWO · WITHDRAWN — exit authority for P1", text)
        self.assertNotRegex(text, r"T-TWO · (TODO|WIP|BLOCKED)")
        self.assertIn("withdrawn-exit-authority", self.codes())

    def test_graph_and_dashboard(self):
        self.withdraw()
        report = analytics.report(self.project)
        graph = mermaid.task_graph(self.project, report)
        self.assertIn("classDef withdrawn", graph)
        self.assertRegex(graph, r"class [^\n]+ withdrawn;")
        self.assertNotIn("T-TWO", sum(mermaid.dependency_bands(self.project).values(), []))
        summary = views.task_graph(self.project, report)
        self.assertIn("- WITHDRAWN: T-TWO", summary)
        self.assertNotIn("T-TWO", summary.split("- Eligible now:")[1].split("\n")[0])
        data = self.compiled()
        page = dashboard.render(self.project, report, data)
        self.assertIn('data-value="WITHDRAWN"', page)
        self.assertIn("Withdrawn by a decision", page)

    def test_task_update_withdraws_only_with_a_decision(self):
        def run(payload):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(json.dumps(payload))):
                code = cli.main(["-C", str(self.root), "task", "update", "--input", "-"])
            return code, json.loads(out.getvalue())

        tasks = self.root / layout.AUTHORITY_DIR / "TASKS.md"
        revision = mutate.section(tasks.read_bytes(), "T-TWO").revision
        code, result = run({"id": "T-TWO", "expectRevision": revision, "set": {"status": "WITHDRAWN"}})
        self.assertEqual((code, result["error"]["code"]), (1, "withdrawn-without-decision"))
        code, result = run({"id": "T-TWO", "expectRevision": revision,
                            "set": {"status": "WITHDRAWN", "withdrawnBy": ["ADR-404"]}})
        self.assertEqual((code, result["error"]["code"]), (1, "unknown-decision"))
        code, result = run({"id": "T-TWO", "expectRevision": revision,
                            "set": {"status": "TODO", "withdrawnBy": ["ADR-001"]}})
        self.assertEqual((code, result["error"]["code"]), (1, "invalid-value"))
        code, result = run({"id": "T-TWO", "expectRevision": revision,
                            "set": {"status": "WITHDRAWN", "withdrawnBy": ["ADR-001"]}})
        self.assertEqual(code, 0, result)
        text = tasks.read_text(encoding="utf-8")
        self.assertIn("- Status: WITHDRAWN", text)
        self.assertIn("- Withdrawn by: ADR-001", text)
        project = compiler.load(self.root)
        self.assertEqual(project.task("T-TWO").withdrawn_by, ["ADR-001"])
        revision = mutate.section(tasks.read_bytes(), "T-TWO").revision
        code, result = run({"id": "T-TWO", "expectRevision": revision, "set": {"status": "TODO"}})
        self.assertEqual((code, result["error"]["code"]), (1, "withdrawn-task"))


class TestOlderChronicleUnchanged(FixtureCase):
    """AC-T-STATUS-WITHDRAWN-01-02: a chronicle without the status reads as before."""

    def test_no_new_keys_or_lines_without_a_withdrawn_task(self):
        data = compiler.as_json(self.project)
        self.assertFalse(any("withdrawnBy" in t for t in data["tasks"]))
        report = analytics.report(self.project)
        self.assertNotIn("WITHDRAWN", json.dumps(report.metrics()))
        self.assertNotIn("withdrawn", mermaid.task_graph(self.project, report))
        page = dashboard.render(self.project, report, data)
        self.assertNotIn('data-value="WITHDRAWN"', page)
        self.assertNotIn("Withdrawn by a decision", page)
        self.assertNotIn("WITHDRAWN", views.task_graph(self.project, report))
        self.assertNotIn("withdrawn", "\n".join(f.code for f in validate.check(self.project)))
        out = io.StringIO()
        with redirect_stdout(out):
            cli.main(["-C", str(self.root), "status"])
        self.assertNotIn("withdrawn", out.getvalue())

    def test_earlier_statuses_keep_their_meaning(self):
        self.assertTrue(self.project.task("T-ONE").done and self.project.task("T-ONE").closed)
        for task_id in ("T-TWO", "T-THREE"):
            task = self.project.task(task_id)
            self.assertFalse(task.closed or task.withdrawn)
        report = analytics.report(self.project)
        self.assertEqual(report.ready, ["T-TWO"])
        self.assertEqual(report.blocked, ["T-THREE"])


if __name__ == "__main__":
    unittest.main()
