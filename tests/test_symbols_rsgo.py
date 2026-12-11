"""Changed Rust and Go symbols captured at close (T-GRAPH-SYMBOLS-RSGO-01).

The graph library is simulated here, as in `test_symbols_ts`: its outline
answers each text with an outline written by hand, so the capture's rules are
tested without a native build. `tests/test_engine_library.py` runs the same
change against the real library. Every test builds its own temporary Git
repository from synthetic sources.
"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import engine, symbols  # noqa: E402
from test_scope_capture import GIT  # noqa: E402
from test_symbols_ts import (CART, CART_AFTER, LEDGER_PY, LEDGER_PY_AFTER, FakeLibrary, OutlineCase,  # noqa: E402
                             outline_of)

LEDGER_RS = """\
pub struct Ledger {
    total: i64,
}

impl Ledger {
    pub fn post(&mut self, amount: i64) {
        self.total += amount;
    }

    pub fn void(&mut self) {
        self.total = 0;
    }
}

impl std::fmt::Display for Ledger {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.total)
    }
}

pub fn helper(value: i64) -> i64 {
    value * 2
}
"""

# post and fmt change their bodies, helper goes; a trait, a module with a
# function and a constant arrive; void and the struct stay as they were.
LEDGER_RS_AFTER = """\
pub struct Ledger {
    total: i64,
}

impl Ledger {
    pub fn post(&mut self, amount: i64) {
        self.total += amount * 100;
    }

    pub fn void(&mut self) {
        self.total = 0;
    }
}

impl std::fmt::Display for Ledger {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{} cents", self.total)
    }
}

pub trait Account {
    fn balance(&self) -> i64;
}

pub mod audit {
    pub fn run() -> bool {
        true
    }
}

pub const LIMIT: i64 = 100;
"""

STORE_GO = """\
package store

type Reader interface {
	Read(key string) string
}

type Store struct {
	items map[string]string
}

func New() *Store {
	return &Store{items: map[string]string{}}
}

func (s *Store) Read(key string) string {
	return s.items[key]
}
"""

# Reader gains Len, Store.Read changes its body, Set and its Add arrive; New
# and the Store struct stay as they were.
STORE_GO_AFTER = """\
package store

type Reader interface {
	Read(key string) string
	Len() int
}

type Store struct {
	items map[string]string
}

func New() *Store {
	return &Store{items: map[string]string{}}
}

func (s *Store) Read(key string) string {
	value := s.items[key]
	return value
}

type Set[T comparable] struct {
	items map[T]bool
}

func (s *Set[T]) Add(item T) {
	s.items[item] = true
}

var Default = New()
"""

# The outline of each text above, written by hand: (kind, qualified name, start, end).
OUTLINES = {
    LEDGER_RS: [("struct", "Ledger", 1, 3), ("method", "Ledger.post", 6, 8), ("method", "Ledger.void", 10, 12),
                ("method", "Ledger.fmt", 16, 18), ("function", "helper", 21, 23)],
    LEDGER_RS_AFTER: [("struct", "Ledger", 1, 3), ("method", "Ledger.post", 6, 8),
                      ("method", "Ledger.void", 10, 12), ("method", "Ledger.fmt", 16, 18),
                      ("trait", "Account", 21, 23), ("method", "Account.balance", 22, 22),
                      ("module", "audit", 25, 29), ("function", "audit::run", 26, 28), ("const", "LIMIT", 31, 31)],
    STORE_GO: [("interface", "Reader", 3, 5), ("method", "Reader.Read", 4, 4), ("struct", "Store", 7, 9),
               ("function", "New", 11, 13), ("method", "Store.Read", 15, 17)],
    STORE_GO_AFTER: [("interface", "Reader", 3, 6), ("method", "Reader.Read", 4, 4), ("method", "Reader.Len", 5, 5),
                     ("struct", "Store", 8, 10), ("function", "New", 12, 14), ("method", "Store.Read", 16, 19),
                     ("struct", "Set", 21, 23), ("method", "Set.Add", 25, 27), ("var", "Default", 29, 29)],
}

# What the capture records for the change below with the library:
# path#name -> (kind, relation, line range).
EXPECTED_WITH_LIBRARY = {
    "src/ledger.rs#Ledger.post": ("method", "modifies", "6-8"),
    "src/ledger.rs#Ledger.fmt": ("method", "modifies", "16-18"),
    "src/ledger.rs#Account": ("interface", "creates", "21-23"),
    "src/ledger.rs#Account.balance": ("method", "creates", "22-22"),
    "src/ledger.rs#audit::run": ("function", "creates", "26-28"),
    "src/ledger.rs#helper": ("function", "deletes", "21-23"),
    "store/store.go#Reader": ("interface", "modifies", "3-6"),
    "store/store.go#Reader.Len": ("method", "creates", "5-5"),
    "store/store.go#Store.Read": ("method", "modifies", "16-19"),
    "store/store.go#Set": ("type", "creates", "21-23"),
    "store/store.go#Set.Add": ("method", "creates", "25-27"),
    "src/ledger.py#post": ("function", "modifies", "1-2"),
}
EXPECTED_WITHOUT_LIBRARY = {"src/ledger.py#post": ("function", "modifies", "1-2")}
CHANGE = {"src/ledger.rs": (LEDGER_RS, LEDGER_RS_AFTER), "store/store.go": (STORE_GO, STORE_GO_AFTER),
          "src/ledger.py": (LEDGER_PY, LEDGER_PY_AFTER)}


def answers() -> dict:
    return {text: outline_of(entries, path="x.rs" if "fn " in text else "x.go") for text, entries in OUTLINES.items()}


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithLibrary(OutlineCase):
    """AC-T-GRAPH-SYMBOLS-RSGO-01-02, with the outline simulated."""

    def test_changed_symbols_of_rust_and_go_are_recorded(self):
        fake = FakeLibrary(answers())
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
                source = "Python ast" if key.endswith(".py#post") else "graph library outline"
                self.assertTrue(reference.evidence.endswith(f"({source})"), reference.evidence)
        self.assertEqual(references["src/ledger.rs#helper"].lifecycle, "deleted")
        self.assertEqual(sorted(set(fake.asked)), ["src/ledger.rs", "store/store.go"])
        self.assertEqual(len(fake.asked), 4)

    def test_every_recorded_name_is_in_the_outline_of_its_revision(self):
        self.with_library(FakeLibrary(answers()))
        self.change(CHANGE)
        self.close()
        for key, reference in self.references_of().items():
            if key.startswith("src/ledger.py"):
                continue
            with self.subTest(symbol=key):
                text = self.git("show", f"{reference.revision}:./{reference.path}") + "\n"
                self.assertIn(reference.symbol, [q for _, q, _, _ in OUTLINES[text]])
                last = reference.symbol.rsplit(".", 1)[-1].rsplit("::", 1)[-1]
                self.assertRegex(text, r"\b" + last + r"\b")

    def test_modules_macros_constants_and_variables_are_not_recorded(self):
        before = "pub const A: i32 = 1;\n"
        after = "pub const A: i32 = 2;\nmod m {\n    static B: i32 = 1;\n}\nmacro_rules! z {\n    () => {};\n}\n"
        self.with_library(FakeLibrary({
            before: outline_of([("const", "A", 1, 1)]),
            after: outline_of([("const", "A", 1, 1), ("module", "m", 2, 4), ("const", "m::B", 3, 3),
                               ("macro", "z", 5, 7)])}))
        self.change({"src/values.rs": (before, after)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {})

    def test_one_method_name_in_two_trait_impls_is_one_symbol(self):
        before = ("struct M;\nimpl From<i8> for M {\n    fn from(v: i8) -> M { M }\n}\n"
                  "impl From<u8> for M {\n    fn from(v: u8) -> M { M }\n}\n")
        after = before.replace("fn from(v: u8) -> M { M }", "fn from(_v: u8) -> M { M }")
        entries = [("struct", "M", 1, 1), ("method", "M.from", 3, 3), ("method", "M.from", 6, 6)]
        self.with_library(FakeLibrary({before: outline_of(entries), after: outline_of(entries)}))
        self.change({"src/m.rs": (before, after)})
        self.close()
        self.assertEqual(self.recorded(), {"src/m.rs#M.from": ("method", "modifies", "3-6")})

    def test_the_file_limit_counts_rust_and_go_files(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"src/ledger.rs": (LEDGER_RS, LEDGER_RS_AFTER), "store/store.go": (STORE_GO, STORE_GO_AFTER)})
        with mock.patch.object(symbols, "MAX_FILES", 1):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        reason = "more than 1 changed Python, TypeScript, JavaScript, Rust, Go, C and C++ files in one capture"
        self.assertEqual(self.unresolved(result), {"src/ledger.rs": reason, "store/store.go": reason})

    def test_the_byte_budget_counts_rust_and_go_source(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"src/ledger.rs": (LEDGER_RS, LEDGER_RS_AFTER), "store/store.go": (STORE_GO, STORE_GO_AFTER)})
        budget = len(LEDGER_RS) + len(LEDGER_RS_AFTER)
        with mock.patch.object(symbols, "MAX_CAPTURE_BYTES", budget):
            result = self.close()
        self.assertEqual(sorted(self.recorded()), sorted(k for k in EXPECTED_WITH_LIBRARY if k.startswith("src/ledger.rs")))
        self.assertEqual(self.unresolved(result), {"store/store.go": (
            f"the capture's symbol budget of {budget} bytes of Python, TypeScript, JavaScript, Rust, Go, C and C++ source "
            "is spent")})

    def test_the_record_cap_applies_to_rust_and_go_symbols(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"store/store.go": (STORE_GO, STORE_GO_AFTER)})
        with mock.patch.object(symbols, "MAX_RECORDS", 4):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("symbol records is reached", self.unresolved(result)["store/store.go"])


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithoutLibrary(OutlineCase):
    """Without the library, Rust and Go files have no extractor, as before."""

    def test_the_capture_is_python_symbols_and_the_rest_unresolved(self):
        self.no_loading()
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(self.unresolved(result), {"src/ledger.rs": symbols.NO_EXTRACTOR,
                                                   "store/store.go": symbols.NO_EXTRACTOR})

    def test_a_library_named_but_missing_is_no_library(self):
        self.no_loading()
        os.environ[engine.ENV_VAR] = str(self.dir / "absent.dylib")
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(set(self.unresolved(result).values()), {symbols.NO_EXTRACTOR})


@unittest.skipIf(GIT is None, "git is not installed")
class TestUnresolved(OutlineCase):
    """The same unresolved reasons as TypeScript, for Rust and Go."""

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self):
        ok, broken = "fn ok() -> i32 {\n    1\n}\n", "fn broken( {\n"
        self.with_library(FakeLibrary({**answers(), ok: outline_of([("function", "ok", 1, 3)]),
                                       broken: outline_of([("function", "broken", 1, 1)], has_errors=True)}))
        self.change({"src/broken.rs": (ok, broken), "store/store.go": (STORE_GO, STORE_GO_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.unresolved(result), {
            "src/broken.rs": "does not parse: the grammar found a syntax error at the head"})
        self.assertEqual(sorted(self.recorded()), sorted(k for k in EXPECTED_WITH_LIBRARY if k.startswith("store/")))

    def test_a_base_the_grammar_cannot_parse_is_unresolved(self):
        broken = "package store\n\nfunc (s *S) {\n"
        self.with_library(FakeLibrary({**answers(), broken: outline_of([], has_errors=True)}))
        self.change({"store/store.go": (broken, STORE_GO_AFTER)})
        result = self.close()
        self.assertEqual(self.unresolved(result), {
            "store/store.go": "does not parse: the grammar found a syntax error at the base revision"})

    def test_a_bounded_reading_is_unresolved(self):
        bounded = outline_of(OUTLINES[LEDGER_RS_AFTER], limited=True)
        self.with_library(FakeLibrary({**answers(), LEDGER_RS_AFTER: bounded}))
        self.change({"src/ledger.rs": (LEDGER_RS, LEDGER_RS_AFTER)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("bounded its reading", self.unresolved(result)["src/ledger.rs"])

    def test_a_failing_outline_is_unresolved_with_its_reason(self):
        self.with_library(FakeLibrary({**answers(), STORE_GO_AFTER: "the engine broke"}))
        self.change({"store/store.go": (STORE_GO, STORE_GO_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertIn("the engine broke", self.unresolved(result)["store/store.go"])

    def test_a_language_the_library_does_not_carry_has_no_extractor(self):
        fake = FakeLibrary(answers())
        self.with_library(fake)
        self.change({"src/Main.java": ("class Main {\n  int a() { return 0; }\n}\n", "class Main {\n  int a() { return 1; }\n}\n"),
                     "web/cart.js": (CART, CART_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.unresolved(result), {"src/Main.java": symbols.NO_EXTRACTOR})
        self.assertNotIn("src/Main.java", fake.asked)

    def test_a_library_without_an_outline_leaves_rust_and_go_unresolved(self):
        self.with_library(FakeLibrary(outline=False))
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        for path in ("src/ledger.rs", "store/store.go"):
            self.assertIn("has no outline operation", self.unresolved(result)[path])


class TestOutlineExtractor(unittest.TestCase):
    """The outline's Rust and Go definitions as the capture reads them."""

    def extract(self, result):
        return symbols.outline_extractor(lambda path, source: result, "a.rs")(b"")

    def test_kinds_are_mapped_and_filtered(self):
        found = self.extract(outline_of([("struct", "S", 1, 3), ("trait", "T", 4, 6), ("method", "T.m", 5, 5),
                                         ("enum", "E", 7, 8), ("module", "m", 9, 12), ("function", "m::f", 10, 11),
                                         ("macro", "z", 13, 14), ("const", "C", 15, 15), ("var", "v", 16, 16),
                                         ("method", "S.new", 18, 20), ("type", "S.Item", 19, 19)]))
        self.assertEqual({n: (s.kind, s.start, s.end) for n, s in found.items()}, {
            "S": ("type", 1, 3), "T": ("interface", 4, 6), "T.m": ("method", 5, 5), "E": ("type", 7, 8),
            "m::f": ("function", 10, 11), "S.new": ("method", 18, 20), "S.Item": ("type", 19, 19)})

    def test_rust_and_go_suffixes_are_outlined(self):
        for path in ("a.rs", "src/lib.rs", "a.go", "cmd/main_test.go"):
            self.assertTrue(symbols.is_outlined(path), path)
        for path in ("a.java", "a.rs.bak", "a.gox", "go.mod", "Cargo.toml"):
            self.assertFalse(symbols.is_outlined(path), path)


if __name__ == "__main__":
    unittest.main()
