"""Loads the graph library with ctypes, indexes the fixture and checks the answers.

Standard library only. The library path comes from PRAUKRON_GRAPH_LIB. When
PRAUKRON_GRAPH_REPORT names a file, a JSON summary of what the library
returned is written there.

    PRAUKRON_GRAPH_LIB=target/release/libpraukron_graph.dylib \
        python3 -I native/graph/tests/test_library.py
"""

import collections
import ctypes
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixture", "shop")
OUTLINE_FIXTURE = os.path.join(HERE, "fixture", "outline")
RUST_WORKSPACE = os.path.join(HERE, "fixture", "rustws")
ENGINE_COMMIT = "0dbef57e463cd7511376487146b875fb91b4050d"

# Callers the fixture defines, as (caller name, file path suffix).
EXPECTED_CALLERS = {
    "normalize": {("slug", "/pkg/util.py"), ("add", "/pkg/service.py")},
    "formatPrice": {("renderRow", "/web/format.js")},
}

REPORT = {}


def load(path):
    lib = ctypes.CDLL(path)
    lib.praukron_graph_info.restype = ctypes.c_void_p
    lib.praukron_graph_info.argtypes = []
    lib.praukron_graph_open.restype = ctypes.c_void_p
    lib.praukron_graph_open.argtypes = [ctypes.c_char_p]
    lib.praukron_graph_call.restype = ctypes.c_void_p
    lib.praukron_graph_call.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.praukron_graph_free.restype = None
    lib.praukron_graph_free.argtypes = [ctypes.c_void_p]
    lib.praukron_graph_close.restype = None
    lib.praukron_graph_close.argtypes = [ctypes.c_void_p]
    lib.praukron_graph_last_error.restype = ctypes.c_char_p
    lib.praukron_graph_last_error.argtypes = []
    lib.praukron_graph_outline.restype = ctypes.c_void_p
    lib.praukron_graph_outline.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
    return lib


def take(lib, pointer):
    try:
        return json.loads(ctypes.string_at(pointer).decode("utf-8"))
    finally:
        lib.praukron_graph_free(pointer)


class GraphLibraryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = os.environ.get("PRAUKRON_GRAPH_LIB")
        if not path:
            raise unittest.SkipTest("PRAUKRON_GRAPH_LIB is not set")
        cls.lib = load(path)
        cls.tmp = tempfile.mkdtemp(prefix="praukron-graph-")
        cls.root = os.path.join(cls.tmp, "shop")
        shutil.copytree(FIXTURE, cls.root)
        cls.db = os.path.join(cls.tmp, "store", "graph.db")
        cls.handle = cls.lib.praukron_graph_open(json.dumps({"db": cls.db}).encode())
        if not cls.handle:
            raise AssertionError("open failed: %r" % cls.lib.praukron_graph_last_error())
        cls.indexed = cls.call({"op": "index", "roots": [cls.root], "full": True})
        REPORT["index"] = cls.indexed

    @classmethod
    def tearDownClass(cls):
        cls.lib.praukron_graph_close(cls.handle)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def call(cls, request):
        return take(cls.lib, cls.lib.praukron_graph_call(cls.handle, json.dumps(request).encode()))

    def result(self, request):
        response = self.call(request)
        self.assertTrue(response.get("ok"), response)
        return response["result"]

    def test_info(self):
        info = take(self.lib, self.lib.praukron_graph_info())
        REPORT["info"] = info
        self.assertEqual(info["abi"], 1)
        self.assertEqual(info["engine_commit"], ENGINE_COMMIT)

    def test_index_saw_the_fixture(self):
        self.assertTrue(self.indexed.get("ok"), self.indexed)
        self.assertEqual(self.indexed["result"]["files"], 7)
        self.assertEqual(self.indexed["result"]["parse_errors"], 0)

    def test_callers_of_known_functions(self):
        found = {}
        for symbol, expected in sorted(EXPECTED_CALLERS.items()):
            tree = self.result({"op": "callers", "symbol": symbol, "depth": 1})
            callers = set()
            for root in tree["roots"]:
                self.assertEqual(root["name"], symbol)
                for child in root.get("children", []):
                    self.assertIn("name", child, child)
                    callers.add((child["name"], child["file"]))
            got = {(name, suffix) for name, suffix in expected
                   if any(n == name and f.endswith(suffix) for n, f in callers)}
            found[symbol] = sorted("%s %s" % (n, f.rsplit("/", 2)[-2] + "/" + f.rsplit("/", 1)[-1])
                                   for n, f in callers)
            self.assertEqual(got, expected, callers)
            self.assertEqual(len(callers), len(expected), callers)
        REPORT["callers"] = found

    def test_whole_graph_matches_the_engine(self):
        graph = self.result({"op": "graph"})
        status = self.result({"op": "status"})
        counts = graph["counts"]
        nodes, edges = graph["nodes"], graph["edges"]

        # The engine's own statistics.
        self.assertEqual(counts["files"], status["files"])
        self.assertEqual(counts["symbols"], status["symbols"])
        self.assertEqual(counts["non_import_edges"], status["edges"])
        self.assertEqual(counts["resolved_non_import_edges"], status["resolved"])
        by_confidence = collections.Counter(
            e["confidence"] for e in edges if e["kind"] != "import" and e["target"]
            and e["target"].startswith("s:"))
        self.assertEqual(dict(by_confidence), status["by_confidence"])

        # The engine's own store, read directly.
        con = sqlite3.connect(self.db)
        try:
            raw = {t: con.execute("SELECT count(*) FROM %s" % t).fetchone()[0]
                   for t in ("repos", "files", "symbols", "edges")}
        finally:
            con.close()
        self.assertEqual(len(graph["repos"]), raw["repos"])
        self.assertEqual(counts["files"], raw["files"])
        self.assertEqual(counts["symbols"], raw["symbols"])
        self.assertEqual(len(edges), raw["edges"])
        self.assertEqual(counts["nodes"], len(nodes))
        self.assertEqual(counts["edges"], len(edges))

        # Every edge joins nodes that exist; every node has a path and lines.
        ids = [n["id"] for n in nodes]
        self.assertEqual(len(ids), len(set(ids)))
        known = set(ids)
        for n in nodes:
            self.assertTrue(n["path"], n)
            self.assertGreaterEqual(n["end_line"], n["start_line"], n)
        for e in edges:
            self.assertIn(e["source"], known, e)
            if e["target"] is not None:
                self.assertIn(e["target"], known, e)
            self.assertGreater(e["line"], 0, e)

        # A call the fixture makes is in the graph as an edge.
        by_name = {(n.get("name"), n["path"]): n["id"] for n in nodes if n["kind"] != "file"}
        slug = by_name[("slug", "pkg/util.py")]
        normalize = by_name[("normalize", "pkg/util.py")]
        self.assertTrue(any(e["kind"] == "call" and e["source"] == slug and e["target"] == normalize
                            for e in edges), "no call edge slug -> normalize")

        REPORT["graph"] = {
            "counts": counts,
            "status": {k: status[k] for k in ("files", "symbols", "edges", "resolved", "by_confidence")},
            "store_rows": raw,
            "node_kinds": dict(sorted(collections.Counter(n["kind"] for n in nodes).items())),
            "edge_kinds": dict(sorted(collections.Counter(e["kind"] for e in edges).items())),
            "unresolved_edges": sum(1 for e in edges if e["target"] is None),
            "sample_node": next(n for n in nodes if n.get("name") == "add"),
            "sample_edge": next(e for e in edges if e["source"] == slug and e["target"] == normalize),
        }

    def test_errors_come_back_as_data(self):
        bad = self.call({"op": "no-such-op"})
        self.assertFalse(bad["ok"])
        self.assertIn("unknown op", bad["error"])
        missing = self.call({"op": "callers"})
        self.assertFalse(missing["ok"])
        self.assertIsNone(self.lib.praukron_graph_open(b"not json") or None)
        self.assertTrue(self.lib.praukron_graph_last_error())



TSALIAS = os.path.join(HERE, "fixture", "tsalias")

# Callers in the tsalias fixture, as (caller name, path). Every one but
# checkRelative imports the function through a path alias.
ALIAS_CALLERS = {
    "checkUser": {("renderPage", "web/src/app/page.ts"), ("openPanel", "web/admin/panel.ts"),
                  ("checkRelative", "web/src/app/relative.ts")},
    "libVersion": {("renderPage", "web/src/app/page.ts")},
    "buildToc": {("Home", "docs/pages/home.tsx")},
    "formatMoney": {("cartTotal", "legacy/src/views/cart.js")},
}

CONFIG_FILES = ("web/tsconfig.json", "web/admin/tsconfig.json", "docs/tsconfig.json", "legacy/jsconfig.json")


class AliasGraph:
    """One copy of the tsalias fixture, indexed into its own store."""

    def __init__(self, lib, prepare=None):
        self.lib = lib
        self.tmp = tempfile.mkdtemp(prefix="praukron-graph-alias-")
        self.root = os.path.join(self.tmp, "tsalias")
        shutil.copytree(TSALIAS, self.root)
        if prepare:
            prepare(self.root)
        self.db = os.path.join(self.tmp, "store", "graph.db")
        self.handle = lib.praukron_graph_open(json.dumps({"db": self.db}).encode())
        if not self.handle:
            raise AssertionError("open failed: %r" % lib.praukron_graph_last_error())
        self.indexed = self.result({"op": "index", "roots": [self.root], "full": True})

    def close(self):
        self.lib.praukron_graph_close(self.handle)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def result(self, request):
        response = take(self.lib, self.lib.praukron_graph_call(self.handle, json.dumps(request).encode()))
        if not response.get("ok"):
            raise AssertionError(response)
        return response["result"]

    def callers(self, symbol):
        tree = self.result({"op": "callers", "symbol": symbol, "depth": 1})
        prefix = os.path.realpath(self.root) + os.sep
        found = set()
        for root in tree["roots"]:
            for child in root.get("children", []):
                path = os.path.realpath(child["file"]) if os.path.isabs(child["file"]) else child["file"]
                found.add((child["name"], path[len(prefix):] if path.startswith(prefix) else path))
        return found

    def imports(self):
        graph = self.result({"op": "graph"})
        return graph, [e for e in graph["edges"] if e["kind"] == "import"]


class PathAliasTest(unittest.TestCase):
    """Imports through tsconfig.json and jsconfig.json path aliases resolve."""

    @classmethod
    def setUpClass(cls):
        path = os.environ.get("PRAUKRON_GRAPH_LIB")
        if not path:
            raise unittest.SkipTest("PRAUKRON_GRAPH_LIB is not set")
        cls.graph = AliasGraph(load(path))

    @classmethod
    def tearDownClass(cls):
        cls.graph.close()

    def test_a_call_through_an_alias_finds_its_caller(self):
        found = {}
        for symbol, expected in sorted(ALIAS_CALLERS.items()):
            callers = self.graph.callers(symbol)
            found[symbol] = sorted("%s %s" % c for c in callers)
            self.assertEqual(callers, expected, symbol)
        REPORT["alias_callers"] = found

    def test_each_configuration_applies_under_its_own_directory(self):
        # web/tsconfig.json (baseUrl and paths), web/admin/tsconfig.json (extends
        # it), docs/tsconfig.json (comments and trailing commas, paths without
        # baseUrl) and legacy/jsconfig.json each resolve their own imports.
        _, imports = self.graph.imports()
        files = {n["id"]: n["path"] for n in self.graph.result({"op": "graph"})["nodes"] if n["kind"] == "file"}
        got = {(e["path"], e["name"]): files.get(e["target"]) for e in imports}
        self.assertEqual(got, {
            ("web/src/app/page.ts", "@/lib/auth"): "web/src/lib/auth.ts",
            ("web/src/app/page.ts", "@/lib"): "web/src/lib/index.ts",
            ("web/src/app/relative.ts", "../lib/auth"): "web/src/lib/auth.ts",
            ("web/admin/panel.ts", "@/lib/auth"): "web/src/lib/auth.ts",
            ("docs/pages/home.tsx", "~/toc"): "docs/lib/toc.ts",
            ("legacy/src/views/cart.js", "#/money"): "legacy/src/util/money.js",
        })
        self.assertEqual(self.graph.indexed["path_alias_imports"], 5)

    def test_an_alias_call_gets_the_edge_of_a_relative_call(self):
        graph = self.graph.result({"op": "graph"})
        by_name = {(n.get("name"), n["path"]): n["id"] for n in graph["nodes"] if n["kind"] != "file"}
        target = by_name[("checkUser", "web/src/lib/auth.ts")]

        def call_from(name, path):
            source = by_name[(name, path)]
            edges = [e for e in graph["edges"] if e["kind"] == "call" and e["source"] == source
                     and e["name"] == "checkUser"]
            self.assertEqual(len(edges), 1, edges)
            return edges[0]

        relative = call_from("checkRelative", "web/src/app/relative.ts")
        for name, path in (("renderPage", "web/src/app/page.ts"), ("openPanel", "web/admin/panel.ts")):
            edge = call_from(name, path)
            self.assertEqual(edge["target"], target, edge)
            self.assertEqual(edge["confidence"], relative["confidence"], edge)
        REPORT["alias_call_confidence"] = relative["confidence"]

    def test_a_refresh_keeps_and_extends_the_resolution(self):
        # A copy of its own: the edit below would change what the other tests see.
        graph = AliasGraph(self.graph.lib)
        self.addCleanup(graph.close)
        page = os.path.join(graph.root, "web", "src", "app", "page.ts")
        with open(page, "a") as f:
            f.write('\nimport { buildMenu } from "@/lib/menu";\n'
                    'export function renderMenu(): string {\n  return buildMenu();\n}\n')
        with open(os.path.join(graph.root, "web", "src", "lib", "menu.ts"), "w") as f:
            f.write('export function buildMenu(): string {\n  return "menu";\n}\n')
        name = graph.result({"op": "repos"})[0]["name"]
        refreshed = graph.result({"op": "refresh", "root": graph.root, "name": name})
        self.assertIn("path_alias_imports", refreshed)
        self.assertEqual(graph.callers("buildMenu"), {("renderMenu", "web/src/app/page.ts")})
        for symbol, expected in sorted(ALIAS_CALLERS.items()):
            self.assertEqual(graph.callers(symbol), expected, symbol)
        # Nothing changed: a second refresh rewrites nothing.
        again = graph.result({"op": "refresh", "root": graph.root, "name": name})
        self.assertEqual(again["path_alias_imports"], 0)

    def test_index_and_refresh_count_after_the_alias_step(self):
        # The counts an index or refresh reports are those of the store after
        # the alias step: the ones status and the whole graph report.
        graph = AliasGraph(self.graph.lib)
        self.addCleanup(graph.close)

        def stored():
            status = graph.result({"op": "status"})
            counts = graph.result({"op": "graph"})["counts"]
            self.assertEqual((counts["symbols"], counts["non_import_edges"], counts["resolved_non_import_edges"]),
                             (status["symbols"], status["edges"], status["resolved"]))
            return status

        def check(result, step):
            status = stored()
            reported = (result["symbols"], result["edges"], result["resolved_edges"])
            self.assertEqual(reported, (status["symbols"], status["edges"], status["resolved"]), step)
            for repo in result["changed_repos"]:
                self.assertEqual(repo["resolve"]["resolved"], status["resolved"], step)
            return reported

        indexed = check(graph.indexed, "index")
        panel = os.path.join(graph.root, "web", "admin", "panel.ts")
        with open(panel, "a") as f:
            f.write('\nexport function openAgain(): boolean {\n  return checkUser("again");\n}\n')
        repo = graph.result({"op": "repos"})[0]
        refreshed = graph.result({"op": "refresh", "root": repo["root"], "name": repo["name"]})
        self.assertGreater(refreshed["path_alias_imports"], 0)
        after = check(refreshed, "refresh")
        self.assertEqual(after[2], indexed[2] + 1)
        REPORT["alias_counts"] = {"index": indexed, "refresh": after}


class NoAliasConfigurationTest(unittest.TestCase):
    """Without a usable tsconfig.json or jsconfig.json nothing is rewritten."""

    @classmethod
    def setUpClass(cls):
        path = os.environ.get("PRAUKRON_GRAPH_LIB")
        if not path:
            raise unittest.SkipTest("PRAUKRON_GRAPH_LIB is not set")
        cls.lib = load(path)

    def check_unchanged(self, prepare):
        graph = AliasGraph(self.lib, prepare)
        try:
            self.assertEqual(graph.indexed["path_alias_imports"], 0)
            self.assertEqual(graph.callers("checkUser"), {("checkRelative", "web/src/app/relative.ts")})
            for symbol in ("libVersion", "buildToc", "formatMoney"):
                self.assertEqual(graph.callers(symbol), set(), symbol)
            whole, imports = graph.imports()
            # Every import keeps the specifier it was written with, and only the
            # relative one is resolved, as the engine alone resolves them.
            self.assertEqual(sorted((e["path"], e["name"], e["target"] is not None) for e in imports), [
                ("docs/pages/home.tsx", "~/toc", False),
                ("legacy/src/views/cart.js", "#/money", False),
                ("web/admin/panel.ts", "@/lib/auth", False),
                ("web/src/app/page.ts", "@/lib", False),
                ("web/src/app/page.ts", "@/lib/auth", False),
                ("web/src/app/relative.ts", "../lib/auth", True),
            ])
            con = sqlite3.connect(graph.db)
            try:
                extras = [x for (x,) in con.execute("SELECT extra FROM edges WHERE kind = 'import'")]
            finally:
                con.close()
            self.assertFalse(any(x and "specifier" in x for x in extras), extras)
            return whole["counts"]
        finally:
            graph.close()

    def test_a_project_without_configuration_is_indexed_as_before(self):
        def remove(root):
            for name in CONFIG_FILES:
                os.remove(os.path.join(root, name))
        REPORT["no_alias_counts"] = self.check_unchanged(remove)

    def test_an_unreadable_configuration_is_indexed_as_before(self):
        def spoil(root):
            # Not JSON at all, a directory where a file belongs, and an array.
            with open(os.path.join(root, "web", "tsconfig.json"), "w") as f:
                f.write("{ this is not json")
            os.remove(os.path.join(root, "web", "admin", "tsconfig.json"))
            os.remove(os.path.join(root, "docs", "tsconfig.json"))
            os.mkdir(os.path.join(root, "docs", "tsconfig.json"))
            with open(os.path.join(root, "legacy", "jsconfig.json"), "w") as f:
                f.write("[1, 2]")
        self.check_unchanged(spoil)
# The outline of each fixture file, written by hand from its source:
# (kind, qualified name, start line, end line), in source order.
EXPECTED_OUTLINES = {
    "billing.ts": ("typescript", [
        ("interface", "Invoice", 1, 4),
        ("method", "Invoice.total", 3, 3),
        ("type", "Currency", 6, 6),
        ("enum", "Status", 8, 11),
        ("class", "Ledger", 13, 21),
        ("method", "Ledger.post", 14, 16),
        ("method", "Ledger.void", 18, 20),
        ("function", "helper", 23, 25),
        ("function", "fetchAll", 27, 32),
        ("function", "fetchAll.inner", 28, 30),
        ("module", "Tools", 34, 38),
        ("function", "Tools.slug", 35, 37),
    ]),
    "panel.tsx": ("tsx", [
        ("type", "Props", 3, 3),
        ("function", "Panel", 5, 7),
        ("function", "Badge", 9, 11),
        ("class", "Board", 13, 17),
        ("method", "Board.render", 14, 16),
    ]),
    "cart.js": ("javascript", [
        ("const", "TAX_RATE", 1, 1),
        ("class", "Cart", 3, 11),
        ("method", "Cart.constructor", 4, 6),
        ("method", "Cart.total", 8, 10),
        ("function", "ids", 13, 15),
        ("function", "render", 17, 19),
    ]),
    "ledger.rs": ("rust", [
        ("struct", "Ledger", 3, 5),
        ("enum", "Entry", 7, 10),
        ("trait", "Account", 12, 20),
        ("method", "Account.balance", 15, 15),
        ("method", "Account.describe", 17, 19),
        ("method", "Ledger.new", 23, 25),
        ("method", "Ledger.post", 27, 32),
        ("type", "Ledger.Unit", 36, 36),
        ("method", "Ledger.balance", 38, 40),
        ("method", "Ledger.fmt", 44, 46),
        ("type", "Amount", 49, 49),
        ("module", "audit", 51, 68),
        ("struct", "audit::Check", 52, 54),
        ("method", "audit::Check.pass", 57, 59),
        ("function", "audit::run", 62, 67),
        ("function", "audit::run::inner", 63, 65),
        ("macro", "twice", 70, 74),
        ("const", "LIMIT", 76, 76),
    ]),
    "store.go": ("go", [
        ("interface", "Reader", 5, 7),
        ("method", "Reader.Read", 6, 6),
        ("struct", "Store", 9, 11),
        ("struct", "Set", 13, 15),
        ("type", "Key", 17, 17),
        ("function", "New", 19, 21),
        ("method", "Store.Read", 23, 29),
        ("method", "Store.Len", 31, 33),
        ("method", "Set.Add", 35, 37),
        ("const", "Limit", 39, 39),
        ("var", "Default", 41, 41),
    ]),
    # A `#define` ends on the next line: the grammar's node holds its newline.
    # A typedef is no scope, so the struct it declares keeps its own name.
    "ledger.h": ("c", [
        ("const", "LEDGER_LIMIT", 4, 5),
        ("macro", "LEDGER_MAX", 5, 6),
        ("struct", "entry", 7, 10),
        ("type", "ledger_t", 12, 15),
        ("struct", "ledger", 12, 15),
        ("type", "status_t", 17, 17),
        ("struct", "value", 19, 22),
    ]),
    "ledger.c": ("c", [
        ("function", "clamp", 3, 5),
        ("function", "ledger_balance", 7, 9),
        ("function", "ledger_memos", 11, 14),
        ("function", "ledger_post", 16, 22),
        ("struct", "ledger_post::row", 17, 19),
    ]),
    # Overloads and a declaration with its definition outside the class keep
    # one name each; the capture merges them.
    "ledger.cpp": ("cpp", [
        ("module", "billing", 3, 45),
        ("struct", "billing::Entry", 5, 8),
        ("class", "billing::Ledger", 10, 23),
        ("method", "billing::Ledger.post", 12, 14),
        ("method", "billing::Ledger.post", 15, 15),
        ("method", "billing::Ledger.balance", 16, 16),
        ("method", "billing::Ledger.reset", 17, 17),
        ("method", "billing::Ledger.~Ledger", 18, 18),
        ("method", "billing::Ledger.operator==", 19, 19),
        ("method", "billing::Ledger.post", 25, 27),
        ("method", "billing::Ledger.balance", 29, 31),
        ("enum", "billing::Status", 33, 33),
        ("type", "billing::Amount", 35, 35),
        ("module", "billing::audit", 37, 43),
        ("function", "billing::audit::check", 39, 41),
        ("method", "billing::Ledger.reset", 47, 49),
        ("method", "billing::Ledger.operator==", 51, 53),
        ("class", "Box", 56, 63),
        ("method", "Box.get", 58, 58),
        ("method", "Box.put", 59, 59),
        ("method", "Box.put", 66, 68),
        ("module", "detail", 70, 72),
        ("function", "detail::twice", 74, 76),
        ("function", "main", 78, 82),
    ]),
}


def outline(lib, path, source):
    return take(lib, lib.praukron_graph_outline(json.dumps({"path": path}).encode(), source, len(source)))


class OutlineTest(unittest.TestCase):
    """The outline of one file, with no store and no index."""

    @classmethod
    def setUpClass(cls):
        path = os.environ.get("PRAUKRON_GRAPH_LIB")
        if not path:
            raise unittest.SkipTest("PRAUKRON_GRAPH_LIB is not set")
        cls.lib = load(path)

    def read(self, name):
        with open(os.path.join(OUTLINE_FIXTURE, name), "rb") as handle:
            return handle.read()

    def test_each_language_matches_its_hand_written_outline(self):
        for name, (lang, expected) in EXPECTED_OUTLINES.items():
            with self.subTest(file=name):
                response = outline(self.lib, "src/" + name, self.read(name))
                self.assertTrue(response.get("ok"), response)
                result = response["result"]
                REPORT.setdefault("outline", {})[name] = result
                self.assertEqual((result["path"], result["lang"]), ("src/" + name, lang))
                self.assertFalse(result["has_errors"])
                self.assertFalse(result["limited"])
                got = [(s["kind"], s["qname"], s["start_line"], s["end_line"]) for s in result["symbols"]]
                self.assertEqual(got, expected)
                for symbol in result["symbols"]:
                    self.assertEqual(symbol["qname"].rsplit(".", 1)[-1].rsplit("::", 1)[-1], symbol["name"])

    def test_the_parent_is_the_enclosing_definition(self):
        result = outline(self.lib, "billing.ts", self.read("billing.ts"))["result"]
        symbols = result["symbols"]
        by_name = {s["qname"]: s for s in symbols}
        self.assertEqual(symbols[by_name["Ledger.post"]["parent"]]["qname"], "Ledger")
        self.assertEqual(symbols[by_name["fetchAll.inner"]["parent"]]["qname"], "fetchAll")
        self.assertIsNone(by_name["helper"]["parent"])

    def test_the_parent_of_a_rust_or_go_definition(self):
        symbols = outline(self.lib, "ledger.rs", self.read("ledger.rs"))["result"]["symbols"]
        by_name = {s["qname"]: s for s in symbols}
        self.assertEqual(symbols[by_name["Account.balance"]["parent"]]["qname"], "Account")
        self.assertEqual(symbols[by_name["audit::Check.pass"]["parent"]]["qname"], "audit")
        self.assertEqual(symbols[by_name["audit::run::inner"]["parent"]]["qname"], "audit::run")
        # An `impl` block is no definition: its methods sit at the top.
        self.assertIsNone(by_name["Ledger.post"]["parent"])
        self.assertIsNone(by_name["Ledger.fmt"]["parent"])
        symbols = outline(self.lib, "store.go", self.read("store.go"))["result"]["symbols"]
        by_name = {s["qname"]: s for s in symbols}
        self.assertEqual(symbols[by_name["Reader.Read"]["parent"]]["qname"], "Reader")
        self.assertIsNone(by_name["Store.Read"]["parent"])

    def test_the_parent_of_a_c_or_cpp_definition(self):
        symbols = outline(self.lib, "ledger.cpp", self.read("ledger.cpp"))["result"]["symbols"]
        at = {(s["qname"], s["start_line"]): s for s in symbols}
        self.assertEqual(symbols[at[("billing::Ledger.post", 12)]["parent"]]["qname"], "billing::Ledger")
        self.assertEqual(symbols[at[("billing::Ledger.post", 15)]["parent"]]["qname"], "billing::Ledger")
        # Defined outside its class: the parent is the namespace it sits in, or none.
        self.assertEqual(symbols[at[("billing::Ledger.post", 25)]["parent"]]["qname"], "billing")
        self.assertIsNone(at[("billing::Ledger.reset", 47)]["parent"])
        self.assertIsNone(at[("Box.put", 66)]["parent"])
        self.assertEqual(symbols[at[("billing::audit::check", 39)]["parent"]]["qname"], "billing::audit")
        symbols = outline(self.lib, "ledger.h", self.read("ledger.h"))["result"]["symbols"]
        by_name = {(s["kind"], s["qname"]): s for s in symbols}
        self.assertEqual(symbols[by_name[("struct", "ledger")]["parent"]]["qname"], "ledger_t")
        symbols = outline(self.lib, "ledger.c", self.read("ledger.c"))["result"]["symbols"]
        by_name = {s["qname"]: s for s in symbols}
        self.assertEqual(symbols[by_name["ledger_post::row"]["parent"]]["qname"], "ledger_post")

    def test_the_extension_names_the_language(self):
        source = b"export function f() {\n  return 1;\n}\n"
        for path, lang in (("a.mts", "typescript"), ("a.cts", "typescript"), ("a.jsx", "javascript"),
                           ("a.mjs", "javascript"), ("a.cjs", "javascript")):
            with self.subTest(path=path):
                result = outline(self.lib, path, source)["result"]
                self.assertEqual(result["lang"], lang)
                self.assertEqual([(s["kind"], s["qname"], s["start_line"], s["end_line"])
                                  for s in result["symbols"]], [("function", "f", 1, 3)])
        # C and C++: a `.h` file is read as C, as the engine reads it.
        source = b"int f(void) {\n  return 1;\n}\n"
        for path, lang in (("a.c", "c"), ("a.h", "c"), ("a.cc", "cpp"), ("a.cpp", "cpp"), ("a.cxx", "cpp"),
                           ("a.hpp", "cpp"), ("a.hh", "cpp"), ("a.hxx", "cpp")):
            with self.subTest(path=path):
                result = outline(self.lib, path, source)["result"]
                self.assertEqual(result["lang"], lang)
                self.assertFalse(result["has_errors"])
                self.assertEqual([(s["kind"], s["qname"], s["start_line"], s["end_line"])
                                  for s in result["symbols"]], [("function", "f", 1, 3)])

    def test_a_syntax_error_is_reported(self):
        for name in ("broken.ts", "broken.rs"):
            with self.subTest(file=name):
                result = outline(self.lib, name, self.read(name))
                self.assertTrue(result["ok"], result)
                self.assertTrue(result["result"]["has_errors"])
        result = outline(self.lib, "broken.go", b"package x\n\nfunc (s *S) {\n")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["has_errors"])
        result = outline(self.lib, "broken.c", self.read("broken.c"))
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["has_errors"])
        result = outline(self.lib, "broken.cpp", b"class A {\n  void f(;\n};\n")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["has_errors"])
        # A C++ class in a `.h` file is read as C, where it is a syntax error.
        result = outline(self.lib, "box.h", b"class Box {\n public:\n  int get() const;\n};\n")
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["has_errors"])

    def test_another_language_is_refused(self):
        for path in ("Main.java", "app.py", "lib.c.bak", "README"):
            with self.subTest(path=path):
                response = outline(self.lib, path, b"int main(void) { return 0; }\n")
                self.assertFalse(response["ok"])
                self.assertIn("only TypeScript, TSX, JavaScript, Rust, Go, C and C++", response["error"])

    def test_empty_text_and_a_malformed_request(self):
        empty = outline(self.lib, "a.ts", b"")
        self.assertTrue(empty["ok"], empty)
        self.assertEqual(empty["result"]["symbols"], [])
        bad = take(self.lib, self.lib.praukron_graph_outline(b"not json", b"", 0))
        self.assertFalse(bad["ok"])
        missing = take(self.lib, self.lib.praukron_graph_outline(b"{}", b"", 0))
        self.assertEqual(missing, {"ok": False, "error": "missing `path`"})


def call_edge_report(graph):
    """The share of call edges the engine resolved to a symbol, and every one it did not."""
    nodes = {n["id"]: n for n in graph["nodes"]}
    calls = [e for e in graph["edges"] if e["kind"] == "call"]
    resolved = [e for e in calls if e["target"] and e["target"].startswith("s:")]

    def caller(edge):
        node = nodes.get(edge["source"], {})
        return node.get("qname") or node.get("path")

    unresolved = sorted(
        ("%s:%d" % (e["path"], e["line"]), caller(e),
         (e["qualifier"] + "." if e["qualifier"] else "") + e["name"])
        for e in calls if e not in resolved)
    return {
        "call_edges": len(calls),
        "resolved": len(resolved),
        "share_resolved": round(len(resolved) / len(calls), 4) if calls else None,
        "unresolved": [{"at": at, "caller": who, "call": what} for at, who, what in unresolved],
        "resolved_edges": sorted("%s:%d %s -> %s" % (e["path"], e["line"], caller(e),
                                                    nodes[e["target"]]["path"] + "#" + nodes[e["target"]]["qname"])
                                 for e in resolved),
        "by_confidence": dict(sorted(collections.Counter(e["confidence"] for e in resolved).items())),
    }


class RustWorkspaceTest(unittest.TestCase):
    """A synthetic Rust workspace of three crates, with modules, traits, impl
    blocks and generics, indexed and exported; the share of its call edges the
    engine resolved is measured and reported, never asserted."""

    @classmethod
    def setUpClass(cls):
        path = os.environ.get("PRAUKRON_GRAPH_LIB")
        if not path:
            raise unittest.SkipTest("PRAUKRON_GRAPH_LIB is not set")
        cls.lib = load(path)
        cls.tmp = tempfile.mkdtemp(prefix="praukron-graph-rust-")
        cls.root = os.path.join(cls.tmp, "rustws")
        shutil.copytree(RUST_WORKSPACE, cls.root)
        cls.handle = cls.lib.praukron_graph_open(
            json.dumps({"db": os.path.join(cls.tmp, "store", "graph.db")}).encode())
        if not cls.handle:
            raise AssertionError("open failed: %r" % cls.lib.praukron_graph_last_error())
        cls.indexed = take(cls.lib, cls.lib.praukron_graph_call(
            cls.handle, json.dumps({"op": "index", "roots": [cls.root], "full": True}).encode()))

    @classmethod
    def tearDownClass(cls):
        cls.lib.praukron_graph_close(cls.handle)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_the_share_of_resolved_call_edges_is_reported(self):
        self.assertTrue(self.indexed.get("ok"), self.indexed)
        self.assertEqual(self.indexed["result"]["files"], 7)
        self.assertEqual(self.indexed["result"]["parse_errors"], 0)
        response = take(self.lib, self.lib.praukron_graph_call(self.handle, json.dumps({"op": "graph"}).encode()))
        self.assertTrue(response.get("ok"), response)
        report = call_edge_report(response["result"])
        REPORT["rust_workspace"] = report
        sys.stdout.write("\nRust workspace: %d of %d call edges resolved (%s)\n" % (
            report["resolved"], report["call_edges"], report["share_resolved"]))
        for edge in report["unresolved"]:
            sys.stdout.write("  unresolved %(at)s in %(caller)s: %(call)s\n" % edge)
        self.assertGreater(report["call_edges"], 0)
        self.assertEqual(report["resolved"] + len(report["unresolved"]), report["call_edges"])


def main():
    program = unittest.main(exit=False, verbosity=2)
    out = os.environ.get("PRAUKRON_GRAPH_REPORT")
    if out:
        REPORT["tests"] = {"run": program.result.testsRun,
                           "failures": len(program.result.failures),
                           "errors": len(program.result.errors),
                           "skipped": len(program.result.skipped)}
        with open(out, "w") as f:
            json.dump(REPORT, f, indent=1, sort_keys=True)
    sys.exit(0 if program.result.wasSuccessful() and not program.result.skipped else 1)


if __name__ == "__main__":
    main()
