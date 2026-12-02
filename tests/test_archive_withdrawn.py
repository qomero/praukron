"""A withdrawn task is archived like a done one, under the same rules
(AC-T-ARCH-WITHDRAWN-01)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, archive, compile as compiler  # noqa: E402
from test_archive_large import LargeArchiveCase, code, reference, responses_text  # noqa: E402

JOURNAL = (
    "# Journal\n\n"
    "## 2026-12-01 — Withdrew T-TWO\n\nADR-001 withdrew it.\n\n"
    "## 2026-12-02 — Still on T-THREE\n\nWaiting.\n"
)


class WithdrawnArchiveCase(LargeArchiveCase):
    """T-TWO is withdrawn by ADR-001; T-THREE, still TODO, depends on it."""

    def withdraw(self, task_id: str = "T-TWO") -> None:
        path = self.authority / "TASKS.md"
        text = path.read_text(encoding="utf-8")
        start = text.index(f"## {task_id}:")
        end = text.find("\n## ", start + 1)
        end = len(text) if end < 0 else end
        section = text[start:end]
        status = section.split("- Status: ", 1)[1].split("\n", 1)[0]
        section = section.replace(f"- Status: {status}\n", "- Status: WITHDRAWN\n", 1)
        section = section.replace(f"- AC: AC-{task_id}\n", f"- AC: AC-{task_id}\n- Withdrawn by: ADR-001\n", 1)
        path.write_text(text[:start] + section + text[end:], encoding="utf-8")

    def plan(self, phase: str = "P1") -> dict[str, str | None]:
        return {c.id: c.reason for c in archive.preview(self.root, phase).candidates if c.kind == "task"}

    def blocked_state(self) -> tuple:
        project = compiler.load(self.root)
        report = analytics.report(project)
        obstacles = sorted(o.detail for o in report.obstacles
                           if o.subject == "T-THREE" and o.type == "DEPENDENCY_BLOCKER")
        packet = analytics.context(project, "T-THREE")
        return ("T-THREE" in report.blocked, "T-THREE" in report.ready, obstacles,
                json.dumps(packet["blockers"], sort_keys=True))


class TestWithdrawnMoves(WithdrawnArchiveCase):
    def test_a_withdrawn_task_moves_with_everything_a_done_task_takes(self):
        self.withdraw()
        self.write("COORDINATION.md",
                   "# Coordination\n\n## CV-01: Rules\n- Status: ACTIVE\n- Roles: all\n\nRun the suite.\n\n"
                   "## BR-01: Foundation\n- Task: T-ONE\n- Status: CLOSED\n- Conventions: CV-01\n\nBuild it.\n\n"
                   "## BR-02: Walls\n- Task: T-TWO\n- Status: CLOSED\n- Conventions: CV-01\n\nWithdrawn.\n")
        self.write("CODE.md", code(reference("T-ONE", 1, "src/one.py"), reference("T-TWO", 1, "src/two.py")))
        self.write("RESPONSES.md", responses_text((1, "T-ONE", "GUIDE", "Done work."),
                                                  (2, "T-TWO", "GUIDE", "Withdrawn work.")))
        self.write("JOURNAL.md", JOURNAL)
        self.assertEqual(self.errors(), [])
        tasks = self.plan()
        self.assertIsNone(tasks["T-ONE"])
        self.assertIsNone(tasks["T-TWO"])
        self.assertEqual(tasks["T-THREE"], "it is not DONE")
        self.apply()
        self.assertEqual(self.errors(), [])
        project = compiler.load(self.root)
        moved = "archive/P1/"
        for task_id in ("T-ONE", "T-TWO"):
            self.assertEqual(project.task(task_id).source.file, moved + "TASKS.md")
            self.assertEqual(project.contracts[f"AC-{task_id}"].source.file, moved + "ACCEPTANCE.md")
        self.assertEqual(project.task("T-TWO").status, "WITHDRAWN")
        self.assertEqual(project.task("T-THREE").source.file, "TASKS.md")
        self.assertEqual({b.id: b.source.file for b in project.briefs},
                         {"BR-01": moved + "COORDINATION.md", "BR-02": moved + "COORDINATION.md"})
        self.assertEqual({r.task: r.source.file for r in project.references},
                         {"T-ONE": moved + "CODE.md", "T-TWO": moved + "CODE.md"})
        self.assertEqual({r.id: r.source.file for r in project.responses},
                         {"R-1": moved + "RESPONSES.md", "R-2": moved + "RESPONSES.md"})
        archived = (self.authority / moved / "JOURNAL.md").read_text(encoding="utf-8")
        working = (self.authority / "JOURNAL.md").read_text(encoding="utf-8")
        self.assertIn("## 2026-12-01 — Withdrew T-TWO", archived)
        self.assertIn("## 2026-12-02 — Still on T-THREE", working)
        self.assertNotIn("Withdrew T-TWO", working)

    def test_a_withdrawn_task_moves_under_p_none(self):
        self.add_task("T-UPKEEP", "M-UPKEEP", status="TODO")
        self.withdraw("T-UPKEEP")
        self.assertEqual(self.errors(), [])
        self.assertIsNone(self.plan("P-NONE")["T-UPKEEP"])
        self.apply("P-NONE")
        self.assertEqual(compiler.load(self.root).task("T-UPKEEP").source.file, "archive/P-NONE/TASKS.md")
        self.assertEqual(self.errors(), [])


class TestWithdrawnStays(WithdrawnArchiveCase):
    def test_an_open_dependant_keeps_it_under_p_none_as_it_keeps_a_done_task(self):
        self.add_task("T-WITHDRAWN", "M-UPKEEP", status="TODO")
        self.add_task("T-DONE", "M-UPKEEP")
        self.add_task("T-NEEDS-WITHDRAWN", "M-UPKEEP", status="TODO", dependencies="T-WITHDRAWN")
        self.add_task("T-NEEDS-DONE", "M-UPKEEP", status="TODO", dependencies="T-DONE")
        self.withdraw("T-WITHDRAWN")
        self.assertEqual(self.errors(), [])
        tasks = self.plan("P-NONE")
        self.assertEqual(tasks["T-DONE"], "working task(s) depend on it: T-NEEDS-DONE")
        self.assertEqual(tasks["T-WITHDRAWN"], "working task(s) depend on it: T-NEEDS-WITHDRAWN")

    def test_an_active_brief_keeps_it_as_it_keeps_a_done_task(self):
        self.withdraw()
        self.write("COORDINATION.md",
                   "# Coordination\n\n## CV-01: Rules\n- Status: ACTIVE\n- Roles: all\n\nRun the suite.\n\n"
                   "## BR-01: Foundation\n- Task: T-ONE\n- Status: ACTIVE\n- Conventions: CV-01\n\nStill open.\n\n"
                   "## BR-02: Walls\n- Task: T-TWO\n- Status: ACTIVE\n- Conventions: CV-01\n\nStill open.\n")
        self.assertEqual(self.errors(), [])
        tasks = self.plan()
        self.assertEqual(tasks["T-ONE"], "brief BR-01 is ACTIVE")
        self.assertEqual(tasks["T-TWO"], "brief BR-02 is ACTIVE")


class TestWithdrawnRestore(WithdrawnArchiveCase):
    def test_restore_returns_it_byte_for_byte_and_the_dependant_stays_blocked_alike(self):
        self.withdraw()
        self.write("CODE.md", code(reference("T-TWO", 1, "src/two.py")))
        self.write("RESPONSES.md", responses_text((1, "T-TWO", "GUIDE", "Withdrawn work.")))
        self.assertEqual(self.errors(), [])
        before = {k: v for k, v in self.files().items() if not k.startswith("archive/")}
        state = self.blocked_state()
        self.assertTrue(state[0])
        self.assertFalse(state[1])
        self.assertIn("WITHDRAWN by ADR-001", state[3])
        self.apply()
        self.assertEqual(compiler.load(self.root).task("T-TWO").source.file, "archive/P1/TASKS.md")
        self.assertEqual(self.blocked_state(), state)
        self.restore()
        self.assertEqual(self.errors(), [])
        after = {k: v for k, v in self.files().items() if not k.startswith("archive/")}
        self.assertEqual(set(after), set(before))
        for name in before:
            self.assertEqual(after[name].decode("utf-8"), before[name].decode("utf-8"), name)
        self.assertEqual(compiler.load(self.root).task("T-TWO").source.file, "TASKS.md")
        self.assertEqual(self.blocked_state(), state)


if __name__ == "__main__":
    import unittest
    unittest.main()
