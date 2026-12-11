"""Changed TypeScript, TSX and JavaScript symbols captured at close (T-GRAPH-SYMBOLS-TS-01).

The graph library is simulated here: its outline answers each text with an
outline written by hand, so the capture's rules are tested without a native
build. `tests/test_engine_library.py` runs the same change against the real
library. Every test builds its own temporary Git repository from synthetic
sources.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import engine, scope, symbols  # noqa: E402
from test_scope_capture import GIT, ScopeCase  # noqa: E402

BILLING = """\
export enum Status {
  Open,
}

export class Ledger {
  post(amount: number): number {
    return amount;
  }

  void(): void {
    return;
  }
}

export function helper(value: number): number {
  return value * 2;
}
"""

# Status gains a member, post's body changes, helper goes and fresh arrives;
# void stays as it was.
BILLING_AFTER = """\
export enum Status {
  Open,
  Paid,
}

export class Ledger {
  post(amount: number): number {
    return amount + 1;
  }

  void(): void {
    return;
  }
}

export function fresh(): string {
  return "new";
}
"""

PANEL = """\
export function Panel(props: { title: string }) {
  return <div>{props.title}</div>;
}
"""

PANEL_AFTER = """\
export function Panel(props: { title: string }) {
  return <section>{props.title}</section>;
}

export const Badge = () => <span />;
"""

CART = """\
class Cart {
  total() {
    return 0;
  }
}
"""

CART_AFTER = """\
class Cart {
  total() {
    return 1;
  }
}

module.exports = { Cart };
"""

LEDGER_PY = "def post(amount):\n    return amount\n"
LEDGER_PY_AFTER = "def post(amount):\n    return amount + 1\n"

# The outline of each text above, written by hand: (kind, qualified name, start, end).
OUTLINES = {
    BILLING: [("enum", "Status", 1, 3), ("class", "Ledger", 5, 13), ("method", "Ledger.post", 6, 8),
              ("method", "Ledger.void", 10, 12), ("function", "helper", 15, 17)],
    BILLING_AFTER: [("enum", "Status", 1, 4), ("class", "Ledger", 6, 14), ("method", "Ledger.post", 7, 9),
                    ("method", "Ledger.void", 11, 13), ("function", "fresh", 16, 18)],
    PANEL: [("function", "Panel", 1, 3)],
    PANEL_AFTER: [("function", "Panel", 1, 3), ("function", "Badge", 5, 5)],
    CART: [("class", "Cart", 1, 5), ("method", "Cart.total", 2, 4)],
    CART_AFTER: [("class", "Cart", 1, 5), ("method", "Cart.total", 2, 4)],
}

# What the capture records for the change above, with or without a library:
# path#name -> (kind, relation, line range).
EXPECTED_WITH_LIBRARY = {
    "web/billing.ts#Status": ("type", "modifies", "1-4"),
    "web/billing.ts#Ledger": ("class", "modifies", "6-14"),
    "web/billing.ts#Ledger.post": ("method", "modifies", "7-9"),
    "web/billing.ts#fresh": ("function", "creates", "16-18"),
    "web/billing.ts#helper": ("function", "deletes", "15-17"),
    "web/panel.tsx#Panel": ("function", "modifies", "1-3"),
    "web/panel.tsx#Badge": ("function", "creates", "5-5"),
    "web/cart.js#Cart": ("class", "modifies", "1-5"),
    "web/cart.js#Cart.total": ("method", "modifies", "2-4"),
    "src/ledger.py#post": ("function", "modifies", "1-2"),
}
EXPECTED_WITHOUT_LIBRARY = {"src/ledger.py#post": ("function", "modifies", "1-2")}
CHANGE = {"web/billing.ts": (BILLING, BILLING_AFTER), "web/panel.tsx": (PANEL, PANEL_AFTER),
          "web/cart.js": (CART, CART_AFTER), "src/ledger.py": (LEDGER_PY, LEDGER_PY_AFTER)}


def outline_of(entries, has_errors=False, limited=False, path="x.ts"):
    return {"path": path, "lang": "typescript", "lines": 1, "has_errors": has_errors, "limited": limited,
            "symbols": [{"kind": k, "name": q.rsplit(".", 1)[-1], "qname": q, "start_line": s, "end_line": e,
                         "parent": None} for k, q, s, e in entries]}


class FakeLibrary:
    """The graph library's C functions in Python, its outline answering from a table.

    `answers` maps a text to an outline result, or to an error string. With
    `outline=False` the library is one built before the outline was added.
    """

    def __init__(self, answers: dict | None = None, outline: bool = True, abi: int = 1) -> None:
        self.keep: list = []
        self.asked: list[str] = []
        answers = {} if answers is None else answers

        def text(value: object) -> int:
            buffer = ctypes.create_string_buffer(json.dumps(value).encode("utf-8"))
            self.keep.append(buffer)
            return ctypes.addressof(buffer)

        def praukron_graph_info():
            return text({"library": "praukron_graph", "version": "0.1.0", "abi": abi,
                         "engine": "crowbett/codegraph", "engine_commit": "0" * 40, "schema_version": 9})

        def praukron_graph_open(config):
            raise AssertionError("the capture opened a store")

        def praukron_graph_last_error():
            return b""

        def praukron_graph_call(handle, request):
            raise AssertionError("the capture called a store operation")

        def praukron_graph_free(pointer):
            return None

        def praukron_graph_close(handle):
            return None

        def praukron_graph_outline(request, source, length):
            path = json.loads(request.decode("utf-8"))["path"]
            self.asked.append(path)
            source = bytes(source[:length]).decode("utf-8")
            answer = answers.get(source)
            if answer is None:
                answer = outline_of(OUTLINES[source], path=path) if source in OUTLINES else "no answer"
            if isinstance(answer, str):
                return text({"ok": False, "error": answer})
            return text({"ok": True, "result": answer})

        for function in (praukron_graph_info, praukron_graph_open, praukron_graph_last_error,
                         praukron_graph_call, praukron_graph_free, praukron_graph_close):
            setattr(self, function.__name__, function)
        if outline:
            self.praukron_graph_outline = praukron_graph_outline


class OutlineCase(ScopeCase):
    # The real-library tests keep the library the environment names.
    keep_library = False

    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        if not self.keep_library:
            os.environ.pop(engine.ENV_VAR, None)
        self.loaded: list[str] = []

    def with_library(self, fake: FakeLibrary) -> None:
        """A library file in the repository's default place, loaded as `fake`."""
        tag = engine.platform_tag()
        if tag is None:
            self.skipTest("no default library place on this platform")
        path = engine.default_path(self.root, tag)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not a real library")
        patch = mock.patch.object(engine, "_cdll", lambda named: (self.loaded.append(named), fake)[1])
        patch.start()
        self.addCleanup(patch.stop)

    def no_loading(self) -> None:
        patch = mock.patch.object(engine, "_cdll", side_effect=AssertionError("a library was loaded"))
        patch.start()
        self.addCleanup(patch.stop)

    def change(self, files: dict[str, tuple[str, str]]) -> tuple[str, str]:
        base = self.repository({name: before for name, (before, _) in files.items()} | {"README.md": "r\n"})
        self.claim()
        for name, (_, after) in files.items():
            self.write(name, after)
        return base, self.commit("work")

    def recorded(self) -> dict[str, tuple[str, str, str]]:
        return {f"{r.path}#{r.symbol}": (r.kind, r.relation, r.lines)
                for r in self.project().references if r.task == "T-TWO" and r.symbol is not None}

    def references_of(self) -> dict:
        return {f"{r.path}#{r.symbol}": r for r in self.project().references
                if r.task == "T-TWO" and r.symbol is not None}

    def unresolved(self, result: dict) -> dict[str, str]:
        return {e["path"]: e["reason"] for e in result["capture"].get("symbolsUnresolved", [])}


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithLibrary(OutlineCase):
    """AC-T-GRAPH-SYMBOLS-TS-01-02, with the outline simulated."""

    def test_changed_symbols_of_each_language_are_recorded(self):
        fake = FakeLibrary()
        self.with_library(fake)
        base, head = self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), EXPECTED_WITH_LIBRARY)
        self.assertEqual(self.unresolved(result), {})
        self.assertEqual(result["capture"]["symbols"], len(EXPECTED_WITH_LIBRARY))
        references = self.references_of()
        for key, reference in references.items():
            with self.subTest(symbol=key):
                self.assertEqual(reference.revision, base if reference.relation == "deletes" else head)
                self.assertEqual((reference.scope, reference.provenance, reference.verification),
                                 ("observed", "static_analysis", "verified"))
                source = "Python ast" if key.startswith("src/") else "graph library outline"
                self.assertTrue(reference.evidence.endswith(f"({source})"), reference.evidence)
        self.assertEqual(references["web/billing.ts#helper"].lifecycle, "deleted")
        # Each side of each outlined file is read through the library, by its own path.
        self.assertEqual(sorted(set(fake.asked)), ["web/billing.ts", "web/cart.js", "web/panel.tsx"])
        self.assertEqual(len(fake.asked), 6)

    def test_every_recorded_name_is_in_the_outline_of_its_revision(self):
        self.with_library(FakeLibrary())
        self.change(CHANGE)
        self.close()
        for key, reference in self.references_of().items():
            if not key.startswith("web/"):
                continue
            with self.subTest(symbol=key):
                text = self.git("show", f"{reference.revision}:./{reference.path}") + "\n"
                self.assertIn(reference.symbol, [q for _, q, _, _ in OUTLINES[text]])
                self.assertRegex(text, r"\b" + reference.symbol.rsplit(".", 1)[-1] + r"\b")

    def test_namespaces_constants_and_variables_are_not_recorded(self):
        before = "export const A = 1;\n"
        after = "export const A = 2;\nnamespace N {\n  export let v = 1;\n}\n"
        fake = FakeLibrary({before: outline_of([("const", "A", 1, 1)]),
                            after: outline_of([("const", "A", 1, 1), ("module", "N", 2, 4), ("var", "N.v", 3, 3)])})
        self.with_library(fake)
        self.change({"web/values.ts": (before, after)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {})

    def test_an_overload_and_its_implementation_are_one_symbol(self):
        before = "function f(a: string): string;\nfunction f(a: any) {\n  return a;\n}\n"
        after = "function f(a: string): string;\nfunction f(a: any) {\n  return a + 1;\n}\n"
        entries = [("function", "f", 1, 1), ("function", "f", 2, 4)]
        self.with_library(FakeLibrary({before: outline_of(entries), after: outline_of(entries)}))
        self.change({"web/over.ts": (before, after)})
        self.close()
        self.assertEqual(self.recorded(), {"web/over.ts#f": ("function", "modifies", "1-4")})

    def test_the_file_limit_counts_outlined_files(self):
        self.with_library(FakeLibrary())
        self.change({"web/panel.tsx": (PANEL, PANEL_AFTER), "web/cart.js": (CART, CART_AFTER)})
        with mock.patch.object(symbols, "MAX_FILES", 1):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        reason = "more than 1 changed Python, TypeScript, JavaScript, Rust, Go, C and C++ files in one capture"
        self.assertEqual(self.unresolved(result), {"web/panel.tsx": reason, "web/cart.js": reason})

    def test_the_record_cap_applies_to_outlined_symbols(self):
        self.with_library(FakeLibrary())
        self.change({"web/billing.ts": (BILLING, BILLING_AFTER)})
        with mock.patch.object(symbols, "MAX_RECORDS", 4):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("symbol records is reached", self.unresolved(result)["web/billing.ts"])


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithoutLibrary(OutlineCase):
    """AC-T-GRAPH-SYMBOLS-TS-01-03."""

    def test_the_capture_is_python_symbols_and_the_rest_unresolved(self):
        self.no_loading()
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(self.unresolved(result), {p: symbols.NO_EXTRACTOR for p in CHANGE if not p.endswith(".py")})
        self.assertTrue(self.references_of()["src/ledger.py#post"].evidence.endswith("(Python ast)"))
        self.assertEqual(sorted(self.files()), sorted(CHANGE))

    def test_a_library_named_but_missing_is_no_library(self):
        self.no_loading()
        os.environ[engine.ENV_VAR] = str(self.dir / "absent.dylib")
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(set(self.unresolved(result).values()), {symbols.NO_EXTRACTOR})

    def test_no_library_is_looked_for_without_an_outlined_file(self):
        with mock.patch.object(engine, "locate", side_effect=AssertionError("looked for a library")):
            self.change({"src/ledger.py": (LEDGER_PY, LEDGER_PY_AFTER)})
            self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)

    def files(self) -> dict:
        return {r.path: r for r in self.project().references if r.task == "T-TWO" and r.symbol is None}


@unittest.skipIf(GIT is None, "git is not installed")
class TestUnresolved(OutlineCase):
    """AC-T-GRAPH-SYMBOLS-TS-01-04, with the outline simulated."""

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self):
        ok, broken = "export function ok() {\n  return 1;\n}\n", "export function broken(: {\n"
        self.with_library(FakeLibrary({ok: outline_of([("function", "ok", 1, 3)]),
                                       broken: outline_of([("function", "broken", 1, 1)], has_errors=True)}))
        self.change({"web/broken.ts": (ok, broken), "web/cart.js": (CART, CART_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.unresolved(result), {
            "web/broken.ts": "does not parse: the grammar found a syntax error at the head"})
        self.assertEqual(sorted(self.recorded()), ["web/cart.js#Cart", "web/cart.js#Cart.total"])

    def test_a_base_the_grammar_cannot_parse_is_unresolved(self):
        broken = "class {\n"
        self.with_library(FakeLibrary({broken: outline_of([], has_errors=True)}))
        self.change({"web/cart.js": (broken, CART_AFTER)})
        result = self.close()
        self.assertEqual(self.unresolved(result), {
            "web/cart.js": "does not parse: the grammar found a syntax error at the base revision"})

    def test_a_bounded_reading_is_unresolved(self):
        self.with_library(FakeLibrary({PANEL_AFTER: outline_of([("function", "Panel", 1, 3)], limited=True)}))
        self.change({"web/panel.tsx": (PANEL, PANEL_AFTER)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("bounded its reading", self.unresolved(result)["web/panel.tsx"])

    def test_a_failing_outline_is_unresolved_with_its_reason(self):
        self.with_library(FakeLibrary({PANEL_AFTER: "the engine broke"}))
        self.change({"web/panel.tsx": (PANEL, PANEL_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertIn("the engine broke", self.unresolved(result)["web/panel.tsx"])

    def test_a_malformed_outline_is_unresolved(self):
        bad = outline_of([("function", "Panel", 3, 1)])
        self.with_library(FakeLibrary({PANEL_AFTER: bad}))
        self.change({"web/panel.tsx": (PANEL, PANEL_AFTER)})
        result = self.close()
        self.assertIn("malformed outline", self.unresolved(result)["web/panel.tsx"])

    def test_a_language_the_library_does_not_carry_has_no_extractor(self):
        fake = FakeLibrary()
        self.with_library(fake)
        self.change({"src/Main.java": ("class Main {\n  int a() { return 0; }\n}\n", "class Main {\n  int a() { return 1; }\n}\n"),
                     "web/cart.js": (CART, CART_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.unresolved(result), {"src/Main.java": symbols.NO_EXTRACTOR})
        self.assertNotIn("src/Main.java", fake.asked)

    def test_a_library_without_an_outline_leaves_outlined_files_unresolved(self):
        self.with_library(FakeLibrary(outline=False))
        self.change({"web/cart.js": (CART, CART_AFTER), "src/ledger.py": (LEDGER_PY, LEDGER_PY_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertIn("has no outline operation", self.unresolved(result)["web/cart.js"])

    def test_a_library_that_cannot_be_used_leaves_outlined_files_unresolved(self):
        self.with_library(FakeLibrary(abi=99))
        self.change({"web/cart.js": (CART, CART_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        reason = self.unresolved(result)["web/cart.js"]
        self.assertTrue(reason.startswith("the graph library could not be used: "), reason)
        self.assertIn("interface version 99", reason)


class TestOutlineExtractor(unittest.TestCase):
    """The outline's definitions as the capture reads them."""

    def extract(self, result):
        return symbols.outline_extractor(lambda path, source: result, "a.ts")(b"")

    def test_kinds_are_mapped_and_filtered(self):
        found = self.extract(outline_of([("enum", "E", 1, 2), ("interface", "I", 3, 4), ("type", "T", 5, 5),
                                         ("module", "M", 6, 9), ("function", "M.f", 7, 8), ("const", "C", 10, 10),
                                         ("var", "v", 11, 11), ("class", "K", 12, 14), ("method", "K.m", 13, 13)]))
        self.assertEqual({n: (s.kind, s.start, s.end) for n, s in found.items()}, {
            "E": ("type", 1, 2), "I": ("interface", 3, 4), "T": ("type", 5, 5), "M.f": ("function", 7, 8),
            "K": ("class", 12, 14), "K.m": ("method", 13, 13)})

    def test_a_malformed_entry_is_refused(self):
        for entry in ({"kind": "function", "qname": "", "start_line": 1, "end_line": 1},
                      {"kind": "function", "qname": "f", "start_line": 0, "end_line": 1},
                      {"kind": "function", "qname": "f", "start_line": "1", "end_line": 1},
                      {"kind": "function", "qname": "f", "start_line": 2, "end_line": 1}, "f"):
            with self.subTest(entry=entry):
                with self.assertRaisesRegex(symbols.Unresolved, "malformed outline"):
                    self.extract({"symbols": [entry]})
        with self.assertRaisesRegex(symbols.Unresolved, "malformed outline"):
            self.extract({})

    def test_typescript_tsx_and_javascript_suffixes_are_outlined(self):
        for path in ("a.ts", "a.tsx", "a.mts", "a.cts", "a.js", "a.jsx", "a.mjs", "a.cjs", "a.d.ts"):
            self.assertTrue(symbols.is_outlined(path), path)
        for path in ("a.py", "a.java", "a.json", "a.ts.bak"):
            self.assertFalse(symbols.is_outlined(path), path)


if __name__ == "__main__":
    unittest.main()
