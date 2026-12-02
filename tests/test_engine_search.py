"""The built-in last fallback search, `praukron engine search` (T-GRAPH-SEARCH-01).

These tests need neither the native graph library nor ripgrep. Indexes are
built here with `sqlite3` in the shape the engine writes; ripgrep is either
hidden from the search or stood in for by a small script, and the real one is
compared with the scan only where the machine has it. Only the assertions
that need FTS5 ranking are skipped where this Python's SQLite lacks FTS5.
"""

from __future__ import annotations

import ast
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import cli, engine, layout, search  # noqa: E402
from test_engine import FakeLibrary, WRAPPER, EXISTING  # noqa: E402
from test_praukron import build_fixture  # noqa: E402

FTS5 = search.fts5_missing() is None
NEEDS_FTS5 = unittest.skipUnless(FTS5, "this Python's SQLite has no FTS5")
GIT = shutil.which("git")

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE repos(id INTEGER PRIMARY KEY, name TEXT NOT NULL, root TEXT NOT NULL UNIQUE,
    indexed_at INTEGER NOT NULL DEFAULT 0);
CREATE TABLE files(id INTEGER PRIMARY KEY, repo_id INTEGER NOT NULL, path TEXT NOT NULL,
    lang TEXT NOT NULL, hash TEXT NOT NULL, mtime INTEGER NOT NULL, size INTEGER NOT NULL,
    lines INTEGER NOT NULL, module TEXT NOT NULL, package TEXT NOT NULL);
CREATE TABLE symbols(id INTEGER PRIMARY KEY, file_id INTEGER NOT NULL, repo_id INTEGER NOT NULL,
    parent_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL, qname TEXT NOT NULL,
    start_line INTEGER NOT NULL, end_line INTEGER NOT NULL, signature TEXT NOT NULL, doc TEXT);
CREATE VIEW symbols_fts_src AS SELECT id, name, qname, doc FROM symbols
    WHERE NOT (kind = 'const' AND signature LIKE '#define%');
"""

# path -> source; each symbol: (name, kind, qname, start, end, doc)
FILES = {
    "app/config.py": "def parse_config(text):\n    return text\n\n\ndef load_config(path):\n    return path\n",
    "app/cli.py": "def parse_args(argv):\n    return argv\n\n\ndef render(page):\n    return page\n",
    "app/other.py": "".join(f"def unrelated_{n}():\n    pass\n" for n in range(8)),
}
SYMBOLS = {
    "app/config.py": [("parse_config", "function", "app.config.parse_config", 1, 2, "Parse the config text."),
                      ("load_config", "function", "app.config.load_config", 5, 6, None)],
    "app/cli.py": [("parse_args", "function", "app.cli.parse_args", 1, 2, None),
                   ("render", "function", "app.cli.render", 5, 6, "Render one page.")],
    # Symbols that match no query here, so that term frequencies across the index mean something.
    "app/other.py": [(f"unrelated_{n}", "function", f"app.other.unrelated_{n}", 2 * n + 1, 2 * n + 2, None)
                     for n in range(8)],
}


def run(root: Path, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["-C", str(root), *argv])
    return code, out.getvalue(), err.getvalue()


def snapshot(directory: Path) -> dict[str, bytes]:
    return {p.relative_to(directory).as_posix(): p.read_bytes()
            for p in sorted(directory.rglob("*")) if p.is_file()}


def write_files(root: Path, files: dict[str, str], when: float) -> None:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        os.utime(path, (when, when))


def build_index(root: Path, indexed_at: int, symbols: dict | None = None, files: dict | None = None,
                tokenizer: str | None = None) -> Path:
    """An engine index in the engine's shape, written with sqlite3 alone."""
    symbols = SYMBOLS if symbols is None else symbols
    files = FILES if files is None else files
    db = root / engine.INDEX_DIR / engine.INDEX_FILE
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db)
    conn.executescript(SCHEMA)
    if tokenizer is None:
        tokenizer = "trigram" if _has_trigram() else "unicode61"
    conn.execute("CREATE VIRTUAL TABLE symbols_fts USING fts5(name, qname, doc, content='symbols_fts_src', "
                 f"content_rowid='id', tokenize='{tokenizer}')")
    conn.execute("INSERT INTO meta VALUES ('schema', '21')")
    conn.execute("INSERT INTO repos VALUES (1, ?, ?, ?)", (root.name, str(root), indexed_at))
    sid = 0
    for fid, (path, entries) in enumerate(sorted(symbols.items()), start=1):
        text = files.get(path, "")
        conn.execute("INSERT INTO files VALUES (?, 1, ?, 'python', 'h', ?, ?, ?, '', '')",
                     (fid, path, (indexed_at - 100) * 1_000_000_000, len(text.encode("utf-8")),
                      text.count("\n")))
        for name, kind, qname, start, end, doc in entries:
            sid += 1
            conn.execute("INSERT INTO symbols VALUES (?, ?, 1, NULL, ?, ?, ?, ?, ?, '', ?)",
                         (sid, fid, name, kind, qname, start, end, doc))
    conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES ('rebuild')")
    conn.commit()
    conn.close()
    return db


def _has_trigram() -> bool:
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='trigram')")
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


FAKE_RG = r"""
import json, os, sys
with open(os.environ["FAKE_RG_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\n")
sys.stdout.buffer.write(b"app/config.py\x001:def parse_config(text):\r\n")
"""


class SearchCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-search-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "repo")
        self.chronicle = self.root / layout.AUTHORITY_DIR
        self.now = int(time.time())
        self.built = self.now - 1000
        write_files(self.root, FILES, self.built - 500)
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop(engine.ENV_VAR, None)

    def no_ripgrep(self) -> None:
        patch = mock.patch.object(search, "ripgrep", lambda: None)
        patch.start()
        self.addCleanup(patch.stop)

    def fake_ripgrep(self) -> Path:
        script = self.dir / "fake_rg.py"
        script.write_text(FAKE_RG, encoding="utf-8")
        log = self.dir / "rg.log"
        os.environ["FAKE_RG_LOG"] = str(log)
        patch = mock.patch.object(search, "ripgrep", lambda: [sys.executable, str(script)])
        patch.start()
        self.addCleanup(patch.stop)
        return log

    def search_json(self, *argv: str) -> dict:
        code, out, err = run(self.root, "engine", "search", *argv, "--json")
        self.assertEqual((code, err), (0, ""), out)
        return json.loads(out)


class TestRankedFromTheIndex(SearchCase):
    """AC-T-GRAPH-SEARCH-01-01."""

    @NEEDS_FTS5
    def test_symbols_ranked_by_bm25_with_source_time_and_commit(self) -> None:
        db = build_index(self.root, self.built)
        commit = "c" * 40
        (db.parent / search.BUILD_FILE).write_text(json.dumps({"indexedAt": self.built, "commit": commit}),
                                                   encoding="utf-8")
        answer = self.search_json("parse", "config")
        self.assertEqual(answer["source"], "index")
        self.assertEqual(answer["mode"], "ranked")
        self.assertEqual(answer["unavailable"], [])
        names = [r["name"] for r in answer["results"]]
        # The symbol with both words ranks first; one with neither is absent.
        self.assertEqual(names[0], "parse_config")
        self.assertEqual(set(names), {"parse_config", "load_config", "parse_args"})
        scores = [r["score"] for r in answer["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertGreater(scores[0], scores[-1])
        first = answer["results"][0]
        self.assertEqual((first["path"], first["lines"], first["kind"]), ("app/config.py", [1, 2], "function"))
        self.assertEqual(first["qualifiedName"], "app.config.parse_config")
        self.assertEqual(answer["index"]["path"], ".praukron/engine/graph.db")
        self.assertEqual(answer["index"]["commit"], commit)
        built = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.built))
        self.assertEqual(answer["index"]["builtAt"], built)

        code, out, _ = run(self.root, "engine", "search", "parse", "config")
        self.assertEqual(code, 0)
        self.assertIn("Source: engine index (SQLite FTS5, BM25)", out)
        self.assertIn(f"built {built} at {commit}", out)
        self.assertIn("app.config.parse_config  app/config.py:1-2", out)

    @NEEDS_FTS5
    def test_the_ranking_is_bm25_as_sqlite_computes_it(self) -> None:
        db = build_index(self.root, self.built)
        conn = sqlite3.connect(db)
        expected = [row[0] for row in conn.execute(
            "SELECT s.name FROM symbols_fts JOIN symbols s ON s.id = symbols_fts.rowid "
            "WHERE symbols_fts MATCH ? ORDER BY bm25(symbols_fts), s.id", ('"config" OR "render"',))]
        conn.close()
        answer = self.search_json("config", "render")
        self.assertEqual([r["name"] for r in answer["results"]], expected)

    @NEEDS_FTS5
    def test_a_commit_recorded_for_another_build_is_not_claimed(self) -> None:
        db = build_index(self.root, self.built)
        (db.parent / search.BUILD_FILE).write_text(json.dumps({"indexedAt": self.built - 5, "commit": "d" * 40}),
                                                   encoding="utf-8")
        answer = self.search_json("render")
        self.assertIsNone(answer["index"]["commit"])
        self.assertIn("at an unrecorded commit", run(self.root, "engine", "search", "render")[1])

    @NEEDS_FTS5
    def test_the_limit_and_the_count_of_the_rest(self) -> None:
        build_index(self.root, self.built)
        answer = self.search_json("parse", "config", "--limit", "1")
        self.assertEqual((len(answer["results"]), answer["total"]), (1, 3))
        self.assertIn("2 more", run(self.root, "engine", "search", "parse", "config", "--limit", "1")[1])

    @unittest.skipUnless(GIT, "git is not installed")
    def test_index_records_the_commit_it_was_built_at(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-q", "-m", "fixture"], check=True)
        head = subprocess.run(["git", "-C", str(self.root), "rev-parse", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
        db = build_index(self.root, self.built)
        self.assertEqual(search.record_build(self.root, db), {"indexedAt": self.built, "commit": head})
        if FTS5:
            self.assertEqual(self.search_json("render")["index"]["commit"], head)

    def test_engine_index_records_the_build_beside_the_store(self) -> None:
        os.environ[engine.ENV_VAR] = str(self.dir / "libpraukron_graph.so")
        (self.dir / "libpraukron_graph.so").write_bytes(b"x")
        with mock.patch.object(engine, "_cdll", lambda path: FakeLibrary()):
            self.assertEqual(run(self.root, "engine", "index")[0], 0)
        record = json.loads((self.root / engine.INDEX_DIR / search.BUILD_FILE).read_text(encoding="utf-8"))
        # The simulated store is not SQLite: no build time, so its commit is never trusted.
        self.assertEqual(record["indexedAt"], None)
        self.assertIn("commit", record)

    def test_index_without_a_library_writes_nothing(self) -> None:
        self.assertEqual(run(self.root, "engine", "index")[0], 0)
        self.assertFalse((self.root / engine.INDEX_DIR).exists())


class TestOlderThanTheFile(SearchCase):
    """AC-T-GRAPH-SEARCH-01-02."""

    @NEEDS_FTS5
    def test_a_file_changed_after_the_build_is_marked(self) -> None:
        build_index(self.root, self.built)
        changed = self.root / "app/config.py"
        os.utime(changed, (self.now, self.now))
        answer = self.search_json("parse", "config", "render")
        marks = {r["name"]: r.get("olderThanFile", False) for r in answer["results"]}
        self.assertEqual(marks, {"parse_config": True, "load_config": True, "parse_args": False, "render": False})
        item = next(r for r in answer["results"] if r["name"] == "load_config")
        self.assertIn("after the index was built", item["why"])
        out = run(self.root, "engine", "search", "load_config")[1]
        self.assertIn("[index older than the file: the file changed after the index was built]", out)
        self.assertNotIn("older than the file", run(self.root, "engine", "search", "render")[1])

    @NEEDS_FTS5
    def test_a_file_gone_or_resized_with_an_old_time_is_marked(self) -> None:
        build_index(self.root, self.built)
        (self.root / "app/cli.py").unlink()
        config = self.root / "app/config.py"
        config.write_bytes(config.read_bytes() + b"# more\n")
        os.utime(config, (self.built - 500, self.built - 500))
        answer = self.search_json("parse", "config", "render")
        self.assertTrue(all(r.get("olderThanFile") for r in answer["results"]), answer["results"])
        why = {r["name"]: r["why"] for r in answer["results"]}
        self.assertIn("gone", why["render"])
        self.assertIn("size", why["parse_config"])


class TestTheNextStepAnswers(SearchCase):
    """AC-T-GRAPH-SEARCH-01-03."""

    def test_no_fts5_and_no_ripgrep_answers_from_a_scan(self) -> None:
        build_index(self.root, self.built) if FTS5 else None
        self.no_ripgrep()
        with mock.patch.object(search, "fts5_missing", lambda: "this Python's SQLite has no FTS5"):
            answer = self.search_json("parse_config")
        self.assertEqual(answer["source"], "scan")
        self.assertEqual([u["step"] for u in answer["unavailable"]], ["index", "ripgrep"])
        self.assertIn("no FTS5", answer["unavailable"][0]["reason"])
        self.assertIn("rg", answer["unavailable"][1]["reason"])
        self.assertEqual(answer["results"], [{"path": "app/config.py", "line": 1, "text": "def parse_config(text):"}])
        self.assertNotIn("index", answer)
        with mock.patch.object(search, "fts5_missing", lambda: "this Python's SQLite has no FTS5"):
            out = run(self.root, "engine", "search", "parse_config")[1]
        self.assertIn("Unavailable: engine index (SQLite FTS5, BM25): this Python's SQLite has no FTS5", out)
        self.assertIn("Unavailable: ripgrep:", out)
        self.assertIn("Source: Python scan of the files", out)

    def test_no_index_answers_from_ripgrep_where_present(self) -> None:
        log = self.fake_ripgrep()
        answer = self.search_json("parse", "config")
        self.assertEqual(answer["source"], "ripgrep")
        self.assertEqual(len(answer["unavailable"]), 1)
        unavailable = answer["unavailable"][0]
        self.assertEqual(unavailable["step"], "index")
        if FTS5:
            self.assertIn("no index at .praukron/engine/graph.db", unavailable["reason"])
        self.assertEqual(answer["results"], [{"path": "app/config.py", "line": 1, "text": "def parse_config(text):"}])
        call = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual(Path(call["cwd"]).resolve(), self.root)
        self.assertIn("--ignore-case", call["argv"])
        self.assertNotIn("--hidden", call["argv"])
        self.assertNotIn("--no-ignore", call["argv"])
        self.search_json("parse", "--hidden", "--no-ignore")
        call = json.loads(log.read_text(encoding="utf-8").splitlines()[1])
        self.assertIn("--hidden", call["argv"])
        self.assertIn("--no-ignore", call["argv"])

    def test_an_unreadable_index_is_named_and_skipped(self) -> None:
        self.no_ripgrep()
        db = self.root / engine.INDEX_DIR / engine.INDEX_FILE
        db.parent.mkdir(parents=True)
        db.write_bytes(b"not a store")
        answer = self.search_json("render")
        self.assertEqual(answer["source"], "scan")
        self.assertEqual(answer["unavailable"][0]["step"], "index")
        self.assertEqual(answer["results"][0]["path"], "app/cli.py")
        self.assertEqual(db.read_bytes(), b"not a store")

    def hidden_and_ignored(self) -> None:
        write_files(self.root, {
            "visible.txt": "needle in sight\n",
            ".hidden/inside.txt": "needle hidden\n",
            ".dotfile": "needle dotted\n",
            "build/out.txt": "needle ignored\n",
            ".gitignore": "build/\n",
        }, self.now)

    def scan_paths(self, *argv: str) -> set[str]:
        return {r["path"] for r in self.search_json("needle", "--limit", "100", *argv)["results"]}

    @unittest.skipUnless(GIT, "git is not installed")
    def test_the_scan_covers_hidden_and_ignored_files_when_asked(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.hidden_and_ignored()
        self.no_ripgrep()
        self.assertEqual(self.scan_paths(), {"visible.txt"})
        self.assertEqual(self.scan_paths("--hidden"), {"visible.txt", ".hidden/inside.txt", ".dotfile"})
        self.assertEqual(self.scan_paths("--no-ignore"), {"visible.txt", "build/out.txt"})
        self.assertEqual(self.scan_paths("--hidden", "--no-ignore"),
                         {"visible.txt", ".hidden/inside.txt", ".dotfile", "build/out.txt"})

    def test_the_scan_without_git_treats_nothing_as_ignored(self) -> None:
        self.hidden_and_ignored()
        self.no_ripgrep()
        with mock.patch.object(search, "_git", lambda: None):
            self.assertEqual(self.scan_paths(), {"visible.txt", "build/out.txt"})
            self.assertEqual(self.scan_paths("--hidden"),
                             {"visible.txt", ".hidden/inside.txt", ".dotfile", "build/out.txt"})

    @unittest.skipUnless(GIT and shutil.which("rg"), "needs git and ripgrep")
    def test_real_ripgrep_and_the_scan_agree(self) -> None:
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.hidden_and_ignored()
        for argv in ((), ("--hidden",), ("--no-ignore",), ("--hidden", "--no-ignore")):
            with self.subTest(argv=argv):
                answer = self.search_json("needle", "--limit", "100", *argv)
                self.assertEqual(answer["source"], "ripgrep")
                with mock.patch.object(search, "ripgrep", lambda: None):
                    scanned = self.search_json("needle", "--limit", "100", *argv)
                self.assertEqual(scanned["source"], "scan")
                self.assertEqual(answer["results"], scanned["results"])

    def test_line_endings_and_utf8(self) -> None:
        self.no_ripgrep()
        (self.root / "win.txt").write_bytes("first\r\nneedle — Ünïcode\r\nlast\r\n".encode("utf-8"))
        (self.root / "blob.bin").write_bytes(b"\0needle\0")
        answer = self.search_json("needle", "--exact")
        self.assertEqual(answer["results"], [{"path": "win.txt", "line": 2, "text": "needle — Ünïcode"}])


class TestExactAndPatterns(SearchCase):
    """AC-T-GRAPH-SEARCH-01-04."""

    def test_exact_strings_and_patterns_come_from_the_files_never_the_index(self) -> None:
        # The index knows a symbol the files no longer hold; the files hold text the index never saw.
        build_index(self.root, self.built, symbols={"app/config.py": [
            ("parse_config", "function", "app.config.parse_config", 1, 2, None),
            ("vanished", "function", "app.config.vanished", 3, 4, None)]})
        (self.root / "app/new.py").write_text("x = a.b(1)\nvanished_too = 'axb(1)'\n", encoding="utf-8")

        def never(*args, **kwargs):
            raise AssertionError("the index was read for an exact search")

        for with_rg in (False, True):
            with self.subTest(ripgrep=with_rg), mock.patch.object(search, "search_index", never), \
                    mock.patch.object(search, "_connect", never):
                if with_rg and shutil.which("rg"):
                    patch = mock.patch.object(search, "ripgrep", lambda: [shutil.which("rg")])
                else:
                    patch = mock.patch.object(search, "ripgrep", lambda: None)
                with patch:
                    exact = self.search_json("a.b(1)", "--exact")
                    self.assertIn(exact["source"], ("ripgrep", "scan"))
                    self.assertNotIn("index", exact)
                    self.assertEqual(exact["skipped"][0]["step"], "index")
                    # Literal: the dot is not a wildcard, so `axb(1)` does not match.
                    self.assertEqual(exact["results"], [{"path": "app/new.py", "line": 1, "text": "x = a.b(1)"}])
                    self.assertEqual(self.search_json("vanished", "--exact")["results"],
                                     [{"path": "app/new.py", "line": 2, "text": "vanished_too = 'axb(1)'"}])
                    pattern = self.search_json(r"a.b\(1\)", "--regex")
                    self.assertEqual([(r["path"], r["line"]) for r in pattern["results"]],
                                     [("app/new.py", 1), ("app/new.py", 2)])
                    self.assertEqual(self.search_json("Parse_Config", "--exact")["results"], [])

    def test_an_invalid_pattern_is_one_line(self) -> None:
        self.no_ripgrep()
        code, out, err = run(self.root, "engine", "search", "(", "--regex")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("not a valid pattern", err)
        self.assertEqual(len(err.strip().splitlines()), 1)


class TestReadOnly(SearchCase):
    @NEEDS_FTS5
    def test_a_search_never_writes_or_refreshes_the_index(self) -> None:
        build_index(self.root, self.built)
        os.utime(self.root / "app/config.py", (self.now, self.now))
        index_dir = self.root / engine.INDEX_DIR
        before, chronicle = snapshot(index_dir), snapshot(self.chronicle)
        fake = FakeLibrary()
        os.environ[engine.ENV_VAR] = str(self.dir / "libpraukron_graph.so")
        (self.dir / "libpraukron_graph.so").write_bytes(b"x")
        with mock.patch.object(engine, "_cdll", lambda path: fake):
            for argv in (["parse", "config"], ["render", "--exact"], ["re.der", "--regex"]):
                self.assertEqual(run(self.root, "engine", "search", *argv)[0], 0)
        self.assertEqual(fake.requests, [], "a search called the graph library")
        self.assertEqual(snapshot(index_dir), before)
        self.assertEqual(snapshot(self.chronicle), chronicle)


class TestNoRipgrepNoLibrary(unittest.TestCase):
    """AC-T-GRAPH-SEARCH-01-05: every command runs on a machine with neither."""

    def test_no_command_fails_without_ripgrep_or_a_graph_library(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="praukron-search-bare-")).resolve()
        self.addCleanup(shutil.rmtree, directory, True)
        root = build_fixture(directory / "repo")
        write_files(root, FILES, time.time())
        names = ("rg", "rg.exe")
        path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                               if p and not any((Path(p) / n).is_file() for n in names))
        env = {k: v for k, v in os.environ.items() if k != engine.ENV_VAR}
        env["PATH"] = path
        commands = [*EXISTING,
                    ["engine", "status"], ["engine", "status", "--json"], ["engine", "index"],
                    ["engine", "export"], ["engine", "map", "T-ONE"], ["engine", "impact", "T-ONE"],
                    ["why", "app/config.py"],
                    ["engine", "search", "parse", "config"], ["engine", "search", "parse", "--json"],
                    ["engine", "search", "def parse", "--exact"], ["engine", "search", "pa.se", "--regex"],
                    ["engine", "search", "parse", "--hidden", "--no-ignore"]]
        argvs = [["-C", str(root), *argv] for argv in commands]
        probe = subprocess.run([sys.executable, "-I", "-c", "import shutil; print(shutil.which('rg'))"],
                               capture_output=True, text=True, env=env, check=True)
        self.assertEqual(probe.stdout.strip(), "None", "ripgrep is still reachable")
        done = subprocess.run([sys.executable, "-I", "-c", WRAPPER, str(SRC), json.dumps(argvs)],
                              capture_output=True, text=True, env=env, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        results = json.loads(done.stdout)["results"]
        for result in results:
            with self.subTest(argv=result["argv"][2:]):
                self.assertEqual(result["code"], 0, result["err"])
                self.assertNotIn("Traceback", result["err"])
        searched = [r for r in results if r["argv"][2:4] == ["engine", "search"]]
        self.assertTrue(all("Python scan" in r["out"] or '"source": "scan"' in r["out"] for r in searched))
        self.assertIn("app/config.py:1: def parse_config(text):", searched[0]["out"])


class TestStandardLibraryOnly(unittest.TestCase):
    STANDARD = {"__future__", "dataclasses", "datetime", "json", "os", "pathlib", "re", "shutil", "sqlite3",
                "subprocess", "sys", "typing"}

    def test_the_search_module_uses_the_standard_library_only(self) -> None:
        tree = ast.parse((SRC / "praukron" / "search.py").read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, "search imports nothing else from Praukron")
                names.add((node.module or "").split(".")[0])
        self.assertEqual(names - self.STANDARD, set())


if __name__ == "__main__":
    unittest.main()
