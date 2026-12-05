"""scripts/changelog.py: fragments assemble into CHANGELOG.md."""
import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCRIPT = os.path.join(REPO, "scripts", "changelog.py")
spec = importlib.util.spec_from_file_location("changelog_tool", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

BASE = (
    "# Changelog\n\nIntro.\n\n## Unreleased\n\n- Old bullet\n  continued.\n\n"
    "## 1.0.0 — 2026-01-01\n\n- First\n"
)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name
        os.mkdir(os.path.join(self.root, "changelog.d"))

    def write(self, rel, data):
        with open(os.path.join(self.root, rel), "wb") as f:
            f.write(data.encode("utf-8") if isinstance(data, str) else data)

    def read(self, rel):
        with open(os.path.join(self.root, rel), "rb") as f:
            return f.read()

    def frags(self):
        return sorted(os.listdir(os.path.join(self.root, "changelog.d")))


class Assemble(Fixture):
    def test_orders_by_task_id_and_removes_fragments(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-B-02.md", "- Second\n")
        self.write("changelog.d/T-A-01.md", "- First\n  more\n")
        self.write("changelog.d/README.md", "# not assembled\n")
        done = tool.assemble("2.1.0", "2026-11-01", self.root)
        self.assertEqual(done, ["T-A-01.md", "T-B-02.md"])
        self.assertEqual(self.frags(), ["README.md"])
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# Changelog\n\nIntro.\n\n## 2.1.0 — 2026-11-01\n\n- Old bullet\n  continued.\n"
            "- First\n  more\n- Second\n\n## 1.0.0 — 2026-01-01\n\n- First\n",
        )

    def test_crlf_preserved(self):
        self.write("CHANGELOG.md", BASE.replace("\n", "\r\n"))
        self.write("changelog.d/T-A-01.md", "- New\n")  # LF fragment
        tool.assemble("2.1.0", "2026-11-01", self.root)
        out = self.read("CHANGELOG.md")
        self.assertNotIn(b"\n", out.replace(b"\r\n", b""))
        self.assertIn(b"- New\r\n\r\n## 1.0.0", out)

    def test_lf_stays_lf_for_crlf_fragment(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-A-01.md", "- New\r\n")
        tool.assemble("2.1.0", "2026-11-01", self.root)
        self.assertNotIn(b"\r", self.read("CHANGELOG.md"))

    def test_existing_text_kept_byte_for_byte(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.1.0", "2026-11-01", self.root)
        out = self.read("CHANGELOG.md").decode()
        self.assertTrue(out.startswith("# Changelog\n\nIntro.\n\n## 2.1.0"))
        self.assertIn("\n\n- Old bullet\n  continued.\n- New\n\n", out)
        self.assertTrue(out.endswith("## 1.0.0 — 2026-01-01\n\n- First\n"))

    def test_creates_section_without_unreleased(self):
        self.write("CHANGELOG.md", BASE.replace("Unreleased", "0.9.0 — 2025-12-01"))
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.1.0", "2026-11-01", self.root)
        out = self.read("CHANGELOG.md").decode()
        self.assertIn("Intro.\n\n## 2.1.0 — 2026-11-01\n\n- New\n\n## 0.9.0", out)

    def test_empty_unreleased(self):
        self.write("CHANGELOG.md", "# C\n\n## Unreleased\n\n## 1.0.0\n\n- x\n")
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.0.0", "d", self.root)
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# C\n\n## 2.0.0 — d\n\n- New\n\n## 1.0.0\n\n- x\n",
        )

    def test_inserts_before_subsections(self):
        self.write("CHANGELOG.md", "# C\n\n## Unreleased\n\n- a\n\n### Notes\n\ntext\n")
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.0.0", "d", self.root)
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# C\n\n## 2.0.0 — d\n\n- a\n- New\n\n### Notes\n\ntext\n",
        )


    def test_existing_version_gets_fragments_and_unreleased_untouched(self):
        text = (
            "# C\n\n## Unreleased\n\n- pending\n\n"
            "## 2.0.0 — 2026-10-01\n\n- shipped\n\n## 1.0.0\n\n- x\n"
        )
        self.write("CHANGELOG.md", text)
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.0.0", "2026-10-16", self.root)
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# C\n\n## Unreleased\n\n- pending\n\n"
            "## 2.0.0 — 2026-10-01\n\n- shipped\n- New\n\n## 1.0.0\n\n- x\n",
        )


class Headed(Fixture):
    """A `.breaking.md` or `.deprecated.md` fragment goes under its own heading."""

    def test_breaking_and_deprecated_get_their_own_headings(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-A-01.md", "- Plain\n")
        self.write("changelog.d/T-A-01.deprecated.md", "- `old` is deprecated; use `new`.\n")
        self.write("changelog.d/T-B-02.breaking.md", "- `gone` is removed.\n  No alias.\n")
        done = tool.assemble("2.1.0", "2026-11-01", self.root)
        self.assertEqual(done, ["T-A-01.deprecated.md", "T-A-01.md", "T-B-02.breaking.md"])
        self.assertEqual(self.frags(), [])
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# Changelog\n\nIntro.\n\n## 2.1.0 — 2026-11-01\n\n- Old bullet\n  continued.\n- Plain\n\n"
            "### Breaking changes\n\n- `gone` is removed.\n  No alias.\n\n"
            "### Deprecated\n\n- `old` is deprecated; use `new`.\n\n## 1.0.0 — 2026-01-01\n\n- First\n",
        )

    def test_an_existing_heading_is_extended_not_repeated(self):
        self.write("CHANGELOG.md", "# C\n\n## Unreleased\n\n- a\n\n### Deprecated\n\n- earlier\n\n## 1.0.0\n\n- x\n")
        self.write("changelog.d/T-A-01.deprecated.md", "- later\n")
        tool.assemble("2.0.0", "d", self.root)
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# C\n\n## 2.0.0 — d\n\n- a\n\n### Deprecated\n\n- earlier\n- later\n\n## 1.0.0\n\n- x\n",
        )

    def test_only_headed_fragments_in_a_new_section(self):
        self.write("CHANGELOG.md", "# C\n\n## 1.0.0\n\n- x\n")
        self.write("changelog.d/T-A-01.breaking.md", "- gone\n")
        tool.assemble("2.0.0", "d", self.root)
        self.assertEqual(
            self.read("CHANGELOG.md").decode(),
            "# C\n\n## 2.0.0 — d\n\n### Breaking changes\n\n- gone\n\n## 1.0.0\n\n- x\n",
        )

    def test_crlf_kept_under_a_heading(self):
        self.write("CHANGELOG.md", BASE.replace("\n", "\r\n"))
        self.write("changelog.d/T-A-01.breaking.md", "- gone\n")
        tool.assemble("2.1.0", "d", self.root)
        out = self.read("CHANGELOG.md")
        self.assertNotIn(b"\n", out.replace(b"\r\n", b""))
        self.assertIn(b"### Breaking changes\r\n\r\n- gone\r\n\r\n## 1.0.0", out)


class Refusal(Fixture):
    def check_refused(self, bad):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-A-01.md", "- Good\n")
        self.write("changelog.d/T-B-02.md", bad)
        before = {n: self.read("changelog.d/" + n) for n in self.frags()}
        with self.assertRaises(tool.Refusal):
            tool.assemble("2.1.0", "2026-11-01", self.root)
        self.assertEqual(self.read("CHANGELOG.md").decode(), BASE)
        self.assertEqual(
            {n: self.read("changelog.d/" + n) for n in self.frags()}, before
        )

    def test_no_bullet(self):
        self.check_refused("just prose\n")

    def test_empty(self):
        self.check_refused("\n")

    def test_heading_inside(self):
        self.check_refused("- ok\n\n## Sneaky\n")

    def test_indented_heading_inside(self):
        for pad in (" ", "   ", "    ", "\t"):
            with self.subTest(pad=repr(pad)):
                self.check_refused("- Good\n\n%s## Sneaky heading\n" % pad)

    def test_cli_exit_code(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-B-02.md", "prose\n")
        self.assertEqual(
            tool.main(["assemble", "2.1.0", "d", "--root", self.root]), 1
        )
        self.assertEqual(self.read("CHANGELOG.md").decode(), BASE)


class Idempotent(Fixture):
    def test_no_fragments_changes_nothing(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/README.md", "# r\n")
        self.assertEqual(tool.assemble("2.1.0", "d", self.root), [])
        self.assertEqual(self.read("CHANGELOG.md").decode(), BASE)

    def test_rerun_after_assembly(self):
        self.write("CHANGELOG.md", BASE)
        self.write("changelog.d/T-A-01.md", "- New\n")
        tool.assemble("2.1.0", "d", self.root)
        once = self.read("CHANGELOG.md")
        tool.assemble("2.1.0", "d", self.root)
        self.assertEqual(self.read("CHANGELOG.md"), once)


class Repository(unittest.TestCase):
    """The fragments waiting in this repository can be assembled at release."""

    def test_pending_fragments_are_well_formed_and_named_for_a_task(self):
        directory = os.path.join(REPO, "changelog.d")
        for name in sorted(os.listdir(directory)):
            if name == "README.md":
                continue
            with self.subTest(fragment=name):
                self.assertRegex(name, r"^T-[A-Za-z0-9]+(-[A-Za-z0-9]+)*(\.breaking|\.deprecated)?\.md$")
                tool.read_fragment(os.path.join(directory, name))


class Docs(unittest.TestCase):
    def test_contributing_describes_fragments(self):
        with open(os.path.join(REPO, "CONTRIBUTING.md"), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("changelog.d/", text)
        self.assertIn("scripts/changelog.py assemble", text)
        self.assertTrue(os.path.exists(os.path.join(REPO, "changelog.d", "README.md")))


if __name__ == "__main__":
    unittest.main()
