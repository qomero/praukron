"""The Wayfinder extension: three vendored upstream skills, the Praukron tracker
document, and their opt-in installation (AC-T-WF-INTEG-01), with each skill's
`SKILL.md` also where Claude Code reads skills (AC-T-WF-INTEG-02).

The operations are not re-implemented here: each test runs the recipes of
`templates/wayfinder/TRACKER.md` exactly as the document words them, with only
its placeholders filled, against a project the installer built.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_praukron import build_fixture  # noqa: E402
from test_scope_capture import git_env  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "wayfinder"
TRACKER = ROOT / "templates" / "wayfinder" / "TRACKER.md"
SHELL = shutil.which("sh")
GIT = shutil.which("git")

PIN = "fe3b143d813e0d9f0b22531e4e4c5f239745d643"
# The audit's values at the pin (UPSTREAM-audit §1.3), and where each file is installed.
UPSTREAM = {
    "skills/engineering/wayfinder/SKILL.md":
        ("0c9fa96791aebf3b7d654cf35c6aadde97d81f57c17b07d13b27c14d9c46561f", ".agents/skills/wayfinder/SKILL.md"),
    "skills/engineering/wayfinder/agents/openai.yaml":
        ("88bc81a11a6d52ac67aeaa76b8b619e387020d47c5133a4dd4927fd15c4ad073",
         ".agents/skills/wayfinder/agents/openai.yaml"),
    "skills/productivity/grilling/SKILL.md":
        ("a146842ed93ca43d833550fa9adf02e58cb63c83fea9d4b4522995b82242d4e2", ".agents/skills/grilling/SKILL.md"),
    "skills/productivity/grilling/agents/openai.yaml":
        ("1411d7df7d99b7e621a1ff8283c8133cc2464be63d064e52d8ce169c6800ee9b",
         ".agents/skills/grilling/agents/openai.yaml"),
    "skills/engineering/research/SKILL.md":
        ("1f629e18ab899412683bc6a1c4efb4339999e27c2fdac328f26ee10a8c031d33", ".agents/skills/research/SKILL.md"),
    "skills/engineering/research/agents/openai.yaml":
        ("9b4c470d63221c1f68f22df70b83e2f12401b317babe0d1b7b5f24a974474d0d",
         ".agents/skills/research/agents/openai.yaml"),
    "LICENSE": ("0e7ac423bf2c6e223b7c5b156f8cf72da49d748e56a1641402c31f22ad07dbb5", ".praukron/wayfinder/LICENSE"),
}
# Praukron's own files, unchanged by this task (AC-GLOBAL-PRESERVE-02).
OWN = {
    "LICENSE": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    "NOTICE": "764fe85395a378342e2a823d39a693c81509e033fc7791c3d8e64e7bb65ce14d",
    "TRADEMARKS.md": "8843405739b4dde3e2a40d4b738ef6d38f851655d5aa5c9f9174c31510adba18",
}
# The second copy of each SKILL.md, where Claude Code reads skills; openai.yaml has none.
CLAUDE = {
    "skills/engineering/wayfinder/SKILL.md": ".claude/skills/wayfinder/SKILL.md",
    "skills/productivity/grilling/SKILL.md": ".claude/skills/grilling/SKILL.md",
    "skills/engineering/research/SKILL.md": ".claude/skills/research/SKILL.md",
}
EXTENSION = sorted([target for _, target in UPSTREAM.values()] + list(CLAUDE.values())
                   + [".praukron/wayfinder/UPSTREAM.md", ".praukron/wayfinder/TRACKER.md"])
# The installer before Claude Code's copies, for the byte-for-byte comparison without opt-in.
BEFORE = "f14af97"
POINTER = "## Agent skills"
END = "<!-- project-praukron:end -->"
# Paths a map's operations may change; everything else in the project must stay as it was.
ALLOWED = (".praukron/chronicle/", ".praukron/evidence/")
DERIVED = ".praukron/compiled/"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(root: Path) -> dict[str, bytes]:
    """Every file of a project, by relative path, Git's own directory aside."""
    found = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_file() and not (relative == ".git" or relative.startswith(".git/")):
            found[relative] = path.read_bytes()
    return found


def under(root: Path, directory: str) -> list[str]:
    """The files below one directory of a project, by relative path."""
    return sorted(p for p in tree(root) if p.startswith(directory + "/"))


def changed(before: dict[str, bytes], after: dict[str, bytes]) -> list[str]:
    return sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))


def recipes() -> dict[str, list[str]]:
    """Each recipe of the tracker document as the commands it runs, in order."""
    text = TRACKER.read_text(encoding="utf-8")
    found = {}
    for block in re.findall(r"```sh\n(.*?)```", text, re.S):
        lines = block.splitlines()
        if not lines or not lines[0].startswith("# wayfinder: "):
            continue
        name, commands, i = lines[0][len("# wayfinder: "):].strip(), [], 1
        while i < len(lines):
            line = lines[i]
            i += 1
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.endswith("<<'EOF'"):
                body = [line]
                while lines[i] != "EOF":
                    body.append(lines[i])
                    i += 1
                body.append(lines[i])
                i += 1
                line = "\n".join(body)
            commands.append(line)
        found[name] = commands
    return found


PLACEHOLDER = re.compile(r"<([a-z][a-z0-9-]*)>")
EXPLAIN = re.compile(r"^\.praukron/praukron explain <([a-z][a-z0-9-]*)> --json$")


class Project:
    """An installed project and a reader of the tracker document's recipes."""

    def __init__(self, case: unittest.TestCase, root: Path) -> None:
        self.case, self.root, self.recipes = case, root, recipes()

    def install(self, *flags: str, expect: int = 0) -> str:
        done = subprocess.run([SHELL, (ROOT / "install.sh").as_posix(), self.root.as_posix(), "--no-link", *flags],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.case.assertEqual(done.returncode, expect, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def praukron(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(self.root / ".praukron/praukron"), "-C", str(self.root), *args],
                              input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=120)

    def shell(self, command: str) -> subprocess.CompletedProcess:
        return subprocess.run([SHELL, "-c", command], cwd=self.root, capture_output=True, text=True,
                              encoding="utf-8", timeout=120)

    def fill(self, command: str, values: dict[str, str]) -> str:
        names = set(PLACEHOLDER.findall(command))
        missing = sorted(n for n in names if n not in values and n != "map-rev")
        self.case.assertEqual(missing, [], f"no value for {missing} in {command!r}")
        return PLACEHOLDER.sub(lambda m: values.get(m.group(1), "0" * 16), command)

    def run(self, name: str, values: dict[str, str], *, last_only: bool = False) -> list[dict]:
        """Run one recipe exactly as written; return the JSON result of each write."""
        results = []
        commands = self.recipes[name]
        for command in commands[-1:] if last_only else commands:
            done = self.shell(self.fill(command, values))
            explain = EXPLAIN.match(command)
            if explain:
                self.case.assertEqual(done.returncode, 0, done.stderr)
                record = json.loads(done.stdout)
                values[f"{explain.group(1)}-rev"] = record["revision"]
                if explain.group(1) == "ticket":
                    values["criterion-rev"] = record["acceptance"][0]["revision"]
                continue
            if "--input -" not in command:
                self.case.assertEqual(done.returncode, 0, f"{command}\n{done.stdout}{done.stderr}")
                continue
            result = json.loads(done.stdout.strip().splitlines()[-1])
            if (not result.get("ok") and "<map-rev>" in command
                    and result["error"]["code"] == "stale-revision" and "map-rev" not in values):
                values["map-rev"] = result["error"]["currentRevision"]
                result = json.loads(self.shell(self.fill(command, values)).stdout.strip().splitlines()[-1])
            results.append(result)
        return results

    def view(self, module: str) -> dict:
        done = self.praukron("context", "--module", module)
        self.case.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def git(self, *args: str) -> None:
        subprocess.run([GIT, "-C", str(self.root), *args], capture_output=True, check=True)


MAP = {"map": "M-EXPORT", "map-name": "Export map", "destination": "We know how exports are built.",
       "notes": "Read the export audit first.", "fog": "How exports are versioned; who reads them.",
       "you": "agent-one", "date": "2026-12-03"}


def question(ticket: str, kind: str, text: str) -> dict[str, str]:
    return {**MAP, "ticket": ticket, "type": kind, "question": text}


@unittest.skipUnless(SHELL and GIT, "the installer and the recipes need POSIX sh and Git")
class ExtensionCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-wayfinder-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        environment = mock.patch.dict(os.environ, git_env(self.dir))
        environment.start()
        self.addCleanup(environment.stop)
        self.root = build_fixture(self.dir / "project with spaces")
        (self.root / "src").mkdir()
        (self.root / "src/app.py").write_text("print('one')\n", encoding="utf-8")
        self.project = Project(self, self.root)

    def enable(self) -> str:
        output = self.project.install("--with-wayfinder")
        self.project.git("init", "-q")
        self.project.git("config", "commit.gpgsign", "false")
        self.project.git("add", "-A")
        self.project.git("commit", "-q", "-m", "installed")
        return output

    def written(self, results: list[dict]) -> None:
        for result in results:
            self.assertTrue(result.get("ok"), result)
            self.assertEqual(result.get("validation"), "passed", result)

    def validate(self) -> None:
        done = self.project.praukron("validate")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def chart(self) -> None:
        """The destination, the fog, and only the questions that can be stated now; then the second pass."""
        p = self.project
        self.written(p.run("create-map", dict(MAP)))
        self.written(p.run("create-ticket", question("T-X1", "research", "Which formats do readers accept?")))
        self.written(p.run("create-ticket", question("T-X2", "grilling", "Which format do we commit to?")))
        self.written(p.run("create-ticket", question("T-X3", "research", "What does a reader do with a gap?")))
        self.written(p.run("create-owner-ticket", question("T-X4", "prototype", "How does an export file look?")))
        for ticket, blocker in (("T-X2", "T-X1"), ("T-X3", "T-X1")):
            self.written(p.run("wire", {**MAP, "ticket": ticket, "blocker": blocker}))


class TestOperations(ExtensionCase):
    """AC-T-WF-INTEG-01-04: every operation, carried out as the tracker document words it."""

    def test_each_operation_as_written(self) -> None:
        self.enable()
        p = self.project
        before = tree(self.root)
        self.chart()
        view = p.view("M-EXPORT")
        self.assertEqual(view["module"]["outcome"], MAP["destination"])
        self.assertEqual(view["module"]["notYetSpecified"], MAP["fog"])
        self.assertEqual([(t["id"], t["ticket"]) for t in view["frontier"]], [("T-X1", "research"), ("T-X4", "prototype")])
        self.assertEqual([(t["id"], t["blockers"]) for t in view["blocked"]], [("T-X2", ["T-X1"]), ("T-X3", ["T-X1"])])
        frontier = p.run("frontier", dict(MAP))
        self.assertEqual(frontier, [])

        # A second task add of one id is refused and writes nothing.
        again = p.run("create-ticket", question("T-X1", "research", "Which formats do readers accept?"))
        self.assertEqual(again[0]["error"]["code"], "duplicate-id")

        # Two sessions read the same revision; one claim wins, the other is stale.
        claim = question("T-X1", "research", "Which formats do readers accept?")
        first = p.run("claim", claim)
        second = p.run("claim", claim, last_only=True)
        self.written(first)
        self.assertEqual(second[0]["error"]["code"], "stale-revision")
        self.assertEqual([(t["id"], t["owner"]) for t in p.view("M-EXPORT")["claimed"]], [("T-X1", "agent-one")])

        # Resolve: the research findings stay under .praukron/evidence/.
        findings = self.root / ".praukron/evidence/M-EXPORT/T-X1.md"
        findings.parent.mkdir(parents=True)
        findings.write_text("# Formats\n\nCSV and JSON, per the reader docs.\n", encoding="utf-8")
        self.written(p.run("resolve", {**claim, "answer": "CSV and JSON; see .praukron/evidence/M-EXPORT/T-X1.md"}))

        # A blocker the resolution surfaced; fog that became specifiable.
        self.written(p.run("add-blocker", {**MAP, "ticket": "T-X3", "blocker": "T-X5", "blocker-type": "research",
                                           "blocker-question": "Do readers need a header row?", "source": "T-X1"}))
        self.written(p.run("graduate-fog", {**MAP, "fog-left": "Who reads exports.", "new-ticket": "T-X6",
                                            "new-type": "grilling", "new-question": "How are exports versioned?",
                                            "source": "T-X1"}))
        self.written(p.run("edit-notes", {**MAP, "new-notes": "Read the export audit and T-X1's findings."}))

        # The new blocker lies beyond the destination: unhook its dependent, then withdraw it.
        adr = "ADR-%03d" % (len(list((self.root / ".praukron/chronicle/ADR").glob("ADR-*.md"))) + 1)
        results = p.run("rule-out-of-scope", {**MAP, "ticket": "T-X5", "dependent": "T-X3", "adr": adr,
                                              "why": "Header rows concern the reader's import, not our exports."})
        self.written(results)

        view = p.view("M-EXPORT")
        self.assertEqual(view["module"]["notYetSpecified"], "Who reads exports.")
        self.assertEqual(view["module"]["notes"], "Read the export audit and T-X1's findings.")
        self.assertEqual([t["id"] for t in view["resolved"]], ["T-X1"])
        self.assertEqual([(t["id"], t["withdrawnBy"]) for t in view["withdrawn"]], [("T-X5", [adr])])
        self.assertEqual([t["id"] for t in view["frontier"]], ["T-X2", "T-X3", "T-X4", "T-X6"])
        self.validate()

        after = tree(self.root)
        paths = changed(before, after)
        derived = [path for path in paths if path.startswith(DERIVED)]
        elsewhere = [path for path in paths if not path.startswith(ALLOWED + (DERIVED,))]
        self.assertEqual(elsewhere, [])
        self.assertTrue(any(path.startswith(".praukron/chronicle/") for path in paths))
        self.assertIn(".praukron/evidence/M-EXPORT/T-X1.md", paths)
        self.assertTrue(derived)
        print(f"\nAC-T-WF-INTEG-01-04: derived views changed in {DERIVED}: {', '.join(derived)}", file=sys.stderr)


class TestRefusals(ExtensionCase):
    """AC-T-WF-INTEG-01-10: each step Praukron forbids is refused, and the records stay as they were."""

    def test_each_forbidden_step_is_refused(self) -> None:
        self.enable()
        p = self.project
        self.written(p.run("create-map", dict(MAP)))
        tickets = {"T-RS": ("research", "Which formats exist?"), "T-GR": ("grilling", "Which format do we pick?"),
                   "T-PR": ("prototype", "How does a file look?")}
        for ticket, (kind, text) in tickets.items():
            recipe = "create-owner-ticket" if kind == "prototype" else "create-ticket"
            self.written(p.run(recipe, question(ticket, kind, text)))
            self.written(p.run("claim", question(ticket, kind, text)))
        p.git("add", "-A")
        p.git("commit", "-q", "-m", "charted and claimed")
        criteria = self.root / ".praukron/chronicle/ACCEPTANCE.md"
        criteria.write_text(criteria.read_text(encoding="utf-8").replace("`INSPECTION` · `NOT_RUN`",
                                                                         "`INSPECTION` · `PASS`"), encoding="utf-8")
        p.git("add", "-A")
        p.git("commit", "-q", "-m", "criteria pass")
        before = tree(self.root)

        def refused(ticket: str, code: str) -> None:
            kind, text = tickets[ticket]
            result = p.run("resolve", {**question(ticket, kind, text), "answer": "decided alone"})
            self.assertFalse(result[0]["ok"], result)
            self.assertEqual(result[0]["error"]["code"], code, result)

        # A grilling ticket without the owner's typed answer; a piped answer is not one.
        refused("T-GR", "grilling-unanswered")
        piped = p.praukron("respond", "T-GR", "GUIDE", "--confirm", stdin="Use CSV.\nT-GR\n")
        self.assertNotEqual(piped.returncode, 0, piped.stdout)
        self.assertIn("recorded only interactively", piped.stderr)
        refused("T-GR", "grilling-unanswered")
        # A prototype ticket closed by an agent.
        refused("T-PR", "owner-held")
        # VERIFY recorded by an agent, and HUMAN_VERIFIED written by one.
        verify = p.praukron("respond", "T-PR", "VERIFY", stdin="Looks right.")
        self.assertNotEqual(verify.returncode, 0, verify.stdout)
        self.assertIn("VERIFY is recorded only interactively", verify.stderr)
        current = json.loads(p.praukron("explain", "T-PR", "--json").stdout)["revision"]
        verified = p.praukron("task", "update", "--input", "-", stdin=json.dumps(
            {"id": "T-PR", "expectRevision": current, "set": {"validation": "HUMAN_VERIFIED"}}))
        self.assertEqual(json.loads(verified.stdout)["error"]["code"], "invalid-value")
        self.assertEqual(tree(self.root), before)
        # A research ticket after a change outside .praukron/.
        (self.root / "src/app.py").write_text("print('two')\n", encoding="utf-8")
        refused("T-RS", "ticket-changed-files")
        after = tree(self.root)
        self.assertEqual(changed(before, after), ["src/app.py"])
        view = p.view("M-EXPORT")
        self.assertEqual(sorted(t["id"] for t in view["claimed"]), ["T-GR", "T-PR", "T-RS"])
        self.assertEqual(view["resolved"], [])


class TestInstallation(ExtensionCase):
    """AC-T-WF-INTEG-01-05: nothing without opt-in; with it, an edited copy survives an upgrade."""

    def source(self, name: str, extension: bool) -> Path:
        """A copy of this source tree, with or without the extension's files."""
        target = self.dir / name
        skip_everywhere = shutil.ignore_patterns(".git", "__pycache__", "*.pyc")

        def ignore(directory: str, names: list[str]) -> set[str]:
            skipped = set(skip_everywhere(directory, names))
            if Path(directory) == ROOT:
                skipped |= {"native", "tests", "docs", "changelog.d"} & set(names)
            elif Path(directory) == ROOT / ".praukron":
                # Only the commands and the entry points are source; the rest is this checkout's own project.
                skipped |= set(names) - {"commands", "praukron", "praukron.cmd"}
            return skipped

        shutil.copytree(ROOT, target, ignore=ignore)
        self.assertTrue((target / "templates/chronicle/README.md").is_file())
        if not extension:
            shutil.rmtree(target / "vendor")
            shutil.rmtree(target / "templates" / "wayfinder")
        return target

    def outputs(self, source: Path) -> tuple[dict[str, bytes], list[str]]:
        """Install from `source` into a fresh copy of the fixture; the tree and every reading command's output."""
        if self.root.exists():
            shutil.rmtree(self.root)
        build_fixture(self.root)
        done = subprocess.run([SHELL, (source / "install.sh").as_posix(), self.root.as_posix(), "--no-link"],
                              capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        # It installed from the copy itself, never by downloading a release.
        self.assertNotIn("Installing praukron", done.stdout)
        self.assertEqual((self.root / ".praukron/runtime/praukron/cli.py").read_bytes(),
                         (source / "src/praukron/cli.py").read_bytes())
        printed = [done.stdout.replace(source.as_posix(), "<source>")]
        for args in (("validate",), ("compile",), ("graph",), ("context",), ("context", "T-TWO"),
                     ("retrieve", "T-TWO"), ("status",), ("dashboard",)):
            run = self.project.praukron(*args)
            printed.append(f"{args} {run.returncode}\n{run.stdout}{run.stderr}")
        return tree(self.root), printed

    def test_without_opt_in_nothing_of_it_is_installed(self) -> None:
        output = self.project.install()
        for path in EXTENSION:
            self.assertFalse((self.root / path).exists(), path)
        self.assertFalse((self.root / ".claude/skills").exists())
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertNotIn(POINTER, agents)
        self.assertEqual(agents, (ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertNotIn("wayfinder", (self.root / ".praukron/runtime/GUIDANCE").read_text(encoding="utf-8"))
        self.assertNotIn("Wayfinder", output)
        # Asking to remove what was never installed changes nothing.
        before = tree(self.root)
        self.project.install("--without-wayfinder")
        self.assertEqual(changed(before, tree(self.root)), [])

    def test_without_opt_in_every_output_is_that_of_a_source_without_the_extension(self) -> None:
        with_files, without_files = self.source("with", True), self.source("without", False)
        tree_with, printed_with = self.outputs(with_files)
        tree_without, printed_without = self.outputs(without_files)
        self.assertEqual(changed(tree_without, tree_with), [])
        self.assertEqual(printed_with, printed_without)
        self.assertEqual(under(self.root, ".claude/skills"), [])

    def test_without_opt_in_every_output_is_that_of_the_installer_before_claude_skills(self) -> None:
        """AC-T-WF-INTEG-02-02: the source as it is, against the same source with main's installer before this change."""
        old = subprocess.run([GIT, "-C", str(ROOT), "show", f"{BEFORE}:install.sh"], capture_output=True)
        if old.returncode != 0:
            self.skipTest(f"{BEFORE} is not in this clone (a shallow checkout)")
        current, previous = self.source("current", True), self.source("previous", True)
        self.assertNotIn(b".claude/skills", old.stdout)
        # The workflows were renamed pkr-<name> since (T-PKR-RENAME-01); that
        # installer, given the same names, is the one to compare against.
        renamed = re.sub(rb"praukron-(\$command|init|resume)\b", rb"pkr-\1", old.stdout)
        # The handoff write added one runtime module since (T-HANDOFF-ROLL-01); it installs it too.
        renamed = renamed.replace(b" archive_recovery serve cli;", b" archive_recovery handoff serve cli;")
        self.assertIn(b" archive_recovery handoff serve cli;", renamed)
        # The read-only preflight check added one more (T-PREFLIGHT-01).
        renamed = renamed.replace(b" why authority ", b" why preflight authority ")
        self.assertIn(b" why preflight authority ", renamed)
        # The architecture layers added one module and one record template (T-ARCH-LAYERS-01).
        renamed = renamed.replace(b" freeze validate ", b" freeze layers validate ")
        self.assertIn(b" freeze layers validate ", renamed)
        authority = b'copy_new "$source_dir/templates/chronicle/AUTHORITY.md" "$target/$chronicle/AUTHORITY.md"\n'
        self.assertIn(authority, renamed)
        renamed = renamed.replace(authority, authority + b'if [ "$had_chronicle" -eq 0 ]; then\n  copy_new '
                                                         b'"$source_dir/templates/chronicle/LAYERS.md" '
                                                         b'"$target/$chronicle/LAYERS.md"\nfi\n')
        # The chronicle index added one more (T-CHRONICLE-INDEX-01).
        renamed = renamed.replace(b" views index compile ", b" views index chronicle_index compile ")
        self.assertIn(b" views index chronicle_index compile ", renamed)
        # The dashboard and help workflows added two more (T-CMD-DASHBOARD-01, T-CMD-HELP-01).
        renamed = renamed.replace(b" coordinate baseline; do", b" coordinate baseline dashboard help; do")
        self.assertIn(b" coordinate baseline dashboard help; do", renamed)
        (previous / "install.sh").write_bytes(renamed)
        tree_current, printed_current = self.outputs(current)
        tree_previous, printed_previous = self.outputs(previous)
        self.assertEqual(changed(tree_previous, tree_current), [])
        self.assertEqual(printed_current, printed_previous)
        self.assertEqual(under(self.root, ".claude/skills"), [])

    def test_with_opt_in_the_files_the_tracker_and_the_pointer_come_together(self) -> None:
        output = self.enable()
        self.assertIn("Wayfinder extension installed", output)
        for upstream, (digest, target) in UPSTREAM.items():
            self.assertEqual(sha256(self.root / target), digest, target)
        # AC-T-WF-INTEG-02-01: each SKILL.md also where Claude Code reads it, and nothing else there.
        for upstream, target in CLAUDE.items():
            self.assertEqual(sha256(self.root / target), UPSTREAM[upstream][0], target)
            self.assertEqual((self.root / target).read_bytes(), (self.root / UPSTREAM[upstream][1]).read_bytes())
        self.assertEqual(under(self.root, ".claude/skills"), sorted(CLAUDE.values()))
        self.assertEqual((self.root / ".praukron/wayfinder/TRACKER.md").read_bytes(), TRACKER.read_bytes())
        self.assertEqual((self.root / ".praukron/wayfinder/UPSTREAM.md").read_bytes(),
                         (VENDOR / "UPSTREAM.md").read_bytes())
        agents = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        block = agents[:agents.index(END)]
        self.assertIn(POINTER, block)
        self.assertIn(".praukron/wayfinder/TRACKER.md", block[block.index(POINTER):])
        self.assertEqual(agents.replace((ROOT / "templates/wayfinder/agent-skills.md").read_text(encoding="utf-8"), ""),
                         (ROOT / "AGENTS.md").read_text(encoding="utf-8"))
        guidance = (self.root / ".praukron/runtime/GUIDANCE").read_text(encoding="utf-8")
        for path in EXTENSION:
            self.assertIn(f" {path}\n", guidance)
        # A deleted tracker document returns on the next install: the skills never run without it.
        (self.root / ".praukron/wayfinder/TRACKER.md").unlink()
        self.project.install()
        self.assertEqual((self.root / ".praukron/wayfinder/TRACKER.md").read_bytes(), TRACKER.read_bytes())
        both = subprocess.run([SHELL, (ROOT / "install.sh").as_posix(), self.root.as_posix(), "--with-wayfinder",
                               "--without-wayfinder"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(both.returncode, 2)

    def test_an_upgrade_keeps_an_edited_vendored_file(self) -> None:
        self.enable()
        skill = self.root / ".agents/skills/wayfinder/SKILL.md"
        edited = skill.read_bytes() + b"\nLocal note.\n"
        skill.write_bytes(edited)
        output = self.project.install()
        self.assertEqual(skill.read_bytes(), edited)
        staged = self.root / ".praukron/upgrade/.agents/skills/wayfinder/SKILL.md"
        self.assertEqual(staged.read_bytes(), (VENDOR / "skills/engineering/wayfinder/SKILL.md").read_bytes())
        self.assertIn("Guidance kept because it was edited", output)
        self.assertIn(".agents/skills/wayfinder/SKILL.md", output)
        for upstream, (digest, target) in UPSTREAM.items():
            if target != ".agents/skills/wayfinder/SKILL.md":
                self.assertEqual(sha256(self.root / target), digest, target)
        self.assertIn(POINTER, (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        # Removing it then is refused, and nothing changes.
        before = tree(self.root)
        refused = self.project.install("--without-wayfinder", expect=1)
        self.assertIn(".agents/skills/wayfinder/SKILL.md", refused)
        self.assertEqual(changed(before, tree(self.root)), [])


class TestClaudeSkills(ExtensionCase):
    """AC-T-WF-INTEG-02-03, -04: Claude Code's copies follow the extension's upgrade and removal rules."""

    def vendored(self, target: str) -> bytes:
        upstream = next(u for u, t in CLAUDE.items() if t == target)
        return (VENDOR / upstream).read_bytes()

    def test_an_installation_from_before_gains_them_and_keeps_an_edited_copy(self) -> None:
        self.enable()
        # The installation as the installer before this change left it: no copies, no manifest rows.
        shutil.rmtree(self.root / ".claude/skills")
        manifest = self.root / ".praukron/runtime/GUIDANCE"
        rows = manifest.read_text(encoding="utf-8").splitlines(keepends=True)
        manifest.write_text("".join(r for r in rows if ".claude/skills/" not in r), encoding="utf-8")

        self.project.install()
        self.assertEqual(under(self.root, ".claude/skills"), sorted(CLAUDE.values()))
        for upstream, target in CLAUDE.items():
            self.assertEqual(sha256(self.root / target), UPSTREAM[upstream][0], target)
            self.assertIn(f" {target}\n", manifest.read_text(encoding="utf-8"))

        skill = self.root / ".claude/skills/research/SKILL.md"
        edited = skill.read_bytes() + b"\nLocal note.\n"
        skill.write_bytes(edited)
        output = self.project.install()
        self.assertEqual(skill.read_bytes(), edited)
        staged = self.root / ".praukron/upgrade/.claude/skills/research/SKILL.md"
        self.assertEqual(staged.read_bytes(), self.vendored(".claude/skills/research/SKILL.md"))
        self.assertIn("Guidance kept because it was edited", output)
        self.assertIn("  .claude/skills/research/SKILL.md\n", output)
        # The edited copy blocks removal, and nothing changes.
        before = tree(self.root)
        refused = self.project.install("--without-wayfinder", expect=1)
        self.assertIn(".claude/skills/research/SKILL.md", refused)
        self.assertEqual(changed(before, tree(self.root)), [])

    def test_a_skill_the_installer_did_not_write_is_never_overwritten_or_removed(self) -> None:
        own = self.root / ".claude/skills/grilling/SKILL.md"
        own.parent.mkdir(parents=True)
        mine = b"---\nname: grilling\ndescription: The project's own.\n---\n\nAsk one question at a time.\r\n"
        own.write_bytes(mine)
        other = self.root / ".claude/skills/mine/SKILL.md"
        other.parent.mkdir(parents=True)
        other.write_bytes(b"---\nname: mine\n---\n")

        output = self.enable()
        self.assertEqual(own.read_bytes(), mine)
        self.assertIn("Skills kept because this installer did not write them", output)
        self.assertIn("  .claude/skills/grilling/SKILL.md\n", output)
        self.assertEqual((self.root / ".praukron/upgrade/.claude/skills/grilling/SKILL.md").read_bytes(),
                         self.vendored(".claude/skills/grilling/SKILL.md"))
        self.assertNotIn(".claude/skills/grilling/", (self.root / ".praukron/runtime/GUIDANCE").read_text(encoding="utf-8"))
        for target in (".claude/skills/wayfinder/SKILL.md", ".claude/skills/research/SKILL.md"):
            self.assertEqual((self.root / target).read_bytes(), self.vendored(target))
        # A later install keeps it too.
        self.project.install()
        self.assertEqual(own.read_bytes(), mine)

        self.chart()
        output = self.project.install("--without-wayfinder")
        self.assertIn("Wayfinder extension removed", output)
        self.assertEqual(own.read_bytes(), mine)
        self.assertEqual(other.read_bytes(), b"---\nname: mine\n---\n")
        self.assertEqual(under(self.root, ".claude/skills"),
                         [".claude/skills/grilling/SKILL.md", ".claude/skills/mine/SKILL.md"])
        for path in EXTENSION:
            if path != ".claude/skills/grilling/SKILL.md":
                self.assertFalse((self.root / path).exists(), path)
        self.validate()
        self.assertEqual(self.project.view("M-EXPORT")["module"]["id"], "M-EXPORT")

    def test_linked_or_non_directory_paths_are_refused_before_anything_is_written(self) -> None:
        outside = self.dir / "outside"
        outside.mkdir()
        cases = {".claude/skills/research": "file", ".claude/skills": "link", ".claude/skills/wayfinder": "link"}
        for path, kind in cases.items():
            with self.subTest(path=path, kind=kind):
                entry = self.root / path
                entry.parent.mkdir(parents=True, exist_ok=True)
                if entry.is_dir() and not entry.is_symlink():
                    entry.rmdir()
                if kind == "file":
                    entry.write_bytes(b"not a directory\n")
                else:
                    try:
                        os.symlink(outside, entry, target_is_directory=True)
                    except (OSError, NotImplementedError):
                        self.skipTest("this system cannot create a symbolic link")
                before = tree(self.root)
                refused = self.project.install("--with-wayfinder", expect=1)
                self.assertIn("Cannot install into linked or non-directory path", refused)
                self.assertEqual(changed(before, tree(self.root)), [])
                self.assertEqual(list(outside.iterdir()), [])
                entry.unlink()


class TestRemoval(ExtensionCase):
    """AC-T-WF-INTEG-01-06: after the extension is removed, every map record is valid and retrievable."""

    def test_map_records_outlive_the_extension(self) -> None:
        self.enable()
        p = self.project
        self.chart()
        claim = question("T-X1", "research", "Which formats do readers accept?")
        self.written(p.run("claim", claim))
        self.written(p.run("resolve", {**claim, "answer": "CSV and JSON."}))
        records = {path: data for path, data in tree(self.root).items()
                   if path.startswith(".praukron/chronicle/") and not path.endswith("INDEX.md")}
        view = p.view("M-EXPORT")

        output = p.install("--without-wayfinder")
        self.assertIn("Wayfinder extension removed", output)
        for path in EXTENSION:
            self.assertFalse((self.root / path).exists(), path)
        for directory in (".agents/skills/wayfinder", ".agents/skills/grilling", ".agents/skills/research",
                          ".claude/skills/wayfinder", ".claude/skills/grilling", ".claude/skills/research",
                          ".praukron/wayfinder"):
            self.assertFalse((self.root / directory).exists(), directory)
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), (ROOT / "AGENTS.md").read_bytes())
        self.assertNotIn("wayfinder", (self.root / ".praukron/runtime/GUIDANCE").read_text(encoding="utf-8"))
        # Later installs leave it out.
        p.install()
        self.assertFalse((self.root / ".praukron/wayfinder").exists())

        after = tree(self.root)
        self.assertEqual({path: after.get(path) for path in records}, records)
        self.validate()
        self.assertEqual(p.view("M-EXPORT"), view)
        for ticket in ("T-X1", "T-X2", "T-X3", "T-X4"):
            with self.subTest(ticket=ticket):
                explained = p.praukron("explain", ticket, "--json")
                self.assertEqual(explained.returncode, 0, explained.stderr)
                self.assertEqual(json.loads(explained.stdout)["module"], "M-EXPORT")
                found = p.praukron("retrieve", ticket, "--json")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertIn(ticket, [item["id"] for item in json.loads(found.stdout)["items"]])


class TestVendoredFiles(unittest.TestCase):
    """AC-T-WF-INTEG-01-01, -02."""

    def test_each_file_is_byte_identical_to_the_pin(self) -> None:
        for upstream, (digest, _) in UPSTREAM.items():
            with self.subTest(path=upstream):
                self.assertEqual(sha256(VENDOR / upstream), digest)
        files = sorted(p.relative_to(VENDOR).as_posix() for p in VENDOR.rglob("*") if p.is_file())
        self.assertEqual(files, sorted([*UPSTREAM, "UPSTREAM.md"]))

    def test_the_record_names_source_pin_release_date_hashes_licence_and_no_modification(self) -> None:
        record = (VENDOR / "UPSTREAM.md").read_text(encoding="utf-8")
        for fact in ("https://github.com/mattpocock/skills", PIN, "`v1.3.2`", "2026-12-03", "MIT",
                     "Copyright (c) 2026 Matt Pocock", "No local modifications"):
            with self.subTest(fact=fact):
                self.assertIn(fact, record)
        for upstream, (digest, target) in UPSTREAM.items():
            with self.subTest(path=upstream):
                row = next(line for line in record.splitlines() if line.startswith(f"| `{upstream}` |"))
                self.assertIn(f"`{digest}`", row)
                installed = row.split(" | ")[2]
                self.assertEqual(installed, ", ".join(f"`{path}`" for path in (target, CLAUDE.get(upstream)) if path))
                self.assertIn(f"| {(VENDOR / upstream).stat().st_size} |", row)
        # Which host reads which copy (AC-T-WF-INTEG-02-05).
        prose = re.sub(r"\s+", " ", record)
        self.assertIn("`.claude/skills/` is where Claude Code reads skills", prose)
        self.assertIn("`.agents/skills/` is read by agent hosts that use that directory", prose)

    def test_the_record_lists_every_call_and_leaves_the_licence_decision_to_the_owner(self) -> None:
        record = (VENDOR / "UPSTREAM.md").read_text(encoding="utf-8")
        for called in ("`grilling`", "`research`", "`domain-modeling`", "`ADR-FORMAT.md`", "`GLOSSARY-FORMAT.md`",
                       "`prototype`", "`LOGIC.md`", "`UI.md`", "Notes", "`setup-matt-pocock-skills`",
                       "`issue-tracker-local.md`", "`issue-tracker-github.md`", "`issue-tracker-gitlab.md`",
                       "`## Agent skills`"):
            with self.subTest(called=called):
                self.assertIn(called, record)
        decision = re.sub(r"\s+", " ", record.split("## Owner's licence decision", 1)[1].split("\n## ", 1)[0])
        for fact in ("2026-12-03", "six upstream skill files", "MIT licence", "kept unchanged",
                     "recorded in the project's private chronicle"):
            self.assertIn(fact, decision)
        # The public repository carries no response or decision number.
        self.assertIsNone(re.search(r"\b(R|ADR)-\d+", record))

    def test_upstream_licence_is_beside_the_files_and_praukron_notices_are_unchanged(self) -> None:
        notice = (VENDOR / "LICENSE").read_text(encoding="utf-8")
        for line in ("MIT License", "Copyright (c) 2026 Matt Pocock",
                     "The above copyright notice and this permission notice shall be included in all",
                     'THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR'):
            self.assertIn(line, notice)
        for name, digest in OWN.items():
            with self.subTest(name=name):
                self.assertEqual(sha256(ROOT / name), digest)

    def test_git_never_changes_the_vendored_bytes(self) -> None:
        attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("vendor/wayfinder/skills/** -text", attributes)
        self.assertIn("vendor/wayfinder/LICENSE -text", attributes)


class TestTrackerDocument(unittest.TestCase):
    """AC-T-WF-INTEG-01-03, -09: the statements an inspection reads, kept from regressing."""

    def setUp(self) -> None:
        self.text = re.sub(r"\s+", " ", TRACKER.read_text(encoding="utf-8"))

    def test_every_tracker_operation_has_a_row_and_a_recipe(self) -> None:
        for operation in ("Create map", "Create child ticket", "Type label", "Blocking edge", "Frontier query",
                          "Claim", "Resolve", "Edit map body", "Close as out of scope", "Update or delete tickets"):
            with self.subTest(operation=operation):
                self.assertIn(f"| {operation} |", self.text)
        self.assertLessEqual({"create-map", "create-ticket", "create-owner-ticket", "wire", "frontier", "claim",
                              "resolve", "add-blocker", "graduate-fog", "edit-notes", "rule-out-of-scope"},
                             set(recipes()))

    def test_it_keeps_discovery_and_never_asks_for_a_plan_first(self) -> None:
        self.assertIn("Never write a complete plan first and then cut it into tickets.", self.text)
        self.assertIn("only the tickets whose question can be stated precisely now", self.text)
        self.assertIn("Not yet specified", self.text)
        self.assertIn("Add a ticket only when a resolution or an answer surfaces it", self.text)

    def test_it_says_each_required_rule(self) -> None:
        for rule in ("Upstream text yields to `AGENTS.md`.", "`wayfinder`, `grilling` and `research`",
                     "stop and ask the owner how to proceed, and install nothing",
                     "is not pushed unless a recorded authorization names it",
                     "only when the owner types it at a terminal", "only the owner closes",
                     "can be claimed again by anyone who sends its current revision",
                     "The local-markdown fallback", "No fog: no map", "No ready-for-agent label"):
            with self.subTest(rule=rule):
                self.assertIn(rule, self.text)
        for code in ("grilling-unanswered", "owner-held", "ticket-changed-files", "ticket-capture-unavailable"):
            self.assertIn(f"`{code}`", self.text)
        for conflict in range(1, 14):
            self.assertIn(f"| C{conflict} |", self.text)

    def test_domain_modeling_is_skipped_and_every_other_missing_skill_still_stops(self) -> None:
        """AC-T-WF-FIX-02-01."""
        self.assertIn("When `wayfinder` calls `domain-modeling`, when naming the destination or on a grilling ticket: "
                      "**do not call it and do not stop**. Run `grilling` alone; write the terms it settles into the "
                      "map's Notes (`edit-notes`) and the decisions into ADRs.", self.text)
        self.assertIn("When `wayfinder` calls any other skill that is not installed, such as `prototype`, or any skill "
                      "its Notes name: **stop and ask the owner how to proceed, and install nothing**.", self.text)
        self.assertNotIn("a call to it stops and asks", self.text)

    def test_the_outcome_changes_only_to_match_an_accepted_adr(self) -> None:
        """AC-T-WF-FIX-02-02."""
        self.assertIn("Once an ACCEPTED ADR carrying the owner's words changes the destination, edit the `Outcome:` "
                      "line of the map in `.praukron/chronicle/MODULES.md` to match that ADR, run "
                      "`.praukron/praukron validate`, then `.praukron/praukron compile && .praukron/praukron graph`, "
                      "and add a journal line (`journal append`) naming the ADR. The Outcome is not edited in any "
                      "other case.", self.text)

    def test_a_grilling_ticket_is_claimed_and_proposed_before_the_owner_confirms(self) -> None:
        """AC-T-WF-FIX-02-03."""
        self.assertIn("Claim the ticket first. Then record the recommended answers as an ADR with "
                      "`Status: PROPOSED` whose `Affects` names the ticket (`/pkr-decide`). Only then ask the "
                      "owner to type the confirmation at a terminal", self.text)
        self.assertIn("The command refuses on a ticket that is not `WIP` or has no such proposed ADR, and prints the "
                      "proposal to the owner before its prompt.", self.text)

    def test_work_on_a_map_acts_on_and_cites_each_open_response(self) -> None:
        """AC-T-WF-FIX-02-04."""
        self.assertIn("read the packet's `responses`: owner responses recorded on a closed ticket that no record "
                      "cites yet. Act on each one, and cite its response id in the record that settles it",
                      self.text)

    def test_installed_text_carries_no_decision_or_response_number(self) -> None:
        # Installed into other projects, where such a number would name their own record, or none.
        for path in (TRACKER, ROOT / "templates/wayfinder/agent-skills.md"):
            with self.subTest(path=path.name):
                self.assertIsNone(re.search(r"\b(R|ADR)-\d+", path.read_text(encoding="utf-8")))
