<p align="center">
  <img src="docs/assets/praukron.svg" alt="Praukron means Project Chronicle: a common language for people and AI. Shared purpose, historical decisions, current state, and future work connect everyone to the same project story." width="1200">
</p>

# Praukron

[![CI](https://github.com/qomero/praukron/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/qomero/praukron/actions/workflows/ci.yml?query=branch%3Amain)
[![Latest release](https://img.shields.io/github/v/release/qomero/praukron?label=release)](https://github.com/qomero/praukron/releases/latest)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.22897871.svg)](https://doi.org/10.5281/zenodo.22897871)

**Praukron keeps people and AI agents working from the same project state.**

A repository-native project-state protocol and reference implementation for
asynchronous human–AI software development. Praukron is short for Project
Chronicle.

Previously published as **Prokron**. Existing DOI identifiers and Git history are preserved.

[The problem](#the-problem) · [Install](#install) ·
[What the core needs](#what-the-core-needs) · [What you get](#what-you-get) ·
[See it work](#see-it-work) · [How is this different?](#how-is-this-different) ·
[Get started](#get-started) ·
[Guide](docs/GUIDE.md) · [Specification](docs/SPEC.md) ·
[Thesis](docs/PRODUCT-THESIS.md)

## The problem

A coding session ends. The next one starts somewhere else — a new session, a
different model, another person, a parallel branch. The code survives. What the
code meant does not.

The next participant cannot tell from the repository which task was half
finished, which decision was reversed last month and why, what has to happen
before this work can start, what would have to be true for anyone to call it
done, or which task changed the file in front of them. So they reconstruct it: read the diff, guess the intent, ask someone, or
quietly redo a decision that was already made.

This is usually described as an AI memory problem. It is not, or not only.
A single agent remembering its own conversation does not help the person
reviewing the work, the second agent picking it up, or the teammate who joins in
March. The useful question is not *what should this agent remember* but **what
should the project remember** — and the answer has to be readable by everyone
who touches it.

Praukron's answer: keep that in the repository, as Markdown, and compile it.

## Install

From the root of your project:

```sh
curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh
```

Then type `/pkr-init existing` in Claude Code or OpenCode, or
`$praukron init existing` in Codex. It needs Python 3.9 or newer. Linux and
macOS are tested automatically on every push to `main` with Python 3.9 to 3.13, and
Windows with Python 3.13. [Get started](#get-started) has the details.

## What the core needs

The core is the chronicle, the `praukron` tool and the agent instructions. It
needs Python 3.9 or newer and Git, and nothing else: no package outside
Python's standard library, no network, no model and no account. Git is how it
records which files a task changed when the task closes. Its only network code
is the dashboard's optional local server, bound to 127.0.0.1; only the
one-line installer goes online, to download the release. `validate`,
`compile`, `status`, `context`, `explain`, `retrieve`, `why`, `graph`,
`dashboard` and the writes such as `task add` all run with nothing more.

Three parts are optional, and none is installed by default:

| Part | Turned on by | Adds | Without it |
|---|---|---|---|
| CodeGraph | installing the `codegraph` program, then `codegraph setup` | code structure after the project context in `retrieve --code` | `codegraph status` reports `UNAVAILABLE`; `retrieve --code` lists the files and symbols the task records |
| Embedded graph library | downloading it from the `Graph library` workflow to `.praukron/lib/<platform>/`, or naming it in `PRAUKRON_GRAPH_LIB`; the installer never delivers it | a resolved code graph: `engine index`, and calls and dependencies in `engine map` and `engine impact`; TypeScript, TSX, JavaScript, Rust, Go, C and C++ symbols recorded at a task's close | `engine status` says no library is present; `engine map` and `engine impact` answer from the files and symbols tasks record; a close records Python symbols only |
| Wayfinder extension | `--with-wayfinder` when installing | three agent skills, `wayfinder`, `grilling` and `research`, to plan by questions | map records still work; no agent skill drives them |

More in [the code graph document](docs/code-graph.md) and the guide's
[Planning with a map](docs/GUIDE.md#planning-with-a-map).

## What you get

A person opens a page:

<p align="center">
  <img src="docs/assets/dashboard-state.png" alt="Work opens on the lanes of a synthetic invoicing project: phases P1 to P3 and P-NONE as columns, modules as bands, done tasks filled, owner tasks marked with a diamond, decisions and assumptions in bands below. Above, the Waiting for you strip lists three items to answer now and two upcoming, each with what it blocks, and names pending decisions, requests for delegation and escalations as not recorded." width="900">
</p>

<p align="center"><em><code>praukron dashboard</code> on a synthetic project, made by <code>scripts/screenshots.py</code>. See the <a href="docs/dashboard-ux.md">dashboard document</a> for the interaction model.<br>
Every figure is computed from the Markdown files in <code>.praukron/chronicle/</code>. No model, no service, no network.</em></p>

The page is one shell around four workspaces, Home, Work, Review and Audit,
with a search, a **Waiting for you** strip, a side panel and a bottom panel that
share one selection and one set of filters. It opens on Work, where the
**lanes** lay the project out: phases as columns, modules as bands, each task's
dependencies from left to right, and decisions and assumptions under the tasks
they bear on. `2` draws the same nodes and lines as a **force** view that
clusters tasks by module, to see which modules lean on which; `3` opens a **3D**
view, phases stacked as floors, that turns slowly on two axes for exploring the
project (`p` pauses, `m` turns on one axis, `[` and `]` change the speed); `1`
returns to the lanes. Selecting anything opens its record in the side panel.

The strip lists what needs the owner, each item once: what can be answered now
and what is upcoming, and what each one blocks. Kinds of waiting a project does
not record, such as pending decisions, are named as not recorded, never counted
as zero. `s`, `b`, `Shift+W` and `f` hide the side panel, the bottom panel, the
strip, or all three. Home keeps the phase timeline and the next human action,
Review the decisions and assumptions waiting for an answer, Audit the evidence.
Execution, operations and validation stay separate, and the records stay
readable without JavaScript. Audit › Records holds the architecture map: the
code grouped by the layers the project records in `LAYERS.md`, or by layers
derived from imports, with any dependency against the order as a finding to
read, not a verdict. A view of the code around one task is not built.

An agent asks for a packet, and gets the same state as structured text:

<p align="center">
  <img src="docs/assets/context-packet.png" alt="Output of praukron context T-1 in the demo project, filtered with jq: the task textstats with status DONE and validation SYNTHETIC, the five records to read, TASKS.md#T-1, ACCEPTANCE.md#AC-T-1, MODULES.md#M-TEXTSTATS, ASSUMPTIONS.md#A-001 and HANDOFF.md, its three acceptance criteria all PASS, and 2 planned and 21 observed code references." width="900">
</p>

<p align="center"><em>Part of the packet for the task in the demo below, picked out with <code>jq</code>. The full packet also carries the task's lineage, decisions, assumptions, handoff and code references.</em></p>

Same project. Different interface. A project meeting and an agent session do not
need two versions of reality, and neither side has to translate for the other.

That is also the whole of it: **Praukron owns project understanding, not project
execution.** Claude, Codex, a person in an editor — they do the work. Praukron
keeps the record that lets each of them know where they are.

## See it work

<p align="center">
  <img src="docs/assets/demo-cold-resume.gif" alt="A terminal recording. Praukron 4.4.0 is installed in a small project with the published curl command. A first Claude Code session is asked to add a textstats tool and to stop early; it writes only the stats function, records the task, its contract and a checkpoint, and stops with the task WIP and three criteria not run. A second session, a new process with no chat history, is told only to continue where the previous session stopped; it reads the chronicle, adds the command line and the tests, passes all three criteria and closes the task. The tests pass and praukron status shows the task done." width="900">
</p>

<p align="center"><em>A real run of Praukron 4.4.0 with two Claude Code sessions, recorded without edits; pauses longer than five seconds are shortened. The second session gets one line: continue where the previous session stopped.<br>
<a href="docs/demo.md">How it was recorded</a>, step by step, to run it yourself.</em></p>

## How is this different?

Most memory tools keep instructions or remembered facts. Praukron keeps a
project record: tasks, their dependencies, what counts as done for each one,
the decisions behind them, and where the last session stopped. A tool computes
what is ready and what is blocked from that record. Nothing is summarized by a
model.

Writing on harness engineering helps place it. Coding agents give their
users features to build an outer harness for their own use case and system
([Böckeler, martinfowler.com](https://martinfowler.com/articles/exploring-gen-ai/harness-engineering.html)).
Praukron is one part of that outer harness, the part kept in the repository.
It is not the agent's own harness, such as Claude Code or Codex.

**Plain `CLAUDE.md` or `AGENTS.md` files and a folder of ADRs** are the closest
alternative, and for many projects they are enough. A `CLAUDE.md` file gives
Claude Code persistent instructions and is shared with the team through source
control; Claude Code treats it as context, not as enforced configuration
([Claude Code memory](https://code.claude.com/docs/en/memory)). `AGENTS.md` is
the same idea as an open format that many coding agents read
([agents.md](https://agents.md/)). An ADR records one decision and its
rationale ([adr.github.io](https://adr.github.io/)); MADR keeps them as
numbered Markdown files in `docs/decisions`, with a status that can say
"superseded by" another ([MADR](https://adr.github.io/madr/)). None of these
holds the work itself: which task is half done, what it waits for, and what
would have to be true to call it done. Praukron installs an `AGENTS.md` and a
`CLAUDE.md`, keeps decisions as ADRs, and adds those records and a tool that
checks them.

| | Where the memory lives | What it needs | Tasks and dependencies | Definition of done |
|---|---|---|---|---|
| [Cline Memory Bank](https://docs.cline.bot/prompting/cline-memory-bank) | Markdown files in the project, in a `memory-bank/` folder | Custom instructions; the page says it works with any AI that can read docs | `progress.md` tracks milestones; no dependency graph is described | Not described |
| [Beads](https://github.com/gastownhall/beads) | A Dolt database in `.beads/`, synced through your Git remote; `.beads/issues.jsonl` is an export, not the source of truth | The `bd` program; the default embedded mode needs no server | Yes: a dependency graph, and `bd ready` lists tasks with no open blockers | An acceptance criteria field on an issue ([CLI reference](https://github.com/gastownhall/beads/blob/main/docs/CLI_REFERENCE.md)) |
| [Mem0](https://github.com/mem0ai/mem0) | A library, a self-hosted server or a cloud platform | An LLM; OpenAI's `gpt-5-mini` by default | Not described; it remembers user, session and agent state | Not described |
| Praukron | Markdown in `.praukron/chronicle/`, compiled into views | Python 3.9 or newer; no model, no service, no network | Yes, with ready and blocked work computed | A contract per task, frozen when work starts |

Beads is the nearest in spirit: a task graph built for agents, with more
platforms covered ([its README](https://github.com/gastownhall/beads) lists
macOS, Linux, Windows and FreeBSD). [Mem0](https://github.com/mem0ai/mem0)
answers a different question, what an assistant should remember about its
users, and is not a project record.

Where Praukron is the weaker choice:

- **It asks for more ceremony.** Every piece of work gets a task and an
  acceptance contract, and agents write through validated commands with
  revision checks. For a short script or a solo weekend project, a
  `CLAUDE.md` file is less work and probably enough.
- **It is young.** Its layout and commands have changed between releases,
  with migrations to follow, and it is used mainly to run Qomero's own
  projects.
- **Its rules may go stale.** Every component in a harness encodes an
  assumption about what the model can't do on its own, and such assumptions
  can go stale as models improve
  ([Anthropic](https://www.anthropic.com/engineering/harness-design-long-running-apps)).
  Praukron's ceremony is one of those assumptions.
- **Windows is tested on one Python version.** Linux and macOS are tested
  on every push to `main` with Python 3.9 to 3.13; Windows with Python 3.13
  only. A pull request runs all of them when it touches platform-sensitive
  code; otherwise it runs on Linux with one Python version.
- **It relies on the agent following the rules.** The installed instructions
  ask the agent to create tasks, record decisions and checkpoint, and the
  write commands check what is written, but nothing forces an agent to call
  them. A checkpoint after an abrupt cutoff cannot be guaranteed.
- **The instructions cost tokens.** Every session reads the rules in
  `AGENTS.md` and a context packet before it starts work.
- **Symbols are captured for some languages only.** A task's close records
  Python symbols, and with the graph library those of TypeScript, TSX,
  JavaScript, Rust, Go, C and C++. Other languages get file references, and
  their symbols by hand.
- **There is no semantic search over memories.** Retrieval follows the
  generated index and record identifiers, not embeddings.

## Documentation

| Document | What it covers |
|---|---|
| [`docs/how-it-works.md`](docs/how-it-works.md) | One state with two readers, what the project remembers, how the compiler works, and what lives where. |
| [`docs/contracts.md`](docs/contracts.md) | Done as a contract, the arbitration order, and what Praukron refuses to make up. |
| [`docs/code-references.md`](docs/code-references.md) | Which work touched which code: the files and symbols recorded for each task. |
| [`docs/code-graph.md`](docs/code-graph.md) | How the code relates to itself: the optional code graph and its five layers. |
| [`docs/demo.md`](docs/demo.md) | How the demo above was recorded, step by step, so you can run it yourself. |
| [`docs/GUIDE.md`](docs/GUIDE.md) | Using it day to day: every command, the agent workflows, and what to do when something looks wrong. |
| [`docs/SPEC.md`](docs/SPEC.md) | The record format, working lifecycle, invariants, scope, and the continuity pilot. |
| [`docs/PRODUCT-THESIS.md`](docs/PRODUCT-THESIS.md) | Why shared project state, and how the model is built. |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How a change is accepted here: a task, a contract, evidence. |
| [`SECURITY.md`](SECURITY.md) | What is in scope, and how to report privately. |
| [`templates/chronicle/README.md`](templates/chronicle/README.md) | The read order and working rules an agent follows, installed as `.praukron/chronicle/README.md`. |
| [`CHANGELOG.md`](CHANGELOG.md) | What changed in each release. |

## Get started

### 1. Install in your project

From the root of your project:

```sh
curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh
```

Read the script before you pipe it to a shell, as you should with any installer
delivered this way.

The installer adds one directory, `.praukron/`, holding the chronicle, the
compiled views, the tool itself and the portable workflows. Outside it, it
writes only what an agent host reads by fixed address: `AGENTS.md`,
`CLAUDE.md`, and the command files for Codex, Claude Code, and OpenCode. It
preserves existing records and custom instructions, restores missing files, and
prints what to run next.

It also puts a small `praukron` launcher in a directory already on your `PATH`,
so the command is `praukron` from anywhere in the project. The launcher runs
each project's own copy, so two repositories on different releases stay
independent. It creates no directories, changes no shell configuration, and
never replaces a `praukron` it did not write — if there is nowhere to put it,
the installer says so and `.praukron/praukron` works exactly the same. Pass
`--no-link` to skip it.

It needs Python 3.9 or newer. Linux and macOS are tested automatically on
every push to `main` with Python 3.9 to 3.13, and Windows with Python 3.13. On Windows, run
the installer from Git Bash; afterwards `praukron` works in Git Bash,
PowerShell and cmd alike, through a `praukron.cmd` beside each launcher. The
tool finds a real interpreter under `py`, `python3` or `python`, so the
Microsoft Store `python3` placeholder does not get in the way. A checkout
of this repository holds LF line endings on every system; a clone made before
that was set may still hold CRLF files, so install from the release command
above or a fresh clone.

<details>
<summary>Starting a new project, installing from a checkout, or using the GitHub CLI</summary>

Installing defaults to `existing`, which records from now on. A **new project**
starts from your product specification instead:

```sh
curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh -s -- new
```

From a downloaded or cloned Praukron checkout, installation works offline:

```sh
sh ./install.sh /path/to/your/project
```

With an authenticated [GitHub CLI](https://cli.github.com/):

```sh
gh api -H 'Accept: application/vnd.github.raw+json' 'repos/qomero/praukron/contents/install.sh?ref=main' | sh
```

Every form takes an optional `new` or `existing`, an optional target
directory, and `--no-link`. A download installs the latest published release;
`--ref <tag|branch>` picks another, and `--allow-downgrade` permits installing
an older runtime over a newer one.

</details>

### 2. Start in your agent chat

| Agent host | Existing project | New project |
|---|---|---|
| Codex | `$praukron init existing` | `$praukron init new` |
| Claude Code / OpenCode | `/pkr-init existing` | `/pkr-init new` |
| Other capable coding agents | Read `AGENTS.md`, then follow `.praukron/commands/pkr-init.md` in existing mode. | Same instruction, in new mode. |

**New project:** the agent works from your product specification with you to
derive the initial phases, tasks, dependencies, and contracts.
**Existing project:** the chronicle starts empty and records from now on.
Earlier history is reconstructed only if you explicitly ask; Praukron does not
invent it. A populated chronicle is preserved if you initialize again.

### 3. Work normally

Ask for the work you want. The installed rules instruct the agent to create the
task before implementing, write its contract, append a decision when one is
made, and keep progress current — without a slash command for every update.
When the agent closes the task, the files and symbols it changed are recorded
with it.

Then check it yourself:

```sh
praukron status
praukron dashboard && open .praukron/compiled/dashboard.html
```

A session then looks like this, and the loop is the point:

```text
you ask for work  →  agent claims a task, writes its contract, implements
                  →  agent records evidence, decisions, and where it stopped
                  →  praukron compile          state is recomputed
                  →  you read the dashboard   the next agent reads the packet
```

Use the chronicle in discussion and review, too: ask why a decision was made,
what changed, or which work actually serves the current goal.

### Optional: plan by questions first

Sometimes you cannot plan the work yet, because the questions that decide it
are still open. The Wayfinder extension lets an agent plan by those questions
before anything is built. It is optional, off by default, and ships since
4.3.0. Add it with `--with-wayfinder`, and remove it with
`--without-wayfinder`:

```sh
curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh -s -- --with-wayfinder
```

It installs three agent skills from another project, unchanged
(`wayfinder`, `grilling` and `research`), and a document that tells them to
keep their plan in the chronicle. Removing it removes those files; your
records stay. The skills need an agent host with a Skill tool and subagents.

A **map** is a module that holds open questions instead of work. Each
question is a **ticket**: research to look something up, grilling to ask you,
a prototype to try something out, or a task such as opening an account. The
map shows which questions can be answered now and which wait for others. A
grilling ticket closes only on your own answer, typed by you at a terminal;
an agent cannot answer it for you. Prototype and task tickets are yours to
close. See [Planning with a map](docs/GUIDE.md#planning-with-a-map).

## Asking the project questions

The tool is standard-library Python. No dependencies, no package to install, no
model provider, no network. To capture a task's files and symbols it runs the
`git` already on your machine; everything else works without Git. Output for a given
set of documents is identical every time, which is what lets two agents and a
person agree on the numbers.

```console
$ praukron status
Praukron — phase none
  tasks        53 / 53
  acceptance   146 / 146 criteria passing
  validation   20 / 53 reviewed or verified
  gates        6 / 6 green
  P0           14 / 14 · COMPLETE
  P1           10 / 10 · COMPLETE
  P2           17 / 17 · COMPLETE
  no phase     12 tasks

  WIP       none
  Ready     none
  Blocked   none
```

That is this repository at v0.4.6, reporting its own unfinished work.

```console
$ praukron explain T-PILOT-01
T-PILOT-01 — Run the continuity pilot
  phase P1 · DONE · HUMAN_VERIFIED

  Dependencies
    ✓ T-READINESS-01

  Acceptance
    ✓ AC-T-PILOT-01-01 [RUNTIME] Given a disposable project and a small specification, When Praukron is installed in `new` m
    ✓ AC-T-PILOT-01-02 [RUNTIME] Given an ordinary work request carrying no Praukron command, When an agent acts on it, Then
    ✓ AC-T-PILOT-01-03 [RUNTIME] Given a material choice that is later changed, When the agent records it without `/praukron
    ✓ AC-T-PILOT-01-04 [RUNTIME] Given work paused partway, When the chronicle is read, Then state, intent, and journal car
    ✓ AC-T-PILOT-01-05 [RUNTIME] Given a fresh agent session with no prior chat, When it is asked to resume, Then it states
    ✓ AC-T-PILOT-01-06 [RUNTIME] Given a populated chronicle, When initialization runs again, Then tasks, ADRs, and journal
    ✓ AC-T-PILOT-01-07 [MANUAL] Given a person who did not do the work, When they read the same chronicle, Then they can e

  Evidence: All seven criteria pass, recorded in `docs/pilot-2026-09-22.md`. The pilot was run in full against v0.4.0 across two disposable projects: Codex CLI 0.155.1 for install, work without a command, a decision and its reversal, stopping partway, and re-initializing over populated history; a Gemini 3.8 Flash session with no prior chat for a cold resume; and the product owner for the human reading. It supersedes the partial run of 2026-09-21, which was measured against v0.2.1 and cites an entry point and a directory that no longer exist. Two things remain unproven and are recorded as unproven: no host exposed a real limit warning to observe, and nothing was simulated in its place; and step 7 passed on the owner's attestation without a point-by-point account or a comparison against an agent's reading.
  Source:   TASKS.md → T-PILOT-01
```

| Command | Answers |
|---|---|
| `praukron status` | Where the project stands, what is ready, what blocks it. |
| `praukron help [name]` | Every workflow and command with a one-line description, or one of them with its usage. |
| `praukron explain <task>` | Why one task exists, its criteria, blockers, and evidence. |
| `praukron context` | Orientation for a fresh agent: phase, work in flight, ready, blocked, the critical path, and where authority lives. |
| `praukron context <task>` | The minimal packet an agent needs to start that task, with the exact records to read and any references that do not resolve. |
| `praukron context --module <module>` | One module's view; for a map, its frontier, claimed, blocked, resolved and withdrawn tickets and what to review (`--text` for plain lines). |
| `praukron preflight <task>` | Read-only, before starting an agent: the task and its contract exist (also at `--base <rev>`), its state fits `--role`, a brief names it (`--brief`), and its criteria match the base; every reason in one run, nonzero when refused (`--json`). It does not detect a live session in a worktree. |
| `praukron domains` | How each task's execution/operations domain was decided, and which need one. |
| `praukron refs <task>` | The task's files and symbols, planned and observed, each with its record. |
| `praukron refs <path>` · `<path>#<symbol>` | Every task that references the file or symbol, with its decisions, criteria and assumptions. |
| `praukron why <path>` · `<path>#<symbol>` · `<directory>` | Why the code is as it is: the tasks that touched it, oldest first, how each reference was recorded, the decisions behind them (a superseded one with what replaced it), their criteria and inherited invariants, each with its record. From the chronicle alone; `--json`. |
| `praukron retrieve "<question or id>"` | Only the chronicle records a question needs, routed by `INDEX.md`, each with its source, within a token budget (`--budget`). |
| `praukron archive plan <phase>` | Owner only, read-only: which closed records of a COMPLETE phase (or `P-NONE`) would move to `archive/<phase>/` and which stay and why, with a digest. |
| `praukron archive apply <phase> --plan <digest>` | Owner only: move exactly that plan. They stay authority; open work stays put; a stale plan is refused. |
| `praukron archive restore <phase>` | Owner only: return an archive's records to the working files. |
| `praukron task add --input -` | Append a task, with its new contract in the same validated write. |
| `praukron task update --input -` | Change one task's status, owner, claim date, evidence or validation (`HUMAN_VERIFIED` only on a grilling ticket the owner confirmed with `respond <ticket> GUIDE --confirm`), add governing ADRs, or change the dependencies of a `TODO` task; `DONE` needs every criterion `PASS`. In a Git repository a claim records `Claimed at` and a close captures the changed files and Python symbols (with the graph library, TypeScript, TSX and JavaScript symbols too) into `CODE.md`. |
| `praukron contract add --input -` | Give a `TODO` task its acceptance contract. |
| `praukron criterion set --input -` | Record one criterion's state and one-line evidence. |
| `praukron journal append --input -` | Append one dated journal entry; a repeat is refused. |
| `praukron handoff set --input -` | Write the one working handoff section; the older sections move, verbatim, to the archive. Any agent may run it. |
| `praukron acr add --input -` | Record an Acceptance Change Request against a frozen criterion, for the owner to decide (ADR-076). |
| `praukron module update --input -` | Rewrite a module's `Notes` or `Not yet specified` under a revision check. |
| `praukron ref add --input -` | Record one task–code reference by hand: a planned file or symbol, or one capture could not name. |
| `praukron ref set --input -` | Verify a reference or change its lifecycle or evidence in place, or append a record that withdraws or replaces it. |
| `praukron ref history <CR-id>` | A reference and every record it replaces, oldest first. |
| `praukron scope capture <task> --base <rev> [--head <rev>]` | Capture a task's changed files and symbols between two revisions, for work claimed elsewhere or in another worktree. |
| `praukron scope compare <task>` | Compare a task's observed scope with its planned scope: each file and symbol under one kind, and its scope extensions. |
| `praukron scope extend --input -` | Ask for a wider scope: the reason and the added artifacts, written proposed until the owner authorizes them. |
| `praukron batch apply --input -` | Apply several of the writes above in one call, in order, all or nothing (ADR-077). |
| `praukron codegraph status` | Optional: whether CodeGraph is available to add code structure after the records. |
| `praukron engine status` | Optional: whether the embedded graph library is present, where it was found, and the engine commit and interface version it reports. Without one it says so and succeeds; see the guide for where it is looked for. |
| `praukron engine index` | Index this repository with the graph library into `.praukron/engine/graph.db` (derived, ignored by Git, never authority), or refresh it after edits; `--full` re-reads every file. |
| `praukron engine export` | The whole graph, every node and edge with kinds, paths and lines and the library's own counts, as one JSON document on standard output or to `--output <file>`. |
| `praukron engine map <task\|path\|path#symbol>` | A task's files and symbols with the engine nodes they match, the resolved edges among them and to their direct neighbours, and the edges the engine left unresolved; or the tasks and neighbours of a file or symbol. Every item names its source (`engine`, `engine-unresolved`, `reference:<Source>`). Reads the index with `sqlite3` alone, needs no library, and without an index answers from the references alone; `--json` |
| `praukron engine layers` | The architecture map: the indexed code grouped by the layers `LAYERS.md` records, in their order, with unassigned paths, or by layers derived from imports when none are recorded; the imports between layers counted, and any dependency from a lower layer to a higher one or cycle between layers listed with its files and lines, as a finding to read, not a verdict. Reads the index with `sqlite3` alone; derived output, never authority; `--json`. |
| `praukron engine impact <task>` | What a planned change runs into: from the task's files and symbols, the code that calls or depends on them to `--depth N` steps (default 2; `--exact` follows `exact` edges only), the tasks whose references lie on that code, and their decisions, frozen criteria and invariants, grouped by decision with the shortest path to each. Unknown reach is marked on its item; without an index it covers only the task's own code. A list to check the change against, not a verdict; `--json`. |
| `praukron engine search <query>` | Text search by name, ranked over the engine's index, or through ripgrep or a scan of the files where no index answers; `--exact`, `--regex`, `--limit`, `--json`. |
| `praukron engine query <operation> <subject>` | Optional: `callers`, `callees`, `definition`, `references` or `search`, asked of five sources in a fixed order, each answer naming its source; `--source` picks one, `--json`. |
| `praukron engine overlap` | Information only: WIP tasks that reference the same files or symbols, and, from the graph index, code of one that depends on code of another; `--json`. |
| `praukron validate` | Broken dependencies, dangling references, authority conflicts. |
| `praukron compile` | Rebuilds `.praukron/compiled/` from the authored documents. |
| `praukron graph` | The six Mermaid views of the same state. |
| `praukron dashboard` | One page, four workspaces: Home, Work, Review and Audit, with the waiting strip, the lanes, force and 3D views of Work, and offline global search. |
| `praukron dashboard --serve` | Serve the dashboard on `127.0.0.1` behind a per-session token so the owner can answer from Review: response forms, one-click Verify/Confirm ticks and atomic "Approve selected". |
| `praukron dashboard --lang vi` | Render the dashboard in Vietnamese; overrides the optional `Language:` field in `THESIS.md`. Also works with `--serve`. |
| `praukron respond <target> <action>` | Owner only: append `CONFIRM`, `REVISE`, `REJECT`, `GUIDE` or `VERIFY` for an assumption or task to `RESPONSES.md`, signed with the active `gh` login; `--batch` writes several, all or nothing. |
| `praukron respond <task> VERIFY --delegate "<agent>"` | An agent under a grant of `verify` in `AUTHORITY.md`: records `VERIFY` of an `Authority: owner` task it did not build, naming itself, the owner whose authority it rests on and the grant; the task becomes `DELEGATE_VERIFIED`, never `HUMAN_VERIFIED`. Refused without a grant in force. |
| `praukron authority` | Lists what agents may do on the owner's authority: every capability, its state, who set it and when (`--json`). `authority grant <capability> --scope <project\|ids> --delegate "<agent>" [--until DATE]` and `authority revoke <AG-id>`: owner only, in person, at a terminal or from `praukron dashboard --serve`. |
| `praukron migrate` | Moves a chronicle written under an earlier layout into the current one. |

The write commands, from `task add` to `ref set`, take a JSON payload
(`--schema` prints it, `--dry-run` previews), validate before and after, and
refuse stale revisions; agents use them instead of editing `TASKS.md`,
`ACCEPTANCE.md`, `JOURNAL.md`, `MODULES.md` or `CODE.md`. `batch apply`
combines them into one ordered atomic write and one refresh. See the
[guide](docs/GUIDE.md#writing-records-without-editing-files).

## What is verified, and what is not

**Implemented and tested.** The compiler and its twenty-nine commands, acceptance
contracts with evidence, phases, gates, computed obstacles, the critical path,
the dashboard with its lanes, force and 3D views, the execution/operations split, technical debt, the index and retrieval, optional CodeGraph, the optional embedded graph library's `engine` commands with `engine impact`, `why`, the context packet, assumptions, owner responses and the served review page, agent authority and delegated verification, task–code references with their capture from Git at a task's close, and maps with typed tickets. A unit suite and an installer regression suite
run on every push in [CI](https://github.com/qomero/praukron/actions/workflows/ci.yml?query=branch%3Amain);
each run's summary states the version it tested and how many tests it ran, so
this page states no count by hand. Deleting the compiled directory reproduces every generated
file byte for byte:

```sh
rm -rf .praukron/compiled && praukron compile && praukron graph
```

Two different coding agents have audited the same implementation against the
same contract and reached the same verdicts, after a real disagreement that the
arbitration order settled. This is self-reported: the record is in the
project's own acceptance evidence, which is not published.

**Not yet proven.** Praukron's rules ask an agent to checkpoint before a handoff,
compaction, session end, or any known or estimated context, token, time, rate,
or quota limit. **Praukron cannot read hidden quota counters or guarantee a
final write after an abrupt cutoff.** The
[continuity pilot](docs/SPEC.md#handoff-pilot) has now been run in full against
the earlier Prokron continuity workflow and all seven of its criteria pass
([results](docs/pilot-2026-09-22.md), self-reported: the maintainers' written
account; the transcripts are not published, but the procedure is, so the run
can be repeated) — but no host exposed a real limit
warning to observe, and nothing was simulated in its place. Checkpointing
against an actual quota boundary is therefore still untested rather than
passed. The human reading also passed on the owner's attestation, without a
point-by-point comparison against an agent's account of the same chronicle.

**Built, with limits.** `praukron respond` records each owner response under
the active `gh` login and refuses to record one without it. `VERIFY` is
recorded only at an interactive terminal or from `praukron dashboard --serve`,
unless a delegate records it under a `verify` grant, and a grilling ticket's
typed answer only at a terminal. Neither check proves who typed: the login is
whatever `gh` reports, and a program that imitates a terminal is not stopped.

Run the checks yourself from a checkout:

```sh
sh tests/install.sh
python3 -m unittest discover -s tests
```

## Commands

Use these when you want to invoke a workflow explicitly.

| Purpose | Claude Code / OpenCode | Codex |
|---|---|---|
| Initialize | `/pkr-init [new\|existing]` | `$praukron init [new\|existing]` |
| Start or continue a task | `/pkr-work [task]` | `$praukron work [task]` |
| Record or supersede a decision | `/pkr-decide [decision]` | `$praukron decide [decision]` |
| Save a handoff | `/pkr-checkpoint` | `$praukron checkpoint` |
| Recover current work | `/pkr-resume` | `$praukron resume` |
| Run other agents on the work | `/pkr-coordinate [task]` | `$praukron coordinate [task]` |
| Record decisions an existing codebase already depends on | `/pkr-baseline` | `$praukron baseline` |
| Open the dashboard, served on this machine only | `/pkr-dashboard [static\|stop]` | `$praukron dashboard [static\|stop]` |
| List every workflow and command, or describe one | `/pkr-help [name]` | `$praukron help [name]` |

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

All workflows also install as portable Markdown prompts in
`.praukron/commands/`, which any capable agent can follow directly.

### Use the model you prefer

Praukron configures the **agent host** that reads files and does the work. GLM,
MiniMax, Mistral, Grok, and other models use the same chronicle through a
compatible host; provider setup and model selection stay with that host.

Codex receives a project skill. Claude Code and OpenCode receive project
commands. Hosts that load [`AGENTS.md`](https://agents.md/) can follow the shared
rules; for other capable agents, ask them explicitly to read it and follow the
relevant file in `.praukron/commands/`.

For OpenCode setup, see its [providers](https://opencode.ai/docs/providers),
[instructions](https://opencode.ai/docs/rules/), and
[custom commands](https://opencode.ai/docs/commands/) documentation.

## Releases

The current release is the one marked *Latest* on the
[releases page](https://github.com/qomero/praukron/releases/latest). `VERSION` holds it and [`CHANGELOG.md`](CHANGELOG.md) summarises
what changed. Every release from v0.4.6 is archived and citable:
[`10.5281/zenodo.22897871`](https://doi.org/10.5281/zenodo.22897871) always resolves to the latest one, and
[`CITATION.cff`](CITATION.cff) is what GitHub's *Cite this repository* reads.

From the release after 4.4.0, a renamed or removed command, workflow name, flag
or installed path keeps working under its old name for at least one minor
release and says what replaces it; the
[rule](CONTRIBUTING.md#renaming-or-removing-something-people-type) is in
`CONTRIBUTING.md`. The 4.4.0 rename of the workflows came before the rule and
kept no alias.

### Upgrading from an earlier layout

Prokron v0.2 moved authority out of `.prokron/` and into `prokron/` at the repository
root. Prokron v0.3 moved everything it owns back inside `.prokron/`, as
`chronicle/` and `compiled/`. Either way your records are intact but in the old
place, and the tool reports an empty project until you move them:

```sh
praukron migrate           # shows what it would do
praukron migrate --apply   # performs it
```

Coming from v0.2 this is a relocation: every record moves byte for byte and
nothing is rewritten. Coming from v0.1 it is a rewrite — prose acceptance
becomes contracts and one decisions file becomes an ADR directory — so the
originals are archived untouched beside the new ones.

### Updating an installation

Run the same install command again. It installs the latest release and
never touches a chronicle record. For guidance — the workflows in
`.praukron/commands/`, the Claude Code and OpenCode commands, the skill,
`.praukron/chronicle/README.md`, and the Praukron block in `AGENTS.md`:

- anything unedited since the last install is replaced with the new version;
- anything you edited is kept exactly, and the new version is written beside
  it under `.praukron/upgrade/`. Merge what you want, then delete that folder.

A change of line endings alone, such as Git checking a file out with CRLF on
Windows and LF elsewhere, does not count as an edit.

The installer lists every file it replaced or staged. It will not install an
older runtime over a newer one unless you pass `--allow-downgrade`, and
`--ref <tag>` installs a specific release. After a downgrade the records are
unchanged, but the generated views are still the newer release's; write them
again with `praukron compile --force && praukron graph --force && praukron dashboard --force`.

The rename uses `praukron`, `.praukron/`, and the `praukron` Python package.
Upgrade an existing Prokron installation with the Praukron installer: its
chronicle moves unchanged, and a compatibility alias keeps old paths and
launchers usable. Edited guidance stays intact; review the new guidance staged
under `.praukron/upgrade/`. If both `.prokron/` and `.praukron/` already exist
as separate installations, reconcile them before upgrading.

Published tags from before v1.1.0 still contain Prokron. Use `--ref v1.1.0`
for the first Praukron release; the new installer refuses a pre-rename source
archive rather than reinstalling the old product name.

## Help improve it

Try the [continuity pilot](docs/SPEC.md#handoff-pilot) in a disposable project.
When reporting a gap, include the host and model, the request, what was
recorded, and what a person or agent could not understand from it. Remove
private project details before sharing.

Changes should keep Praukron small and readable.
[`CONTRIBUTING.md`](CONTRIBUTING.md) describes how a change is accepted — a
task, a frozen contract, and evidence, which is the same workflow the tool
installs. The [specification](docs/SPEC.md) defines the working agreement and
scope.

## Qomero

Built by Qomero, and used to run Qomero's own projects. Praukron is the record of
how we think a human and an AI should share one project.

## License

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE), and
[TRADEMARKS.md](TRADEMARKS.md).
