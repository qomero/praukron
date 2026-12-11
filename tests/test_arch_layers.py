"""Architecture layers: the LAYERS.md record and the map drawn by it (T-ARCH-LAYERS-01).

The graph index is a small SQLite file the test writes with the store's own
schema; the code and the layers are synthetic.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from praukron import analytics, cli, compile as compiler, dashboard, layers, layout, validate  # noqa: E402
from praukron.parse import ParseError, parse_layers  # noqa: E402
from test_code_map import SCHEMA  # noqa: E402
from test_praukron import build_fixture  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

SOURCES = {
    "app/cli.py": "from app.views import page\nfrom app.core import store\n",
    "app/views/page.py": "\n\nfrom app.core import rules\n\nfrom app.core import store\n",
    "app/core/__init__.py": "",
    "app/core/store.py": "\n\n\nfrom lib import text\n",
    "app/core/rules.py": "\n\n\n\n\n\nfrom app.views import page\n",
    "lib/text.py": "def clean(value):\n    return value\n",
    "scripts/tool.py": "import app.cli\n",
}
FILES = {path: number for number, path in enumerate(SOURCES, start=1)}
IMPORTS = [  # importing file, line, imported file, bindings of a package import
    ("app/cli.py", 1, "app/views/page.py", None),
    ("app/cli.py", 2, "app/core/store.py", None),
    ("app/views/page.py", 3, "app/core/rules.py", None),
    # `from app.core import store` resolved only to the package: its binding names the module.
    ("app/views/page.py", 5, "app/core/__init__.py", ["store"]),
    ("app/core/store.py", 4, "lib/text.py", None),
    # Against the order: core, below views, imports views.
    ("app/core/rules.py", 7, "app/views/page.py", None),
    ("scripts/tool.py", 1, "app/cli.py", None),
]

# Written out of order: the map follows Order, never the file.
LAYERS = """# Architecture layers

## L-CORE: Core services
- Order: 3
- Paths: app/core

## L-ENTRY: Entry points
- Order: 1
- Paths: app/cli.py

## L-FOUND: Foundation
- Order: 4
- Paths: lib/*.py

## L-VIEWS: Views
- Order: 2
- Paths: app/views/
"""


def write_index(db: Path, root: Path) -> None:
    db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db))
    con.executescript(SCHEMA)
    con.execute("INSERT INTO meta VALUES ('schema', '21')")
    con.execute("INSERT INTO repos(id, name, root, indexed_at) VALUES (1, 'app', ?, 1795765553)", (str(root),))
    for path, number in FILES.items():
        con.execute("INSERT INTO files VALUES (?, 1, ?, 'python', 'h', 0, ?, 9, '', '', NULL, 0)",
                    (number, path, len(SOURCES[path].encode("utf-8"))))
    for number, (origin, line, target, bindings) in enumerate(IMPORTS, start=1):
        extra = json.dumps({"bindings": [{"kind": "name", "local": b, "name": b} for b in bindings]}) \
            if bindings else None
        con.execute("INSERT INTO edges VALUES (?, 1, ?, NULL, NULL, ?, NULL, 'import', ?, 0, NULL, ?, NULL, ?)",
                    (number, FILES[origin], target, line, FILES[target], extra))
    # An import the engine could not place is never a dependency.
    con.execute("INSERT INTO edges VALUES (99, 1, ?, NULL, NULL, 'os', NULL, 'import', 1, 0, NULL, NULL, NULL, NULL)",
                (FILES["lib/text.py"],))
    con.commit()
    con.close()


def run(root: Path, *argv: str, stdin: str | None = None) -> tuple[int, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err), mock.patch("sys.stdin", io.StringIO(stdin or "")):
        try:
            code = cli.main(["-C", str(root), *argv])
        except SystemExit as exit:
            code = exit.code
    return code, out.getvalue() + err.getvalue()


class LayersCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-layers-")).resolve()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.root = build_fixture(self.dir / "app")
        for path, text in SOURCES.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_bytes(text.encode("utf-8"))
        self.db = layers.index_path(self.root)
        write_index(self.db, self.root)
        self.record = self.root / layout.AUTHORITY_DIR / "LAYERS.md"

    def record_layers(self, text: str = LAYERS) -> None:
        self.record.write_text(text, encoding="utf-8")

    def project(self):
        return compiler.load(self.root)

    def map(self) -> dict:
        return layers.architecture(self.project(), self.root, self.db)

    def layer_findings(self) -> list:
        return [f for f in validate.check(self.project()) if "layer" in f.code]


class TestRecord(LayersCase):
    """AC-T-ARCH-LAYERS-01-01."""

    def test_a_layer_has_a_name_an_order_and_paths_and_the_record_validates(self) -> None:
        self.record_layers()
        project = self.project()
        self.assertEqual([(l.id, l.name, l.rank, l.paths) for l in project.layers], [
            ("L-CORE", "Core services", 3, ["app/core"]),
            ("L-ENTRY", "Entry points", 1, ["app/cli.py"]),
            ("L-FOUND", "Foundation", 4, ["lib/*.py"]),
            ("L-VIEWS", "Views", 2, ["app/views/"]),
        ])
        self.assertEqual(project.layers[0].source.as_json(), {"file": "LAYERS.md", "anchor": "L-CORE"})
        self.assertEqual(validate.errors(validate.check(project)), [])
        self.assertEqual(self.layer_findings(), [])
        code, out = run(self.root, "validate")
        self.assertEqual(code, 0, out)

    def test_a_malformed_layer_is_an_error_of_the_record(self) -> None:
        self.record_layers("# Architecture layers\n\n## L-X: X\n- Order: first\n\n## L-Y: Y\n- Order: 2\n")
        codes = {(f.code, f.where) for f in validate.errors(validate.check(self.project()))}
        self.assertIn(("invalid-layer-order", "LAYERS.md#L-X"), codes)
        self.assertIn(("layer-without-paths", "LAYERS.md#L-Y"), codes)
        self.record_layers("# Architecture layers\n\n## L-X: X\n- Order: 1\n- Paths: lib\n\n"
                           "## L-Y: Y\n- Order: 1\n- Paths: app\n")
        self.assertIn("duplicate-layer-order", {f.code for f in validate.errors(validate.check(self.project()))})
        self.record_layers("# Architecture layers\n\n## Core\n- Order: 1\n")
        with self.assertRaises(ParseError):
            self.project()

    def test_without_a_record_the_repository_is_valid_and_its_layers_are_derived(self) -> None:
        self.assertFalse(self.record.exists())
        self.assertEqual(self.project().layers, [])
        self.assertEqual(validate.errors(validate.check(self.project())), [])
        derived = self.map()
        self.assertEqual(derived["layers"], "derived")
        self.assertIsNone(derived["record"])
        # Parts by directory; views and core import each other, so they share a layer.
        self.assertEqual([(lane["name"], lane["paths"]) for lane in derived["lanes"]], [
            ("Layer 1", ["scripts"]),
            ("Layer 2", ["app"]),
            ("Layer 3", ["app/core", "app/views"]),
            ("Layer 4", ["lib"]),
        ])
        self.assertEqual(derived["unassigned"]["files"], 0)
        cycle = [f for f in derived["findings"] if f["kind"] == "cycle"]
        self.assertEqual(len(cycle), 1)
        self.assertEqual(cycle[0]["parts"], ["app/core", "app/views"])
        self.assertIn({"from": "app/core/rules.py", "line": 7, "to": "app/views/page.py", "source": "engine"},
                      cycle[0]["edges"])

    def test_the_installed_template_records_no_layer_so_layers_are_derived(self) -> None:
        template = ROOT / "templates" / "chronicle" / "LAYERS.md"
        self.assertEqual(parse_layers(template), [])
        shutil.copy(template, self.record)
        self.assertEqual(self.project().layers, [])
        self.assertEqual(self.map()["layers"], "derived")
        installer = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn('if [ "$had_chronicle" -eq 0 ]; then\n  copy_new "$source_dir/templates/chronicle/LAYERS.md" '
                      '"$target/$chronicle/LAYERS.md"\nfi', installer)
        self.assertRegex(installer, r"for module in [^;]* layers [^;]*; do")
        self.assertIn("LAYERS.md", (ROOT / ".praukron" / "commands" / "pkr-init.md").read_text(encoding="utf-8"))


class TestMap(LayersCase):
    """AC-T-ARCH-LAYERS-01-02."""

    def test_code_is_grouped_under_the_recorded_names_in_the_recorded_order(self) -> None:
        self.record_layers()
        result = self.map()
        self.assertEqual(result["layers"], "recorded")
        self.assertEqual(result["record"], "LAYERS.md")
        self.assertEqual([(lane["id"], lane["name"], lane["order"]) for lane in result["lanes"]], [
            ("L-ENTRY", "Entry points", 1), ("L-VIEWS", "Views", 2),
            ("L-CORE", "Core services", 3), ("L-FOUND", "Foundation", 4)])
        self.assertEqual({lane["id"]: lane["parts"] for lane in result["lanes"]}, {
            "L-ENTRY": [{"path": "app", "files": 1}],
            "L-VIEWS": [{"path": "app/views", "files": 1}],
            "L-CORE": [{"path": "app/core", "files": 3}],
            "L-FOUND": [{"path": "lib", "files": 1}],
        })
        self.assertEqual(result["unassigned"], {"files": 1, "parts": [{"path": "scripts", "files": 1}]})
        self.assertIn({"from": "unassigned", "to": "L-ENTRY", "count": 1, "against": False}, result["dependencies"])
        # The package import counts as an import of the module it binds.
        self.assertIn({"from": "L-VIEWS", "to": "L-CORE", "count": 2, "against": False}, result["dependencies"])

    def test_the_command_says_whether_layers_were_recorded_or_derived(self) -> None:
        code, out = run(self.root, "engine", "layers")
        self.assertEqual(code, 0, out)
        self.assertIn("Architecture map: layers derived from imports", out)
        self.record_layers()
        code, out = run(self.root, "engine", "layers")
        self.assertEqual(code, 0, out)
        self.assertIn("Architecture map: layers recorded in LAYERS.md", out)
        positions = [out.index(f"{n}. {name} ({i})") for n, name, i in (
            (1, "Entry points", "L-ENTRY"), (2, "Views", "L-VIEWS"), (3, "Core services", "L-CORE"),
            (4, "Foundation", "L-FOUND"))]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("Unassigned: 1 files\n   scripts (1)", out)
        code, out = run(self.root, "engine", "layers", "--json")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["layers"], "recorded")

    def test_without_an_index_the_map_says_so_and_holds_no_code(self) -> None:
        self.db.unlink()
        self.record_layers()
        result = self.map()
        self.assertFalse(result["graph"]["present"])
        self.assertIn("no graph index", result["graph"]["reason"])
        self.assertEqual([lane["files"] for lane in result["lanes"]], [0, 0, 0, 0])

    def test_the_dashboard_draws_the_same_map(self) -> None:
        code, out = run(self.root, "dashboard")
        self.assertEqual(code, 0, out)
        page = (self.root / layout.COMPILED_DIR / "dashboard.html").read_text(encoding="utf-8")
        section = re.search(r'<section id="architecture-map">.*?</section>', page, flags=re.S).group(0)
        self.assertIn("Layers derived from imports", section)
        self.record_layers()
        code, out = run(self.root, "dashboard")
        self.assertEqual(code, 0, out)
        page = (self.root / layout.COMPILED_DIR / "dashboard.html").read_text(encoding="utf-8")
        section = re.search(r'<section id="architecture-map">.*?</section>', page, flags=re.S).group(0)
        self.assertIn("Layers recorded by the project", section)
        order = re.findall(r'<li data-layer="([^"]+)">', section)
        self.assertEqual(order, ["L-ENTRY", "L-VIEWS", "L-CORE", "L-FOUND", "unassigned"])
        self.assertIn("<code>scripts</code>", section.split('data-layer="unassigned"')[1])

    def test_the_vietnamese_page_translates_the_map(self) -> None:
        self.record_layers()
        project = self.project()
        page = dashboard.render(project, analytics.report(project), compiler.as_json(project), lang="vi",
                                architecture=self.map())
        self.assertIn("Bản đồ kiến trúc", page)
        self.assertIn("Entry points", page)  # an authored name is never translated


class TestFindings(LayersCase):
    """AC-T-ARCH-LAYERS-01-03."""

    def test_a_dependency_against_the_order_is_marked_with_its_files_and_lines(self) -> None:
        self.record_layers()
        result = self.map()
        upward = [f for f in result["findings"] if f["kind"] == "upward"]
        self.assertEqual(upward, [{"kind": "upward", "layers": ["L-CORE", "L-VIEWS"], "edges": [
            {"from": "app/core/rules.py", "line": 7, "to": "app/views/page.py", "source": "engine"}]}])
        self.assertIn({"from": "L-CORE", "to": "L-VIEWS", "count": 1, "against": True}, result["dependencies"])
        # Downward imports and imports from unassigned code are never findings.
        marked = {(e["from"], e["line"]) for f in result["findings"] for e in f["edges"] if f["kind"] == "upward"}
        self.assertNotIn(("app/cli.py", 1), marked)
        self.assertNotIn(("scripts/tool.py", 1), marked)
        cycle = [f for f in result["findings"] if f["kind"] == "cycle"]
        self.assertEqual([f["layers"] for f in cycle], [["L-VIEWS", "L-CORE"]])
        self.assertIn({"from": "app/views/page.py", "line": 3, "to": "app/core/rules.py", "source": "engine"},
                      cycle[0]["edges"])
        self.assertIn({"from": "app/views/page.py", "line": 5, "to": "app/core/store.py", "source": "binding"},
                      cycle[0]["edges"])
        code, out = run(self.root, "engine", "layers")
        self.assertIn("Core services depends on Views, a higher layer:\n"
                      "      app/core/rules.py:7 -> app/views/page.py", out)

    def test_a_finding_is_never_a_validate_error_and_never_blocks_a_write(self) -> None:
        self.record_layers()
        self.assertTrue(self.map()["findings"])
        self.assertEqual(validate.errors(validate.check(self.project())), [])
        self.assertEqual(self.layer_findings(), [])
        code, out = run(self.root, "validate")
        self.assertEqual(code, 0, out)
        code, out = run(self.root, "journal", "append", "--input", "-",
                        stdin=json.dumps({"title": "Recorded with a finding", "body": "Core imports views."}))
        self.assertEqual(code, 0, out)
        self.assertIn("Recorded with a finding",
                      (self.root / layout.AUTHORITY_DIR / "JOURNAL.md").read_text(encoding="utf-8"))

    def test_a_layer_order_that_agrees_with_the_code_has_no_finding(self) -> None:
        # Views below core: the only remaining finding is views' own import of core.
        self.record_layers(LAYERS.replace("- Order: 2\n- Paths: app/views/", "- Order: 5\n- Paths: app/views/"))
        kinds = {(f["kind"], tuple(f["layers"])) for f in self.map()["findings"]}
        self.assertEqual(kinds, {("upward", ("L-VIEWS", "L-CORE")), ("cycle", ("L-CORE", "L-VIEWS"))})
        self.record_layers(LAYERS.replace("from app.views import page", ""))
        (self.root / "app/core/rules.py").write_text("", encoding="utf-8")
        con = sqlite3.connect(str(self.db))
        con.execute("DELETE FROM edges WHERE file_id = ?", (FILES["app/core/rules.py"],))
        con.commit()
        con.close()
        self.assertEqual(self.map()["findings"], [])


class TestValidate(LayersCase):
    """AC-T-ARCH-LAYERS-01-04."""

    def test_a_path_two_layers_claim_is_a_warning_naming_the_layers_and_the_path(self) -> None:
        self.record_layers(LAYERS.replace("- Paths: lib/*.py", "- Paths: lib/*.py, app/core/rules.py"))
        found = self.layer_findings()
        self.assertEqual([(f.severity, f.code) for f in found], [("warning", "layer-path-claimed-twice")])
        self.assertIn("app/core/rules.py", found[0].message)
        self.assertIn("L-CORE", found[0].message)
        self.assertIn("L-FOUND", found[0].message)
        self.assertEqual(validate.errors(validate.check(self.project())), [])
        # The first in order keeps it.
        core = next(lane for lane in self.map()["lanes"] if lane["id"] == "L-CORE")
        self.assertEqual(core["files"], 3)

    def test_the_same_path_in_two_layers_is_claimed_twice_even_when_no_file_matches(self) -> None:
        self.record_layers(LAYERS.replace("- Paths: lib/*.py", "- Paths: lib/*.py, gen/").replace(
            "- Paths: app/cli.py", "- Paths: app/cli.py, gen"))
        codes = [(f.code, f.message) for f in self.layer_findings()]
        self.assertTrue(any(code == "layer-path-claimed-twice" and "L-ENTRY" in message and "L-FOUND" in message
                            and "gen" in message for code, message in codes), codes)

    def test_a_layer_with_no_path_that_exists_is_a_warning_naming_the_layer_and_the_path(self) -> None:
        self.record_layers(LAYERS.replace("- Paths: lib/*.py", "- Paths: vendor/*.py, lib/gone.py"))
        found = self.layer_findings()
        self.assertEqual(sorted((f.severity, f.code, f.where) for f in found), [
            ("warning", "layer-path-unmatched", "LAYERS.md#L-FOUND"),
            ("warning", "layer-path-unmatched", "LAYERS.md#L-FOUND")])
        messages = " ".join(f.message for f in found)
        self.assertIn("layer L-FOUND claims vendor/*.py", messages)
        self.assertIn("layer L-FOUND claims lib/gone.py", messages)
        done = subprocess.run([sys.executable, str(ROOT / ".praukron" / "praukron"), "-C", str(self.root), "validate"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("warning: layer-path-unmatched: layer L-FOUND claims vendor/*.py", done.stdout)

    def test_paths_claim_files_directories_and_patterns(self) -> None:
        self.assertTrue(layers.claims("app/core", "app/core/store.py"))
        self.assertTrue(layers.claims("app/core/", "app/core/store.py"))
        self.assertFalse(layers.claims("app/core", "app/corelib/x.py"))
        self.assertTrue(layers.claims("app/cli.py", "app/cli.py"))
        self.assertTrue(layers.claims("app/*.py", "app/core/store.py"))
        self.assertFalse(layers.claims("lib/*.py", "app/lib/x.py"))


class TestDocumentation(unittest.TestCase):
    """AC-T-ARCH-LAYERS-01-05 (inspection, held here so it cannot drift)."""

    def flat(self, name: str) -> str:
        return " ".join((ROOT / name).read_text(encoding="utf-8").split())

    def test_docs_and_installed_guidance_state_how_to_record_derived_and_finding(self) -> None:
        for name in ("docs/GUIDE.md", "docs/SPEC.md", "templates/chronicle/README.md",
                     "templates/chronicle/LAYERS.md"):
            body = self.flat(name)
            with self.subTest(document=name):
                self.assertRegex(body, r"## L-(<id>|[A-Z]+): ")
                self.assertIn("Order", body)
                self.assertIn("Paths", body)
                self.assertRegex(body, r"(?i)derived[^.]*never authority")
                self.assertRegex(body, r"(?i)finding[^.]*not a verdict|finding is information for a reader, never")
                self.assertRegex(body, r"(?i)never (a|an) (validate error|error of validate)"
                                       r"|never a validate error|is never an error of `validate`")


if __name__ == "__main__":
    unittest.main()
