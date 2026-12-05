"""No shipped guidance tells an agent to edit the handoff by hand (AC-T-HANDOFF-DOCS-01-01).

`praukron handoff set` writes the one working handoff section and moves the older
ones to the archive. A text an agent reads that says to rewrite, update or edit
`HANDOFF.md` must name that write in the same sentence.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Every text that ships to a project or that an agent reads for its work.
SURFACE_GLOBS = (
    "AGENTS.md", "CLAUDE.md", "install.sh", "README.md", "CONTRIBUTING.md",
    "docs/GUIDE.md", "docs/SPEC.md", "docs/how-it-works.md",
    "templates/**/*.md",
    ".praukron/commands/*.md", ".claude/commands/*.md", ".opencode/commands/*.md",
    ".agents/skills/**/*.md",
)

# A verb telling someone to change the file, followed within the sentence by its name.
HAND_EDIT = re.compile(
    r"\b(?:re-?write|rewriting|update|updating|edit|editing|overwrite|overwriting|modify|modifying)\b"
    r"[^.]{0,80}?`?HANDOFF\.md`?",
    re.IGNORECASE,
)
# A sentence ends at a full stop, question or exclamation mark followed by space or end.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`*\"(|-])|\n\s*\n|\n\s*(?:[-*]|\d+\.)\s")


def surfaces() -> dict[str, str]:
    found: dict[str, str] = {}
    for pattern in SURFACE_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file():
                found[path.relative_to(ROOT).as_posix()] = path.read_text(encoding="utf-8")
    return found


def hand_edits(text: str) -> list[str]:
    """Sentences that tell a reader to change HANDOFF.md without naming `handoff set`."""
    text = text.replace("\r\n", "\n")
    bad = []
    for sentence in SENTENCE_END.split(text):
        flat = re.sub(r"\s+", " ", sentence).strip()
        if HAND_EDIT.search(flat) and "handoff set" not in flat:
            bad.append(flat)
    return bad


class HandoffGuidance(unittest.TestCase):

    def test_the_surfaces_exist(self):
        names = set(surfaces())
        for name in ("templates/chronicle/README.md", "AGENTS.md", "docs/GUIDE.md",
                     ".praukron/commands/pkr-checkpoint.md", ".agents/skills/praukron/SKILL.md"):
            self.assertIn(name, names)

    def test_no_surface_tells_an_agent_to_edit_the_handoff_by_hand(self):
        for name, text in surfaces().items():
            with self.subTest(surface=name):
                self.assertEqual(hand_edits(text), [])

    def test_the_chronicle_guide_names_the_handoff_write(self):
        text = re.sub(r"\s+", " ", (ROOT / "templates/chronicle/README.md").read_text(encoding="utf-8"))
        self.assertGreaterEqual(text.count("praukron handoff set --input -"), 2)

    def test_the_check_catches_a_hand_edit(self):
        for line in ("8. Update `HANDOFF.md` and append a `JOURNAL.md` entry before leaving work\n"
                     "   mid-air.",
                     "4. rewrite `HANDOFF.md` and append a journal entry with the exact next action.",
                     "Edit HANDOFF.md before you stop."):
            with self.subTest(line=line):
                self.assertEqual(len(hand_edits(line)), 1)

    def test_the_check_leaves_descriptions_and_the_write_alone(self):
        for line in ("- `HANDOFF.md` is overwritten and holds current implementation continuity.",
                     "Write the handoff with `praukron handoff set --input -` instead of editing\n"
                     "`HANDOFF.md`: the current section is replaced.",
                     "Resolve `INTENT.md` and `HANDOFF.md` by hand toward the current branch."):
            with self.subTest(line=line):
                self.assertEqual(hand_edits(line), [])


if __name__ == "__main__":
    unittest.main()
