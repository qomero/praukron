"""T-CMD-HELP-01: /pkr-help lists every workflow and command, generated from what is installed."""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = ROOT / ".praukron/commands"
HOSTS = (".praukron/commands", ".claude/commands", ".opencode/commands")
GROUPS = ("Workflows", "Reading", "Writing", "Maintenance")


def run(*argv: str, cwd: Path = ROOT) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(["-C", str(cwd), "help", *argv])
    return code, out.getvalue(), err.getvalue()


def sections(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line and not line.startswith(" ") and not line.startswith("Run "):
            current = found.setdefault(line, [])
        elif line.startswith("  ") and current is not None:
            current.append(line.strip())
    return found


def parser_commands() -> dict[str, tuple[str, argparse.ArgumentParser]]:
    action = cli._subcommands(cli.build_parser())
    helps = {c.dest: c.help for c in action._choices_actions}
    return {name: (helps.get(name) or "", sub) for name, sub in action.choices.items()}


class TestListsEverything(unittest.TestCase):
    """AC-T-CMD-HELP-01-01."""

    def test_every_workflow_and_command_with_its_description_in_its_group(self) -> None:
        code, out, _ = run()
        self.assertEqual(code, 0)
        found = sections(out)
        self.assertEqual(list(found), list(GROUPS))
        workflows = found["Workflows"]
        files = sorted(COMMANDS.glob("pkr-*.md"))
        self.assertEqual(len(workflows), len(files))
        for path, line in zip(files, workflows):
            fields = cli._front_matter(path.read_text(encoding="utf-8"))
            with self.subTest(workflow=path.name):
                self.assertTrue(line.startswith(f"/{path.stem}"), line)
                self.assertTrue(line.endswith(fields["description"]), line)
        listed = {line.split()[0]: (group, line) for group in GROUPS[1:] for line in found[group]}
        for name, (description, _) in parser_commands().items():
            with self.subTest(command=name):
                group, line = listed[name]
                self.assertIn(name, cli.COMMAND_GROUPS[group])
                self.assertIn(description, line)
        self.assertEqual(set(listed), set(parser_commands()))
        self.assertEqual(found["Reading"][0].split()[0], "status")
        self.assertIn("journal", [line.split()[0] for line in found["Writing"]])
        self.assertIn("validate", [line.split()[0] for line in found["Maintenance"]])

    def test_the_workflow_runs_the_command(self) -> None:
        text = (COMMANDS / "pkr-help.md").read_text(encoding="utf-8")
        self.assertIn(".praukron/praukron help\n", text)
        self.assertIn("`.praukron/praukron help <name>`", text)
        self.assertIn("Do not add to it, shorten it or describe commands from memory", " ".join(text.split()))


class TestGenerated(unittest.TestCase):
    """AC-T-CMD-HELP-01-02."""

    def test_every_workflow_has_a_description_and_usage(self) -> None:
        for path in sorted(COMMANDS.glob("pkr-*.md")):
            fields = cli._front_matter(path.read_text(encoding="utf-8"))
            with self.subTest(workflow=path.name):
                self.assertTrue(fields.get("description"), "no description in the front matter")
                self.assertRegex(fields.get("usage", ""), rf"^/{re.escape(path.stem)}(\s|$)")
                for host in (".claude", ".opencode"):
                    host_file = ROOT / host / "commands" / path.name
                    self.assertEqual(cli._front_matter(host_file.read_text(encoding="utf-8")).get("description"),
                                     fields["description"], host)

    def test_every_command_and_subcommand_has_a_description_and_a_group(self) -> None:
        grouped = [name for names in cli.COMMAND_GROUPS.values() for name in names]
        self.assertEqual(sorted(grouped), sorted(parser_commands()))
        for name, (description, sub) in parser_commands().items():
            with self.subTest(command=name):
                self.assertTrue(description.strip())
                nested = cli._subcommands(sub)
                for choice in nested._choices_actions if nested else ():
                    with self.subTest(subcommand=choice.dest):
                        self.assertTrue((choice.help or "").strip())

    def test_the_list_follows_the_installed_workflows(self) -> None:
        project = Path(tempfile.mkdtemp(prefix="praukron-help-"))
        self.addCleanup(shutil.rmtree, project, True)
        shutil.copytree(COMMANDS, project / ".praukron/commands")
        (project / ".praukron/commands/pkr-baseline.md").unlink()
        (project / ".praukron/commands/pkr-new-one.md").write_text(
            "---\ndescription: A workflow added after this test was written\nusage: /pkr-new-one [x]\n---\n",
            encoding="utf-8")
        found = sections(run(cwd=project)[1])["Workflows"]
        self.assertIn("/pkr-new-one [x]", " ".join(found))
        self.assertIn("A workflow added after this test was written", " ".join(found))
        self.assertFalse(any(line.startswith("/pkr-baseline") for line in found))

    def test_the_list_follows_the_parser(self) -> None:
        built = cli.build_parser

        def renamed() -> argparse.ArgumentParser:
            parser = built()
            action = cli._subcommands(parser)
            action.add_parser("brand-new", help="a command added after this test was written")
            return parser

        with mock.patch.object(cli, "build_parser", renamed):
            out = run()[1]
        self.assertIn("a command added after this test was written", out)
        # An ungrouped command is still shown, and the grouping test above fails for it.
        self.assertIn("brand-new", sections(out)["Other"][0])


class TestOne(unittest.TestCase):
    """AC-T-CMD-HELP-01-03."""

    def test_a_workflow_by_name(self) -> None:
        for name in ("pkr-work", "/pkr-work", "work"):
            with self.subTest(name=name):
                code, out, _ = run(name)
                self.assertEqual(code, 0)
                self.assertIn("/pkr-work: Start or continue one Praukron task", out)
                self.assertIn("Usage: /pkr-work [task]", out)

    def test_a_command_and_a_subcommand_by_name(self) -> None:
        code, out, _ = run("validate")
        self.assertEqual(code, 0)
        self.assertIn("praukron validate: check authority for structural errors", out)
        self.assertIn("usage: praukron validate", out)
        code, out, _ = run("task", "add")
        self.assertEqual(code, 0)
        self.assertIn("praukron task add: ", out)
        self.assertIn("usage: praukron task add", out)
        # A name that is both shows both.
        out = run("dashboard")[1]
        self.assertIn("/pkr-dashboard: ", out)
        self.assertIn("usage: praukron dashboard", out)

    def test_an_unknown_name_says_so_and_lists_everything(self) -> None:
        code, out, err = run("no-such-thing")
        self.assertEqual(code, 1)
        self.assertIn("No workflow or command named 'no-such-thing'", err)
        self.assertEqual(list(sections(out)), list(GROUPS))


class TestInstalled(unittest.TestCase):
    """AC-T-CMD-HELP-01-04."""

    def install(self, target: Path) -> None:
        result = subprocess.run(["sh", str(ROOT / "install.sh"), "existing", str(target), "--no-link"],
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    @unittest.skipIf(os.name == "nt", "install.sh is POSIX")
    def test_a_new_installation_and_an_upgrade_install_it_and_it_runs(self) -> None:
        target = Path(tempfile.mkdtemp(prefix="praukron-help-install-"))
        self.addCleanup(shutil.rmtree, target, True)
        self.install(target)
        for host in HOSTS:
            with self.subTest(host=host, install="new"):
                self.assertEqual((target / host / "pkr-help.md").read_bytes(), (ROOT / host / "pkr-help.md").read_bytes())
        for host in HOSTS:
            (target / host / "pkr-help.md").unlink()
        self.install(target)
        for host in HOSTS:
            with self.subTest(host=host, install="upgrade"):
                self.assertTrue((target / host / "pkr-help.md").is_file())
        result = subprocess.run([sys.executable, str(target / ".praukron/praukron"), "help"], cwd=target,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("/pkr-help [name]", result.stdout)
        self.assertIn("- `/pkr-help [name]` → `.praukron/commands/pkr-help.md`",
                      (target / "AGENTS.md").read_text(encoding="utf-8"))

    def test_hosts_agents_md_and_docs_list_it(self) -> None:
        for host in (".claude", ".opencode"):
            with self.subTest(host=host):
                self.assertIn("Follow `.praukron/commands/pkr-help.md`.",
                              (ROOT / host / "commands/pkr-help.md").read_text(encoding="utf-8"))
        self.assertIn("baseline dashboard help; do", (ROOT / "install.sh").read_text(encoding="utf-8"))
        self.assertIn("`help`", (ROOT / ".agents/skills/praukron/SKILL.md").read_text(encoding="utf-8"))
        from test_write_turns import (ACR_BYTES, AGENTS_BASE_BYTES, AGENTS_BUDGET, BATCH_BYTES, CLOSE_BYTES,
                                      CODE_BYTES, COORDINATOR_MOVED_BYTES, HANDOFF_BYTES)

        agents = (ROOT / "AGENTS.md").read_bytes().replace(b"\r\n", b"\n")
        self.assertIn("- `/pkr-help [name]` → `.praukron/commands/pkr-help.md`".encode(), agents)
        self.assertLessEqual(len(agents) - AGENTS_BASE_BYTES, AGENTS_BUDGET + ACR_BYTES + BATCH_BYTES + CLOSE_BYTES
                             + CODE_BYTES + HANDOFF_BYTES - COORDINATOR_MOVED_BYTES)
        for name in ("README.md", "docs/GUIDE.md"):
            text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
            with self.subTest(document=name):
                self.assertIn("| List every workflow and command, or describe one | `/pkr-help [name]` |", text)
                self.assertIn("`/pkr-help <name>` shows one workflow's or command's description and usage", text)


if __name__ == "__main__":
    unittest.main()
