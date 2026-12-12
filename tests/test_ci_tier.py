"""The CI tier of a run: which triggers and changed files get which jobs."""

import ast
import contextlib
import importlib.util
import io
import re
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("ci_tier", ROOT / "scripts" / "ci_tier.py")
ci_tier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_tier)

WORKFLOWS = ROOT / ".github" / "workflows"


def tier(*paths, event="pull_request", head_ref="qomero/some-task"):
    return ci_tier.classify(event, head_ref, paths)[0]


def job(name):
    """The text of one job of ci.yml."""
    workflow = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    return re.search(rf"^  {name}:\n(.*?)(?=^  \S|\Z)", workflow, re.M | re.S).group(1)


class LightTier(unittest.TestCase):
    """AC-T-CI-TIERS-01-01: code outside the platform-sensitive areas."""

    def test_code_outside_the_areas_gets_the_light_tier(self):
        for path in ("src/praukron/why.py", "src/praukron/dashboard.py", "tests/test_why.py",
                     "AGENTS.md", ".praukron/commands/pkr-work.md", "scripts/changelog.py",
                     "vendor/wayfinder/UPSTREAM.md"):
            with self.subTest(path=path):
                self.assertEqual(tier(path, "README.md", "changelog.d/T-X-01.md"), "light")

    def test_documentation_about_an_area_does_not_make_code_sensitive(self):
        self.assertEqual(tier("native/graph/README.md", "src/praukron/why.py"), "light")

    def test_the_light_job_is_one_ubuntu_job_with_both_suites(self):
        light = job("light")
        self.assertIn("if: needs.changes.outputs.tier == 'light'", light)
        self.assertIn("runs-on: ubuntu-", light)
        self.assertNotIn("matrix", light)
        self.assertIn("python -m unittest discover -s tests", light)
        self.assertIn("sh tests/install.sh", light)

    def test_the_matrix_runs_only_in_the_full_tier(self):
        tests = job("tests")
        self.assertIn("if: needs.changes.outputs.tier == 'full'", tests)
        for system in ("ubuntu-latest", "macos-latest", "windows-latest"):
            self.assertIn(system, tests)


class SensitiveAreas(unittest.TestCase):
    """AC-T-CI-TIERS-01-02: a platform-sensitive area gets the full matrix."""

    EXAMPLES = {
        "native library": ("native/graph/src/lib.rs", "src/praukron/engine.py", "src/praukron/scope.py",
                           "tests/test_engine_library.py"),
        "dashboard server": ("src/praukron/serve.py", "tests/test_serve.py"),
        "SQLite": ("src/praukron/chronicle_index.py", "tests/test_chronicle_index_parity.py"),
        "file system and processes": ("src/praukron/respond.py", "src/praukron/mutate.py",
                                      "src/praukron/archive.py", ".gitattributes"),
        "installer": ("install.sh", "tests/install.sh", "templates/chronicle/README.md",
                      ".praukron/praukron", ".praukron/praukron.cmd"),
        "CI": (".github/workflows/ci.yml", "scripts/ci_tier.py", "scripts/ci_docs.py", "tests/test_ci_tier.py"),
    }

    def test_each_area_gets_the_full_matrix_and_is_named_in_the_reason(self):
        self.assertEqual(set(self.EXAMPLES), set(ci_tier.SENSITIVE_AREAS))
        for area, paths in self.EXAMPLES.items():
            for path in paths:
                with self.subTest(area=area, path=path):
                    chosen, reason = ci_tier.classify("pull_request", "qomero/x", ["src/praukron/why.py", path])
                    self.assertEqual(chosen, "full")
                    self.assertIn(path, reason)
                    self.assertTrue(reason.endswith(area), reason)

    def test_every_listed_pattern_matches_a_file(self):
        for area, patterns in ci_tier.SENSITIVE_AREAS.items():
            for pattern in patterns:
                with self.subTest(area=area, pattern=pattern):
                    self.assertTrue(any(path.is_file() for path in ROOT.glob(pattern.replace("/*", "/**/*"))))

    def test_every_path_of_the_graph_workflow_is_listed(self):
        text = (WORKFLOWS / "graph-library.yml").read_text(encoding="utf-8")
        paths = re.findall(r'^      - "([^"]+)"$', text.split("workflow_dispatch:")[0], re.M)
        self.assertIn("src/praukron/engine.py", paths)
        for path in paths:
            with self.subTest(path=path):
                self.assertIsNotNone(ci_tier.sensitive_area(path.replace("**", "src/lib.rs")))

    def test_every_runtime_module_with_platform_dependent_calls_is_listed(self):
        modules = {"ctypes", "fcntl", "http", "msvcrt", "multiprocessing", "platform", "shutil", "signal",
                   "socket", "socketserver", "sqlite3", "subprocess", "tempfile", "threading"}
        methods = {"chmod", "fsync", "hardlink_to", "is_symlink", "kill", "rmdir", "samefile",
                   "symlink_to", "unlink"}
        os_names = {"link", "name", "open", "rename", "replace"}
        for path in sorted((ROOT / "src" / "praukron").glob("*.py")):
            used = set()
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    used |= {alias.name.split(".")[0] for alias in node.names} & modules
                elif isinstance(node, ast.ImportFrom) and not node.level:
                    used |= {node.module.split(".")[0]} & modules
                elif isinstance(node, ast.Attribute):
                    on_os = isinstance(node.value, ast.Name) and node.value.id == "os"
                    if node.attr in methods or (on_os and node.attr in os_names):
                        used.add(node.attr)
            if used:
                with self.subTest(module=path.name):
                    self.assertIsNotNone(
                        ci_tier.sensitive_area(f"src/praukron/{path.name}"),
                        f"{path.name} uses {sorted(used)}: add it to SENSITIVE_AREAS in scripts/ci_tier.py")

    # Each builds temporary Git repositories and runs git as a child process.
    FULL_SCOPE_TESTS = {"tests/test_scope_attribution.py", "tests/test_scope_capture.py",
                        "tests/test_scope_reflog.py", "tests/test_scope_symbols.py"}
    # Compares records in a fixture: no Git or child process. Its writes go through
    # mutate.py, which is in SENSITIVE_AREAS itself.
    LIGHT_SCOPE_TESTS = {"tests/test_scope_compare.py"}

    def test_a_change_to_the_scope_comparison_gets_the_light_tier(self):
        """AC-T-CI-TIERS-SCOPE-01-01."""
        self.assertEqual(tier("src/praukron/scope_compare.py", "tests/test_scope_compare.py",
                              "changelog.d/T-X-01.md"), "light")

    def test_each_scope_test_that_runs_git_gets_the_full_matrix(self):
        """AC-T-CI-TIERS-SCOPE-01-02."""
        for path in sorted(self.FULL_SCOPE_TESTS):
            with self.subTest(path=path):
                self.assertEqual(tier(path), "full")

    def test_every_scope_test_module_is_in_one_of_the_two_lists(self):
        found = {f"tests/{path.name}" for path in (ROOT / "tests").glob("test_scope*.py")}
        self.assertEqual(
            found, self.FULL_SCOPE_TESTS | self.LIGHT_SCOPE_TESTS,
            "a scope test that runs Git, child processes or platform file handling goes in SENSITIVE_AREAS "
            "of scripts/ci_tier.py and FULL_SCOPE_TESTS; any other goes in LIGHT_SCOPE_TESTS")
        for path in sorted(self.LIGHT_SCOPE_TESTS):
            with self.subTest(path=path):
                self.assertEqual(tier(path), "light")

    def test_a_name_git_quotes_and_an_empty_change_get_the_full_matrix(self):
        self.assertEqual(tier('"native/a\\tb.rs"', "src/praukron/why.py"), "full")
        self.assertEqual(tier(), "full")
        self.assertEqual(tier("", "  "), "full")


class AlwaysFull(unittest.TestCase):
    """AC-T-CI-TIERS-01-03: integration branches, main and releases, whatever changed."""

    def test_a_push_and_a_manual_run_get_the_full_matrix(self):
        for event in ("push", "workflow_dispatch", ""):
            with self.subTest(event=event):
                self.assertEqual(tier(event=event, head_ref=""), "full")
                self.assertEqual(tier("README.md", event=event, head_ref=""), "full")

    def test_a_pull_request_from_an_integration_branch_gets_the_full_matrix(self):
        self.assertEqual(tier("README.md", head_ref="integration/2026-12-12"), "full")
        self.assertEqual(tier("README.md", head_ref="qomero/integration/x"), "docs")

    def test_a_release_pull_request_gets_the_full_matrix(self):
        self.assertEqual(tier("VERSION", "CHANGELOG.md"), "full")
        self.assertEqual(tier("docs/VERSION", "CHANGELOG.md"), "docs")

    def test_the_workflow_runs_on_a_push_to_main_and_to_an_integration_branch(self):
        workflow = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
        self.assertIn(f'branches: [main, "{ci_tier.INTEGRATION_BRANCHES}"]', workflow)


class Documentation(unittest.TestCase):
    def test_documentation_only_keeps_its_own_job(self):
        self.assertEqual(tier("README.md", "docs/GUIDE.md", "native/graph/README.md"), "docs")
        docs = job("docs")
        self.assertIn("if: needs.changes.outputs.tier == 'docs'", docs)
        self.assertIn("python scripts/ci_docs.py links $FILES", docs)


class Command(unittest.TestCase):
    def test_it_prints_the_tier_and_the_reason_as_github_outputs(self):
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("src/praukron/why.py\n")), contextlib.redirect_stdout(out):
            self.assertEqual(ci_tier.main(["--event", "pull_request", "--head-ref", "qomero/x"]), 0)
        self.assertEqual(out.getvalue().splitlines(),
                         ["tier=light", "reason=no changed file is in a platform-sensitive area"])

    def test_the_workflow_passes_the_event_the_branch_and_both_names_of_a_renamed_file(self):
        changes = job("changes")
        self.assertIn('git diff --name-only --no-renames "$BASE...$HEAD" > changed.txt', changes)
        self.assertIn('scripts/ci_tier.py --event "$EVENT" --head-ref "$HEAD_REF" < changed.txt', changes)


if __name__ == "__main__":
    unittest.main()
