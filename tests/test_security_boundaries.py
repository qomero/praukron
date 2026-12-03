"""The task-code layer stays inside the repository and records no secret (T-CIL-SEC-01).

AC-T-CIL-SEC-01-01: every command of the layer that takes or resolves a path
refuses one outside the repository: absolute, `..`, a drive or UNC path, and a
path through a directory that is a symbolic link out of the repository.

AC-T-CIL-SEC-01-02: a file the repository ignores, and a file whose content
matches the secret patterns the code already uses (`validate._SECRET`,
`sources._SECRET_PATTERNS`), has none of its content recorded by a capture or a
reference write; the graph library is handed the repository root and nothing
read from any file. What the library itself reads below that root is tested in
`test_engine_library.py`, where a built library is present.

Every test builds its own temporary directory; none touches the repository the
suite runs in.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, codepack, engine, layout, ref, refs, scope, sources, validate  # noqa: E402
from test_engine import FakeLibrary  # noqa: E402
from test_praukron import build_fixture  # noqa: E402
from test_scope_capture import GIT, ScopeCase  # noqa: E402

# Shaped so that the code's own secret patterns match each of them.
SECRETS = (
    'API_KEY = "sk-live0123456789abcdefXYZ"',
    "password = hunter2-correct-horse",
    "token ghp_abcdefghijklmnopqrstuvwxyz0123456789",
    "https://deploy:s3cr3t-pass@example.invalid/repo.git",
)
SECRET_VALUES = ("sk-live0123456789abcdefXYZ", "hunter2-correct-horse",
                 "ghp_abcdefghijklmnopqrstuvwxyz0123456789", "s3cr3t-pass")
SECRET_TEXT = "".join(f"# {line}\n" for line in SECRETS)

# Paths outside the repository in every form a command could be handed one.
OUTSIDE = (
    "/etc/passwd",
    "../outside/secret.py",
    "src/../../outside/secret.py",
    "C:/Windows/win.ini",
    "C:\\Windows\\win.ini",
    "\\\\server\\share\\secret.py",
    "//server/share/secret.py",
)
THROUGH_LINK = ("linked/secret.py", "linked/secret.py#outside_secret", "src/deeper/secret.py")


def run(root: Path, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["-C", str(root), *argv])
    return code, out.getvalue(), err.getvalue()


class TestSecretShapes(unittest.TestCase):
    """The fixtures below are secrets by the code's own rules, not by a new policy."""

    def test_each_fixture_secret_matches_the_code_patterns(self):
        for line in SECRETS:
            self.assertTrue(validate._SECRET.search(line) or sources.redact(line, {}) != line, line)
            self.assertNotEqual(sources.redact(line, {}), line, line)


class OutsideCase(unittest.TestCase):
    """A fixture project beside a directory outside it, reached by symbolic links."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-sec-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(engine.ENV_VAR, None)
        self.root = build_fixture(self.dir / "repo")
        self.outside = self.dir / "outside"
        self.outside.mkdir()
        (self.outside / "secret.py").write_text("def outside_secret():\n    return 1\n" + SECRET_TEXT,
                                                encoding="utf-8")
        (self.root / "src").mkdir()
        try:
            os.symlink(self.outside, self.root / "linked", target_is_directory=True)
            os.symlink(self.outside, self.root / "src" / "deeper", target_is_directory=True)
        except (OSError, NotImplementedError) as error:  # Windows without the privilege
            self.skipTest(f"symbolic links are not available: {error}")

    def assert_refused(self, code: int, out: str, err: str, target: str) -> None:
        self.assertEqual(code, 1, (target, out, err))
        self.assertIn("invalid-reference-path", err, target)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("outside_secret():", out + err)


class TestLookupsRefuseOutside(OutsideCase):
    """AC-T-CIL-SEC-01-01: `refs`, `why`, `engine map` and `engine impact`."""

    def test_refs_refuses_every_outside_path(self):
        for target in OUTSIDE + THROUGH_LINK:
            self.assert_refused(*run(self.root, "refs", target), target)

    def test_why_refuses_every_outside_path(self):
        for target in OUTSIDE + THROUGH_LINK:
            self.assert_refused(*run(self.root, "why", target), target)

    def test_engine_map_refuses_every_outside_path(self):
        for target in OUTSIDE + THROUGH_LINK:
            self.assert_refused(*run(self.root, "engine", "map", target), target)

    def test_engine_impact_takes_a_task_only(self):
        for target in OUTSIDE + THROUGH_LINK:
            code, out, err = run(self.root, "engine", "impact", target)
            self.assertEqual(code, 1, target)
            self.assertIn("invalid-", err, target)

    def test_the_link_itself_and_paths_inside_are_still_answered(self):
        # A link's own path is inside the repository: only reading through it leaves.
        for target in ("linked", "src/app.py", "src/app.py#run", "T-ONE"):
            code, out, err = run(self.root, "refs", target)
            self.assertEqual(code, 0, (target, err))
        self.assertEqual(run(self.root, "why", "linked")[0], 0)
        self.assertFalse(refs.through_link(self.root, "linked"))
        self.assertTrue(refs.through_link(self.root, "linked/secret.py"))
        self.assertFalse(refs.through_link(self.root, "src/app.py"))


class TestSourceQueriesRefuseOutside(OutsideCase):
    """AC-T-CIL-SEC-01-01: `engine query`, routed and with each source that takes a path."""

    def answer(self, *argv: str) -> dict:
        code, out, err = run(self.root, "engine", "query", *argv, "--json")
        self.assertEqual(code, 0, err)
        self.assertNotIn("outside_secret():", out)
        return json.loads(out)

    def assert_answer_refused(self, answer: dict, target: str) -> None:
        self.assertEqual(answer["status"], sources.UNAVAILABLE, target)
        self.assertEqual(answer["items"], [], target)
        self.assertTrue(any("invalid-reference-path" in d for d in answer["diagnostics"]), (target, answer))

    def test_routed_query_refuses_every_outside_path(self):
        for target in OUTSIDE + THROUGH_LINK:
            routed = self.answer("references", target)
            self.assertIsNone(routed["answeredBy"], target)
            self.assertFalse(routed["graphAsked"], target)
            self.assert_answer_refused(routed["answer"], target)

    def test_each_path_source_refuses_every_outside_path(self):
        for source in ("task-code-references", "agent-relations", "engine", "definitions"):
            operation = "definition" if source == "definitions" else "references"
            if source == "engine":
                operation = "callers"
            for target in OUTSIDE + THROUGH_LINK:
                self.assert_answer_refused(self.answer(operation, target, "--source", source),
                                           f"{source} {target}")


class TestReferenceWritesRefuseOutside(unittest.TestCase):
    """AC-T-CIL-SEC-01-01: `ref add`, `ref set` (a replacement) and `scope extend` take a path."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-sec-write-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "repo")
        self.code = self.root / layout.AUTHORITY_DIR / "CODE.md"

    def payload(self, path: str) -> dict:
        return {"task": "T-ONE", "title": "Read it", "path": path, "relation": "reads", "scope": "planned",
                "source": "agent", "recordedBy": "agent/builder"}

    def test_ref_add_refuses_every_outside_path(self):
        before = self.code.read_bytes() if self.code.is_file() else None
        for target in OUTSIDE:
            result = ref.add(self.root, self.payload(target))
            self.assertFalse(result["ok"], target)
            self.assertEqual(result["error"]["code"], "invalid-reference-path", (target, result))
        self.assertEqual(self.code.read_bytes() if self.code.is_file() else None, before)


class TestCaptureRefusesOutside(unittest.TestCase):
    """AC-T-CIL-SEC-01-01: a capture keeps only paths a record can hold."""

    def test_git_paths_outside_the_repository_are_skipped_with_a_reason(self):
        for raw in OUTSIDE:
            skipped: list = []
            self.assertIsNone(scope._decode(raw.encode("utf-8"), skipped), raw)
            self.assertEqual(len(skipped), 1, raw)
            self.assertTrue(skipped[0].startswith(raw), skipped)


@unittest.skipIf(GIT is None, "git is not installed")
class TestCaptureDoesNotReadThroughLinks(ScopeCase):
    """AC-T-CIL-SEC-01-01 and -02: a tracked link out of the repository is recorded by
    its own path; its target is never read, so nothing from it is recorded."""

    def test_link_recorded_target_never_read(self):
        outside = self.dir / "outside"
        outside.mkdir()
        (outside / "secret.py").write_text("def outside_secret():\n    return 1\n" + SECRET_TEXT,
                                           encoding="utf-8")
        self.repository()
        self.claim()
        try:
            os.symlink(outside / "secret.py", self.root / "src" / "link.py")
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"symbolic links are not available: {error}")
        self.close()
        found = self.references()
        self.assertIn("src/link.py", found)
        self.assertNotIn("outside_secret", {r.symbol for r in found.values()})
        text = self.code.read_text(encoding="utf-8")
        self.assertNotIn("outside_secret", text)
        for value in SECRET_VALUES:
            self.assertNotIn(value, text)


class TestCodepackReadsInsideOnly(OutsideCase):
    """AC-T-CIL-SEC-01-01: the context package reads a definition's first line inside the repository only."""

    def test_signature_is_read_inside_only(self):
        (self.root / "src" / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        self.assertEqual(codepack._signature(self.root, "src/app.py", 1), "def run():")
        for target in ("linked/secret.py", "src/deeper/secret.py", "../outside/secret.py",
                       str(self.outside / "secret.py")):
            self.assertIsNone(codepack._signature(self.root, target, 1), target)


@unittest.skipIf(GIT is None, "git is not installed")
class TestIgnoredAndSecretFilesRecordNothing(ScopeCase):
    """AC-T-CIL-SEC-01-02: what a capture and a reference write record."""

    IGNORED = {"local.env": "", "build/out.py": "def ignored_build():\n    return 1\n",
               "excluded.py": "def excluded_by_info():\n    return 1\n"}

    def setUp(self):
        super().setUp()
        self.repository({"src/app.py": "print('one')\n", ".gitignore": "*.env\nbuild/\n"})
        exclude = self.root / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("excluded.py\n", encoding="utf-8")

    def write_files(self) -> None:
        for name, text in self.IGNORED.items():
            self.write(name, text + SECRET_TEXT)
        # Not ignored, its content matching the secret patterns.
        self.write("src/settings.py", "def connect():\n    return 1\n" + SECRET_TEXT)

    def recorded(self) -> str:
        """Every byte the capture or the write left in the chronicle and its compiled views."""
        home = self.root / layout.HOME_DIR
        return "".join(p.read_text(encoding="utf-8", errors="replace")
                       for p in sorted(home.rglob("*")) if p.is_file())

    def assert_no_content(self, text: str) -> None:
        for value in SECRET_VALUES:
            self.assertNotIn(value, text)
        for name in ("ignored_build", "excluded_by_info", "API_KEY", "hunter2"):
            self.assertNotIn(name, text)

    def test_capture_records_no_ignored_file_and_no_content(self):
        self.claim()
        self.write_files()
        self.close()
        found = self.references()
        for name in self.IGNORED:
            self.assertNotIn(name, found)
        # The file that matches a pattern is recorded by its path and its code's names only.
        self.assertIn("src/settings.py", found)
        self.assertLessEqual({r.symbol for r in found.values()}, {None, "connect"})
        self.assert_no_content(self.recorded())

    def test_named_range_capture_records_no_ignored_file(self):
        base = self.git("rev-parse", "HEAD")
        self.write_files()
        self.git("add", "-f", "build/out.py")  # tracked, yet Git's rules ignore it
        self.git("add", "src/settings.py")
        self.commit("work")
        result = scope.capture(self.root, "T-THREE", base, "HEAD")
        self.assertTrue(result["ok"], result)
        found = self.references("T-THREE")
        self.assertNotIn("build/out.py", found)
        self.assertIn("src/settings.py", found)
        self.assert_no_content(self.recorded())

    def test_reference_write_records_the_path_and_no_content(self):
        self.write_files()
        for path in ("local.env", "build/out.py", "src/settings.py"):
            result = ref.add(self.root, {"task": "T-THREE", "title": "Read it", "path": path,
                                         "relation": "reads", "scope": "planned", "source": "agent",
                                         "recordedBy": "agent/builder"})
            self.assertTrue(result["ok"], result)
        self.assert_no_content(self.recorded())


class TestGraphLibraryIsHandedTheRootOnly(OutsideCase):
    """AC-T-CIL-SEC-01-02: Praukron passes the graph library the repository root and
    the index path; no file path below the root and nothing read from a file."""

    def test_index_requests_carry_no_file_and_no_content(self):
        (self.root / ".gitignore").write_text("*.env\n", encoding="utf-8")
        (self.root / "local.env").write_text(SECRET_TEXT, encoding="utf-8")
        (self.root / "src" / "settings.py").write_text("def connect():\n    return 1\n" + SECRET_TEXT,
                                                       encoding="utf-8")
        library = self.dir / "libs" / "libpraukron_graph.so"
        library.parent.mkdir()
        library.write_bytes(b"\x7fELF not really a library\n")
        os.environ[engine.ENV_VAR] = str(library)
        fake = FakeLibrary()
        opened: list = []
        real_open = fake.praukron_graph_open

        def praukron_graph_open(config):
            opened.append(json.loads(config.decode("utf-8")))
            return real_open(config)

        fake.praukron_graph_open = praukron_graph_open
        with mock.patch.object(engine, "_cdll", lambda path: fake):
            for _ in range(2):  # an index, then a refresh
                code, out, err = run(self.root, "engine", "index", "--json")
                self.assertEqual(code, 0, err)
        self.assertEqual(opened, [{"db": str(engine.index_path(self.root))}] * 2)
        handed = [r for r in fake.requests if r["op"] in ("index", "refresh")]
        self.assertEqual([r["op"] for r in handed], ["index", "refresh"])
        self.assertEqual(handed[0]["roots"], [str(self.root)])
        self.assertEqual(handed[1]["root"], str(self.root))
        sent = json.dumps(fake.requests + opened)
        for value in SECRET_VALUES + ("local.env", "settings.py", "outside", "linked"):
            self.assertNotIn(value, sent)


if __name__ == "__main__":
    unittest.main()
