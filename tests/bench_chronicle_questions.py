"""Time the fixed questions and count the tokens of each answer (T-CHRONICLE-INDEX-02).

Not collected by `unittest discover` (the name does not start with `test`).
Run it by hand, once on the sources before a change and once after:

    python tests/bench_chronicle_questions.py --src /tmp/base/src --label before --out before.json
    python tests/bench_chronicle_questions.py --label after --out after.json
    python tests/bench_chronicle_questions.py --render before.json after.json

The questions are the fixed set of `tests/parity_chronicle.py`. The synthetic
chronicles are the ones `tests/bench_chronicle_index.py` generates (every record
invented): one of 2,000 tasks and one ten times its size in bytes. With
`--source`, a `.praukron` folder is copied to a temporary folder and only that
copy is touched; its own task identifiers replace the synthetic ones.

Each answer is the command's standard output, in its own process, so a time
includes starting Python; it is the median of `--runs`. Tokens are counted as
the answer's UTF-8 bytes divided by four, rounded up: a fixed approximation,
the same before and after. Each answer's SHA-256 is kept, so a reader can see
that an answer did not change, not only its size.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bench_chronicle_index as bench  # noqa: E402
from parity_chronicle import QUESTIONS  # noqa: E402

# The parity run adds T-PAR-01 with its writes; a generated chronicle has no
# such task, so its question asks about another task of the same phase.
SYNTHETIC = {"T-PAR-01": "T-P3-03"}


def questions(substitute: dict[str, str]) -> list[tuple[str, ...]]:
    """The fixed set, each identifier replaced where it occurs, longest first."""
    def put(part: str) -> str:
        for old in sorted(substitute, key=len, reverse=True):
            if old in part:
                return part.replace(old, substitute[old])
        return part
    return [tuple(put(part) for part in argv) for argv in QUESTIONS]


def ask(root: Path, argv: tuple[str, ...]) -> tuple[float, bytes]:
    bench.quiet()
    started = time.perf_counter()
    done = subprocess.run([sys.executable, "-c", bench.RUNNER, "-C", str(root), *argv], capture_output=True,
                          env={"PYTHONPATH": str(bench.SOURCE[0]), "PATH": "/usr/bin:/bin"})
    return time.perf_counter() - started, done.stdout.replace(str(root).encode("utf-8"), b"<ROOT>")


def measure(name: str, root: Path, asked: list[tuple[str, ...]], runs: int) -> dict:
    bench.run(root, "compile")
    answers = []
    for argv in asked:
        times, outputs = [], set()
        for _ in range(runs):
            elapsed, out = ask(root, argv)
            times.append(elapsed)
            outputs.add(out)
        if len(outputs) != 1:
            raise SystemExit(f"{' '.join(argv)} answered differently between runs")
        out = outputs.pop()
        answers.append({"argv": list(argv), "seconds": round(statistics.median(times), 3),
                        "bytes": len(out), "tokens": -(-len(out) // 4),
                        "sha256": hashlib.sha256(out).hexdigest()})
    return {"chronicle": name, "authoredBytes": bench.authored_bytes(root), "answers": answers}


def render(before: dict, after: dict) -> str:
    lines = ["| Chronicle | Question | Time before | Time after | Tokens before | Tokens after | Same bytes |",
             "|---|---|---|---|---|---|---|"]
    later = {r["chronicle"]: r for r in after["results"]}
    for result in before["results"]:
        other = later.get(result["chronicle"])
        if other is None:
            continue
        for b, a in zip(result["answers"], other["answers"]):
            lines.append(f"| {result['chronicle']} | `{' '.join(b['argv'])}` | {b['seconds']:.2f} s "
                         f"| {a['seconds']:.2f} s | {b['tokens']:,} | {a['tokens']:,} "
                         f"| {'yes' if a['sha256'] == b['sha256'] else 'NO'} |")
        tb, ta = (sum(x["seconds"] for x in r["answers"]) for r in (result, other))
        kb, ka = (sum(x["tokens"] for x in r["answers"]) for r in (result, other))
        lines.append(f"| {result['chronicle']} | **all {len(result['answers'])}** | {tb:.2f} s | {ta:.2f} s "
                     f"| {kb:,} | {ka:,} | |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--label")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--render", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--tasks", type=int, default=2000)
    parser.add_argument("--source", type=Path, help="a .praukron folder to copy and ask instead")
    parser.add_argument("--ids", type=json.loads, default={},
                        help='with --source, the ids to ask about instead, as JSON {"T-P3-01": "T-1", ...}')
    parser.add_argument("--src", type=Path, help="the praukron sources to time (default: this checkout's)")
    args = parser.parse_args(argv)
    if args.render:
        before, after = (json.loads(p.read_text(encoding="utf-8")) for p in args.render)
        print(render(before, after), end="")
        return 0
    if not (args.label and args.out):
        parser.error("--label and --out are required unless --render is given")
    if args.src:
        bench.SOURCE[0] = args.src.resolve()
    results = []
    with tempfile.TemporaryDirectory() as scratch:
        if args.source:
            root = Path(scratch) / "copy"
            shutil.copytree(args.source, root / ".praukron",
                            ignore=shutil.ignore_patterns("runtime", ".recovery", "compiled", "evidence"))
            results.append(measure("copy", root, questions(args.ids), args.runs))
        else:
            asked = questions(SYNTHETIC)
            small = bench.generate(Path(scratch) / "synthetic", args.tasks)
            results.append(measure("synthetic", small, asked, args.runs))
            size = bench.authored_bytes(small)
            shutil.rmtree(small)
            large = bench.generate(Path(scratch) / "synthetic-x10", args.tasks, bulk=9 * size)
            results.append(measure("synthetic x10", large, asked, 1))
            shutil.rmtree(large)
    report = {"label": args.label, "python": platform.python_version(), "machine": platform.machine(),
              "loadWaits": bench.WAITS, "results": results}
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
