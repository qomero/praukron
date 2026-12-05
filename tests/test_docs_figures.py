"""No hand-written figure in the public documents can go stale (issue 143).

README.md, CONTRIBUTING.md and docs/ state no count of tests and no present
version by hand: CI publishes both on every run (the run's summary and a
notice, from `.github/workflows/ci.yml`); README shows a badge that reads the
version from GitHub Releases and points to that run and to the latest release. Versions that date a past event (an install example, a
dated report, "since 4.3.0") are history and stay. Measured claims that cannot
be reproduced from this repository say that they are self-reported.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

VERSION = r"v?\d+\.\d+\.\d+"
COUNT_OF_TESTS = re.compile(
    r"(?i)\b\d[\d,]*\s+(?:unit\s+|installer\s+|regression\s+|passing\s+)?(?:tests|test\s+cases)\b")
PRESENT_VERSION = (
    re.compile(rf"(?i)\b(?:current|latest|newest|present)\s+(?:release|version)\b[^.\n]{{0,40}}\b{VERSION}"),
    re.compile(rf"(?i)\b{VERSION}\b[^.\n]{{0,20}}\bis\s+(?:the\s+)?(?:current|latest|newest)\b"),
    re.compile(rf"(?i)\breleased\s+version\s+is\s+{VERSION}"),
    re.compile(r"(?i)img\.shields\.io/badge/(?:version|release|tests)-"),
)


def documents() -> list:
    return [ROOT / "README.md", ROOT / "CONTRIBUTING.md"] + sorted((ROOT / "docs").rglob("*.md"))


def flat(path: Path) -> str:
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def hand_written_figures(body: str) -> list:
    found = [m.group(0) for m in COUNT_OF_TESTS.finditer(body)]
    for pattern in PRESENT_VERSION:
        found += [m.group(0) for m in pattern.finditer(body)]
    return found


class TestTheGuardCatches(unittest.TestCase):
    """The patterns find the figures issue 143 reported, so a pass means something."""

    def test_counts_of_tests_are_found(self) -> None:
        for sample in ("1618 unit tests plus an installer regression suite",
                       "Validation: 316 unit tests (all pass)", "the suite runs 1,645 tests",
                       "297 tests pass"):
            with self.subTest(sample=sample):
                self.assertTrue(hand_written_figures(sample))

    def test_present_versions_are_found(self) -> None:
        for sample in ("The current release is v4.4.0.", "the latest version, 4.4.0, adds",
                       "4.4.0 is the current release", "![v](https://img.shields.io/badge/version-4.4.0-blue)"):
            with self.subTest(sample=sample):
                self.assertTrue(hand_written_figures(sample))

    def test_history_is_not_found(self) -> None:
        for sample in ("That is this repository at v0.4.6.", "the extension ships since 4.3.0",
                       "`--ref v1.1.0` for the first Praukron release", "A real run of Praukron 4.4.0",
                       "two tests", "The current release is the one marked Latest"):
            with self.subTest(sample=sample):
                self.assertEqual(hand_written_figures(sample), [])


class TestNoHandWrittenFigures(unittest.TestCase):
    def test_no_count_of_tests_or_present_version_is_written_by_hand(self) -> None:
        for path in documents():
            with self.subTest(document=str(path.relative_to(ROOT))):
                self.assertEqual(hand_written_figures(flat(path)), [],
                                 "state this figure through CI, not by hand")


class TestCIPublishesTheFigures(unittest.TestCase):
    def test_ci_publishes_the_version_and_the_count_of_tests(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("python -m unittest discover -s tests 2>&1 | tee unit-suite.log", workflow)
        self.assertIn("^Ran [0-9]+ tests? ", workflow)
        self.assertIn("$(cat VERSION)", workflow)
        self.assertIn('>> "$GITHUB_STEP_SUMMARY"', workflow)
        self.assertIn("::notice title=Unit suite::", workflow)
        self.assertIn("shell: bash", workflow, "bash runs the pipe with pipefail, so a failing suite still fails")
        self.assertNotRegex(workflow, r"contents:\s*write")

    def test_readme_points_to_ci_and_the_latest_release(self) -> None:
        readme = flat(ROOT / "README.md")
        self.assertIn("https://github.com/qomero/praukron/actions/workflows/ci.yml/badge.svg?branch=main", readme)
        self.assertIn("each run's summary states the version it tested and how many tests it ran", readme)
        self.assertIn("https://github.com/qomero/praukron/releases/latest", readme)
        self.assertIn("[![Latest release](https://img.shields.io/github/v/release/qomero/praukron?label=release)]"
                      "(https://github.com/qomero/praukron/releases/latest)", readme)


class TestMeasuredClaimsSayWhereTheyStand(unittest.TestCase):
    def test_claims_without_published_raw_output_are_marked_self_reported(self) -> None:
        readme = flat(ROOT / "README.md")
        self.assertRegex(readme, r"arbitration order settled\. This is self-reported")
        self.assertRegex(readme, r"\(\[results\]\(docs/pilot-2026-09-22\.md\), self-reported")
        for name in ("docs/benchmarks.md", "docs/write-tokens-2026-10-16.md", "docs/pilot-2026-09-21.md",
                     "docs/pilot-2026-09-22.md", "docs/code-graph.md", "docs/GUIDE.md", "docs/PRODUCT-THESIS.md"):
            with self.subTest(document=name):
                self.assertRegex(flat(ROOT / name), r"(?i)self-reported")


if __name__ == "__main__":
    unittest.main()
