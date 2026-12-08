"""Maps and tickets: a module marked `Map: wayfinder`, its view, dependency
wiring, module fields, ticket types and the close refusals (AC-T-WF-EPIST-01).

Every test builds its own temporary project; the Git ones their own repository.
"""

from __future__ import annotations

import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import (  # noqa: E402
    analytics, batch, cli, compile as compiler, layout, module_update, mutate, respond, task, task_update, validate,
)
from praukron.model import TYPED_VIA  # noqa: E402
from test_praukron import build_fixture  # noqa: E402
from test_scope_capture import ScopeCase  # noqa: E402

BASELINE = Path(__file__).resolve().parent / "data" / "map-baseline.json"

MAP = """
## M-MAP — Discovery map
- Phase: P-NONE
- Outcome: We know what to build.
- Map: wayfinder
- Notes: Read the audit first.
- Not yet specified: How exports are versioned.
"""


def ticket(task_id: str, status: str, kind: str | None = None, deps: str = "none", extra: str = "") -> str:
    lines = [f"## {task_id}: Ticket {task_id}", f"- Status: {status}", "- Module: M-MAP", "- Domain: execution"]
    if kind in ("prototype", "task"):
        lines.append("- Authority: owner")
    if kind:
        lines.append(f"- Ticket: {kind}")
    lines += ["- Validation: UNTESTED", f"- Dependencies: {deps}", "- Owner: unassigned",
              f"- AC: AC-{task_id}", "- Evidence: —", "- Governed by: none"]
    return "\n" + "\n".join(lines) + "\n" + extra


TICKETS = (
    ticket("T-MA", "DONE", "research").replace("- Evidence: —", "- Evidence: Read three sources.")
    .replace("- Governed by: none", "- Governed by: ADR-001")
    + ticket("T-MB", "TODO", "research", "T-MA")
    + ticket("T-MC", "TODO", "prototype")
    + ticket("T-MD", "TODO", "grilling", "T-MB")
    + ticket("T-ME", "WIP", "research").replace("- Owner: unassigned", "- Owner: agent-one\n- Claimed: 2026-12-01")
    + ticket("T-MF", "WITHDRAWN", "research").replace("- Governed by: none", "- Governed by: none\n- Withdrawn by: ADR-001")
    + ticket("T-MG", "BLOCKED", "research")
    + ticket("T-MH", "TODO", "research", "T-MA")
)


def contracts(*ids: str, state: str = "NOT_RUN") -> str:
    return "".join(f"\n## AC-{i} — Ticket {i}\n\n- `AC-{i}-01` — Given a question, When it is answered, Then it is "
                   f"recorded.\n  `INSPECTION` · `{state}`\n" for i in ids)


def add_map(root: Path, tickets: str = TICKETS, criteria: str = "NOT_RUN") -> None:
    authority = root / layout.AUTHORITY_DIR
    # newline="\n": the fixture is LF, and text mode on Windows would add CRs.
    with open(authority / "MODULES.md", "a", encoding="utf-8", newline="\n") as out:
        out.write(MAP)
    with open(authority / "TASKS.md", "a", encoding="utf-8", newline="\n") as out:
        out.write(tickets)
    ids = [line.split(":")[0][3:] for line in tickets.splitlines() if line.startswith("## T-")]
    with open(authority / "ACCEPTANCE.md", "a", encoding="utf-8", newline="\n") as out:
        out.write(contracts(*ids, state=criteria))


def revision(root: Path, project, record_id: str) -> str:
    record = project.task(record_id) or project.module(record_id)
    return mutate.record_revision(root, record.source)


class MapCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-map-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "fixture")
        self.authority = self.root / layout.AUTHORITY_DIR

    def load(self):
        return compiler.load(self.root)

    def run_cli(self, *args: str, stdin: str = "", tty: bool = False,
                answers: tuple[str, ...] = ()) -> tuple[int, str, str]:
        out, err, stream = io.StringIO(), io.StringIO(), io.StringIO(stdin)
        with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", stream), \
                mock.patch.object(stream, "isatty", return_value=tty), \
                mock.patch.object(out, "isatty", return_value=tty), \
                mock.patch("builtins.input", side_effect=list(answers)), \
                mock.patch("praukron.respond.identity", return_value="the-owner"):
            code = cli.main(["-C", str(self.root), *args])
        return code, out.getvalue(), err.getvalue()


class TestModuleView(MapCase):
    """AC-T-WF-EPIST-01-01, -02."""

    def test_view_lists_every_state_by_the_global_ready_rule(self) -> None:
        add_map(self.root)
        project = self.load()
        view = analytics.module_view(project, "M-MAP")
        self.assertEqual(view["module"]["outcome"], "We know what to build.")
        self.assertEqual(view["module"]["notes"], "Read the audit first.")
        self.assertEqual(view["module"]["notYetSpecified"], "How exports are versioned.")
        self.assertEqual(view["module"]["map"], "wayfinder")
        # Frontier: TODO tickets whose dependencies are all DONE, by id, owner-held ones marked.
        self.assertEqual([(t["id"], t["actor"]) for t in view["frontier"]],
                         [("T-MB", "agent"), ("T-MC", "owner"), ("T-MH", "agent")])
        global_ready = analytics.report(project).ready
        self.assertEqual([t["id"] for t in view["frontier"]],
                         sorted(t for t in global_ready if project.task(t).module == "M-MAP"))
        self.assertEqual([(t["id"], t["owner"], t["claimed"]) for t in view["claimed"]],
                         [("T-ME", "agent-one", "2026-12-01")])
        self.assertEqual([(t["id"], t["blockers"]) for t in view["blocked"]], [("T-MD", ["T-MB"]), ("T-MG", [])])
        self.assertEqual([(t["id"], t["evidence"]) for t in view["resolved"]], [("T-MA", "Read three sources.")])
        self.assertEqual([(t["id"], t["withdrawnBy"]) for t in view["withdrawn"]], [("T-MF", ["ADR-001"])])
        self.assertEqual(view["review"], [])

    def test_cli_returns_json_and_text(self) -> None:
        add_map(self.root)
        code, out, err = self.run_cli("context", "--module", "M-MAP")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), analytics.module_view(self.load(), "M-MAP"))
        code, text, err = self.run_cli("context", "--module", "M-MAP", "--text")
        self.assertEqual(code, 0, err)
        self.assertIn("Frontier (3):\n  T-MB [research]: Ticket T-MB\n  T-MC [prototype]: Ticket T-MC (owner)\n", text)
        self.assertIn("Withdrawn (1):\n  T-MF [research]: Ticket T-MF — by ADR-001\n", text)
        self.assertIn("Not yet specified: How exports are versioned.\n", text)
        code, _, err = self.run_cli("context", "--module", "M-NONE")
        self.assertEqual(code, 1)
        self.assertIn("No such module", err)

    def test_output_is_identical_each_time_and_without_maps_as_the_release_before(self) -> None:
        add_map(self.root)
        first = [self.run_cli("context", "--module", "M-MAP")[1], self.run_cli("status")[1]]
        second = [self.run_cli("context", "--module", "M-MAP")[1], self.run_cli("status")[1]]
        self.assertEqual(first, second)
        plain = build_fixture(self.dir / "plain" / "fixture")
        project = compiler.load(plain)
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        compiled = compiler.as_json(project)
        self.assertEqual(compiled["modules"], baseline["modules"])
        self.assertEqual(compiled["tasks"], baseline["tasks"])
        self.assertEqual(analytics.report(project).ready, baseline["ready"])
        self.assertEqual(analytics.context(project, None)["ready"], baseline["orientationReady"])
        self.assertEqual(analytics.context(project, "T-TWO")["lineage"], baseline["lineage"])
        self.assertEqual(json.dumps(analytics.module_view(project, "M-FOUNDATION")),
                         json.dumps(analytics.module_view(compiler.load(plain), "M-FOUNDATION")))

    def test_the_global_ready_list_is_unchanged_by_a_map(self) -> None:
        before = analytics.report(self.load()).ready
        add_map(self.root)
        after = analytics.report(self.load()).ready
        self.assertEqual([t for t in after if not t.startswith("T-M")], before)


class TestUnsettledResponses(MapCase):
    """AC-T-WF-FIX-03-01, -02: a map lists owner responses on its closed tickets that nothing cites."""

    def setUp(self) -> None:
        super().setUp()
        add_map(self.root)
        self.before = json.dumps(analytics.module_view(self.load(), "M-MAP"))
        self.before_text = self.run_cli("context", "--module", "M-MAP", "--text")[1]
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            # On a DONE and on a WITHDRAWN ticket: unsettled. On an open ticket: its packet shows it.
            self.done = respond.append(self.root, [respond.Item("T-MA", "GUIDE", "Prefer CSV.")], via="cli",
                                       date="2026-12-02")[0]
            self.withdrawn = respond.append(self.root, [respond.Item("T-MF", "GUIDE", "Drop it.")], via="cli",
                                            date="2026-12-03")[0]
            respond.append(self.root, [respond.Item("T-MB", "GUIDE", "Read the audit.")], via="cli")

    def responses(self) -> list[dict]:
        return analytics.module_view(self.load(), "M-MAP").get("responses", [])

    def test_a_response_on_a_closed_ticket_that_nothing_cites_is_listed(self) -> None:
        self.assertEqual(self.responses(), [
            {"id": self.done, "target": "T-MA", "action": "GUIDE", "date": "2026-12-02", "text": "Prefer CSV."},
            {"id": self.withdrawn, "target": "T-MF", "action": "GUIDE", "date": "2026-12-03", "text": "Drop it."},
        ])
        code, text, err = self.run_cli("context", "--module", "M-MAP", "--text")
        self.assertEqual(code, 0, err)
        self.assertIn(f"Unsettled owner responses (2):\n  {self.done} GUIDE on T-MA (2026-12-02): Prefer CSV.\n", text)
        code, out, err = self.run_cli("context", "--module", "M-MAP")
        self.assertEqual(json.loads(out)["responses"], self.responses())

    def test_a_cited_response_leaves_the_list_and_the_output_is_as_before(self) -> None:
        tasks = self.authority / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "- Evidence: Read three sources.", f"- Evidence: Read three sources; owner guidance {self.done}."),
            encoding="utf-8")
        self.assertEqual([r["id"] for r in self.responses()], [self.withdrawn])
        (self.authority / "ADR" / "ADR-002.md").write_text(
            "# ADR-002: Withdraw the ticket\n- Date: 2026-12-03\n- Status: ACCEPTED\n- Supersedes: none\n"
            f"- Affects: T-MA, T-MF\n- Authority: {self.withdrawn} and {self.done}\n- Context: Not needed.\n"
            "- Decision: Withdraw it.\n", encoding="utf-8")
        self.assertNotIn("responses", analytics.module_view(self.load(), "M-MAP"))
        # With the task's evidence as it was, the ADR alone settles both: the view is as before.
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(f"; owner guidance {self.done}.", "."),
                         encoding="utf-8")
        self.assertEqual(json.dumps(analytics.module_view(self.load(), "M-MAP")), self.before)
        self.assertEqual(self.run_cli("context", "--module", "M-MAP", "--text")[1], self.before_text)

    def test_a_criterion_evidence_cites_a_response(self) -> None:
        acceptance = self.authority / "ACCEPTANCE.md"
        acceptance.write_text(acceptance.read_text(encoding="utf-8").replace(
            "- `AC-T-MA-01` — Given a question, When it is answered, Then it is recorded.\n  `INSPECTION` · `NOT_RUN`\n",
            "- `AC-T-MA-01` — Given a question, When it is answered, Then it is recorded.\n  `INSPECTION` · `PASS`\n"
            f"  - Evidence: as {self.done} says.\n"), encoding="utf-8")
        self.assertEqual([r["id"] for r in self.responses()], [self.withdrawn])

    def test_a_module_without_such_responses_has_no_key(self) -> None:
        self.assertNotIn("responses", analytics.module_view(self.load(), "M-FOUNDATION"))
        code, text, _ = self.run_cli("context", "--module", "M-FOUNDATION", "--text")
        self.assertNotIn("Unsettled owner responses", text)


class TestDependencies(MapCase):
    """AC-T-WF-EPIST-01-03."""

    def update(self, payload: dict) -> dict:
        return task_update.update(self.root, payload)

    def test_each_refusal_has_its_own_code(self) -> None:
        project = self.load()
        two, one = revision(self.root, project, "T-TWO"), revision(self.root, project, "T-ONE")
        before = (self.authority / "TASKS.md").read_bytes()
        cases = {
            "unknown-dependency": {"id": "T-TWO", "expectRevision": two, "addDependencies": ["T-NOPE"]},
            "self-dependency": {"id": "T-TWO", "expectRevision": two, "addDependencies": ["T-TWO"]},
            "dependency-cycle": {"id": "T-TWO", "expectRevision": two, "addDependencies": ["T-THREE"]},
            "stale-revision": {"id": "T-TWO", "expectRevision": "0" * 16, "addDependencies": ["T-ONE"]},
            "dependencies-frozen": {"id": "T-ONE", "expectRevision": one, "addDependencies": ["T-TWO"]},
        }
        for code, payload in cases.items():
            with self.subTest(code=code):
                result = self.update(payload)
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["error"]["code"], code, result)
        self.assertEqual(len(set(cases)), 5)
        self.assertEqual((self.authority / "TASKS.md").read_bytes(), before)

    def test_a_valid_change_writes_only_the_dependencies_line(self) -> None:
        project = self.load()
        before = (self.authority / "TASKS.md").read_text(encoding="utf-8")
        result = self.update({"id": "T-THREE", "expectRevision": revision(self.root, project, "T-THREE"),
                              "addDependencies": ["T-ONE", "T-TWO"]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["alreadyListed"], ["T-TWO"])
        after = (self.authority / "TASKS.md").read_text(encoding="utf-8")
        changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
        self.assertEqual(changed, [("- Dependencies: T-TWO", "- Dependencies: T-TWO, T-ONE")])
        self.assertEqual(len(before.splitlines()), len(after.splitlines()))
        project = self.load()
        result = self.update({"id": "T-THREE", "expectRevision": revision(self.root, project, "T-THREE"),
                              "removeDependencies": ["T-TWO", "T-ONE"]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.load().task("T-THREE").dependencies, [])
        self.assertIn("- Dependencies: none\n", (self.authority / "TASKS.md").read_text(encoding="utf-8"))

    def test_windows_line_endings_are_kept(self) -> None:
        tasks = self.authority / "TASKS.md"
        tasks.write_bytes(tasks.read_bytes().replace(b"\n", b"\r\n"))
        project = self.load()
        result = self.update({"id": "T-THREE", "expectRevision": revision(self.root, project, "T-THREE"),
                              "addDependencies": ["T-ONE"]})
        self.assertTrue(result["ok"], result)
        data = tasks.read_bytes()
        self.assertIn(b"- Dependencies: T-TWO, T-ONE\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_batch_wires_and_refuses_alike(self) -> None:
        project = self.load()
        three = revision(self.root, project, "T-THREE")
        result = batch.apply(self.root, {"operations": [
            {"op": "task update", "id": "T-THREE", "expectRevision": three, "removeDependencies": ["T-TWO"]},
            {"op": "task update", "id": "T-THREE", "expectRevision": three, "addDependencies": ["T-THREE"]}]})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "self-dependency")
        self.assertEqual(self.load().task("T-THREE").dependencies, ["T-TWO"])


class TestModuleFields(MapCase):
    """AC-T-WF-EPIST-01-04."""

    def test_fields_reach_project_json_the_packet_and_the_view(self) -> None:
        add_map(self.root)
        project = self.load()
        module = next(m for m in compiler.as_json(project)["modules"] if m["id"] == "M-MAP")
        self.assertEqual((module["map"], module["notes"], module["notYetSpecified"]),
                         ("wayfinder", "Read the audit first.", "How exports are versioned."))
        for ticket_id in ("T-MA", "T-MB", "T-MD"):
            lineage = analytics.context(project, ticket_id)["lineage"]["module"]
            self.assertEqual((lineage["map"], lineage["notes"], lineage["notYetSpecified"]),
                             ("wayfinder", "Read the audit first.", "How exports are versioned."))
        self.assertEqual(analytics.module_view(project, "M-MAP")["module"]["notes"], "Read the audit first.")
        plain = next(m for m in compiler.as_json(project)["modules"] if m["id"] == "M-FOUNDATION")
        self.assertFalse({"map", "notes", "notYetSpecified"} & set(plain))

    def test_module_update_needs_a_current_revision(self) -> None:
        add_map(self.root)
        project = self.load()
        current = revision(self.root, project, "M-MAP")
        stale = module_update.update(self.root, {"id": "M-MAP", "expectRevision": "0" * 16,
                                                 "set": {"notes": "Overwritten."}})
        self.assertEqual(stale["error"]["code"], "stale-revision")
        self.assertEqual(stale["error"]["currentRevision"], current)
        before = (self.authority / "MODULES.md").read_text(encoding="utf-8")
        done = module_update.update(self.root, {"id": "M-MAP", "expectRevision": current,
                                                "set": {"notes": "Audit read.", "notYetSpecified": "none"}})
        self.assertTrue(done["ok"], done)
        module = self.load().module("M-MAP")
        self.assertEqual((module.notes, module.unspecified), ("Audit read.", None))
        after = (self.authority / "MODULES.md").read_text(encoding="utf-8")
        self.assertEqual([(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b],
                         [("- Notes: Read the audit first.", "- Notes: Audit read."),
                          ("- Not yet specified: How exports are versioned.", "- Not yet specified: none")])
        again = module_update.update(self.root, {"id": "M-MAP", "expectRevision": current,
                                                 "set": {"notes": "Lost update."}})
        self.assertEqual(again["error"]["code"], "stale-revision")

    def test_an_empty_module_update_names_the_module_fields_and_no_task_field(self) -> None:
        add_map(self.root)
        project = self.load()
        payload = {"id": "M-MAP", "expectRevision": revision(self.root, project, "M-MAP"), "set": {}}
        direct = module_update.update(self.root, payload)["error"]
        through_batch = batch.apply(self.root, {"operations": [{"op": "module update", **payload}]})["error"]
        for error in (direct, through_batch):
            self.assertEqual(error["code"], "empty-set")
            for name in ("notes", "notYetSpecified", "Notes", "Not yet specified"):
                self.assertIn(name, error["message"])
            for name in ("status", "owner", "claimed", "evidence", "validation", "addGovernedBy",
                         "addDependencies", "removeDependencies"):
                self.assertNotIn(name, error["message"])
        self.assertEqual(through_batch["message"], direct["message"])

    def test_module_update_adds_a_missing_field_and_runs_in_a_batch(self) -> None:
        project = self.load()
        result = batch.apply(self.root, {"operations": [
            {"op": "module update", "id": "M-UPKEEP", "expectRevision": revision(self.root, project, "M-UPKEEP"),
             "set": {"notYetSpecified": "Who cleans the gutters."}},
            {"op": "journal append", "title": "Fog noted", "body": "One unknown recorded."}]})
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.load().module("M-UPKEEP").unspecified, "Who cleans the gutters.")
        self.assertIn("- Outcome: The site stays usable.\n- Not yet specified: Who cleans the gutters.\n",
                      (self.authority / "MODULES.md").read_text(encoding="utf-8"))

    def test_module_update_from_the_command_line_and_with_windows_line_endings(self) -> None:
        add_map(self.root)
        modules = self.authority / "MODULES.md"
        modules.write_bytes(modules.read_bytes().replace(b"\n", b"\r\n"))
        project = self.load()
        payload = json.dumps({"id": "M-MAP", "expectRevision": revision(self.root, project, "M-MAP"),
                              "set": {"notYetSpecified": "Versioning and retention."}})
        code, out, err = self.run_cli("module", "update", "--input", "-", stdin=payload)
        self.assertEqual(code, 0, out + err)
        data = modules.read_bytes()
        self.assertIn(b"- Not yet specified: Versioning and retention.\r\n", data)
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))
        code, out, _ = self.run_cli("module", "update", "--schema")
        description = json.loads(out)["schema"]["description"]
        self.assertEqual([description.find(p) for p in ("WHEN:", "WHEN NOT:", "RETURNS:", "EXAMPLE:")],
                         sorted(description.find(p) for p in ("WHEN:", "WHEN NOT:", "RETURNS:", "EXAMPLE:")))
        self.assertNotIn(-1, [description.find(p) for p in ("WHEN:", "WHEN NOT:", "RETURNS:", "EXAMPLE:")])

    def test_without_the_fields_the_compile_is_unchanged(self) -> None:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        compiled = compiler.as_json(self.load())
        self.assertEqual(json.dumps(compiled["modules"], sort_keys=True), json.dumps(baseline["modules"], sort_keys=True))
        self.assertEqual(json.dumps(compiled["tasks"], sort_keys=True), json.dumps(baseline["tasks"], sort_keys=True))


class TestTicketType(MapCase):
    """AC-T-WF-EPIST-01-05, -10."""

    def payload(self, task_id: str, kind: str, module: str = "M-MAP", **extra) -> dict:
        return {"id": task_id, "title": "A question", "module": module, "domain": "execution", "dependencies": [],
                "ticket": kind, "contract": {"id": f"AC-{task_id}", "title": "A question", "criteria": [
                    {"text": "Given a question, When answered, Then it is recorded.", "class": "INSPECTION"}]},
                **extra}

    def test_each_type_is_written_and_compiled_on_a_map(self) -> None:
        add_map(self.root, tickets="")
        for n, kind in enumerate(("research", "prototype", "grilling", "task")):
            extra = {"authority": "owner"} if kind in ("prototype", "task") else {}
            result = task.add(self.root, self.payload(f"T-N{n}", kind, **extra))
            self.assertTrue(result["ok"], result)
            self.assertIn(f"- Ticket: {kind}\n", (self.authority / "TASKS.md").read_text(encoding="utf-8"))
            compiled = next(t for t in compiler.as_json(self.load())["tasks"] if t["id"] == f"T-N{n}")
            self.assertEqual(compiled["ticket"], kind)
        self.assertNotIn("ticket", next(t for t in compiler.as_json(self.load())["tasks"] if t["id"] == "T-ONE"))
        self.assertFalse([f for f in validate.check(self.load()) if f.severity == "error"])

    def test_other_values_and_other_modules_are_refused(self) -> None:
        add_map(self.root, tickets="")
        before = (self.authority / "TASKS.md").read_bytes()
        bad = task.add(self.root, self.payload("T-X1", "spike"))
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["error"]["code"], "invalid-value")
        outside = task.add(self.root, self.payload("T-X2", "research", module="M-UPKEEP"))
        self.assertEqual(outside["error"]["code"], "ticket-outside-map")
        self.assertEqual((self.authority / "TASKS.md").read_bytes(), before)

    def test_prototype_and_task_tickets_need_the_owner(self) -> None:
        add_map(self.root, tickets="")
        for kind in ("prototype", "task"):
            refused = task.add(self.root, self.payload(f"T-{kind.upper()}", kind))
            self.assertEqual(refused["error"]["code"], "ticket-needs-owner", refused)
            message = refused["error"]["message"]
            self.assertEqual(message, f"a {kind} ticket may change the repository, so only the owner closes it; "
                                      "include authority owner")
            self.assertEqual((message.count("owner closes"), message.count("authority owner")), (1, 1))
        self.assertTrue(task.add(self.root, self.payload("T-OWNED", "task", authority="owner"))["ok"])
        # With it, no agent write closes the ticket.
        criteria = (self.authority / "ACCEPTANCE.md").read_text(encoding="utf-8").replace(
            "`INSPECTION` · `NOT_RUN`", "`INSPECTION` · `PASS`")
        (self.authority / "ACCEPTANCE.md").write_text(criteria, encoding="utf-8")
        project = self.load()
        closed = task_update.update(self.root, {"id": "T-OWNED", "expectRevision": revision(self.root, project, "T-OWNED"),
                                                "set": {"status": "DONE", "evidence": "built"}})
        self.assertEqual(closed["error"]["code"], "owner-held")

    def test_validate_names_a_hand_written_ticket_out_of_place(self) -> None:
        add_map(self.root, tickets=ticket("T-H1", "TODO", "spike") + ticket("T-H2", "TODO", "research"))
        tasks = self.authority / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "## T-H2: Ticket T-H2\n- Status: TODO\n- Module: M-MAP", "## T-H2: Ticket T-H2\n- Status: TODO\n- Module: M-UPKEEP"),
            encoding="utf-8")
        codes = {f.code for f in validate.check(self.load()) if f.severity == "error"}
        self.assertLessEqual({"invalid-ticket", "ticket-outside-map"}, codes)

    def test_validate_names_a_hand_written_owner_ticket_without_the_owner(self) -> None:
        add_map(self.root, tickets=ticket("T-P1", "TODO", "prototype") + ticket("T-K1", "TODO", "task"))
        self.assertFalse([f for f in validate.check(self.load()) if f.severity == "error"])
        tasks = self.authority / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace("- Authority: owner\n", ""), encoding="utf-8")
        found = sorted(f.where for f in validate.check(self.load()) if f.code == "ticket-needs-owner")
        self.assertEqual(found, ["TASKS.md#T-K1", "TASKS.md#T-P1"])


class TestPlanningClose(ScopeCase):
    """AC-T-WF-EPIST-01-06 (and the typed answer of -11) through task update and batch apply."""

    def setUp(self) -> None:
        super().setUp()
        add_map(self.root, tickets=ticket("T-RS", "TODO", "research") + ticket("T-GR", "TODO", "grilling"),
                criteria="PASS")
        self.repository()

    def project(self):
        return compiler.load(self.root)

    def claim(self, task_id: str) -> None:
        result = task_update.update(self.root, {"id": task_id, "expectRevision": revision(self.root, self.project(), task_id),
                                                "set": {"status": "WIP", "owner": "agent-one"}})
        self.assertTrue(result["ok"], result)
        self.commit(f"claim {task_id}")

    def close(self, task_id: str) -> dict:
        return task_update.update(self.root, {"id": task_id, "expectRevision": revision(self.root, self.project(), task_id),
                                              "set": {"status": "DONE", "evidence": "answered"}})

    def snapshot(self) -> tuple[bytes, bytes | None]:
        return self.tasks.read_bytes(), self.code.read_bytes() if self.code.exists() else None

    def test_a_change_outside_praukron_refuses_the_close_and_names_the_files(self) -> None:
        self.claim("T-RS")
        self.write("src/app.py", "print('two')\n")
        self.write("src/new.py", "x = 1\n")
        self.write(".praukron/evidence/notes.md", "findings\n")
        before = self.snapshot()
        result = self.close("T-RS")
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"]["code"], "ticket-changed-files")
        self.assertEqual(result["error"]["files"], ["src/app.py", "src/new.py"])
        self.assertEqual(self.snapshot(), before)
        through_batch = batch.apply(self.root, {"operations": [
            {"op": "task update", "id": "T-RS", "expectRevision": revision(self.root, self.project(), "T-RS"),
             "set": {"status": "DONE", "evidence": "answered"}}]})
        self.assertEqual(through_batch["error"]["code"], "ticket-changed-files")
        self.assertEqual(self.snapshot(), before)

    def test_a_refused_close_states_its_hint_once_through_batch_as_through_task_update(self) -> None:
        self.claim("T-RS")
        self.claim("T-GR")
        self.write("src/app.py", "print('two')\n")
        for task_id, code in (("T-RS", "ticket-changed-files"), ("T-GR", "grilling-unanswered")):
            with self.subTest(code=code):
                if code == "grilling-unanswered":
                    self.write("src/app.py", "print('one')\n")
                direct = self.close(task_id)["error"]
                through_batch = batch.apply(self.root, {"operations": [
                    {"op": "task update", "id": task_id, "expectRevision": revision(self.root, self.project(), task_id),
                     "set": {"status": "DONE", "evidence": "answered"}}]})["error"]
                self.assertEqual((direct["code"], through_batch["code"]), (code, code))
                hint = mutate.NEXT_STEP[code]
                self.assertEqual(direct["message"].count(hint), 1, direct["message"])
                self.assertEqual(through_batch["message"].count(hint), 1, through_batch["message"])
                self.assertEqual(through_batch["message"], direct["message"])

    def test_with_changes_only_under_praukron_it_closes(self) -> None:
        self.claim("T-RS")
        self.write(".praukron/evidence/notes.md", "findings\n")
        result = self.close("T-RS")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["capture"]["status"], "captured")

    def test_where_the_capture_cannot_run_the_close_is_refused(self) -> None:
        tasks = self.tasks.read_text(encoding="utf-8")
        self.tasks.write_text(tasks.replace("## T-RS: Ticket T-RS\n- Status: TODO", "## T-RS: Ticket T-RS\n- Status: WIP"),
                              encoding="utf-8")
        before = self.snapshot()
        result = self.close("T-RS")
        self.assertEqual(result["error"]["code"], "ticket-capture-unavailable")
        self.assertEqual(self.snapshot(), before)

    def test_an_ordinary_task_closes_as_before_whatever_its_capture_holds(self) -> None:
        self.claim("T-TWO")
        self.write("src/app.py", "print('two')\n")
        result = self.close("T-TWO")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["capture"]["status"], "captured")
        tasks = self.tasks.read_text(encoding="utf-8")
        self.tasks.write_text(tasks.replace("## T-THREE: Finish later\n- Status: TODO",
                                            "## T-THREE: Finish later\n- Status: WIP"), encoding="utf-8")
        result = self.close("T-THREE")
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["capture"]["status"], "skipped")

    def test_a_grilling_ticket_closes_only_on_a_typed_answer(self) -> None:
        self.claim("T-GR")
        refused = self.close("T-GR")
        self.assertEqual(refused["error"]["code"], "grilling-unanswered")
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            respond.append(self.root, [respond.Item("T-GR", "GUIDE", "Use staging.")],
                           via="relayed by agent-one from chat")
            respond.append(self.root, [respond.Item("T-GR", "GUIDE", "Use staging.")], via="cli")
        self.assertEqual(self.close("T-GR")["error"]["code"], "grilling-unanswered")
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            respond.append(self.root, [respond.Item("T-GR", "GUIDE", "Use staging.")], via=TYPED_VIA, typed=True)
        self.write("src/app.py", "print('two')\n")
        self.assertEqual(self.close("T-GR")["error"]["code"], "ticket-changed-files")
        self.write("src/app.py", "print('one')\n")
        closed = self.close("T-GR")
        self.assertTrue(closed["ok"], closed)


class TestTypedAnswer(MapCase):
    """AC-T-WF-EPIST-01-11: only a terminal with typed confirmation produces an answer that counts."""

    def setUp(self) -> None:
        super().setUp()
        add_map(self.root, tickets=ticket("T-GR", "WIP", "grilling"), criteria="PASS")
        propose(self.root)

    def test_no_agent_write_records_the_typed_via(self) -> None:
        responses = self.authority / "RESPONSES.md"
        for via in (TYPED_VIA, "CLI  (terminal, typed confirmation)", "x\n- Via: " + TYPED_VIA):
            with self.subTest(via=via), mock.patch("praukron.respond.identity", return_value="the-owner"):
                with self.assertRaises(respond.RespondError):
                    respond.append(self.root, [respond.Item("T-GR", "GUIDE", "yes")], via=via)
                with self.assertRaises(respond.RespondError):
                    respond.append(self.root, [respond.Item("T-GR", "GUIDE", "yes")], via=via, verify=True)
        self.assertFalse(responses.exists())
        code, _, err = self.run_cli("respond", "T-GR", "guide", "--via", TYPED_VIA, stdin="yes")
        self.assertEqual(code, 1)
        self.assertIn("never relayed or piped", err)
        batch_file = self.dir / "answers.json"
        batch_file.write_text(json.dumps([{"target": "T-GR", "action": "GUIDE", "text": "yes"}]), encoding="utf-8")
        self.assertEqual(self.run_cli("respond", "--batch", str(batch_file), "--via", TYPED_VIA)[0], 1)
        self.assertEqual(self.run_cli("respond", "T-GR", "guide", "--confirm", stdin="yes")[0], 1)
        self.assertFalse(responses.exists())
        self.assertFalse(any(r.typed for r in self.load().responses))

    def test_the_owner_types_and_confirms_at_a_terminal(self) -> None:
        code, _, err = self.run_cli("respond", "T-GR", "guide", "--confirm", tty=True, answers=("Use staging.", "T-GX"))
        self.assertEqual(code, 1)
        self.assertIn("not confirmed", err)
        code, out, err = self.run_cli("respond", "T-GR", "guide", "--confirm", tty=True,
                                      answers=("Use staging.", "T-GR"))
        self.assertEqual(code, 0, err)
        response = self.load().responses[-1]
        self.assertEqual((response.action, response.via, response.text, response.typed),
                         ("GUIDE", TYPED_VIA, "Use staging.", True))
        self.assertFalse([f for f in validate.check(self.load()) if f.severity == "error"])
        self.assertLess(out.index("T-GR: Ticket T-GR"), out.index("Recording the answer"))
        self.assertIn("ADR-002: Answer the ticket\n  Decision: Use staging for every export.\n", out)


PROPOSAL = """# ADR-002: Answer the ticket
- Date: 2026-12-02
- Status: PROPOSED
- Supersedes: none
- Affects: T-GR
- Context: The ticket asks where exports run.
- Decision: Use staging for every export.
"""


def propose(root: Path, text: str = PROPOSAL, name: str = "ADR-002.md") -> None:
    (root / layout.AUTHORITY_DIR / "ADR" / name).write_text(text, encoding="utf-8")


class TestConfirmNeedsClaimAndProposal(MapCase):
    """AC-T-WF-FIX-03-03, -04, -05: the typed confirmation refuses an unclaimed ticket or one with no proposal."""

    def confirm(self, target: str = "T-GR", answers: tuple[str, ...] = ("Use staging.", "T-GR")):
        return self.run_cli("respond", target, "guide", "--confirm", tty=True, answers=answers)

    def assert_nothing_written(self, before: bytes | None) -> None:
        responses = self.authority / "RESPONSES.md"
        self.assertEqual(responses.read_bytes() if responses.exists() else None, before)

    def test_an_unclaimed_ticket_is_refused_before_the_prompt(self) -> None:
        add_map(self.root, tickets=ticket("T-GR", "TODO", "grilling"))
        propose(self.root)
        with mock.patch("builtins.input", side_effect=AssertionError("prompted")):
            code, out, err = self.run_cli("respond", "T-GR", "guide", "--confirm", tty=True)
        self.assertEqual(code, 1)
        self.assertIn("must be claimed first", err)
        self.assertNotIn("Your answer", out)
        self.assert_nothing_written(None)

    def test_a_claimed_ticket_without_a_proposed_adr_is_refused(self) -> None:
        add_map(self.root, tickets=ticket("T-GR", "WIP", "grilling"))
        accepted = PROPOSAL.replace("Status: PROPOSED", "Status: ACCEPTED")
        for text in (None, accepted, PROPOSAL.replace("Affects: T-GR", "Affects: T-GRX")):
            with self.subTest(text=text):
                if text:
                    propose(self.root, text)
                code, out, err = self.confirm(answers=())
                self.assertEqual(code, 1)
                self.assertIn("record the recommended answers as a proposed ADR first", err)
                self.assertNotIn("Recording the answer", out)
                self.assert_nothing_written(None)

    def test_the_owner_reads_the_proposal_then_answers(self) -> None:
        add_map(self.root, tickets=ticket("T-GR", "WIP", "grilling"))
        propose(self.root)
        propose(self.root, "# ADR-003: A second proposal\n- Date: 2026-12-02\n- Status: PROPOSED\n"
                           "- Supersedes: none\n- Affects: T-ONE, T-GR\n- Context: More.\n\n"
                           "## Decision\n\nKeep the export\nversioned.\n", "ADR-003.md")
        code, out, err = self.confirm()
        self.assertEqual(code, 0, err)
        prompt = out.index("Recording the answer")
        for line in ("T-GR: Ticket T-GR\n", "ADR-002: Answer the ticket\n  Decision: Use staging for every export.\n",
                     "ADR-003: A second proposal\n  Decision: Keep the export versioned.\n"):
            self.assertLess(out.index(line), prompt)
        response = self.load().responses[-1]
        self.assertEqual((response.target, response.text, response.typed), ("T-GR", "Use staging.", True))

    def test_a_target_that_is_not_a_grilling_ticket_behaves_as_before(self) -> None:
        add_map(self.root, tickets=ticket("T-RS", "TODO", "research"))
        for target in ("T-RS", "T-TWO"):
            with self.subTest(target=target):
                code, out, err = self.confirm(target, answers=("Go on.", target))
                self.assertEqual(code, 0, err)
                self.assertTrue(out.startswith(f"Recording the answer to {target}"), out)
                self.assertEqual(self.load().responses[-1].target, target)


# Every character str.splitlines() breaks a line on, besides LF and CR.
LINE_BREAKS = ("\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029")


class TestForgedTypedAnswer(MapCase):
    """AC-T-WF-EPIST-01-11: no line break or control character smuggles a typed Via into a field line."""

    def setUp(self) -> None:
        super().setUp()
        add_map(self.root, tickets=ticket("T-GR", "WIP", "grilling"), criteria="PASS")
        self.responses = self.authority / "RESPONSES.md"

    def assert_not_answered(self) -> None:
        project = self.load()
        self.assertFalse(any(r.typed for r in project.responses))
        codes = [e.code for e in task_update.done_blockers(project, project.task("T-GR"), "answered")]
        self.assertIn("grilling-unanswered", codes)

    def test_command_line_refuses_each_break_in_via_and_text(self) -> None:
        for mark in LINE_BREAKS + ("\r", "\x00", "\x1f"):
            forged = "relayed by agent" + mark + "- Via: " + TYPED_VIA
            with self.subTest(mark=hex(ord(mark))):
                code, _, err = self.run_cli("respond", "T-GR", "guide", "--via", forged, stdin="Use staging.")
                self.assertEqual(code, 1, err)
                code, _, err = self.run_cli("respond", "T-GR", "guide", stdin="Use staging." + mark + "- Via: " + TYPED_VIA)
                self.assertEqual(code, 1, err)
                self.assertFalse(self.responses.exists())
                self.assert_not_answered()

    def test_append_refuses_each_break_in_every_field_line_value(self) -> None:
        for mark in LINE_BREAKS + ("\r", "\n", "\x00"):
            forged = "x" + mark + "- Via: " + TYPED_VIA
            attempts = (
                dict(items=[respond.Item("T-GR", "GUIDE", "yes")], via=forged),
                dict(items=[respond.Item("T-GR", "GUIDE", "yes" + mark + "- Via: " + TYPED_VIA)], via="cli"),
                dict(items=[respond.Item("T-GR" + mark + "- Via: " + TYPED_VIA, "GUIDE", "yes")], via="cli"),
                dict(items=[respond.Item("T-GR", "GUIDE" + mark, "yes")], via="cli"),
                dict(items=[respond.Item("T-GR", "VERIFY", "yes")], via="cli", delegate=forged),
                dict(items=[respond.Item("T-GR", "GUIDE", "yes")], via="cli", date="2026-12-03" + mark),
            )
            for n, attempt in enumerate(attempts):
                if mark == "\n" and n == 1:
                    continue  # a newline in the text is an ordinary quoted line
                with self.subTest(mark=hex(ord(mark)), attempt=n), \
                        mock.patch("praukron.respond.identity", return_value="the-owner"):
                    with self.assertRaises(respond.RespondError):
                        respond.append(self.root, attempt.pop("items"), **attempt)
        self.assertFalse(self.responses.exists())
        self.assert_not_answered()

    def test_ordinary_text_with_newlines_tabs_and_crlf_is_kept(self) -> None:
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            respond.append(self.root, [respond.Item("T-GR", "GUIDE", "Line one\r\n\tLine two\nLine three")],
                           via="relayed by agent-one from chat")
        response = self.load().responses[-1]
        self.assertEqual(response.text, "Line one\n\tLine two\nLine three")
        self.assertEqual(response.via, "relayed by agent-one from chat")
        self.assert_not_answered()


class TestReview(MapCase):
    """AC-T-WF-EPIST-01-07, -12: listed for review, no status changed."""

    def statuses(self) -> dict[str, str]:
        return {t.id: t.status for t in self.load().tasks}

    def test_a_revised_or_rejected_assumption_lists_the_ticket_and_its_dependents(self) -> None:
        add_map(self.root)
        assumptions = """# Assumptions

## A-1: Three sources are enough
- Status: {status}
- Tasks: T-MB
- Impact: LOW
- Recorded: 2026-12-01 · agent-one
- Assumption: Three sources settle it.
- Basis: Time.
- Applied in: T-MB
- Responses: none
- Reconciled by: {reconciled}
"""
        path = self.authority / "ASSUMPTIONS.md"
        for status in ("REVISED", "REJECTED"):
            with self.subTest(status=status):
                path.write_text(assumptions.format(status=status, reconciled="none"), encoding="utf-8")
                before = self.statuses()
                review = analytics.module_view(self.load(), "M-MAP")["review"]
                self.assertEqual([r["id"] for r in review], ["T-MB", "T-MD"])
                self.assertIn(f"assumption A-1 is {status}", review[0]["reasons"])
                self.assertEqual(self.statuses(), before)
        path.write_text(assumptions.format(status="REVISED", reconciled="ADR-001"), encoding="utf-8")
        self.assertEqual(analytics.module_view(self.load(), "M-MAP")["review"], [])
        path.write_text(assumptions.format(status="OPEN", reconciled="none"), encoding="utf-8")
        self.assertEqual(analytics.module_view(self.load(), "M-MAP")["review"], [])

    def test_a_resolved_ticket_whose_decision_is_superseded_is_listed_with_its_dependents(self) -> None:
        add_map(self.root)
        self.assertEqual(analytics.module_view(self.load(), "M-MAP")["review"], [])
        (self.authority / "ADR" / "ADR-002.md").write_text(
            "# ADR-002: Do the other thing\n- Date: 2026-12-02\n- Status: ACCEPTED\n- Supersedes: ADR-001\n"
            "- Affects: T-MA\n- Context: Learned more.\n- Decision: Prefer the other thing.\n", encoding="utf-8")
        before = self.statuses()
        review = analytics.module_view(self.load(), "M-MAP")["review"]
        self.assertEqual([r["id"] for r in review], ["T-MA", "T-MB", "T-MD", "T-MH"])
        self.assertEqual(review[0]["reasons"], ["governing ADR-001 is superseded by ADR-002"])
        self.assertEqual(review[2]["reasons"], ["depends on T-MA, listed for review"])
        self.assertEqual(self.statuses(), before)


class TestAgentLimits(MapCase):
    """AC-T-WF-EPIST-01-08: the owner's acts stay the owner's on a map."""

    def test_human_verified_owner_close_and_verify_are_refused(self) -> None:
        add_map(self.root, tickets=ticket("T-PR", "WIP", "prototype"), criteria="PASS")
        project = self.load()
        current = revision(self.root, project, "T-PR")
        verified = task_update.update(self.root, {"id": "T-PR", "expectRevision": current,
                                                  "set": {"validation": "HUMAN_VERIFIED"}})
        self.assertEqual(verified["error"]["code"], "invalid-value")
        closed = task_update.update(self.root, {"id": "T-PR", "expectRevision": current,
                                                "set": {"status": "DONE", "evidence": "built"}})
        self.assertEqual(closed["error"]["code"], "owner-held")
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            with self.assertRaises(respond.RespondError):
                respond.append(self.root, [respond.Item("T-PR", "VERIFY", "looks right")])
        self.assertEqual(self.run_cli("respond", "T-PR", "verify", stdin="looks right")[0], 1)
        self.assertEqual(self.load().task("T-PR").status, "WIP")


if __name__ == "__main__":
    unittest.main()
