"""The CI path for documentation-only pull requests: the classifier and the link check."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("ci_docs", ROOT / "scripts" / "ci_docs.py")
ci_docs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_docs)


class Classify(unittest.TestCase):
    def test_markdown_docs_and_changelog_fragments_are_documentation_only(self):
        self.assertTrue(ci_docs.documentation_only(
            ["README.md", "docs/GUIDE.md", "docs/assets/map.svg", "changelog.d/T-X-01.md", "CONTRIBUTING.md"]))

    def test_any_other_file_runs_the_full_matrix(self):
        for other in ("AGENTS.md", "templates/chronicle/README.md", ".praukron/commands/pkr-work.md",
                      ".claude/commands/pkr-work.md", ".opencode/commands/pkr-work.md",
                      ".agents/skills/praukron/SKILL.md", "vendor/wayfinder/README.md", "install.sh",
                      "src/praukron/cli.py", "tests/test_x.py", ".github/workflows/ci.yml",
                      "scripts/ci_docs.py", "VERSION"):
            with self.subTest(other=other):
                self.assertFalse(ci_docs.documentation_only(["README.md", other]))

    def test_no_changed_file_is_not_documentation_only(self):
        self.assertFalse(ci_docs.documentation_only([]))
        self.assertFalse(ci_docs.documentation_only(["", "  "]))

    def test_workflow_runs_the_light_job_only_on_a_documentation_only_pull_request(self):
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        self.assertIn("if: needs.changes.outputs.docs-only == 'true'", workflow)
        self.assertIn("if: needs.changes.outputs.docs-only != 'true'", workflow)
        self.assertIn('if [ "$EVENT" = "pull_request" ]; then', workflow)
        self.assertIn("python scripts/ci_docs.py links $FILES", workflow)


class Links(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("# A\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, text):
        path = self.root / "README.md"
        path.write_text(text, encoding="utf-8")
        return path

    def test_resolving_and_external_links_pass(self):
        path = self.write('[a](docs/a.md#top) [w](https://example.com) [s](#here)\n'
                          '<img src="docs/a.md">\n[ref]: docs/a.md\n')
        self.assertEqual(ci_docs.broken_links(path), [])

    def test_a_missing_target_is_reported_with_its_line(self):
        path = self.write("ok\n[b](docs/missing.md#x)\n")
        self.assertEqual(ci_docs.broken_links(path), [f"{path}:2: docs/missing.md#x"])

    def test_links_in_code_are_ignored(self):
        path = self.write("```\n[b](missing.md)\n```\n`[c](gone.md)`\n")
        self.assertEqual(ci_docs.broken_links(path), [])

    def test_the_command_exits_nonzero_on_a_broken_link(self):
        good = self.write("[a](docs/a.md)\n")
        self.assertEqual(ci_docs.main(["links", str(good), str(self.root / "deleted.md")]), 0)
        bad = self.root / "docs" / "b.md"
        bad.write_text("[x](nope.md)\n", encoding="utf-8")
        self.assertEqual(ci_docs.main(["links", str(bad)]), 1)


if __name__ == "__main__":
    unittest.main()
