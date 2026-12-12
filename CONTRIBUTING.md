# Contributing to Praukron

Praukron tracks its own development with Praukron. The maintainers keep that
chronicle locally; it is not published (ADR-042), so a clone has the tool, its
templates and its tests, but not `.praukron/chronicle/`.

## The shape of a change

Every change follows the same four steps the installed workflow asks of an
agent. Because the chronicle is not in the repository, a contributor writes
them into the pull request, and a maintainer records them.

**1. Say what the task is.** One sentence on what changes and why.

**2. A contract says what done means.** List the acceptance criteria before
you start. Each is written as Given / When / Then and carries one evidence
class (`TEST`, `MUTATION`, `INSPECTION`, `RUNTIME`, `MANUAL`). If a criterion
turns out to be wrong, say so and propose the change. Do not quietly reword it
to match what you built — that is the single failure this project exists to
prevent.

**3. A decision that is material is stated.** Name the choice, the options you
rejected, and why.

**4. Evidence, then done.** Record what you actually ran and what it showed,
against the criterion it satisfies. Done means every criterion has evidence —
not that the code looks finished.

**Record the change.** Add one file, `changelog.d/<task id>.md` (for example
`changelog.d/T-EXAMPLE-01.md`), holding your CHANGELOG bullet(s). Do not edit
`CHANGELOG.md`: two pull requests then never touch the same file. See
[`changelog.d/README.md`](changelog.d/README.md).

Then:

```sh
python3 -m unittest discover -s tests
sh tests/install.sh
```

To see the tool on a real chronicle, install it into a scratch repository with
`sh install.sh new /path/to/scratch` and work there.

## What CI checks

| Job | What it proves |
|---|---|
| classify changed files | Which tier the run gets, and why (`scripts/ci_tier.py`); the reason is in the run's summary |
| documentation only | The unit suite on Ubuntu with Python 3.13, and every relative link in the changed files resolves (`scripts/ci_docs.py links`) |
| light tier | The unit and installer suites pass on Ubuntu with Python 3.9, the oldest supported |
| tests | The full matrix: the unit and installer suites pass on Linux, macOS and Windows, across supported Python versions. Windows takes four jobs: the unit suite in three parts (`scripts/ci_parts.py`) and the installer suite alone |
| no network, no dependencies | The runtime imports nothing outside the standard library |

The supported Python floor is whatever the matrix proves, not what this file
claims.

Each run gets one tier:

| Trigger | Tier |
|---|---|
| A pull request that changes documentation only: every changed file is Markdown, under `docs/` or under `changelog.d/`, and none is `AGENTS.md` or under `templates/`, `.praukron/`, `.claude/`, `.opencode/`, `.agents/`, `vendor/`, `src/`, `tests/` or `.github/` | documentation only |
| Any other pull request outside the platform-sensitive areas | light tier |
| A pull request that touches a platform-sensitive area: the native library, the dashboard server, SQLite, file system and process handling, the installer and its templates, or CI itself | full matrix |
| A release pull request (it changes `VERSION`), or one opened from an `integration/**` branch | full matrix |
| A push to `main` or to an `integration/**` branch, and a manual run | full matrix |

`SENSITIVE_AREAS` in `scripts/ci_tier.py` is the one list of those areas, with
the reason for each. A module that starts to use SQLite, sockets, child
processes or file locks must be added to it; a test fails until it is.

## Batching pull requests

The full matrix is slow, so it runs once for a batch of pull requests instead
of once for each. A maintainer integrates them:

1. Create `integration/<date or name>` from `main` and push it.
2. For each pull request that is reviewed and green in its own tier, change its
   base to that branch (`gh pr edit <number> --base integration/<name>`) and
   merge it with a merge commit. Never squash or rebase: the merge commit `M`
   gives each task its own commit range, `M^1..M`.
3. Do not rebase or re-run a pull request because another one merged, unless
   that merge changed one of its files.
4. Each push to the branch starts the full matrix and cancels the one before
   it, so the run that counts is the one on the last merge of the batch.
5. When that run passes, merge the branch into `main` with a merge commit or a
   fast-forward, so that every `M` is kept. The push to `main` runs the full
   matrix again.

**When a matrix job fails**, trace it to a task by commit range:

1. List the batch, one line for each task:
   `git log --first-parent --oneline main..integration/<name>`.
2. Compare the files named in the failing test and its traceback with each
   task's own changes: `git diff --name-only M^1 M`.
3. If more than one task could be the cause, push the branch as it was at an
   earlier merge to a branch of its own
   (`git push origin M:refs/heads/integration/<name>-trace`). The full matrix
   runs there. If it passes, the cause is a later merge; if it fails, it is `M`
   or an earlier one. Delete the branch afterwards.

The task goes back to its author. Merge the fix into the integration branch as
another pull request, or make the branch again from `main` without that task so
the rest of the batch is not held back.

**Each task keeps its own capture range.** After the batch is on `main`, the
maintainer records each task over its own merge only,
`praukron scope capture <task> --base M^1 --head M`, and never over the whole
batch, which would give one task the files of the others. A fix merged later is
a second range of the same task.

## House rules

- **Standard library only.** No dependencies, no build step, no package to
  install. ADR-016. If a change needs a library, it probably belongs outside the
  runtime.
- **Deterministic.** The same authored documents produce the same output every
  time. No model provider, no network, no wall-clock in a computed value.
- **Authority is `.praukron/chronicle/`** in every installed project.
  `.praukron/compiled/` is generated and disposable. Never hand-edit it, and
  never let a generated view decide a question an authored document answers.
- **Do not invent facts.** A duration only when someone recorded one, a date
  only when someone set one, `UNKNOWN` the rest of the time.
- **Records are append-only where it matters.** Journal entries and ADRs stay.
  Intent and handoff describe the present and are overwritten.

## Releasing

A maintainer assembles the fragments when cutting a release, then bumps the version
as usual:

```sh
python3 scripts/changelog.py assemble <version> <date>
```

This adds every fragment, in task-id order, to the version's section of
`CHANGELOG.md` (made from `## Unreleased` if it exists) and deletes the merged
fragments. Fragments named `<task id>.breaking.md` and
`<task id>.deprecated.md` go under their own headings, `### Breaking changes`
and `### Deprecated`. A malformed fragment refuses the run and changes nothing. The script
is a repository tool; it is not installed.

### Choosing the version number

From 4.5.0, releases follow [semantic versioning](https://semver.org): the
number is chosen from what the release holds, not raised by habit.

- **Patch** (`4.5.1`): it only fixes behaviour that did not work as
  documented.
- **Minor** (`4.6.0`): it adds a command, flag, feature or document, and
  everything that worked before still works. A deprecation, where the old
  name still works with a warning, is minor.
- **Major** (`5.0.0`): it renames or removes something users or agents type
  or depend on without the period above, or changes behaviour they rely on.
  A major release is put to the project owner before it is published.

Published tags and releases are never renumbered, moved or deleted.

## Renaming or removing something people type

A command, workflow name, flag or installed path that users or agents type or
depend on is not renamed or removed in one step. After the change, the old name
keeps working for at least one minor release. Each time the old name is used,
it says what replaces it and in which release it goes away. Only then is it
removed.

An exception needs the project owner's decision, and the changelog names it as
a breaking change. Record a deprecation or a breaking change in its own
fragment, as [`changelog.d/README.md`](changelog.d/README.md) describes, so
that it appears under its own heading.

The rule applies to changes made after release 4.4.0. The 4.4.0 rename of the
workflows to `/pkr-<name>`, which kept no alias for the old names, was made
before it.

## Disagreement

Reviewers and contributors will disagree. This project resolves it by a stated
order rather than by seniority, highest first:

```text
1. Product and domain authority
2. The explicit acceptance contract
3. Invariants
4. Accepted decisions in .praukron/chronicle/ADR/
5. Reproducible tests and evidence
6. Existing code convention
7. Reviewer preference
```

A reviewer's preference is not an acceptance criterion. A reviewer who believes
the contract is wrong raises an Acceptance Change Request.

Findings that block completion: `ACCEPTANCE_FAILURE`, `INVARIANT_VIOLATION`,
`REGRESSION`, `MISSING_EVIDENCE`. Findings that are recorded and do not block:
`RISK`, `MAINTAINABILITY`, `ARCHITECTURE_PREFERENCE`, `STYLE`,
`FUTURE_IMPROVEMENT`.

## Reporting a gap rather than fixing one

The most useful reports are about an agent or a person failing to understand a
project from its chronicle. Open a **chronicle gap** issue with the host and
model, the request you made, what was recorded, and what could not be
understood from it. Remove private project details first.

The [continuity pilot](docs/SPEC.md#handoff-pilot) is the procedure; the last
run is in [`docs/pilot-2026-09-22.md`](docs/pilot-2026-09-22.md). Running it
against a host we have not tried is a genuine contribution on its own.

## Documentation

The README, [`docs/GUIDE.md`](docs/GUIDE.md), [`docs/SPEC.md`](docs/SPEC.md)
and [`docs/PRODUCT-THESIS.md`](docs/PRODUCT-THESIS.md) are the published set, and
tests hold them to their own facts: every relative link resolves, no `rm -rf`
names anything but the compiled directory, and the release the README cites
matches `VERSION`.

Phase specifications are internal working documents and are not published
(ADR-026). Keep anything not yet built described as not yet built.

## Scope

Praukron owns project understanding, not project execution. It schedules
nothing, assigns nothing and runs nothing. A change that would decide what
happens next on its own does not belong here; a change that helps a participant
understand what is already true might.
