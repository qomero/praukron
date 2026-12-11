"""Would ranking retrieve's word matches with SQLite FTS5 (BM25) change answers? (T-CHRONICLE-INDEX-02)

An experiment, not shipped: retrieve ranks with its present search on both the
index path and the Markdown path. Not collected by `unittest discover`.

    python tests/bench_fts5_ranking.py                      # the fixed question set
    python tests/bench_fts5_ranking.py --source PATH/.praukron "question" ...

The experiment indexes the records retrieve matches in words (task titles,
criterion texts, decision titles, assumptions) in an FTS5 table with the porter
tokenizer, and orders the records found in words by BM25 instead of by how many
of the question's words they match. It prints, per question, whether the answer
changed and, where it did, the matched records in both orders.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import parity_chronicle  # noqa: E402
import synth_chronicle  # noqa: E402
from clock import fixed_today  # noqa: E402
from praukron import compile as compiler, recall  # noqa: E402

PRESENT = recall.search


def _texts(project) -> dict[str, str]:
    texts = {}
    for task in project.tasks:
        texts[task.id] = task.title
        contract = project.contracts.get(task.contract or "")
        for criterion in contract.criteria if contract else []:
            texts[criterion.id] = criterion.text
    for decision in project.decisions:
        texts[decision.id] = decision.title
    for assumption in project.assumptions:
        texts[assumption.id] = f"{assumption.title} {assumption.assumption or ''}"
    return texts


def bm25(project, root, query, limit=recall.RESULTS):
    found = PRESENT(project, root, query, limit)
    words = recall.terms(query)
    if not words:
        return found
    with contextlib.closing(sqlite3.connect(":memory:")) as con:
        con.execute("CREATE VIRTUAL TABLE r USING fts5(id, text, tokenize='porter')")
        con.executemany("INSERT INTO r VALUES (?, ?)", _texts(project).items())
        match = " OR ".join(f'"{w}"' for w in words)
        order = {i: n for n, (i,) in enumerate(con.execute(
            "SELECT id FROM r WHERE r MATCH ? ORDER BY bm25(r), id", (match,)))}
    last = len(order)
    found["results"] = sorted(found["results"], key=lambda item: (recall.RANKS.index(item["rank"]),
                                                                   order.get(item.get("id"), last)))
    found["matched"] = sorted(found["matched"], key=lambda item: order.get(item[1], last))
    return found


def compare(root: Path, questions: list[tuple[str, ...]]) -> list[dict]:
    rows = []
    project = compiler.load(root)
    for argv in questions:
        present = parity_chronicle._cli(root, *argv)[1]
        with mock.patch("praukron.recall.search", bm25):
            ranked = parity_chronicle._cli(root, *argv)[1]
        row = {"question": " ".join(argv), "changed": present != ranked}
        if row["changed"]:
            query = argv[-1]
            row["present"] = [i for _, i, _ in PRESENT(project, root, query)["matched"]]
            row["bm25"] = [i for _, i, _ in bm25(project, root, query)["matched"]]
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", type=Path, help="a .praukron folder to copy and ask instead")
    parser.add_argument("questions", nargs="*", help="with --source, the questions to ask retrieve")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as scratch, mock.patch("praukron.search.ripgrep", lambda: None):
        if args.source:
            root = Path(scratch).resolve() / "copy"
            shutil.copytree(args.source, root / ".praukron",
                            ignore=shutil.ignore_patterns("runtime", ".recovery", "compiled", "evidence"))
            parity_chronicle._cli(root, "compile")
            rows = compare(root, [("retrieve", q) for q in args.questions])
        else:
            with fixed_today(parity_chronicle.DAY):
                root = synth_chronicle.build(Path(scratch).resolve() / "parity", phases_count=3,
                                             tasks_per_phase=4, pnone_tasks=3)
                parity_chronicle._cli(root, "compile")
                for _, command, payload in parity_chronicle._writes(root):
                    parity_chronicle._cli(root, *command, "--input", "-",
                                          stdin=json.dumps(payload(), ensure_ascii=False))
                rows = compare(root, [q for q in parity_chronicle.QUESTIONS if q[0] == "retrieve"])
    print(json.dumps(rows, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
