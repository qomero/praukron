"""The handoff write keeps one working section and rolls the older ones into
the archive (AC-T-HANDOFF-ROLL-01)."""

from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, archive, cli, compile as compiler, handoff, mutate, retrieve  # noqa: E402
from test_archive_large import COORDINATION, HANDOFF, LargeArchiveCase, code, reference, responses_text  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NEW = "## CHECKPOINT 2026-12-05 10:00: next\n\nT-TWO is next; run the suite.\n\n"


def section(at: str, title: str, body: str) -> str:
    return f"## CHECKPOINT {at}: {title}\n\n{body}\n\n"


class HandoffCase(LargeArchiveCase):
    def setUp(self):
        super().setUp()
        self.write("HANDOFF.md", HANDOFF)
        self.handoff = self.authority / "HANDOFF.md"

    def set(self, payload, *extra):
        """Run `praukron handoff set` as an agent would: one JSON line, no phase, no owner."""
        source = self.root / "payload.json"
        source.write_text(json.dumps(payload), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code_ = cli.main(["-C", str(self.root), "handoff", "set", "--input", str(source), *extra])
        source.unlink()
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(len(out.getvalue().splitlines()), 1)
        return code_, json.loads(out.getvalue())

    def roll(self, at, title, body):
        code_, result = self.set({"title": title, "body": body, "at": at})
        self.assertEqual(code_, 0, result)
        self.assertTrue(result["written"] and result["refreshed"], result)
        return result

    def chronicle(self):
        """Every chronicle file, byte for byte, generated index included."""
        return {p.relative_to(self.authority).as_posix(): p.read_bytes()
                for p in sorted(self.authority.rglob("*")) if p.is_file()}


class TestOneSection(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-01."""

    def test_the_new_section_is_the_only_working_one_and_the_older_ones_move_verbatim(self):
        self.write("COORDINATION.md", COORDINATION)
        self.write("CODE.md", code(reference("T-ONE", 1, "src/one.py")))
        self.write("RESPONSES.md", responses_text((1, "T-ONE", "GUIDE", "Go.")))
        old = [text for _, text in analytics.handoff_sections(HANDOFF)[1]]
        before = {name: data for name, data in self.files().items() if name != "HANDOFF.md"}
        result = self.roll("2026-12-05 10:00", "next", "T-TWO is next; run the suite.")
        self.assertEqual(result["moved"], 3)
        self.assertEqual(result["archive"], "archive/P-NONE/HANDOFF.md")
        self.assertEqual(self.handoff.read_text(encoding="utf-8"), "# Handoff\n\n" + NEW)
        archived = (self.authority / "archive" / "P-NONE" / "HANDOFF.md").read_text(encoding="utf-8")
        for text in old:
            self.assertIn(text, archived)
        self.assertEqual(archive.handoff_digests(archive.Snapshot.capture(self.authority)),
                         sorted(archive.section_digest(t) for t in [NEW, *old]))
        order = json.loads((self.authority / "archive" / "HANDOFF.order.json").read_text(encoding="utf-8"))
        self.assertEqual(order["sections"], [archive.section_digest(t) for t in [NEW, *old]])
        # No record of any other kind moved: every other file is as it was.
        after = self.files()
        self.assertEqual(set(after) - {"HANDOFF.md"},
                         set(before) | {"archive/P-NONE/HANDOFF.md", "archive/HANDOFF.order.json"})
        self.assertEqual({n: d for n, d in after.items() if n in before}, before)
        self.assertEqual(self.errors(), [])

    def test_a_second_write_moves_the_previous_section_and_keeps_one(self):
        self.roll("2026-12-05 10:00", "next", "T-TWO is next; run the suite.")
        self.roll("2026-12-05 11:00", "later", "T-TWO passed.")
        self.assertEqual(self.handoff.read_text(encoding="utf-8"),
                         "# Handoff\n\n" + section("2026-12-05 11:00", "later", "T-TWO passed."))
        archived = (self.authority / "archive" / "P-NONE" / "HANDOFF.md").read_text(encoding="utf-8")
        self.assertLess(archived.index("10:00: next"), archived.index("2026-12-03: newest"))

    def test_the_template_placeholder_gives_way_to_the_first_section(self):
        (self.authority / "HANDOFF.md").write_bytes((ROOT / "templates/chronicle/HANDOFF.md").read_bytes())
        result = self.roll("2026-12-05 10:00", "first", "Started.")
        self.assertEqual(result["moved"], 0)
        text = self.handoff.read_text(encoding="utf-8")
        self.assertNotIn("No handoff recorded.", text)
        self.assertTrue(text.endswith("belongs in `JOURNAL.md`.\n\n" + section("2026-12-05 10:00", "first", "Started.")))
        self.assertFalse((self.authority / "archive").exists())


class TestRestoreOrder(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-02."""

    def history(self):
        """Sections moved by the write before and after an apply of P1, and one moved by that apply."""
        self.add_phase("P2")
        self.add_task("T-LATER", "M-P2")
        self.roll("2026-12-04 09:00", "a", "First write.")
        self.roll("2026-12-04 10:00", "b", "Second write.")
        # An agent adds a section by hand, as before the write existed: the apply moves the one below it.
        manual = section("2026-12-04 11:00", "by hand", "Added by hand.")
        text = self.handoff.read_text(encoding="utf-8")
        self.handoff.write_text(text.replace("# Handoff\n\n", "# Handoff\n\n" + manual, 1), encoding="utf-8")
        self.apply("P1")
        self.roll("2026-12-04 12:00", "c", "Third write.")
        self.roll("2026-12-04 13:00", "d", "Fourth write.")
        self.assertTrue((self.authority / "archive" / "P1" / "HANDOFF.md").is_file())
        self.assertTrue((self.authority / "archive" / "P-NONE" / "HANDOFF.md").is_file())
        newest_first = [
            section("2026-12-04 13:00", "d", "Fourth write."),
            section("2026-12-04 12:00", "c", "Third write."),
            manual,
            section("2026-12-04 10:00", "b", "Second write."),
            section("2026-12-04 09:00", "a", "First write."),
            *(text for _, text in analytics.handoff_sections(HANDOFF)[1]),
        ]
        return "# Handoff\n\n" + "".join(newest_first)

    def check(self, order):
        original = self.history()
        state = self.chronicle()
        for phase in order:
            self.restore(phase)
        self.assertEqual(self.handoff.read_text(encoding="utf-8"), original)
        self.assertFalse(any((self.authority / "archive").glob("*/HANDOFF.md")))
        self.assertEqual(self.errors(), [])
        return state

    def test_restoring_the_handoff_archive_first_rebuilds_the_file(self):
        self.check(["P-NONE", "P1"])

    def test_restoring_the_phase_archive_first_rebuilds_the_file(self):
        self.check(["P1", "P-NONE"])

    def test_a_later_apply_after_a_partial_restore_keeps_the_order(self):
        original = self.history()
        self.restore("P1")
        self.roll("2026-12-04 14:00", "e", "Fifth write.")
        self.apply("P1")
        self.restore("P-NONE")
        self.restore("P1")
        self.assertEqual(self.handoff.read_text(encoding="utf-8"),
                         original.replace("# Handoff\n\n", "# Handoff\n\n"
                                          + section("2026-12-04 14:00", "e", "Fifth write."), 1))


class TestReads(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-03."""

    def test_moved_sections_stay_reachable_and_the_packet_carries_one_section(self):
        self.roll("2026-12-05 10:00", "next", "T-TWO is next; run the suite.")
        project = compiler.load(self.root)
        report = analytics.report(project)
        pack = retrieve.retrieve(project, report, self.root, "handoff middle")
        self.assertEqual([(i.source, i.text) for i in pack.items],
                         [("archive/P-NONE/HANDOFF.md#CHECKPOINT 2026-12-02: middle",
                           "## CHECKPOINT 2026-12-02: middle\n\n### Detail\n\nT-ONE was closed.\n\n")])
        whole = retrieve.retrieve(project, report, self.root, "whole handoff", budget=0)
        self.assertEqual([i.source for i in whole.items], ["HANDOFF.md", "archive/P-NONE/HANDOFF.md"])
        for heading in ("newest", "middle", "oldest"):
            self.assertIn(heading, whole.items[1].text)
        packet = analytics.context(project, "T-TWO")["handoff"]
        self.assertEqual(packet, ("# Handoff\n\n" + NEW).rstrip("\n"))
        for heading in ("2026-12-03: newest", "2026-12-02: middle", "2026-12-01: oldest", "Older sections"):
            self.assertNotIn(heading, packet)


class TestRefusals(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-04."""

    def refused(self, payload, code_, *extra):
        before = self.chronicle()
        status, result = self.set(payload, *extra)
        self.assertEqual(status, 1, result)
        self.assertFalse(result["ok"])
        self.assertFalse(result["written"])
        self.assertEqual(result["error"]["code"], code_, result)
        self.assertTrue(result["error"]["message"])
        self.assertIn("title", result["error"]["example"])
        self.assertIn("body", result["error"]["example"])
        self.assertEqual(self.chronicle(), before)
        self.assertFalse((self.root / ".praukron" / "recovery").exists())
        return result

    def test_empty_text_is_refused(self):
        self.refused({"title": "next", "body": ""}, "invalid-value")
        self.refused({"title": "next", "body": " \n\n "}, "empty-body")
        self.refused({"title": " ", "body": "Text."}, "invalid-title")

    def test_a_section_identical_to_the_newest_is_refused(self):
        self.roll("2026-12-05 10:00", "next", "T-TWO is next; run the suite.")
        result = self.refused({"title": "next", "body": "T-TWO is next; run the suite.",
                               "at": "2026-12-05 10:00"}, "duplicate-section")
        self.assertIn("already", result["error"]["message"])

    def test_input_that_fails_validation_is_refused(self):
        self.refused({"title": "next", "body": "Text.", "phase": "P1"}, "unknown-field")
        self.refused({"title": "next"}, "missing-field")
        self.refused({"title": "next", "body": "Text.", "at": "today"}, "invalid-time")
        self.refused({"title": "next", "body": "## Not allowed\n\nText."}, "invalid-body")
        self.refused({"title": "two\nlines", "body": "Text."}, "invalid-title")

    def test_a_failure_in_the_middle_of_the_write_leaves_every_file_as_it_was(self):
        calls = []
        real = mutate._replace

        def fail_second(path, data):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("disk full")
            real(path, data)

        with mock.patch("praukron.mutate._replace", side_effect=fail_second):
            result = self.refused({"title": "next", "body": "Text.", "at": "2026-12-05 10:00"}, "write-failed")
        self.assertGreaterEqual(len(calls), 2)
        self.assertIn("disk full", result["error"]["message"])
        self.assertFalse((self.authority / "archive").exists())

    def test_a_failed_read_back_undoes_the_write(self):
        # The write reads its sections back before it commits; a difference undoes it.
        before = self.chronicle()
        original = mutate.transaction

        def corrupt_check(root, operation, prepare, **kwargs):
            def wrapped(project):
                plan = prepare(project)
                plan.check = lambda: (_ for _ in ()).throw(mutate.WriteError("write-failed", "read back differs"))
                return plan
            return original(root, operation, wrapped, **kwargs)

        with mock.patch("praukron.mutate.transaction", side_effect=corrupt_check):
            status, result = self.set({"title": "next", "body": "Text.", "at": "2026-12-05 10:00"})
        self.assertEqual(status, 1)
        self.assertEqual(result["error"]["code"], "write-failed")
        self.assertEqual(self.chronicle(), before)

    def test_success_needs_no_phase_and_no_owner(self):
        with mock.patch("praukron.respond.identity", side_effect=AssertionError("owner asked")):
            status, result = self.set({"title": "next", "body": "Text.", "at": "2026-12-05 10:00"})
        self.assertEqual(status, 0, result)
        self.assertTrue(result["written"])
        self.assertNotIn("phase", handoff.SCHEMA["properties"])

    def test_dry_run_writes_nothing(self):
        before = self.chronicle()
        status, result = self.set({"title": "next", "body": "Text.", "at": "2026-12-05 10:00"}, "--dry-run")
        self.assertEqual(status, 0, result)
        self.assertTrue(result["dryRun"])
        self.assertEqual({w["file"] for w in result["wouldWrite"]},
                         {"HANDOFF.md", "archive/P-NONE/HANDOFF.md", "archive/HANDOFF.order.json"})
        self.assertEqual(self.chronicle(), before)

    def test_other_writes_still_cannot_change_the_archive(self):
        self.roll("2026-12-05 10:00", "next", "Text.")
        target = self.authority / "archive" / "P-NONE" / "HANDOFF.md"
        result = mutate.transaction(self.root, "journal.append",
                                    lambda project: mutate.Plan({target: b"# x\n"}, "x", "HANDOFF.md#x"))
        self.assertEqual(result["error"]["code"], "archived-record")
        # The handoff write itself may touch only its two archive files.
        other = self.authority / "archive" / "P-NONE" / "TASKS.md"
        result = mutate.transaction(self.root, "handoff.set", lambda project: mutate.Plan(
            {other: b"# x\n"}, "x", "HANDOFF.md#x", rolls_handoff=True))
        self.assertEqual(result["error"]["code"], "archived-record")
        self.assertFalse(other.exists())


class TestDocuments(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-05."""

    def test_workflows_and_documents_describe_the_write(self):
        checkpoint = (ROOT / ".praukron/commands/pkr-checkpoint.md").read_text(encoding="utf-8")
        self.assertIn("praukron handoff set --input -", checkpoint)
        self.assertNotIn("Rewrite `HANDOFF.md`", checkpoint)
        resume = (ROOT / ".praukron/commands/pkr-resume.md").read_text(encoding="utf-8")
        self.assertIn("handoff set", resume)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("eight validated, atomic structured writes", agents)
        self.assertIn(".praukron/praukron handoff set --input -", agents)
        self.assertIn("handoff set", agents[agents.index("Minimal payloads"):])
        for name in ("docs/SPEC.md", "docs/GUIDE.md", "README.md"):
            self.assertIn("handoff set", (ROOT / name).read_text(encoding="utf-8"), name)
        self.assertIn("instead of editing `HANDOFF.md`", checkpoint)

    def test_reads_refreshes_and_an_upgrade_keep_the_handoff_until_the_write_runs(self):
        before = self.handoff.read_bytes()
        for command in (["compile"], ["graph"], ["validate"], ["status"], ["context", "T-TWO"],
                        ["retrieve", "whole handoff"]):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                cli.main(["-C", str(self.root), *command])
            self.assertEqual(self.handoff.read_bytes(), before, command)
        self.assertFalse((self.authority / "archive").exists())
        self.roll("2026-12-05 10:00", "next", "Text.")
        self.assertNotEqual(self.handoff.read_bytes(), before)


class TestSize(HandoffCase):
    """AC-T-HANDOFF-ROLL-01-06: a handoff of 86 sections and about 235,000 bytes."""

    def fixture(self) -> str:
        sections = []
        for number in range(86, 0, -1):
            day, hour = divmod(number, 10)
            heading = (f"## CHECKPOINT 2026-11-{day + 1:02d} {hour + 8:02d}:{number % 60:02d}: "
                       f"checkpoint {number}; two builders run and the coordinator waits for their pull "
                       f"requests on T-TWO")
            line = f"Checkpoint {number} on T-TWO: what is true now, what is not done, and the next action. "
            body = (line * 40)[:2560].rstrip()
            sections.append(f"{heading}\n\nThis section wins over the one below it.\n\n{body}\n\n")
        return "# Handoff\n\n" + "".join(sections)

    def test_one_write_cuts_the_working_file_and_the_packet_below_a_tenth(self):
        text = self.fixture()
        self.write("HANDOFF.md", text)
        sections = analytics.handoff_sections(text)[1]
        self.assertEqual(len(sections), 86)
        self.assertTrue(230_000 <= len(text.encode("utf-8")) <= 240_000, len(text.encode("utf-8")))
        file_before = self.handoff.stat().st_size
        packet_before = len(analytics.context(compiler.load(self.root), "T-TWO")["handoff"].encode("utf-8"))
        body = ("T-TWO is WIP on branch two. True now: the parser is done and its tests pass. Not done: the "
                "writer and its docs. Open: none. Next: write the writer, then run the suite and push.")
        result = self.roll("2026-12-05 16:00", "the parser is done; the writer is next", body)
        self.assertEqual(result["moved"], 86)
        file_after = self.handoff.stat().st_size
        packet_after = len(analytics.context(compiler.load(self.root), "T-TWO")["handoff"].encode("utf-8"))
        print(f"\nhandoff bytes: file {file_before} -> {file_after}; packet {packet_before} -> {packet_after}",
              file=sys.stderr)
        self.assertLess(file_after * 10, file_before)
        self.assertLess(packet_after * 10, packet_before)
        archived = (self.authority / "archive" / "P-NONE" / "HANDOFF.md").read_text(encoding="utf-8")
        for _, section_text in sections:
            self.assertIn(section_text, archived)
