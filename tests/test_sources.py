"""The source boundary, capabilities and index freshness (T-CIL-PROV-01).

Every structural answer in one shape, the status of the sources from the
command line and the dashboard, the engine's capabilities, the freshness of
the index, and the rule that only an explicit `praukron engine index`
refreshes it. No native build: the graph library is the Python simulation of
`test_engine.py` over the store of `test_code_map.py`.
"""

from __future__ import annotations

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

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import engine, layout, sources  # noqa: E402
from test_code_map import CODE, SOURCES as FILES, write_index  # noqa: E402
from test_engine import FakeLibrary, run, snapshot  # noqa: E402
from test_praukron import build_fixture  # noqa: E402

KNOWN = "0dbef57e463cd7511376487146b875fb91b4050d"
HAS_GIT = shutil.which("git") is not None


def git(root: Path, *argv: str) -> str:
    done = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "commit.gpgsign=false", *argv], capture_output=True, text=True, check=True)
    return done.stdout.strip()


class SourceCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-sources-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "shop")
        for path, text in FILES.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")
        (self.root / layout.AUTHORITY_DIR / "CODE.md").write_text(CODE, encoding="utf-8")
        self.db = engine.index_path(self.root)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(engine.ENV_VAR, None)

    def with_index(self) -> None:
        write_index(self.db, str(self.root), {p: len(t.encode("utf-8")) for p, t in FILES.items()})
        (self.db.parent / ".gitignore").write_bytes(b"*\n")

    def with_fake(self, fake: FakeLibrary) -> FakeLibrary:
        junk = self.dir / "libs" / "libpraukron_graph.so"
        junk.parent.mkdir(parents=True, exist_ok=True)
        junk.write_bytes(b"\x7fELF not really a library\n")
        os.environ[engine.ENV_VAR] = str(junk)
        patch = mock.patch.object(engine, "_cdll", lambda path: fake)
        patch.start()
        self.addCleanup(patch.stop)
        return fake

    def query(self, *argv: str) -> dict:
        code, out, err = run(self.root, "engine", "query", *argv, "--json")
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out)

    def commit(self) -> str:
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fixture")
        return git(self.root, "rev-parse", "HEAD")


class TestUnsupported(SourceCase):
    """AC-T-CIL-PROV-01-01."""

    def test_every_operation_a_source_lacks_is_unsupported_with_no_relationship(self) -> None:
        self.with_index()
        lacking = [(s, o) for s in sources.ORDER for o in sources.OPERATIONS if o not in sources.SUPPORTS[s]]
        self.assertTrue(lacking)
        for source, operation in lacking:
            with self.subTest(source=source, operation=operation):
                answer = self.query(operation, "normalize", "--source", source)
                self.assertEqual(answer["status"], sources.UNSUPPORTED)
                self.assertEqual((answer["items"], answer["total"]), ([], 0))
                self.assertNotEqual(answer["completeness"], sources.COMPLETE)

    def test_normalizing_items_for_a_lacking_operation_drops_them(self) -> None:
        answer = sources.normalize(sources.SEARCH, sources.CALLERS, "normalize",
                                   [{"from": "slug", "to": "normalize"}], basis="every file was read")
        self.assertEqual(answer.status, sources.UNSUPPORTED)
        self.assertEqual(answer.items, [])
        self.assertEqual(answer.completeness, sources.UNKNOWN)


@unittest.skipUnless(HAS_GIT, "git is not installed")
class TestFreshness(SourceCase):
    """AC-T-CIL-PROV-01-02."""

    def build(self, capability: dict | None = None) -> None:
        self.with_index()
        head, tree = sources.search.head_commit(self.root), sources.worktree_fingerprint(self.root)
        info = {"version": "0.1.0", "abi": 1, "engine_commit": KNOWN}
        self.assertIsNotNone(sources.record_index(self.root, self.db, info, head, tree, existed=False))

    def state(self, known: bool = True) -> dict:
        info = {"abi": 1, "engine_commit": KNOWN if known else "f" * 40}
        return sources.index_state(self.root, self.db, sources.capabilities(info))

    def test_unindexed_changes_at_the_indexed_commit_are_never_fresh(self) -> None:
        head = self.commit()
        self.build()
        state = self.state()
        self.assertEqual((state["freshness"], state["revision"]), (sources.FRESH, head))
        (self.root / "pkg/util.py").write_text("def normalize(text):\n    return text\n", encoding="utf-8")
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        for known in (True, False):
            self.assertIn(self.state(known)["freshness"], (sources.STALE, sources.UNKNOWN))
        git(self.root, "checkout", "-q", "--", "pkg/util.py")
        (self.root / "pkg/new.py").write_text("def added():\n    pass\n", encoding="utf-8")
        self.assertIn(self.state()["freshness"], (sources.STALE, sources.UNKNOWN))

    def test_changes_present_when_indexed_are_fresh_only_where_the_engine_indexes_them(self) -> None:
        self.commit()
        (self.root / "main.py").write_text("def main():\n    pass\n", encoding="utf-8")
        self.build()
        self.assertEqual(self.state(known=True)["freshness"], sources.FRESH)
        self.assertEqual(self.state(known=False)["freshness"], sources.UNKNOWN)
        (self.root / "main.py").write_text("def main():\n    return 1\n", encoding="utf-8")
        self.assertEqual(self.state(known=True)["freshness"], sources.STALE)

    def test_another_commit_is_stale_and_an_unrecorded_build_unknown(self) -> None:
        self.commit()
        self.build()
        (self.root / "main.py").write_text("x = 1\n", encoding="utf-8")
        git(self.root, "commit", "-q", "-am", "next")
        self.assertEqual(self.state()["freshness"], sources.STALE)
        head = git(self.root, "rev-parse", "HEAD")
        build = self.db.parent / "build.json"
        # Recorded for another build of the store, or without the working tree: unknown.
        build.write_text(json.dumps({"indexedAt": 1, "commit": head, "worktree": sources.CLEAN_TREE}))
        self.assertEqual(self.state()["freshness"], sources.UNKNOWN)
        build.write_text(json.dumps({"indexedAt": 1795765553, "commit": head}))
        self.assertEqual(self.state()["freshness"], sources.UNKNOWN)

    def test_hidden_directories_are_outside_what_the_engine_reads(self) -> None:
        self.commit()
        self.build()
        (self.root / layout.AUTHORITY_DIR / "JOURNAL.md").write_text("changed\n", encoding="utf-8")
        self.assertEqual(self.state()["freshness"], sources.FRESH)

    def test_a_running_index_reads_as_indexing(self) -> None:
        self.with_index()
        marker = self.db.parent / sources.INDEXING_FILE
        marker.write_text(json.dumps({"pid": os.getpid()}))
        self.assertEqual(sources.index_state(self.root, self.db)["freshness"], sources.INDEXING)
        marker.write_text(json.dumps({"pid": 2 ** 22 + 12345}))
        self.assertNotEqual(sources.index_state(self.root, self.db)["freshness"], sources.INDEXING)
        marker.unlink()
        self.db.unlink()
        self.assertEqual(sources.index_state(self.root, self.db)["freshness"], sources.UNAVAILABLE)


def _no_kill(*args: object) -> None:
    raise AssertionError(f"os.kill must not be called on Windows: {args}")


class _FakeKernel32:
    """Stands in for kernel32 so the Windows branch runs on every platform."""

    def __init__(self, handle: int = 0, error: int = 0, exit_code: int = 259, readable: bool = True) -> None:
        self.handle, self.error, self.exit_code, self.readable = handle, error, exit_code, readable
        self.opened: list = []
        self.closed: list = []

    def OpenProcess(self, access: int, inherit: bool, pid: int) -> int:  # noqa: N802
        self.opened.append((access, inherit, pid))
        return self.handle

    def GetExitCodeProcess(self, handle: int, code: object) -> int:  # noqa: N802
        code._obj.value = self.exit_code  # type: ignore[attr-defined]
        return 1 if self.readable else 0

    def CloseHandle(self, handle: int) -> int:  # noqa: N802
        self.closed.append(handle)
        return 1


class TestLiveness(SourceCase):
    """AC-T-WIN-LIVENESS-01-01 and -02: the indexing process is probed without
    sending it anything; on POSIX the behaviour is the one it always had."""

    def marker(self, pid: int) -> None:
        self.with_index()
        (self.db.parent / sources.INDEXING_FILE).write_text(json.dumps({"pid": pid}))

    def test_windows_asks_the_system_and_never_calls_os_kill(self) -> None:
        self.marker(4242)
        for lives in (True, False):
            with self.subTest(lives=lives), mock.patch.object(sources, "_ON_WINDOWS", True), \
                    mock.patch.object(sources.os, "kill", side_effect=_no_kill), \
                    mock.patch.object(sources, "_windows_process_lives", return_value=lives) as probe:
                state = sources.index_state(self.root, self.db)["freshness"]
                probe.assert_called_once_with(4242)
                if lives:
                    self.assertEqual(state, sources.INDEXING)
                else:
                    self.assertNotEqual(state, sources.INDEXING)

    def test_windows_probe_reads_open_process_and_exit_code(self) -> None:
        access_denied, invalid_parameter = 5, 87
        cases = [
            ("running", _FakeKernel32(handle=77, exit_code=259), True),
            ("exited", _FakeKernel32(handle=77, exit_code=0), False),
            ("exit code unreadable", _FakeKernel32(handle=77, readable=False), True),
            ("another user's", _FakeKernel32(error=access_denied), True),
            ("ended", _FakeKernel32(error=invalid_parameter), False),
        ]
        for name, kernel32, expected in cases:
            with self.subTest(name), mock.patch.object(sources.os, "kill", side_effect=_no_kill):
                self.assertIs(sources._windows_process_lives(4242, kernel32, lambda k=kernel32: k.error), expected)
                self.assertEqual(kernel32.opened, [(0x1000, False, 4242)])  # PROCESS_QUERY_LIMITED_INFORMATION
                self.assertEqual(kernel32.closed, [77] if kernel32.handle else [])
        self.assertFalse(sources._windows_process_lives(0, _FakeKernel32(handle=77)))

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_windows_probe_against_real_processes(self) -> None:
        with mock.patch.object(sources.os, "kill", side_effect=_no_kill):
            self.assertTrue(sources._windows_process_lives(os.getpid()))
            child = subprocess.Popen([sys.executable, "-c", "pass"])
            child.wait()
            self.assertFalse(sources._windows_process_lives(child.pid))

    @unittest.skipUnless(os.name == "nt", "needs Windows")
    def test_windows_marker_of_an_ended_process_is_not_indexing(self) -> None:
        # AC-T-WINDOWS-01-01: end to end, with a process that really ended.
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.marker(child.pid)
        with mock.patch.object(sources.os, "kill", side_effect=_no_kill):
            self.assertIsNone(sources.indexing_now(self.root))
            self.assertNotEqual(sources.index_state(self.root, self.db)["freshness"], sources.INDEXING)

    @unittest.skipIf(os.name == "nt", "POSIX only")
    def test_posix_keeps_signal_zero(self) -> None:
        self.marker(4242)
        cases = [
            ("live", None, True),
            ("ended", ProcessLookupError(), False),
            ("another user's", PermissionError(), True),
        ]
        for name, raised, indexing in cases:
            with self.subTest(name), mock.patch.object(sources.os, "kill", side_effect=raised) as kill:
                state = sources.index_state(self.root, self.db)["freshness"]
                kill.assert_called_once_with(4242, 0)
                self.assertEqual(state == sources.INDEXING, indexing)

    @unittest.skipIf(os.name == "nt", "POSIX only")
    def test_posix_reads_real_processes(self) -> None:
        self.assertTrue(sources._process_lives(os.getpid()))
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        self.assertFalse(sources._process_lives(child.pid))


class TestNothingInstalled(SourceCase):
    """AC-T-CIL-PROV-01-03."""

    def test_no_library_and_no_index_leave_every_record_and_reference_unchanged(self) -> None:
        chronicle = self.root / layout.AUTHORITY_DIR
        self.assertEqual(run(self.root, "compile")[0], 0)  # writes the generated index once
        before = snapshot(chronicle)
        code, refs_before, _ = run(self.root, "refs", "T-ONE", "--json")
        self.assertEqual(code, 0)
        for argv in (["validate"], ["compile"], ["engine", "status"], ["engine", "status", "--json"],
                     ["engine", "query", "references", "T-ONE", "--source", "task-code-references"],
                     ["engine", "query", "callers", "normalize", "--source", "engine"],
                     ["engine", "query", "definition", "normalize", "--source", "definitions"],
                     ["engine", "map", "T-ONE"], ["context", "T-ONE"], ["retrieve", "T-ONE"]):
            with self.subTest(argv=argv):
                code, out, err = run(self.root, *argv)
                self.assertEqual(code, 0, (out, err))
                self.assertNotIn("Traceback", err)
        self.assertEqual(snapshot(chronicle), before)
        self.assertEqual(run(self.root, "refs", "T-ONE", "--json")[1], refs_before)
        code, out, _ = run(self.root, "validate")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.root / engine.INDEX_DIR).exists())
        found = self.query("references", "T-ONE", "--source", "task-code-references")
        self.assertEqual(found["status"], sources.OK)
        self.assertEqual({i["id"] for i in found["items"]},
                         {r["id"] for r in json.loads(refs_before)["references"]})


class TestShape(SourceCase):
    """AC-T-CIL-PROV-01-04."""

    FIELDS = {"source", "order", "operation", "subject", "status", "engineCommit", "interfaceVersion",
              "indexedRevision", "completeness", "completenessBasis", "truncated", "total", "items",
              "diagnostics"}

    def test_every_answer_names_its_source_revision_status_completeness_and_truncation(self) -> None:
        info = {"abi": 1, "engine_commit": KNOWN}
        answer = sources.normalize(sources.ENGINE, sources.CALLERS, "normalize", [1, 2, 3], engine=info,
                                   indexed_revision="c" * 40).as_dict()
        self.assertEqual(set(answer), self.FIELDS)
        self.assertEqual((answer["engineCommit"], answer["interfaceVersion"]), (KNOWN, 1))
        self.assertEqual(answer["indexedRevision"], "c" * 40)
        # No basis stated: never complete.
        self.assertEqual((answer["completeness"], answer["truncated"]), (sources.UNKNOWN, False))
        with self.assertRaises(ValueError):
            sources.normalize(sources.ENGINE, sources.CALLERS, "normalize", [1])
        stated = sources.normalize(sources.REFERENCES, sources.REFERENCES_OP, "T-ONE", [1, 2], basis="read all")
        self.assertEqual((stated.completeness, stated.basis), (sources.COMPLETE, "read all"))
        self.assertIsNone(stated.engine_commit)
        cut = sources.normalize(sources.REFERENCES, sources.REFERENCES_OP, "T-ONE", [1, 2, 3], basis="read all",
                                limit=2)
        self.assertEqual((cut.items, cut.truncated, cut.completeness, cut.basis), ([1, 2], True, sources.PARTIAL, None))
        failed = sources.normalize(sources.DEFINITIONS, sources.DEFINITION, "x", [1], status=sources.UNAVAILABLE,
                                   basis="read all")
        self.assertEqual((failed.items, failed.completeness), ([], sources.UNKNOWN))

    def test_answers_from_the_command_line_carry_the_shape(self) -> None:
        self.with_index()
        whole = self.query("references", "T-ONE", "--source", "task-code-references")
        self.assertEqual(set(whole), self.FIELDS)
        self.assertEqual((whole["completeness"], whole["truncated"]), (sources.COMPLETE, False))
        self.assertTrue(whole["completenessBasis"])
        cut = self.query("references", "T-ONE", "--source", "task-code-references", "--limit", "1")
        self.assertEqual((cut["total"], cut["truncated"], cut["completeness"]), (1, True, sources.PARTIAL))
        found = self.query("definition", "Catalog.add", "--source", "definitions")
        self.assertEqual([(i["path"], i["name"]) for i in found["items"]], [("pkg/service.py", "add")])
        self.assertIsNone(found["engineCommit"])
        agent = self.query("references", "pkg/service.py#Catalog.add", "--source", "agent-relations")
        self.assertEqual([i["id"] for i in agent["items"]], ["CR-T-ONE-07"])


class TestRedaction(SourceCase):
    """AC-T-CIL-PROV-01-05."""

    def test_diagnostics_hold_no_credential_token_or_environment_value(self) -> None:
        environ = {"DEPLOY_KEY": "s3cr3t-deploy-value", "HOME": "/home/someone"}
        notes = ["cannot reach https://bob:pa55word@example.com/x with s3cr3t-deploy-value",
                 "token=abc123def456 failed; Authorization: Bearer abcdefghijklmnop1234",
                 "used ghp_" + "A" * 36 + " and sk-" + "b" * 24 + " from /home/someone/lib.so",
                 "password: 'hunter2hunter2'"]
        answer = sources.normalize(sources.SEARCH, sources.SEARCH_OP, "x", status=sources.UNAVAILABLE,
                                   diagnostics=notes, environ=environ)
        text = "\n".join(answer.diagnostics)
        for secret in ("s3cr3t-deploy-value", "pa55word", "abc123def456", "abcdefghijklmnop1234", "A" * 36,
                       "b" * 24, "/home/someone", "hunter2hunter2"):
            self.assertNotIn(secret, text)
        self.assertIn("$DEPLOY_KEY", text)

    def test_a_library_named_by_the_environment_is_not_shown_by_its_value(self) -> None:
        secret = self.dir / "token-a1b2c3d4e5f6" / "libpraukron_graph.so"
        secret.parent.mkdir()
        secret.write_bytes(b"not a library")
        os.environ[engine.ENV_VAR] = str(secret)
        answer = self.query("callers", "normalize", "--source", "engine")
        self.assertEqual(answer["status"], sources.LOAD_FAILED)
        shown = json.dumps(answer)
        self.assertNotIn("a1b2c3d4e5f6", shown)
        self.assertIn(f"${engine.ENV_VAR}", shown)
        code, out, _ = run(self.root, "engine", "query", "callers", "normalize", "--source", "engine")
        self.assertEqual(code, 0)
        self.assertNotIn("a1b2c3d4e5f6", out)


class TestStatus(SourceCase):
    """AC-T-CIL-PROV-01-06."""

    def check(self, state: dict) -> None:
        self.assertEqual([s["source"] for s in state["sources"]], list(sources.ORDER))
        for row in state["sources"]:
            self.assertIsInstance(row["available"], bool)
            self.assertIn("version", row)
        self.assertIn(state["freshness"]["freshness"], sources.FRESHNESS)
        for key in ("revision", "createdAt", "refreshedAt"):
            self.assertIn(key, state["freshness"])

    @unittest.skipUnless(HAS_GIT, "git is not installed")
    def test_the_command_line_shows_the_sources_in_order_and_the_index(self) -> None:
        head = self.commit()
        self.with_index()
        self.with_fake(FakeLibrary(info={"library": "praukron_graph", "version": "0.1.0", "abi": 1,
                                         "engine": "crowbett/codegraph", "engine_commit": KNOWN,
                                         "schema_version": 21}))
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        code, out, err = run(self.root, "engine", "status", "--json")
        self.assertEqual((code, err), (0, ""))
        state = json.loads(out)
        self.check(state)
        self.assertTrue(all(row["available"] for row in state["sources"]))
        self.assertIn("0.1.0", state["sources"][0]["version"])
        self.assertEqual((state["freshness"]["freshness"], state["freshness"]["revision"]), (sources.FRESH, head))
        self.assertEqual(state["freshness"]["refreshedAt"], "2026-11-27T07:45:53Z")
        self.assertEqual(state["freshness"]["createdAt"], "2026-11-27T07:45:53Z")
        code, text, _ = run(self.root, "engine", "status")
        self.assertEqual(code, 0)
        positions = [text.index(f" {name} ") for name in sources.ORDER]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("fresh", text)
        self.assertIn(head, text)
        self.assertIn("created 2026-11-27T07:45:53Z · refreshed 2026-11-27T07:45:53Z", text)

    def test_without_a_library_the_status_still_lists_every_source(self) -> None:
        code, out, _ = run(self.root, "engine", "status", "--json")
        self.assertEqual(code, 0)
        state = json.loads(out)
        self.check(state)
        self.assertFalse(state["sources"][0]["available"])
        self.assertEqual(state["freshness"]["freshness"], sources.UNAVAILABLE)

    def test_the_dashboard_shows_the_sources_in_order_and_the_index(self) -> None:
        self.with_index()
        code, out, err = run(self.root, "dashboard")
        self.assertEqual(code, 0, err)
        page = (self.root / ".praukron/compiled/dashboard.html").read_text(encoding="utf-8")
        section = re.search(r'<details class="group" id="code-sources">.*?</details>', page, re.S)
        self.assertIsNotNone(section)
        body = section.group(0)
        positions = [body.index(f"<b>{name}</b>") for name in sources.ORDER]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("<b>definitions</b> available · index schema 21", body)
        self.assertIn("<b>engine</b> unavailable", body)
        self.assertRegex(body, r"Index <b>(fresh|stale|indexing|unavailable|unknown)</b>")
        self.assertIn("revision", body)
        self.assertIn("created", body)
        self.assertIn("refreshed 2026-11-27T07:45:53Z", body)


class TestCapabilities(SourceCase):
    """AC-T-CIL-PROV-01-07."""

    STATES = {sources.SUPPORTED, sources.NOT_SUPPORTED, sources.UNKNOWN}

    def test_each_capability_is_stated_with_how_it_was_established(self) -> None:
        known = sources.capabilities({"abi": 1, "engine_commit": KNOWN})
        self.assertEqual(set(known), {sources.INCREMENTAL, sources.BRANCHES, sources.WORKTREE})
        self.assertEqual({k: v["state"] for k, v in known.items()},
                         {sources.INCREMENTAL: sources.SUPPORTED, sources.BRANCHES: sources.NOT_SUPPORTED,
                          sources.WORKTREE: sources.SUPPORTED})
        for value in known.values():
            self.assertIn("0dbef57e", value["basis"])
        for info in (None, {}, {"abi": 1, "engine_commit": "f" * 40}, {"abi": 2, "engine_commit": KNOWN}):
            with self.subTest(info=info):
                found = sources.capabilities(info)
                self.assertEqual({v["state"] for v in found.values()}, {sources.UNKNOWN})
                self.assertTrue(all(v["basis"] for v in found.values()))

    def test_the_status_reports_them_and_assumes_none(self) -> None:
        self.with_fake(FakeLibrary())  # an engine commit nobody has read
        state = json.loads(run(self.root, "engine", "status", "--json")[1])
        self.assertEqual(set(state["capabilities"]), {sources.INCREMENTAL, sources.BRANCHES, sources.WORKTREE})
        self.assertEqual({v["state"] for v in state["capabilities"].values()}, {sources.UNKNOWN})
        text = run(self.root, "engine", "status")[1]
        for label in sources.CAPABILITY_NAMES.values():
            self.assertIn(f"{label}: unknown", text)


class TestRefreshOnlyWhenAsked(SourceCase):
    """AC-T-CIL-PROV-01-08."""

    def test_queries_never_refresh_and_an_explicit_index_refreshes_incrementally(self) -> None:
        self.with_index()
        fake = self.with_fake(FakeLibrary())
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        self.assertEqual([r["op"] for r in fake.requests if r["op"] in ("index", "refresh")], ["index"])
        directory = self.db.parent
        # The simulated library rewrites the store's bytes on open; their content must not change.
        before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns if p.name == "build.json" else 0)
                  for p in directory.iterdir() if p.is_file()}
        fake.requests.clear()
        for argv in (["status"], ["status", "--json"], ["map", "T-ONE"], ["impact", "T-ONE"],
                     ["search", "normalize"],
                     *[["query", op, "normalize", "--source", source]
                       for source in sources.ORDER for op in sources.OPERATIONS]):
            with self.subTest(argv=argv):
                code, _, err = run(self.root, "engine", *argv)
                self.assertEqual(code, 0, err)
        self.assertEqual([r for r in fake.requests if r["op"] in ("index", "refresh")], [])
        after = {p.name: (p.read_bytes(), p.stat().st_mtime_ns if p.name == "build.json" else 0)
                 for p in directory.iterdir() if p.is_file()}
        self.assertEqual(after, before)
        # Asked for explicitly: the engine's own indexing, as an incremental refresh.
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        self.assertEqual([r["op"] for r in fake.requests if r["op"] in ("index", "refresh")], ["refresh"])
        self.assertFalse((directory / sources.INDEXING_FILE).exists())


class TestLibraryFaults(SourceCase):
    """AC-T-CIL-PROV-01-09."""

    def test_absent_unloadable_and_failing_libraries_give_that_status_and_exit_normally(self) -> None:
        self.with_index()
        answer = self.query("callers", "normalize", "--source", "engine")
        self.assertEqual(answer["status"], sources.ABSENT)
        os.environ[engine.ENV_VAR] = str(self.dir / "missing.so")
        self.assertEqual(self.query("callers", "normalize", "--source", "engine")["status"], sources.LOAD_FAILED)
        junk = self.dir / "junk.so"
        junk.write_bytes(b"not a library")
        os.environ[engine.ENV_VAR] = str(junk)
        self.assertEqual(self.query("callers", "normalize", "--source", "engine")["status"], sources.LOAD_FAILED)
        for fake in (FakeLibrary(abi=2), FakeLibrary(omit=("praukron_graph_call",))):
            with mock.patch.object(engine, "_cdll", lambda path, fake=fake: fake):
                self.assertEqual(self.query("callers", "normalize", "--source", "engine")["status"],
                                 sources.LOAD_FAILED)
        for fake in (FakeLibrary(fail={"callers": "the store is corrupt"}), FakeLibrary(raise_in="callers"),
                     FakeLibrary(raw={"callers": b"not json"}), FakeLibrary(open_fails=True)):
            with mock.patch.object(engine, "_cdll", lambda path, fake=fake: fake):
                answer = self.query("callers", "normalize", "--source", "engine")
                self.assertEqual(answer["status"], sources.CALL_FAILED)
                self.assertEqual((answer["items"], answer["engineCommit"]), ([], "0" * 40))
                self.assertTrue(answer["diagnostics"])
        with mock.patch.object(engine, "_cdll", lambda path: FakeLibrary(raise_in="callers")):
            code, out, err = run(self.root, "engine", "query", "callers", "normalize", "--source", "engine")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("call-failed", out)

    def test_a_working_library_answers_through_the_same_shape(self) -> None:
        self.with_index()
        fake = self.with_fake(FakeLibrary())
        fake.answer = lambda request: [{"name": "slug"}, {"name": "add"}] if request["op"] == "callers" else {}
        answer = self.query("callers", "normalize", "--source", "engine", "--limit", "1")
        self.assertEqual((answer["status"], answer["engineCommit"], answer["interfaceVersion"]),
                         (sources.OK, "0" * 40, 1))
        self.assertEqual((answer["items"], answer["truncated"]), ([{"name": "slug"}], True))


if __name__ == "__main__":
    unittest.main()
