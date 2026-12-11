"""T-CMD-DASHBOARD-01: the /pkr-dashboard workflow opens the dashboard from an agent host.

The workflow is prose with shell steps. These tests run its steps as written in
a project, so a step that starts the wrong command, records nothing, or stops
the wrong process fails here.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_praukron import build_fixture  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".praukron/commands/pkr-dashboard.md"
SERVE = re.compile(r"Serving the dashboard at (http://127\.0\.0\.1:\d+/\?token=[A-Za-z0-9_\-]+)")
STATE = Path(".praukron/runtime/serve")


def flat(text: str) -> str:
    return " ".join(text.split())


def steps() -> dict[str, str]:
    """The workflow's shell steps, by the section they appear in."""
    found: dict[str, str] = {}
    section = ""
    for part in re.split(r"(?m)^(## .*)$", WORKFLOW.read_text(encoding="utf-8")):
        if part.startswith("## "):
            section = part
            continue
        blocks = re.findall(r"```sh\n(.*?)```", part, re.S)
        if blocks:
            found[section] = blocks[0]
    return {
        "serve": found["## No argument: serve and open"],
        "static": found["## `static`"],
        "stop": found["## `stop`"],
    }


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A finished child stays as a zombie until reaped; it is not running.
    state = subprocess.run(["ps", "-p", str(pid), "-o", "stat="], capture_output=True, text=True).stdout
    return bool(state.strip()) and not state.strip().startswith("Z")


@unittest.skipIf(os.name == "nt", "the workflow's shell steps are POSIX")
class WorkflowCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="praukron-cmd-dashboard-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        build_fixture(self.dir)
        (self.dir / ".praukron/praukron").symlink_to(ROOT / ".praukron/praukron")
        # A browser that opens nothing: `--open` hands the page to it.
        self.env = {**os.environ, "BROWSER": "true"}
        self.steps = steps()
        self.addCleanup(self.stop_quietly)

    def sh(self, script: str) -> subprocess.CompletedProcess:
        return subprocess.run(["sh", "-c", script], cwd=self.dir, env=self.env,
                              capture_output=True, text=True, timeout=60)

    def serve(self, extra: str = "") -> str:
        script = self.steps["serve"]
        if extra:
            script = script.replace("--port 0", f"--port 0 {extra}")
        self.assertEqual(self.sh(script).returncode, 0)
        log = self.dir / STATE / "dashboard.log"
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            match = SERVE.search(log.read_text(encoding="utf-8")) if log.exists() else None
            if match:
                return match.group(1)
            if not alive(self.pid()):
                break
            time.sleep(0.1)
        self.fail(f"the server printed no address: {log.read_text(encoding='utf-8') if log.exists() else ''}"
                  f"{self.where()}")

    def where(self) -> str:
        """Where a server that printed nothing is: its state and, on macOS, its stack."""
        pid = str(self.pid())
        seen = subprocess.run(["ps", "-p", pid, "-o", "stat=,etime=,command="],
                              capture_output=True, text=True).stdout.strip()
        stack = ""
        if sys.platform == "darwin" and seen:
            sampled = subprocess.run(["sample", pid, "1"], capture_output=True, text=True, timeout=60).stdout
            stack = "\n".join(line for line in sampled.splitlines() if "Python" in line or "socket" in line
                              or "getaddrinfo" in line or "getnameinfo" in line or "dns" in line.lower())[-4000:]
        return f"\nprocess: {seen or 'exited'}\n{stack}"

    def pid(self) -> int:
        return int((self.dir / STATE / "dashboard.pid").read_text(encoding="utf-8").strip())

    def stop_quietly(self) -> None:
        recorded = self.dir / STATE / "dashboard.pid"
        if recorded.exists():
            try:
                os.kill(int(recorded.read_text(encoding="utf-8").strip()), 15)
            except (ValueError, ProcessLookupError):
                pass


class TestServeByDefault(WorkflowCase):
    """AC-T-CMD-DASHBOARD-01-01."""

    def test_no_argument_serves_on_loopback_and_reports_the_address_token_and_stop(self) -> None:
        serve = self.steps["serve"]
        self.assertIn(".praukron/praukron dashboard --serve --open --port 0", serve)
        url = self.serve()
        self.assertTrue(alive(self.pid()))
        with urllib.request.urlopen(url, timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("<html", response.read().decode("utf-8"))
        # The server runs in the background: the step itself returned.
        self.assertIn("&", serve)
        text = flat(WORKFLOW.read_text(encoding="utf-8"))
        for point in (
            "the address with its token, exactly as printed",
            "listens on 127.0.0.1 only, so the page is reachable only from this machine",
            "do not share the address or the token",
            "`/pkr-dashboard stop` stops the server",
        ):
            with self.subTest(point=point):
                self.assertIn(point, text)


class TestStartsWithoutAddressLookup(unittest.TestCase):
    """AC-T-CMD-DASHBOARD-01-01: the address is printed without a reverse DNS lookup of 127.0.0.1,
    which stalled the server for longer than 30 s on macOS CI runners."""

    def test_binding_the_server_never_looks_up_its_own_name(self) -> None:
        from unittest import mock

        from praukron import serve

        root = Path(tempfile.mkdtemp(prefix="praukron-cmd-bind-"))
        self.addCleanup(shutil.rmtree, root, True)
        build_fixture(root)
        with mock.patch("socket.getfqdn", side_effect=AssertionError("reverse lookup")), \
                mock.patch("socket.gethostbyaddr", side_effect=AssertionError("reverse lookup")):
            server, _, url = serve.make_server(root)
        self.addCleanup(server.server_close)
        self.assertEqual(server.server_name, "127.0.0.1")
        self.assertTrue(url.startswith(f"http://127.0.0.1:{server.server_address[1]}/?token="))


class TestArguments(WorkflowCase):
    """AC-T-CMD-DASHBOARD-01-02."""

    def test_static_renders_and_opens_the_page_without_a_server(self) -> None:
        static = self.steps["static"]
        self.assertNotIn("--serve", static)
        result = self.sh(static)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.dir / ".praukron/compiled/dashboard.html").is_file())
        self.assertIn("--open", static)
        self.assertFalse((self.dir / STATE / "dashboard.pid").exists())

    def test_stop_stops_the_server_this_workflow_started(self) -> None:
        self.serve()
        pid = self.pid()
        result = self.sh(self.steps["stop"])
        self.assertEqual(result.returncode, 0, result.stderr)
        deadline = time.monotonic() + 10
        while alive(pid) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(alive(pid))
        self.assertFalse((self.dir / STATE / "dashboard.pid").exists())

    def test_stop_leaves_an_unrelated_process_alone(self) -> None:
        other = subprocess.Popen(["sleep", "60"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (self.dir / STATE).mkdir(parents=True)
        (self.dir / STATE / "dashboard.pid").write_text(f"{other.pid}\n", encoding="utf-8")
        self.assertEqual(self.sh(self.steps["stop"]).returncode, 0)
        time.sleep(0.3)
        self.assertIsNone(other.poll())
        self.assertIn("Never stop a process found by its name or port", flat(WORKFLOW.read_text(encoding="utf-8")))

    def test_lang_is_passed_to_the_command(self) -> None:
        self.assertIn("`--lang <code>` may follow empty or `static`, and you pass it to the command unchanged",
                      flat(WORKFLOW.read_text(encoding="utf-8")))
        url = self.serve("--lang vi")
        with urllib.request.urlopen(url, timeout=10) as response:
            self.assertIn('<html lang="vi"', response.read().decode("utf-8"))
        command = subprocess.run(["ps", "-p", str(self.pid()), "-o", "command="],
                                 capture_output=True, text=True).stdout
        self.assertIn("--lang vi", command)


class TestInstalled(unittest.TestCase):
    """AC-T-CMD-DASHBOARD-01-03."""

    HOSTS = (".praukron/commands", ".claude/commands", ".opencode/commands")

    def install(self, target: Path) -> None:
        result = subprocess.run(["sh", str(ROOT / "install.sh"), "existing", str(target), "--no-link"],
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])

    @unittest.skipIf(os.name == "nt", "install.sh is POSIX")
    def test_a_new_installation_and_an_upgrade_install_it_for_every_host(self) -> None:
        target = Path(tempfile.mkdtemp(prefix="praukron-cmd-install-"))
        self.addCleanup(shutil.rmtree, target, True)
        self.install(target)
        for host in self.HOSTS:
            with self.subTest(host=host, install="new"):
                self.assertTrue((target / host / "pkr-baseline.md").is_file())
                self.assertEqual((target / host / "pkr-dashboard.md").read_bytes(),
                                 (ROOT / host / "pkr-dashboard.md").read_bytes())
        # An upgrade from a release that did not have it.
        for host in self.HOSTS:
            (target / host / "pkr-dashboard.md").unlink()
        self.install(target)
        for host in self.HOSTS:
            with self.subTest(host=host, install="upgrade"):
                self.assertTrue((target / host / "pkr-dashboard.md").is_file())
        self.assertIn("- `/pkr-dashboard [static|stop]` → `.praukron/commands/pkr-dashboard.md`",
                      (target / "AGENTS.md").read_text(encoding="utf-8"))

    def test_every_host_surface_points_at_the_one_workflow(self) -> None:
        for host in (".claude", ".opencode"):
            with self.subTest(host=host):
                self.assertIn("Follow `.praukron/commands/pkr-dashboard.md`.",
                              (ROOT / host / "commands/pkr-dashboard.md").read_text(encoding="utf-8"))
        self.assertIn("`dashboard`", (ROOT / ".agents/skills/praukron/SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("baseline dashboard help; do", (ROOT / "install.sh").read_text(encoding="utf-8"))

    def test_agents_md_lists_it_within_its_byte_budget(self) -> None:
        from test_write_turns import (ACR_BYTES, AGENTS_BASE_BYTES, AGENTS_BUDGET, BATCH_BYTES, CLOSE_BYTES,
                                      CODE_BYTES, COORDINATOR_MOVED_BYTES, HANDOFF_BYTES)

        agents = (ROOT / "AGENTS.md").read_bytes().replace(b"\r\n", b"\n")
        self.assertIn(b"`/pkr-dashboard [static|stop]` \xe2\x86\x92 `.praukron/commands/pkr-dashboard.md`", agents)
        self.assertLessEqual(len(agents) - AGENTS_BASE_BYTES, AGENTS_BUDGET + ACR_BYTES + BATCH_BYTES + CLOSE_BYTES
                             + CODE_BYTES + HANDOFF_BYTES - COORDINATOR_MOVED_BYTES)


class TestDocumented(unittest.TestCase):
    """AC-T-CMD-DASHBOARD-01-04."""

    def test_readme_and_guide_list_it_with_its_limits(self) -> None:
        for name in ("README.md", "docs/GUIDE.md"):
            text = flat((ROOT / name).read_text(encoding="utf-8"))
            with self.subTest(document=name):
                self.assertIn("| Open the dashboard, served on this machine only | `/pkr-dashboard [static\\|stop]` |",
                              text)
                self.assertIn("so the page is reachable only from this machine", text)
                self.assertIn("do not share the address or the token", text)
                self.assertIn("`/pkr-dashboard stop` stops the server it started", text)


if __name__ == "__main__":
    unittest.main()
