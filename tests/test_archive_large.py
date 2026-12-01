"""Archiving briefs, code references, handoff sections and owner responses, and
the notice that archiving is due (T-ARCH-LARGE-01, T-ARCH-RESPONSES-01)."""

from __future__ import annotations

import io
import re
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import (analytics, archive, cli, codemap, compile as compiler, index, layout,  # noqa: E402
                      mutate, ref, refs, respond, retrieve, validate)
from test_archive_plan import ArchivePlanCase  # noqa: E402

SOURCE = re.compile(r"archive/[A-Za-z0-9.\-]+/")

COORDINATION = (
    "# Coordination\n\n"
    "## CV-01: Rules\n- Status: ACTIVE\n- Roles: all\n\nRun the suite.\n\n"
    "## BR-01: Foundation\n- Task: T-ONE\n- Status: CLOSED\n- Conventions: CV-01\n\nBuild it.\n\n"
    "## BR-02: Held\n- Task: T-HELD\n- Status: ACTIVE\n- Conventions: CV-01\n\nStill running.\n\n"
    "## BR-03: Next\n- Task: T-TWO\n- Status: ACTIVE\n- Conventions: CV-01\n\nBuild on it.\n"
)

HANDOFF = (
    "# Handoff\n\n"
    "## CHECKPOINT 2026-12-03: newest\n\nT-TWO is next.\n\n"
    "## CHECKPOINT 2026-12-02: middle\n\n### Detail\n\nT-ONE was closed.\n\n"
    "## UPDATE 2026-12-01: oldest\n\nStarted.\n"
)


def reference(task: str, number: int, path: str, relation: str = "modifies") -> str:
    return (f"## CR-{task}-{number:02d}: {path}\n- Task: {task}\n- Path: {path}\n"
            f"- Relation: {relation}\n- Scope: observed\n- Verification: unverified\n"
            "- Authorization: not_applicable\n- Source: agent\n- Recorded: 2026-12-01 · agent\n")


def code(*records: str) -> str:
    return "# Code references\n\n" + "\n".join(records)


def responses_text(*entries: tuple[int, str, str, str]) -> str:
    return "# Responses\n\n" + "\n".join(
        f"## R-{n}: {target} {action}\n- By: thien-owner\n- Date: 2026-10-15\n- Via: test\n\n> {text}\n"
        for n, target, action, text in entries)


def unlocated(value):
    """Drop where a record lives: `archive/<phase>/` prefixes in any string."""
    if isinstance(value, dict):
        return {key: unlocated(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [unlocated(item) for item in value]
    return SOURCE.sub("", value) if isinstance(value, str) else value


class LargeArchiveCase(ArchivePlanCase):
    def setUp(self):
        super().setUp()
        self.add_task("T-HELD", "M-FOUNDATION")

    def write(self, name: str, text: str) -> None:
        (self.authority / name).write_text(text, encoding="utf-8")

    def apply(self, phase="P1"):
        plan = archive.preview(self.root, phase)
        code, result = self.run_cli("apply", phase, "--plan", plan.digest)
        self.assertEqual(code, 0, result)
        return result

    def restore(self, phase="P1"):
        code, result = self.run_cli("restore", phase)
        self.assertEqual(code, 0, result)
        return result

    def errors(self):
        return validate.errors(validate.check(compiler.load(self.root)))

    def files(self):
        return {p.relative_to(self.authority).as_posix(): p.read_bytes()
                for p in self.authority.rglob("*") if p.is_file() and p.name != index.FILE}


class TestBriefs(LargeArchiveCase):
    def test_closed_briefs_move_verbatim_conventions_stay_and_an_active_brief_keeps_its_task(self):
        self.write("COORDINATION.md", COORDINATION)
        plan = archive.preview(self.root, "P1")
        self.assertEqual(plan.briefs, ["BR-01"])
        self.assertIn("T-ONE", plan.tasks)
        self.assertNotIn("T-HELD", plan.tasks)
        self.assertIn(("T-HELD", "brief BR-02 is ACTIVE"), plan.kept)
        self.apply()
        working = (self.authority / "COORDINATION.md").read_text(encoding="utf-8")
        archived = (self.authority / "archive" / "P1" / "COORDINATION.md").read_text(encoding="utf-8")
        self.assertIn("## BR-01: Foundation\n- Task: T-ONE\n- Status: CLOSED\n- Conventions: CV-01\n\nBuild it.\n",
                      archived)
        self.assertNotIn("CV-01: Rules", archived)
        self.assertIn("## CV-01: Rules", working)
        self.assertIn("## BR-02: Held", working)
        self.assertNotIn("BR-01", working)
        project = compiler.load(self.root)
        self.assertEqual(project.task("T-HELD").source.file, "TASKS.md")
        self.assertEqual(self.errors(), [])
        self.assertEqual(analytics.context(project, "T-ONE")["brief"]["authority"],
                         "archive/P1/COORDINATION.md#BR-01")
        pack = retrieve.retrieve(project, analytics.report(project), self.root, "BR-01")
        self.assertIn("archive/P1/COORDINATION.md#BR-01", [item.source for item in pack.items])

    def test_a_convention_or_an_active_brief_in_an_archive_is_an_error(self):
        self.write("COORDINATION.md", COORDINATION)
        self.apply()
        path = self.authority / "archive" / "P1" / "COORDINATION.md"
        path.write_text(path.read_text(encoding="utf-8").replace("Status: CLOSED", "Status: ACTIVE")
                        + "\n## CV-09: Moved by hand\n- Status: ACTIVE\n", encoding="utf-8")
        codes = {f.code for f in self.errors()}
        self.assertIn("archived-convention", codes)
        self.assertIn("archived-active-brief", codes)


class TestRestoreInPlace(LargeArchiveCase):
    """A restored record returns to the exact place it stood, even when text
    that is not one of its file's records stands next to it (T-ARCH-RESTORE-JOURNAL-01)."""

    def assert_round_trip(self):
        before = {k: v for k, v in self.files().items() if not k.startswith("archive/")}
        self.apply()
        self.restore()
        after = {k: v for k, v in self.files().items() if not k.startswith("archive/")}
        for name in before:
            self.assertEqual(after.get(name, b"").decode("utf-8"), before[name].decode("utf-8"), name)

    def test_a_level_one_heading_after_a_moved_contract_stays_after_it(self):
        path = self.authority / "ACCEPTANCE.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("## AC-T-TWO", "# Migrated contracts\n\nMoved here by hand.\n\n## AC-T-TWO"),
                        encoding="utf-8")
        self.assert_round_trip()

    def test_a_convention_between_briefs_stays_between_them(self):
        self.write("COORDINATION.md", COORDINATION.replace(
            "## BR-02", "## CV-02: Later rules\n- Status: ACTIVE\n- Roles: all\n\nRead first.\n\n## BR-02"))
        self.assert_round_trip()


class TestReferences(LargeArchiveCase):
    def test_references_move_with_their_task_and_every_reader_answers_as_before(self):
        self.write("CODE.md", code(reference("T-ONE", 1, "src/one.py"), reference("T-ONE", 2, "src/two.py"),
                                   reference("T-TWO", 1, "src/one.py", "reads")))
        before = compiler.load(self.root)

        def reads(project):
            every = compiler.compiled_references(project)
            return unlocated({
                task: {"summary": refs.summary(project, task, every),
                       "packet": analytics.context(project, task)["references"],
                       "lookup": refs.lookup(project, task),
                       "map": codemap.code_map(project, self.root, task, self.root / "absent.db", False)}
                for task in ("T-ONE", "T-TWO")} | {"file": refs.lookup(project, "src/one.py")})

        expected = reads(before)
        plan = archive.preview(self.root, "P1")
        self.assertEqual(plan.references, ["CR-T-ONE-01", "CR-T-ONE-02"])
        self.apply()
        after = compiler.load(self.root)
        self.assertEqual(self.errors(), [])
        self.assertEqual({r.id: r.source.file for r in after.references},
                         {"CR-T-ONE-01": "archive/P1/CODE.md", "CR-T-ONE-02": "archive/P1/CODE.md",
                          "CR-T-TWO-01": "CODE.md"})
        self.assertEqual(reads(after), expected)
        archived = (self.authority / "archive" / "P1" / "CODE.md").read_text(encoding="utf-8")
        self.assertIn(reference("T-ONE", 1, "src/one.py"), archived)
        self.assertIn(reference("T-ONE", 2, "src/two.py"), archived)


class TestHandoff(LargeArchiveCase):
    def test_every_section_but_the_newest_moves_and_retrieve_still_reaches_them(self):
        self.write("HANDOFF.md", HANDOFF)
        before = compiler.load(self.root)
        newest = analytics.handoff_sections(before.handoff)[1][0][1].rstrip("\n")
        packet = analytics.context(before, "T-TWO")["handoff"]
        self.assertTrue(packet.startswith("# Handoff\n\n" + newest))
        plan = archive.preview(self.root, "P1")
        self.assertEqual(plan.handoff, ["CHECKPOINT 2026-12-02: middle", "UPDATE 2026-12-01: oldest"])
        self.apply()
        self.assertEqual((self.authority / "HANDOFF.md").read_text(encoding="utf-8"),
                         "# Handoff\n\n## CHECKPOINT 2026-12-03: newest\n\nT-TWO is next.\n\n")
        archived = (self.authority / "archive" / "P1" / "HANDOFF.md").read_text(encoding="utf-8")
        self.assertIn("## CHECKPOINT 2026-12-02: middle\n\n### Detail\n\nT-ONE was closed.\n", archived)
        self.assertIn("## UPDATE 2026-12-01: oldest\n\nStarted.\n", archived)
        self.assertLess(archived.index("middle"), archived.index("oldest"))
        self.assertTrue((self.authority / "archive" / "HANDOFF.order.json").is_file())
        after = compiler.load(self.root)
        self.assertEqual(self.errors(), [])
        # The packet's handoff keeps the newest section as it was.
        self.assertTrue(analytics.context(after, "T-TWO")["handoff"].startswith("# Handoff\n\n" + newest))
        report = analytics.report(after)
        pack = retrieve.retrieve(after, report, self.root, "handoff middle")
        self.assertEqual([(i.source, i.text) for i in pack.items],
                         [("archive/P1/HANDOFF.md#CHECKPOINT 2026-12-02: middle",
                           "## CHECKPOINT 2026-12-02: middle\n\n### Detail\n\nT-ONE was closed.\n\n")])
        whole = retrieve.retrieve(after, report, self.root, "whole handoff", budget=0)
        self.assertEqual([i.source for i in whole.items], ["HANDOFF.md", "archive/P1/HANDOFF.md"])
        self.assertIn("UPDATE 2026-12-01: oldest", whole.items[1].text)

    def test_handoff_sections_keep_their_order_across_two_applies_and_any_restore_order(self):
        self.add_phase("P2")
        self.add_task("T-LATER", "M-P2")
        self.write("HANDOFF.md", HANDOFF)
        self.apply("P1")
        path = self.authority / "HANDOFF.md"
        path.write_text("# Handoff\n\n## CHECKPOINT 2026-12-04: after\n\nMore.\n\n"
                        + path.read_text(encoding="utf-8").removeprefix("# Handoff\n\n"), encoding="utf-8")
        self.apply("P2")
        self.assertEqual(path.read_text(encoding="utf-8"),
                         "# Handoff\n\n## CHECKPOINT 2026-12-04: after\n\nMore.\n\n")
        # Restore the earlier apply first: its sections go after the newer ones still archived.
        self.restore("P1")
        self.restore("P2")
        self.assertEqual(path.read_text(encoding="utf-8"),
                         "# Handoff\n\n## CHECKPOINT 2026-12-04: after\n\nMore.\n\n"
                         + HANDOFF.removeprefix("# Handoff\n\n"))
        self.assertEqual(self.errors(), [])


class TestRestoreAndFailure(LargeArchiveCase):
    def setUp(self):
        super().setUp()
        self.write("COORDINATION.md", COORDINATION)
        self.write("CODE.md", code(reference("T-ONE", 1, "src/one.py"), reference("T-TWO", 1, "src/two.py")))
        self.write("HANDOFF.md", HANDOFF)

    def test_restore_returns_briefs_references_and_handoff_sections(self):
        before, records = self.files(), archive._followers(compiler.load(self.root))
        self.apply()
        self.assertTrue({"archive/P1/COORDINATION.md", "archive/P1/CODE.md", "archive/P1/HANDOFF.md"}
                        <= set(self.files()))
        self.restore()
        self.assertEqual(self.errors(), [])
        after = self.files()
        project = compiler.load(self.root)
        self.assertEqual(archive._followers(project), records)
        self.assertTrue(all(r.source.file == "CODE.md" for r in project.references))
        self.assertTrue(all(b.source.file == "COORDINATION.md" for b in project.briefs))
        # Handoff sections return in their order, byte for byte; briefs and
        # references return to the end of their files, as tasks do.
        self.assertEqual(after["HANDOFF.md"], before["HANDOFF.md"])
        self.assertFalse(any(name.startswith("archive/P1/") for name in after))

    def test_an_apply_that_fails_part_way_moves_nothing(self):
        before = self.files()
        plan = archive.preview(self.root, "P1")
        real = archive._replace
        calls = []

        def failing(path, data):
            calls.append(path)
            if len(calls) == 4:
                raise OSError("disk full")
            return real(path, data)

        with mock.patch.object(archive, "_replace", side_effect=failing):
            with self.assertRaises(OSError):
                archive.archive(self.root, "P1", digest=plan.digest)
        self.assertGreaterEqual(len(calls), 4)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.errors(), [])


class TestImmutability(LargeArchiveCase):
    def test_writes_to_archived_records_are_refused_and_ids_stay_unique(self):
        self.write("COORDINATION.md", COORDINATION)
        self.write("CODE.md", code(reference("T-ONE", 1, "src/one.py"), reference("T-ONE", 2, "src/two.py")))
        self.write("HANDOFF.md", HANDOFF)
        self.write("RESPONSES.md", "# Responses\n\n## R-1: T-ONE GUIDE\n- By: thien-owner\n"
                   "- Date: 2026-12-01\n- Via: test\n\n> Keep it small.\n")
        self.apply()
        project = compiler.load(self.root)
        revision = mutate.record_revision(self.root, project.references[0].source)
        refused = ref.set_reference(self.root, {"id": "CR-T-ONE-01", "expectRevision": revision,
                                                "set": {"verification": "verified"}, "recordedBy": "agent"})
        self.assertFalse(refused["ok"])
        self.assertEqual(refused["error"]["code"], "archived-record")
        for name in ("COORDINATION.md", "CODE.md", "HANDOFF.md", "RESPONSES.md"):
            path = self.authority / "archive" / "P1" / name

            def prepare(_project, path=path):
                return mutate.Plan({path: path.read_bytes() + b"\nedited\n"}, "BR-01", "COORDINATION.md#BR-01")

            with self.subTest(name=name):
                result = mutate.transaction(self.root, "test.write", prepare)
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "archived-record")
        added = ref.add(self.root, {"task": "T-ONE", "title": "src/three.py", "path": "src/three.py",
                                    "relation": "modifies", "scope": "observed", "source": "agent",
                                    "recordedBy": "agent"})
        self.assertTrue(added["ok"], added)
        self.assertEqual(added["recordId"], "CR-T-ONE-03")
        ids = respond.append(self.root, [respond.Item("T-TWO", "GUIDE", "Next.")], recompile=False)
        self.assertEqual(ids, ["R-2"])
        project = compiler.load(self.root)
        for records in (project.references, project.responses, project.briefs):
            identifiers = [record.id for record in records]
            self.assertEqual(len(identifiers), len(set(identifiers)))
        self.assertEqual(self.errors(), [])


class TestNotice(LargeArchiveCase):
    def status(self):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["-C", str(self.root), "status"]), 0)
        return out.getvalue()

    def test_status_and_index_name_the_file_size_and_command_only_when_due(self):
        self.write("CODE.md", code(*(reference("T-ONE", n, f"src/file{n}.py") for n in range(1, 30))))
        size = (self.authority / "CODE.md").stat().st_size
        before = self.files()
        with mock.patch.object(archive, "NOTICE_BYTES", 1000):
            project = compiler.load(self.root)
            due = {d.file: d for d in archive.due(project, self.root)}
            self.assertIn("CODE.md", due)
            self.assertEqual(due["CODE.md"].size, size)
            self.assertEqual(due["CODE.md"].command, "praukron archive plan P1")
            line = f"CODE.md is {size:,} bytes"
            self.assertIn(line, self.status())
            rendered = index.render(project, analytics.report(project), self.root)
            self.assertIn("## Archive due", rendered)
            self.assertIn(line, rendered)
            self.assertIn("`praukron archive plan P1`", rendered)
            # Nothing eligible: T-ONE is not DONE, so its references stay.
            self.rewrite("TASKS.md", "## T-ONE: Lay the foundation\n- Status: DONE",
                         "## T-ONE: Lay the foundation\n- Status: WIP")
            project = compiler.load(self.root)
            self.assertNotIn("CODE.md", {d.file for d in archive.due(project, self.root)})
            self.assertNotIn("CODE.md is", self.status())
            self.rewrite("TASKS.md", "- Status: WIP", "- Status: DONE")
        # Under the threshold: no notice at all.
        project = compiler.load(self.root)
        self.assertEqual(archive.due(project, self.root), [])
        self.assertNotIn("Archive due", self.status())
        self.assertNotIn("## Archive due", index.render(project, analytics.report(project), self.root))
        # No command moved a record.
        self.assertEqual(self.files(), before)
        self.assertFalse((self.authority / "archive").exists())

    def test_the_threshold_is_documented(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(archive.NOTICE_BYTES, 262144)
        for doc in ("docs/SPEC.md", "docs/GUIDE.md"):
            self.assertIn("262,144", (root / doc).read_text(encoding="utf-8"), doc)


class TestAdrStay(LargeArchiveCase):
    def test_apply_and_restore_leave_every_adr_byte_for_byte(self):
        self.write("COORDINATION.md", COORDINATION)
        self.write("HANDOFF.md", HANDOFF)
        self.write("RESPONSES.md", "# Responses\n\n## R-1: T-TWO GUIDE\n- By: thien-owner\n"
                   "- Date: 2026-12-01\n- Via: test\n\n> Not yet.\n")

        def adrs():
            return {p.name: p.read_bytes() for p in (self.authority / "ADR").iterdir()}

        before, responses = adrs(), (self.authority / "RESPONSES.md").read_bytes()
        self.apply()
        self.assertEqual(adrs(), before)
        # No response answers a record that moved, so RESPONSES.md is untouched too.
        self.assertEqual((self.authority / "RESPONSES.md").read_bytes(), responses)
        self.restore()
        self.assertEqual(adrs(), before)
        self.assertEqual((self.authority / "RESPONSES.md").read_bytes(), responses)


class TestShrink(LargeArchiveCase):
    def test_files_mostly_closed_work_shrink_by_seventy_percent_and_open_context_holds(self):
        long = "Detail of closed work. " * 20
        briefs = "".join(f"## BR-{n:02d}: Closed {n}\n- Task: T-ONE\n- Status: CLOSED\n- Conventions: CV-01\n\n"
                         f"{long}\n\n" for n in range(1, 20))
        self.write("COORDINATION.md", "# Coordination\n\n## CV-01: Rules\n- Status: ACTIVE\n- Roles: all\n\n"
                   + briefs + "## BR-90: Open\n- Task: T-TWO\n- Status: ACTIVE\n- Conventions: CV-01\n\nGo.\n")
        self.write("CODE.md", code(*(reference("T-ONE", n, f"src/closed/module_{n}.py") for n in range(1, 40)),
                                   reference("T-TWO", 1, "src/open.py")))
        sections = "".join(f"## UPDATE 2026-11-{n:02d}: closed work\n\n{long}\n\n" for n in range(20, 0, -1))
        self.write("HANDOFF.md", "# Handoff\n\n## CHECKPOINT 2026-12-01: open\n\nT-TWO is next.\n\n" + sections)
        sizes = {name: (self.authority / name).stat().st_size
                 for name in ("COORDINATION.md", "CODE.md", "HANDOFF.md")}
        before = compiler.load(self.root)
        plan = archive.preview(self.root, "P1")
        moved = {name: sum(len((self.authority / name).read_text(encoding="utf-8")[s:e].encode())
                           for c in plan.candidates if c.source == name and c.moves
                           for rule in archive.RECORD_RULES if rule.filename == name
                           for s, e in rule.sections((self.authority / name).read_text(encoding="utf-8"))[c.id])
                 for name in sizes}
        for name, size in sizes.items():
            self.assertGreaterEqual(moved[name] / size, 0.8, name)
        packet = analytics.context(before, "T-TWO")
        self.apply()
        after = compiler.load(self.root)
        for name, size in sizes.items():
            self.assertLessEqual((self.authority / name).stat().st_size, size * 0.3, name)
        reopened = analytics.context(after, "T-TWO")
        newest = "# Handoff\n\n## CHECKPOINT 2026-12-01: open\n\nT-TWO is next."
        self.assertTrue(packet.pop("handoff").startswith(newest))
        self.assertTrue(reopened.pop("handoff").startswith(newest))
        self.assertEqual(reopened, packet)


OWNERS_ADR = ("# ADR-003: Owners\n- Date: 2026-10-09\n- Status: ACCEPTED\n- Authority: owner\n"
              "- Owners: thien-owner\n- Decision: The owner is the GitHub user thien-owner.\n")


class TestResponses(LargeArchiveCase):
    def responses(self, *entries: tuple[int, str, str, str]) -> str:
        return responses_text(*entries)

    def test_responses_move_with_their_record_unless_awaiting_and_restore_in_number_order(self):
        self.add_task("T-CLOSED", "M-FOUNDATION")
        self.write_lifecycle_records()
        self.write("RESPONSES.md", self.responses(
            (1, "A-CLOSED", "CONFIRM", "Confirmed."), (2, "T-TWO", "GUIDE", "Open work."),
            (3, "T-ONE", "GUIDE", "Closed work."), (4, "A-OPEN", "GUIDE", "Still open.")))
        original = (self.authority / "RESPONSES.md").read_bytes()
        plan = archive.preview(self.root, "P1")
        self.assertEqual(plan.responses, ["R-1", "R-3"])
        reasons = {c.id: c.reason for c in plan.candidates if c.kind == "response"}
        self.assertEqual(reasons["R-2"], "T-TWO stays in the working files")
        self.apply()
        project = compiler.load(self.root)
        self.assertEqual({r.id: r.source.file for r in project.responses},
                         {"R-1": "archive/P1/RESPONSES.md", "R-2": "RESPONSES.md",
                          "R-3": "archive/P1/RESPONSES.md", "R-4": "RESPONSES.md"})
        self.assertIn("## R-3: T-ONE GUIDE\n- By: thien-owner\n- Date: 2026-10-15\n- Via: test\n\n> Closed work.\n",
                      (self.authority / "archive" / "P1" / "RESPONSES.md").read_text(encoding="utf-8"))
        self.assertEqual(self.errors(), [])
        # A response that awaits reconciliation stays, even when its record is archived.
        ids = respond.append(self.root, [respond.Item("A-CLOSED", "REJECT", "Restore it.")],
                             date="2026-10-16", recompile=False)
        self.assertEqual(ids, ["R-5"])
        candidates = {c.id: c for c in archive.preview(self.root, "P1").candidates}
        self.assertEqual(candidates["R-5"].reason, "it awaits reconciliation")
        # Restore returns responses in number order, byte for byte.
        response = (self.authority / "RESPONSES.md")
        response.write_bytes(response.read_bytes().split(b"\n## R-5")[0])
        self.restore()
        self.assertEqual(response.read_bytes(), original)
        self.assertEqual(self.errors(), [])

    def test_numbers_continue_past_the_archive_and_archived_responses_cannot_change(self):
        self.write("RESPONSES.md", self.responses((1, "T-TWO", "GUIDE", "Open."), (7, "T-ONE", "GUIDE", "Closed.")))
        self.apply()
        self.assertEqual(respond.append(self.root, [respond.Item("T-TWO", "GUIDE", "More.")], recompile=False),
                         ["R-8"])
        project = compiler.load(self.root)
        self.assertEqual(sorted(r.id for r in project.responses), ["R-1", "R-7", "R-8"])
        path = self.authority / "archive" / "P1" / "RESPONSES.md"
        result = mutate.transaction(self.root, "test.write", lambda _p: mutate.Plan(
            {path: path.read_bytes().replace(b"Closed.", b"Changed.")}, "R-7", "RESPONSES.md#R-7"))
        self.assertEqual(result["error"]["code"], "archived-record")
        # Every write command that edits an archived record goes through the same guard.
        with self.assertRaises(mutate.WriteError):
            mutate.ensure_mutable(project.responses[0].source)

    def test_owner_verification_reads_the_same_after_its_response_is_archived(self):
        self.rewrite("TASKS.md", "## T-ONE: Lay the foundation\n- Status: DONE\n- Module: M-FOUNDATION\n"
                     "- Validation: SYNTHETIC",
                     "## T-ONE: Lay the foundation\n- Status: DONE\n- Module: M-FOUNDATION\n"
                     "- Authority: owner\n- Validation: HUMAN_VERIFIED")
        self.write("ADR/ADR-003.md", OWNERS_ADR)
        self.write("RESPONSES.md", self.responses((1, "T-ONE", "VERIFY", "Checked by hand.")))
        before = compiler.load(self.root)
        self.assertEqual(validate.errors(validate.check(before)), [])

        def reads(project):
            report = analytics.report(project)
            data = compiler.as_json(project)
            explained = analytics.explain(project, "T-ONE")
            packet = analytics.context(project, "T-ONE")
            packet["task"].pop("closability")
            pack = retrieve.retrieve(project, report, self.root, "T-ONE", budget=0)
            return unlocated({
                "verified": [r.id for r in project.verified_by_owner("T-ONE")],
                "explain": explained, "context": packet,
                "retrieve": sorted((i.kind, i.id, i.source, i.text.rstrip()) for i in pack.items
                                   if i.kind == "RESPONSE"),
                "dashboard": [r for r in data["responses"]],
                "findings": sorted(f.code for f in validate.check(project)),
            })

        expected = reads(before)
        self.assertEqual(expected["verified"], ["R-1"])
        self.assertTrue(expected["retrieve"])
        self.apply()
        after = compiler.load(self.root)
        self.assertEqual(after.responses[0].source.file, "archive/P1/RESPONSES.md")
        self.assertEqual(reads(after), expected)


class TestLineEndings(LargeArchiveCase):
    def test_crlf_handoff_responses_briefs_and_references_round_trip_byte_for_byte(self):
        crlf = {
            "HANDOFF.md": HANDOFF,
            "RESPONSES.md": responses_text((1, "T-ONE", "GUIDE", "Closed."), (2, "T-TWO", "GUIDE", "Open."),
                                           (3, "T-ONE", "GUIDE", "More.")),
            "COORDINATION.md": COORDINATION,
            "CODE.md": code(reference("T-ONE", 1, "src/one.py"), reference("T-TWO", 1, "src/two.py")),
        }
        for name, text in crlf.items():
            (self.authority / name).write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        before = {name: (self.authority / name).read_bytes() for name in crlf}
        self.apply()
        for path in (self.authority / "archive" / "P1").iterdir():
            if path.name in crlf:
                data = path.read_bytes()
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""), path.name)
        self.assertEqual(self.errors(), [])
        self.restore()
        for name in ("HANDOFF.md", "RESPONSES.md"):
            self.assertEqual((self.authority / name).read_bytes(), before[name], name)
        self.assertEqual(self.errors(), [])
