"""T-RESPONSE-SCOPE-01: what an owner response records.

Decisions, approvals, refusals, choices and feedback are recorded verbatim as
responses attached to what they concern; operational instructions are carried
out and noted in the journal when they matter; an unsure case is recorded.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _flat(path: str) -> str:
    return re.sub(r"\s+", " ", (ROOT / path).read_text(encoding="utf-8"))


class TestResponseScope(unittest.TestCase):
    """AC-T-RESPONSE-SCOPE-01-01 and AC-T-RESPONSE-SCOPE-01-02."""

    def test_agents_md_states_the_distinction(self) -> None:
        text = _flat("AGENTS.md")
        for rule in ("Record there verbatim, `Via: relayed by <you> from <channel>`, before you act, "
                     "the owner's decisions, approvals, refusals, choices and feedback given elsewhere, "
                     "on what they concern",
                     "carry out operational instructions, noting them in the journal when they matter.",
                     "If unsure, record."):
            with self.subTest(rule=rule):
                self.assertIn(rule, text)
        self.assertFalse("Feedback the owner gives anywhere else" in text)

    def test_the_coordinator_workflow_states_the_distinction(self) -> None:
        text = _flat(".praukron/commands/pkr-coordinate.md")
        for rule in ("Record the owner's decisions, approvals, refusals, choices and feedback on the product or "
                     "the work as responses, verbatim, `Via: relayed by <you> from <channel>`, attached to the "
                     "task, assumption or decision they concern.",
                     "Carry out operational instructions (report progress, checkpoint, stop the machine, read CI, "
                     "clean up) and note them in the journal when they matter",
                     "When unsure, record."):
            with self.subTest(rule=rule):
                self.assertIn(rule, text)
        for host in (".claude", ".opencode"):
            with self.subTest(host=host):
                self.assertIn(".praukron/commands/pkr-coordinate.md",
                              (ROOT / host / "commands/pkr-coordinate.md").read_text(encoding="utf-8"))

    def test_the_installed_guidance_and_docs_state_it(self) -> None:
        for path in (".agents/skills/praukron/SKILL.md", ".praukron/commands/pkr-checkpoint.md",
                     "templates/chronicle/RESPONSES.md", "docs/SPEC.md", "docs/GUIDE.md"):
            text = _flat(path)
            with self.subTest(path=path):
                rules = (r"decisions?, approvals?, refusals?, choices?,? (and|or) feedback", "verbatim",
                         "(journal|JOURNAL)", "[Ww]hen unsure")
                self.assertEqual([rule for rule in rules if not re.search(rule, text)], [])
        for path in ("templates/chronicle/RESPONSES.md", "docs/SPEC.md", "docs/GUIDE.md"):
            with self.subTest(path=path):
                self.assertTrue("An operational instruction (report progress, checkpoint, stop the machine, "
                                "read CI, clean up) is carried out and noted in" in _flat(path))

    def test_the_template_keeps_responses_append_only(self) -> None:
        text = _flat("templates/chronicle/RESPONSES.md")
        self.assertIn("Append-only: an agent never edits, reorders, normalizes, or clears an entry.", text)


if __name__ == "__main__":
    unittest.main()
