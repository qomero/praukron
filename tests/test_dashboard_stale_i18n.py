"""The out-of-date notice never shifts the dashboard's translations (T-DASH-STALE-I18N-01).

The page script pairs the n-th visible text node with the n-th recorded source
text. These tests walk a marked page the way the script does and check that
every node rendered before the write still pairs with its own source.
"""

from __future__ import annotations

import html
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from praukron import dashboard, i18n, layout  # noqa: E402
from test_perf_scale import run  # noqa: E402
from test_praukron import FixtureCase  # noqa: E402

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
        "track", "wbr"}
# The filter of the page script before this fix, as 4.4.0 and 4.5.0 render it.
OLD_FILTER = "closest('script,style,code,pre')"
NEW_FILTER = "closest('script,style,code,pre,[data-i18n-skip]')"


class TextNodes(HTMLParser):
    """Collect visible text nodes in document order, as the page script's uiNodes does."""

    def __init__(self, skip_marked: bool):
        super().__init__(convert_charrefs=True)
        self.skip_marked = skip_marked
        self.stack: list[tuple[str, bool, bool]] = []  # (tag, data-i18n-skip, the notice)
        self.nodes: list[tuple[str, bool]] = []  # (text, inside the notice)

    def excluded(self) -> bool:
        return any(tag in {"script", "style", "code", "pre"} or (self.skip_marked and skip)
                   for tag, skip, _ in self.stack)

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        names = dict(attrs)
        self.stack.append((tag, "data-i18n-skip" in names, "stale-notice" in (names.get("class") or "").split()))

    def handle_startendtag(self, tag, attrs):
        pass

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if not data.strip() or self.excluded():
            return
        notice = any(inside for _, _, inside in self.stack)
        self.nodes.append((data, notice))


def nodes(page: str, skip_marked: bool) -> list[tuple[str, bool]]:
    parser = TextNodes(skip_marked)
    parser.feed(page)
    parser.close()
    return parser.nodes


def texts(page: str) -> list[str]:
    return json.loads(re.search(r'id="i18n-data">(.*?)</script>', page, re.S)[1].replace("<\\/", "</"))["texts"]


def rendered(source: str, lang: str) -> str:
    """What the renderer writes for a recorded source text."""
    return html.unescape(i18n.unmark(source if lang == "en" else i18n.translate(source, lang)))


class TestStaleNoticeKeepsTranslationsAligned(FixtureCase):
    def setUp(self):
        super().setUp()
        self.page = self.root / layout.COMPILED_DIR / "dashboard.html"
        self.writes = 0

    def render(self, lang: str) -> str:
        code, out = run(self.root, "dashboard", "--lang", lang)
        self.assertEqual(code, 0, out)
        return self.page.read_text(encoding="utf-8")

    def mark(self) -> str:
        self.writes += 1
        code, out = run(self.root, "journal", "append", "--input", "-",
                        stdin=json.dumps({"title": f"Recorded later {self.writes}", "body": "After the page was rendered."}))
        self.assertEqual(code, 0, out)
        page = self.page.read_text(encoding="utf-8")
        self.assertEqual(page.count('class="stale-notice"'), 1)
        return page

    def assert_aligned(self, page: str, sources: list[str], lang: str, skip_marked: bool) -> list[tuple[str, bool]]:
        found = nodes(page, skip_marked)
        self.assertGreaterEqual(len(found), len(sources))
        for index, source in enumerate(sources):
            text, notice = found[index]
            self.assertFalse(notice, f"node {index} is the notice, expected {source!r}")
            self.assertEqual(text, rendered(source, lang), f"node {index} is paired with the wrong source")
        return found[len(sources):]

    def test_every_rendered_node_keeps_its_source_and_the_notice_maps_to_none(self):
        for lang, words in (("vi", "Trang này đã cũ"), ("en", "This page is out of date")):
            with self.subTest(lang=lang):
                fresh = self.render(lang)
                sources = texts(fresh)
                self.assertTrue(sources)
                self.assertEqual(len(nodes(fresh, True)), len(sources))
                stale = self.mark()
                self.assertIn(words, stale)
                self.assertEqual(texts(stale), sources)
                # The current script skips the notice: the map is exactly the recorded one.
                self.assertEqual(self.assert_aligned(stale, sources, lang, skip_marked=True), [])
                self.assertIn(NEW_FILTER, stale)

    def test_a_page_with_the_old_script_stays_aligned_and_shows_the_notice_on_top(self):
        for lang, words in (("vi", "Trang này đã cũ"), ("en", "This page is out of date")):
            with self.subTest(lang=lang):
                fresh = self.render(lang)
                # Reproduce a page rendered by 4.4.0 or 4.5.0: its script has no skip rule.
                self.assertEqual(fresh.count(NEW_FILTER), 1)
                self.page.write_text(fresh.replace(NEW_FILTER, OLD_FILTER), encoding="utf-8")
                sources = texts(fresh)
                stale = self.mark()
                self.assertIn(OLD_FILTER, stale)
                # The old script maps the notice too, but only after every recorded node.
                rest = self.assert_aligned(stale, sources, lang, skip_marked=False)
                self.assertTrue(rest)
                self.assertTrue(all(notice for _, notice in rest))
                self.assertIn(words, "".join(text for text, _ in rest))
                notice = stale[stale.index('<p class="stale-notice"'):]
                self.assert_on_top_without_covering(stale)
                self.assertRegex(stale, r'class="stale-notice"[^<]*(?:<(?!/p>)[^<]*)*</p>\s*</body>')

    def assert_on_top_without_covering(self, page: str) -> None:
        """The notice is the first box of the window and lies over nothing."""
        start = page.index('<p class="stale-notice"')
        style = re.search(r'style="([^"]*)"', page[start:page.index(">", start)])[1]
        declarations = dict(item.split(":", 1) for item in style.split(";") if item)
        # In the flow: not positioned, so it cannot lie over the header or any control.
        self.assertNotIn("position", declarations)
        self.assertNotIn("transform", declarations)
        self.assertNotIn("z-index", declarations)
        self.assertEqual(declarations["margin"], "0")
        # Ordered ahead of everything else in a column body: the top of the window.
        self.assertEqual(declarations["order"], "-1")
        sheet = re.search(r"<style>(.*?)</style>", page[start:page.index("</p>", start)], re.S)[1]
        self.assertIn("body{display:flex;flex-direction:column}", sheet)
        # The one-screen shell, 100vh tall on wide windows, gives up the notice's
        # height instead of running under it: the header moves down.
        self.assertIn("html.js .shell { display: grid; height: 100vh;", page)
        self.assertIn("@media (min-width:900px){html.js body>.shell{height:auto;flex:1 1 auto;min-height:0}}", sheet)
        self.assertIn('<body>\n<a class="skip"', page)
        self.assertIn('\n<div class="shell">', page)
        # Every other child of the body keeps order 0, so the header comes right after it.
        head = page[page.index("<head>"):page.index("</head>")]
        ordered = [m[1].strip() for m in re.finditer(r"([^{}]*)\{[^{}]*(?<![\w-])order\s*:", head)]
        self.assertTrue(all(selector.startswith(".toptabs ") for selector in ordered), ordered)

    def test_the_notice_sits_at_the_top_and_covers_no_control(self):
        for lang in ("vi", "en"):
            with self.subTest(lang=lang):
                self.render(lang)
                self.assert_on_top_without_covering(self.mark())

    def test_the_notice_before_the_fix_shifted_the_labels(self):
        # The same walk detects the defect: a notice where the page used to put it.
        fresh = self.render("vi")
        sources = texts(fresh)
        shifted = fresh.replace(dashboard.STALE_MARKER, '<p class="stale-notice">Trang này đã cũ <code>x</code></p>', 1)
        found = nodes(shifted, skip_marked=False)
        self.assertTrue(any(found[i][1] or found[i][0] != rendered(s, "vi") for i, s in enumerate(sources)))


if __name__ == "__main__":
    unittest.main()
