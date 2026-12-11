"""A fixed set of structured writes and questions, run on a synthetic chronicle.

The set was recorded before the chronicle index existed, on the code it was
added to, and stored in `tests/data/index-parity-baseline.json`. Every later
run must give the same chronicle bytes after each write and the same answer to
each question, and the same dashboard page, byte for byte: the index changes what compile writes beside the
chronicle, never the write commands or how `context`, `retrieve` and `explain`
choose and print records.

Not collected by `unittest discover` on its own (the name does not start with
`test`); `test_chronicle_index_parity.py` runs it. To record the baseline again,
which only a reviewed change to the commands themselves may do:

    python tests/parity_chronicle.py --record
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import gc
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import synth_chronicle  # noqa: E402
from clock import fixed_today  # noqa: E402

BASELINE = HERE / "data" / "index-parity-baseline.json"
DAY = dt.date(2026, 10, 31)
ZERO = "0" * 16

QUESTIONS = (
    ("context",),
    ("context", "T-P3-01"),
    ("context", "T-PAR-01"),
    ("context", "T-OPS-03"),
    ("retrieve", "why is T-P3-02 blocked?"),
    ("retrieve", "T-PAR-01"),
    ("retrieve", "ADR-001"),
    ("retrieve", "--json", "what is the simple thing?"),
    ("retrieve", "AC-T-P2-01-01"),
    ("explain", "T-P3-01"),
    ("explain", "T-PAR-01"),
    ("explain", "--json", "T-P2-03"),
    ("status",),
)


def _cli(root: Path, *argv: str, stdin: str | None = None) -> tuple[int, str]:
    from praukron import cli

    out, err = io.StringIO(), io.StringIO()
    old_stdin = sys.stdin
    try:
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(["-C", str(root), *argv])
            except SystemExit as stop:
                code = stop.code if isinstance(stop.code, int) else 1
    finally:
        sys.stdin = old_stdin
    return code, (out.getvalue() + err.getvalue()).replace(str(root), "<ROOT>")


def _revision(root: Path, file: str, anchor: str) -> str:
    from praukron.model import Source
    from praukron.mutate import WriteError, record_revision

    try:
        return record_revision(root, Source(file, anchor))
    except WriteError:
        return ZERO


def _generated(data: bytes) -> bytes:
    """A generated text file with this system's line ending read as `\n`.

    Compile writes INDEX.md, and the dashboard its page, as text, so Windows
    stores each line ending as `\r\n`. Nothing else is changed, and where the
    line ending is `\n` the bytes are compared as they are."""
    return data.replace(os.linesep.encode("ascii"), b"\n")


def _unversioned(data: bytes) -> bytes:
    """A generated file with the release that generated it left out.

    INDEX.md and the dashboard page name the version of praukron that wrote
    them, which every release changes; the baseline compares what they say,
    not which release said it."""
    from praukron import layout

    return data.replace(layout.version().encode("ascii"), b"<version>")


def _chronicle(root: Path) -> dict[str, str]:
    # Every authored file byte for byte; only the generated INDEX.md is read as text,
    # without the version that generated it.
    authority = root / ".praukron" / "chronicle"
    found = {}
    for file in sorted(authority.rglob("*")):
        if file.is_file():
            name = file.relative_to(authority).as_posix()
            data = file.read_bytes()
            found[name] = hashlib.sha256(_unversioned(_generated(data)) if name == "INDEX.md" else data).hexdigest()
    return found


def _writes(root: Path):
    """Each write as (name, argv, payload); payloads read revisions just in time."""
    criteria = [
        {"text": "Given a parity run, When it writes, Then the bytes match.", "class": "TEST"},
        {"text": "Given a question, When it is asked, Then the answer matches.", "class": "TEST"},
    ]
    yield "task add", ("task", "add"), lambda: {
        "id": "T-PAR-01", "title": "Parity of writes", "module": "M-P3", "domain": "execution",
        "dependencies": ["T-P3-01"], "contract": {"id": "AC-T-PAR-01", "title": "Parity", "criteria": criteria}}
    yield "second task add", ("task", "add"), lambda: {
        "id": "T-PAR-02", "title": "Parity of questions", "module": "M-P3", "domain": "execution",
        "dependencies": [], "contract": {"id": "AC-T-PAR-02", "title": "Questions", "criteria": criteria[1:]}}
    yield "refused task add", ("task", "add"), lambda: {
        "id": "T-PAR-03", "title": "No contract", "module": "M-P3", "domain": "execution", "dependencies": []}
    yield "claim", ("task", "update"), lambda: {
        "id": "T-PAR-01", "expectRevision": _revision(root, "TASKS.md", "T-PAR-01"),
        "set": {"status": "WIP", "owner": "agent", "claimed": DAY.isoformat()}}
    yield "criterion set", ("criterion", "set"), lambda: {
        "criterion": "AC-T-PAR-01-01", "state": "PASS", "evidence": "the parity test passes",
        "expectRevision": _revision(root, "ACCEPTANCE.md", "AC-T-PAR-01")}
    yield "stale criterion set", ("criterion", "set"), lambda: {
        "criterion": "AC-T-PAR-01-02", "state": "PASS", "expectRevision": "1" * 16}
    yield "acr add", ("acr", "add"), lambda: {
        "task": "T-PAR-01", "criterion": "AC-T-PAR-01-02",
        "proposed": "Given a question, When it is asked twice, Then both answers match.",
        "reason": "Repeat the question."}
    yield "module update", ("module", "update"), lambda: {
        "id": "M-P3", "expectRevision": _revision(root, "MODULES.md", "M-P3"),
        "set": {"notes": "Parity work lives here."}}
    yield "journal append", ("journal", "append"), lambda: {
        "title": "Parity run", "body": "Recorded the writes.\n\nNext: ask the questions."}
    yield "handoff set", ("handoff", "set"), lambda: {"title": "Parity", "body": "Next: compare.", "at": "2026-10-31 12:00"}
    yield "batch", ("batch", "apply"), lambda: {"operations": [
        {"op": "criterion set", "criterion": "AC-T-PAR-02-01", "state": "FAIL", "evidence": "not yet",
         "expectRevision": _revision(root, "ACCEPTANCE.md", "AC-T-PAR-02")},
        {"op": "task update", "id": "T-PAR-02", "expectRevision": _revision(root, "TASKS.md", "T-PAR-02"),
         "set": {"status": "WIP", "owner": "agent", "claimed": DAY.isoformat()}},
        {"op": "journal append", "title": "Parity batch", "body": "Two operations at once."}]}


def run() -> dict:
    """Every write's reply and chronicle digest, then every question's answer."""
    results: dict = {"writes": [], "questions": []}
    # Each reply below is the command's own output and error stream. Objects an
    # earlier test left behind are collected first, so a warning Python prints
    # when it frees one of them cannot land in a reply.
    gc.collect()
    # The page names the search step this machine would answer from (ripgrep
    # where `rg` is installed, a Python scan otherwise); every run here answers
    # as a machine without ripgrep, so the bytes do not depend on the machine.
    with tempfile.TemporaryDirectory() as scratch, fixed_today(DAY), \
            mock.patch("praukron.search.ripgrep", lambda: None):
        root = synth_chronicle.build(Path(scratch) / "parity", phases_count=3, tasks_per_phase=4,
                                     pnone_tasks=3)
        code, out = _cli(root, "compile")
        results["compile"] = {"code": code, "chronicle": _chronicle(root)}
        for name, argv, payload in _writes(root):
            code, out = _cli(root, *argv, "--input", "-", stdin=json.dumps(payload(), ensure_ascii=False))
            results["writes"].append({"name": name, "code": code, "output": out, "chronicle": _chronicle(root)})
        for argv in QUESTIONS:
            code, out = _cli(root, *argv)
            results["questions"].append({"argv": list(argv), "code": code, "output": out})
        code, out = _cli(root, "dashboard")
        page = _unversioned(_generated((root / ".praukron" / "compiled" / "dashboard.html").read_bytes()))
        # The reply names the page with this system's path separator.
        results["dashboard"] = {"code": code, "output": out.replace(os.sep, "/"),
                                "sha256": hashlib.sha256(page).hexdigest(),
                                "bytes": len(page)}
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", action="store_true", help="write the baseline from this code")
    args = parser.parse_args(argv)
    results = run()
    if args.record:
        BASELINE.write_text(json.dumps(results, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"Recorded {BASELINE}")
        return 0
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    print("same" if baseline == results else "DIFFERENT")
    return 0 if baseline == results else 1


if __name__ == "__main__":
    raise SystemExit(main())
