"""Time writes, validate and compile, and size the compiled output (T-CHRONICLE-INDEX-01).

Not collected by `unittest discover` (the name does not start with `test`).
Run it by hand, once on the code before a change and once after:

    python tests/bench_chronicle_index.py --label before --out before.json
    python tests/bench_chronicle_index.py --label after --out after.json
    python tests/bench_chronicle_index.py --source /path/to/.praukron --label after --out copy.json

Two synthetic chronicles are generated, one ten times the other; every record
is invented. With `--source`, a `.praukron` folder is copied to a temporary
folder instead and only that copy is touched. Each command runs in its own
process, so the times include starting Python; each is the median of `--runs`.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
sys.path.insert(0, str(HERE))

import synth_chronicle  # noqa: E402

SOURCE = [SRC]
RUNNER = "import sys; from praukron import cli; sys.exit(cli.main(sys.argv[1:]))"


def generate(root: Path, tasks: int, references: int = 8, bulk: int = 0) -> Path:
    """A synthetic chronicle of about `tasks` tasks and `references` code references each.

    `bulk` adds that many bytes, roughly, of journal entries, decisions, owner
    responses and contract evidence, without adding tasks or references: when this
    was written, compile held a step that grew with tasks times references
    (scope_compare.compiled, since T-PERF-SCOPE-01 linear), so the larger
    chronicle is scaled in its other records."""
    phases = 20
    synth_chronicle.build(root, phases_count=phases, tasks_per_phase=max(1, tasks // phases), pnone_tasks=6)
    authority = root / ".praukron" / "chronicle"
    task_ids = [f"T-P{n}-{k:02d}" for n in range(1, phases + 1) for k in range(1, max(1, tasks // phases) + 1)]
    out = ["# Code references\n"]
    for tid in task_ids:
        for k in range(1, references + 1):
            out.append(f"## CR-{tid}-{k:02d}: reference {k} of {tid}\n- Task: {tid}\n"
                       f"- Path: src/module_{k}/file_{tid.lower()}.py\n- Symbol: Handler{k}.run\n"
                       f"- Kind: method\n- Relation: modifies\n- Scope: observed\n- Verification: unverified\n"
                       f"- Authorization: proposed\n- Source: git_diff\n- Recorded: 2026-10-01 · agent/builder\n")
    (authority / "CODE.md").write_text("\n".join(out), encoding="utf-8")
    if bulk:
        _bulk(authority, bulk)
    return root


def _bulk(authority: Path, size: int) -> None:
    filler = ("Mọi bản ghi ở đây là giả; the text only gives the chronicle its size and says nothing. " * 12).strip()
    quarter = size // 4
    journal, n = [], 0
    while sum(map(len, journal)) < quarter:
        n += 1
        journal.append(f"## 2026-09-{1 + n % 28:02d} — Bulk entry {n}\n- Agent: claude/primary\n- {filler}\n")
    with (authority / "JOURNAL.md").open("a", encoding="utf-8") as handle:
        handle.write("\n" + "\n".join(journal))
    written, n = 0, 1
    while written < quarter:
        n += 1
        text = (f"# ADR-{n:03d}: Bulk decision {n}\n- Date: 2026-01-01\n- Status: ACCEPTED\n- Supersedes: none\n"
                f"- Affects: T-P1-01\n- Context: {filler}\n- Decision: {filler}\n- Consequences: {filler}\n")
        (authority / "ADR" / f"ADR-{n:03d}.md").write_text(text, encoding="utf-8")
        written += len(text.encode("utf-8"))
    responses, n = [], 1000
    while sum(map(len, responses)) < quarter:
        n += 1
        responses.append(f"## R-{n}: T-P1-01 GUIDE\n- By: owner\n- Date: 2026-10-15\n- Via: test\n\n> {filler}\n")
    with (authority / "RESPONSES.md").open("a", encoding="utf-8") as handle:
        handle.write("\n" + "\n".join(responses))
    acceptance = authority / "ACCEPTANCE.md"
    text = acceptance.read_text(encoding="utf-8")
    pad = "  - Evidence: đo tại chỗ"
    times = max(1, quarter // (text.count(pad) * len(filler))) if pad in text else 0
    acceptance.write_text(text.replace(pad, pad + (" " + filler) * times), encoding="utf-8")


def authored_bytes(root: Path) -> int:
    authority = root / ".praukron" / "chronicle"
    return sum(p.stat().st_size for p in authority.rglob("*.md") if p.name != "INDEX.md")


WAITS: list[str] = []


def quiet() -> None:
    """Wait while the one-minute load average is above 12 (the machine's limit)."""
    waited = 0
    while os.getloadavg()[0] > 12:
        time.sleep(30)
        waited += 30
    if waited:
        WAITS.append(f"waited {waited} s for the one-minute load average to fall to 12 or below")


def run(root: Path, *argv: str, stdin: str | None = None) -> float:
    quiet()
    started = time.perf_counter()
    done = subprocess.run([sys.executable, "-c", RUNNER, "-C", str(root), *argv],
                          input=stdin.encode("utf-8") if stdin is not None else None,
                          capture_output=True, env={"PYTHONPATH": str(SOURCE[0]), "PATH": "/usr/bin:/bin"})
    elapsed = time.perf_counter() - started
    if done.returncode != 0:
        raise SystemExit(f"{' '.join(argv)} exited {done.returncode}: "
                         f"{(done.stdout + done.stderr).decode('utf-8', 'replace')[:300]}")
    return elapsed


def measure(name: str, root: Path, runs: int) -> dict:
    compiled = root / ".praukron" / "compiled"
    run(root, "compile")  # warm the file cache; the timed runs follow
    compile_times = [run(root, "compile") for _ in range(runs)]
    validate_times = [run(root, "validate", "--quiet") for _ in range(runs)]
    write_times = []
    for k in range(runs):
        payload = json.dumps({"title": f"Benchmark entry {name} {k}", "body": "Timed structured write."})
        write_times.append(run(root, "journal", "append", "--input", "-", stdin=payload))
    db = compiled / "chronicle.db"
    return {
        "chronicle": name,
        "authoredBytes": authored_bytes(root),
        "compileSeconds": round(statistics.median(compile_times), 3),
        "validateSeconds": round(statistics.median(validate_times), 3),
        "writeSeconds": round(statistics.median(write_times), 3),
        "projectJsonBytes": (compiled / "project.json").stat().st_size,
        "indexBytes": db.stat().st_size if db.is_file() else 0,
    }


def render(reports: list[dict]) -> str:
    """One Markdown table of every measured result, before and after side by side."""
    rows = {}
    for report in reports:
        for result in report["results"]:
            rows.setdefault(result["chronicle"], {})[report["label"]] = result
    head = ("| Chronicle | Authored | Write before | Write after | Validate before | Validate after "
            "| Compile before | Compile after | project.json before | project.json after | chronicle.db after |")
    lines = [head, "|" + "---|" * 11]

    def mb(n: int) -> str:
        return f"{n / 1_000_000:.2f} MB"

    for name, by in rows.items():
        b, a = by.get("before"), by.get("after")
        if not (b and a):
            continue
        lines.append(f"| {name} | {mb(a['authoredBytes'])} | {b['writeSeconds']:.2f} s | {a['writeSeconds']:.2f} s "
                     f"| {b['validateSeconds']:.2f} s | {a['validateSeconds']:.2f} s | {b['compileSeconds']:.2f} s "
                     f"| {a['compileSeconds']:.2f} s | {mb(b['projectJsonBytes'])} | {mb(a['projectJsonBytes'])} "
                     f"| {mb(a['indexBytes'])} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--render", type=Path, nargs="+", help="print the table of these result files")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tasks", type=int, default=2000, help="tasks in the smaller synthetic chronicle")
    parser.add_argument("--source", type=Path, help="a .praukron folder to copy and time instead")
    parser.add_argument("--src", type=Path, help="the praukron sources to time (default: this checkout's)")
    args = parser.parse_args(argv)
    if args.render:
        print(render([json.loads(p.read_text(encoding="utf-8")) for p in args.render]), end="")
        return 0
    if not (args.label and args.out):
        parser.error("--label and --out are required unless --render is given")
    if args.src:
        SOURCE[0] = args.src.resolve()
    results = []
    with tempfile.TemporaryDirectory() as scratch:
        if args.source:
            root = Path(scratch) / "copy"
            shutil.copytree(args.source, root / ".praukron",
                            ignore=shutil.ignore_patterns("runtime", ".recovery", "compiled", "evidence"))
            results.append(measure("copy", root, args.runs))
        else:
            small = generate(Path(scratch) / "synthetic", args.tasks)
            results.append(measure("synthetic", small, args.runs))
            size = authored_bytes(small)
            shutil.rmtree(small)
            large = generate(Path(scratch) / "synthetic-x10", args.tasks, bulk=9 * size)
            results.append(measure("synthetic x10", large, 1))
            shutil.rmtree(large)
    report = {"label": args.label, "python": platform.python_version(), "machine": platform.machine(),
              "loadWaits": WAITS, "results": results}
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
