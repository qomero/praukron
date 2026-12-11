"""A packet carries the newest handoff section only; coordinator rules live in a
command file; the write examples stay in AGENTS.md (T-PACKET-SLIM-01)."""

from __future__ import annotations

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, cli, compile as compiler, layout  # noqa: E402
from test_praukron import build_fixture  # noqa: E402
from test_write_turns import agents_examples  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- project-praukron:start -->", "<!-- project-praukron:end -->"
COMMAND = ".praukron/commands/pkr-coordinate.md"
# The Coordinator section of AGENTS.md as it stood before this task, verbatim.
COORDINATOR_RULES = """\
When one agent or person runs others, keep how work is run in
`.praukron/chronicle/COORDINATION.md`, never only in a session (ADR-075):
`## CV-<id>` conventions (worker and reviewer rules, who builds or reviews, how
agents start and review rounds run) and one `## BR-<id>` brief per task
(`Task`, `Status`, `Conventions` or `none`, branch, base, reviewers, current
review round, notes). A brief adds to the contract; it never restates or
changes a criterion. `context <task>` and `retrieve <task>` hand both to an
agent you start, so point it at the task and the chronicle only; after a lost
session, `context <task> --role coordinator` returns your conventions.
Edit one section at a time, run `validate`, and close a brief when its task is
merged or abandoned. Never record a secret; name where it is found. Capture a
task merged from another worktree with `scope capture <task> --base <rev> --head
<rev>`: naming both revisions vouches for its range.
"""
OLD_BLOCK_BYTES = 13607  # the AGENTS.md block before this task, LF-normalized


def _handoff(sections: int, body: str = "Work on T-TWO went on.\n") -> str:
    """A handoff written newest on top, as the checkpoint command keeps it."""
    parts = ["# Handoff\n\n"]
    for n in range(sections, 0, -1):
        parts.append(f"## CHECKPOINT 2026-11-{n:02d} 10:00: step {n}\n\n{body}\n")
    return "".join(parts)


def _block(text: str) -> str:
    return text[text.index(START): text.index(END) + len(END)]


def _section(text: str, heading: str) -> str:
    return text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


class HandoffCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-packet-slim-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        build_fixture(self.dir)
        self.handoff_path = self.dir / layout.AUTHORITY_DIR / "HANDOFF.md"

    def write(self, text: str | None) -> None:
        if text is None:
            self.handoff_path.unlink(missing_ok=True)
        else:
            self.handoff_path.write_text(text, encoding="utf-8")

    def cli(self, *args: str) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cli.main(["-C", str(self.dir), *args]), 0)
        return out.getvalue()

    def packet(self, *args: str) -> dict:
        return json.loads(self.cli("context", *args))


class TestBoundedHandoff(HandoffCase):
    def test_every_packet_carries_the_newest_section_and_older_headings(self) -> None:
        """AC-T-PACKET-SLIM-01-01."""
        text = _handoff(4, "Older detail about T-TWO that a packet must not carry.\n")
        text = text.replace("Older detail about T-TWO that a packet must not carry.",
                            "Newest: T-TWO is half built.", 1)
        self.write(text)
        before = self.handoff_path.read_bytes()
        for role in ("builder", "reviewer", "coordinator"):
            handoff = self.packet("T-TWO", "--role", role)["handoff"]
            self.assertIn("## CHECKPOINT 2026-11-04 10:00: step 4\n\nNewest: T-TWO is half built.", handoff)
            for n in (3, 2, 1):
                self.assertIn(f"- CHECKPOINT 2026-11-{n:02d} 10:00: step {n}\n", handoff)
                self.assertNotIn(f"## CHECKPOINT 2026-11-{n:02d}", handoff)
            self.assertNotIn("must not carry", handoff)
            self.assertEqual(handoff.count(analytics.handoff_reading_line()), 1)
        # The orientation packet names HANDOFF.md and carries none of its body.
        orientation = self.cli("context")
        self.assertIn("HANDOFF.md", orientation)
        self.assertNotIn("must not carry", orientation)
        # retrieve, asked for the handoff, carries it the same way.
        retrieved = self.cli("retrieve", "handoff")
        self.assertIn("Newest: T-TWO is half built.", retrieved)
        self.assertIn("- CHECKPOINT 2026-11-01 10:00: step 1", retrieved)
        self.assertNotIn("must not carry", retrieved)
        self.assertIn('retrieve "handoff <its heading>"', retrieved)
        self.assertEqual(self.handoff_path.read_bytes(), before)

    def test_a_long_handoff_shrinks_to_its_newest_section(self) -> None:
        """AC-T-PACKET-SLIM-01-02."""
        older = "T-TWO detail. " * 300 + "\n"
        text = _handoff(24, older)
        newest = "T-TWO now. " * 400 + "\n"
        text = text.replace(older, newest, 1)
        self.write(text)
        _, sections = analytics.handoff_sections(text)
        self.assertGreaterEqual(len(text), 80_000)
        self.assertGreaterEqual(len(sections), 20)
        self.assertLessEqual(len(sections[0][1]), 5_000)
        handoff = self.packet("T-TWO")["handoff"]
        self.assertLessEqual(len(handoff), 8_000)
        self.assertLessEqual(len(json.dumps(handoff)), 8_000)

    def test_one_section_no_headings_or_no_file_is_unchanged(self) -> None:
        """AC-T-PACKET-SLIM-01-03."""
        for text in (_handoff(1), "# Handoff\n\nT-TWO is half built, no sections.\n" * 50, "", None):
            with self.subTest(text=(text or "")[:30]):
                self.write(text)
                project = compiler.load(self.dir)
                # What the packet carried before this task: the file when it names the task.
                expected = project.handoff if project.handoff and "T-TWO" in project.handoff else None
                self.assertEqual(self.packet("T-TWO")["handoff"], expected)
                if text:
                    self.assertEqual(analytics.bounded_handoff(text), text)
                    self.assertIn(text.strip().splitlines()[-1], self.cli("retrieve", "handoff"))

    def test_retrieve_returns_a_named_section_or_the_whole_file_in_full(self) -> None:
        """AC-T-PACKET-SLIM-01-04."""
        text = _handoff(5, "Body of T-TWO step.\n")
        text = text.replace("step 2\n\nBody of T-TWO step.", "step 2\n\nThe second step, in full.", 1)
        self.write(text)
        named = self.cli("retrieve", "handoff CHECKPOINT 2026-11-02 10:00: step 2")
        self.assertIn("HANDOFF.md#CHECKPOINT 2026-11-02 10:00: step 2", named)
        self.assertIn("The second step, in full.", named)
        self.assertNotIn("step 5", named)
        # A part of the heading is enough.
        self.assertIn("The second step, in full.", self.cli("retrieve", "handoff 2026-11-02"))
        whole = self.cli("retrieve", "whole handoff")
        self.assertIn("— HANDOFF.md\n", whole)
        for n in range(1, 6):
            self.assertIn(f"CHECKPOINT 2026-11-{n:02d} 10:00: step {n}", whole)
        self.assertIn("The second step, in full.", whole)
        self.assertEqual(whole.count("Body of T-TWO step."), 4)


class TestCoordinatorCommand(unittest.TestCase):
    def test_rules_moved_word_for_word_with_a_short_pointer(self) -> None:
        """AC-T-PACKET-SLIM-01-05 (source)."""
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        command = (ROOT / COMMAND).read_text(encoding="utf-8")
        self.assertIn(COORDINATOR_RULES, command)
        self.assertNotIn("never only in a session", agents)
        pointer = _section(agents, "Coordinator")
        self.assertIn("`.praukron/commands/pkr-coordinate.md`", pointer)
        self.assertLessEqual(len(pointer.strip()), 300)
        self.assertIn("- `/pkr-coordinate` → `.praukron/commands/pkr-coordinate.md`", agents)
        self.assertLess(len(_block(agents).encode()), OLD_BLOCK_BYTES)
        for host in (".claude", ".opencode"):
            self.assertIn(COMMAND, (ROOT / host / "commands/pkr-coordinate.md").read_text(encoding="utf-8"))

    def install(self, source: Path, target: Path) -> None:
        shell = shutil.which("sh")
        if not shell:
            self.skipTest("installer integration requires POSIX sh")
        result = subprocess.run([shell, (source / "install.sh").as_posix(), target.as_posix(), "--no-link"],
                                capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def assert_installed(self, target: Path) -> None:
        agents = (target / "AGENTS.md").read_text(encoding="utf-8")
        block = _block(agents)
        self.assertIn(COORDINATOR_RULES, (target / COMMAND).read_text(encoding="utf-8"))
        for host in (".claude", ".opencode"):
            self.assertTrue((target / host / "commands/pkr-coordinate.md").is_file())
        self.assertLessEqual(len(_section(block, "Coordinator").strip()), 300)
        self.assertNotIn("never only in a session", block)
        for _, example in agents_examples():
            self.assertIn(example, block)
        self.assertLess(len(block.encode()), OLD_BLOCK_BYTES)

    def test_fresh_install_and_upgrade_install_the_command_file(self) -> None:
        """AC-T-PACKET-SLIM-01-05 (installer)."""
        temp = Path(tempfile.mkdtemp(prefix="praukron-coordinate-"))
        self.addCleanup(shutil.rmtree, temp, True)
        fresh = temp / "fresh"
        fresh.mkdir()
        self.install(ROOT, fresh)
        self.assert_installed(fresh)

        # A previous release: the rules inside AGENTS.md and no command file.
        old = temp / "old-source"
        shutil.copytree(ROOT, old, ignore=shutil.ignore_patterns(".git", "tests", "docs", "__pycache__"))
        agents = (old / "AGENTS.md").read_text(encoding="utf-8")
        # The response scope (T-RESPONSE-SCOPE-01) reworded the owner-response rule and tightened eight
        # paragraphs to stay within the byte budget.
        for new, before in (
            ('project chronicle, its canonical memory. `.praukron/compiled/` is compiled\noutput: read it; never edit it or treat it as authority.',
             'project chronicle, its canonical memory. `.praukron/compiled/` is\ncompiled output: read it, never edit it, and never treat it as authority.'),
            ('4. Do not load the whole chronicle by default. Read more Markdown only when the\n   packet is not enough.',
             '4. Do not load the whole chronicle by default. Read further Markdown only to\n   resolve an ambiguity or when the packet is not enough.'),
            ('Use the narrowest projection that answers, and expand progressively: index,\nthen the task packet, then `retrieve`, then the exact record, then the code.\nNever preload the chronicle in full, `TASK_GRAPH.md`, or `project.json`; never\nre-read what the packet holds.',
             'Use the narrowest projection that answers the question, and expand\nprogressively: index, then the task packet, then `retrieve`, then the exact\nrecord, then the code. Never preload the chronicle in full, `TASK_GRAPH.md`, or\n`project.json`, and never re-read what the packet holds.'),
            ("never edit or clear one. Record there verbatim, `Via: relayed by <you> from\n<channel>`, before you act, the owner's decisions, approvals, refusals, choices\nand feedback given elsewhere, on what they concern; carry out operational\ninstructions, noting them in the journal when they matter. If unsure, record.",
             'never edit or clear one. Feedback the owner gives anywhere else goes into\n`RESPONSES.md` verbatim, `Via: relayed by <you> from <channel>`, before you act.'),
            ('A task is done when every mandatory criterion of its contract in\n`ACCEPTANCE.md` holds and its evidence is recorded, not when you say so.',
             'A task is not done because you say it is done. It is done when every mandatory\ncriterion of its contract in `ACCEPTANCE.md` holds and its evidence is recorded.'),
            ("governing ADRs, current handoff, and, under a coordinator, the task's `brief`\nand its `conventions`. You may implement, test, produce evidence, raise an\nAcceptance Change Request, and update the handoff.",
             "governing ADRs, current handoff, and, when a coordinator runs the work, the\ntask's `brief` and the `conventions` it rests on. You may implement, test,\nproduce evidence, raise an Acceptance Change Request, and update the handoff."),
            ('You receive the same contract, the implementation and its evidence. Classify',
             'You receive the same contract plus the implementation and its evidence. Classify'),
            ('Checkpoint in time to finish writing before any\ncontext, token, time, session, rate, or quota limit, compaction, or handoff.\nWithout a meter, checkpoint after each milestone, before a long step, and before ending. Preserve the active\ntask, exact stopping point, unfinished work, and next action.',
             'Checkpoint early enough to finish writing when the agent or host approaches\nany context, token, time, session, rate, or quota limit, or before compaction\nor handoff. Without a meter, checkpoint after each milestone, before a long\nstep, and before ending. Preserve the active task, exact stopping point,\nunfinished work, and next action.'),
        ):
            agents = agents.replace(new, before, 1)
        agents = agents.replace(_section(agents, "Coordinator"), "\n" + COORDINATOR_RULES + "\n", 1)
        agents = re.sub(r"(?m)^- `/pkr-coordinate`.*\n", "", agents)
        # Archiving responses and briefs (T-ARCH-LARGE-01) changed one phrase since.
        agents = agents.replace("ADRs and conventions never move",
                                "`RESPONSES.md`, `COORDINATION.md` and ADRs never move")
        # The handoff write (T-HANDOFF-ROLL-01) added one write and its example since.
        agents = agents.replace("and eight validated, atomic", "and seven validated, atomic")
        agents = re.sub(r"(?m)^(?:\.praukron/praukron )?handoff set .*\n", "", agents)
        # The grilling verification (T-WF-GRILL-VERIFIED-01) added three phrases since.
        agents = (agents.replace(" (bar grilling, below)", "").replace("`, which verifies it.", "`.")
                  .replace(" or typed `--confirm`.", "."))
        # Maps (T-WF-EPIST-01) added one write and one sentence since.
        agents = agents.replace("and seven validated, atomic", "and six validated, atomic")
        agents = re.sub(r"(?m)^\.praukron/praukron module update .*\n", "", agents)
        agents = agents.replace(" A map's research or grilling ticket does not\nclose over a change outside "
                                "`.praukron/`; a grilling ticket closes only on the\nowner's "
                                "`respond <task> GUIDE --confirm`.", "")
        # The help workflow (T-CMD-HELP-01) added one line and tightened wording since.
        agents = re.sub(r"(?m)^- `/pkr-help .*\n", "", agents)
        for new, before in (
            ("# check authority around an edit", "# check authority before and after editing it"),
            ("Use the tool rather than re-deriving", "Use the deterministic tool rather than re-deriving"),
            ("# the packet to start that task", "# the packet needed to start that task"),
        ):
            agents = agents.replace(new, before, 1)
        # The dashboard workflow (T-CMD-DASHBOARD-01) added one line and tightened wording since.
        agents = re.sub(r"(?m)^- `/pkr-dashboard`.*\n|^- `/pkr-dashboard .*\n", "", agents)
        for new, before in (
            ("`.praukron/chronicle/` is the\nproject chronicle", "`.praukron/chronicle/` is this\nrepository's project chronicle"),
            ("or the rest of the chronicle:", "or the rest of `.praukron/chronicle/`:"),
            ("# the packet needed", "# the minimal packet needed"),
            ("Supersede decisions; never overwrite them.", "Supersede decisions instead of overwriting\nthem."),
            ("Research externally when useful\nand permitted", "Research externally when that is\nuseful and permitted"),
            ("Resolve a disagreement by project authority, highest first:",
             "Agents will disagree. Resolve against project authority in this order, highest\nfirst:"),
            ("The goal is not agreement but a decidable disagreement.",
             "The goal is not agreement. The goal is that a disagreement is decidable."),
            ("finish writing when the agent", "finish writing whenever the agent"),
        ):
            agents = agents.replace(new, before, 1)
        # The workflows were named praukron-<name> then (T-PKR-RENAME-01 renamed them).
        agents = agents.replace("pkr-", "praukron-")
        (old / "AGENTS.md").write_bytes(agents.encode("utf-8"))
        self.assertEqual(len(_block(agents).encode()), OLD_BLOCK_BYTES)
        for path in (COMMAND, ".claude/commands/pkr-coordinate.md", ".opencode/commands/pkr-coordinate.md"):
            (old / path).unlink()
        installer = (old / "install.sh").read_text(encoding="utf-8").replace(" coordinate baseline dashboard help;", " baseline;")
        (old / "install.sh").write_bytes(installer.encode("utf-8"))  # no CR on Windows
        upgraded = temp / "upgraded"
        upgraded.mkdir()
        self.install(old, upgraded)
        self.assertIn("never only in a session", (upgraded / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertFalse((upgraded / COMMAND).exists())
        self.install(ROOT, upgraded)
        self.assert_installed(upgraded)


class TestDocs(unittest.TestCase):
    def test_guide_and_changelog_describe_the_change(self) -> None:
        """AC-T-PACKET-SLIM-01-06."""
        guide = " ".join((ROOT / "docs/GUIDE.md").read_text(encoding="utf-8").split())
        self.assertIn("newest handoff section", guide)
        self.assertIn("pkr-coordinate.md", guide)
        # The fragment until a release assembles it, then the changelog itself.
        fragments = " ".join(" ".join(p.read_text(encoding="utf-8").split())
                             for p in [*(ROOT / "changelog.d").glob("*.md"), ROOT / "CHANGELOG.md"])
        self.assertIn("newest handoff section", fragments)
        # Released sections keep the name the workflow had then.
        self.assertIn("praukron-coordinate.md", fragments)


if __name__ == "__main__":
    unittest.main()
