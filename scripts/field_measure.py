#!/usr/bin/env python3
"""Measure Praukron on repositories that use it (T-FIELD-MEASURE-01).

A repository tool, not part of the installed product. Standard library only.

    python3 scripts/field_measure.py collect --label A --source <repo> \\
        --installer <praukron 4.7.0 tree> --workdir <temp dir> --raw <dir> \\
        [--history <git url or path>]
    python3 scripts/field_measure.py report --raw <dir> [--out <dir>] [--check]

`collect` never writes to the source repository. It copies it into the work
directory (`git clone --local --no-hardlinks` plus the on-disk chronicle, or
`rsync` when the source has no usable git directory), installs the given
Praukron tree into the copy with that tree's own installer, measures the copy
and writes `raw/<label>.json`. The raw file holds numbers and the label only:
task ids are replaced by ordinals, and no record text is kept.

`report` reads only the raw files and writes `figures.json` and
`figures.md`. With `--check` it recomputes the figures and compares them with
the stored `figures.json`, exiting 1 on any difference: every published figure
is reproducible from the raw outputs.

Tokens are approximated as UTF-8 bytes divided by 4, rounded up.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

SCHEMA = 1
SAMPLE_SIZE = 5
RUNS = 3
TOKEN_RULE = "ceil(utf-8 bytes / 4)"
RSYNC_EXCLUDES = ("node_modules", ".next", "out", "build", "dist", "coverage",
                  ".git", ".turbo", ".vercel", ".cache")
STATUSES = ("TODO", "WIP", "DONE", "BLOCKED", "WITHDRAWN")
OPEN_AGAIN = ("TODO", "WIP", "BLOCKED")


def tokens(byte_count: int) -> int:
    return -(-byte_count // 4)


# --- chronicle parsing -------------------------------------------------------

TASK_HEADING = re.compile(r"^## (?P<id>[A-Za-z][\w.-]*-[\w.-]+)\s*(?::|—|$)", re.M)
CONTRACT_HEADING = re.compile(r"^## (?P<id>AC-[\w.-]+)", re.M)
ACR_HEADING = re.compile(r"^#{2,3} (?P<id>ACR-\d+)", re.M)
BRIEF_HEADING = re.compile(r"^## (?P<id>BR-[\w.-]+)", re.M)
ANY_H2 = re.compile(r"^#{2,3} ", re.M)
FIELD = r"^- {name}:\s*(?P<value>.+?)\s*$"
CRITERION = re.compile(r"^- `(?P<id>AC-[\w.-]+)`(?P<body>.*?)(?=^- |^#|\Z)", re.M | re.S)
STATE = re.compile(r"`(PASS|FAIL|NOT_RUN)`")


def _field(section: str, name: str) -> str | None:
    found = re.search(FIELD.format(name=re.escape(name)), section, re.M)
    return found.group("value") if found else None


def _sections(text: str, heading: re.Pattern) -> list[tuple[str, str]]:
    """(id, body) for each heading matched, the body running to the next heading."""
    starts = [m for m in heading.finditer(text)]
    result = []
    for match in starts:
        nxt = ANY_H2.search(text, match.end())
        result.append((match.group("id"), text[match.end():nxt.start() if nxt else len(text)]))
    return result


def parse_tasks(text: str) -> dict[str, dict]:
    tasks = {}
    for task_id, body in _sections(text, TASK_HEADING):
        status = _field(body, "Status")
        if status is None:
            continue
        status = status.split()[0].strip("`*")
        tasks[task_id] = {"status": status, "contract": (_field(body, "AC") or "").strip("`") or None}
    return tasks


def parse_criteria(text: str) -> dict[str, tuple[str, str]]:
    """criterion id -> (contract id, state)."""
    criteria = {}
    for contract_id, body in _sections(text, CONTRACT_HEADING):
        for found in CRITERION.finditer(body):
            states = STATE.findall(found.group("body"))
            if states:
                criteria[found.group("id")] = (contract_id, states[-1])
    return criteria


def parse_acrs(text: str) -> list[str | None]:
    """The task each Acceptance Change Request names (None when it names none)."""
    result = []
    for _, body in _sections(text, ACR_HEADING):
        task = _field(body, "Task")
        result.append(task.strip("`") if task else None)
    return result


def parse_briefs(text: str) -> list[tuple[str | None, int | None]]:
    """(task, review rounds) per brief; rounds None when the brief records none."""
    result = []
    for _, body in _sections(text, BRIEF_HEADING):
        task = _field(body, "Task")
        rounds = _field(body, "Review round")
        number = re.match(r"\d+", rounds) if rounds else None
        result.append((task.strip("`") if task else None, int(number.group()) if number else None))
    return result


def chronicle_files(chronicle: Path, name: str) -> list[Path]:
    files = [chronicle / name] if (chronicle / name).is_file() else []
    archive = chronicle / "archive"
    if archive.is_dir():
        files += sorted(p for p in archive.glob(f"*/{name}") if p.is_file())
    return files


def read_all(chronicle: Path, name: str) -> list[str]:
    return [p.read_text(encoding="utf-8", errors="replace") for p in chronicle_files(chronicle, name)]


# --- history -------------------------------------------------------------------

HISTORY_PATH = re.compile(
    r"^(?:\.?praukron/chronicle/|\.?prokron/chronicle/|chronicle/|\.?prokron/|prokron/)"
    r"(?:archive/[^/]+/)?(?P<name>ACCEPTANCE|TASKS)\.md$")


def _git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, check=True).stdout


def history(repo: Path) -> dict:
    """The sequence of states each criterion and task took, oldest first, from git."""
    # HEAD's first-parent line only: commits on other branches are not the
    # chronicle's own past, and interleaving them would invent state changes.
    commits = _git(repo, "log", "--reverse", "--format=%H", "--first-parent", "HEAD",
                   "--", "*ACCEPTANCE.md", "*TASKS.md").decode().split()
    criteria_seen: dict[str, list[str]] = {}
    tasks_seen: dict[str, list[str]] = {}
    for commit in commits:
        names = _git(repo, "ls-tree", "-r", "--name-only", commit).decode("utf-8", "replace").splitlines()
        wanted = [n for n in names if HISTORY_PATH.match(n)]
        if not wanted:
            continue
        blob = _git(repo, "cat-file", "--batch", data="".join(f"{commit}:{n}\n" for n in wanted).encode())
        texts = _split_batch(blob)
        crit: dict[str, str] = {}
        task: dict[str, str] = {}
        for name, text in zip(wanted, texts):
            if HISTORY_PATH.match(name).group("name") == "ACCEPTANCE":
                crit.update({cid: state for cid, (_, state) in parse_criteria(text).items()})
            else:
                task.update({tid: rec["status"] for tid, rec in parse_tasks(text).items()})
        for cid, state in crit.items():
            seq = criteria_seen.setdefault(cid, [])
            if not seq or seq[-1] != state:
                seq.append(state)
        for tid, status in task.items():
            seq = tasks_seen.setdefault(tid, [])
            if not seq or seq[-1] != status:
                seq.append(status)
    return {"commits": len(commits), "criteria": criteria_seen, "tasks": tasks_seen}


def _split_batch(blob: bytes) -> list[str]:
    texts, pos = [], 0
    while pos < len(blob):
        header_end = blob.index(b"\n", pos)
        header = blob[pos:header_end].split()
        if header[-1] == b"missing":
            texts.append("")
            pos = header_end + 1
            continue
        size = int(header[2])
        texts.append(blob[header_end + 1:header_end + 1 + size].decode("utf-8", "replace"))
        pos = header_end + 1 + size + 1
    return texts


def failed_then_passed(sequence: list[str]) -> bool:
    return "FAIL" in sequence and "PASS" in sequence[sequence.index("FAIL") + 1:]


def reopened(sequence: list[str]) -> bool:
    return "DONE" in sequence and any(s in OPEN_AGAIN for s in sequence[sequence.index("DONE") + 1:])


# --- copying and running -------------------------------------------------------


def _run(cmd: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, check=True)


def original_version(source: Path) -> str | None:
    for candidate in (source / ".praukron/runtime/VERSION", source / ".prokron/runtime/VERSION"):
        if candidate.is_file():
            return candidate.read_text().strip()
    # A Praukron source checkout runs src/ through its launcher.
    if (source / "src/praukron/cli.py").is_file() and (source / "VERSION").is_file():
        return (source / "VERSION").read_text().strip()
    return None


def git_usable(source: Path) -> bool:
    return subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True).returncode == 0


def make_copy(source: Path, copy: Path) -> dict:
    if git_usable(source):
        head = _git(source, "rev-parse", "HEAD").decode().strip()
        _run(["git", "clone", "--quiet", "--local", "--no-hardlinks", str(source), str(copy)])
        _run(["git", "-C", str(copy), "checkout", "--quiet", "--detach", head])
        chronicle = source / ".praukron/chronicle"
        if chronicle.is_dir():
            (copy / ".praukron/chronicle").mkdir(parents=True, exist_ok=True)
            _run(["rsync", "-a", "--delete", f"{chronicle}/", f"{copy}/.praukron/chronicle/"])
        return {"method": "git-clone", "git": True}
    excludes = [f"--exclude={name}" for name in RSYNC_EXCLUDES]
    _run(["rsync", "-a", *excludes, f"{source}/", f"{copy}/"])
    _run(["git", "init", "--quiet", str(copy)])
    _run(["git", "-C", str(copy), "add", "-A"])
    return {"method": "rsync", "git": False}


def install(installer: Path, copy: Path) -> str:
    _run(["sh", str(installer / "install.sh"), "existing", str(copy), "--no-link"])
    out = _run([sys.executable, str(copy / ".praukron/praukron"), "--version"], cwd=copy).stdout.decode()
    return out.split()[-1]


def timed(copy: Path, args: list[str]) -> dict:
    outputs, seconds = [], []
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for _ in range(RUNS):
        start = time.perf_counter()
        done = subprocess.run([sys.executable, str(copy / ".praukron/praukron"), *args], cwd=copy,
                              capture_output=True, env=env)
        seconds.append(round(time.perf_counter() - start, 4))
        outputs.append(done.stdout)
        if done.returncode != 0:
            return {"bytes": len(done.stdout), "seconds": seconds, "stable": False,
                    "exit": done.returncode}
    return {"bytes": len(outputs[0]), "seconds": seconds,
            "stable": all(o == outputs[0] for o in outputs), "exit": 0}


def tree_size(paths: list[Path]) -> dict:
    sizes = [p.stat().st_size for p in paths if p.is_file() and not p.is_symlink()]
    return {"files": len(sizes), "bytes": sum(sizes)}


def is_binary(path: Path) -> bool:
    with path.open("rb") as handle:
        return b"\0" in handle.read(8192)


def tracked_code(copy: Path) -> dict:
    """Tracked files outside Praukron's directory: text counts as code, binary apart."""
    names = _git(copy, "ls-files", "-z").decode("utf-8", "replace").split("\0")
    paths = [copy / n for n in names if n and not n.startswith((".praukron/", ".prokron/"))]
    paths = [p for p in paths if p.is_file() and not p.is_symlink()]
    binary = [p for p in paths if is_binary(p)]
    text = [p for p in paths if p not in set(binary)]
    return dict(tree_size(text), binary=tree_size(binary))


def sample(task_ids: list[str]) -> list[str]:
    return sorted(task_ids, key=lambda t: hashlib.sha256(t.encode()).hexdigest())[:SAMPLE_SIZE]


def drift(chronicle: Path, hist: dict | None) -> dict:
    live = {}
    for text in read_all(chronicle, "TASKS.md")[:1]:
        live = parse_tasks(text)
    tasks: dict[str, dict] = {}
    for text in read_all(chronicle, "TASKS.md"):
        tasks.update(parse_tasks(text))
    criteria: dict[str, tuple[str, str]] = {}
    for text in read_all(chronicle, "ACCEPTANCE.md"):
        criteria.update(parse_criteria(text))
    acrs = [t for text in read_all(chronicle, "ACCEPTANCE.md") for t in parse_acrs(text)]
    briefs = [b for text in read_all(chronicle, "COORDINATION.md") for b in parse_briefs(text)]

    by_contract = {rec["contract"]: tid for tid, rec in tasks.items() if rec["contract"]}

    def owner(contract_id: str) -> str | None:
        if contract_id in by_contract:
            return by_contract[contract_id]
        guess = contract_id[3:] if contract_id.startswith("AC-") else None
        return guess if guess in tasks else None

    ordinal = {tid: n for n, tid in enumerate(sorted(tasks))}
    rows = {tid: {"task": ordinal[tid], "status": rec["status"], "live": tid in live,
                  "criteria": 0, "pass": 0, "fail": 0, "not_run": 0, "acrs": 0,
                  "briefs": 0, "review_rounds": 0, "failed_then_passed": None, "reopened": None}
            for tid, rec in tasks.items()}
    unattributed = {"criteria": 0, "acrs": 0, "briefs": 0}
    for cid, (contract_id, state) in criteria.items():
        tid = owner(contract_id)
        if tid is None:
            unattributed["criteria"] += 1
            continue
        row = rows[tid]
        row["criteria"] += 1
        row[{"PASS": "pass", "FAIL": "fail", "NOT_RUN": "not_run"}[state]] += 1
    for tid in acrs:
        if tid in rows:
            rows[tid]["acrs"] += 1
        else:
            unattributed["acrs"] += 1
    briefs_without_rounds = 0
    for tid, rounds in briefs:
        if rounds is None:
            briefs_without_rounds += 1
        if tid in rows:
            rows[tid]["briefs"] += 1
            rows[tid]["review_rounds"] += rounds or 0
        else:
            unattributed["briefs"] += 1
    history_summary = None
    if hist is not None:
        for tid, row in rows.items():
            row["reopened"] = reopened(hist["tasks"].get(tid, []) + [row["status"]])
            row["failed_then_passed"] = 0
        for cid, (contract_id, state) in criteria.items():
            tid = owner(contract_id)
            if tid is not None and failed_then_passed(hist["criteria"].get(cid, []) + [state]):
                rows[tid]["failed_then_passed"] += 1
        history_summary = {"commits": hist["commits"], "criteria_seen": len(hist["criteria"]),
                           "tasks_seen": len(hist["tasks"])}
    return {"tasks": sorted(rows.values(), key=lambda r: r["task"]), "unattributed": unattributed,
            "briefs_without_rounds": briefs_without_rounds, "history": history_summary,
            "live_ids": sorted(live)}


def collect(args: argparse.Namespace) -> int:
    source = Path(args.source).resolve()
    work = Path(args.workdir).resolve() / args.label
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    copy = work / "repo"
    version_before = original_version(source)
    copied = make_copy(source, copy)
    runtime = install(Path(args.installer).resolve(), copy)
    if runtime != args.expect_version:
        print(f"{args.label}: runtime {runtime}, expected {args.expect_version}", file=sys.stderr)
        return 1
    hist = None
    if args.history:
        hist_repo = work / "history"
        _run(["git", "clone", "--quiet", "--no-checkout", args.history, str(hist_repo)])
        hist = history(hist_repo)
    elif copied["git"]:
        hist = history(copy)
    # A chronicle an older release wrote may hold what 4.7.0 refuses; then
    # INDEX.md on disk is the older release's, so it is regenerated with
    # --force and the refusal is recorded.
    compile_run = timed(copy, ["compile"])
    compile_run["forced"] = False
    if compile_run["exit"] != 0:
        refused = compile_run["exit"]
        compile_run = dict(timed(copy, ["compile", "--force"]), forced=True, refused_exit=refused)
    chronicle = copy / ".praukron/chronicle"
    counted = drift(chronicle, hist)
    live_ids = counted.pop("live_ids")
    ordinal = {tid: n for n, tid in enumerate(sorted(
        set(live_ids) | {t for text in read_all(chronicle, "TASKS.md") for t in parse_tasks(text)}))}
    chosen = sample(live_ids)
    orientation = {
        "index": {"bytes": (chronicle / "INDEX.md").stat().st_size, "seconds": compile_run["seconds"],
                  "stable": compile_run["stable"], "exit": compile_run["exit"],
                  "forced": compile_run["forced"]},
        "context": timed(copy, ["context"]),
        "context_task": [dict(timed(copy, ["context", t]), task=ordinal[t]) for t in chosen],
        "retrieve_task": [dict(timed(copy, ["retrieve", t]), task=ordinal[t]) for t in chosen],
    }
    raw = {
        "schema": SCHEMA, "label": args.label, "date": args.date,
        "original_version": version_before, "runtime_version": runtime, "copy": copied["method"],
        "token_rule": TOKEN_RULE, "runs": RUNS,
        "chronicle": tree_size([p for p in chronicle.rglob("*")]),
        "code": tracked_code(copy),
        "orientation": orientation,
        "drift": counted,
    }
    out = Path(args.raw)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.label}.json").write_text(json.dumps(raw, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{args.label}: wrote {out / (args.label + '.json')}")
    return 0


# --- report --------------------------------------------------------------------


def _rate(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


def _orientation_item(runs: list[dict]) -> dict:
    sizes = [r["bytes"] for r in runs]
    times = [statistics.median(r["seconds"]) for r in runs]
    return {"n": len(runs),
            "bytes_median": statistics.median(sizes) if sizes else None,
            "bytes_max": max(sizes) if sizes else None,
            "tokens_median": tokens(int(statistics.median(sizes))) if sizes else None,
            "tokens_max": tokens(max(sizes)) if sizes else None,
            "seconds_median": round(statistics.median(times), 3) if times else None,
            "all_succeeded": all(r["exit"] == 0 for r in runs),
            "all_stable": all(r["stable"] for r in runs)}


def figures_for(raw: dict) -> dict:
    o = raw["orientation"]
    index = {"bytes": o["index"]["bytes"], "tokens": tokens(o["index"]["bytes"]),
             "compile_seconds_median": round(statistics.median(o["index"]["seconds"]), 3),
             "compile_forced": o["index"]["forced"]}
    context = _orientation_item([o["context"]])
    context_task = _orientation_item(o["context_task"])
    retrieve_task = _orientation_item(o["retrieve_task"])
    start = index["bytes"] + (context["bytes_median"] or 0) + (context_task["bytes_median"] or 0)
    chronicle = dict(raw["chronicle"], tokens=tokens(raw["chronicle"]["bytes"]))
    code = {"files": raw["code"]["files"], "bytes": raw["code"]["bytes"], "tokens": tokens(raw["code"]["bytes"]),
            "binary_files": raw["code"]["binary"]["files"], "binary_bytes": raw["code"]["binary"]["bytes"]}
    rows = raw["drift"]["tasks"]
    n_tasks = len(rows)
    n_criteria = sum(r["criteria"] for r in rows)
    with_history = raw["drift"]["history"] is not None
    status = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    other = n_tasks - sum(status.values())
    other_statuses: dict[str, int] = {}
    for r in rows:
        if r["status"] not in STATUSES:
            other_statuses[r["status"]] = other_statuses.get(r["status"], 0) + 1

    def per_task(key: str) -> dict:
        values = [r[key] for r in rows]
        total = sum(values)
        return {"count": total, "per_task": _rate(total, n_tasks),
                "tasks_with_any": sum(1 for v in values if v), "share_of_tasks": _rate(sum(1 for v in values if v), n_tasks),
                "max_one_task": max(values) if values else 0}

    briefs_total = sum(r["briefs"] for r in rows) + raw["drift"]["unattributed"]["briefs"]
    drift = {
        "tasks": n_tasks, "status": dict(status, OTHER=other), "other_statuses": other_statuses, "criteria": n_criteria,
        "criteria_fail_now": sum(r["fail"] for r in rows),
        "acrs": per_task("acrs"),
        "briefs": briefs_total,
        "briefs_recording_rounds": briefs_total - raw["drift"]["briefs_without_rounds"],
        # A chronicle whose briefs record no review round says nothing about
        # rounds: not observable, never zero.
        "review_rounds": per_task("review_rounds") if briefs_total > raw["drift"]["briefs_without_rounds"] else None,
        "review_rounds_per_briefed_task": _rate(sum(r["review_rounds"] for r in rows),
                                                sum(1 for r in rows if r["briefs"]))
        if briefs_total > raw["drift"]["briefs_without_rounds"] else None,
        "withdrawn": {"count": status["WITHDRAWN"], "rate": _rate(status["WITHDRAWN"], n_tasks)},
        "unattributed": raw["drift"]["unattributed"],
        "history": raw["drift"]["history"],
    }
    if with_history:
        ftp = per_task("failed_then_passed")
        ftp["per_criterion"] = _rate(ftp["count"], n_criteria)
        drift["failed_then_passed"] = ftp
        reop = sum(1 for r in rows if r["reopened"])
        drift["reopened"] = {"count": reop, "rate": _rate(reop, n_tasks)}
    else:
        drift["failed_then_passed"] = None
        drift["reopened"] = None
    return {
        "label": raw["label"], "original_version": raw["original_version"],
        "runtime_version": raw["runtime_version"],
        "chronicle": chronicle, "code": code,
        "orientation": {"index": index, "context": context, "context_task": context_task,
                        "retrieve_task": retrieve_task,
                        "start_bytes": start, "start_tokens": tokens(start),
                        "start_share_of_chronicle": _rate(start, chronicle["bytes"]),
                        "start_share_of_code": _rate(start, code["bytes"])},
        "drift": drift,
    }


def figures(raw_dir: Path) -> dict:
    raws = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(raw_dir.glob("*.json"))]
    per_repo = [figures_for(r) for r in raws]
    shares = [f["orientation"]["start_share_of_chronicle"] for f in per_repo if f["orientation"]["start_share_of_chronicle"] is not None]
    starts = [f["orientation"]["start_tokens"] for f in per_repo]
    total_tasks = sum(f["drift"]["tasks"] for f in per_repo)
    hist = [f for f in per_repo if f["drift"]["history"] is not None]
    total = {
        "repositories": len(per_repo),
        "token_rule": TOKEN_RULE,
        "start_tokens_median": statistics.median(starts) if starts else None,
        "start_tokens_max": max(starts) if starts else None,
        "start_share_of_chronicle_median": round(statistics.median(shares), 4) if shares else None,
        "tasks": total_tasks,
        "criteria": sum(f["drift"]["criteria"] for f in per_repo),
        "acrs": sum(f["drift"]["acrs"]["count"] for f in per_repo),
        "acrs_per_task": _rate(sum(f["drift"]["acrs"]["count"] for f in per_repo), total_tasks),
        "withdrawn": sum(f["drift"]["withdrawn"]["count"] for f in per_repo),
        "withdrawn_rate": _rate(sum(f["drift"]["withdrawn"]["count"] for f in per_repo), total_tasks),
        "review_rounds": sum(f["drift"]["review_rounds"]["count"] for f in per_repo if f["drift"]["review_rounds"]),
        "repositories_recording_rounds": sum(1 for f in per_repo if f["drift"]["review_rounds"]),
        "repositories_with_history": len(hist),
        "tasks_with_history": sum(f["drift"]["tasks"] for f in hist),
        "failed_then_passed": sum(f["drift"]["failed_then_passed"]["count"] for f in hist),
        "failed_then_passed_per_criterion": _rate(sum(f["drift"]["failed_then_passed"]["count"] for f in hist),
                                                  sum(f["drift"]["criteria"] for f in hist)),
        "reopened": sum(f["drift"]["reopened"]["count"] for f in hist),
        "reopened_rate": _rate(sum(f["drift"]["reopened"]["count"] for f in hist),
                               sum(f["drift"]["tasks"] for f in hist)),
    }
    return {"schema": SCHEMA, "repositories": per_repo, "total": total}


def _n(value, digits: int = 0) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, float) and digits:
        return f"{value:.{digits}f}"
    if isinstance(value, float):
        return f"{value:,.0f}" if value >= 100 else f"{value:g}"
    return f"{value:,}"


def _pct(value) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def markdown(fig: dict) -> str:
    lines = ["# Field measurement figures", "",
             f"Generated by `scripts/field_measure.py report` from the raw outputs. Tokens: {fig['total']['token_rule']}.", "",
             "## Orientation an agent reads at start (4.7.0)", "",
             "| Repo | INDEX.md tokens | compile s | `context` tokens | s | `context <task>` tokens (median / max) | s | `retrieve <task>` tokens (median / max) | s |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for f in fig["repositories"]:
        o = f["orientation"]
        lines.append(
            f"| {f['label']} | {_n(o['index']['tokens'])} | {_n(o['index']['compile_seconds_median'], 2)}{' (forced)' if o['index']['compile_forced'] else ''} "
            f"| {_n(o['context']['tokens_median'])} | {_n(o['context']['seconds_median'], 2)} "
            f"| {_n(o['context_task']['tokens_median'])} / {_n(o['context_task']['tokens_max'])} | {_n(o['context_task']['seconds_median'], 2)} "
            f"| {_n(o['retrieve_task']['tokens_median'])} / {_n(o['retrieve_task']['tokens_max'])} | {_n(o['retrieve_task']['seconds_median'], 2)} |")
    lines += ["", "## Beside the chronicle and the tracked code", "",
              "| Repo | Start read tokens | Chronicle files | Chronicle tokens | Start / chronicle | Code files | Code tokens | Start / code | Version before |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
    for f in fig["repositories"]:
        o = f["orientation"]
        lines.append(
            f"| {f['label']} | {_n(o['start_tokens'])} | {_n(f['chronicle']['files'])} | {_n(f['chronicle']['tokens'])} "
            f"| {_pct(o['start_share_of_chronicle'])} | {_n(f['code']['files'])} | {_n(f['code']['tokens'])} "
            f"| {_pct(o['start_share_of_code'])} | {f['original_version'] or 'n/a'} |")
    lines += ["", "Start read: INDEX.md, `context` and the median `context <task>`. Code: tracked text files outside `.praukron/`; binary files are left out.",
              "A compile marked (forced) was refused by 4.7.0 on the older chronicle and rerun with `--force`.", "",
              "## Drift indicators the chronicle records", "",
              "| Repo | Tasks | Criteria | ACRs (per task) | Failed then passed (per criterion) | Review rounds (per briefed task) | Withdrawn (rate) | Reopened (rate) | History commits |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for f in fig["repositories"]:
        d = f["drift"]
        ftp = d["failed_then_passed"]
        reop = d["reopened"]
        lines.append(
            f"| {f['label']} | {_n(d['tasks'])} | {_n(d['criteria'])} "
            f"| {_n(d['acrs']['count'])} ({_n(d['acrs']['per_task'], 3)}) "
            f"| {'n/a' if ftp is None else _n(ftp['count'])} ({'n/a' if ftp is None else _n(ftp['per_criterion'], 3)}) "
            f"| {'n/a' if d['review_rounds'] is None else _n(d['review_rounds']['count'])} ({_n(d['review_rounds_per_briefed_task'], 2)}) "
            f"| {_n(d['withdrawn']['count'])} ({_pct(d['withdrawn']['rate'])}){''.join(f'; {k} {v}' for k, v in sorted(d['other_statuses'].items()))} "
            f"| {'n/a' if reop is None else _n(reop['count'])} ({'n/a' if reop is None else _pct(reop['rate'])}) "
            f"| {'n/a' if d['history'] is None else _n(d['history']['commits'])} |")
    t = fig["total"]
    lines += ["", "## All repositories", "",
              f"- Repositories: {t['repositories']}; tasks: {_n(t['tasks'])}; criteria: {_n(t['criteria'])}.",
              f"- Start read, median over repositories: {_n(t['start_tokens_median'])} tokens (largest {_n(t['start_tokens_max'])}); "
              f"median share of the chronicle: {_pct(t['start_share_of_chronicle_median'])}.",
              f"- ACRs: {t['acrs']} ({_n(t['acrs_per_task'], 3)} per task). Withdrawn tasks: {t['withdrawn']} ({_pct(t['withdrawn_rate'])}). "
              f"Review rounds recorded: {t['review_rounds']} (in the {t['repositories_recording_rounds']} repositories whose briefs record them).",
              f"- With chronicle history ({t['repositories_with_history']} repositories, {_n(t['tasks_with_history'])} tasks): "
              f"criteria failed then passed {t['failed_then_passed']} ({_n(t['failed_then_passed_per_criterion'], 4)} per criterion); "
              f"reopened tasks {t['reopened']} ({_pct(t['reopened_rate'])}).", ""]
    return "\n".join(lines)


def report(args: argparse.Namespace) -> int:
    raw_dir = Path(args.raw)
    out = Path(args.out) if args.out else raw_dir.parent
    fig = figures(raw_dir)
    text = json.dumps(fig, indent=1, sort_keys=True) + "\n"
    md = markdown(fig)
    if args.check:
        stored_json = (out / "figures.json").read_text(encoding="utf-8")
        stored_md = (out / "figures.md").read_text(encoding="utf-8")
        same = stored_json == text and stored_md == md
        print("figures reproduced" if same else "figures differ from the raw outputs")
        return 0 if same else 1
    (out / "figures.json").write_text(text, encoding="utf-8")
    (out / "figures.md").write_text(md, encoding="utf-8")
    print(f"wrote {out / 'figures.json'} and {out / 'figures.md'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    c = sub.add_parser("collect", help="copy one repository, install Praukron into the copy, measure it")
    c.add_argument("--label", required=True)
    c.add_argument("--source", required=True)
    c.add_argument("--installer", required=True, help="a Praukron source tree whose install.sh is used")
    c.add_argument("--workdir", required=True)
    c.add_argument("--raw", required=True)
    c.add_argument("--history", help="a git repository holding the chronicle's history, when the source does not")
    c.add_argument("--expect-version", default="4.7.0")
    c.add_argument("--date", default=time.strftime("%Y-%m-%d"))
    r = sub.add_parser("report", help="compute the figures from the raw outputs")
    r.add_argument("--raw", required=True)
    r.add_argument("--out")
    r.add_argument("--check", action="store_true", help="compare with the stored figures instead of writing")
    args = parser.parse_args(argv)
    return collect(args) if args.command == "collect" else report(args)


if __name__ == "__main__":
    sys.exit(main())
