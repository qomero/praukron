"""A grilling ticket the owner confirmed by typing its id at a terminal is
HUMAN_VERIFIED (AC-T-WF-GRILL-VERIFIED-01-01, -02, -03).

Every test builds its own synthetic project: a map with a grilling ticket, a
research ticket and a prototype ticket beside the fixture's ordinary tasks, and
an owners decision naming `the-owner`.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, batch, compile as compiler, respond, task_update, validate  # noqa: E402
from praukron.model import TYPED_VIA  # noqa: E402
from test_map_tickets import MapCase, add_map, revision, ticket  # noqa: E402
from test_scope_capture import ScopeCase  # noqa: E402

OWNERS = """# ADR-009: Owners
- Date: 2026-12-01
- Status: ACCEPTED
- Authority: owner
- Owners: the-owner
- Decision: The owner is the GitHub user the-owner.
"""

DONE_EVIDENCE = "- Evidence: Asked and answered."


def declare_owner(root: Path) -> None:
    (root / ".praukron" / "chronicle" / "ADR" / "ADR-009.md").write_text(OWNERS, encoding="utf-8")


def answer(root: Path, target: str = "T-GR", by: str = "the-owner", typed: bool = True,
           via: str | None = None) -> str:
    """Record one GUIDE answer; typed answers are the owner's `--confirm` at a terminal."""
    with mock.patch("praukron.respond.identity", return_value=by):
        return respond.append(root, [respond.Item(target, "GUIDE", "Use staging.")],
                              via=via or (TYPED_VIA if typed else "relayed by agent-one from chat"),
                              typed=typed and via is None)[0]


def delegated_answer(root: Path, target: str = "T-GR") -> None:
    """A GUIDE recorded by a delegate; no command writes one, so it is written by hand."""
    path = root / ".praukron" / "chronicle" / "RESPONSES.md"
    text = path.read_text(encoding="utf-8") if path.exists() else "# Responses\n"
    path.write_text(text + f"\n## R-90: {target} GUIDE\n- By: the-owner\n- Date: 2026-12-02\n- Via: {TYPED_VIA}\n"
                    "- Delegate: agent-one\n- On authority of: the-owner\n- Grant: G-1\n\n> Use staging.\n",
                    encoding="utf-8")


def gaps(project) -> set[str]:
    return {o.subject for o in analytics.report(project).obstacles if o.type == "VALIDATION_GAP"}


class TestCloseRecordsVerification(ScopeCase):
    """AC-T-WF-GRILL-VERIFIED-01-01 and the close half of -03, through task update and batch apply."""

    def setUp(self) -> None:
        super().setUp()
        add_map(self.root, tickets=ticket("T-GR", "TODO", "grilling") + ticket("T-RS", "TODO", "research"),
                criteria="PASS")
        declare_owner(self.root)
        self.repository()

    def project(self):
        return compiler.load(self.root)

    def claim(self, task_id: str) -> None:
        result = task_update.update(self.root, {"id": task_id, "expectRevision": revision(self.root, self.project(), task_id),
                                                "set": {"status": "WIP", "owner": "agent-one"}})
        self.assertTrue(result["ok"], result)
        self.commit(f"claim {task_id}")

    def close(self, task_id: str, through_batch: bool = False) -> dict:
        body = {"id": task_id, "expectRevision": revision(self.root, self.project(), task_id),
                "set": {"status": "DONE", "evidence": "answered"}}
        if through_batch:
            return batch.apply(self.root, {"operations": [{"op": "task update", **body}]})
        return task_update.update(self.root, body)

    def test_the_owners_typed_confirmation_closes_the_ticket_verified(self) -> None:
        for through_batch in (False, True):
            with self.subTest(through_batch=through_batch):
                if through_batch:
                    self.setUp()
                self.claim("T-GR")
                response = answer(self.root)
                result = self.close("T-GR", through_batch)
                self.assertTrue(result["ok"], result)
                project = self.project()
                closed = project.task("T-GR")
                self.assertEqual((closed.status, closed.validation), ("DONE", "HUMAN_VERIFIED"))
                self.assertEqual(closed.evidence, f"answered; verified by the owner: {response}")
                self.assertNotIn("T-GR", gaps(project))
                self.assertFalse([f for f in validate.check(project) if f.severity == "error"])

    def test_the_evidence_names_exactly_the_owners_qualifying_responses(self) -> None:
        self.claim("T-GR")
        first = answer(self.root)
        answer(self.root, typed=False)
        answer(self.root, by="someone-else")
        answer(self.root, target="T-RS")
        second = answer(self.root)
        self.assertTrue(self.close("T-GR")["ok"])
        self.assertEqual(self.project().task("T-GR").evidence, f"answered; verified by the owner: {first}, {second}")

    def test_a_confirmation_by_a_login_not_in_owners_closes_untested(self) -> None:
        self.claim("T-GR")
        answer(self.root, by="someone-else")
        self.assertTrue(self.close("T-GR")["ok"])
        project = self.project()
        self.assertEqual((project.task("T-GR").validation, project.task("T-GR").evidence), ("UNTESTED", "answered"))
        self.assertIn("T-GR", gaps(project))

    def test_research_tickets_and_ordinary_tasks_close_as_before(self) -> None:
        self.claim("T-RS")
        answer(self.root, target="T-RS")
        self.assertTrue(self.close("T-RS")["ok"])
        self.claim("T-TWO")
        answer(self.root, target="T-TWO")
        self.assertTrue(self.close("T-TWO")["ok"])
        project = self.project()
        for task_id in ("T-RS", "T-TWO"):
            self.assertEqual((project.task(task_id).validation, project.task(task_id).evidence),
                             ("UNTESTED", "answered"))
            self.assertIn(task_id, gaps(project))


class TestLaterVerification(MapCase):
    """AC-T-WF-GRILL-VERIFIED-01-02: an already closed grilling ticket gains HUMAN_VERIFIED only on a typed owner answer."""

    def setUp(self) -> None:
        super().setUp()
        done = lambda task_id, kind: ticket(task_id, "DONE", kind).replace("- Evidence: —", DONE_EVIDENCE)  # noqa: E731
        add_map(self.root, tickets=done("T-GR", "grilling") + done("T-RS", "research") + done("T-PR", "prototype")
                + ticket("T-GW", "WIP", "grilling"), criteria="PASS")
        declare_owner(self.root)

    def verify(self, task_id: str = "T-GR", through_batch: bool = False) -> dict:
        body = {"id": task_id, "expectRevision": revision(self.root, self.load(), task_id),
                "set": {"validation": "HUMAN_VERIFIED"}}
        if through_batch:
            return batch.apply(self.root, {"operations": [{"op": "task update", **body}]})
        return task_update.update(self.root, body)

    def tasks_bytes(self) -> bytes:
        return (self.authority / "TASKS.md").read_bytes()

    def test_a_typed_owner_confirmation_is_accepted_and_the_evidence_kept(self) -> None:
        first, second = answer(self.root), answer(self.root)
        result = self.verify()
        self.assertTrue(result["ok"], result)
        verified = self.load().task("T-GR")
        self.assertEqual(verified.validation, "HUMAN_VERIFIED")
        self.assertEqual(verified.evidence, f"Asked and answered. Verified by the owner: {first}, {second}")
        self.assertNotIn("T-GR", gaps(self.load()))
        self.assertEqual(self.verify()["error"]["code"], "no-change")

    def test_through_batch_apply(self) -> None:
        response = answer(self.root)
        result = self.verify(through_batch=True)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.load().task("T-GR").evidence, f"Asked and answered. Verified by the owner: {response}")

    def test_each_missing_confirmation_is_refused_and_named(self) -> None:
        cases = (
            ("none", lambda: None, "no GUIDE response"),
            ("relayed", lambda: answer(self.root, typed=False), "not typed and confirmed at a terminal"),
            ("piped", lambda: answer(self.root, via="cli"), "not typed and confirmed at a terminal"),
            ("not an owner", lambda: answer(self.root, by="someone-else"), "not named in Owners (someone-else)"),
            ("delegated", lambda: delegated_answer(self.root), "recorded by a delegate"),
        )
        for name, record, reason in cases:
            with self.subTest(name=name):
                responses = self.authority / "RESPONSES.md"
                if responses.exists():
                    responses.unlink()
                record()
                before = self.tasks_bytes()
                for through_batch in (False, True):
                    error = self.verify(through_batch=through_batch)["error"]
                    self.assertEqual(error["code"], "grilling-unconfirmed")
                    self.assertIn(reason, error["message"])
                    self.assertEqual(self.tasks_bytes(), before)

    def test_an_open_grilling_ticket_is_refused(self) -> None:
        answer(self.root, target="T-GW")
        error = self.verify("T-GW")["error"]
        self.assertEqual(error["code"], "grilling-not-done")

    def test_any_other_task_is_refused_as_before(self) -> None:
        for task_id in ("T-RS", "T-PR", "T-ONE", "T-TWO"):
            with self.subTest(task_id=task_id):
                answer(self.root, target=task_id)
                before = self.tasks_bytes()
                error = self.verify(task_id)["error"]
                self.assertEqual((error["code"], error["field"]), ("invalid-value", "validation"))
                self.assertIn("validation must be one of UNTESTED, SYNTHETIC, AI_REVIEWED", error["message"])
                self.assertEqual(self.tasks_bytes(), before)


class TestValidate(MapCase):
    """AC-T-WF-GRILL-VERIFIED-01-03: validate reports a grilling ticket marked HUMAN_VERIFIED without the owner's typed confirmation."""

    CODE = "grilling-verified-without-confirmation"

    def setUp(self) -> None:
        super().setUp()
        verified = lambda task_id, kind: (ticket(task_id, "DONE", kind)  # noqa: E731
                                          .replace("- Validation: UNTESTED", "- Validation: HUMAN_VERIFIED")
                                          .replace("- Evidence: —", DONE_EVIDENCE))
        add_map(self.root, tickets=verified("T-GR", "grilling") + verified("T-RS", "research"), criteria="PASS")
        declare_owner(self.root)

    def found(self) -> list[str]:
        return [f.where for f in validate.check(self.load()) if f.code == self.CODE]

    def test_without_a_qualifying_confirmation_it_is_an_error(self) -> None:
        self.assertEqual(self.found(), ["TASKS.md#T-GR"])
        answer(self.root, by="someone-else")
        answer(self.root, typed=False)
        finding = next(f for f in validate.check(self.load()) if f.code == self.CODE)
        self.assertEqual(finding.severity, "error")
        self.assertIn("GUIDE --confirm", finding.message)

    def test_with_the_owners_typed_confirmation_it_is_valid(self) -> None:
        answer(self.root)
        self.assertEqual(self.found(), [])

    def test_other_tickets_are_checked_as_before(self) -> None:
        self.assertNotIn("TASKS.md#T-RS", self.found())


if __name__ == "__main__":
    unittest.main()
