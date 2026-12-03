"""Maps where agents and the owner already look: INDEX.md, the dashboard's
module drill-down and Review, and the handoff from a resolved ticket to the
work it unblocks (AC-T-WF-VIEWS-01).

Every test builds its own temporary project.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, compile as compiler, dashboard, i18n, index, layout, respond  # noqa: E402
from praukron.model import TYPED_VIA  # noqa: E402
from test_i18n import island, uncovered  # noqa: E402
from test_map_tickets import MAP, add_map, contracts, ticket  # noqa: E402
from test_praukron import build_fixture  # noqa: E402

BASELINE = Path(__file__).resolve().parent / "data" / "map-views-baseline.json"
DAY = "2026-12-03"

SECOND_MAP = MAP.replace("M-MAP — Discovery map", "M-SECOND — Second map").replace(
    "- Notes: Read the audit first.\n", "")

EXECUTION = """
## T-EXEC: Build the export the research settled
- Status: TODO
- Module: M-UPKEEP
- Domain: execution
- Validation: UNTESTED
- Dependencies: T-MA
- Owner: unassigned
- AC: AC-T-EXEC
- Evidence: —
- Governed by: ADR-001
"""


def digest(text: str) -> str:
    return hashlib.sha256(text.replace(layout.version(), "<version>").encode("utf-8")).hexdigest()


def strip_tags(markup: str) -> str:
    return " ".join(i18n.unmark(re.sub(r"<[^>]+>", " ", markup)).split())


class ViewCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-map-views-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "fixture")
        self.authority = self.root / layout.AUTHORITY_DIR
        # The same bytes on every platform: the baseline was taken from LF files.
        for path in self.authority.rglob("*.md"):
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))

    def append(self, name: str, text: str) -> None:
        with open(self.authority / name, "a", encoding="utf-8") as out:
            out.write(text)

    def state(self):
        project = compiler.load(self.root)
        return project, analytics.report(project), compiler.as_json(project)

    def index_text(self) -> str:
        project, report, _ = self.state()
        return index.render(project, report, self.root)

    def page(self, lang: str | None = None, interactive: bool = False, compiled: dict | None = None) -> str:
        project, report, data = self.state()
        with mock.patch("praukron.authority.today", return_value=DAY):
            return dashboard.render(project, report, compiled or data, interactive=interactive, lang=lang)


class TestIndex(ViewCase):
    """AC-T-WF-VIEWS-01-01."""

    def test_each_map_is_named_with_its_counts_and_the_command(self) -> None:
        add_map(self.root)
        self.append("MODULES.md", SECOND_MAP)
        self.append("TASKS.md", ticket("T-SA", "TODO", "research").replace("M-MAP", "M-SECOND"))
        self.append("ACCEPTANCE.md", contracts("T-SA"))
        text = self.index_text()
        section = text[text.index("\n## Maps\n"):text.index("\n## Operations\n")]
        project = compiler.load(self.root)
        for module_id, name in (("M-MAP", "Discovery map"), ("M-SECOND", "Second map")):
            view = analytics.module_view(project, module_id)
            counts = " · ".join(f"{key}: {len(view[key])}" for key in ("frontier", "claimed", "blocked", "resolved"))
            self.assertIn(f"- {module_id} · {name} · {counts} → MODULES.md#{module_id}, "
                          f"`praukron context --module {module_id}`\n", section)
        self.assertIn("- M-MAP · Discovery map · frontier: 3 · claimed: 1 · blocked: 2 · resolved: 1 → ", section)
        self.assertIn("- M-SECOND · Second map · frontier: 1 · claimed: 0 · blocked: 0 · resolved: 0 → ", section)
        self.assertNotIn("M-FOUNDATION", section)

    def test_without_maps_the_index_is_byte_identical_to_main(self) -> None:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        self.assertEqual(digest(self.index_text()), baseline["index"])
        self.assertNotIn("## Maps", self.index_text())

    def test_the_index_follows_the_records(self) -> None:
        add_map(self.root)
        tasks = self.authority / "TASKS.md"
        tasks.write_text(tasks.read_text(encoding="utf-8").replace(
            "## T-MB: Ticket T-MB\n- Status: TODO", "## T-MB: Ticket T-MB\n- Status: DONE"), encoding="utf-8")
        self.assertIn("- M-MAP · Discovery map · frontier: 3 · claimed: 1 · blocked: 1 · resolved: 2 → ",
                      self.index_text())


class TestDashboard(ViewCase):
    """AC-T-WF-VIEWS-01-02."""

    def test_the_module_drill_down_shows_the_map_as_compiled(self) -> None:
        add_map(self.root)
        project, _, compiled = self.state()
        module = next(m for m in compiled["modules"] if m["id"] == "M-MAP")
        view = analytics.module_view(project, "M-MAP")
        self.assertEqual(module["view"], {
            "frontier": [t["id"] for t in view["frontier"]], "claimed": [t["id"] for t in view["claimed"]],
            "blocked": [t["id"] for t in view["blocked"]], "resolved": [t["id"] for t in view["resolved"]],
            "outOfScope": [t["id"] for t in view["withdrawn"]], "awaitingOwner": []})
        page = self.page()
        # Inside the existing module block of the product hierarchy.
        block = re.search(r'<div id="module-M-MAP" class="module".*?<div class="map" data-map="M-MAP">(.*?)'
                          r'</div><ul class="plain xf-list">', page, re.S)
        self.assertIsNotNone(block)
        body = block.group(1)
        fields = {key: strip_tags(value) for key, value in
                  re.findall(r'<p data-map-field="(\w+)"><strong>[^<]*</strong>(.*?)</p>', body, re.S)}
        self.assertEqual(fields, {"outcome": module["outcome"], "notes": module["notes"],
                                  "notYetSpecified": module["notYetSpecified"]})
        lists = {key: re.findall(r'data-task="([^"]+)"', value) for key, value in
                 re.findall(r'<div data-map-list="(\w+)">(.*?)</div>', body, re.S)}
        self.assertEqual(lists, {key: module["view"][key] for key in ("frontier", "resolved", "outOfScope")})
        self.assertEqual(lists, {"frontier": ["T-MB", "T-MC", "T-MH"], "resolved": ["T-MA"], "outOfScope": ["T-MF"]})
        for label in ("Map destination", "Map notes", "Not yet specified", "Map frontier", "Resolved tickets",
                      "Out of scope"):
            self.assertIn(f"<strong>{label}</strong>", body)
        # A module that is not a map keeps its plain block.
        self.assertIn('<div class="outcome">', re.search(r'<div id="module-M-FOUNDATION".*?</div></div>', page, re.S)[0])

    def test_grilling_tickets_waiting_for_the_owner_appear_in_review(self) -> None:
        add_map(self.root, TICKETS_WITH_GRILLING)
        page = self.page()
        review = page[page.index('id="panel-review"'):]
        section = re.search(r'<section class="review-group" aria-label="Grilling tickets waiting for your answer">'
                            r'(.*?)</section>', review, re.S)
        self.assertIsNotNone(section)
        self.assertEqual(re.findall(r'<details class="review-item" data-actionable id="review-([^"]+)"', section[1]),
                         ["T-MD", "T-MK"])
        self.assertIn("praukron respond T-MD GUIDE --confirm", section[1])
        self.assertIn('id="needs-you" data-waiting="2"', page)
        # A relayed answer does not count; the owner's typed one does.
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            respond.append(self.root, [respond.Item("T-MD", "GUIDE", "Use staging.")], via="relayed by agent from chat")
        self.assertIn('id="review-T-MD"', self.page())
        with mock.patch("praukron.respond.identity", return_value="the-owner"):
            respond.append(self.root, [respond.Item("T-MD", "GUIDE", "Use staging.")], via=TYPED_VIA, typed=True)
        page = self.page()
        self.assertNotIn('id="review-T-MD"', page)
        self.assertIn('id="review-T-MK"', page)
        # A blocked grilling ticket cannot be answered yet; without maps nothing appears.
        self.assertNotIn('id="review-T-ML"', page)

    def test_no_workspace_tab_or_application_is_added(self) -> None:
        plain = self.page()
        add_map(self.root, TICKETS_WITH_GRILLING)
        mapped = self.page()

        def chrome(page: str) -> list:
            return [re.findall(r'data-tab="(\w+)"', page), re.findall(r'<section[^>]* id="panel-(\w+)"', page),
                    re.findall(r'const TOP = \[[^\]]*\]', page), page.count("<script"), page.count("<style"),
                    re.findall(r'data-work-view="([\w-]+)"', page)]

        self.assertEqual(chrome(mapped), chrome(plain))

    def test_the_map_copy_is_catalogued_and_translated(self) -> None:
        self.assertEqual(set(i18n.MAP_CATALOGUES["en"]), set(i18n.MAP_CATALOGUES["vi"]))
        self.assertFalse({k for k, v in i18n.MAP_CATALOGUES["vi"].items() if k == v})
        add_map(self.root, TICKETS_WITH_GRILLING)
        _, _, compiled = self.state()
        without = {**compiled, "modules": [{k: v for k, v in m.items() if k != "view"} for m in compiled["modules"]]}

        def missing(page: str) -> set:
            data = island(page)
            sources = data["texts"] + [v for attrs in data["attributes"] for v in attrs.values()]
            return {uncovered(s).strip() for s in sources if uncovered(s)}

        for interactive in (False, True):
            page = self.page(interactive=interactive)
            # Nothing the map adds escapes the catalogue (the page without the
            # map view is the reference: it may have gaps of its own).
            self.assertEqual(missing(page), missing(self.page(interactive=interactive, compiled=without)))
            self.assertIn("Map frontier", " ".join(island(page)["texts"]))
            self.assertEqual(island(page)["catalogues"]["vi"]["messages"]["Map frontier"], "Biên của bản đồ")
            self.assertNotIn("Map frontier", island(self.page(interactive=interactive, compiled=without))
                             ["catalogues"]["vi"]["messages"])
        vi = self.page(lang="vi")
        self.assertIn("<strong>Biên của bản đồ</strong>", vi)
        self.assertIn("Phiếu chất vấn chờ bạn trả lời", vi)


class TestPageSize(ViewCase):
    """AC-T-WF-VIEWS-01-03."""

    def test_without_maps_the_page_is_byte_identical_to_main(self) -> None:
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["page"]
        for lang in ("en", "vi"):
            self.assertEqual(digest(self.page(lang=lang)), baseline[lang], lang)
            self.assertEqual(digest(self.page(lang=lang, interactive=True)), baseline[lang + "-served"], lang)

    def test_the_growth_a_map_brings_is_small(self) -> None:
        add_map(self.root, TICKETS_WITH_GRILLING)
        _, _, compiled = self.state()
        without = {**compiled, "modules": [{k: v for k, v in m.items() if k != "view"} for m in compiled["modules"]]}
        growth = len(self.page().encode("utf-8")) - len(self.page(compiled=without).encode("utf-8"))
        self.assertGreater(growth, 0)
        self.assertLess(growth, 8000, growth)


class TestHandoff(ViewCase):
    """AC-T-WF-VIEWS-01-04."""

    def test_the_map_view_and_the_task_packet_show_each_other(self) -> None:
        add_map(self.root)
        self.append("TASKS.md", EXECUTION)
        self.append("ACCEPTANCE.md", contracts("T-EXEC"))
        project = compiler.load(self.root)
        view = analytics.module_view(project, "M-MAP")
        resolved = {t["id"]: t for t in view["resolved"]}
        self.assertEqual([(h["id"], h["status"], h["decisions"]) for h in resolved["T-MA"]["handoff"]],
                         [("T-EXEC", "TODO", ["ADR-001"])])
        # Tickets of the map that follow the resolved one are not a handoff.
        self.assertNotIn("T-MB", [h["id"] for h in resolved["T-MA"]["handoff"]])
        self.assertIn("T-MA [research]: Ticket T-MA — Read three sources.; handed to T-EXEC\n",
                      analytics.module_view_text(view))
        packet = analytics.context(project, "T-EXEC")
        self.assertEqual(packet["task"]["dependencies"], [
            {"id": "T-MA", "done": True, "status": "DONE", "map": "M-MAP", "ticket": "research",
             "decisions": ["ADR-001"]}])
        self.assertIn("ADR-001", [d["id"] for d in packet["decisions"]])

    def test_without_a_handoff_the_view_and_packets_are_unchanged(self) -> None:
        add_map(self.root)
        project = compiler.load(self.root)
        self.assertNotIn("handoff", json.dumps(analytics.module_view(project, "M-MAP")))
        self.assertEqual(analytics.context(project, "T-TWO")["task"]["dependencies"],
                         [{"id": "T-ONE", "done": True, "status": "DONE"}])


TICKETS_WITH_GRILLING = (
    ticket("T-MA", "DONE", "research").replace("- Evidence: —", "- Evidence: Read three sources.")
    + ticket("T-MB", "TODO", "research", "T-MA")
    + ticket("T-MD", "TODO", "grilling", "T-MA")
    + ticket("T-MF", "WITHDRAWN", "research").replace("- Governed by: none", "- Governed by: none\n- Withdrawn by: ADR-001")
    + ticket("T-MK", "WIP", "grilling").replace("- Owner: unassigned", "- Owner: agent-one\n- Claimed: 2026-12-01")
    + ticket("T-ML", "TODO", "grilling", "T-MB")
)


if __name__ == "__main__":
    unittest.main()
