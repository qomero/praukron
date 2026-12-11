"""Praukron drives the real graph library (T-GRAPH-LOAD-01).

Runs only where PRAUKRON_GRAPH_LIB names a built library: the `Graph library`
workflow sets it after the build. Elsewhere every test is skipped, so the main
suite needs no native build.

    PRAUKRON_GRAPH_LIB=native/graph/target/release/libpraukron_graph.dylib \
        python3 -m unittest tests.test_engine_library
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, engine, layout  # noqa: E402
from test_praukron import build_fixture  # noqa: E402
from test_symbols_ts import CHANGE, EXPECTED_WITH_LIBRARY, OUTLINES, OutlineCase  # noqa: E402
import test_symbols_rsgo as rsgo  # noqa: E402
import test_symbols_c as csyms  # noqa: E402

FIXTURE = ROOT / "native" / "graph" / "tests" / "fixture" / "shop"
ENGINE_COMMIT = "0dbef57e463cd7511376487146b875fb91b4050d"


def run(root: Path, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["-C", str(root), *argv])
    return code, out.getvalue(), err.getvalue()


def snapshot(directory: Path) -> dict[str, bytes]:
    return {p.relative_to(directory).as_posix(): p.read_bytes()
            for p in sorted(directory.rglob("*")) if p.is_file()}


def git(root: Path, *argv: str) -> str:
    return subprocess.run(["git", "-C", str(root), *argv], capture_output=True, text=True, check=True).stdout


@unittest.skipUnless(os.environ.get(engine.ENV_VAR), f"{engine.ENV_VAR} is not set")
class RealLibraryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-engine-real-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "shop")
        for item in FIXTURE.iterdir():
            target = self.root / item.name
            (shutil.copytree if item.is_dir() else shutil.copy2)(item, target)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "fixture")
        self.chronicle = self.root / layout.AUTHORITY_DIR
        self.before = snapshot(self.chronicle)

    def tearDown(self) -> None:
        self.assertEqual(snapshot(self.chronicle), self.before, "a chronicle record changed")

    def library_status(self) -> dict:
        library = engine.load(Path(os.environ[engine.ENV_VAR]))
        with library.open(engine.index_path(self.root)) as store:
            return store.status()

    def test_status_reports_the_engine_commit_and_interface(self) -> None:
        code, out, err = run(self.root, "engine", "status", "--json")
        self.assertEqual((code, err), (0, ""))
        state = json.loads(out)
        self.assertTrue(state["present"])
        self.assertEqual(state["from"], "environment")
        self.assertEqual(state["library"]["abi"], engine.ABI_VERSION)
        self.assertEqual(state["library"]["engine_commit"], ENGINE_COMMIT)
        self.assertFalse(state["index"]["present"])
        code, out, _ = run(self.root, "engine", "status")
        self.assertIn(ENGINE_COMMIT, out)

    def test_index_is_derived_ignored_and_refreshed_after_an_edit(self) -> None:
        code, out, err = run(self.root, "engine", "index", "--json")
        self.assertEqual(code, 0, err)
        first = json.loads(out)
        self.assertEqual(first["action"], "indexed")
        self.assertEqual(first["stats"]["files"], 7)
        self.assertEqual(first["stats"]["parse_errors"], 0)
        db = engine.index_path(self.root)
        self.assertTrue(db.is_file())
        self.assertEqual(db.relative_to(self.root).as_posix(), ".praukron/engine/graph.db")
        # Ignored by Git: nothing under the index directory is untracked or staged.
        self.assertEqual(git(self.root, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(git(self.root, "check-ignore", ".praukron/engine/graph.db").strip(),
                         ".praukron/engine/graph.db")
        # No record cites it.
        for name, data in snapshot(self.chronicle).items():
            self.assertNotIn(b".praukron/engine", data, name)
        symbols = first["status"]["symbols"]

        util = self.root / "pkg" / "util.py"
        util.write_text(util.read_text(encoding="utf-8")
                        + "\n\ndef shout(text):\n    return normalize(text).upper()\n", encoding="utf-8")
        code, out, err = run(self.root, "engine", "index", "--json")
        self.assertEqual(code, 0, err)
        second = json.loads(out)
        self.assertEqual(second["action"], "refreshed")
        self.assertEqual(second["stats"]["parsed"], 1)
        self.assertEqual(second["status"]["symbols"], symbols + 1)
        now = self.library_status()
        for key in ("files", "symbols", "edges", "resolved", "by_confidence"):
            self.assertEqual(second["status"][key], now[key], key)

        graph = json.loads(run(self.root, "engine", "export")[1])
        shout = [n for n in graph["nodes"] if n.get("name") == "shout"]
        self.assertEqual(len(shout), 1)
        self.assertEqual(shout[0]["path"], "pkg/util.py")
        self.assertTrue(any(e["source"] == shout[0]["id"] and e["kind"] == "call" for e in graph["edges"]))

        code, out, err = run(self.root, "engine", "index")
        self.assertEqual(code, 0, err)
        self.assertTrue(out.startswith(f"Refreshed {self.root}: "), out)
        self.assertIn("0 parsed", out)

    def test_export_holds_every_node_and_edge_with_the_library_counts(self) -> None:
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        code, out, err = run(self.root, "engine", "export")
        self.assertEqual((code, err), (0, ""))
        document = json.loads(out)
        self.assertEqual(document["source"], "graph-library")
        self.assertEqual(document["engine_commit"], ENGINE_COMMIT)
        counts, nodes, edges = document["counts"], document["nodes"], document["edges"]
        self.assertEqual(counts["nodes"], len(nodes))
        self.assertEqual(counts["edges"], len(edges))
        self.assertEqual(counts["files"], sum(1 for n in nodes if n["kind"] == "file"))
        status = self.library_status()
        self.assertEqual(counts["files"], status["files"])
        self.assertEqual(counts["symbols"], status["symbols"])
        self.assertEqual(counts["non_import_edges"], status["edges"])
        self.assertEqual(counts["resolved_non_import_edges"], status["resolved"])
        con = sqlite3.connect(str(engine.index_path(self.root)))
        try:
            rows = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("files", "symbols", "edges")}
        finally:
            con.close()
        self.assertEqual((counts["files"], counts["symbols"], counts["edges"]),
                         (rows["files"], rows["symbols"], rows["edges"]))
        for node in nodes:
            self.assertTrue(node["kind"] and node["path"], node)
            self.assertGreaterEqual(node["end_line"], node["start_line"], node)
        for edge in edges:
            self.assertTrue(edge["kind"] and edge["path"], edge)
            self.assertGreater(edge["line"], 0, edge)

        target = self.dir / "export" / "graph.json"
        code, out, err = run(self.root, "engine", "export", "--output", str(target))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), document)
        self.assertIn(f"{counts['nodes']} nodes and {counts['edges']} edges", out)

    def test_ignored_and_hidden_files_are_not_indexed(self) -> None:
        """AC-T-CIL-SEC-01-02: Git's ignore rules and hidden files decide what the
        library reads; every other file is indexed, whatever it holds."""
        (self.root / ".gitignore").write_text("*.env\nsecrets/\n", encoding="utf-8")
        exclude = self.root / ".git" / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("excluded.py\n", encoding="utf-8")
        files = {"local.env": "def ignored_by_suffix():\n    return 1\n",
                 "secrets/keys.py": "def ignored_by_directory():\n    return 1\n",
                 "excluded.py": "def ignored_by_info_exclude():\n    return 1\n",
                 ".hidden/leak.py": "def hidden_directory():\n    return 1\n",
                 ".leak.py": "def hidden_file():\n    return 1\n",
                 "pkg/settings.py": "def kept_settings():\n    return 1\n"
                                    "# password = hunter2-correct-horse\n"}
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        code, out, err = run(self.root, "engine", "index", "--json")
        self.assertEqual(code, 0, err)
        code, out, err = run(self.root, "engine", "export")
        self.assertEqual(code, 0, err)
        graph = json.loads(out)
        names = {n.get("name") for n in graph["nodes"]}
        paths = {n.get("path") for n in graph["nodes"]}
        for name in ("local.env", "secrets/keys.py", "excluded.py", ".hidden/leak.py", ".leak.py"):
            self.assertNotIn(name, paths)
        for name in ("ignored_by_suffix", "ignored_by_directory", "ignored_by_info_exclude",
                     "hidden_directory", "hidden_file"):
            self.assertNotIn(name, names)
        # Not ignored and not hidden: read and indexed, as the documentation says.
        self.assertIn("kept_settings", names)
        self.assertIn("pkg/settings.py", paths)

    def test_map_joins_the_index_to_task_references_by_source(self) -> None:
        """AC-T-GRAPH-JOIN-01-01, -02 and -04 on an index the library wrote."""
        from test_code_references import reference

        (self.chronicle / "CODE.md").write_text("# Code references\n\n" + "\n".join([
            reference("CR-T-ONE-01", "T-ONE", "pkg/service.py", Symbol="Catalog.add", Kind="method",
                      Scope="observed", Source="git_diff", Verification="verified"),
            reference("CR-T-ONE-02", "T-ONE", "pkg/util.py", Symbol="normalize", Kind="function",
                      Scope="observed", Source="static_analysis", Verification="verified"),
            reference("CR-T-ONE-03", "T-ONE", "web/format.js", Symbol="renderRow", Kind="function"),
            reference("CR-T-ONE-04", "T-ONE", "pkg/util.py", Symbol="removed_helper", Kind="function"),
        ]), encoding="utf-8")
        self.before = snapshot(self.chronicle)
        self.assertEqual(run(self.root, "engine", "index")[0], 0)

        code, out, err = run(self.root, "engine", "map", "T-ONE", "--json")
        self.assertEqual((code, err), (0, ""))
        result = json.loads(out)
        self.assertTrue(result["graph"]["present"])
        match = {r["id"]: r["match"] for r in result["references"]}
        self.assertEqual({i: m["matched"] for i, m in match.items()},
                         {"CR-T-ONE-01": True, "CR-T-ONE-02": True, "CR-T-ONE-03": True, "CR-T-ONE-04": False})
        self.assertEqual(match["CR-T-ONE-04"]["reason"], "symbol-absent")
        among = {(e["from"].get("symbol"), e["to"].get("symbol"), e["kind"]) for e in result["edges"] if e["among"]}
        self.assertIn(("Catalog.add", "normalize", "call"), among)
        self.assertTrue(all(e["source"] == "engine" for e in result["edges"]))
        self.assertTrue(all(u["source"] == "engine-unresolved" for u in result["unresolved"]))
        self.assertTrue(result["unresolved"], "the fixture calls names the engine cannot place")

        code, out, err = run(self.root, "engine", "map", "pkg/util.py#normalize", "--json")
        self.assertEqual((code, err), (0, ""))
        symbol = json.loads(out)
        self.assertEqual([t["id"] for t in symbol["tasks"]], ["T-ONE"])
        callers = {e["from"].get("symbol") for e in symbol["edges"] if e["to"].get("symbol") == "normalize"}
        self.assertTrue({"Catalog.add", "slug"} <= callers, callers)

        # The same index, read where no library is: only sqlite3 is needed.
        with mock.patch.dict(os.environ, {engine.ENV_VAR: ""}), \
                mock.patch.object(engine, "_cdll", side_effect=AssertionError("the library was loaded")):
            code, again, err = run(self.root, "engine", "map", "T-ONE", "--json")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(again)["edges"], result["edges"])

    def test_impact_follows_the_real_graph_to_the_tasks_and_decisions_behind_the_callers(self) -> None:
        """AC-T-GRAPH-IMPACT-01-01 and -03 on an index the library wrote."""
        from test_code_references import reference

        (self.chronicle / "CODE.md").write_text("# Code references\n\n" + "\n".join([
            reference("CR-T-THREE-01", "T-THREE", "pkg/util.py", Symbol="normalize", Kind="function"),
            reference("CR-T-ONE-01", "T-ONE", "pkg/service.py", Symbol="Catalog.add", Kind="method",
                      Scope="observed", Source="git_diff", Verification="verified"),
            reference("CR-T-TWO-01", "T-TWO", "main.py", Symbol="main", Kind="function", Scope="observed",
                      Source="git_diff"),
        ]), encoding="utf-8")
        self.before = snapshot(self.chronicle)
        self.assertEqual(run(self.root, "engine", "index")[0], 0)

        code, out, err = run(self.root, "engine", "impact", "T-THREE", "--depth", "1", "--json")
        self.assertEqual((code, err), (0, ""))
        result = json.loads(out)
        self.assertTrue(result["graph"]["present"])
        self.assertEqual([t["node"].get("symbol") for t in result["touched"]], ["normalize"])
        reached = {p["node"].get("symbol"): p for p in result["reached"]}
        self.assertTrue({"Catalog.add", "slug"} <= set(reached), set(reached))
        self.assertTrue(all(p["marks"] and len(p["marks"]) == p["depth"] for p in result["reached"]))
        self.assertIn("T-ONE", [t["id"] for t in result["tasks"]])
        self.assertNotIn("T-TWO", [t["id"] for t in result["tasks"]])
        # ADR-001 governs every fixture task, T-THREE too: listed apart, not as something reached.
        self.assertEqual([d["id"] for d in result["ownDecisions"]], ["ADR-001"])
        # The fixture calls names the engine cannot place (strip, lower, append): unknown, never none.
        unknown = {u["node"]["id"]: u for u in result["unknown"]}
        self.assertTrue(unknown, "an unresolved edge on the touched code makes reach unknown")

        # Depth 2 reaches main, which calls Catalog.add, and T-TWO behind it.
        code, out, err = run(self.root, "engine", "impact", "T-THREE", "--json")
        self.assertEqual((code, err), (0, ""))
        deeper = json.loads(out)
        self.assertEqual(deeper["depth"], 2)
        self.assertIn("main", {p["node"].get("symbol") for p in deeper["reached"]})
        self.assertIn("T-TWO", [t["id"] for t in deeper["tasks"]])
        code, text, err = run(self.root, "engine", "impact", "T-THREE")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("What this change must be checked against.", text)
        self.assertIn("reach unknown", text)

    def test_search_ranks_the_real_index_and_states_its_build(self) -> None:
        """T-GRAPH-SEARCH-01: the engine's own full-text table, read with sqlite3 alone."""
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        head = git(self.root, "rev-parse", "HEAD").strip()
        db = engine.index_path(self.root)
        before = db.read_bytes()
        code, out, err = run(self.root, "engine", "search", "normalize", "text", "--json")
        self.assertEqual(code, 0, err)
        answer = json.loads(out)
        if any(u["step"] == "index" and "FTS5" in u["reason"] for u in answer["unavailable"]):
            self.skipTest("this Python's SQLite has no FTS5")
        self.assertEqual(answer["source"], "index")
        self.assertEqual(answer["index"]["commit"], head)
        first = answer["results"][0]
        self.assertEqual((first["name"], first["path"], first["kind"]), ("normalize", "pkg/util.py", "function"))
        self.assertNotIn("olderThanFile", first)
        util = self.root / "pkg" / "util.py"
        util.write_text(util.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
        later = json.loads(run(self.root, "engine", "search", "normalize", "--json")[1])
        self.assertTrue(later["results"][0]["olderThanFile"])
        self.assertEqual(db.read_bytes(), before, "a search wrote the index")

    def test_routed_callees_carry_the_engines_exact_edge(self) -> None:
        """A routed `engine query callees` keeps the engine's answer, with its exact
        edge, when the walk reaches the search only because that answer was partial."""
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        code, out, err = run(self.root, "engine", "query", "callees", "slug", "--source", "engine", "--json")
        self.assertEqual((code, err), (0, ""))
        alone = json.loads(out)
        code, out, err = run(self.root, "engine", "query", "callees", "slug", "--json")
        self.assertEqual((code, err), (0, ""))
        routed = json.loads(out)
        text = json.dumps(alone["items"])
        self.assertIn("normalize", text)
        self.assertIn("exact", text)
        self.assertEqual(routed["answeredBy"], "engine", routed["steps"])
        self.assertTrue(routed["graphUsed"])
        self.assertEqual(routed["answer"]["items"], alone["items"])
        search = [step for step in routed["steps"] if step["source"] == "search"]
        if search:
            self.assertNotEqual(search[0]["reason"], "answered")

    def test_go_and_rust_methods_resolve_under_their_type(self) -> None:
        """A Go method with a receiver and a Rust method in an `impl` block resolve
        as Type.method. The engine stores both with no parent and names the type
        in the method's container column; the match places the method under it."""
        from test_code_references import reference

        (self.chronicle / "CODE.md").write_text("# Code references\n\n" + "\n".join([
            reference("CR-T-ONE-01", "T-ONE", "store.go", Symbol="Store.Open", Kind="method"),
            reference("CR-T-ONE-02", "T-ONE", "lib.rs", Symbol="Engine::open", Kind="method"),
        ]), encoding="utf-8")
        self.before = snapshot(self.chronicle)
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        code, out, err = run(self.root, "engine", "map", "T-ONE", "--json")
        self.assertEqual((code, err), (0, ""))
        match = {r["id"]: r["match"] for r in json.loads(out)["references"]}
        self.assertTrue(match["CR-T-ONE-01"]["matched"], match["CR-T-ONE-01"])
        self.assertTrue(match["CR-T-ONE-02"]["matched"], match["CR-T-ONE-02"])
        self.assertEqual([n["symbol"] for n in match["CR-T-ONE-01"]["nodes"]], ["Store.Open"])
        self.assertEqual([n["symbol"] for n in match["CR-T-ONE-02"]["nodes"]], ["Engine.open"])

    def test_a_failing_call_is_one_line(self) -> None:
        library = engine.load(Path(os.environ[engine.ENV_VAR]))
        with library.open(self.dir / "scratch.db") as store:
            with self.assertRaises(engine.EngineError) as caught:
                store.call({"op": "no-such-op"})
            self.assertIn("unknown op", str(caught.exception))
            with self.assertRaises(engine.EngineError) as caught:
                store.index([self.dir / "does-not-exist"])
            self.assertNotIn("\n", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get(engine.ENV_VAR), f"{engine.ENV_VAR} is not set")
class RealOutlineCaptureTest(OutlineCase):
    """TypeScript, TSX and JavaScript symbols recorded at close with the real library
    (AC-T-GRAPH-SYMBOLS-TS-01-02 and -04)."""

    keep_library = True

    def setUp(self) -> None:
        super().setUp()
        self.library = engine.load(Path(os.environ[engine.ENV_VAR]))

    def names_at(self, text: bytes, path: str) -> list[str]:
        return [s["qname"] for s in self.library.outline(path, text)["symbols"]]

    def test_the_hand_written_outlines_of_the_capture_tests_hold(self) -> None:
        kept = ("function", "method", "class", "interface", "type", "enum")
        for text, expected in OUTLINES.items():
            path = "a.tsx" if "<" in text else "a.ts"
            with self.subTest(text=text.splitlines()[0]):
                result = self.library.outline(path, text.encode("utf-8"))
                self.assertFalse(result["has_errors"])
                got = [(s["kind"], s["qname"], s["start_line"], s["end_line"])
                       for s in result["symbols"] if s["kind"] in kept]
                self.assertEqual(got, expected)

    def test_changed_symbols_of_each_language_are_recorded(self) -> None:
        base, head = self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), EXPECTED_WITH_LIBRARY)
        self.assertEqual(self.unresolved(result), {})
        for key, reference in self.references_of().items():
            with self.subTest(symbol=key):
                self.assertEqual(reference.revision, base if reference.relation == "deletes" else head)
                text = subprocess.run(["git", "-C", str(self.root), "show", f"{reference.revision}:./{reference.path}"],
                                      capture_output=True, check=True).stdout
                if reference.path.startswith("web/"):
                    self.assertIn(reference.symbol, self.names_at(text, reference.path))
                    self.assertTrue(reference.evidence.endswith("(graph library outline)"), reference.evidence)
                self.assertRegex(text.decode("utf-8"), r"\b" + reference.symbol.rsplit(".", 1)[-1] + r"\b")

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self) -> None:
        self.change({"web/broken.ts": ("export function ok() {\n  return 1;\n}\n",
                                       "export function broken(: {\n  return 1;\n"),
                     "src/Main.java": ("class Main {\n  int a() { return 0; }\n}\n", "class Main {\n  int a() { return 1; }\n}\n")})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {
            "web/broken.ts": "does not parse: the grammar found a syntax error at the head",
            "src/Main.java": "no deterministic symbol extractor for this file type"})

    def test_another_language_is_refused_by_the_outline(self) -> None:
        with self.assertRaisesRegex(engine.EngineError, "only TypeScript, TSX, JavaScript, Rust, Go, C and C\\+\\+"):
            self.library.outline("src/Main.java", b"class Main {}\n")


@unittest.skipUnless(os.environ.get(engine.ENV_VAR), f"{engine.ENV_VAR} is not set")
class RealRustGoCaptureTest(OutlineCase):
    """Rust and Go symbols recorded at close with the real library
    (AC-T-GRAPH-SYMBOLS-RSGO-01-01 and -02)."""

    keep_library = True

    def setUp(self) -> None:
        super().setUp()
        self.library = engine.load(Path(os.environ[engine.ENV_VAR]))

    def names_at(self, text: bytes, path: str) -> list[str]:
        return [s["qname"] for s in self.library.outline(path, text)["symbols"]]

    def test_the_hand_written_outlines_of_the_capture_tests_hold(self) -> None:
        for text, expected in rsgo.OUTLINES.items():
            path = "a.rs" if "fn " in text else "a.go"
            with self.subTest(text=text.splitlines()[0]):
                result = self.library.outline(path, text.encode("utf-8"))
                self.assertEqual(result["lang"], "rust" if path == "a.rs" else "go")
                self.assertFalse(result["has_errors"])
                self.assertFalse(result["limited"])
                got = [(s["kind"], s["qname"], s["start_line"], s["end_line"]) for s in result["symbols"]]
                self.assertEqual(got, expected)

    def test_changed_symbols_of_rust_and_go_are_recorded(self) -> None:
        base, head = self.change(rsgo.CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), rsgo.EXPECTED_WITH_LIBRARY)
        self.assertEqual(self.unresolved(result), {})
        for key, reference in self.references_of().items():
            with self.subTest(symbol=key):
                self.assertEqual(reference.revision, base if reference.relation == "deletes" else head)
                text = subprocess.run(["git", "-C", str(self.root), "show", f"{reference.revision}:./{reference.path}"],
                                      capture_output=True, check=True).stdout
                if not reference.path.endswith(".py"):
                    self.assertIn(reference.symbol, self.names_at(text, reference.path))
                    self.assertTrue(reference.evidence.endswith("(graph library outline)"), reference.evidence)
                last = reference.symbol.rsplit(".", 1)[-1].rsplit("::", 1)[-1]
                self.assertRegex(text.decode("utf-8"), r"\b" + last + r"\b")

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self) -> None:
        self.change({"src/broken.rs": ("fn ok() -> i32 {\n    1\n}\n", "fn broken( {\n    1\n"),
                     "store/broken.go": ("package store\n\nfunc Ok() {}\n", "package store\n\nfunc (s *S) {\n")})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {
            "src/broken.rs": "does not parse: the grammar found a syntax error at the head",
            "store/broken.go": "does not parse: the grammar found a syntax error at the head"})


@unittest.skipUnless(os.environ.get(engine.ENV_VAR), f"{engine.ENV_VAR} is not set")
class RealCCaptureTest(OutlineCase):
    """C and C++ symbols recorded at close with the real library
    (AC-T-GRAPH-SYMBOLS-C-01-01 and -02)."""

    keep_library = True

    def setUp(self) -> None:
        super().setUp()
        self.library = engine.load(Path(os.environ[engine.ENV_VAR]))

    def names_at(self, text: bytes, path: str) -> list[str]:
        return [s["qname"] for s in self.library.outline(path, text)["symbols"]]

    def test_the_hand_written_outlines_of_the_capture_tests_hold(self) -> None:
        for text, expected in csyms.OUTLINES.items():
            path = csyms.path_of(text)
            with self.subTest(text=text.splitlines()[0]):
                result = self.library.outline(path, text.encode("utf-8"))
                self.assertEqual(result["lang"], "cpp" if path.endswith(".cpp") else "c")
                self.assertFalse(result["has_errors"])
                self.assertFalse(result["limited"])
                got = [(s["kind"], s["qname"], s["start_line"], s["end_line"]) for s in result["symbols"]]
                self.assertEqual(got, expected)

    def test_changed_symbols_of_c_and_cpp_are_recorded(self) -> None:
        base, head = self.change(csyms.CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), csyms.EXPECTED_WITH_LIBRARY)
        self.assertEqual(self.unresolved(result), {})
        for key, reference in self.references_of().items():
            with self.subTest(symbol=key):
                self.assertEqual(reference.revision, base if reference.relation == "deletes" else head)
                text = subprocess.run(["git", "-C", str(self.root), "show", f"{reference.revision}:./{reference.path}"],
                                      capture_output=True, check=True).stdout
                if not reference.path.endswith(".py"):
                    self.assertIn(reference.symbol, self.names_at(text, reference.path))
                    self.assertTrue(reference.evidence.endswith("(graph library outline)"), reference.evidence)
                last = reference.symbol.rsplit(".", 1)[-1].rsplit("::", 1)[-1]
                self.assertRegex(text.decode("utf-8"), r"\b" + last + r"\b")

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self) -> None:
        self.change({"src/broken.c": ("int ok(void) {\n  return 1;\n}\n", "int broken( {\n  return 1;\n"),
                     "src/broken.cpp": ("class A {\n  void f();\n};\n", "class A {\n  void f(;\n};\n")})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {
            "src/broken.c": "does not parse: the grammar found a syntax error at the head",
            "src/broken.cpp": "does not parse: the grammar found a syntax error at the head"})
