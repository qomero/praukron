"""The unit suite divided over CI jobs: the parts together are the whole suite, once."""

import contextlib
import importlib.util
import io
import re
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ci_parts.py"
_spec = importlib.util.spec_from_file_location("ci_parts", SCRIPT)
ci_parts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ci_parts)


def windows_jobs():
    """The fields of each Windows entry in the matrix of ci.yml."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    entries = re.findall(r"^ +- os: windows-latest\n((?: +\w+: .*\n)+)", workflow, re.M)
    return [dict(re.findall(r'(\w+): "?([^"\n]+)"?', entry)) for entry in entries]


def modules(count):
    return {f"test_m{number}": number + 1 for number in range(count)}


class WholeSuite(unittest.TestCase):
    def test_the_jobs_together_run_each_discovered_test_once(self):
        discovered = []

        def collect(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    collect(item)
                else:
                    discovered.append(item.id())
        collect(unittest.TestLoader().discover(str(ROOT / "tests")))
        self.assertIn(self.id(), discovered)

        together = []
        for job in windows_jobs():
            if "part" in job:
                # A process for each part, as in CI: the division must not differ between them.
                listed = subprocess.run([sys.executable, str(SCRIPT), job["part"], "--list"], cwd=ROOT,
                                        stdout=subprocess.PIPE, check=True).stdout.decode("utf-8").splitlines()
                self.assertTrue(listed)
                self.assertFalse(set(listed) & set(together), "a test is in two parts")
                together += listed
        self.assertEqual(Counter(together), Counter(discovered))

    def test_windows_has_each_part_once_and_one_installer_job(self):
        jobs = windows_jobs()
        parts = [job["part"] for job in jobs if "part" in job]
        self.assertEqual(parts, [f"{number}/3" for number in (1, 2, 3)])
        self.assertEqual([job["only"] for job in jobs if "part" not in job], ["installer suite"])


class Division(unittest.TestCase):
    def test_every_module_is_in_one_part_and_a_new_one_needs_no_edit(self):
        counts = dict(modules(40), test_never_seen_before=3)
        divided = ci_parts.divide(counts, 3)
        self.assertEqual(sorted(name for part in divided for name in part), sorted(counts))

    def test_the_order_of_discovery_does_not_change_the_division(self):
        counts = modules(40)
        self.assertEqual(ci_parts.divide(counts, 3), ci_parts.divide(dict(reversed(list(counts.items()))), 3))

    def test_a_slow_module_gets_fewer_others_beside_it(self):
        with mock.patch.dict(ci_parts.SECONDS, {"test_m0": 1000}):
            self.assertIn({"test_m0"}, ci_parts.divide(modules(40), 3))

    def test_each_module_with_a_time_exists(self):
        for name in ci_parts.SECONDS:
            with self.subTest(module=name):
                self.assertTrue((ROOT / "tests" / f"{name}.py").is_file())

    def test_a_module_that_cannot_be_imported_keeps_its_failing_test(self):
        broken = unittest.TestLoader().loadTestsFromName("test_no_such_module")
        self.assertEqual([ci_parts.module_of(test) for test in broken], ["test_no_such_module"])


class Run(unittest.TestCase):
    def run_quietly(self, tests):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return ci_parts.run(tests), err.getvalue()

    def test_a_part_with_no_test_fails(self):
        code, output = self.run_quietly([])
        self.assertEqual(code, 1)
        self.assertIn("ran no test", output)

    def test_a_failing_test_fails_the_part_and_a_passing_one_does_not(self):
        def fail():
            raise AssertionError("no")
        self.assertEqual(self.run_quietly([unittest.FunctionTestCase(fail)])[0], 1)
        code, output = self.run_quietly([unittest.FunctionTestCase(lambda: None)])
        self.assertEqual(code, 0)
        self.assertRegex(output, r"(?m)^Ran 1 test ")  # the line CI reads the count from

    def test_a_part_that_does_not_exist_is_refused(self):
        for text in ("0/3", "4/3", "1", "a/b", ""):
            with self.subTest(part=text), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as refused:
                    ci_parts.main([text])
                self.assertNotEqual(refused.exception.code, 0)


if __name__ == "__main__":
    unittest.main()
