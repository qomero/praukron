"""The core runs alone, as README's "What the core needs" says (T-DOCS-CORE-01).

A project is installed from this checkout with none of the optional parts: no
`codegraph` on PATH, `PRAUKRON_GRAPH_LIB` unset and no library file, no
Wayfinder files. Every command the section names is then run in it, and each
one does what the section says. The section is read as text: a command it
names in backticks that this test does not run fails the test, so the section
cannot name more than is checked here.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from praukron import cli  # noqa: E402

SHELL = shutil.which("sh")
GIT = shutil.which("git")
HEADING = "## What the core needs"
THESIS = "- Statement: Customers can export their data."
MODULE = "\n## M-CORE — Core\n- Phase: P-NONE\n- Outcome: The export works.\n"
TASK = {"id": "T-1", "title": "Export", "module": "M-CORE", "domain": "execution", "dependencies": [],
        "files": ["src/app.py"],
        "contract": {"id": "AC-T-1", "title": "Export",
                     "criteria": [{"text": "Given data, When exported, Then a file exists.", "class": "TEST"}]}}

# What this test runs, in order, and what each run must print. Every run exits
# 0, except `codegraph setup`, which is how CodeGraph is turned on and, with no
# CodeGraph present, says how to install it and changes nothing.
RUNS = (
    (("task", "add", "--input", "-"), '"ok":true'),
    (("validate",), "authority is consistent"),
    (("compile",), "project.json"),
    (("status",), "tasks"),
    (("context", "T-1"), '"packetFor":"T-1"'),
    (("explain", "T-1"), "T-1"),
    (("retrieve", "T-1"), "T-1"),
    (("why", "src/app.py"), "T-1"),
    (("graph",), "Wrote"),
    (("dashboard",), "dashboard.html"),
    (("codegraph", "status"), "UNAVAILABLE"),
    (("retrieve", "T-1", "--code"), "Anchors recorded on T-1: src/app.py"),
    (("engine", "status"), "No graph library is present"),
    (("engine", "index"), "No graph library is present"),
    (("engine", "map", "T-1"), "src/app.py"),
    (("engine", "impact", "T-1"), "src/app.py"),
)
FAILS = {("codegraph", "setup"): "Install CodeGraph"}


def section() -> str:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    start = readme.index(HEADING)
    end = readme.find("\n## ", start + len(HEADING))
    return readme[start:] if end < 0 else readme[start:end]


def top_level_commands() -> set[str]:
    parser = cli.build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return set(action.choices)


def named_commands(text: str) -> list[tuple[str, ...]]:
    """Every backticked span of `text` that starts with a command, as words."""
    commands = top_level_commands()
    named = []
    for span in re.findall(r"`([^`\n]+)`", text):
        words = tuple(span.split())
        if words[:1] == ("praukron",):
            words = words[1:]
        if words and words[0] in commands:
            named.append(words)
    return named


def covers(run: tuple[str, ...], words: tuple[str, ...]) -> bool:
    """True when `words` appear in `run` in order: `retrieve --code` is covered
    by `retrieve T-1 --code`."""
    rest = iter(run)
    return all(word in rest for word in words)


def environment(empty_bin: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("PRAUKRON_GRAPH_LIB", "PROKRON_GRAPH_LIB")}
    env["PATH"] = os.pathsep.join([str(empty_bin), "/usr/bin", "/bin"])
    return env


class TestTheSectionNamesOnlyWhatIsRun(unittest.TestCase):
    def test_every_command_the_section_names_is_run(self) -> None:
        run = [argv for argv, _ in RUNS] + list(FAILS)
        named = named_commands(section())
        self.assertIn(("validate",), named)
        for words in named:
            with self.subTest(command=" ".join(words)):
                self.assertTrue(any(covers(argv, words) for argv in run),
                                f"README names `{' '.join(words)}` in {HEADING!r}, which tests/test_core_alone.py does not run")

    def test_a_command_the_test_does_not_run_is_caught(self) -> None:
        named = named_commands(section() + "\nAlso `refs src/app.py` and `praukron engine export`.\n")
        run = [argv for argv, _ in RUNS] + list(FAILS)
        missing = [w for w in named if not any(covers(argv, w) for argv in run)]
        self.assertEqual(missing, [("refs", "src/app.py"), ("engine", "export")])

    def test_the_section_names_the_needs_and_the_optional_parts(self) -> None:
        body = re.sub(r"\s+", " ", section())
        for phrase in ("Python 3.9 or newer", "Git", "no network", "no model", "CodeGraph",
                       "Embedded graph library", "Wayfinder extension", "PRAUKRON_GRAPH_LIB",
                       "--with-wayfinder", "127.0.0.1"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, body)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("(#what-the-core-needs)", readme[: readme.index("## The problem")])


@unittest.skipIf(os.name == "nt" or SHELL is None or GIT is None or not Path("/usr/bin").is_dir(),
                 "needs a POSIX shell, Git and /usr/bin")
class TestTheCoreRunsAlone(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="praukron-core-"))
        cls.root = cls.tmp / "project"
        cls.root.mkdir()
        cls.bin = cls.tmp / "bin"
        cls.bin.mkdir()
        cls.env = environment(cls.bin)
        subprocess.run([GIT, "init", "-q", str(cls.root)], check=True, capture_output=True)
        done = subprocess.run([SHELL, (ROOT / "install.sh").as_posix(), "new", cls.root.as_posix(), "--no-link"],
                              capture_output=True, text=True, encoding="utf-8", timeout=120, env=cls.env)
        if done.returncode != 0:
            shutil.rmtree(cls.tmp, True)
            raise AssertionError(done.stdout + done.stderr)
        chronicle = cls.root / ".praukron/chronicle"
        thesis = chronicle / "THESIS.md"
        thesis.write_text(thesis.read_text(encoding="utf-8").replace("- Statement:", THESIS, 1), encoding="utf-8")
        with open(chronicle / "MODULES.md", "a", encoding="utf-8") as modules:
            modules.write(MODULE)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, True)

    def praukron(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.root / ".praukron/praukron"), "-C", str(self.root), *args],
                              input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=120,
                              env=self.env)

    def test_no_optional_part_is_present(self) -> None:
        self.assertIsNone(shutil.which("codegraph", path=self.env["PATH"]))
        self.assertNotIn("PRAUKRON_GRAPH_LIB", self.env)
        self.assertFalse((self.root / ".praukron/lib").exists())
        for path in (".praukron/wayfinder", ".agents/skills/wayfinder", ".claude/skills/wayfinder",
                     ".agents/skills/grilling", ".claude/skills/grilling"):
            with self.subTest(path=path):
                self.assertFalse((self.root / path).exists())

    def test_each_command_the_section_names_succeeds(self) -> None:
        for argv, expected in RUNS:
            with self.subTest(command=" ".join(argv)):
                stdin = json.dumps(TASK) if argv[:2] == ("task", "add") else ""
                done = self.praukron(*argv, stdin=stdin)
                output = done.stdout + done.stderr
                self.assertEqual(done.returncode, 0, output)
                self.assertIn(expected, output.replace(" ", "") if expected.startswith('"') else output)
        for argv, expected in FAILS.items():
            with self.subTest(command=" ".join(argv)):
                done = self.praukron(*argv)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn(expected, done.stdout + done.stderr)
        self.assertFalse((self.root / ".codegraph").exists())
        self.assertFalse((self.root / ".praukron/engine/graph.db").exists())


if __name__ == "__main__":
    unittest.main()
