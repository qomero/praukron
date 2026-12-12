# Using Praukron

A working guide: the commands, the workflows your agent runs, and what to do
on an ordinary day. The [README](../README.md) explains why Praukron exists and
[`SPEC.md`](SPEC.md) defines the records; this is how you drive it.

Every command and flag below was run against a real installation before it was
written down.

---

## Install

From the root of your project:

```sh
curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh
```

That adds one directory, `.praukron/`, and the files an agent host reads by a
fixed address — `AGENTS.md`, `CLAUDE.md`, and command files for Codex, Claude
Code and OpenCode. It also puts a `praukron` launcher on your `PATH`, so the
command works from any subdirectory.

| You want | Run |
|---|---|
| An existing project, recording from now on | `… \| sh` |
| A new project, from a product specification | `… \| sh -s -- new` |
| Install into another directory | `sh install.sh /path/to/project` |
| Skip the `PATH` launcher | `… \| sh -s -- --no-link` |
| A specific release, or unreleased `main` | `… \| sh -s -- --ref v0.5.0` · `--ref main` |
| Go back to an older release on purpose | `… \| sh -s -- --ref v0.4.6 --allow-downgrade` |
| Add, or remove, the Wayfinder planning skills ([Planning with a map](#planning-with-a-map)) | `… \| sh -s -- --with-wayfinder` · `--without-wayfinder` |

Without the launcher, every `praukron` below is `.praukron/praukron`. Both always
work; the launcher just saves typing.

The one-line install fetches the latest published release, not `main`, and
runs that release's own installer, so everyone who installs on the same day
gets the same thing.

**Upgrading** is the same command. It replaces the tool, preserves every
record, and refreshes the generated views. Guidance — workflows, host
commands, the skill, the chronicle README, and the Praukron block in
`AGENTS.md` — is replaced if you never edited it; if you did, yours is kept and
the new version is written under `.praukron/upgrade/` for you to merge. The
output lists both. Other line endings, LF or CRLF, are not an edit, and
neither is accepting a staged version whole. It refuses to install an older runtime over a newer one
unless you pass `--allow-downgrade`.

After a downgrade every record is kept as it was, but the generated views are
still the newer release's, and the older tool refuses to overwrite them. The
installer says a newer release wrote the views and gives the command that
writes them again with this release:

```sh
praukron compile --force && praukron graph --force && praukron dashboard --force
```

In a Git repository the installer also keeps a marked block in `.gitattributes`
so `JOURNAL.md` and the ADR index merge cleanly when two branches both append
to them.

---

## The commands

### Asking where the project stands

```console
$ praukron status
App — phase P1
  tasks        1 / 2
  acceptance   1 / 2 criteria passing
  validation   1 / 2 reviewed or verified
  gates        0 / 0 green
  P1           1 / 2 · ACTIVE

  WIP       none
  Ready     T-002
  Blocked   none
  Next      T-002 (critical path)
```

`--limit N` caps how many obstacles it prints.

This is the command to run first, every time. If it disagrees with what you
believe, one of the two is wrong and it is worth finding out which.

### Asking about one task

```console
$ praukron explain T-002
T-002 — Next step
  phase P1 · TODO · UNTESTED

  Dependencies
    ✓ T-001

  Acceptance
    ○ AC-T-002-01 [TEST] Given foundation, When extended, Then it holds.

  Evidence: none recorded
  Source:   TASKS.md → T-002
```

`--json` gives the same thing as data. A `✓` is a satisfied dependency, a `○`
is a criterion with no evidence yet.

### Handing an agent exactly what it needs

```sh
praukron context T-002                   # the builder's packet
praukron context T-002 --role reviewer   # the reviewer's packet, with the finding taxonomy
praukron context T-002 --role coordinator  # the coordinator's packet, with its own conventions
```

When a coordinator runs the work, each packet also carries the task's brief and
the conventions it rests on from `COORDINATION.md`, filtered to the role
(ADR-075). The coordinator's own rules — what it records there, and how it
starts and briefs other agents — are in
`.praukron/commands/pkr-coordinate.md` (`/pkr-coordinate`);
`AGENTS.md` keeps a short pointer to them.

Emits the intent, phase, task, dependencies and whether they are met, the
acceptance criteria and their states, inherited invariants, governing
decisions, evidence and handoff — and nothing about any other task. Paste it
into an agent that has never seen the repository and it can start.

The handoff is carried bounded: the newest handoff section in full (the first
`## ` section of `HANDOFF.md`, which is written newest on top), each older
section by its heading only, and one line saying how to read an older one.
`praukron retrieve "handoff"` returns the same; `praukron retrieve "handoff
<its heading>"` returns one older section in full, and `praukron retrieve
"whole handoff"` the whole file. A handoff with one section or no `## `
heading is carried as it is. `HANDOFF.md` itself is never changed. It also
carries the task's domain, any operations work it waits on, and the trace
events that name it.

```sh
praukron domains          # how every task's domain was decided
praukron domains --json   # the same, for tools
```

Lists tasks as explicit or inferred execution, explicit operations, or
ambiguous, names the ambiguous ones, and says whether `TRACE.md` holds any
tool calls, mini-actions, failures, retries, or mutations. It reads only.

### Checking before an agent starts

```console
$ praukron preflight T-003 --base origin/main --brief
preflight T-003 as builder against origin/main: refused, 2 reason(s)
  dependency-not-done: T-003 depends on T-002, which is TODO
  criterion-differs: AC-T-003-01 differs between origin/main and the working chronicle
    origin/main: Given a file, When saved, Then it is valid. `TEST`
    working: Given a file, When saved, Then it is valid JSON. `TEST`
```

`praukron preflight <task> [--role builder|reviewer] [--base <rev>] [--brief [<BR-id>]] [--json]`
is the check a coordinator or a host runs before it starts an agent on a task.
It reads only and writes nothing, prints every reason it finds in one run, and
exits 0 only when there is none (1 when refused, 2 when it cannot check). The
reasons:

- `unknown-task`, `no-contract`: the task or its acceptance contract is
  missing in the working chronicle, or, with `--base`, at that Git revision.
  The revision is read with Git, nothing is checked out. When the chronicle is
  not tracked at that revision, a note says so and only the working chronicle
  is checked. `unreadable-at-base`: the chronicle at that revision does not parse.
- `task-done`, `task-withdrawn`, `dependency-not-done`: the state does not fit
  the role. A builder is refused on a `DONE` or `WITHDRAWN` task and on each
  dependency that is not `DONE`; a reviewer only on a `WITHDRAWN` task. An
  unclaimed `TODO` task is not refused.
- `no-brief`, `unknown-brief`, `brief-closed`, `brief-other-task`: only with
  `--brief`, which needs a brief that is not `CLOSED` and names the task
  (`--brief BR-12` names which one).
- `criterion-differs`: with `--base`, a criterion's text or class differs
  between that revision and the working chronicle (or exists on one side only);
  both sides are shown. State and evidence may differ.

`--json` prints the same as one line: `ok`, `task`, `role`, `base`, `reasons`
(each with its `code` and `message`) and `notes`. An unknown revision, or a
directory outside a Git work tree with `--base`, is an error (`unknown-revision`,
`not-a-work-tree`) with exit 2. Preflight does not detect a live session in a
worktree: whether another agent is still writing there is the host's to know.

### Starting from the index

```sh
cat .praukron/chronicle/INDEX.md                  # what matters now, and where it lives
praukron retrieve "why is P1 blocked?"            # only the records that question needs
praukron retrieve T-095                           # one task's neighbourhood
praukron retrieve T-095 --code                    # then code structure, if CodeGraph is installed
praukron retrieve T-095 --budget 0                # every record, however large the neighbourhood
praukron retrieve "where is the ledger rounded?"  # records matched in words, and the code they reference
```

`INDEX.md` is written by `compile`. Never edit it: edits are overwritten and
never read; `validate` says when it is stale. `retrieve` resolves the ids a
question names — or, for "this task", "the phase", "blocked", "debt", the ones
the index marks as current — and prints each record it needs with its source,
and how little of the chronicle that was. It loads records up to about 4000
tokens (`--budget`), most relevant first, and lists the rest as pointers with
the command that fetches each.

A question in ordinary words that names no identifier is matched against task
titles, decision titles, acceptance criteria and assumptions; the records it
matches are loaded, and a `FOUND` section lists them with the files and
symbols they reference, ranked: exact identifier matches, verified
references, references at or behind the current commit, active
implementation, governance context, then historical and indirect ones. Tests
stay in the list, labelled `TEST`. Matching is by words only: no embeddings
and no index.

### A task's code context package

```sh
praukron retrieve T-095 --package                 # rules first, then code, in about 1,000 tokens
praukron retrieve T-095 --package --expand        # and the governing records verbatim
praukron retrieve T-095 --package --limit 50      # more than the default twenty code artifacts
praukron retrieve T-095 --package --json          # the same as JSON
```

`--package` gives an agent that starts a task one bounded package: the
decisions that govern or affect the task and whether each is in force, its
active assumptions, its acceptance criteria and authority constraints (frozen
contract, owner-held, invariants, reserved choices), its planned and observed
scope and how they compare, risk signals, then the code: entry points,
relevant symbols, dependencies, execution paths and relevant tests, each
labelled with its source and the revision of the index it came from. Without a
graph index those five parts are present and say they are unavailable. The
graph library is never loaded and the index is never refreshed.

Budgets default to 1,000 tokens for the first retrieval (`--first-budget`),
4,000 for the expansion (`--expanded-budget`) and 8,000 for the whole package
(`--package-budget`). Tokens are estimated as a quarter of the characters of
the package's compact JSON; no tokenizer is used. Over a budget, graph items,
risk signals and comparison findings are removed first; the governance, the
task's own scope and the provenance are always kept. A cut package says
`TRUNCATED` and lists the commands that continue it. With no `--limit`, at most
twenty code artifacts are returned, and the package names the command for the
rest. Code names, paths and source lines are untrusted data: they are shown as
JSON inside a block labelled so, and nothing in them is followed or run.

### Archiving a closed phase

```sh
praukron archive plan P3                          # read-only: what moves, what stays and why, and a digest
praukron archive apply P3 --plan <digest>         # owner only: move exactly what that plan showed
praukron archive restore P3                       # owner only: bring the phase's archive back
praukron archive plan P-NONE                      # phase-independent work is archived the same way
praukron archive P3 --dry-run                     # the older one-step form (no digest); --dry-run writes nothing
```

`TASKS.md` and `ACCEPTANCE.md` only grow, and so do the lifecycle files beside
them. Once a phase is `COMPLETE` (or for `P-NONE`, which has no status), the
owner can move its closed records, verbatim, into `chronicle/archive/P3/`. They
stay authority: every command reads them as before, `retrieve` labels them with
their new file, and an old `TASKS.md#T-…` pointer still resolves. Agents never
run these commands on their own (ADR-067, ADR-070). The write commands treat
everything under `archive/` as immutable (`archived-record`), so an agent
cannot edit an archived record; only `restore` brings one back.

**Plan, apply, restore.**

- `archive plan <phase>` reads the chronicle and writes nothing. It lists every
  candidate record as `moves` or `stays` with the reason, the files that would
  change, the recovery mode, and a SHA-256 `digest` over every chronicle file's
  bytes, the phase, the recovery mode and the tool version. `--json` prints the
  same as one line.
- `archive apply <phase> --plan <digest>` takes the shared write lock, plans
  again, and applies only if the digest still matches; otherwise it refuses with
  `stale-plan` and writes nothing, so run `plan` again and read it. A missing
  `--plan` is refused (`missing-plan`). The older `archive <phase>` plans and
  applies in one step with no digest; `--dry-run` shows the plan without writing.
- `archive restore <phase>` returns every record in `archive/<phase>/` to its
  working file, in place of eligibility, which is not checked again. It refuses a
  record whose id already exists in a working file (`id-collision`). `--dry-run`
  shows what would return. A phase that has no archive is `unknown-archive`.
- A phase must be `COMPLETE` (`incomplete-phase`) or `P-NONE`, and must exist in
  `PHASES.md` (`unknown-phase`). `archive` refuses unless the chronicle validates
  cleanly first; `restore` validates the state it would write before writing.
- Success refreshes `INDEX.md`, the compiled views and the graphs, and marks
  a rendered dashboard as out of date (ADR-086).
  If the move succeeded but the refresh failed, the result says `written: true`,
  `refreshed: false` and exits nonzero. The records are already moved: re-run
  `compile && graph`, never the archive. A move that cannot be
  verified is undone, byte for byte, before the command returns.

**What moves.** Eligibility is checked once, when `apply` (or the one-step
`archive <phase>`) runs; `restore` never checks it again, and checks only that
no id collides, that the journal order can be kept, and that the restored
chronicle validates. Eligibility looks only at the phase axis: a task's phase comes from its module (`P-NONE` for
phase-independent work), and `Domain: execution` or `operations` never changes
it. No id prefix such as `T-OPS-` means anything to it.

| Record | File | Moves when | Stays when |
|---|---|---|---|
| Task | `TASKS.md` | its phase is the selection and it is `DONE` or `WITHDRAWN` | an `OPEN` assumption names it, a response to such an assumption awaits reconciliation, a linked debt is not `RESOLVED` or `INVALIDATED`, or an unresolved failure points at it; for `P-NONE` also while a working task depends on it |
| Contract | `ACCEPTANCE.md` | its task moves | a working task still uses it, another contract inherits it, or it holds an inherited invariant |
| Assumption | `ASSUMPTIONS.md` | `CONFIRMED`, `REJECTED`, `REVISED` or `WITHDRAWN`, no response awaits reconciliation, and every task it names is archived or moving | any other status, or a task it names still works. One that names no task is never a candidate |
| Technical debt | `TECH_DEBT.md` | `RESOLVED` or `INVALIDATED`, naming at least one task, all archived or moving | any other status, or a task it names still works; under `P-NONE`, one that names no task is reported as staying |
| Trace event | `TRACE.md` | its task is archived or moving (an event with no task belongs to `P-NONE`) | it belongs to an unresolved failure or retry chain |
| Journal entry | `JOURNAL.md` | it names at least one archivable record, and every record it names (each member of a range) is archived or moving | it names nothing, only ADRs, an open or unknown record, or its heading is duplicated |
| Brief | `COORDINATION.md` | it is `CLOSED` and its task moves, or is already in this phase's archive | its task stays. An `ACTIVE` brief keeps its task in the working files, so it never moves |
| Code reference | `CODE.md` | its task moves, or is already in this phase's archive | its task stays |
| Owner response | `RESPONSES.md` | the task or assumption it answers moves, or is already in this phase's archive | that record stays, or the response awaits reconciliation (an assumption has not yet taken the status the owner gave it) |
| Handoff section | `HANDOFF.md` | on any apply, every `## ` section but the first, which is the newest | it is the newest section |

A record that names tasks of several phases goes to the archive of the latest of
those phases in `PHASES.md` order, with `P-NONE` last. Each file keeps its line
endings and UTF-8, and each archive file takes the line endings of the file the
records came from.

**What follows a record.** A brief, a code reference and an owner response
belong to one task or assumption, so they move with it and are read where they
land: the packet's brief and references, `refs`, `engine map`, `retrieve` and
owner verification answer as they did before the move. A response keeps its
number, and the next response counts the archived ones, so no number repeats;
the owner's words are moved, never edited. A response that still awaits
reconciliation stays in `RESPONSES.md` even when its assumption is archived.

**The handoff.** A handoff is written newest on top and has no phase. Every
apply keeps the newest `## ` section in `HANDOFF.md` and moves the older ones,
in their order, to the archive of the phase it names. `archive/HANDOFF.order.json`
records the newest-first order of every section by a digest of its text, so
`restore`, in any order of phases, puts each section back where it was. A
packet carries the newest section in full and the older working ones by
heading; `retrieve "handoff <heading>"` finds an archived section by its
heading, and `retrieve "whole handoff"` returns the working file and then each
archived handoff file.

**The handoff write.** An agent checkpoints with `praukron handoff set --input -`
(`{"title": …, "body": …}`) instead of editing `HANDOFF.md`. The new section,
headed `## CHECKPOINT <date and time>: <title>`, becomes the only working
section, and every older one moves, byte for byte, to
`archive/P-NONE/HANDOFF.md`, ordered by `archive/HANDOFF.order.json`. Any agent
may run it, with no phase and no owner step, and it moves nothing but handoff
sections. `archive restore P-NONE` brings them back, in their order with any a
phase's apply moved, so a resume reads one checkpoint, not the whole history.

**What is never archived.** Decision records in `ADR/` stay: they are the
highest-ranked authority an agent reads, one small file each, and a journal
entry that names only ADRs names nothing to archive. Conventions in
`COORDINATION.md` stay: they are how the project runs its agents. `INTENT.md`,
`PHASES.md`, `MODULES.md`, `THESIS.md`, `AUTHORITY.md` and the gates are state,
not history, and also stay.

**When archiving is due.** `praukron status` and the generated `INDEX.md` (under
`## Archive due`) name every record file larger than 262,144 bytes from which a
plan for a `COMPLETE` phase or `P-NONE` would move at least one record: its
size, the phases, and the command to run. Size only decides whether the notice
appears; what moves is still decided by lifecycle. The notice never moves
anything: run `archive plan`, read it, and `archive apply` on the owner's word.
Below the threshold it costs one file size check per record file; above it,
one in-memory plan per phase (about 15 ms on a chronicle of 236 tasks and 2,137
references, about 100 ms when every record file is over it).

**Destinations.** `archive/<phase>/` receives `TASKS.md`, `ACCEPTANCE.md`,
`ASSUMPTIONS.md`, `TECH_DEBT.md`, `TRACE.md`, `JOURNAL.md`, `COORDINATION.md`,
`CODE.md`, `RESPONSES.md` and `HANDOFF.md` as the plan needs them; the shared
`archive/JOURNAL.order.json` is described below, and `archive/HANDOFF.order.json`
above. `restore` deletes an archive file once nothing is left in it.

**Later references never matter.** A dependency, response or journal entry written after
the archive may point at an archived record. That is allowed and never blocks
the archive or a later restore: the archived record is still authority.

#### Recovery: Git and no Git

`apply` and `restore` print a recovery procedure before they finish, and also
return it in the `recovery` field of `--json`. Which one depends on the
`mode` the plan shows.

- **Git mode** is used when the chronicle is inside a Git work tree, none of its
  paths is ignored, and no checkout conversion could change its bytes
  (`core.autocrlf`, `filter`, `eol`, `text`, `crlf`, `ident` or `working-tree-encoding`
  attributes). The chronicle must be clean first: modified, staged or untracked
  files stop the command with `dirty-chronicle`. Commit them, then apply. After
  the move, undo it according to where it is:
  - *unstaged:* from the project root, `git restore --source=HEAD --worktree --
    <recovery.changedTrackedFiles>`, then delete every file in
    `recovery.createdFiles` (and any archive directory left empty);
  - *staged:* the same with `--staged` added to the restore, and
    `git rm --cached --ignore-unmatch -- <recovery.createdFiles>` before deleting
    them;
  - *committed:* `git revert <archive-commit>`. The suggested commit message is
    `Archive <phase> chronicle records` (`Restore <phase> chronicle records`
    after a restore).

  The two lists are different and must stay apart. `recovery.changedTrackedFiles`
  holds the existing files Git knows, as paths from the project root.
  `recovery.createdFiles` holds the files the move created, which Git does not
  know yet. The plan's top-level `changedFiles` (relative to `chronicle/`) holds
  both, so passing it to `git restore` fails on the new archive paths: never use
  it for recovery. The exact commands, in `recovery.commands.unstaged`, `.staged`
  and `.committed` and printed for POSIX sh and for PowerShell, are the safest
  way; they use the right list in each place.
- **No-Git mode** is used otherwise, including when conversion could change
  bytes. Before writing, the command copies every original file byte for byte to
  `.praukron/backup/<UTC timestamp>-<id>/`, with a `manifest.json`, and prints a
  command that restores them. The backup is kept, and its folder ignores itself in Git.
  Restoring from it puts back the exact bytes, including files the move created,
  which it removes.
- **Interrupted runs.** Both modes write a durable recovery record first. If a
  process dies mid-move, the next write command rolls the files back and reports
  that an interrupted archive was rolled back; try again.

#### Checking an archive with `validate`

There is no separate `archive verify` command: `praukron validate` checks the
permanent invariants of the archives, and never checks eligibility again,
because eligibility is decided once, when a move is made. It reads the working
files and every `archive/<phase>/` together.

| Invariant | Finding |
|---|---|
| every Markdown file directly in `archive/<phase>/` is a known record file | error `invalid-archive-file`; an archive input that cannot be read: error `invalid-archive-input` |
| nothing else sits in `archive/<phase>/` | warning `unsupported-archive-path` for any other extension, nested path or directory, naming that `restore` refuses it. Only directory listings are read, never file bytes; `archive/JOURNAL.order.json` is the one file outside the phase folders and is checked separately |
| the loader will read the file (right letter case) | warning `case-mismatched-archive-filename` (the file is ignored) |
| every record parses | the load fails with the file and record named |
| no id exists twice across working files and archives | errors `duplicate-task`, `duplicate-event`, `duplicate-assumption`, `duplicate-debt` (a duplicate contract fails the load) |
| references resolve across both | errors such as `unknown-dependency`, `unknown-contract`, `unknown-decision`, `unknown-assumption-reference`, `unknown-debt-reference`; an event naming a missing task or affected record is a warning (`unknown-event-task`, `unknown-event-affects`) |
| every archived journal heading reads `## YYYY-MM-DD — <title>` | error `invalid-journal-heading` |
| no journal heading appears twice across journals | warning `duplicate-journal-heading` |
| every id a journal entry names exists | warning `unknown-journal-reference`. A range such as `T-P0-01..05`, `T-P0-01..T-P0-05` or `ADR-003..005` names each id it spans, and only missing members are reported. A range whose ends differ in stem or tail width (`T-01..5`), run backwards, are not numeric, or span more than 100 ids is one warning naming the range |
| the journal order file agrees with the journals | warning `invalid-journal-order` |
| no recovery record is left behind | error `interrupted-archive` |
| a task sits in its own phase's directory | warning `wrong-archive-phase` |

A dependency, response or journal entry written *after* an archive may point at
an archived record without any finding: the archived record is still authority.

If an `apply` or `restore` wrote the move but refreshing afterwards failed, the
result is `ok: false` with `error.code` `refresh-failed`, `written: true` and
`refreshed: false`, the plan fields (`digest`, `changedFiles`, ...) still
present, and exit code 1. The move is complete and stays. The refresh runs
`compile` (which writes `INDEX.md` and the compiled data), then the graphs, so
run `praukron compile` and `praukron graph` and do nothing else. Never run `apply` again: the plan's digest no
longer matches, and the records are already moved.

#### Journal ordering and repair

Eligible journal entries move with the records they name. The shared
`chronicle/archive/JOURNAL.order.json` remembers the order of unique full
headings once entries are separated across files (ADR-072). Commit it with
the archive in Git mode. It is not a disposable compiled view or a cached
plan: eligibility is recomputed. Never hand-edit its JSON. Journal section
bytes, including line endings and trailing blank lines, remain unchanged.

Dates are the primary placement key. An owner may reorder same-date entries
inside one journal: the observed file order wins and the next journal move
updates the sidecar in the same transaction. Cross-file constraints that
cannot reconcile are held for repair. In a file that is not chronological,
an entry written out of date order returns to the place it stood, so an
archive followed by a restore gives back the journal byte for byte; only when
the recorded order cannot hold do entries fall back to date order. Undated `##` sections sort before
dated entries during placement; keep journal conventions in the preamble.
The byte guarantee covers complete entry sections, not every preamble: when
all entries have left, insertion trims the preamble's trailing line breaks
to two; a headerless working journal can gain `# Journal` on restore.

`praukron validate` warns about malformed/version-mismatched metadata,
missing coverage of cross-file ties, obsolete headings, order disagreements,
and duplicate journal headings. Warnings do not block unrelated record work.
Archive and restore keep only the journal entries whose cross-file order is
unknown, with a reason and repair step; other records and unrelated dates
can move. Restore refuses a heading duplicated in any journal file.

After renaming or deleting a heading, its old sidecar identity is obsolete.
If the affected date is wholly in one journal, its observed order can rebuild
the metadata. On a split date, a heading absent from the sidecar in the
working journal is new and keeps its position relative to its same-date
working neighbours, including entries naming nothing. Only when no known
same-date working heading constrains it does it follow all known ties.
An absent heading in an archive is lost history: that date stays
pending. Recover matching metadata/headings from Git history or
`.praukron/backup/<timestamp>/`; never fill arrays by guessing. Renaming a
working heading creates a new identity under this rule; a renamed archived
heading requires history repair. Body-only edits retain identity. A rewrite
for another date preserves saved names of a held date, even stale names.

For a deleted or unusable sidecar, first run `validate` and compare against
trusted history. If all headings for every date are together in one
journal, remove the broken sidecar and the next successful journal move
rebuilds it. Otherwise recover matching ordering information from Git or the
backups, reconciling later journal edits before retrying. The first archive's
preimage backup records a new sidecar as absent: use its original journal to
recover order, not a nonexistent sidecar copy. Undoing the whole archive is
safe only when that also preserves subsequent work; metadata repair after
later edits is a separate owner reconciliation. A coherent permutation of
complete cross-file metadata cannot be detected from separated journals
alone, so retain its history and backups.

### Writing records without editing files

Agents record tasks, criterion results, status changes, journal entries and
Acceptance Change Requests with structured write commands, and code references
with `ref add` and `ref set`
(see [Which code each task touched](#which-code-each-task-touched)). Each reads a small JSON payload and prints one JSON line, so the
cost of a write follows the size of the record, not of `TASKS.md` or
`ACCEPTANCE.md` ([SPEC §2.6](SPEC.md#26-structured-writes), measured in
[benchmarks](benchmarks.md)). `--schema` prints a command's payload and an
example, `--dry-run` shows what would be written without writing it, and
`--help` says when to use the command and when not to.

**The starting point.** The examples below form one ordered sequence. Run them
in a scratch project whose chronicle has a thesis statement, this module in
`MODULES.md`, and nothing else (the `Phase: P-NONE` module holds work that
belongs to no phase):

```text
## M-FOUNDATION — Foundation
- Phase: P-NONE
- Outcome: The project can be built and checked.
```

and this task, written by hand at the end of `TASKS.md`. It has no contract
yet (`- AC: none`), so `praukron validate` reports `unknown-contract` until
step 1 adds one:

```text
## T-DOCS-02: Review the guide
- Status: TODO
- Module: M-FOUNDATION
- Domain: execution
- Validation: UNTESTED
- Dependencies: none
- Owner: unassigned
- AC: none
- Evidence: —
- Governed by: none
```

The outputs are what the commands print for LF files; yours differ only in
revisions (a hash of the record's bytes, so CRLF files hash differently) and
dates. JSON output escapes non-ASCII, so `—` prints as `—`. On POSIX the
payload is piped in with `echo '…' | praukron … --input -`; on PowerShell save
the JSON to a file and pass `--input payload.json`.

**1. Give an existing TODO task its contract.** `task add` always writes a
contract or names an existing one, so `contract add` is for a task that was
written by hand or is missing its contract. Take the task's revision first
from `context <task>`, `explain <task>` or `retrieve <task>`. Only for a record
not yet read, sixteen zeros are a fallback: the refusal returns it. The
zero-revision examples below demonstrate that fallback.

```console
$ echo '{"id":"AC-T-DOCS-02","task":"T-DOCS-02","title":"Review the guide","expectTaskRevision":"0000000000000000","criteria":[{"text":"Given the guide, When a reviewer follows it, Then every example runs.","class":"RUNTIME"}]}' | praukron contract add --input -
{"ok":false,"operation":"contract.add","error":{"code":"stale-revision","message":"task has changed; retry with expectTaskRevision 500d120c1d094409","field":"expectTaskRevision"},"written":false,"current":{"recordId":"T-DOCS-02","source":"TASKS.md#T-DOCS-02","revision":"500d120c1d094409","record":"## T-DOCS-02: Review the guide\n- Status: TODO\n- Module: M-FOUNDATION\n- Domain: execution\n- Validation: UNTESTED\n- Dependencies: none\n- Owner: unassigned\n- AC: none\n- Evidence: —\n- Governed by: none\n"}}
$ echo $?
1

$ echo '{"id":"AC-T-DOCS-02","task":"T-DOCS-02","title":"Review the guide","expectTaskRevision":"500d120c1d094409","criteria":[{"text":"Given the guide, When a reviewer follows it, Then every example runs.","class":"RUNTIME"}]}' | praukron contract add --input -
{"ok":true,"operation":"contract.add","recordId":"AC-T-DOCS-02","source":"ACCEPTANCE.md#AC-T-DOCS-02","revision":"e004d9c19957e312","validation":"passed","written":true,"refreshed":true}
```

**2. Add a task with its contract.** One write; either both records appear or
neither does. The `revision` in the result is what the next update of this task
must quote.

```console
$ echo '{"id":"T-DOCS-01","title":"Write the retry guide","module":"M-FOUNDATION","domain":"execution","dependencies":[],"contract":{"id":"AC-T-DOCS-01","title":"Retry guide","criteria":[{"text":"Given a refused write, When the guide is read, Then the next step is clear.","class":"INSPECTION"}]}}' | praukron task add --input -
{"ok":true,"operation":"task.add","recordId":"T-DOCS-01","source":"TASKS.md#T-DOCS-01","revision":"9101852277a8233c","validation":"passed","written":true,"refreshed":true}
```

To record several steps in one call, give `batch apply` an `operations` list.
Each entry is the payload of one of the commands above plus `"op"`, the
command's name. Take the task's and the contract's revisions from
`praukron context T-DOCS-01` once, and give every operation on that record the
same revision:

```console
$ cat done.json
{"operations":[
  {"op":"task update","id":"T-DOCS-01","expectRevision":"0123456789abcdef","set":{"status":"WIP","owner":"worker"}},
  {"op":"criterion set","criterion":"AC-T-DOCS-01-01","expectRevision":"fedcba9876543210","state":"PASS","evidence":"Reviewed the guide."},
  {"op":"task update","id":"T-DOCS-01","expectRevision":"0123456789abcdef","set":{"status":"DONE","evidence":"Guide reviewed; criterion PASS."}},
  {"op":"journal append","title":"Guide complete","body":"Reviewed T-DOCS-01."}
]}
$ praukron batch apply --input done.json
```

Operations run in order under one lock and keep their command's rules; the
batch validates once and refreshes once. If any operation is refused, nothing
is written, and the refusal names its zero-based `index` and its `op`; a stale
revision names the revision to retry the whole batch with. Success lists each
operation's result and the final revision of every section written, keyed by
`file#anchor`. A section an earlier operation in the same batch created, such
as a new task, takes `"$previous"` instead of a revision. `--dry-run` checks the
whole batch without writing, and `praukron batch apply --schema` describes every
operation. If only the refresh fails, rerun `compile` and `graph`.

**3. Claim it.** Take `expectRevision` from the task's `revision` in `context`,
`explain` or `retrieve`, or from the last write result. A stale one is
refused and the refusal returns the current revision and record.

```console
$ echo '{"id":"T-DOCS-01","expectRevision":"0000000000000000","set":{"status":"WIP","owner":"worker"}}' | praukron task update --input -
{"ok":false,"operation":"task.update","error":{"code":"stale-revision","message":"T-DOCS-01 changed: expected revision 0000000000000000, current 9101852277a8233c; retry with currentRevision","field":"expectRevision","currentRevision":"9101852277a8233c","section":"## T-DOCS-01: Write the retry guide\n- Status: TODO\n- Module: M-FOUNDATION\n- Domain: execution\n- Validation: UNTESTED\n- Dependencies: none\n- Owner: unassigned\n- AC: AC-T-DOCS-01\n- Evidence: —\n- Governed by: none"},"written":false}

$ echo '{"id":"T-DOCS-01","expectRevision":"9101852277a8233c","set":{"status":"WIP","owner":"worker"}}' | praukron task update --input -
{"ok":true,"operation":"task.update","recordId":"T-DOCS-01","source":"TASKS.md#T-DOCS-01","revision":"864c26d8af8f1583","validation":"passed","written":true,"refreshed":true,"capture":{"status":"skipped","reason":"not a Git repository"}}
```

`WIP` dates the claim. The task's contract is now frozen: `contract add` for it
is refused with `frozen-contract`, and no command changes a criterion's text or
class. The task gains a `Frozen:` line, a fingerprint of each criterion, so a
hand edit of a criterion's text or class, or an added or removed criterion,
fails `validate` (ADR-078). A criterion's state and evidence stay writable.

Two more fields can be set in the same way (ADR-074). `{"id":"T-DOCS-01",
"expectRevision":"<revision>","set":{"validation":"AI_REVIEWED"}}` records a
review; `HUMAN_VERIFIED` is refused, because only a person verifies. The one
exception is a grilling ticket you answered at a terminal (see
[Working a grilling ticket](#working-a-grilling-ticket)).
`{"id":"T-DOCS-01","expectRevision":"<revision>","addGovernedBy":["ADR-074"]}`
appends an existing ADR to `Governed by`; an id already listed is skipped and
named in `alreadyGoverned`, and entries are never removed or reordered.

When a decision withdraws or supersedes a task, so that it will never be done,
do not leave it `TODO` and do not mark it `DONE`. Record the decision first,
then `{"id":"T-DOCS-01","expectRevision":"<revision>","set":{"status":"WITHDRAWN","withdrawnBy":["ADR-074"]}}`.
The task gains `- Withdrawn by: ADR-074`. It no longer counts as open, done,
ready, blocked or late anywhere; `status` lists it on its own `withdrawn` line.
A task that depended on it stays blocked and its blocker says the dependency was
withdrawn and by which decision, until you remove or replace that dependency.
The owner's `archive` moves a withdrawn task as it moves a `DONE` one, under the
same rules. Without a decision the write is refused, and so is a hand edit at `validate`.

**4. Record a criterion's result.** The revision is the contract's, not the
criterion's; take each criterion's `revision` from `context`, `explain` or
`retrieve` first. A stale one returns the current criterion line and revision.

```console
$ echo '{"criterion":"AC-T-DOCS-01-01","state":"PASS","evidence":"reviewed docs/GUIDE.md","expectRevision":"0000000000000000"}' | praukron criterion set --input -
{"ok":false,"operation":"criterion.set","error":{"code":"stale-revision","message":"criterion changed; retry with currentRevision (currentCriterion is the current line)","field":"expectRevision","currentCriterion":"- `AC-T-DOCS-01-01` — Given a refused write, When the guide is read, Then the next step is clear. `INSPECTION` · `NOT_RUN`","currentRevision":"385b53f179252d79"},"written":false}

$ echo '{"criterion":"AC-T-DOCS-01-01","state":"PASS","evidence":"reviewed docs/GUIDE.md","expectRevision":"385b53f179252d79"}' | praukron criterion set --input -
{"ok":true,"operation":"criterion.set","recordId":"AC-T-DOCS-01-01","source":"ACCEPTANCE.md#AC-T-DOCS-01","revision":"5d4e9c10edee6b33","validation":"passed","written":true,"refreshed":true}
```

Evidence is one line. Sending the same values again with the new revision is a
successful no-op that returns the same revision:

```console
$ echo '{"criterion":"AC-T-DOCS-01-01","state":"PASS","evidence":"reviewed docs/GUIDE.md","expectRevision":"5d4e9c10edee6b33"}' | praukron criterion set --input -
{"ok":true,"operation":"criterion.set","recordId":"AC-T-DOCS-01-01","source":"ACCEPTANCE.md#AC-T-DOCS-01","revision":"5d4e9c10edee6b33","validation":"passed","written":true,"refreshed":true}
```

**5. Close the task.** `DONE` needs every criterion `PASS` and evidence. The
refusal names the rule and the next step.

```console
$ echo '{"id":"T-DOCS-01","expectRevision":"864c26d8af8f1583","set":{"status":"DONE"}}' | praukron task update --input -
{"ok":false,"operation":"task.update","error":{"code":"evidence-required","message":"DONE needs recorded evidence; include set.evidence","field":"evidence"},"written":false}

$ echo '{"id":"T-DOCS-01","expectRevision":"864c26d8af8f1583","set":{"status":"DONE","evidence":"Guide reviewed; AC-T-DOCS-01-01 PASS."}}' | praukron task update --input -
{"ok":true,"operation":"task.update","recordId":"T-DOCS-01","source":"TASKS.md#T-DOCS-01","revision":"406567c8185533f1","validation":"passed","written":true,"refreshed":true,"capture":{"status":"skipped","reason":"the task has no Claimed at commit"}}
```

This example runs outside a Git repository, so both replies say capture was
skipped and why, and the writes are otherwise unchanged. In a Git repository
the claim also records the current commit as `Claimed at` (`"capture":
{"status":"recorded","commit":"<sha>"}`), and the close records every file
changed since that commit, the working tree and untracked files included, as
observed references in `CODE.md`, and with each changed Python file the
functions, classes and methods whose lines changed:

```json
"capture":{"status":"captured","references":9,"files":3,"symbols":6,
  "base":"2ad8fafd1f0d823550701da785b47b0cf984d1c8","head":"4d3db3177202fc2329b5e19ea22f36a6f5889573",
  "workingTree":true,"alreadyRecorded":0,"unresolved":0,
  "symbolsUnresolved":[{"path":"web/app.js","reason":"no deterministic symbol extractor for this file type"}]}
```

That reply is from the example in
[Which code each task touched](#which-code-each-task-touched), which shows what
was recorded and how to read and correct it.

An `Authority: owner` task is never closed this way (`owner-held`), and no
command sets `HUMAN_VERIFIED`, except on a grilling ticket the owner answered
with `respond <ticket> GUIDE --confirm`.

**6. Append a journal entry.** The heading is `## <date> — <title>`; the date
defaults to today. Repeating the request is refused instead of duplicated.

```console
$ echo '{"date":"2026-10-15","title":"Progress","body":"Wrote the guide."}' | praukron journal append --input -
{"ok":true,"operation":"journal.append","recordId":"2026-10-15 — Progress","source":"JOURNAL.md#2026-10-15 — Progress","revision":"d6736f9a94268793","validation":"passed","written":true,"refreshed":true}

$ echo '{"date":"2026-10-15","title":"Progress","body":"Wrote the guide."}' | praukron journal append --input -
{"ok":false,"operation":"journal.append","error":{"code":"duplicate-heading","message":"journal heading already exists: 2026-10-15 — Progress; the entry is already recorded, or change the title or date"},"written":false}
```

**7. Ask to change a frozen criterion.** `T-DOCS-01` is `DONE`, so its
contract is frozen. `acr add` records an Acceptance Change Request for the owner
and leaves the criterion as it is. The tool assigns the id, and a second
undecided request for the same criterion is refused.

```console
$ echo '{"task":"T-DOCS-01","criterion":"AC-T-DOCS-01-01","proposed":"Given a refused write, When the guide is read, Then the next step and its command are clear.","reason":"Naming the step without its command still costs a lookup."}' | praukron acr add --input -
{"ok":true,"operation":"acr.add","recordId":"ACR-001","source":"ACCEPTANCE.md#ACR-001","revision":"43ec7fe3e6d22d2a","validation":"passed","written":true,"refreshed":true}

$ echo '{"task":"T-DOCS-01","criterion":"AC-T-DOCS-01-01","proposed":"Given a refused write, When the guide is read, Then the next step and its command are clear.","reason":"Naming the step without its command still costs a lookup."}' | praukron acr add --input -
{"ok":false,"operation":"acr.add","error":{"code":"duplicate-request","message":"ACR-001 for AC-T-DOCS-01-01 is still undecided; wait for the owner's decision, or add to that request by hand","field":"criterion","openRequest":"ACR-001"},"written":false}
```

The owner decides by editing the request's `Decision:` line, and edits the
criterion only if the request is accepted.

A refusal changes nothing and exits 1. If a write succeeds but its refresh
fails (`"written":true,"refreshed":false`), do not repeat it; run
`praukron compile && praukron graph`. If another writer
holds the lock (`locked`), wait and retry.

### CodeGraph (optional)

```sh
praukron codegraph status     # available? index healthy?
praukron codegraph setup      # asks, then builds the project-local .codegraph/ index
praukron codegraph setup --wire-agents   # also offers `codegraph install`, which edits user-level agent config
praukron codegraph doctor
praukron codegraph uninit
```

Praukron works the same without it. Give a task `- Files:` and `- Symbols:`
lines to seed its code query.

CodeGraph, like any graph provider, is a third-party program. Praukron does
not control or inspect what it sends over the network, telemetry included;
handling that is yours: check its documentation and settings and decide for
yourself. Praukron itself
sends nothing, and nothing in [Which code each task touched](#which-code-each-task-touched)
uses a provider.

### The embedded graph library (optional)

Praukron can load its own code graph library, built from `native/graph/`
(crowbett/codegraph behind a small C interface), in process: no daemon, no
separate program. Its commands are named `engine` so that they are not
confused with `praukron graph`, which draws the task graph, or with
`praukron codegraph`, which drives the separately installed CodeGraph.

```sh
praukron engine status            # present? where from? engine commit and interface version
praukron engine status --json
praukron engine index             # index this repository, or refresh it after edits
praukron engine index --full      # re-read every file
praukron engine export            # the whole graph as one JSON document on standard output
praukron engine export --output graph.json
praukron engine map T-BILL-01     # a task's code with its graph neighbours, by source
praukron engine map src/billing/invoice.py#Invoice.total --json   # a symbol's tasks and neighbours
praukron engine impact T-BILL-02  # what the task's change runs into, to depth 2
praukron engine impact T-BILL-02 --depth 1 --exact --json   # direct callers, exact edges only
praukron engine overlap           # WIP tasks touching the same code, as information
praukron engine search invoice total   # ranked symbols; ripgrep or a scan where no index can answer
praukron engine query callers Invoice.total   # routed: the sources in order, each one asked shown
praukron engine query callers Invoice.total --source engine   # one named source, one question
```

Praukron looks for the library in one place, and the first match wins:

1. the file named by the `PRAUKRON_GRAPH_LIB` environment variable, when it is
   set and not empty; if it names no file, that is reported as an error and
   nothing else is tried;
2. `.praukron/lib/<platform>/<file>` in the repository, where `<platform>` is
   `macos-arm64`, `macos-x86_64`, `linux-x86_64` or `linux-arm64`, the names
   the `Graph library` workflow gives its build artifacts, and `<file>` is
   `libpraukron_graph.dylib` on macOS and `libpraukron_graph.so` on Linux.

The platform subdirectory lets each machine find the build made for it, whether
you copy one library or several into a working copy. Windows has no default
place.

No library is a normal state: every other command works exactly as in 4.0.0
and never loads it, and the `engine` commands say that none is present and
succeed (`export` says so on standard error, so its standard output stays
JSON). A library that cannot be used, because the file is not a library, it
reports another interface version than Praukron supports, it lacks a symbol,
or a call fails, is reported in one line with exit status 1; no chronicle
record is touched.

The index is the library's SQLite store at `.praukron/engine/graph.db`. It is
derived output like `.praukron/compiled/`: the directory carries its own
`.gitignore` that ignores everything in it, no record cites it, `validate`,
`compile`, `context` and `retrieve` never read it, and it is safe to delete.

Praukron hands the library the repository root and nothing it read from a
file. The library walks the files itself: it reads and indexes every file that
Git does not ignore and that is not hidden, whatever the file holds. Praukron
keeps no list of secret files, so keep a file that holds a secret out of the
index by ignoring it in Git, with `.gitignore` or, for this checkout only,
`.git/info/exclude`. The same rule keeps it out of a capture.
The first `engine index` reads every file; later runs refresh only what
changed. `export` reads that index, and its `counts` are the library's own:
files, symbols, nodes, edges, and import, non-import and resolved edges. The
document also names its `source` (`graph-library`), the library it came from,
and the repository.

`engine map` joins that index to the task-code references. Given a task it
lists the files and symbols the task touched, the engine nodes each matches,
the resolved edges among them and to their direct neighbours, the edges the
engine left unresolved from them, and the references that match no node, with
the reason (`not-indexed`, `file-absent`, `symbol-absent`, `no-path`,
`other-repository`). Given a path, or `path#Qualified.symbol`, it lists the
tasks whose references touch it and its neighbours. Every item names its
source, and the sources are never merged:

- `engine`: a node or edge the engine resolved;
- `engine-unresolved`: an edge to a name the engine could not place. That is
  unknown, not "no relation": an agent reads the code and records what it
  finds with `ref add` and `"source":"agent"`, with its evidence;
- `reference:git_diff` and `reference:static_analysis` (recorded by Git
  capture), `reference:agent`, `reference:manual` (by hand): the references as
  recorded, each with its verification state.

A reference matches by its path, then by its name inside the file
(`Class.method`, `outer.inner`); a name written with the engine's module
prefix or with `::` is read as the name inside the file, and a bare member
name matches when one member of the file has it. `map` reads the index with
Python's `sqlite3` alone, read only, so an index written on another machine
is readable where no library is installed. With no index it answers from the
references alone, says that no graph is present, and succeeds. It writes
nothing: no engine node or edge reaches the chronicle.

`engine impact <task>` answers the forward question: what a planned change
runs into. It starts from the task's current references, planned and
observed, matches them to nodes as `map` does, and follows resolved edges
backwards to the code that calls, imports, inherits or refers to them, one
step at a time, to `--depth N` (default 2). A class counts with its members
and a file with its symbols. The answer states the depth and how many nodes
it reached, and counts the nodes at the limit whose callers were not
followed. Each path carries the mark of every edge on it (`exact`, `likely`,
`name_only`, or none for an import); `--exact` follows `exact` edges only and
says how many it left. A task is reached when one of its current references
names the same file and either side is the whole file, or its symbol is the
reached one, a member of it, or encloses it.

The result is grouped by decision. For each decision of the reached tasks,
other than the task's own: its standing (in force, superseded with what
replaced it, or not accepted), the tasks through which the change reaches it,
the shortest path spelled out, and for each task how its references were
recorded, its frozen criteria (a contract freezes when its task is `WIP`) and
its inherited invariants. The task's own decisions are listed apart, with the
reached tasks they also govern; reached tasks under no other decision are
listed last.

Unknown is never shown as nothing. A reference that matches no node, an edge
the engine left unresolved from a touched or followed node, or an unresolved
edge elsewhere that bears its name (a caller the engine could not place)
marks further reach from that item as unknown. Without an index the answer
covers only the code the task references and the tasks whose references lie
on it, says that reach through the graph is unknown, and succeeds. A task
with no reference is told to record the files and symbols it plans to touch
with `praukron ref add` (`Scope: planned`).

The answer is what the change must be checked against. It does not decide
whether anything conflicts: read each item, and record your conclusion in the
chronicle, as a journal entry, a decision, or an Acceptance Change Request.
It writes nothing itself.

`engine overlap` tells two tasks in progress that they may be working on the
same code. Over every `WIP` task's current references, planned and observed,
it reports a direct file overlap when two tasks reference the same file, and a
direct symbol overlap when they name the same symbol, or one encloses the
other. Where the index can be read it adds a potential dependency overlap,
labelled `derived`, when one resolved edge leads from code one task references
to code the other references; without an index it still reports the direct
overlaps and says dependency overlap is unknown. It is information only:
nothing is refused, locked, assigned or scheduled, and claiming, updating or
closing either task works as before. Settle the overlap between the people or
agents doing the work, and record what you decide in the chronicle.

`engine search` is the last fallback beneath the graph, and needs neither the
library nor ripgrep. Several words find the index's symbols ranked by BM25,
through SQLite's full-text search (FTS5) in Python's own `sqlite3`; each
result gives its kind, qualified name, path and lines. The answer names its
source and says when the index was built and at which commit (`engine index`
records the commit beside the store; an index built otherwise says the commit
is unrecorded). A result whose file changed after the build is marked as
older than the file: read the file before trusting the lines.

When a step cannot answer, the search says which and why, and the next one
answers: without FTS5 in this Python, or without an index, ripgrep answers
where the machine has `rg`, and otherwise a scan of the files in Python.
`--exact` and `--regex` never use the index: an exact string or a pattern is
answered from the files as they are now. Hidden files and files Git ignores
are skipped unless you ask for them with `--hidden` and `--no-ignore`. A
search reads the index read only and never refreshes it; run `engine index`
for that.

```sh
praukron engine search invoice total          # ranked symbols, from the index when it can
praukron engine search --exact "total(" --json   # the files as they are now
praukron engine search --regex "def .*_total" --hidden --no-ignore --limit 50
```

#### Getting the library

The installer does not deliver the library yet, and no release carries it.
Today you take it from the `Graph library` workflow in GitHub Actions, which
builds it on pull requests that change the library or its loader, and on
demand:

1. Open a successful run of the workflow and download the
   `praukron-graph-<platform>` artifact for your machine. It holds the library
   file and a `build-info.json` with its size and SHA-256.
2. Put the file at `.praukron/lib/<platform>/` in your repository, or anywhere
   else and name it in `PRAUKRON_GRAPH_LIB`.
   The library is a built file and is not committed to the repository.
   Nothing ignores `.praukron/lib/` yet; that comes with the planned delivery
   by the installer. Until then, keep the file out of your commits by hand.
3. Run `praukron engine status`. It says where the library was found and which
   engine commit and interface version it reports.

The `praukron-graph-notices` artifact of the same run holds the third-party
notices and the bill of materials for every crate and grammar compiled in.
Each library is about 15 to 17 MB. The Linux builds need glibc 2.39 or later.
Windows is out of scope. To build it yourself instead, see
[`native/graph/README.md`](../native/graph/README.md).

#### Sources and freshness

`engine status` also lists the sources Praukron asks for structural answers,
in their order (`engine`, `agent-relations`, `definitions`,
`task-code-references`, `search`), each available or not with its version;
the index as fresh, stale, indexing, unavailable or unknown, with the commit
it was built at and when it was created and last refreshed; and whether the
engine supports incremental indexing, branch isolation and indexing an
uncommitted working tree, each with how that is known. An index is fresh only
at the checked-out commit with the working tree as it was when indexed; edit
a file and it is stale until you run `praukron engine index` again. Nothing
refreshes it for you: not a query, not `status`, not the dashboard, which
shows the same list under *Code sources*.

`praukron engine query <operation> <subject> --source <source>` asks one
source one question (`callers`, `callees`, `definition`, `references`,
`search`). The answer names its source, the engine commit and interface
version when the source is the engine, the indexed revision, a status, its
completeness and whether `--limit` cut it. A source that lacks the operation
says `unsupported`; a missing or failing library says `absent`,
`load-failed` or `call-failed`. The command exits 0 either way.

Leave out `--source` and the query is routed. A task id, a decision id, a
file path or `path#symbol` is answered from the records and task-code
references, and the graph is not asked. A bare symbol or words walk the
sources in order: a source that lacks the operation, has no usable library,
fails, reads a stale or incompatible index, or finds nothing is left, and the
next is asked. An answer that names nothing matching what you asked, says it
is cut, or leaves a call unresolved is *partial*, and the walk goes on; a
whole answer ends it. The built-in search never replaces a partial answer to
another operation: that first partial answer is kept. The result lists each source asked, why it was left,
its latency, its output size and what it added, and says so when graph data
was not used because only the built-in search answered.

#### What the figures mean

`engine status` and `engine index` print files, symbols and *non-import
edges*; `export` returns every node and edge and its `counts`. An edge is one
relation the engine found in the source, of kind `call`, `ref`, `impl`,
`inherit`, `import` or `value`. Its `source` is the enclosing symbol, or
the file for a reference at file level.

An edge is *resolved* when the engine could tell what it reaches: its `target`
is that symbol, or for an import the file. An edge is *unresolved* when it
could not: `target` is `null`, and `name` says what the source code referred
to. An unresolved edge means the relation is unknown. It never means there is
no relation. `resolved_non_import_edges` divided by `non_import_edges` is the
share the engine resolved.

For scale, measured by the maintainers (self-reported) on the Praukron repository itself on macOS ARM64: 105 files
indexed in 0.40 s with a peak of 96 MB of memory, giving 3,240 nodes, 36,202
edges and an index file of 5.5 MB.

#### Limits

- On the Praukron repository the engine resolved about 30 % of the edges that
  are not imports. Python is a dynamic language: most of the rest are method
  calls on a value whose type the engine does not know.
- A relative import, `from . import x`, is attributed to the package file, not
  to `x`.
- Grammars are bundled for C, C++, Go, JavaScript, Python, Rust and
  TypeScript. SQL is not indexed.
- TypeScript and JavaScript imports written through a path alias, such as
  `from "@/lib/auth"`, resolve through `compilerOptions.paths` and `baseUrl`
  of the nearest `tsconfig.json` or `jsconfig.json` above the importing file,
  following `extends` by relative path. An `extends` that names a package, a
  pattern with more than one `*` and `package.json` `imports` and `exports`
  stay unresolved. The counts `engine index` prints are taken after this step.
- A resolved edge can be wrong. On Rust, measured on ripgrep 16.0.0 (105
  files, indexed in 1.00 s), the engine resolved 51 % of the non-import edges.
  An independent audit of a sample found 28 of 30 resolved call edges right and
  2 wrong, 14 of 30 unresolved edges to be misses inside the workspace, and 7
  of 30 definitions with a shortened qualified name. These are counts on a
  sample, not an accuracy, and self-reported: the raw output of these
  measurements and of the audit is not published. The engine marks each edge `exact` or `likely` in
  its `confidence`, and `engine map` shows it on every edge.
- Data flow and user flow are not produced. The graph does not replace reading
  the code, a language server or a type checker, and it is not a code search:
  text search already finds code.

#### How it fits with task–code references

The engine's graph and [task–code references](#which-code-each-task-touched)
are kept apart. `praukron engine map` joins them for reading and keeps each
item under its source, as described above. A relation the engine leaves
unknown is recorded as a reference with `Source: agent`, its evidence and a
`Confidence`; it stays unverified until someone checks it. The work workflow
tells an agent to do this for the symbols of its own task.

Two questions are what this is for: why a piece of code is as it is, from a
symbol back to the tasks and decisions behind it, and what a planned change
will run into, the code within its reach and the decisions attached to that
code. The first is answered by `praukron why <path|path#symbol|directory>`
(see [Why is this code as it is](#which-code-each-task-touched) below), from
the chronicle alone. The second is answered by `praukron engine impact <task>`
(above), which lists what a change must be checked against; whether it
conflicts stays a judgment the reader makes and records.

The following are planned and not in `main`, in this order: a view of the task
map in the dashboard; the library delivered by the
installer and the release; and a container fallback and a PostgreSQL store for
large codebases.
[How the code relates to itself](code-graph.md#how-the-code-relates-to-itself)
shows the layers in the order a question will fall through them.

### Architecture layers

A project may name the layers of its own architecture in
`.praukron/chronicle/LAYERS.md`. The file is optional: a new installation
adds it with no layer in it, and an upgrade neither adds nor replaces it.
Record a layer by hand, one section each:

```markdown
## L-ENTRY: Entry points
- Order: 1
- Paths: src/app/cli.py, src/app/server.py

## L-CORE: Core
- Order: 2
- Paths: src/app/core/, src/app/*_service.py
```

`Order` is a whole number, 1 the top layer, and no two layers share one; a
layer is meant to depend only on layers with a larger order. Each entry of
`Paths` is repository relative: without `*`, `?` or `[` it claims that file
or everything under that directory; otherwise it is a pattern over the whole
path, in which `*` also crosses `/`. A file two layers claim belongs to the
first in order. `praukron validate` reports, as warnings naming the layer and
the path, a path two layers claim and a path that matches no file; an
unreadable `Order`, a repeated one or a layer with no `Paths` is an error of
the record.

```sh
praukron engine layers [--json]   # the architecture map, as text or JSON
```

`praukron engine layers` and the Architecture map section of the dashboard's
Audit › Records draw the same map from the graph index, read with `sqlite3`
as `engine map` reads it; no library is loaded. The code is grouped under the
recorded layers in their order, each layer split into parts by directory, and
a file no layer claims is shown as unassigned. Without a recorded layer the
layers are derived from the resolved imports: files are grouped by
directory, parts that import each other in a cycle share a layer, and a
part's layer is the longest chain of imports below it. The map says whether
its layers were recorded or derived. Without an index it holds no code and
says so.

The map is derived and never authority. Imports between layers are counted.
A dependency from a lower layer to a higher one, and a cycle between layers,
are listed as findings with each importing file and line and the file it
imports. A finding is for a reader to judge, not a verdict: it is never an
error of `validate` and never blocks a write. An import the engine resolved
only to a package's `__init__.py` counts as an import of the modules it binds
by name, marked `binding`.

### Planning with a map

Some work cannot be planned yet, because the questions that decide it are
still open. A map plans that work by its questions. It is a module marked
`- Map: wayfinder` in `MODULES.md`, and its tasks are tickets: each ticket
holds one question, and a dependency between two tickets means one question
waits for the answer to the other. A ticket has one of four types:

| Ticket | Answered by | Who closes it |
|---|---|---|
| `research` | reading and looking things up; findings go under `.praukron/evidence/` | the agent |
| `grilling` | questions to the owner, until the owner types the answer at a terminal | the agent, after the owner's typed answer |
| `prototype` | something built to learn from, kept out of the real code | the owner |
| `task` | an action such as opening an account | the owner |

The records work in every installation. The optional Wayfinder extension adds
the agent skills that drive them: upstream's `wayfinder` skill charts and works
a map, and calls `grilling` and `research` for those tickets.

Everything below was run in a new project installed from a checkout with
`--no-link`, so each command is written `.praukron/praukron`; with the
launcher, `praukron` is the same. The ids `ADR-001`, `ADR-002` and `R-1` are
records of that example project. Like any project with a module, it needs a
thesis first: its `THESIS.md` was given
`- Statement: A small shop sells to customers who keep their own books.`
and committed before the map was charted. Without it, `validate` fails with
`missing-thesis`. Commit ids, and the revisions of a claimed task, differ in
every project.

#### Installing the extension

```sh
sh ./install.sh new <dir> --no-link --with-wayfinder
```

Among its usual lines, the installer prints:

```text
Wayfinder extension installed; its tracker document is .praukron/wayfinder/TRACKER.md
```

The one-line install takes the same flag (`… | sh -s -- --with-wayfinder`).
It installs the latest published release; the extension ships since 4.3.0,
so with an older release add `--ref main`.

The extension adds these files, and nothing else:

| File | What it is |
|---|---|
| `.agents/skills/wayfinder/`, `grilling/`, `research/` | upstream's three skills, unchanged, each `SKILL.md` with its `agents/openai.yaml`; hosts such as Codex read this directory |
| `.claude/skills/wayfinder/SKILL.md`, `grilling/SKILL.md`, `research/SKILL.md` | the same three `SKILL.md` files, byte for byte, where Claude Code reads skills |
| `.praukron/wayfinder/TRACKER.md` | how this project charts a map, adds, wires, claims and resolves tickets, and rules one out of scope, as exact commands, and the upstream steps Praukron refuses |
| `.praukron/wayfinder/UPSTREAM.md`, `LICENSE` | where the skills came from (repository, pinned commit, hashes), what they call, and upstream's MIT licence |
| `## Agent skills` in the Praukron block of `AGENTS.md` | the pointer the `wayfinder` skill looks for to find its tracker document |

A skill of the same name that you already keep under `.claude/skills/` is left
alone; the installer says so and stages its own copy under
`.praukron/upgrade/`. Upgrades keep the extension, and keep any of its files
you edited, with the new version staged under `.praukron/upgrade/`. If you
edited the Praukron block of `AGENTS.md`, your block is kept: the pointer is
still added when the block has no `## Agent skills` line, and removed when its
lines are exactly the shipped ones.

To remove it:

```sh
sh ./install.sh existing <dir> --no-link --without-wayfinder
```

```text
Wayfinder extension removed; map records stay in the chronicle.
```

The removal refuses, and writes nothing, when one of its files was edited.
Your maps are chronicle records and stay valid. The skills expect an agent
host with a Skill tool and subagents.

#### Charting a map

Charting names the destination, writes down what every session should know,
and keeps what is still vague as "not yet specified". It adds only the tickets
whose question can be stated precisely now; more are added as answers
surface them. There is no structured write that creates a module, so the map
is appended to `MODULES.md`, checked and compiled:

```sh
cat >> .praukron/chronicle/MODULES.md <<'EOF'

## M-EXPORT — Customer export
- Phase: P-NONE
- Outcome: Customers can download their order history in a file their accounting tool imports.
- Map: wayfinder
- Notes: Read the support tickets about exports before charting.
- Not yet specified: Whether exports run on demand or on a schedule.
EOF
.praukron/praukron validate
.praukron/praukron compile && .praukron/praukron graph
```

`Outcome` is the destination. `Notes` and `Not yet specified` are optional
fields of any module; a module without them compiles as before.

Each ticket is a `task add` with `ticket` set and a one-question contract:

```sh
.praukron/praukron task add --input - <<'EOF'
{"id":"T-EXPORT-01","title":"Which file formats do our customers' accounting tools import?","module":"M-EXPORT","domain":"execution","dependencies":[],"ticket":"research","contract":{"id":"AC-T-EXPORT-01","title":"Which file formats do our customers' accounting tools import?","criteria":[{"text":"Given the question which file formats our customers' accounting tools import, When the ticket is resolved, Then its answer is recorded as the ticket's evidence.","class":"INSPECTION"}]}}
EOF
```

```text
{"ok":true,"operation":"task.add","recordId":"T-EXPORT-01","source":"TASKS.md#T-EXPORT-01","revision":"20659f02d1be83a5","validation":"passed","written":true,"refreshed":true}
```

`T-EXPORT-02` (grilling, "Which export format do we offer first?") is added
the same way. A `prototype` or `task` ticket may change the repository, so
without `"authority":"owner"` it is refused:

```text
{"ok":false,"operation":"task.add","error":{"code":"ticket-needs-owner","message":"a prototype ticket may change the repository, so only the owner closes it; include authority owner","field":"authority"},"written":false}
```

With `"authority":"owner"` it is written, and so is `T-EXPORT-04`, a `task`
ticket. A `ticket` on a task outside a map is refused too
(`ticket-outside-map`).

Once the tickets exist, wire them: the grilling ticket waits for the research.
`addDependencies` and `removeDependencies` change the dependencies of a `TODO`
task only:

```sh
.praukron/praukron task update --input - <<'EOF'
{"id":"T-EXPORT-02","expectRevision":"cb3aaf14bab819e1","addDependencies":["T-EXPORT-01"]}
EOF
```

```text
{"ok":true,"operation":"task.update","recordId":"T-EXPORT-02","source":"TASKS.md#T-EXPORT-02","revision":"16aa8b5aeaf3b085","validation":"passed","written":true,"refreshed":true}
```

A task cannot wait for itself:

```text
{"ok":false,"operation":"task.update","error":{"code":"self-dependency","message":"T-EXPORT-02 cannot depend on itself; name another task; a task never depends on itself","field":"addDependencies"},"written":false}
```

An unknown id (`unknown-dependency`), a cycle (`dependency-cycle`), a task that
is no longer `TODO` (`dependencies-frozen`) and a stale revision are refused
too. The map now reads:

```sh
.praukron/praukron context --module M-EXPORT --text
```

```text
M-EXPORT — Customer export (P-NONE, map: wayfinder)
Outcome: Customers can download their order history in a file their accounting tool imports.
Notes: Read the support tickets about exports before charting.
Not yet specified: Whether exports run on demand or on a schedule.
Frontier (3):
  T-EXPORT-01 [research]: Which file formats do our customers' accounting tools import?
  T-EXPORT-03 [prototype]: Does a file of 10,000 orders open in the most used tool? (owner)
  T-EXPORT-04 [task]: Where is the sandbox account of the most used tool held? (owner)
Claimed (0):
  none
Blocked (1):
  T-EXPORT-02 [grilling]: Which export format do we offer first? — waits on T-EXPORT-01
Resolved (0):
  none
Withdrawn (0):
  none
To review (0):
  none
```

The frontier follows the rule of the project's ready list: open tickets whose
dependencies are done, by id. `(owner)` marks a ticket that needs you.

#### Working a research ticket

Claim it first; in Git the claim records the commit it started from:

```sh
.praukron/praukron task update --input - <<'EOF'
{"id":"T-EXPORT-01","expectRevision":"20659f02d1be83a5","set":{"status":"WIP","owner":"agent"}}
EOF
```

```text
{"ok":true,"operation":"task.update","recordId":"T-EXPORT-01","source":"TASKS.md#T-EXPORT-01","revision":"1f6b48a8bfeb0b24","validation":"passed","written":true,"refreshed":true,"capture":{"status":"recorded","commit":"abd87f68260980f8c5c2681cd4341529b9d50b24"}}
```

The answer is recorded in one batch: the criterion passes, the ticket closes
with the answer as evidence, and the journal says so. Here the payload is in
`resolve01.json`:

```json
{"operations":[{"op":"criterion set","criterion":"AC-T-EXPORT-01-01","state":"PASS","evidence":"Both tools import CSV; one also imports OFX. Findings: .praukron/evidence/M-EXPORT/T-EXPORT-01.md","expectRevision":"abd445279a1b86b9"},{"op":"task update","id":"T-EXPORT-01","expectRevision":"1f6b48a8bfeb0b24","set":{"status":"DONE","evidence":"Both tools import CSV; one also imports OFX. Findings: .praukron/evidence/M-EXPORT/T-EXPORT-01.md"}},{"op":"journal append","title":"Resolved T-EXPORT-01: Which file formats do our customers' accounting tools import?","body":"Both tools import CSV; one also imports OFX."}]}
```

A research or grilling ticket answers a question; it does not change the
code. While `src/sample.csv` was left in the working tree, the close was
refused and nothing was written:

```sh
.praukron/praukron batch apply --input resolve01.json
```

```text
{"ok":false,"operation":"batch.apply","error":{"code":"ticket-changed-files","message":"T-EXPORT-01 is a research ticket and changed files outside .praukron/ since its claim: src/sample.csv; revert them or move the work to a prototype or task ticket; nothing was written; revert the named files, or move the change to a prototype or task ticket, then retry","field":"status","files":["src/sample.csv"],"index":1,"op":"task update"},"written":false}
```

Keep notes and throwaway work under `.praukron/evidence/<map>/`. With the file
removed and the findings written to
`.praukron/evidence/M-EXPORT/T-EXPORT-01.md`, the same command closes the
ticket; its reply begins:

```text
{"ok":true,"operation":"batch.apply","results":[{"index":0,"op":"criterion set","recordId":"AC-T-EXPORT-01-01","source":"ACCEPTANCE.md#AC-T-EXPORT-01","revision":"6ac431296c89d8f9"},{"index":1,"op":"task update","recordId":"T-EXPORT-01","source":"TASKS.md#T-EXPORT-01","revision":"4b52128b827e4e7f","capture":{"status":"captured","references":0,"files":0,"symbols":0,"base":"abd87f68260980f8c5c2681cd4341529b9d50b24","head":"abd87f68260980f8c5c2681cd4341529b9d50b24","workingTree":true,"alreadyRecorded":0,"unresolved":0}},
```

Where no capture can run, for example outside Git or for a ticket not claimed
through `task update`, the close is refused as `ticket-capture-unavailable`.

#### Working a prototype or task ticket

These are yours. An agent may claim one and record evidence, but its close is
refused:

```text
{"ok":false,"operation":"task.update","error":{"code":"owner-held","message":"T-EXPORT-03 is Authority: owner; only the owner closes it; record evidence and leave Status for the owner","field":"status"},"written":false}
```

You close it like any `Authority: owner` task, after you have seen what it
changed: `praukron respond <task> VERIFY` at a terminal (see
[Answering from the dashboard](#answering-from-the-dashboard)). A prototype is
built in a scratch worktree or under `.praukron/evidence/<map>/` and is never
folded into the real code; folding it in is a new task. A task ticket that
opens an account records where a credential lives, never the credential.

#### Working a grilling ticket

A grilling ticket is answered by you, in your own words. The agent runs the
`grilling` skill with you, then, in this order:

1. claims the ticket (`WIP`);
2. records its recommended answers as an ADR with `Status: PROPOSED` that
   names the ticket in `Affects`;
3. asks you to type the answer yourself, at a terminal.

```markdown
# ADR-001: Offer CSV first

- Date: 2026-12-04
- Status: PROPOSED
- Supersedes: none
- Affects: T-EXPORT-02
- Context: Both accounting tools import CSV; only one imports OFX.
- Decision: Offer a CSV export first; consider OFX once customers ask for it.
- Consequences: One format to build and test; OFX users convert for now.
```

You answer with:

```sh
.praukron/praukron respond T-EXPORT-02 GUIDE --confirm
```

It works only at an interactive terminal. From an agent, a pipe or a script it
refuses before reading anything:

```text
--confirm is recorded only interactively: run it yourself at a terminal
```

At a terminal it refuses twice more, recording nothing. Before the ticket is
claimed:

```text
T-EXPORT-02 is TODO, not WIP: the ticket must be claimed first; nothing was recorded
```

Once claimed, but before the proposed ADR exists:

```text
no ADR with Status: PROPOSED names T-EXPORT-02 in Affects: record the recommended answers as a proposed ADR first; nothing was recorded
```

With both in place it shows the ticket and each proposed decision, then says
whose answer it records (your `gh` login) and asks:

```text
T-EXPORT-02: Which export format do we offer first?
ADR-001: Offer CSV first
  Decision: Offer a CSV export first; consider OFX once customers ask for it.
Recording the answer to T-EXPORT-02 as GitHub user <your gh login>.
Your answer:
```

You type your answer, then `Type T-EXPORT-02 to confirm:` asks for the ticket
id. Anything other than the id prints `not confirmed; nothing was recorded`.
The id records the answer in `RESPONSES.md` with
`Via: cli (terminal, typed confirmation)` and prints
`Recorded R-<n> in RESPONSES.md; compiled views refreshed.` For any other
target, `--confirm` asks for the answer at once, without the two checks.

Until that answer exists, the close of a grilling ticket is refused:

```text
{"ok":false,"operation":"batch.apply","error":{"code":"grilling-unanswered","message":"T-EXPORT-02 is a grilling ticket: it closes only on the owner's answer, typed and confirmed at a terminal with `praukron respond T-EXPORT-02 GUIDE --confirm`; a relayed or piped response does not count; ask the owner to answer at a terminal with `praukron respond <task> GUIDE --confirm`, then retry","field":"status","index":1,"op":"task update"},"written":false}
```

`respond` refuses that `Via` from every other path, so a relayed, piped or
batched answer never counts, and a `--via` with a line break is refused. Like
`VERIFY`, the check cannot stop a program that imitates a terminal. Once your
typed answer is recorded, the agent closes the ticket with the same batch as
a research ticket.

Your typed answer is your verification of the ticket. The close records
`Validation: HUMAN_VERIFIED`, and the ticket's evidence names your answers to
it in `RESPONSES.md`: `Verified by the owner: R-7` is appended to what the
evidence already says, never in place of it. `status` lists no
`VALIDATION_GAP` for the ticket, and the verified count includes it. An
answer counts when it is a `GUIDE` typed with `--confirm` by a login named in
`Owners`; a ticket closed on any other login's typed answer stays `UNTESTED`.
`validate` reports a grilling ticket marked `HUMAN_VERIFIED` without such an
answer (`grilling-verified-without-confirmation`).

A project whose grilling tickets were closed before this release marks each
one with a single write:

```sh
echo '{"id":"T-EXPORT-02","expectRevision":"<revision>","set":{"validation":"HUMAN_VERIFIED"}}' \
  | .praukron/praukron task update --input -
```

It is accepted for a `DONE` grilling ticket with your typed answer, and it
appends the same phrase to the evidence. For a grilling ticket without one it
is refused with `grilling-unconfirmed`, and the message names what is missing:
no `GUIDE` response, one that was relayed or piped, one recorded by a
delegate, or one typed by a login not named in `Owners`. For a ticket that is
not yet `DONE` it is refused with `grilling-not-done`; for every other task
`HUMAN_VERIFIED` is refused as before.

#### The map packet and its responses

`context --module` gives the map as JSON; `--text` gives the same as plain
lines. It lists the module's fields, then the frontier, what is claimed (with
who and since when), what is blocked and on what, what is resolved (with its
evidence and governing decisions), what is withdrawn, and what to review: a
ticket named by an assumption that was revised or rejected, a resolved ticket
whose governing ADR was superseded, and every ticket that depends on one of
them. A resolved ticket lists under `handoff` each task outside the map that
depends on it, with the ticket's decisions that govern that task; that task's
own packet marks the dependency with `map`, `ticket` and `decisions`.

A response you give on a ticket that is already closed appears in no task
packet, so the map lists it. Here you answered the closed research ticket:

```sh
printf 'Check OFX again with the second tool before we decide.\n' | .praukron/praukron respond T-EXPORT-01 GUIDE
```

```text
Recorded R-1 in RESPONSES.md; compiled views refreshed.
```

The text form of the map now ends with:

```text
Unsettled owner responses (1):
  R-1 GUIDE on T-EXPORT-01 (2026-12-04): Check OFX again with the second tool before we decide.
```

and the JSON, one line, contains:

```text
"responses":[{"id":"R-1","target":"T-EXPORT-01","action":"GUIDE","date":"2026-12-04","text":"Check OFX again with the second tool before we decide."}]
```

An agent acts on each one and cites its id where it settles it: in an ADR's
`Authority` line, or in the evidence of one of the map's tickets or criteria.
Citing it removes it from the list, and the key is absent when none is left.
Here the agent rechecked and wrote
`"evidence":"Both tools import CSV; the second tool also imports OFX, rechecked for R-1. …"`
with `criterion set`; the list was gone from the next view.

You do not need the packet to see a map. `INDEX.md` lists each one:

```text
## Maps

- M-EXPORT · Customer export · frontier: 1 · claimed: 2 · blocked: 0 · resolved: 1 → MODULES.md#M-EXPORT, `praukron context --module M-EXPORT`
```

In the dashboard, open Work, then Phases, and find the map in the product
hierarchy: its destination, notes, what is not yet specified, the frontier,
the resolved tickets and what is out of scope. A grilling ticket waiting for
your answer appears in Review with the command to run.

<p align="center">
  <img src="assets/dashboard-map.png" alt="The map M-TAX, Tax abroad, in Work's product hierarchy of a synthetic invoicing project: its destination, its notes and what is not yet specified, then the map frontier with one research ticket, one resolved ticket, out of scope with no ticket, and the module's four tickets with their status, one of them a grilling ticket in progress." width="900">
</p>

#### Changing the notes, and the destination

`module update` rewrites `Notes` or `Not yet specified` under a revision
check; `none` clears one. Send sixteen zeros the first time, and the refusal
carries the current revision:

```sh
.praukron/praukron module update --input - <<'EOF'
{"id":"M-EXPORT","expectRevision":"0000000000000000","set":{"notes":"Read the support tickets about exports before charting. Most customers use two tools."}}
EOF
```

```text
{"ok":false,"operation":"module.update","error":{"code":"stale-revision","message":"M-EXPORT changed: expected revision 0000000000000000, current 63255c18dfa3ba24; retry with currentRevision","field":"expectRevision","currentRevision":"63255c18dfa3ba24","section":"## M-EXPORT — Customer export\n- Phase: P-NONE\n- Outcome: Customers can download their order history in a file their accounting tool imports.\n- Map: wayfinder\n- Notes: Read the support tickets about exports before charting.\n- Not yet specified: Whether exports run on demand or on a schedule."},"written":false}
```

The same payload with `63255c18dfa3ba24` is written:

```text
{"ok":true,"operation":"module.update","recordId":"M-EXPORT","source":"MODULES.md#M-EXPORT","revision":"1093bd179fb37f83","validation":"passed","written":true,"refreshed":true}
```

The destination is different. A changed destination redraws the map, so an
agent stops and asks you, and records your decision as an ADR. Only once an
`ACCEPTED` ADR carrying your words changes it does the agent edit the map's
`Outcome:` line in `MODULES.md` to match, run `validate`, then
`compile && graph`, and add a journal line naming the ADR:

```sh
.praukron/praukron journal append --input - <<'EOF'
{"title":"Destination of M-EXPORT changed","body":"The Outcome now follows ADR-002."}
EOF
```

```text
{"ok":true,"operation":"journal.append","recordId":"2026-12-04 — Destination of M-EXPORT changed","source":"JOURNAL.md#2026-12-04 — Destination of M-EXPORT changed","revision":"6ccc3aae6b9bbb3f","validation":"passed","written":true,"refreshed":true}
```

The `Outcome:` is not edited in any other case. A ticket that now lies beyond
the destination is ruled out of scope by an ADR: its dependents are unhooked
with `removeDependencies` first, and the ticket is set `WITHDRAWN` by that
ADR. Tickets are never deleted.

#### When upstream calls `domain-modeling`

Upstream's `wayfinder` skill calls `domain-modeling` with every grilling call
and when naming the destination. It is not installed, because it writes
`docs/adr/` and a glossary and deletes ADRs. The agent does not call it and
does not stop: it runs `grilling` alone, writes the terms that settles into
the map's Notes with `module update`, and records the decisions as ADRs in the
chronicle. Any other skill `wayfinder` calls that is not installed, such as
`prototype`, or one a map's Notes name, makes the agent stop and ask you; it
installs nothing. The full rules, and each upstream step Praukron answers
differently, are in `.praukron/wayfinder/TRACKER.md`.

### Which code each task touched

A task that is claimed and closed through `task update` (or `batch apply`) in
a Git repository ends up with its files and Python symbols (and, with the
graph library present, TypeScript, TSX, JavaScript, Rust, Go, C and C++ symbols) recorded in
`.praukron/chronicle/CODE.md`. You do not run anything for this. The rest of
this section uses a small synthetic invoicing repository: `T-BILL-01` adds a
discount to `src/billing/invoice.py`, changes `web/app.js` and adds a test;
`T-BILL-02`, governed by `ADR-001`, later rounds totals in the same file.

**What happens by itself.** The claim writes `- Claimed at: <commit>` on the
task and says so in its reply (`"capture":{"status":"recorded","commit":…}`).
Claiming again keeps the first commit (`"kept"`). The close compares that
commit with the working tree, staged, unstaged and untracked changes included,
and records each changed file, and each changed Python function, class and
method, as an **observed** reference in the same write. An added file or
symbol `creates`, a changed one `modifies`, a removed one `deletes`; a renamed
file keeps its old path in `Was`. Each record carries the commits it was
captured between (`Base`, `Head`), the commit it is true at (`Revision`, absent
for a change still only in the working tree), and evidence such as `git diff
2ad8fafd1f0d to 4d3db3177202: method Invoice.total modified (Python ast)`.
Closing a task twice, or capturing a range again, adds only what is new
(`alreadyRecorded` counts the rest).

A capture leaves out anything Git's ignore rules ignore, anything under
`.praukron/`, and a path a record cannot hold (not UTF-8, a line break, a
backslash, or leading or trailing whitespace), which the reply lists in
`skippedPaths`. It also leaves out untracked cache files even when the
repository has no ignore rule for them: anything under a `__pycache__`,
`.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox` or `node_modules`
directory, and files named `.DS_Store` or `Thumbs.db` or ending in `.pyc` or
`.pyo`. A tracked file is always recorded, whatever its name. The reply says
how many untracked files were left out; in a repository without a
`.gitignore`, a close with a new `__pycache__/invoice.cpython-314.pyc` and a
`.pytest_cache/README` beside a changed, tracked `vendor/kept.pyc` replied
`"untrackedLeftOut":2` and recorded `vendor/kept.pyc`. Anything else you do not
want captured, such as build output, belongs in `.gitignore`.

Neither a capture nor `ref add` records any part of a file's content: a
capture records paths and the names of changed Python functions, classes and
methods, and `ref add` records what you give it. Praukron keeps no list of
secret files; a file that holds one stays out of a capture, and out of the
graph index, when Git ignores it. A tracked symbolic link is recorded by its
own path, and its target is never read for symbols.

**Reading them.** `refs` answers both directions and reads only the compiled
records:

```console
$ praukron refs 'src/billing/invoice.py#format_total'
src/billing/invoice.py#format_total — referenced by 1 tasks through 1 references

T-BILL-02 — Round totals to cents [DONE] — TASKS.md#T-BILL-02
  - src/billing/invoice.py#format_total · modifies · observed · verified · not_applicable · revision ac480ae0c823e2c5edb7675f475a6e1af36f97f0 · evidence: git diff 1cddfe31b7eb to ac480ae0c823: function format_total modified (Python ast) — CODE.md#CR-T-BILL-02-02
  decision ADR-001 [ACCEPTED] Round invoice totals half up to whole cents — ADR/ADR-001.md
  criterion AC-T-BILL-02-01 [PASS] — ACCEPTANCE.md#AC-T-BILL-02
```

| You want | Run |
|---|---|
| A task's files and symbols | `praukron refs T-BILL-01` |
| Every task that touched a file, or a symbol in it | `praukron refs src/billing/invoice.py` |
| The tasks behind one symbol | `praukron refs 'src/billing/invoice.py#format_total'` |
| The same as data, every field included | add `--json` |
| A reference and the records it replaced | `praukron ref history CR-T-BILL-02-04` |

A path you give `refs`, `why`, `engine map` or `engine query` must stay inside
the repository: an absolute path, a `..` segment, a drive letter, a backslash
(and so a UNC path), or a path through a directory that is a symbolic link out
of the repository is refused with `invalid-reference-path`. `engine query`
reports the refusal as the answer's status and diagnostic instead of an exit
status.

**Renamed, deleted and uncertain artifacts.** References are never rewritten,
so a lookup of an old path still returns them, and says where the file went:

```console
$ praukron refs src/billing/ledger.py
src/billing/ledger.py — referenced by 1 tasks through 1 references
renamed to src/billing/books.py — CR-T-BILL-04-01 (T-BILL-04) · evidence: git diff b9578382ce06 to 932b20c3958a: renamed from src/billing/ledger.py (git diff -M: R095)
…
```

The link comes only from Git's rename detection, and its evidence is Git's
own report. A lookup of the new path lists the rename under `renamedFrom` with
the earlier references. A file or symbol whose latest observed record deletes
it (or deletes its file) is marked `DELETED — recorded by CR-…` (`deleted`,
`deletedBy` in `--json`), and its earlier references and tasks stay. When a
change deletes one file and creates another with the same name, or deletes and
creates symbols in one file or under one qualified name (a rename, a move, a
split or a merge), nothing shows that they are one artifact: each stays its own
record and carries `Uncertainty:`, shown as `UNCERTAIN: identity not shown: …`.
The same is recorded when another record changed the artifact on a line of
work that is neither an ancestor nor a descendant of this one; that earlier
record is shown with `uncertainWith`.

A path lookup also brings each task's governing decisions, acceptance criteria
and assumptions, each with the record to open. An agent does not need to run
`refs` to start: `praukron context <task>` and `praukron retrieve <task>` carry
the task's current references in a `references` field (the first twelve, the
counts, and the `refs` command for the rest when there are more).

**Why is this code as it is.** `why` answers the question a maintainer asks
months later: what was decided when this was written. Given a file, a
`path#symbol` or a directory, it lists the tasks whose current references
reach it, oldest first, and for each one how the reference was recorded
(source, verification, relation, date), the decisions behind the task with
their standing, its acceptance criteria and the invariants it inherits. Every
line ends with the record it comes from.

```console
$ praukron why 'src/billing/invoice.py#format_total'
src/billing/invoice.py#format_total — 2 tasks through 2 references, oldest first

T-BILL-01 — Show invoice totals [DONE] · P1/M-BILLING · since 2026-03-02 (claimed) — TASKS.md#T-BILL-01
  reference CR-T-BILL-01-04 src/billing/invoice.py#format_total · creates · observed · verified · source static_analysis · recorded 2026-03-04 · praukron — CODE.md#CR-T-BILL-01-04
  decision ADR-001 [SUPERSEDED] superseded by ADR-004 [ACCEPTED], not the rule in force · Governed by — Truncate totals to cents — ADR/ADR-001.md
    replaced by ADR-004 [ACCEPTED] — ADR/ADR-004.md
  criterion AC-T-BILL-01-01 [PASS] TEST — Given an invoice, When it is shown, Then its total is shown in cents. — ACCEPTANCE.md#AC-T-BILL-01
  invariant AC-GLOBAL-MONEY (AC-GLOBAL-MONEY-01) — ACCEPTANCE.md#AC-GLOBAL-MONEY

T-BILL-02 — Round totals to cents [DONE] · P1/M-BILLING · since 2026-03-20 (claimed) — TASKS.md#T-BILL-02
  reference CR-T-BILL-02-02 src/billing/invoice.py#format_total · modifies · observed · verified · source static_analysis · recorded 2026-03-21 · praukron — CODE.md#CR-T-BILL-02-02
  decision ADR-004 [ACCEPTED] in force · Governed by, Affects — Round invoice totals half up to whole cents — ADR/ADR-004.md
  criterion AC-T-BILL-02-01 [PASS] TEST — Given 10.005, When it is rounded, Then it is 10.01. — ACCEPTANCE.md#AC-T-BILL-02
```

- **Which tasks.** For a symbol, the references to that symbol; for a file,
  those to the file and every symbol in it; for a directory, those to every
  file below it. A withdrawn or replaced reference explains nothing; it is
  listed apart at the end.
- **Oldest first.** A task's date is the earlier of its claim date and the
  dates its references to the target were recorded. Undated tasks come first,
  in chronicle order: archived phases, then `TASKS.md`. An archived task is
  marked `archived` and points into `archive/<phase>/`.
- **Decisions.** A decision reaches a task through the task's `Governed by:`
  or the decision's `Affects:`, and the line says which. It is `in force` only
  while it is `ACCEPTED` and no decision names it in `Supersedes:`. A
  superseded one names what replaced it and says it is not the rule in force;
  any other status (`PROPOSED`, say) is marked `not accepted`.
- **No record.** A symbol no current reference names gets a plain answer, `no
  record explains it`, and exits with success. It then gives the history of the
  nearest enclosing target that has a record: the enclosing symbol
  (`Catalog.add` for `Catalog.add.inner`), then the file, whose file reference
  stands in for its symbols, then each enclosing directory. Only the
  chronicle is read: no graph library and no index, so write the qualified
  name (`Catalog.add`, not `add`).
- **Judge the link.** Capture can attribute a change to the wrong task, and
  then the path leads to an unrelated decision. Read each reference's source,
  verification and evidence before relying on the decision it leads to. Code
  written before the project kept references has no task behind it until one
  is recorded.

`why` only reads; nothing it answers is written to the chronicle. Add `--json`
for the same answer as data. For a task, `refs <task>` is the command; `why`
refuses a task id and says so.

**Planned and observed.** A reference written before the work, saying what the
task expects to touch, is **planned**; one captured or recorded after it is
**observed**. Both stay; an observed reference never replaces a planned one, so
the difference between the plan and what happened stays visible. Neither one
gives permission. `Authorization` says whether a change was approved: a planned
`creates`, `modifies` or `deletes` is written `proposed` unless `authorizedBy`
names an owner response (`R-…`) or an accepted ADR, and everything else is
`not_applicable`. `Verification` says, separately, whether the reference
matches the code. Capture writes `verified` and `not_applicable`, never
`authorized`.

**Adding one by hand.** Use `ref add` for a planned reference before you start,
and for anything capture could not name, such as a symbol in a language other
than Python:

```console
$ echo '{"task":"T-BILL-01","title":"Show the discounted total","path":"web/app.js","symbol":"showTotal","kind":"function","relation":"modifies","scope":"observed","verification":"verified","source":"agent","recordedBy":"agent/builder","evidence":"read web/app.js at 4d3db31"}' | praukron ref add --input -
{"ok":true,"operation":"ref.add","recordId":"CR-T-BILL-01-11","source":"CODE.md#CR-T-BILL-01-11","revision":"63ad57429895a8d6","validation":"passed","written":true,"refreshed":true}
```

The tool assigns the identifier: `CR-`, the task, and its next number.
`praukron ref add --schema` lists every field.

**Correcting one.** A reference is never deleted or rewritten in place, except
for three fields. `ref set` takes the reference's revision, like every
structured write; sixteen zeros return the current one:

```console
$ echo '{"id":"CR-T-BILL-01-01","expectRevision":"0000000000000000","recordedBy":"agent/reviewer","set":{"verification":"verified"}}' | praukron ref set --input -
{"ok":false,"operation":"ref.set","error":{"code":"stale-revision","message":"CR-T-BILL-01-01 changed: expected revision 0000000000000000, current 0587c2be89611f2a; retry with currentRevision","field":"expectRevision","currentRevision":"0587c2be89611f2a","section":"## CR-T-BILL-01-01: The discount changes the total\n…"},"written":false}

$ echo '{"id":"CR-T-BILL-01-01","expectRevision":"0587c2be89611f2a","recordedBy":"agent/reviewer","set":{"verification":"verified","evidence":"Invoice.total changed as planned"}}' | praukron ref set --input -
{"ok":true,"operation":"ref.set","recordId":"CR-T-BILL-01-01","source":"CODE.md#CR-T-BILL-01-01","revision":"235bb0eaea826c1f","validation":"passed","written":true,"refreshed":true}
```

- **Verify**, or mark it `disputed` or `stale`: `set` changes `verification`,
  `lifecycle` or `evidence` in place and adds an `Updated:` line. Who first
  recorded the reference, and how, is never changed.
- **Replace** it when it named the wrong thing. A new record is appended with
  `Replaces:`, and the old one stays as it was:

  ```console
  $ echo '{"id":"CR-T-BILL-02-03","expectRevision":"7aa38af194033d8c","recordedBy":"agent/builder","source":"agent","replace":{"path":"src/billing/invoice.py","symbol":"format_total","relation":"modifies"}}' | praukron ref set --input -
  {"ok":true,"operation":"ref.set","recordId":"CR-T-BILL-02-04","source":"CODE.md#CR-T-BILL-02-04","revision":"5acd91a4f87ed5fd","validation":"passed","written":true,"refreshed":true,"replaces":"CR-T-BILL-02-03"}
  ```

- **Withdraw** it when it should not exist at all. A new record is appended
  with `Withdrawn:` and the reason:

  ```console
  $ echo '{"id":"CR-T-BILL-02-05","expectRevision":"0dbd95d14d324e95","recordedBy":"person/reviewer","source":"manual","withdraw":{"reason":"recorded against the wrong task; the test belongs to T-BILL-01"}}' | praukron ref set --input -
  {"ok":true,"operation":"ref.set","recordId":"CR-T-BILL-02-06","source":"CODE.md#CR-T-BILL-02-06","revision":"86882cd846622494","validation":"passed","written":true,"refreshed":true,"replaces":"CR-T-BILL-02-05"}
  ```

A replaced or withdrawn record can no longer be changed; act on its latest
record. `refs` still lists every record and marks the old ones:

```console
$ praukron refs T-BILL-02
T-BILL-02 — Round totals to cents [DONE] — TASKS.md#T-BILL-02
  6 references: 2 planned, 4 observed
  - src/billing/invoice.py · modifies · observed · verified · not_applicable · …
  - src/billing/invoice.py#format_total · modifies · observed · verified · not_applicable · …
  - src/billing/money.py#round_cents · creates · planned · unverified · proposed · replaced by CR-T-BILL-02-04 — CODE.md#CR-T-BILL-02-03
  - src/billing/invoice.py#format_total · modifies · planned · unverified · proposed — CODE.md#CR-T-BILL-02-04
  - tests/test_invoice.py · verifies · observed · unverified · not_applicable · replaced by CR-T-BILL-02-06 — CODE.md#CR-T-BILL-02-05
  - tests/test_invoice.py · verifies · observed · unverified · not_applicable · withdrawn 2026-11-26 · recorded against the wrong task; the test belongs to T-BILL-01 — CODE.md#CR-T-BILL-02-06
```

`praukron ref history CR-T-BILL-02-04` prints that record and the one it
replaced, oldest first, exactly as they stand in `CODE.md`.

**In the dashboard.** The task registry in Work has a **Files** and a
**Symbols** column, counting each task's current references, and its filter
search matches a path, part of one, or a symbol name. Every task record, and the side panel that
opens when you select a task, has a **Code References** section: planned files,
planned symbols, observed files and observed symbols, each with its relation,
authorization, verification, revision and how it was recorded, and the other
tasks that reference the same file or symbol. Replaced, withdrawn, stale and
unresolved references are listed and marked. Audit's **Code artifacts** group
gives each file or symbol its earlier paths and the tasks and decisions behind
it.

<p align="center">
  <img src="assets/dashboard-registry.png" alt="The Work task registry filtered by the word invoice shows eight of thirty-four tasks with Files and Symbols counts: T-BILL-01 with 3 files and 4 symbols, T-BILL-02 with 1 and 1, the work-in-progress T-BILL-03 with 1 and 1, and five tasks with none." width="900">
</p>

**Work done somewhere else.** A task worked in another worktree, a task
without `Claimed at`, or one closed by editing `TASKS.md` has no capture of its
own. Capture it afterwards between two revisions; `--head` defaults to the
working tree, and `--dry-run` shows what would be written. Here `T-BILL-06`
was committed on top of `e5befdd`:

```console
$ praukron scope capture T-BILL-06 --base e5befdd5c19468a9eaa0f81918113afbb1daaf81 --head HEAD
{"ok":true,"operation":"scope.capture","recordId":"CR-T-BILL-06-01","source":"CODE.md#CR-T-BILL-06-01","revision":"380111dc7af5de0e","validation":"passed","written":true,"refreshed":true,"capture":{"status":"captured","references":2,"files":1,"symbols":1,"base":"e5befdd5c19468a9eaa0f81918113afbb1daaf81","head":"e2edbb11d052a867b289381dc5ad6f25ac1074fe","workingTree":false,"alreadyRecorded":0,"unresolved":0}}
```

Run it in the repository the work was committed to, after the commits are
there.

**Naming both ends.** Without `--head`, `scope capture` reads the working tree
and keeps the close's rule: a range that another open task was also claimed
over is marked unresolved. With both `--base` and `--head` named, you vouch
that the range is the task's own. The capture is attributed to the task,
nothing is marked unresolved, each record's evidence says `range named by the
caller`, and the reply has `"rangeNamed":true`. This is how a coordinator whose
builders work in other worktrees captures each merged task: the builders'
tasks were claimed at the same commit, so their claims overlap, and the
coordinator names each task's own merged range. In a repository where
`T-BILL-04` and `T-BILL-05` were both `WIP`, claimed at the same commit, and
only `T-BILL-04`'s branch had been merged:

```console
$ praukron scope capture T-BILL-04 --base 5be9fe2df06eafb356cb441531212df4ad3db116 --dry-run
{"ok":true,"operation":"scope.capture",…,"capture":{"status":"captured","references":2,"files":1,"symbols":1,"base":"5be9fe2df06eafb356cb441531212df4ad3db116","head":"6fa5a5fbe6ab0b7ee374f7bb6f1302935794dd42","workingTree":true,"alreadyRecorded":0,"unresolved":2}}

$ praukron scope capture T-BILL-04 --base 5be9fe2df06eafb356cb441531212df4ad3db116 --head 6fa5a5fbe6ab0b7ee374f7bb6f1302935794dd42
{"ok":true,"operation":"scope.capture",…,"capture":{"status":"captured","references":2,"files":1,"symbols":1,"base":"5be9fe2df06eafb356cb441531212df4ad3db116","head":"6fa5a5fbe6ab0b7ee374f7bb6f1302935794dd42","workingTree":false,"alreadyRecorded":0,"unresolved":0,"rangeNamed":true}}
```

The file record's evidence then reads `git diff 5be9fe2df06e to 6fa5a5fbe6ab
(range named by the caller): added`.

**Limits.**

- **Symbols are captured for Python, and for TypeScript, TSX, JavaScript,
  Rust, Go, C and C++ only with the graph library.** Without the library:
  Python only (`.py` and `.pyi`, parsed with the standard library, never
  imported or run). With it: also `.ts`, `.tsx`, `.mts`, `.cts`, `.js`,
  `.jsx`, `.mjs`, `.cjs`, `.rs`, `.go`, `.c`, `.h`, `.cc`, `.cpp`, `.cxx`,
  `.hpp`, `.hh` and `.hxx`, read by the library's tree-sitter outline; their evidence
  ends `(graph library outline)` instead of `(Python ast)`. A Go method is
  named after its receiver's type (`Store.Read`). A Rust method is named after
  the type of its `impl` block, also in a trait `impl` (`Ledger.fmt` for `fmt`
  in `impl Display for Ledger`), or after its trait when the trait declares
  it; modules keep Rust's `::` (`audit::Check.pass`). C++ namespaces keep
  `::` and a method is named after its class, also when defined outside it
  (`billing::Ledger.post` for `void billing::Ledger::post()`); overloads are
  one symbol. A `.h` file is read as C, so a C++ class in one does not parse.
  Any other file keeps its file
  reference, whose evidence ends `symbols unresolved: <reason>`, and the reply
  lists it under `symbolsUnresolved`. A file that does not parse, is
  larger than 512 KiB, or falls past a capture's limits (200 changed files
  with an extractor, 4 MiB of their source, 200 symbol records) is listed there too, with
  the reason. Add what you need with `ref add`.
- **Git cannot tell two open tasks apart.** If another task in the same
  working tree is still `WIP` or `BLOCKED` and was claimed at a commit the
  closing task's range includes, every file of the closing task is recorded
  with `Lifecycle: unresolved` and `Verification: unverified`, never
  `verified`, and its evidence names the other task: `git diff 885ca55f42d1 to
  the working tree at 885ca55f42d1: added; unresolved attribution: T-BILL-03
  was also claimed over this range`. If a task already closed and captured
  files inside the range, only those files are unresolved.
- **A merge commit marks other work.** When the range of a close (or of
  `scope capture` without `--head`) holds merge commits, every file and symbol
  changed by a commit that entered only through a merge's second or later
  parent is recorded the same way, unresolved and unverified, whether or not
  another task is claimed; its evidence names the merges by short id:
  `unresolved attribution: changed by commits merged in through 3f2a9c81d0e4,
  not on this range's first-parent line`. Git's own ancestry decides (the
  first-parent line of the range is the task's line of work); commit messages
  and authors are never read. Files changed on the first-parent line, or only
  in the working tree, are recorded as before, unless the next rule applies.
- **Commits this checkout did not make are not the task's either.** A squash
  or rebase merge pulled by fast-forward, a `git pull --rebase`, a `git reset`
  to a remote tip or a checkout puts other people's commits on the
  first-parent line with no merge commit. The checkout's own HEAD reflog (a
  linked worktree has its own) says which commits were made here: an entry
  `commit`, `commit (amend)`, `commit (merge)`, `cherry-pick`, `revert`, `am`,
  or a rebase step that writes a commit (`rebase (pick)`, `pull --rebase
  (pick)`, `reword`, `edit`, `squash`, `fixup`, `continue`). Your own commits
  replayed by a rebase here therefore count as yours, and the commits they
  were replayed onto do not. Every file and symbol a commit not made here
  changed is recorded unresolved and unverified, its evidence naming the
  commit and how it arrived: `unresolved attribution: changed by commits this
  checkout's HEAD reflog does not show as made here: 9f4e2c0b1a77 (arrived by
  `pull`)`. Only the kind of arrival is recorded (`pull`, `fetch`, `merge`,
  `reset`, `checkout`, `rebase`, `clone` or `other`), never the command's
  arguments, which can hold a URL with a credential. When the reflog cannot account for a commit
  (no reflog, an expired or truncated one, reflogs turned off, a fresh clone),
  the evidence says `the HEAD reflog could not show where it was made`; that
  commit is never guessed to be yours, nor anyone else's.
- **An unresolved reference is not the task's.** The reply's `capture` then
  carries `unresolved` (the count), `merges` (the merge commits found, short
  ids), `notMadeHere` (the commits not made here, short ids, with
  `notMadeHereInvolved` saying how each that changed a recorded file arrived)
  and one `warning` sentence saying the references are not attributed and
  how to settle them; the `DONE` write itself still succeeds. `praukron why`,
  `praukron engine map`, `praukron engine impact`, `praukron refs` and the
  task packet (`context`, `retrieve`) mark each one `UNRESOLVED ATTRIBUTION` in
  text and
  `"attribution":"unresolved"` in JSON, and their counts say how many there
  are; a task that reaches a file only through such references is marked as
  such, never listed as a plain reference of the task.
- **Settle an unresolved reference** in one of two ways. Capture the task's
  own range with both `--base` and `--head` named (see *Naming both ends*
  above): every record it writes for the same file or symbol replaces the
  unresolved one (`settled` in the reply), and `stillUnresolved` lists what the
  range does not hold. Or use `ref set` on each record: confirm it with a
  lifecycle and evidence (for example
  `"set":{"lifecycle":"active","verification":"verified","evidence":"made by T-BILL-04"}`),
  which appends a successor that replaces it, so the unresolved record stays as
  history, or withdraw it. `ref set` never sets an unresolved reference
  `verified` in place. `praukron validate` warns, once per task, about
  references an older Praukron recorded unresolved and yet verified.
- **What the reflog cannot show.** A patch of others applied and committed
  here by hand (`git merge --squash` then `git commit`, `git cherry-pick`,
  `git am`, `git commit --amend` of a commit made elsewhere, a `git stash pop`
  of others' changes) counts as made here, so it is recorded as the task's
  work. A range the reflog cannot account for is recorded unresolved even when
  it is all yours, and so are the commits of a task claimed in one checkout and
  closed in another. In each case capture the task's own range with both
  `--base` and `--head` named, or settle the records with `ref set`. Better
  still, work one task per worktree and close it there.
- **Capture needs Git.** Outside a repository, without `git` on the path, in a
  repository with no commit, for a task without `Claimed at`, or when a Git
  command fails or takes more than 20 seconds, the write still succeeds and the
  reply says why capture was skipped, for example
  `"capture":{"status":"skipped","reason":"not a Git repository"}`. A failed
  capture never blocks or delays a close.
- **No graph provider is needed** for any of this. See the next section for
  what an optional provider adds.

**Comparing what was planned with what was done.** `scope compare` puts each
file and symbol a task planned or touched under one kind, and lists its scope
extensions:

```text
$ praukron scope compare T-BILL-04
T-BILL-04 — planned 2, observed 2: 3 findings, 2 of them deviations from the plan
  expected modification: web/app.js — the plan names it (CR-T-BILL-04-01, CR-T-BILL-04-03)
  expected artifact not modified: web/cart.js — planned modifies; no change to it is observed (CR-T-BILL-04-02)
  newly introduced artifact: web/total.js — created, and the plan does not name it (CR-T-BILL-04-04)
```

The other kinds are unplanned modification, unexpected deletion, symbol-level
scope deviation (a symbol changed in a file whose plan names only other
symbols), unresolved attribution, insufficient scope information (nothing to
compare one side with) and potential indirect impact (observed as read or
affected, not changed). `--json` gives each finding's records and reason. A
task with no plan, or nothing captured, gets one finding that counts the
artifacts not compared; `--every-artifact` lists them. A
deviation is information, not a verdict: it is called a violation only when it
cites what it breaks, an ACCEPTED ADR by which the owner rejected that change.
The task's Code References section in the dashboard lists the same deviations.

**Asking for a wider scope.** When the work needs more than the plan, record
why and what, before you change it:

```sh
$ echo '{"task":"T-BILL-04","reason":"the total needs its own module","artifacts":[{"path":"web/total.js","relation":"creates"}],"source":"agent","recordedBy":"claude/primary"}' | praukron scope extend --input -
```

Each artifact becomes a planned reference with `Extension:` holding the reason,
written `proposed`. The request cannot authorize itself; the owner authorizes
an artifact by replacing its reference with `ref set` and an `authorizedBy`
that names their response or an ACCEPTED ADR. Earlier references stay as they
were.


### Checking and rebuilding

```sh
praukron validate     # authority is internally consistent
praukron compile      # rebuild project.json, chronicle.db and the Markdown views
praukron graph        # rebuild the six Mermaid views
praukron dashboard    # rebuild the browsable page
```

`validate` takes `--quiet` for errors only. `compile` takes `--force` to
compile despite validation errors, which you want roughly never. `compile`,
`graph` and `dashboard` also refuse to overwrite views a newer release wrote;
`--force` overrides that too.

`compile` does not write the diagrams or the page — `graph` and `dashboard`
do. After editing the chronicle by hand, refresh what agents read with:

```sh
praukron compile && praukron graph
```

Only `praukron dashboard` renders the page (ADR-086). Writes, `respond`,
`archive` and `compile` leave an existing page in place but mark it with a
notice that it is out of date, because on a large chronicle rendering it is
most of a write's time. Run `praukron dashboard` when you want the static
page, or `praukron dashboard --serve`, which renders a current page on every
load. `praukron dashboard --open` opens it in a browser.

The page is one shell: a header with search, four tabs (Home, Work, Review
and Audit), and one right panel with two tabs. **Waiting for you** lists what
needs you, split into what you can answer now and what is upcoming, with what
each item blocks and a filter to show only these and what they block; kinds a
project does not record (pending decisions, requests for delegation,
escalations) are named as not recorded, never counted as zero, and a task a
`verify` grant lets a delegate settle is left out. **Details** shows whatever
you select. The panel opens on Waiting for you when something waits and
nothing is selected; selecting an item switches it to Details, and you can
switch back at any time. `s` hides and shows the panel (its handle keeps the
waiting count), `Shift+W` opens its Waiting tab, and `f` hides it to give the
page the whole window. The page is a derived view and never authority.

Navigation has two levels: the four tabs, and one row of subtabs under each
tab that holds more than one view. Home has one view and no subtabs. Work has
**Map**, **List** and **Breakdown**; Review has **Now**, **Upcoming**,
**Assumptions** and **Agent permissions**; Audit has **Evidence**,
**Decisions**, **Records**, **Operations** and **Journal**. Every section is in
exactly one tab and subtab, and a link into the page from before this layout
(a tab, a view or a record) still lands on the same content. Nothing scrolls
sideways at common window widths, in English or in Vietnamese.

**Home** opens with the next human action, then the current phase with its
gate, root blocker and work in progress, then the project figures, in one
column. The page opens on Work unless the address or your last visit names
another tab. **Work › Map** opens on the lanes, phases as columns and modules
as bands, at a scale where node labels are readable; Fit all shows the whole
graph. `2` switches to the force view, which clusters tasks by module to
analyse relations, and `1` back. `3` opens the 3D view, an immersive view to
explore the project in space, turning slowly on two axes by default (`p`
pauses, `m` turns on one axis, `[` and `]` change the speed; drawn still with
reduced motion). Below the graph a switch picks a diagram: critical path,
phases, gates or calendar Gantt, each with its Mermaid source. **Work › List**
holds the state board, root blockers, the next gate, the critical path and the
full task registry; **Work › Breakdown** holds the phases, the product
hierarchy and the execution breakdown. **Audit › Records** holds the
architecture map (see "Architecture layers" below). A view of the code around
one task is not built; `praukron engine map` and `engine impact` answer as text.
**Review** separates current owner decisions from
future obligations, assumptions and answered items. **Audit** preserves acceptance
evidence, governance, operations, ADRs and history. Search everything (Ctrl/Cmd+K
or `/`) finds records across all four. See [Dashboard Mission Control](dashboard-ux.md)
for classification rules and the reproducible usability evaluation.
The URL hash names the tab or subtab (`#work`, `#v-audit-records`), so a shared link opens the same view. The
Light / Dark control remembers your choice in the browser; until you choose,
the page follows your system setting. None of this is project state: the page
still writes nothing.

The page speaks English or Vietnamese. Add `- Language: vi` to the thesis in
`THESIS.md`, or pass `praukron dashboard --lang vi` (it overrides the field);
the Language control in the header switches per viewer. Your records are
shown as written.

### Answering from the dashboard

The static page only reads. To answer from it, the owner runs:

```sh
praukron dashboard --serve        # prints http://127.0.0.1:<port>/?token=...
```

It binds to `127.0.0.1` only, behind a token that lasts the session, and
stops on Ctrl-C. Review then gains response controls. Eligible items, and
Home's next action, also carry a tick: **Verify** records `VERIFY` for an
owner task whose criteria all pass, and **Confirm** records `CONFIRM` for an
open assumption; each tick records just that item. Mark several with their
**Select** boxes and **Approve selected** writes them in one all-or-nothing
batch; a stale item names itself and nothing is recorded. There is no undo. Every answer goes through `praukron respond`, so it
lands in `RESPONSES.md` signed with your `gh` login, exactly as if you had
typed it:

```sh
praukron respond T-205 VERIFY            # the text is read from stdin
praukron respond A-12 CONFIRM --text-file note.md
```

An agent reconciles each response on its next turn; only the owner named in
an ADR's `Owners:` can verify, unless the owner has granted an agent `verify`.
The ticks are visible but disabled on the static page.

What you tell an agent elsewhere, in a chat for example, becomes a response
only when it is a decision, approval, refusal, choice, or feedback on the
product or the work: the agent records it verbatim, `Via: relayed by <agent>
from <channel>`, attached to the task, assumption, or decision it concerns. An
operational instruction (report progress, checkpoint, stop the machine, read
CI, clean up) is carried out and noted in the journal when it matters, so it
does not ride in the packet of every later agent on that task. When unsure,
the agent records the response.

#### Agent authority

**Agent authority**, on Review and in `praukron authority`, lists what agents
may do on your authority: each capability, whether it is on, who set it and
when. To let a reviewing agent verify owner tasks it did not build, grant it
`verify` yourself, at a terminal (or with the served page's **Grant** form):

```sh
praukron authority grant verify --scope M-CORE --delegate "reviewer-agent" --until 2026-12-31
praukron authority grant verify --scope project --delegate "reviewer-agent"   # whole project, no end
praukron authority revoke AG-01
```

A scope is always stated: `project`, or task, module and phase ids. A grant
with no `--until` holds until you revoke it; the list marks it, and a
whole-project grant, so neither goes unnoticed. The agent then runs
`praukron respond <task> VERIFY --delegate "reviewer-agent"`; the response
names the agent, your login and the grant, and the task becomes
`DELEGATE_VERIFIED`, never `HUMAN_VERIFIED`. It is refused for a task the
agent built, and once the grant ends or is revoked. Verify the task yourself
later and it becomes `HUMAN_VERIFIED`. A grant is refused unless it comes
from you in person; the terminal check does not stop a program that imitates
a terminal. See SPEC §2.11.

### Execution and operations

Every task is either **execution** — work that advances the project itself —
or **operations** — upgrading Praukron, CI, tooling, housekeeping, anything that
maintains the environment the project is built in. Declare it on the task:

```text
## T-205: Upgrade Praukron and refresh the dashboard
- Status: TODO
- Module: M-TOOLING
- Domain: operations
```

A task names its module; the module in `MODULES.md` names its phase, here
`P-NONE`. The project reads thesis → phase → module → task.

Progress, phases, gates, the critical path, and Home's completion describe execution
only. An operations task that an execution task depends on shows up as that
task's external blocker, labelled as operations, with a link to its trace.

Tasks whose module sits in a phase count as execution without saying so. A phase-independent task
with no `Domain:` is counted as execution and `validate` warns about it.
`praukron domains` lists every task by how its domain was decided and names
the ones that need a `Domain:`.

`TRACE.md` holds operational events — tool calls, commands, mini-actions,
mutations, failures, retries — that an agent records when they could explain a
problem later. They appear under Audit's operational trace and in the task's side panel, and never
count as progress.

### Moving an older installation

```sh
praukron migrate           # report what it would do
praukron migrate --apply   # do it
```

Handles a v0.1 chronicle (a rewrite, originals archived) and a v0.2 one (a
relocation, records moved byte for byte). It exits non-zero when there is
nothing to migrate, which is the normal case.

### Running from elsewhere

`-C /path/to/project` runs as if started there. `--version` reports the
runtime's version, never the version of the project you are tracking.

---

## The workflows your agent runs

These are prompts, not code. Each one is a Markdown file in
`.praukron/commands/`, and any capable agent can follow it directly.

| Purpose | Claude Code / OpenCode | Codex | Anything else |
|---|---|---|---|
| Initialize | `/pkr-init [new\|existing]` | `$praukron init [new\|existing]` | Read `AGENTS.md`, follow `.praukron/commands/pkr-init.md` |
| Start or continue a task | `/pkr-work [task]` | `$praukron work [task]` | `pkr-work.md` |
| Record or change a decision | `/pkr-decide [decision]` | `$praukron decide [decision]` | `pkr-decide.md` |
| Save a handoff | `/pkr-checkpoint` | `$praukron checkpoint` | `pkr-checkpoint.md` |
| Recover current work | `/pkr-resume` | `$praukron resume` | `pkr-resume.md` |
| Run other agents on the work | `/pkr-coordinate [task]` | `$praukron coordinate [task]` | `pkr-coordinate.md` |
| Record decisions an existing codebase already depends on | `/pkr-baseline` | `$praukron baseline` | `pkr-baseline.md` |
| Open the dashboard, served on this machine only | `/pkr-dashboard [static\|stop]` | `$praukron dashboard [static\|stop]` | `pkr-dashboard.md` |
| List every workflow and command, or describe one | `/pkr-help [name]` | `$praukron help [name]` | `pkr-help.md` |

`/pkr-help` lists every installed workflow and every `praukron` command with a
one-line description, grouped as workflows, reading, writing and maintenance;
`/pkr-help <name>` shows one workflow's or command's description and usage. It
runs `praukron help`, which reads the list from the installed workflow files
and the command-line parser, so it always matches the installation.

`/pkr-dashboard` serves the dashboard on 127.0.0.1, so the page is reachable
only from this machine, opens it, and reports its address with a token: do not
share the address or the token, since the token lets the page write the owner's
answers. `/pkr-dashboard static` writes and opens the page without a server,
`/pkr-dashboard stop` stops the server it started, and `--lang <code>` sets
the language.

**You will not need these most of the time.** The rules installed into
`AGENTS.md` ask an agent to create the task, write its contract, record a
decision and keep progress current as part of ordinary work. The commands exist
for when you want to invoke a step deliberately — most often `/pkr-resume`
at the start of a session and `/pkr-checkpoint` before you stop.

---

## An ordinary day

**Starting.** Open a session and ask it to resume, or just read the dashboard
yourself. A cold agent should be able to state the goal, the active task, the
governing decisions and the next action before it reads any code. If it cannot,
the chronicle is missing something — that is worth fixing before the work.

**Working.** Ask for what you want in plain language. You should see, before
implementation: a task in `TASKS.md`, a contract in `ACCEPTANCE.md`, and
`INTENT.md` naming that one task. Agents write those records with the
commands above, so the task and contract arrive in one validated step. If a material choice gets made along the way,
an ADR should appear without you asking for one.

**Checking.** `praukron status`, or open the dashboard. Click a task to see its
contract, every criterion, the evidence behind each, and the files and symbols
it touched. `DONE` with a criterion
still `NOT_RUN` is a validation error, and the tool will say so.

**Stopping.** Ask for a checkpoint, or let the rules fire. What you want in
`HANDOFF.md` is the exact stopping point and the next action — not a summary of
the conversation. The agent writes it with `praukron handoff set`, which keeps
one section and moves the older ones to the archive.

**Changing your mind.** Say so. The old ADR stays and a new one supersedes it.
The reason the previous decision was replaced is usually what the next person
actually needs.

---

## When something looks wrong

| Symptom | Cause | Fix |
|---|---|---|
| A new feature seems missing from the dashboard | The page was written by an older release | `praukron dashboard` |
| `status` says views were written by another version | Same | `praukron compile && praukron graph && praukron dashboard` |
| `Refusing to overwrite views written by praukron …` | A newer release compiled them; this installation is older | Reinstall to upgrade; `--force` only if you mean to downgrade them |
| The installer lists files under `.praukron/upgrade/` | You had edited that guidance, so the new version was staged beside it | Merge what you want, then delete `.praukron/upgrade/` |
| `index-stale` or `index-missing` warning | The records changed, or `INDEX.md` was edited by hand | `praukron compile` |
| `debt-trigger-reached` warning | A debt's trigger is reached and no repayment is scheduled | Schedule a task and link it, or record why the debt is still acceptable |
| `ambiguous-domain` warning | A phase-independent task has no `Domain:` | Add `- Domain: execution` or `- Domain: operations`; `praukron domains` lists them |
| A maintenance task disappeared from Home | It is declared `operations`, so it no longer competes with product work | Find it in Work's registry (filter by domain) and its trace under Audit; Home names it only if execution waits on it |
| A close says `"capture":{"status":"skipped",…}` | No Git repository, no `git`, no `Claimed at`, or a Git command failed; the close itself succeeded | Commit the work and run `praukron scope capture <task> --base <rev>` |
| A captured file shows `Lifecycle: unresolved` | Another task was open over the same commits, so Git could not say whose change it was | Correct it with `praukron ref set`; see [Which code each task touched](#which-code-each-task-touched) |
| A file you did not change is on your task | It arrived by a pull or merge between your claim and close | `praukron ref set` with `withdraw` |
| `stale-reference` warning | `HANDOFF.md` or `INTENT.md` names a file that moved or was deleted | Write a new handoff with `praukron handoff set` |
| Merge conflict in `.praukron/compiled/` | Both branches recompiled | Take either side, then `praukron compile && praukron graph && praukron dashboard` |
| Merge conflict in `INTENT.md` or `HANDOFF.md` | Both branches changed current state | Resolve by hand toward the branch whose work is current |
| `praukron: command not found` | No launcher on `PATH` | `.praukron/praukron …`, or reinstall without `--no-link` |
| `No .praukron/ in … or any parent directory` | Running outside an installed project | `cd` into it, or install there |
| `status` reports an empty project | `existing` mode starts empty on purpose | Work normally; it records from now on. To capture decisions the code already depends on, ask for `/pkr-baseline` |
| The compiler refuses to compile | Validation errors | `praukron validate` names the file and anchor |
| The diagram is unreadable | It opened fitted, or the library is unreachable | Zoom, drag, hover to trace a chain; offline it falls back to diagram source |
| Something disagrees with the code | The chronicle records intent, the code records what exists | Reconcile deliberately; do not silently trust either |

---

## Rules worth knowing before you fight them

- **`.praukron/chronicle/` is authority. `.praukron/compiled/` is output.** Delete
  the second and rebuild it; never hand-edit it. That includes
  `compiled/chronicle.db`, the SQLite index of the chronicle: it holds the
  task-code references and the search index that `project.json` no longer
  carries, and a missing, stale or corrupt one is rebuilt from the Markdown.
- **A contract freezes when its task starts.** Changing it takes an Acceptance
  Change Request, not an edit. This is the rule that makes "done" mean anything.
- **`DONE` is not `HUMAN_VERIFIED`.** Completion and confidence are separate
  columns, and only a named human can record the top one.
- **Nothing is invented.** No duration unless someone recorded one, no date
  unless someone set one, `UNKNOWN` the rest of the time.
- **A code reference is never deleted.** It is replaced or withdrawn, and the
  earlier record stays, so the history of a file survives its rename. Observed
  is not authorized: a reference says what a task touched, not that it was
  allowed to.
- **Praukron owns project understanding, not execution.** It schedules nothing
  and runs nothing. Your agents and you do the work.

---

## Further

- [README](../README.md) — what it is and why
- [`SPEC.md`](SPEC.md) — records, lifecycle, invariants, scope
- [`PRODUCT-THESIS.md`](PRODUCT-THESIS.md) — the argument behind the design
- [`CONTRIBUTING.md`](../CONTRIBUTING.md) — how a change is accepted here
- [continuity pilot](SPEC.md#handoff-pilot) — the procedure for testing a host
