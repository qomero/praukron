# How Praukron works

One state with two readers, what the project remembers, and what lives where. This text was part of the [README](../README.md).

## One state, two readers

Your project's phases, tasks, dependencies, decisions and definition of done
live as Markdown inside your repository. A small deterministic tool compiles
those documents into project state, and that state is then projected two ways.

A person opens a page:

<p align="center">
  <img src="assets/dashboard-state.png" alt="Work opens on the lanes of a synthetic invoicing project: phases P1 to P3 and P-NONE as columns, modules as bands, done tasks filled, owner tasks marked with a diamond, decisions and assumptions in bands below. Above, the Waiting for you strip lists three items to answer now and two upcoming, each with what it blocks, and names pending decisions, requests for delegation and escalations as not recorded." width="900">
</p>

<p align="center"><em><code>praukron dashboard</code> on a synthetic project, made by <code>scripts/screenshots.py</code>. See the <a href="dashboard-ux.md">dashboard document</a> for the interaction model.<br>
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

<p align="center">
  <img src="assets/dashboard-force.png" alt="The force view of the same project: tasks clustered by module in named circles, M-PAY, M-CORE, M-BILL, M-ACCT, M-REP, M-OPS and the map M-TAX, with dependency arrows between clusters and the owner tasks marked with a diamond; the waiting strip is collapsed to one line." width="900">
</p>

<p align="center">
  <img src="assets/dashboard-3d.png" alt="The 3D view: phases P1 Foundations, P2 Billing, P3 Reports and P-NONE drawn as stacked floors with their modules clustered on them, waiting owner tasks and assumptions labelled, and controls for turning, two axes, whole view and speed, with the turn paused." width="900">
</p>

<p align="center"><em>The force view (<code>2</code>) for which modules lean on which, and the 3D view (<code>3</code>) for exploring; both draw the same nodes and lines as the lanes.</em></p>

`praukron dashboard --serve` serves the same page on `127.0.0.1` so the owner
can answer from it. Eligible Review items, and Home's next action, carry a
**Verify** or **Confirm** tick that records the response in one click; **Approve
selected** records several at once, all or nothing. Every answer is written to
`RESPONSES.md` through `praukron respond`, under your `gh` login. The page is in
English or Vietnamese (`--lang vi`, or `Language:` in `THESIS.md`).

<p align="center">
  <img src="assets/dashboard-review.png" alt="Review's human decision inbox on the static page: Approve selected is disabled with a note to run praukron dashboard --serve, one decision is actionable now, choosing the payment provider with three tasks downstream, and two owner approvals are upcoming because their dependencies are open." width="900">
</p>

An agent asks for a packet, and gets the same state as structured text:

```console
$ praukron context T-PILOT-01
{
  "role": "builder",
  "packetFor": "T-PILOT-01",
  "phase": { "id": "P1", "status": "COMPLETE", "outcome": "..." },
  "task": {
    "id": "T-PILOT-01",
    "status": "DONE",
    "validation": "HUMAN_VERIFIED",
    "dependencies": [ { "id": "T-READINESS-01", "done": true } ]
  },
  "blockers": [],
  "acceptance": [
    { "id": "AC-T-PILOT-01-01", "class": "RUNTIME", "state": "PASS",
      "text": "Given a disposable project and a small specification, When ..." }
  ],
  "decisions": [ { "id": "ADR-008", "title": "Make Praukron an agent working convention" } ],
  "handoff": "..."
}
```

Same project. Different interface. A project meeting and an agent session do not
need two versions of reality, and neither side has to translate for the other.

That is also the whole of it: **Praukron owns project understanding, not project
execution.** Claude, Codex, a person in an editor — they do the work. Praukron
keeps the record that lets each of them know where they are.

### A project story a newcomer can follow

A team is building an expense tool for freelancers. Months in, a new teammate —
or an AI advisor — asks why bank synchronization is absent:

| Question | Recorded answer |
|---|---|
| Why are we building this? | Help freelancers prepare expense records without maintaining a spreadsheet. |
| What did we originally choose? | `ADR-002` proposed bank synchronization to reduce manual entry. |
| Why did the direction change? | `ADR-007` superseded it: launch with CSV import, because supported banks did not cover the first users. Revisit when coverage improves. |
| Where is the project now? | Import is complete; duplicate detection is in progress; validation evidence is linked from the tasks. |
| What comes next? | Finish duplicate detection before starting monthly summaries. The task graph records that dependency. |

The teammate can explain the tradeoff. The advisor can question whether the
constraint still holds. The coding agent can choose work consistent with the
current decision. Nobody has to reconstruct it from commit messages.

*Illustrative example; these are not claims about a deployed project.*

## What the project remembers

Each record answers one question a project keeps being asked.

| The question | What answers it | Where it lives |
|---|---|---|
| What are we trying to do right now? | **Intent** — zero or one active task, at its exact stopping point | `INTENT.md` |
| Why does the project exist? | **Thesis** — the statement every phase, module, and task descends from | `THESIS.md` |
| What work exists? | **Tasks** — module (and through it, phase), owner, status, the commit it was claimed at, validation, evidence | `TASKS.md`, `MODULES.md` |
| Which code did this work touch? | **Code references** — the files and symbols each task planned to touch and, captured from Git when it closed, did touch | `CODE.md` |
| What has to happen first? | **Dependencies**, resolved into a graph of ready and blocked work | computed from `TASKS.md` |
| What counts as done? | **Acceptance** — a frozen contract per task, criterion by criterion | `ACCEPTANCE.md` |
| What phase are we in, and what must be true to leave it? | **Phases** and **gates** — outcome, entry, exit, exit authority | `PHASES.md` |
| What is stopping progress? | **Obstacles**, computed — dependency, acceptance, gate, phase, validation | computed |
| Why did we choose this? | **Decisions** — append-only, superseded rather than rewritten | `ADR/` |
| What happened recently? | **Journal** — progress, what was left mid-air, and why | `JOURNAL.md` |
| Is this product work or support work? | **Domain** — execution advances the project; operations maintains its environment and never counts as progress | `TASKS.md` |
| What ran, failed, or changed along the way? | **Trace** — tool calls, mini-actions, mutations, failures, retries | `TRACE.md` |
| What are we knowingly leaving behind? | **Technical debt** — cost, trigger, exit condition, and the decision that created it | `TECH_DEBT.md` |
| Where should an agent start? | **Index** — generated: what matters now and where each record lives | `INDEX.md` |
| What does the next participant need? | **Handoff** — the baton, overwritten each checkpoint | `HANDOFF.md` |
| Why do we believe any of this? | **Evidence**, recorded against the criterion it satisfies | `ACCEPTANCE.md` |

Nothing here is a status report someone wrote by hand. It is computed from the
authored documents, so it cannot drift away from them.

<p align="center">
  <img src="assets/dashboard-next.png" alt="The owner task T-PAY-02, Choose the payment provider, selected from the waiting strip: on the lanes its chain through T-PAY-03, T-BILL-05 and T-BILL-06 stays bright while the rest fades, and the side panel shows its status, dependency, the task it blocks and its criterion not yet run." width="900">
</p>

<p align="center"><em>Select what waits for you and see what it holds up: the chain on the lanes, the record in the side panel.<br>
What is in flight, ready, waiting on a person, failed or blocked is computed, never written by hand.</em></p>

<p align="center">
  <img src="assets/dashboard-operations.png" alt="Audit's evidence and governance: Gate A green and Gate B red with its open verifier task, then the validation table counting execution tasks by strength, AI_REVIEWED, DELEGATE_VERIFIED, HUMAN_VERIFIED and UNTESTED, each with its share." width="900">
</p>

<p align="center">
  <img src="assets/dashboard-audit.png" alt="Audit's operational trace: a summary of two recorded events and two open operations tasks, the active operations tasks, then a failed test command and its failed retry from task T-BILL-03, both unresolved, and a dependency blocker between two operations tasks." width="900">
</p>

<p align="center"><em>Audit keeps the evidence, including the operational trace: the support work around the project, the tool calls and commands behind it, what failed, and what was retried.<br>
None of it counts as progress. All of it stays reviewable, because it can explain why execution is stuck.</em></p>

## How it works

```mermaid
flowchart TD
    P["People: plan, decide, review"] <--> C["PROJECT CHRONICLE: authored Markdown"]
    A["AI agents: implement, record, report"] <--> C
    C --> K["praukron compile"]
    K --> S["Project state: phases, gates, ready work, blockers, critical path"]
    S --> D["Dashboard: the human projection"]
    S --> X["Context packet, project.json: the agent projection"]
    classDef participants fill:#192b38,color:#f3f6f7,stroke:#7b919f
    classDef chronicle fill:#203a36,color:#f3f6f7,stroke:#8be0bd
    classDef derived fill:#382e24,color:#f3f6f7,stroke:#efb373
    class P,A participants
    class C,K chronicle
    class S,D,X derived
```

People set direction, decide tradeoffs, and accept or reject completion. Agents
implement, record what they did, and produce evidence. Both maintain the same
files, and the compiler turns those files into the same state for everyone.

Because the compiler is deterministic, two agents reading the same project
return the same answer, and a person checking their work reads the same figures.
That is what "same language" means here: not a shared summary, but a shared
source and a shared way of computing from it.

### What lives where

Everything Praukron installs is inside one directory, and only one part of it is
authoritative.

```text
.praukron/
├── chronicle/   written by people and agents; the only source of truth
├── compiled/    generated; safe to delete and rebuild
├── commands/    the workflows an agent follows
├── runtime/     the tool's own code
└── praukron      the command
```

| File in `.praukron/chronicle/` | What it holds |
|---|---|
| **`ACCEPTANCE.md`** | The bar: what must be demonstrated before work counts as done. |
| **`ADR/`** | The reasoning: append-only decisions and their supersession chain. |
| `THESIS.md` | The purpose: the product thesis every phase, module, and task descends from. |
| `PHASES.md` | The arc: maturity stages, exit conditions, exit authority, and gates. |
| `MODULES.md` | The decomposition: modules, each inside one phase or `P-NONE`. |
| `TASKS.md` | The work: module, domain (execution or operations), owner, dependencies, status, the claim date and `Claimed at` commit, validation, evidence. |
| `CODE.md` | The code: which files and symbols each task planned to touch and was observed to touch. Written through `ref add`, `ref set` and the capture at a task's close. |
| `INTENT.md` | The focus: zero or one active task and its exact execution point. |
| `HANDOFF.md` | The baton: what the next person or agent needs right now. |
| `JOURNAL.md` | The diary: progress, validation, what was left mid-air, and why. |
| `TRACE.md` | The operations trace: tool calls, commands, mini-actions, changes, failures, retries. |
| `TECH_DEBT.md` | The liabilities: known compromises, what they cost, their trigger, and what would retire them. |
| `ASSUMPTIONS.md` | The guesses: what an agent assumed to keep going, where it was applied, and how the owner answered. |
| `RESPONSES.md` | The owner's words: each response, under the owner's `gh` login, never edited by an agent. |
| `AUTHORITY.md` | The grants: what the owner lets an agent do on the owner's behalf, such as `verify`. |
| `COORDINATION.md` | How agents are run on the work: conventions and briefs. |
| `LAYERS.md` | Optional. The layers of the architecture, each with an order and paths, that the architecture map draws the code by. |
| `INDEX.md` | Generated, never edited: the map an agent reads first, pointing to the records that matter now. |

`.praukron/compiled/` holds the generated views: a state snapshot, the task
graph, a `project.json` for other tools, `chronicle.db` (a SQLite index of
the records, their relations, the task-code references and the search index),
Mermaid diagrams, and the dashboard. Delete that directory and `praukron
compile` rebuilds it, byte for byte except `chronicle.db`, which it rebuilds
with the same content. Nothing
in it is authority, and nothing in it decides a question the authored files
answer.

Praukron is built with Praukron; the dashboard images above use a synthetic test
fixture. The project's own chronicle is private, so a
clone carries the tool and the [chronicle template](../templates/chronicle/) but
not the project's working records.

The [specification](SPEC.md) defines the record format, the working
lifecycle, and the invariants. The [product thesis](PRODUCT-THESIS.md) goes
into why the model is shaped this way.
