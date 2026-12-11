# Field measurement

> **Draft. Do not publish: owner approval of this text is pending.**

What Praukron costs an agent at the start of a session, and what a chronicle
records about drift, measured on six repositories that use Praukron. All six
belong to Praukron's owner; they are named here only as A to F. The figures are
self-reported: they come from `scripts/field_measure.py`, and the raw outputs
are kept privately because they describe private projects. The script
recomputes every figure below from those outputs.

## Method

Each repository was copied to a temporary directory, the released 4.7.0
runtime was installed into the copy, and the copy was measured on one machine
on 2026-12-12. No original was written to.

- **Start read**: `INDEX.md`, `praukron context`, and `praukron context <task>`,
  what an agent reads before it opens code. `retrieve <task>` is shown beside it.
- **Task sample**: five live tasks per repository, the first five by SHA-256 of
  the task id. Nobody chose them.
- **Tokens**: UTF-8 bytes divided by 4, rounded up. This is an approximation,
  not the count of any one tokenizer.
- **Time**: the median of three runs.
- **Code**: the text files Git tracks outside `.praukron/`; binary files are
  left out.

## What an agent reads at start

| Repository | Start read (tokens) | `retrieve <task>` median (tokens) | Whole chronicle (tokens) | Start read / chronicle | Tracked code (tokens) |
|---|---:|---:|---:|---:|---:|
| A | 3,889 | 2,646 | 1,554,115 | 0.2% | 1,281,259 |
| B | 4,967 | 4,363 | 461,486 | 1.1% | 1,041,793 |
| C | 8,568 | 3,600 | 2,376,329 | 0.4% | 12,075,942 |
| D | 2,510 | 612 | 229,838 | 1.1% | 1,225,629 |
| E | 4,338 | 2,366 | 833,770 | 0.5% | 960,358 |
| F | 1,903 | 533 | 17,929 | 10.6% | 4,027,324 |

Across the six, the median start read was about 4,100 tokens, under 1% of the
chronicle in the median repository. Each context or retrieve command took
between a quarter of a second and three seconds; the slowest repository has the
largest chronicle. One sampled task packet in C reached about 22,000 tokens.

## What the chronicles record about drift

| Repository | Tasks | Criteria | Change requests (per task) | Criteria that failed before passing | Withdrawn tasks | Reopened tasks |
|---|---:|---:|---:|---:|---:|---:|
| A | 317 | 1,177 | 9 (0.028) | 2 | 13 (4.1%) | 0 |
| B | 81 | 365 | 8 (0.099) | 0 | 0 | 1 (1.2%) |
| C | 357 | 1,082 | 35 (0.098) | 5 | 14 (3.9%) | 0 |
| D | 213 | 534 | 21 (0.099) | 4 | 0 | 0 |
| E | 240 | 873 | 8 (0.033) | 0 | 0 | 1 (0.4%) |
| F | 15 | 47 | 0 | not observable | 0 | not observable |

A change request is a recorded request to change a frozen acceptance
criterion. Failed-before-passed and reopened come from the chronicle's Git
history, commit by commit: a change made and undone between two commits is not
seen, so both are lower bounds. F has no history to read. In D, 13 tasks carry an
older status that 4.7.0 does not accept; they are in its task count but not
counted as withdrawn, and its index had to be compiled with `--force`. Only two
repositories record review rounds: A with 40 over 126 tasks with a brief, E
with 25 over 59.

These are counts of what was recorded. They do not say why a change happened,
and a repository that records more is not a repository that drifts more.

## Limits

- No control group: there is no measurement of the same work without Praukron,
  so nothing here shows that Praukron saves time or tokens or prevents drift.
- All six repositories belong to Praukron's owner, and some of them hold
  Praukron's own source.
- Token figures are an approximation; times are from one machine.
- "Start read" is what the commands produce, not what a given agent chose to read.
