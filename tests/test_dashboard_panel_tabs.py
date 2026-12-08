"""One right panel with two tabs, and four tabs with subtabs (T-DASH-SHELL-02).

The page is checked as text, and, where node is installed, the parts of its
script that choose a tab, a subtab and the map's opening scale are run against
a small stand-in for the page. A browser is not available here: the layout
checks read the CSS rules that decide the width of the main area.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, dashboard, i18n, shell  # noqa: E402
from test_dashboard_shell import ShellCase  # noqa: E402

NODE = shutil.which("node")


def run_js(program: str) -> dict:
    out = subprocess.run([NODE, "-"], input=program, capture_output=True, text=True, timeout=60,
                         encoding="utf-8")
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def between(text: str, start: str, end: str) -> str:
    return start + text.split(start, 1)[1].split(end, 1)[0]


def rule(css: str, selector: str) -> str:
    """The declarations of the first rule written for exactly this selector:
    the one outside any media query, which comes first in the page."""
    found = re.findall(r"(?:^|[}\n])\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", css)
    if not found:
        raise AssertionError(f"{selector}: no rule")
    return found[0]


# Tables laid out to fit their box (the progress and status charts of Home and
# Work › Breakdown) need no wrapper; every other table in the main area does.
FITTING_TABLES = {"progress-chart", "status-table"}


def scrolling_classes(css: str) -> set[str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    return {sel.strip()[1:] for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", css)
            if re.search(r"overflow(?:-x)?:\s*auto", body) and re.fullmatch(r"\s*\.[\w-]+\s*", sel)}


def loose_tables(page: str) -> list[str]:
    """Tables in the main area with no ancestor that scrolls sideways itself.

    A wide table (the code tables of Audit › Records, whose path cells do not
    wrap) must scroll inside such a wrapper, so it never widens the main area."""
    from html.parser import HTMLParser
    scrolling = scrolling_classes("\n".join(re.findall(r"<style>(.*?)</style>", page, re.S)))
    assert {"code-table", "tablewrap", "shell-pane", "table-scroll"} <= scrolling, scrolling

    class Tables(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.stack, self.loose = [], []

        def handle_starttag(self, tag, attrs):
            if tag in ("br", "img", "input", "meta", "link", "hr", "col", "source", "wbr"):
                return
            attrs = dict(attrs)
            classes = set((attrs.get("class") or "").split())
            if tag == "table" and any(t == "main" for t, _ in self.stack) \
                    and not any(c & scrolling for _, c in self.stack) and not classes & FITTING_TABLES:
                self.loose.append(attrs.get("class") or attrs.get("id") or "table")
            self.stack.append((tag, classes))

        def handle_endtag(self, tag):
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i:]
                    break

    parser = Tables()
    parser.feed(page)
    return parser.loose


# Where each section reachable before this layout lives now: its anchor, then
# the tab and subtab ("" for a tab without subtabs).
PLACES = (
    ('id="lanes"', "work", "map"), ('id="panel-graph"', "work", "map"),
    ('class="work-board"', "work", "list"), ('id="work-critical"', "work", "list"),
    ('id="panel-tasks"', "work", "list"), ('id="work-phases"', "work", "breakdown"),
    ('id="work-breakdown"', "work", "breakdown"),
    ('aria-label="Actionable now"', "review", "now"), ('id="review-T-OWN"', "review", "now"),
    ('aria-label="Upcoming decisions"', "review", "upcoming"),
    ('class="review-tools"', "review", "assumptions"), ('id="assumption-A-1"', "review", "assumptions"),
    ('id="panel-governance"', "audit", "evidence"), ('id="criterion-', "audit", "evidence"),
    ('id="p-findings"', "audit", "evidence"),
    ('id="panel-decisions"', "audit", "decisions"), ('id="response-', "audit", "decisions"),
    ('id="p-grants"', "audit", "decisions"),
    ('id="task-record-T-A1"', "audit", "records"), ('id="code-artifacts"', "audit", "records"),
    ('id="p-queue"', "audit", "records"), ('id="p-text"', "audit", "records"), ('id="p-rel"', "audit", "records"),
    ('id="panel-operations"', "audit", "operations"), ('id="panel-execution"', "audit", "operations"),
    ('id="p-journal"', "audit", "journal"), ('id="journal-', "audit", "journal"),
    ('class="next-action"', "home", ""), ('class="phase-overview"', "home", ""), ('class="home-figures"', "home", ""),
)


class PanelCase(ShellCase):
    maxDiff = None

    def places(self, page: str) -> dict[tuple[str, str], str]:
        """Each tab and subtab, and the markup that belongs to it alone."""
        out = {}
        for tab in ("home", "work", "review", "audit"):
            end = {"home": 'id="panel-work"', "work": 'id="panel-review"', "review": 'id="panel-audit"',
                   "audit": "<footer>"}[tab]
            body = page.split(f'id="panel-{tab}"', 1)[1].split(end, 1)[0]
            views = re.split(r'<section class="subview[^"]*" id="v-' + tab + r'-(\w+)"', body)
            if len(views) == 1:
                out[(tab, "")] = body
            for name, view in zip(views[1::2], views[2::2]):
                out[(tab, name)] = view
        return out


class TestRightPanel(PanelCase):
    """AC-T-DASH-SHELL-02-01."""

    def test_one_right_panel_with_two_tabs(self) -> None:
        page = self.page()
        self.assertEqual(page.count("<aside"), 1)
        side = between(page, '<aside id="side"', "</aside>")
        self.assertEqual(re.findall(r'role="tab" id="side-tab-(\w+)"', side), ["waiting", "details"])
        waiting = between(side, '<div id="side-waiting"', '<div id="side-details"')
        # Everything the strip held: its items, counts, filter, and the kinds not recorded.
        for part in ('id="waiting-cards"', 'data-select="T-OWN"', 'id="waiting-sum"', 'id="waiting-only"',
                     "Show only these and what they block", "not recorded"):
            self.assertIn(part, waiting)
        self.assertIn('<span class="count" data-waiting-count>4</span>', side)
        details = side.split('<div id="side-details"', 1)[1]
        for control in ('id="side-body"', 'id="side-h"'):
            self.assertIn(control, details)
        # Hide and Keep-on-select stay.
        self.assertIn('data-toggle="side"', side)
        self.assertIn('id="side-pin"', side)

    def test_no_strip_above_the_tabs_and_no_second_column_on_home(self) -> None:
        page = self.page()
        top = page.split('<div class="shell">', 1)[1].split('<nav class="toptabs"', 1)[0]
        self.assertNotIn("waiting", top.split("</header>", 1)[1])
        self.assertNotIn("shell-waiting {", shell.STYLE.split("/* The right panel's Waiting", 1)[0])
        home = rule(dashboard._MISSION_STYLE, ".home-layout")
        self.assertIn("grid-template-columns: minmax(0, 1fr);", home)
        self.assertNotIn("280px", home)
        self.assertNotRegex(dashboard._MISSION_STYLE, r'grid-template-areas: "phase action"')

    def test_it_opens_on_waiting_when_something_waits(self) -> None:
        page = self.page()
        self.assertIn('id="side-tab-waiting" data-side-tab="waiting" aria-controls="side-waiting" aria-selected="true"', page)
        self.assertIn('class="side-pane is-selected" data-pane="waiting"', page)
        quiet = shell.side_panel("", 0)
        self.assertIn('id="side-tab-details" data-side-tab="details" aria-controls="side-details" aria-selected="true"', quiet)
        self.assertIn("if (id) shSideTab('details');", shell.SCRIPT)

    @unittest.skipIf(NODE is None, "node is not installed")
    def test_selecting_switches_to_details_and_the_reader_can_switch_back(self) -> None:
        script = between(shell.SCRIPT, "const shSideTabs =", "function shOpenWaiting()")
        result = run_js("""
          const panes = {}; const pane = id => panes[id] || (panes[id] = {on: false, classList: {toggle(k, on) {panes[id].on = on;}}});
          const tabs = ['waiting', 'details'].map(name => ({dataset: {sideTab: name}, handlers: {}, attrs: {},
            getAttribute(k) {return k === 'aria-controls' ? 'side-' + name : this.attrs[k];},
            setAttribute(k, v) {this.attrs[k] = v;}, focus() {}, addEventListener(k, fn) {this.handlers[k] = fn;}}));
          const document = {querySelectorAll() {return tabs;}, getElementById: pane};
          const shState = {sel: null}; let SHELL = {waiting: {items: [{id: 'T-OWN'}]}};
        """ + script + """
          const opened = shSideOpening(); shSideTab(opened);
          const first = [shState.sideTab, panes['side-waiting'].on, panes['side-details'].on];
          shState.sel = 'T-OWN'; shSideTab('details');
          const selected = [shState.sideTab, panes['side-details'].on, shSideOpening()];
          tabs[0].handlers.click(); const back = [shState.sideTab, panes['side-waiting'].on, tabs[0].attrs['aria-selected']];
          shState.sel = null; SHELL = {waiting: {items: []}}; const none = shSideOpening();
          console.log(JSON.stringify({first, selected, back, none}));
        """)
        self.assertEqual(result["first"], ["waiting", True, False])
        self.assertEqual(result["selected"], ["details", True, "details"])
        self.assertEqual(result["back"], ["waiting", True, "true"])
        self.assertEqual(result["none"], "details")


class TestSubtabs(PanelCase):
    """AC-T-DASH-SHELL-02-02."""

    def test_each_tab_has_one_row_of_subtabs_or_none(self) -> None:
        page = self.page()
        self.assertEqual(re.findall(r'role="tab" id="tab-(\w+)"', page), ["home", "work", "review", "audit"])
        for tab, names in (("home", []), ("work", ["map", "list", "breakdown"]),
                           ("review", ["now", "upcoming", "assumptions", "permissions"]),
                           ("audit", ["evidence", "decisions", "records", "operations", "journal"])):
            panel = page.split(f'id="panel-{tab}"', 1)[1].split('class="panel"', 1)[0]
            self.assertEqual(re.findall(rf'data-subview="v-{tab}-(\w+)"', panel), names, tab)
            self.assertEqual(panel.count('class="subtabs"'), 1 if names else 0, tab)
        # The kinds of map are a switch inside the map, not a second row of tabs.
        self.assertEqual(page.count('class="subtabs"'), 3)
        self.assertNotIn('class="work-tabs"', page)
        self.assertNotIn('class="tabs diagram-tabs" role="tablist"', page)

    def test_the_link_strip_at_the_bottom_is_gone(self) -> None:
        page = self.page()
        for gone in ('id="bottom"', "shell-bottom", "btablist", 'id="queue-tab"', "Show the panel</button>",
                     "Review queue · Journal · Validation"):
            self.assertNotIn(gone, page)

    def test_every_section_is_in_exactly_one_tab_and_subtab(self) -> None:
        places = self.places(self.page())
        self.assertEqual(len(places), 13)
        for anchor, tab, sub in PLACES:
            holders = [place for place, body in places.items() if anchor in body]
            self.assertEqual(holders, [(tab, sub)], anchor)
        # The former accordions of Audit are sections now, not a row of disclosures.
        audit = "".join(body for (tab, _), body in places.items() if tab == "audit")
        for heading in ("Acceptance criteria and evidence", "Task records and implementation evidence", "Code artifacts",
                        "Execution diagnostics", "Responses and reconciliation history", "Journal history"):
            self.assertIn(f"<h2>{heading}</h2>", audit)
            self.assertNotIn(f"<summary>{heading}</summary>", audit)

    def test_every_new_label_is_catalogued(self) -> None:
        vi = i18n.CATALOGUES["vi"]["messages"]
        labels = [label for names in dashboard.SUBTABS.values() for _, label in names]
        labels += list(dashboard.SUBTAB_LABELS.values()) + [label for _, label in shell.SIDE_TABS]
        labels += ["Right panel", "Kind of map"] + [text for _, text in shell.KEYS]
        for label in labels:
            self.assertIn(label, vi)
            self.assertNotEqual(vi[label], label)
        page = dashboard.render(self.project, analytics.report(self.project), self.compiled, lang="vi")
        nav = re.findall(r'<nav class="subtabs"[^>]*>(.*?)</nav>', page)
        self.assertEqual(re.findall(r">([^<]+)</a>", nav[0]), ["Bản đồ", "Danh sách", "Phân tích"])

    @unittest.skipIf(NODE is None, "node is not installed")
    def test_old_links_land_on_the_same_content(self) -> None:
        page = self.page()
        ids = set(re.findall(r' id="([^"]+)"', page))
        script = dashboard._SCRIPT
        tables = between(script, "const TOP =", "const topTabs")
        # Every destination of the redirect tables is on the page.
        targets = re.findall(r":\s*'([\w-]+)'", tables.split("const LEGACY", 1)[1])
        for target in targets:
            self.assertTrue(target in ids or target in ("home", "work", "review", "audit"), target)
        places = self.places(page)
        where = {}
        for (tab, sub), body in places.items():
            for element in re.findall(r' id="([^"]+)"', body):
                where.setdefault(element, (tab, sub))
            if sub:
                where[f"v-{tab}-{sub}"] = (tab, sub)
        where["side-waiting"] = ("", "")
        mapping = json.dumps(where)
        functions = between(script, "function placeName(name)", "\ntopTabs.forEach")
        result = run_js("""
          const where = """ + mapping + """;
          const root = {dataset: {}};
          const el = id => {
            if (!(id in where)) return null;
            const [tab, sub] = where[id];
            return {id, tagName: 'SECTION', classList: {contains: k => (k === 'subview' && id.startsWith('v-'))},
              closest(sel) {
                if (sel === '.panel') return tab ? {id: 'panel-' + tab} : null;
                if (sel === '.subview') return sub ? {id: 'v-' + tab + '-' + sub} : null;
                return null;
              }};
          };
          const document = {documentElement: root, getElementById: el, querySelector() {return null;},
                            getElementById2: el};
          const topTabs = []; const window = {}; let opened = [];
          function selectSubview(id) { opened.push(id); }
          function positionHomeTimeline() {}
          function hashFor(n) { return n; }
          function currentPlace() { return root.dataset.tab; }
          const location = {hash: ''}; const history = {replaceState() {}};
          window.scrollTo = () => {};
        """ + tables + functions.replace("document.getElementById('main').scrollTop = 0;", "") + """
          const go = name => { opened = []; selectTab(name, {record: false}); return [root.dataset.tab, opened.pop() || '', isPlace(name)]; };
          const out = {};
          ['home', 'work', 'review', 'audit', 'panel-review', 'overview', 'assumptions', 'execution', 'graph', 'tasks',
           'operations', 'governance', 'decisions', 'panel-governance', 'work-view-critical', 'work-view-phases',
           'work-view-registry', 'work-view-graph', 'work-view-breakdown', 'v-audit-records', 'p-text',
           'task-record-T-A1', 'waiting'].forEach(name => { out[name] = go(name); });
          console.log(JSON.stringify(out));
        """)
        expected = {
            "home": ["home", "", True], "work": ["work", "", True], "review": ["review", "", True],
            "audit": ["audit", "", True], "panel-review": ["review", "", True], "overview": ["home", "", True],
            "assumptions": ["review", "v-review-assumptions", True], "execution": ["work", "", True],
            "graph": ["work", "v-work-map", True], "tasks": ["work", "v-work-list", True],
            "operations": ["audit", "v-audit-operations", True], "governance": ["audit", "v-audit-evidence", True],
            "decisions": ["audit", "v-audit-decisions", True], "panel-governance": ["audit", "v-audit-evidence", True],
            "work-view-critical": ["work", "v-work-list", True], "work-view-phases": ["work", "v-work-breakdown", True],
            "work-view-registry": ["work", "v-work-list", True], "work-view-graph": ["work", "v-work-map", True],
            "work-view-breakdown": ["work", "v-work-breakdown", True], "v-audit-records": ["audit", "v-audit-records", True],
            # A record is revealed on its own; it still opens its tab and subtab.
            "p-text": ["audit", "v-audit-records", False], "task-record-T-A1": ["audit", "v-audit-records", False],
            "waiting": ["home", "", True],
        }
        self.assertEqual(result, expected)
        # The record links and the moved sections keep their anchors.
        for anchor in ("panel-tasks", "panel-graph", "panel-operations", "panel-governance", "panel-decisions",
                       "panel-execution", "p-queue", "p-journal", "p-findings", "p-grants", "p-text", "p-rel",
                       "waiting", "needs-you", "code-artifacts"):
            self.assertIn(anchor, ids)
        # A reveal walks up through the subtab and the right panel's tab.
        reveal = between(dashboard._MISSION_SCRIPT, "function reveal(target)", "const globalSearch")
        self.assertIn("if (node.classList.contains('subview')) selectSubview(node.id);", reveal)
        self.assertIn("shSideTab(node.dataset.pane)", reveal)

    @unittest.skipIf(NODE is None, "node is not installed")
    def test_the_head_script_opens_the_tab_of_an_old_or_new_link(self) -> None:
        boot = dashboard._BOOT
        out = {}
        for hash_ in ("", "#v-audit-records", "#work-view-registry", "#work-critical", "#tasks", "#panel-review",
                      "#assumptions", "#task-record-T-1"):
            out[hash_] = run_js("""
              const attrs = {}; const document = {documentElement: {className: '', setAttribute(k, v) {attrs[k] = v;}}};
              const location = {hash: '""" + hash_ + """'}; const localStorage = {getItem() {return null;}};
              const window = {matchMedia: () => ({matches: false})}; const matchMedia = window.matchMedia;
            """ + boot + "\nconsole.log(JSON.stringify(attrs['data-tab']));")
        self.assertEqual(out, {"": "work", "#v-audit-records": "audit", "#work-view-registry": "work",
                               "#work-critical": "work", "#tasks": "work", "#panel-review": "review",
                               "#assumptions": "review", "#task-record-T-1": "home"})


class TestLayout(PanelCase):
    """AC-T-DASH-SHELL-02-03.

    What this can catch: the rule that made the main area 20 px wider than its
    box (a scroll container with inline padding, holding a sticky head that
    reaches into that padding with negative margins; the browser adds the
    end padding after the overflowing head), rows that scroll sideways instead
    of wrapping, and a map that opens below the readable scale. What it cannot
    catch: a width only a browser computes, such as a long word in a narrow
    column; the coordinator's browser check covers that."""

    def css(self) -> str:
        page = self.page()
        return "\n".join(re.findall(r"<style>(.*?)</style>", page, re.S))

    def test_the_scroll_container_has_no_inline_padding_the_sticky_head_reaches_into(self) -> None:
        css = self.css()
        container = rule(css, "html.js .shell-middle > main")
        self.assertIn("overflow: auto", container)
        padding = re.search(r"padding:\s*([^;]+);", container).group(1).split()
        inline = padding[1] if len(padding) > 1 else padding[0]
        self.assertEqual(inline, "0", "the main area scrolls sideways by its own inline padding")
        # The sticky head still spans the gutters, which now belong to the content.
        head = rule(css, ".stickyhead")
        gutter = re.search(r"margin:\s*0\s+-(\d+)px", head).group(1)
        self.assertIn(f"padding-inline: {gutter}px", rule(css, "html.js .shell-middle > main > .layout, "
                                                                "html.js .shell-middle > main > footer"))

    def test_every_table_in_the_main_area_scrolls_inside_its_own_wrapper(self) -> None:
        for interactive in (False, True):
            self.assertEqual(loose_tables(self.page(interactive)), [], interactive)

    def test_rows_wrap_instead_of_scrolling_sideways(self) -> None:
        css = self.css()
        self.assertIn("flex-wrap: wrap", rule(css, ".subtabs"))
        self.assertNotIn("overflow-x", rule(css, ".subtabs"))
        self.assertIn("flex-wrap: wrap", rule(css, ".side-tabs"))
        self.assertIn("flex-direction: column", rule(css, ".wcards"))
        self.assertNotIn("overflow-x", rule(css, ".wcards"))
        self.assertIn("min-width: 0", rule(css, ".wcard"))
        self.assertIn("overflow-wrap: anywhere", rule(css, ".side-pane"))
        self.assertIn("flex-wrap: wrap", rule(css, "html.js .diagram-switch") + rule(css, ".diagram-switch"))

    def test_the_vietnamese_page_has_the_same_structure(self) -> None:
        en = self.page()
        vi = dashboard.render(self.project, analytics.report(self.project), self.compiled, lang="vi")
        shape = lambda page: (re.findall(r' id="(v-[\w-]+|side-[\w-]+|tab-[\w-]+)"', page),
                              re.findall(r"<style>(.*?)</style>", page, re.S))
        self.assertEqual(shape(vi), shape(en))

    @unittest.skipIf(NODE is None, "node is not installed")
    def test_the_map_opens_where_labels_read_at_11_px_and_fit_all_stays(self) -> None:
        script = shell.SCRIPT
        fit = between(script, "function lApply(mode)", "function lFrameFocus()")
        label = float(re.search(r"\.l-node text \{ font-size: (\d+(?:\.\d+)?)px", shell.STYLE).group(1))
        result = run_js("""
          const shState = {tf: {x: 0, y: 0, k: 1}, view: 'lanes'}; let lPassed = new Map();
          const lWorld = {setAttribute() {}}; const lSvg = {classList: {toggle() {}}};
          const lStage = {getBoundingClientRect: () => ({width: 900, height: 420})};
          const L = {nodes: new Map()};
          for (let i = 0; i < 400; i++) L.nodes.set('T-' + i, {id: 'T-' + i, kind: 'task', rec: {phase: i < 300 ? 'P2' : 'P1'},
            pos: [i * 30, (i % 40) * 22]});
          const SHELL = {lanes: {columns: [{id: 'P2', x: 0, w: 9000}], bands: [{phase: 'P2', y: 0, h: 2000}]}};
          const V3 = {};
        """ + fit + """
          lFitPhase('P2'); const lanes = shState.tf.k;
          shState.view = 'force'; lFitPhase('P2'); const force = shState.tf.k;
          lFit(); const all = shState.tf.k;
          console.log(JSON.stringify({lanes, force, all}));
        """)
        self.assertGreaterEqual(result["lanes"] * label, 11)
        self.assertGreaterEqual(result["force"] * label, 11)
        # Fit all still shows everything, smaller.
        self.assertLess(result["all"], result["lanes"])
        self.assertIn('id="lanes-fit"', self.page())
        self.assertIn("document.getElementById('lanes-fit').addEventListener('click', lFit);", script)
        # On the lanes a label shows from the opening scale on.
        self.assertIn("lSvg.classList.toggle('near', k > 0.8);", script)


class TestRecordsTables(unittest.TestCase):
    """AC-T-DASH-SHELL-02-03: Audit › Records, with code references and scope
    deviations (paths in cells that do not wrap), never widens the main area."""

    def test_the_code_tables_of_records_scroll_inside_their_own_box(self) -> None:
        from test_scope_compare import ScopeCase

        class Case(ScopeCase):
            def runTest(self) -> None:
                pass

        case = Case()
        case.setUp()
        self.addCleanup(case.doCleanups)
        css_rules = None
        for lang in ("en", "vi"):
            page = case.page(lang)
            records = page.split('id="v-audit-records"', 1)[1].split('<section class="subview', 1)[0]
            # The fixture puts both kinds of code table and an artifact heading in Records.
            self.assertIn('<div class="code-table scope-deviations">', records)
            self.assertIn('<div class="code-refs">', records)
            self.assertIn('<article class="artifact"', records)
            self.assertEqual(loose_tables(page), [], lang)
            css_rules = "\n".join(re.findall(r"<style>(.*?)</style>", page, re.S))
        # The cells keep their paths on one line; the wrapper scrolls instead.
        self.assertIn("white-space: nowrap", rule(css_rules, ".code-table td:not(:first-child)"))
        self.assertIn("overflow-x: auto", rule(css_rules, ".code-table"))
        # A path in a heading has no break point: it breaks at the edge of the main area.
        self.assertIn("overflow-wrap: break-word", rule(css_rules, "main"))


if __name__ == "__main__":
    unittest.main()
