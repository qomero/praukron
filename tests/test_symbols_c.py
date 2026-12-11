"""Changed C and C++ symbols captured at close (T-GRAPH-SYMBOLS-C-01).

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
from test_symbols_ts import LEDGER_PY, LEDGER_PY_AFTER, FakeLibrary, OutlineCase, outline_of  # noqa: E402

LEDGER_C = """\
#include "ledger.h"

static long clamp(long value) {
    return value < 0 ? 0 : value;
}

long ledger_balance(const ledger_t *ledger) {
    return ledger->total;
}

void ledger_reset(ledger_t *ledger) {
    ledger->total = 0;
}
"""

# ledger_balance changes its body, ledger_reset goes; a typedef of a struct
# and a constant arrive; clamp stays as it was.
LEDGER_C_AFTER = """\
#include "ledger.h"

static long clamp(long value) {
    return value < 0 ? 0 : value;
}

long ledger_balance(const ledger_t *ledger) {
    return clamp(ledger->total);
}

typedef struct row {
    long amount;
} row_t;

#define LEDGER_LIMIT 100
"""

LEDGER_CPP = """\
namespace billing {

class Ledger {
 public:
  void post(long amount);
  long balance() const;

 private:
  long total_ = 0;
};

void Ledger::post(long amount) {
  total_ += amount;
}

long Ledger::balance() const {
  return total_;
}

}  // namespace billing
"""

# post gains an overload, reset is declared in the class and defined outside
# the namespace, a nested namespace with a function and a class template
# arrive.
LEDGER_CPP_AFTER = """\
namespace billing {

class Ledger {
 public:
  void post(long amount);
  void post(long amount, int times);
  long balance() const;
  void reset();

 private:
  long total_ = 0;
};

void Ledger::post(long amount) {
  total_ += amount;
}

void Ledger::post(long amount, int times) {
  total_ += amount * times;
}

long Ledger::balance() const {
  return total_;
}

namespace audit {
bool check(const Ledger& ledger) {
  return ledger.balance() >= 0;
}
}  // namespace audit

}  // namespace billing

void billing::Ledger::reset() {
  total_ = 0;
}

template <typename T>
class Box {
 public:
  T get() const { return value_; }

 private:
  T value_;
};
"""

# The outline of each text above, written by hand: (kind, qualified name, start, end).
# A `#define` ends on the line after it: the grammar's node holds its newline.
OUTLINES = {
    LEDGER_C: [("function", "clamp", 3, 5), ("function", "ledger_balance", 7, 9),
               ("function", "ledger_reset", 11, 13)],
    LEDGER_C_AFTER: [("function", "clamp", 3, 5), ("function", "ledger_balance", 7, 9), ("type", "row_t", 11, 13),
                     ("struct", "row", 11, 13), ("const", "LEDGER_LIMIT", 15, 16)],
    LEDGER_CPP: [("module", "billing", 1, 20), ("class", "billing::Ledger", 3, 10),
                 ("method", "billing::Ledger.post", 5, 5), ("method", "billing::Ledger.balance", 6, 6),
                 ("method", "billing::Ledger.post", 12, 14), ("method", "billing::Ledger.balance", 16, 18)],
    LEDGER_CPP_AFTER: [("module", "billing", 1, 32), ("class", "billing::Ledger", 3, 12),
                       ("method", "billing::Ledger.post", 5, 5), ("method", "billing::Ledger.post", 6, 6),
                       ("method", "billing::Ledger.balance", 7, 7), ("method", "billing::Ledger.reset", 8, 8),
                       ("method", "billing::Ledger.post", 14, 16), ("method", "billing::Ledger.post", 18, 20),
                       ("method", "billing::Ledger.balance", 22, 24), ("module", "billing::audit", 26, 30),
                       ("function", "billing::audit::check", 27, 29), ("method", "billing::Ledger.reset", 34, 36),
                       ("class", "Box", 39, 45), ("method", "Box.get", 41, 41)],
}


def path_of(text: str) -> str:
    """The path the outline of a text above is asked for."""
    return "x.cpp" if "namespace" in text else "x.c"


# What the capture records for the change below with the library:
# path#name -> (kind, relation, line range). A struct is recorded as a type;
# the declarations and definitions of one method, overloads included, are one
# symbol whose range spans them all, so `balance`'s range holds the new
# overload of `post` and it is modified too.
EXPECTED_WITH_LIBRARY = {
    "src/ledger.c#ledger_balance": ("function", "modifies", "7-9"),
    "src/ledger.c#ledger_reset": ("function", "deletes", "11-13"),
    "src/ledger.c#row_t": ("type", "creates", "11-13"),
    "src/ledger.c#row": ("type", "creates", "11-13"),
    "src/ledger.cpp#billing::Ledger": ("class", "modifies", "3-12"),
    "src/ledger.cpp#billing::Ledger.post": ("method", "modifies", "5-20"),
    "src/ledger.cpp#billing::Ledger.balance": ("method", "modifies", "7-24"),
    "src/ledger.cpp#billing::Ledger.reset": ("method", "creates", "8-36"),
    "src/ledger.cpp#billing::audit::check": ("function", "creates", "27-29"),
    "src/ledger.cpp#Box": ("class", "creates", "39-45"),
    "src/ledger.cpp#Box.get": ("method", "creates", "41-41"),
    "src/ledger.py#post": ("function", "modifies", "1-2"),
}
EXPECTED_WITHOUT_LIBRARY = {"src/ledger.py#post": ("function", "modifies", "1-2")}
CHANGE = {"src/ledger.c": (LEDGER_C, LEDGER_C_AFTER), "src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER),
          "src/ledger.py": (LEDGER_PY, LEDGER_PY_AFTER)}


def answers() -> dict:
    return {text: outline_of(entries, path=path_of(text)) for text, entries in OUTLINES.items()}


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithLibrary(OutlineCase):
    """AC-T-GRAPH-SYMBOLS-C-01-02, with the outline simulated."""

    def test_changed_symbols_of_c_and_cpp_are_recorded(self):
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
        self.assertEqual(references["src/ledger.c#ledger_reset"].lifecycle, "deleted")
        self.assertEqual(sorted(set(fake.asked)), ["src/ledger.c", "src/ledger.cpp"])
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

    def test_overloads_and_a_definition_outside_its_class_are_one_symbol(self):
        before = "class A {\n  int f(int x);\n};\n\nint A::f(int x) {\n  return x;\n}\n"
        after = before.replace("return x;", "return x + 1;")
        entries = [("class", "A", 1, 3), ("method", "A.f", 2, 2), ("method", "A.f", 5, 7)]
        self.with_library(FakeLibrary({before: outline_of(entries), after: outline_of(entries)}))
        self.change({"src/a.cpp": (before, after)})
        self.close()
        self.assertEqual(self.recorded(), {"src/a.cpp#A.f": ("method", "modifies", "2-7")})

    def test_namespaces_macros_and_constants_are_not_recorded(self):
        before = "#define A 1\n"
        after = "#define A 2\nnamespace n {\n#define TWICE(x) ((x) * 2)\n}\n"
        self.with_library(FakeLibrary({
            before: outline_of([("const", "A", 1, 2)]),
            after: outline_of([("const", "A", 1, 2), ("module", "n", 2, 4), ("macro", "TWICE", 3, 4)])}))
        self.change({"src/values.hpp": (before, after)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertEqual(self.unresolved(result), {})

    def test_the_file_limit_counts_c_and_cpp_files(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"src/ledger.c": (LEDGER_C, LEDGER_C_AFTER), "src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER)})
        with mock.patch.object(symbols, "MAX_FILES", 1):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        reason = "more than 1 changed Python, TypeScript, JavaScript, Rust, Go, C and C++ files in one capture"
        self.assertEqual(self.unresolved(result), {"src/ledger.c": reason, "src/ledger.cpp": reason})

    def test_the_byte_budget_counts_c_and_cpp_source(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"src/ledger.c": (LEDGER_C, LEDGER_C_AFTER), "src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER)})
        budget = len(LEDGER_C) + len(LEDGER_C_AFTER)
        with mock.patch.object(symbols, "MAX_CAPTURE_BYTES", budget):
            result = self.close()
        self.assertEqual(sorted(self.recorded()), sorted(k for k in EXPECTED_WITH_LIBRARY if k.startswith("src/ledger.c#")))
        self.assertEqual(self.unresolved(result), {"src/ledger.cpp": (
            f"the capture's symbol budget of {budget} bytes of Python, TypeScript, JavaScript, Rust, Go, C and C++ "
            "source is spent")})

    def test_the_record_cap_applies_to_c_and_cpp_symbols(self):
        self.with_library(FakeLibrary(answers()))
        self.change({"src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER)})
        with mock.patch.object(symbols, "MAX_RECORDS", 4):
            result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("symbol records is reached", self.unresolved(result)["src/ledger.cpp"])


@unittest.skipIf(GIT is None, "git is not installed")
class TestWithoutLibrary(OutlineCase):
    """Without the library, C and C++ files have no extractor, as before."""

    def test_the_capture_is_python_symbols_and_the_rest_unresolved(self):
        self.no_loading()
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(self.unresolved(result), {"src/ledger.c": symbols.NO_EXTRACTOR,
                                                   "src/ledger.cpp": symbols.NO_EXTRACTOR})

    def test_a_library_named_but_missing_is_no_library(self):
        self.no_loading()
        os.environ[engine.ENV_VAR] = str(self.dir / "absent.dylib")
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        self.assertEqual(set(self.unresolved(result).values()), {symbols.NO_EXTRACTOR})


@unittest.skipIf(GIT is None, "git is not installed")
class TestUnresolved(OutlineCase):
    """The same unresolved reasons as the other outlined languages, for C and C++."""

    def test_a_file_the_grammar_cannot_parse_is_unresolved_and_the_close_succeeds(self):
        ok, broken = "int ok(void) {\n  return 1;\n}\n", "int broken( {\n"
        self.with_library(FakeLibrary({**answers(), ok: outline_of([("function", "ok", 1, 3)]),
                                       broken: outline_of([], has_errors=True)}))
        self.change({"src/broken.c": (ok, broken), "src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.unresolved(result), {
            "src/broken.c": "does not parse: the grammar found a syntax error at the head"})
        self.assertEqual(sorted(self.recorded()), sorted(k for k in EXPECTED_WITH_LIBRARY if k.startswith("src/ledger.cpp#")))

    def test_a_base_the_grammar_cannot_parse_is_unresolved(self):
        broken = "class A {\n  void f(;\n};\n"
        self.with_library(FakeLibrary({**answers(), broken: outline_of([], has_errors=True)}))
        self.change({"src/ledger.cpp": (broken, LEDGER_CPP_AFTER)})
        result = self.close()
        self.assertEqual(self.unresolved(result), {
            "src/ledger.cpp": "does not parse: the grammar found a syntax error at the base revision"})

    def test_a_bounded_reading_is_unresolved(self):
        bounded = outline_of(OUTLINES[LEDGER_CPP_AFTER], limited=True)
        self.with_library(FakeLibrary({**answers(), LEDGER_CPP_AFTER: bounded}))
        self.change({"src/ledger.cpp": (LEDGER_CPP, LEDGER_CPP_AFTER)})
        result = self.close()
        self.assertEqual(self.recorded(), {})
        self.assertIn("bounded its reading", self.unresolved(result)["src/ledger.cpp"])

    def test_a_failing_outline_is_unresolved_with_its_reason(self):
        self.with_library(FakeLibrary({**answers(), LEDGER_C_AFTER: "the engine broke"}))
        self.change({"src/ledger.c": (LEDGER_C, LEDGER_C_AFTER)})
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertIn("the engine broke", self.unresolved(result)["src/ledger.c"])

    def test_a_library_without_an_outline_leaves_c_and_cpp_unresolved(self):
        self.with_library(FakeLibrary(outline=False))
        self.change(CHANGE)
        result = self.close()
        self.assertEqual(self.task().status, "DONE")
        self.assertEqual(self.recorded(), EXPECTED_WITHOUT_LIBRARY)
        for path in ("src/ledger.c", "src/ledger.cpp"):
            self.assertIn("has no outline operation", self.unresolved(result)[path])


class TestOutlineExtractor(unittest.TestCase):
    """The outline's C and C++ definitions as the capture reads them."""

    def extract(self, result):
        return symbols.outline_extractor(lambda path, source: result, "a.cpp")(b"")

    def test_kinds_are_mapped_and_filtered(self):
        found = self.extract(outline_of([("module", "n", 1, 20), ("class", "n::A", 2, 6), ("method", "n::A.f", 3, 3),
                                         ("struct", "n::P", 7, 9), ("enum", "n::E", 10, 10),
                                         ("type", "n::Id", 11, 11), ("function", "n::g", 12, 14),
                                         ("method", "n::A.f", 15, 17), ("const", "N", 21, 22),
                                         ("macro", "M", 22, 23)]))
        self.assertEqual({n: (s.kind, s.start, s.end) for n, s in found.items()}, {
            "n::A": ("class", 2, 6), "n::A.f": ("method", 3, 17), "n::P": ("type", 7, 9), "n::E": ("type", 10, 10),
            "n::Id": ("type", 11, 11), "n::g": ("function", 12, 14)})

    def test_c_and_cpp_suffixes_are_outlined(self):
        for path in ("a.c", "a.h", "a.cc", "a.cpp", "a.cxx", "a.hpp", "a.hh", "a.hxx", "src/lib/ledger.c"):
            self.assertTrue(symbols.is_outlined(path), path)
        for path in ("a.java", "a.c.bak", "a.cs", "Makefile", "CMakeLists.txt"):
            self.assertFalse(symbols.is_outlined(path), path)


if __name__ == "__main__":
    unittest.main()
