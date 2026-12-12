#!/usr/bin/env python3
"""Choose the CI tier of a run: documentation only, light, or the full matrix.

CI runs in two tiers. A pull request gets one Ubuntu job unless it touches code
whose behaviour depends on the platform; the full matrix runs once for a batch,
on the integration branch, and again on main and on a release. Standard
library only.

    git diff --name-only --no-renames BASE...HEAD |
        python3 scripts/ci_tier.py --event pull_request --head-ref BRANCH

prints two lines in the form of a GitHub Actions output file:

    tier=docs|light|full
    reason=<why, in one line>
"""

import argparse
import sys
from fnmatch import fnmatchcase
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ci_docs import documentation_only, is_documentation  # noqa: E402

# An integration branch holds a batch of reviewed pull requests. The same
# pattern is in the `push` trigger of .github/workflows/ci.yml.
INTEGRATION_BRANCHES = "integration/**"

# A pull request that changes this file is a release.
RELEASE_FILE = "VERSION"

# The one list of platform-sensitive areas: a pull request that touches any of
# these runs the full matrix itself, because Linux on one Python cannot show
# the defects they cause. The matrix has found unclosed SQLite connections and
# CRLF on Windows, and a stalled name lookup on macOS, in changes that passed
# elsewhere. Each area names its code and the tests of that code. `*` also
# matches `/`. tests/test_ci_tier.py fails when a runtime module starts to use
# SQLite, sockets, processes, ctypes, or file locks, links and removals and is
# not here, or when the graph workflow lists a path that is not here.
SENSITIVE_AREAS = {
    # Built per platform and loaded through ctypes; the modules that call it.
    "native library": (
        "native/*",
        "src/praukron/engine.py",
        "src/praukron/codemap.py",
        "src/praukron/impact.py",
        "src/praukron/search.py",
        "src/praukron/scope.py",
        "src/praukron/symbols.py",
        "tests/test_engine*.py",
        "tests/test_symbols*.py",
    ),
    # Sockets, name lookup and browser opening differ on each system.
    "dashboard server": (
        "src/praukron/serve.py",
        "tests/test_serve.py",
        "tests/test_cmd_dashboard.py",
    ),
    # Windows refuses to replace or delete a database that is still open.
    "SQLite": (
        "src/praukron/chronicle_index.py",
        "src/praukron/sources.py",
        "tests/test_chronicle_index*.py",
        "tests/test_sources.py",
    ),
    # Locks, atomic replacement, links, letter case, line endings, child
    # processes and liveness checks.
    "file system and processes": (
        ".gitattributes",
        "src/praukron/acr.py",
        "src/praukron/archive.py",
        "src/praukron/archive_recovery.py",
        "src/praukron/authority.py",
        "src/praukron/codegraph.py",
        "src/praukron/criterion.py",
        "src/praukron/migrate.py",
        "src/praukron/mutate.py",
        "src/praukron/preflight.py",
        "src/praukron/respond.py",
        "src/praukron/snapshot.py",
        "src/praukron/validate.py",
        "tests/test_archive*.py",
        "tests/test_preflight.py",
        "tests/test_respond.py",
        # The scope tests that run Git. A new tests/test_scope*.py goes here or
        # in LIGHT_SCOPE_TESTS of tests/test_ci_tier.py.
        "tests/test_scope_attribution.py",
        "tests/test_scope_capture.py",
        "tests/test_scope_reflog.py",
        "tests/test_scope_symbols.py",
    ),
    # Shell tools differ between systems; the launchers start Python on each.
    "installer": (
        "install.sh",
        "tests/install.sh",
        "templates/*",
        ".praukron/praukron",
        ".praukron/praukron.cmd",
    ),
    # A change to CI is proved by the CI it changes.
    "CI": (
        ".github/*",
        "scripts/ci_*.py",
        "tests/test_ci_*.py",
    ),
}


def sensitive_area(path: str):
    """The name of the platform-sensitive area a changed path is in, or None."""
    for area, patterns in SENSITIVE_AREAS.items():
        if any(fnmatchcase(path, pattern) for pattern in patterns):
            return area
    return None


def classify(event: str, head_ref: str, paths) -> tuple:
    """(tier, reason) for one CI run. Anything not understood runs the full matrix."""
    paths = [p for p in (p.strip() for p in paths) if p]
    if event != "pull_request":
        return "full", f"a {event or 'unknown'} event always runs the full matrix"
    if fnmatchcase(head_ref, INTEGRATION_BRANCHES):
        return "full", "the pull request comes from an integration branch"
    if not paths:
        return "full", "no changed file was found"
    if RELEASE_FILE in paths:
        return "full", f"a release pull request: it changes {RELEASE_FILE}"
    if documentation_only(paths):
        return "docs", "only documentation changed"
    for path in paths:
        if path.startswith('"'):  # git quotes a name with special characters
            return "full", f"a file name git had to quote: {path}"
        area = sensitive_area(path)
        if area and not is_documentation(path):
            return "full", f"{path} is in a platform-sensitive area: {area}"
    return "light", "no changed file is in a platform-sensitive area"


def main(argv) -> int:
    parser = argparse.ArgumentParser(description="Choose the CI tier from the changed files on standard input.")
    parser.add_argument("--event", required=True, help="the GitHub event name")
    parser.add_argument("--head-ref", default="", help="the pull request's source branch")
    args = parser.parse_args(argv)
    tier, reason = classify(args.event, args.head_ref, sys.stdin.read().splitlines())
    print(f"tier={tier}")
    print(f"reason={reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
