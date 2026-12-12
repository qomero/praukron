"""Planned scope compared with observed scope, and scope extensions (AC-T-CIL-SCOPE-04)."""

from __future__ import annotations

import io
import json
import re
import sys
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, cli, compile as compiler, dashboard, i18n, layout, ref, scope_compare, validate  # noqa: E402
from test_code_references import anchored, reference  # noqa: E402
from test_dashboard_code import record, visible  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402


def planned(ref_id: str, path: str, **extra: str) -> str:
    return reference(ref_id, "T-TWO", path, **extra)


def observed(ref_id: str, path: str, **extra: str) -> str:
    fields = {"Scope": "observed", "Authorization": "not_applicable", "Source": "git_diff",
              "Verification": "verified", **extra}
    return reference(ref_id, "T-TWO", path, **fields)


# One task whose plan and observation differ in every way the criterion names.
CODE = "# Code references\n\n" + "\n".join([
    planned("CR-T-TWO-01", "src/a.py"),
    observed("CR-T-TWO-02", "src/a.py"),
    planned("CR-T-TWO-03", "src/b.py", Symbol="B.run", Kind="method"),
    observed("CR-T-TWO-04", "src/b.py"),
    observed("CR-T-TWO-05", "src/b.py", Symbol="B.run", Kind="method", Source="static_analysis"),
    observed("CR-T-TWO-06", "src/b.py", Symbol="B.stop", Kind="method", Source="static_analysis"),
    observed("CR-T-TWO-07", "src/new.py", Relation="creates"),
    observed("CR-T-TWO-08", "src/other.py"),
    planned("CR-T-TWO-09", "src/c.py"),
    planned("CR-T-TWO-10", "src/d.py"),
    observed("CR-T-TWO-11", "src/d.py", Relation="deletes", Lifecycle="deleted"),
    observed("CR-T-TWO-12", "src/shared.py", Lifecycle="unresolved", Verification="unverified"),
    planned("CR-T-TWO-13", "src/e.py", Symbol="E.go", Kind="function"),
    observed("CR-T-TWO-14", "src/e.py"),
    observed("CR-T-TWO-15", "src/f.py", Relation="affects", Source="static_analysis"),
    planned("CR-T-TWO-16", "src/g.py", Relation="reads", Authorization="not_applicable"),
])

EXPECTED = {
    "src/a.py": "expected-modification",
    "src/b.py": "expected-modification",
    "src/b.py#B.run": "expected-modification",
    "src/b.py#B.stop": "symbol-level-scope-deviation",
    "src/c.py": "expected-artifact-not-modified",
    "src/d.py": "unexpected-deletion",
    "src/e.py": "expected-modification",
    "src/e.py#E.go": "insufficient-scope-information",
    "src/f.py": "potential-indirect-impact",
    "src/new.py": "newly-introduced-artifact",
    "src/other.py": "unplanned-modification",
    "src/shared.py": "unresolved-attribution",
}


def name(finding: dict) -> str:
    artifact = finding["artifact"]
    return artifact["path"] + (f"#{artifact['symbol']}" if artifact.get("symbol") else "")


class ScopeCase(FixtureCase):
    def setUp(self) -> None:
        super().setUp()
        self.code = self.root / layout.AUTHORITY_DIR / "CODE.md"
        self.write(CODE)

    def write(self, text: str) -> None:
        self.code.write_text(text, encoding="utf-8")
        self.project = compiler.load(self.root)

    def compare(self, task: str = "T-TWO", **options) -> dict:
        return scope_compare.compare(compiler.load(self.root), task, **options)

    def kinds(self, task: str = "T-TWO", **options) -> dict[str, str]:
        found: dict[str, str] = {}
        for finding in self.compare(task, **options)["findings"]:
            self.assertNotIn(name(finding), found, "an artifact is reported once")
            found[name(finding)] = finding["kind"]
        return found

    def page(self, lang: str | None = None) -> str:
        project = compiler.load(self.root)
        return dashboard.render(project, analytics.report(project), compiler.as_json(project), lang=lang)

    def run_cli(self, *argv: str, stdin: str | None = None) -> tuple[int, str]:
        out = io.StringIO()
        with redirect_stdout(out), mock.patch("sys.stdin", io.StringIO(stdin or "")):
            code = cli.main(["-C", str(self.root), *argv])
        return code, out.getvalue()


class TestComparison(ScopeCase):
    """AC-T-CIL-SCOPE-04-01."""

    def test_each_difference_is_reported_once_under_one_of_the_nine_kinds(self) -> None:
        self.assertEqual(validate.errors(validate.check(self.project)), [])
        self.assertEqual(self.kinds(), EXPECTED)
        self.assertEqual({kind for kind, _ in scope_compare.KINDS}, set(EXPECTED.values()))
        self.assertEqual([label for _, label in scope_compare.KINDS], [
            "expected modification", "newly introduced artifact", "unplanned modification",
            "expected artifact not modified", "unexpected deletion", "symbol-level scope deviation",
            "unresolved attribution", "insufficient scope information", "potential indirect impact"])
        result = self.compare()
        # A planned read with nothing observed is no difference.
        self.assertNotIn("src/g.py", self.kinds())
        self.assertEqual(result["deviations"], 8)
        self.assertEqual((result["planned"], result["observed"]), (6, 10))
        stop = next(f for f in result["findings"] if name(f) == "src/b.py#B.stop")
        self.assertEqual([r["id"] for r in stop["observed"]], ["CR-T-TWO-06"])
        self.assertIn("B.run", stop["reason"])

    def test_the_same_records_give_the_same_answer_in_any_order(self) -> None:
        first = self.compare()
        sections = re.split(r"\n(?=## )", CODE.split("\n\n", 1)[1])
        self.write("# Code references\n\n" + "\n".join(reversed(sections)))
        self.assertEqual(self.compare()["findings"], first["findings"])
        self.assertEqual(self.compare(), self.compare())

    def test_planned_symbols_kinds_follow_what_was_captured(self) -> None:
        # The file's symbols were captured and E.go is not among them: not modified.
        self.write(CODE + "\n" + observed("CR-T-TWO-17", "src/e.py", Symbol="E.other", Kind="function",
                                          Source="static_analysis"))
        kinds = self.kinds()
        self.assertEqual(kinds["src/e.py#E.go"], "expected-artifact-not-modified")
        self.assertEqual(kinds["src/e.py#E.other"], "symbol-level-scope-deviation")

    def test_rename_deletion_of_a_planned_symbol_and_planned_deletion(self) -> None:
        self.write("# Code references\n\n" + "\n".join([
            planned("CR-T-TWO-01", "src/old.py"),
            observed("CR-T-TWO-02", "src/moved.py", Was="src/old.py"),
            planned("CR-T-TWO-03", "src/gone.py", Relation="deletes"),
            observed("CR-T-TWO-04", "src/gone.py", Relation="deletes", Lifecycle="deleted"),
            planned("CR-T-TWO-05", "src/k.py", Symbol="K.a", Kind="function"),
            observed("CR-T-TWO-06", "src/k.py", Symbol="K.a", Kind="function", Relation="deletes"),
            planned("CR-T-TWO-07", "src/m.py"),
            observed("CR-T-TWO-08", "src/m.py", Symbol="M.b", Kind="function", Relation="deletes"),
        ]))
        self.assertEqual(self.kinds(), {
            "src/moved.py": "expected-modification",
            "src/gone.py": "expected-modification",
            "src/k.py#K.a": "unexpected-deletion",
            "src/m.py#M.b": "expected-modification",
        })

    def test_one_empty_side_is_insufficient_scope_information(self) -> None:
        self.write("# Code references\n\n" + planned("CR-T-TWO-01", "src/a.py")
                   + "\n" + planned("CR-T-TWO-02", "src/x.py", Repository="other-repo"))
        result = self.compare(every_artifact=True)
        self.assertEqual(self.kinds(every_artifact=True), {"src/a.py": "insufficient-scope-information",
                                                           "src/x.py": "insufficient-scope-information"})
        self.assertIn("not been captured", result["findings"][0]["reason"])
        self.write("# Code references\n\n" + observed("CR-T-TWO-01", "src/a.py"))
        self.assertEqual(self.kinds(every_artifact=True), {"src/a.py": "insufficient-scope-information"})
        self.assertIn("no planned scope", self.compare(every_artifact=True)["findings"][0]["reason"])
        # A task with no references has nothing to compare.
        self.assertEqual(self.compare("T-THREE")["findings"], [])

    def test_an_empty_side_is_one_finding_with_a_count_not_one_per_artifact(self) -> None:
        many = 40
        # Nothing planned: forty observed files, one unresolved, one only read.
        self.write("# Code references\n\n" + "\n".join(
            [observed(f"CR-T-TWO-{i + 1:02d}", f"src/m{i:02d}.py") for i in range(many)]
            + [observed("CR-T-TWO-41", "src/shared.py", Lifecycle="unresolved", Verification="unverified"),
               observed("CR-T-TWO-42", "src/f.py", Relation="reads", Source="static_analysis")]))
        result = self.compare()
        insufficient = [f for f in result["findings"] if f["kind"] == "insufficient-scope-information"]
        self.assertEqual(len(insufficient), 1)
        self.assertEqual(insufficient[0]["notCompared"], {"side": "observed", "count": many})
        self.assertEqual((insufficient[0]["artifact"], insufficient[0]["observed"]), ({}, []))
        # Every other kind stays per artifact, and the findings are bounded by them.
        self.assertEqual(sorted(f["kind"] for f in result["findings"]),
                         ["insufficient-scope-information", "potential-indirect-impact", "unresolved-attribution"])
        self.assertEqual(len(self.compare(every_artifact=True)["findings"]), many + 2)
        compiled = compiler.as_json(compiler.load(self.root))["scope"]["T-TWO"]
        self.assertEqual(compiled, result)
        self.assertLess(len(json.dumps(compiled)), 3000)
        page = self.page()
        self.assertEqual(page.count('data-scope-kind="insufficient-scope-information"'), 1)
        self.assertIn("Observed artifacts not compared <code>40</code>", page)
        # Nothing observed: one finding with the count of planned artifacts.
        self.write("# Code references\n\n" + "\n".join(
            planned(f"CR-T-TWO-{i + 1:02d}", f"src/m{i:02d}.py") for i in range(many)))
        self.assertEqual([(f["kind"], f["notCompared"]) for f in self.compare()["findings"]],
                         [("insufficient-scope-information", {"side": "planned", "count": many})])
        self.assertIn("Planned artifacts not compared <code>40</code>", self.page())
        # The command line lists each artifact on request.
        code, text = self.run_cli("scope", "compare", "T-TWO")
        self.assertEqual((code, text.count("insufficient scope information")), (0, 1))
        self.assertIn("40 planned artifacts not compared", text)
        _, text = self.run_cli("scope", "compare", "T-TWO", "--every-artifact")
        self.assertEqual(text.count("insufficient scope information"), many)

    def test_a_replaced_or_withdrawn_reference_is_not_compared(self) -> None:
        self.write(CODE + "\n" + planned("CR-T-TWO-17", "src/c.py", Replaces="CR-T-TWO-09",
                                         Withdrawn="2026-01-03 · not needed"))
        self.assertNotIn("src/c.py", self.kinds())

    def test_reachable_from_the_command_line_as_json_and_text_and_compiled(self) -> None:
        code, text = self.run_cli("scope", "compare", "T-TWO", "--json")
        self.assertEqual(code, 0)
        result = json.loads(text)
        self.assertEqual({name(f): f["kind"] for f in result["findings"]}, EXPECTED)
        code, text = self.run_cli("scope", "compare", "T-TWO")
        self.assertEqual(code, 0)
        for path, kind in EXPECTED.items():
            line = next(l for l in text.splitlines() if f": {path} —" in l)
            self.assertIn(f"  {scope_compare.LABELS[kind]}: ", line)
        code, _ = self.run_cli("scope", "compare", "T-NONE")
        self.assertEqual(code, 1)
        compiled = compiler.as_json(compiler.load(self.root))
        self.assertEqual(compiled["scope"]["T-TWO"], self.compare())
        # Only tasks with authored references are carried.
        self.assertEqual(list(compiled["scope"]), ["T-TWO"])


class TestDeletedAnchor(ScopeCase):
    """AC-T-SCOPE-DELETE-ANCHOR-01-01."""

    def deleted(self, *plan: str) -> dict:
        """What `compile` states for a file T-TWO names in `Files:` and was observed to delete."""
        self.write("# Code references\n\n" + "\n".join([
            *plan, observed("CR-T-TWO-02", "src/app/core.py", Relation="deletes", Lifecycle="deleted")]))
        self.assertEqual(validate.errors(validate.check(self.project)), [])
        code, _ = self.run_cli("compile")
        self.assertEqual(code, 0)
        compiled = json.loads((self.root / layout.COMPILED_DIR / "project.json").read_text(encoding="utf-8"))
        [finding] = compiled["scope"]["T-TWO"]["findings"]
        self.assertEqual(finding["artifact"], {"path": "src/app/core.py"})
        return finding

    def setUp(self) -> None:
        super().setUp()
        anchored(self.root)

    def test_compile_states_the_deletion_of_a_file_only_an_anchor_names(self) -> None:
        finding = self.deleted()
        self.assertEqual(finding["kind"], "unexpected-deletion")
        self.assertEqual(finding["reason"], "the plan names it, and it was deleted")
        self.assertEqual([r["id"] for r in finding["planned"]], ["T-TWO#Files:src/app/core.py"])
        self.assertIn('data-scope-kind="unexpected-deletion"', self.page())

    def test_compile_states_it_when_a_planned_reference_names_the_file_too(self) -> None:
        finding = self.deleted(planned("CR-T-TWO-01", "src/app/core.py"))
        self.assertEqual(finding["kind"], "unexpected-deletion")
        self.assertEqual(finding["reason"], "the plan modifies, names it, and it was deleted")
        self.assertEqual([r["id"] for r in finding["planned"]], ["CR-T-TWO-01", "T-TWO#Files:src/app/core.py"])
        # A plan that deletes the file expects the deletion, anchor or not.
        finding = self.deleted(planned("CR-T-TWO-01", "src/app/core.py", Relation="deletes"))
        self.assertEqual(finding["kind"], "expected-modification")


class TestDeviationIsNotViolation(ScopeCase):
    """AC-T-CIL-SCOPE-04-02."""

    def other(self) -> dict:
        return next(f for f in self.compare()["findings"] if name(f) == "src/other.py")

    def test_an_unplanned_modification_is_never_called_a_violation_without_a_citation(self) -> None:
        finding = self.other()
        self.assertEqual(finding["kind"], "unplanned-modification")
        self.assertTrue(finding["deviation"])
        self.assertNotIn("violation", finding)
        self.assertNotIn("violation", json.dumps(self.compare()).lower())
        _, text = self.run_cli("scope", "compare", "T-TWO")
        self.assertNotIn("violation", text.lower())

    def test_a_refusal_not_by_an_accepted_adr_cites_nothing(self) -> None:
        for authority in ("R-001", "ADR-999"):
            with self.subTest(authority=authority):
                self.write(CODE + "\n" + planned("CR-T-TWO-17", "src/other.py", Authorization="rejected",
                                                 Authorized_by=authority))
                self.assertEqual(self.other()["kind"], "unplanned-modification")
                self.assertNotIn("violation", self.other())

    def test_a_change_the_owner_rejected_by_an_accepted_adr_cites_it(self) -> None:
        self.write(CODE + "\n" + planned("CR-T-TWO-17", "src/other.py", Authorization="rejected",
                                         Authorized_by="ADR-001"))
        finding = self.other()
        # The rejected reference is not part of the plan: the change stays unplanned, and cites what it breaks.
        self.assertEqual(finding["kind"], "unplanned-modification")
        self.assertEqual(finding["violation"]["breaks"], "ADR-001")
        self.assertEqual(finding["violation"]["reference"], "CR-T-TWO-17")
        self.assertIn("ADR-001", finding["violation"]["authority"])
        _, text = self.run_cli("scope", "compare", "T-TWO")
        cited = [l for l in text.splitlines() if "VIOLATION" in l]
        self.assertEqual(len(cited), 1)
        self.assertIn("src/other.py", cited[0])
        self.assertIn("ADR-001", cited[0])


class TestExtension(ScopeCase):
    """AC-T-CIL-SCOPE-04-03."""

    def payload(self, **extra) -> dict:
        return {"task": "T-TWO", "reason": "the report needs its own module",
                "artifacts": [{"path": "src/report.py", "relation": "creates"},
                              {"path": "src/a.py", "symbol": "A.render", "kind": "method", "relation": "modifies"}],
                "source": "agent", "recordedBy": "agent/builder", **extra}

    def extend(self, payload: dict) -> dict:
        code, text = self.run_cli("scope", "extend", "--input", "-", stdin=json.dumps(payload))
        result = json.loads(text)
        self.assertEqual(code, 0 if result["ok"] else 1)
        return result

    def test_records_reason_and_artifacts_keeps_earlier_scope_and_is_proposed(self) -> None:
        before = self.code.read_bytes()
        result = self.extend(self.payload())
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["extension"], {"reason": "the report needs its own module",
                                               "references": ["CR-T-TWO-17", "CR-T-TWO-18"],
                                               "authorization": "proposed"})
        after = self.code.read_bytes()
        # The earlier scope stays byte for byte: the request only appends.
        self.assertTrue(after.startswith(before.rstrip(b"\n")))
        project = compiler.load(self.root)
        added = {r.id: r for r in project.references if r.id in ("CR-T-TWO-17", "CR-T-TWO-18")}
        self.assertEqual([(r.path, r.symbol, r.relation, r.scope, r.authorization, r.extension)
                          for r in added.values()], [
            ("src/report.py", None, "creates", "planned", "proposed", "the report needs its own module"),
            ("src/a.py", "A.render", "modifies", "planned", "proposed", "the report needs its own module")])
        self.assertIn("- Extension: the report needs its own module", after.decode("utf-8"))
        self.assertEqual(validate.errors(validate.check(project)), [])
        extension = scope_compare.compare(project, "T-TWO")["extensions"]
        self.assertEqual([(e["reason"], e["status"], [a["id"] for a in e["artifacts"]]) for e in extension],
                         [("the report needs its own module", "proposed", ["CR-T-TWO-17", "CR-T-TWO-18"])])

    def test_no_request_authorizes_itself(self) -> None:
        refused = self.extend(self.payload(authorizedBy="ADR-001"))
        self.assertEqual(refused["error"]["code"], "unknown-field")
        for relation in ("reads", "affects"):
            payload = self.payload(artifacts=[{"path": "src/z.py", "relation": relation}])
            self.assertEqual(self.extend(payload)["error"]["code"], "invalid-value")
        self.assertNotIn("CR-T-TWO-17", self.code.read_text(encoding="utf-8"))

    def test_authorized_only_through_the_existing_rule_and_history_kept(self) -> None:
        self.extend(self.payload())
        revision = ref.history(self.root, "CR-T-TWO-17")[0]["revision"]
        # A replacement naming no owner response or ACCEPTED ADR is refused.
        refused = ref.set_reference(self.root, {"id": "CR-T-TWO-17", "expectRevision": revision,
                                                "recordedBy": "agent/builder", "source": "agent",
                                                "replace": {"authorizedBy": "R-999"}})
        self.assertEqual(refused["error"]["code"], "unknown-authority")
        done = ref.set_reference(self.root, {"id": "CR-T-TWO-17", "expectRevision": revision,
                                             "recordedBy": "owner", "source": "manual",
                                             "replace": {"authorizedBy": "ADR-001"}})
        self.assertTrue(done["ok"], done)
        project = compiler.load(self.root)
        successor = next(r for r in project.references if r.id == done["recordId"])
        self.assertEqual((successor.authorization, successor.extension),
                         ("authorized", "the report needs its own module"))
        # The request as written stays.
        self.assertEqual(next(r for r in project.references if r.id == "CR-T-TWO-17").authorization, "proposed")
        extension = scope_compare.compare(project, "T-TWO")["extensions"][0]
        self.assertEqual(extension["status"], "proposed")  # CR-T-TWO-18 is still proposed
        self.assertEqual([(a["id"], a["current"], a["state"]) for a in extension["artifacts"]],
                         [("CR-T-TWO-17", done["recordId"], "authorized"), ("CR-T-TWO-18", "CR-T-TWO-18", "proposed")])

    def test_refusals_keep_the_file_unchanged(self) -> None:
        before = self.code.read_bytes()
        cases = (
            (self.payload(artifacts=[{"path": "src/a.py", "relation": "modifies"}]), "already-planned"),
            (self.payload(artifacts=[{"path": "/abs.py", "relation": "creates"}]), "invalid-reference-path"),
            (self.payload(artifacts=[{"path": "src/q.py", "symbol": "Q", "relation": "creates"}]),
             "symbol-without-kind"),
            (self.payload(artifacts=[{"path": "src/q.py", "relation": "creates"}] * 2), "duplicate-artifact"),
            (self.payload(artifacts=[]), "invalid-value"),
            (self.payload(task="T-NONE"), "unknown-reference-task"),
        )
        for payload, code in cases:
            with self.subTest(code=code):
                self.assertEqual(self.extend(payload)["error"]["code"], code)
        self.assertEqual(self.code.read_bytes(), before)
        self.assertTrue(self.extend(self.payload())["ok"])
        self.assertEqual(self.extend(self.payload(artifacts=[{"path": "src/r.py", "relation": "creates"}]))
                         ["error"]["code"], "duplicate-extension")

    def test_crlf_file_keeps_its_line_endings(self) -> None:
        self.code.write_bytes(CODE.replace("\n", "\r\n").encode("utf-8"))
        self.assertTrue(self.extend(self.payload())["ok"])
        data = self.code.read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_schema_and_guidance(self) -> None:
        code, text = self.run_cli("scope", "extend", "--schema")
        self.assertEqual(code, 0)
        shown = json.loads(text)
        self.assertNotIn("authorizedBy", shown["schema"]["properties"])
        self.assertNotIn("authorizedBy", shown["schema"]["properties"]["artifacts"]["items"]["properties"])
        parts = [p.split(":", 1)[0] for p in ref.mutate.GUIDANCE["scope.extend"]]
        self.assertEqual(parts, ["WHEN", "WHEN NOT", "RETURNS", "EXAMPLE"])


class Counted(list):
    """A list that counts the items read from it."""

    read = 0

    def __iter__(self):
        for item in super().__iter__():
            self.read += 1
            yield item


class TestCost(ScopeCase):
    """AC-T-PERF-SCOPE-01-01."""

    def reads(self, tasks: int) -> tuple[float, float]:
        """How many times comparing `tasks` tasks reads each reference and each decision."""
        project = compiler.load(self.root)
        for name in ("references", "decisions"):
            self.assertTrue(getattr(project, name), name)
        references = Counted(replace(r, id=f"{r.id}-{n}", task=f"T-{n}", extension="more work")
                             for n in range(tasks) for r in project.references)
        project.decisions = Counted(replace(project.decisions[0], id=f"ADR-{n}") for n in range(tasks))
        self.assertEqual(len(scope_compare.compiled(project, references)), tasks)
        self.assertGreater(references.read, 0)
        self.assertGreater(project.decisions.read, 0)
        return references.read / len(references), project.decisions.read / tasks

    def test_comparing_every_task_reads_each_record_a_fixed_number_of_times(self) -> None:
        # Counted, not timed: one scan of either list per task makes the larger figure grow with the tasks.
        self.assertEqual(self.reads(5), self.reads(50))

    def test_one_index_gives_what_each_task_compared_alone_gives(self) -> None:
        self.write(CODE + "\n" + reference("CR-T-ONE-01", "T-ONE", "src/a.py", Extension="more work") + "\n"
                   + reference("CR-T-ONE-02", "T-ONE", "src/a.py", Extension="more work", Replaces="CR-T-ONE-01"))
        every = compiler.compiled_references(self.project)
        together = scope_compare.compiled(self.project, every)
        self.assertEqual(set(together), {"T-ONE", "T-TWO"})
        for task, result in together.items():
            self.assertEqual(result, scope_compare.compare(self.project, task, every))


class TestDashboard(ScopeCase):
    """AC-T-CIL-SCOPE-04-04."""

    def test_code_references_section_lists_the_deviations_with_their_kinds(self) -> None:
        text = record(self.page(), "T-TWO")
        section = text[text.index('<div class="code-refs">'):]
        table = section[section.index('<div class="code-table scope-deviations">'):]
        self.assertIn("<th>Kind</th><th>Artifact</th><th>Records</th>", table)
        rows = dict((path, kind) for kind, path in re.findall(
            r'<tr data-scope-kind="([a-z-]+)"><td>.*?</td><td><code>([^<]+)</code>', table))
        deviations = {path: kind for path, kind in EXPECTED.items() if kind != "expected-modification"}
        self.assertEqual(rows, deviations)
        for kind in set(deviations.values()):
            label = scope_compare.LABELS[kind]
            self.assertIn(label[:1].upper() + label[1:], visible(table))
        self.assertNotIn("Violates", table)

    def test_cited_violation_and_a_task_without_deviations(self) -> None:
        self.write(CODE + "\n" + planned("CR-T-TWO-17", "src/other.py", Authorization="rejected",
                                         Authorized_by="ADR-001"))
        table = record(self.page(), "T-TWO")
        row = next(r for r in re.findall(r'<tr data-scope-kind=.*?</tr>', table) if "src/other.py" in r)
        self.assertIn("Violates", row)
        self.assertIn('href="#decision-ADR-001"', row)
        # Planned and observed alike: no deviation table.
        self.write("# Code references\n\n" + planned("CR-T-TWO-01", "src/a.py") + "\n"
                   + observed("CR-T-TWO-02", "src/a.py"))
        self.assertNotIn("scope-deviations", record(self.page(), "T-TWO"))

    def test_labels_are_catalogued_and_the_page_embeds_no_comparison(self) -> None:
        for label in ("Scope deviations", "Records", "Violates", "Kind",
                      *(l[:1].upper() + l[1:] for k, l in scope_compare.KINDS if k != "expected-modification")):
            self.assertIn(label, i18n.CATALOGUES["vi"]["messages"])
        page = self.page("vi")
        self.assertIn("Sai lệch phạm vi", re.sub(r"<script\b.*?</script>", "", page, flags=re.S))
        self.assertEqual(self.page(), self.page())
        self.assertNotIn('"scope":', page[page.index('id="project-data"'):][:200000].split("</script>")[0])


if __name__ == "__main__":
    unittest.main()
