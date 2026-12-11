#!/usr/bin/env python3
"""Decide whether a pull request changes documentation only, and check its links.

CI uses this to give a documentation-only pull request one light job instead
of the full platform matrix. Standard library only.

    git diff --name-only BASE...HEAD | python3 scripts/ci_docs.py classify
        prints "true" when every changed file is documentation, else "false"

    python3 scripts/ci_docs.py links FILE...
        checks every relative link in the given Markdown files; exits 1 and
        lists each link whose target does not exist
"""

import re
import sys
from pathlib import Path

# Files that are Markdown but are installed into users' repositories or read
# by agents as instructions. A change to any of them runs the full matrix.
EXCLUDED_FILES = ("AGENTS.md",)
EXCLUDED_DIRS = (
    "templates/",
    ".praukron/",
    ".claude/",
    ".opencode/",
    ".agents/",
    "vendor/",
    "src/",
    "tests/",
    ".github/",
)


def is_documentation(path: str) -> bool:
    """True when a changed path is documentation that cannot change behaviour."""
    path = path.strip().replace("\\", "/")
    if path in EXCLUDED_FILES or path.startswith(EXCLUDED_DIRS):
        return False
    if path.startswith(("docs/", "changelog.d/")):
        return True
    return path.endswith(".md")


def documentation_only(paths) -> bool:
    """True when there is at least one changed path and every one is documentation."""
    paths = [p for p in (p.strip() for p in paths) if p]
    return bool(paths) and all(is_documentation(p) for p in paths)


_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE = re.compile(r"`[^`]*`")
_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_REFERENCE = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?([^\s>]+)>?")
_HTML = re.compile(r"""\b(?:src|href)\s*=\s*["']([^"']+)["']""")
_EXTERNAL = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|#)")


def relative_links(text: str):
    """Yield (line number, target) for each relative link outside code."""
    in_fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        line = _INLINE_CODE.sub("", line)
        targets = _LINK.findall(line) + _HTML.findall(line)
        reference = _REFERENCE.match(line)
        if reference:
            targets.append(reference.group(1))
        for target in targets:
            if not _EXTERNAL.match(target):
                yield number, target


def broken_links(path: Path):
    """The relative links of one Markdown file whose target does not exist."""
    broken = []
    for number, target in relative_links(path.read_text(encoding="utf-8")):
        local = target.split("#", 1)[0].split("?", 1)[0]
        if local and not (path.parent / local).exists():
            broken.append(f"{path}:{number}: {target}")
    return broken


def main(argv) -> int:
    if len(argv) >= 1 and argv[0] == "classify":
        print("true" if documentation_only(sys.stdin.read().splitlines()) else "false")
        return 0
    if len(argv) >= 1 and argv[0] == "links":
        broken = []
        checked = 0
        for name in argv[1:]:
            path = Path(name)
            if path.suffix == ".md" and path.is_file():
                checked += 1
                broken.extend(broken_links(path))
        for line in broken:
            print(line)
        print(f"{checked} Markdown files checked, {len(broken)} broken relative links")
        return 1 if broken else 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
