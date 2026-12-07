# Praukron as the Wayfinder tracker

This is the tracker document the `wayfinder` skill asks for: in this project
the issue tracker is Praukron's chronicle. Its "Wayfinding operations" section
says, as exact commands, how this repository charts a map, adds and wires
tickets, claims, resolves and rules out of scope. Every command runs from the
repository root.

Installed with `install.sh --with-wayfinder` and removed with
`install.sh --without-wayfinder`. The skills it serves are listed in
`.praukron/wayfinder/UPSTREAM.md`. Each skill's `SKILL.md` is installed twice,
byte-identical: under `.agents/skills/`, read by hosts that use that
directory, such as Codex, and under `.claude/skills/`, read by Claude Code.

## Precedence

Upstream text yields to `AGENTS.md`. The vendored `SKILL.md` files under
`.agents/skills/` and `.claude/skills/` hold no authority in this project. When a
vendored skill and this document disagree, this document wins; when this
document and `AGENTS.md`, an accepted ADR, a contract or the owner's words
disagree, those win, in the order `AGENTS.md` gives. Do not
reconcile a disagreement silently: follow the higher authority and say which
rule you followed.

## Allowed skills

Only three skills may be called while working a map: `wayfinder`, `grilling`
and `research`, the ones installed with this document. A map's
Notes may name no other skill.

When `wayfinder` calls `domain-modeling`, when naming the destination or on a
grilling ticket: **do not call it and do not stop**. Run `grilling` alone; write
the terms it settles into the map's Notes (`edit-notes`) and the decisions into
ADRs. Upstream's `domain-modeling` writes `docs/adr/` and `GLOSSARY.md` and
deletes ADRs, which this project forbids.

When `wayfinder` calls any other skill that is not installed, such as
`prototype`, or any skill its Notes name: **stop and ask the owner how to
proceed, and install nothing**. Do not fetch, download or install a skill, and
do not call one that is reachable only from a user-wide installation.
Decisions are recorded only as ADRs in `.praukron/chronicle/ADR/`
(`/pkr-decide`); there is no glossary file.

## How a map is charted: discovery, not a plan cut into pieces

A map is found, not planned in advance. Keep upstream's method exactly:

1. Name the destination first; it is the map's `Outcome`.
2. Chart the map with the destination, the Notes, and **only the tickets whose
   question can be stated precisely now**.
3. Everything in scope that cannot yet be phrased as a sharp question goes into
   `Not yet specified`, as loosely as it is seen. Do not slice it into
   ticket-sized pieces.
4. Add a ticket only when a resolution or an answer surfaces it: a new blocker,
   a question a resolution made sharp, fog that has become specifiable.

Never write a complete plan first and then cut it into tickets. A map whose
first tickets already cover all the work is a plan in disguise, and it fails
the method this integration exists for. Charting is one session's
work and resolves nothing; after charting, stop.

Resolve at most one ticket per session; research tickets are the exception.
Run at most three research subagents at once. In everything a
person reads, name a ticket by its title, not by its id alone.

## Wayfinding operations

A map is a module marked `Map: wayfinder`; a ticket is a task of that module
with a `Ticket:` type; a blocking edge is a dependency.

| Upstream operation | In this project | Recipe |
|---|---|---|
| Create map | A module in `.praukron/chronicle/MODULES.md` with `Map: wayfinder`; its `Outcome` is the destination, its `Notes` and `Not yet specified` the map's sections | `create-map` |
| Create child ticket | `task add` of a task in the map's module, with a one-question contract | `create-ticket`, `create-owner-ticket` |
| Type label | The task's `Ticket:` field: `research`, `grilling`, `prototype` or `task`; there are no labels | `create-ticket` |
| Blocking edge | The task's `Dependencies:`, written by `task update` with `addDependencies` | `wire`, `add-blocker` |
| Frontier query | `context --module <map>`: its `frontier` lists open tickets whose dependencies are done, in id order | `frontier` |
| Claim | `task update` setting `WIP` and an owner, under the ticket's revision | `claim` |
| Resolve | One `batch apply`: the ticket's criterion `PASS`, the ticket `DONE` with its answer as evidence, a journal line | `resolve` |
| Decisions so far | The map view's `resolved` list (each ticket's evidence) and the journal lines of the resolutions; nothing is copied into the module | `frontier` |
| Edit map body | `module update` for `Notes` and `Not yet specified`; the destination (`Outcome`) is not edited by an agent, except to match an accepted ADR that changes it | `graduate-fog`, `edit-notes` |
| Close as out of scope | An ADR rules the ticket out of scope; its dependents are unhooked with `removeDependencies`; the ticket is set `WITHDRAWN` by that ADR | `rule-out-of-scope` |
| Update or delete tickets | Never deleted. A ticket that no longer fits is withdrawn by an ADR like an out-of-scope one, and a new ticket is added if a question remains; a frozen criterion changes only through `acr add` | `rule-out-of-scope`, `create-ticket` |

### Placeholders

A recipe is written exactly as it runs. Replace each `<placeholder>` with one
line of text that holds no double quote, then run the lines in order.

| Placeholder | Value |
|---|---|
| `<map>` | The map's module id, such as `M-EXPORT` |
| `<map-name>`, `<destination>`, `<notes>`, `<fog>` | The map's name, destination, standing notes, and what is not yet specified (`none` when nothing is) |
| `<ticket>` | The id of the ticket the recipe acts on, such as `T-EXPORT-01` |
| `<question>` | That ticket's question, one line |
| `<type>` | `research` or `grilling` (`create-ticket`); `prototype` or `task` (`create-owner-ticket`) |
| `<blocker>`, `<blocker-question>`, `<blocker-type>` | A new ticket that blocks `<ticket>`: id, question, `research` or `grilling` |
| `<new-ticket>`, `<new-question>`, `<new-type>` | A ticket graduated from the fog: id, question, `research` or `grilling` |
| `<dependent>` | A `TODO` ticket that depends on `<ticket>` |
| `<source>` | The resolved ticket whose answer surfaced the change |
| `<you>` | The name this session claims under |
| `<answer>` | The ticket's answer in one line; for research, ending with the path of the findings file |
| `<fog-left>`, `<new-notes>` | The whole new `Not yet specified` (or `none`), the whole new `Notes` |
| `<adr>`, `<date>`, `<why>` | The next free ADR id, today's date (`YYYY-MM-DD`), and why the ticket lies beyond the destination |
| `<X-rev>` | For a placeholder `<X>`: the `revision` that `.praukron/praukron explain <X> --json` printed just before |
| `<criterion-rev>` | The `revision` of the ticket's criterion `AC-<ticket>-01` in the same `explain <ticket> --json` output |
| `<map-rev>` | The map's revision. Send `0000000000000000` the first time; the refusal `stale-revision` carries `currentRevision`; send the same command again with that value |

Each write prints one JSON line. `"ok":true` means it was validated and
written; anything else wrote nothing, and its `error.code` says why.

### create-map

Chart the map: the destination, the notes, and the fog. Use `P-NONE`, or the
phase the owner names.

```sh
# wayfinder: create-map
cat >> .praukron/chronicle/MODULES.md <<'EOF'

## <map> — <map-name>
- Phase: P-NONE
- Outcome: <destination>
- Map: wayfinder
- Notes: <notes>
- Not yet specified: <fog>
EOF
.praukron/praukron validate
.praukron/praukron compile
.praukron/praukron graph
.praukron/praukron journal append --input - <<'EOF'
{"title":"Charted <map-name>","body":"Map <map> charted with its destination; what is not yet specified stays as fog."}
EOF
```

If `validate` reports an error, fix the module text before anything else.

### create-ticket and create-owner-ticket

One ticket per question that can be stated precisely now. A `research` or
`grilling` ticket:

```sh
# wayfinder: create-ticket
.praukron/praukron task add --input - <<'EOF'
{"id":"<ticket>","title":"<question>","module":"<map>","domain":"execution","dependencies":[],"ticket":"<type>","contract":{"id":"AC-<ticket>","title":"<question>","criteria":[{"text":"Given the question <question>, When the ticket is resolved, Then its answer is recorded as the ticket's evidence.","class":"INSPECTION"}]}}
EOF
```

A `prototype` or `task` ticket is the owner's:

```sh
# wayfinder: create-owner-ticket
.praukron/praukron task add --input - <<'EOF'
{"id":"<ticket>","title":"<question>","module":"<map>","domain":"execution","dependencies":[],"ticket":"<type>","authority":"owner","contract":{"id":"AC-<ticket>","title":"<question>","criteria":[{"text":"Given the question <question>, When the ticket is resolved, Then its answer is recorded as the ticket's evidence.","class":"INSPECTION"}]}}
EOF
```

A second `task add` with the same id is refused with `duplicate-id`.

### wire

Second pass, after every ticket exists: make `<ticket>` wait for `<blocker>`.

```sh
# wayfinder: wire
.praukron/praukron explain <ticket> --json
.praukron/praukron task update --input - <<'EOF'
{"id":"<ticket>","expectRevision":"<ticket-rev>","addDependencies":["<blocker>"]}
EOF
```

### frontier

```sh
# wayfinder: frontier
.praukron/praukron context --module <map> --text
```

Take the first ticket of `Frontier` unless the person named one. Tickets
marked `(owner)` need the owner present.

Before starting work on the map, read the packet's `responses`: owner
responses recorded on a closed ticket that no record cites yet. Act on each
one, and cite its response id in the record that settles it: an ADR's
`Authority` line, or the evidence of a ticket or criterion. Citing it is what
removes it from the list.

### claim

The session's first write, before any work on the ticket. Claim only a ticket
whose `explain` shows `"status": "TODO"`.

```sh
# wayfinder: claim
.praukron/praukron explain <ticket> --json
.praukron/praukron task update --input - <<'EOF'
{"id":"<ticket>","expectRevision":"<ticket-rev>","set":{"status":"WIP","owner":"<you>"}}
EOF
```

Two sessions that read the same revision cannot both claim: the second gets
`stale-revision`, and then takes another ticket. A claim is not a lock: a
ticket already `WIP` can be claimed again by anyone who sends its current
revision, which replaces its owner: a claim carries no lock. Never do that to another
session's ticket; choose another one.

### resolve

Resolve the ticket as its `Ticket:` type says, then record the answer in one
batch.

- `research`: a subagent with the `research` skill writes its findings to
  `.praukron/evidence/<map>/<ticket>.md`, and nowhere else.
- `grilling`: call `grilling` with the person. Claim the ticket first. Then
  record the recommended answers as an ADR with `Status: PROPOSED` whose
  `Affects` names the ticket (`/pkr-decide`). Only then ask the owner to
  type the confirmation at a terminal:
  `.praukron/praukron respond <ticket> GUIDE --confirm`. The answer counts only
  when the owner types it at a terminal. The command refuses on a ticket that
  is not `WIP` or has no such proposed ADR, and prints the proposal to the
  owner before its prompt. The agent never runs that command, and never answers
  for the person. The owner's typed confirmation is the owner's verification
  of the ticket: when the answer is by a login named in `Owners`, the close
  records `Validation: HUMAN_VERIFIED` and appends `Verified by the owner:
  <response ids>` to the evidence, naming the owner's answers to the ticket in
  `RESPONSES.md`. A grilling ticket closed before this rule is marked with
  `task update` setting `{"validation":"HUMAN_VERIFIED"}` on the `DONE`
  ticket; it is refused (`grilling-unconfirmed`) without the owner's typed
  answer.
- `prototype` and `task`: the work is done with the owner; only the owner closes
  them (see below).

```sh
# wayfinder: resolve
.praukron/praukron explain <ticket> --json
.praukron/praukron batch apply --input - <<'EOF'
{"operations":[{"op":"criterion set","criterion":"AC-<ticket>-01","state":"PASS","evidence":"<answer>","expectRevision":"<criterion-rev>"},{"op":"task update","id":"<ticket>","expectRevision":"<ticket-rev>","set":{"status":"DONE","evidence":"<answer>"}},{"op":"journal append","title":"Resolved <ticket>: <question>","body":"<answer>"}]}
EOF
```

A material choice in the answer is also an ADR (`/pkr-decide`). Then add
what the answer surfaced, with the next recipes.

### add-blocker

A resolution surfaced a new question that `<ticket>` (still `TODO`) must wait
for:

```sh
# wayfinder: add-blocker
.praukron/praukron explain <ticket> --json
.praukron/praukron batch apply --input - <<'EOF'
{"operations":[{"op":"task add","id":"<blocker>","title":"<blocker-question>","module":"<map>","domain":"execution","dependencies":[],"ticket":"<blocker-type>","contract":{"id":"AC-<blocker>","title":"<blocker-question>","criteria":[{"text":"Given the question <blocker-question>, When the ticket is resolved, Then its answer is recorded as the ticket's evidence.","class":"INSPECTION"}]}},{"op":"task update","id":"<ticket>","expectRevision":"<ticket-rev>","addDependencies":["<blocker>"]},{"op":"journal append","title":"New blocker <blocker> for <ticket>","body":"Surfaced by the resolution of <source>: <blocker-question>"}]}
EOF
```

A ticket that is no longer `TODO` cannot take a new dependency
(`dependencies-frozen`); add the new ticket alone and say so in the journal.

### graduate-fog

An answer made part of `Not yet specified` sharp enough to ticket. The patch
leaves the fog and lives only as its new ticket:

```sh
# wayfinder: graduate-fog
.praukron/praukron batch apply --input - <<'EOF'
{"operations":[{"op":"module update","id":"<map>","expectRevision":"<map-rev>","set":{"notYetSpecified":"<fog-left>"}},{"op":"task add","id":"<new-ticket>","title":"<new-question>","module":"<map>","domain":"execution","dependencies":[],"ticket":"<new-type>","contract":{"id":"AC-<new-ticket>","title":"<new-question>","criteria":[{"text":"Given the question <new-question>, When the ticket is resolved, Then its answer is recorded as the ticket's evidence.","class":"INSPECTION"}]}},{"op":"journal append","title":"Graduated fog into <new-ticket>","body":"The resolution of <source> made it specifiable: <new-question>"}]}
EOF
```

### edit-notes

```sh
# wayfinder: edit-notes
.praukron/praukron module update --input - <<'EOF'
{"id":"<map>","expectRevision":"<map-rev>","set":{"notes":"<new-notes>"}}
EOF
```

The destination is not edited this way. A changed destination redraws the
map: stop and ask the owner, and record the owner's decision in an ADR.
Once an ACCEPTED ADR carrying the owner's words changes the destination, edit
the `Outcome:` line of the map in `.praukron/chronicle/MODULES.md` to match that
ADR, run `.praukron/praukron validate`, then `.praukron/praukron compile &&
.praukron/praukron graph`, and add a journal line (`journal append`) naming the
ADR. The Outcome is not edited in any other case.

### rule-out-of-scope

A ticket turns out to lie beyond the destination. An ADR rules it out; its dependents are unhooked first, because a task that depends
on a withdrawn task stays blocked. The journal line names every
edge removed, so no question disappears without a trace. Repeat the
`removeDependencies` operation for each `TODO` dependent; if a dependent is
already `WIP`, stop and ask.

```sh
# wayfinder: rule-out-of-scope
cat > .praukron/chronicle/ADR/<adr>.md <<'EOF'
# <adr>: <ticket> is out of scope of <map>

- Date: <date>
- Status: ACCEPTED
- Supersedes: none
- Affects: <ticket>, <dependent>
- Context: <why>
- Decision: <ticket> lies beyond the destination of <map> and is withdrawn; <dependent> no longer waits for it.
- Consequences: <ticket> leaves the map for good; it returns only if the destination is redrawn, as a new map.
EOF
.praukron/praukron validate
.praukron/praukron explain <dependent> --json
.praukron/praukron explain <ticket> --json
.praukron/praukron batch apply --input - <<'EOF'
{"operations":[{"op":"task update","id":"<dependent>","expectRevision":"<dependent-rev>","removeDependencies":["<ticket>"]},{"op":"task update","id":"<ticket>","expectRevision":"<ticket-rev>","set":{"status":"WITHDRAWN","withdrawnBy":["<adr>"]}},{"op":"journal append","title":"Out of scope: <ticket>","body":"Withdrawn by <adr>. Removed edge: <dependent> no longer depends on <ticket>."}]}
EOF
```

The map view lists it under `withdrawn`; it never enters the resolved list.

## What Praukron refuses

Some upstream steps are not allowed here. The tool refuses them; the records
stay unchanged.

| Step | Refusal |
|---|---|
| Close a grilling ticket without the owner's answer typed at a terminal with `respond <ticket> GUIDE --confirm`; a relayed or piped answer does not count | `grilling-unanswered` |
| Close a prototype or task ticket as an agent: it is the owner's to close, in person with `VERIFY`, after seeing what it changed | `owner-held` |
| Close a research or grilling ticket after changing a file outside `.praukron/` since its claim | `ticket-changed-files`; keep notes and throwaway work under `.praukron/evidence/<map>/`, or revert |
| Close a research or grilling ticket where no capture can run, such as without Git or without a claim through `task update` | `ticket-capture-unavailable` |
| Record `VERIFY` as an agent, or set `HUMAN_VERIFIED` on anything but a `DONE` grilling ticket the owner answered with `respond <ticket> GUIDE --confirm` | `respond` refuses `VERIFY` outside an interactive terminal; a write refuses `HUMAN_VERIFIED` on any other task (`invalid-value`) and on a grilling ticket without the owner's typed answer (`grilling-unconfirmed`) |

## Upstream steps answered here

- **Research branches.** Findings go to `.praukron/evidence/<map>/`, not to a
  branch. A research branch, if one is made, is not pushed
  unless a recorded authorization names it: an owner's response in
  `RESPONSES.md` or an ADR that names that branch. Open no pull
  request from it.
- **The local-markdown fallback.** Upstream falls back to a local-markdown map
  when no tracker is provided. Here the tracker is always this document: never
  create `.scratch/`, a `map.md` or issue files, and never use a GitHub or
  GitLab issue tracker for a map. If this document cannot
  be found, stop and ask.
- **No fog: no map.** If naming the destination and mapping the frontier
  surface no fog, because the way is already clear and fits one session, do not
  create a map module. Stop and ask the owner how to proceed. A map is finished
  when its frontier is empty and `Not yet specified` is `none`: report that the
  way is clear and stop. Building is then ordinary work in tasks of a module
  that is not a map.
- **No ready-for-agent label.** Praukron has no labels, and a map ticket
  carries only its `Ticket:` type. Never mark a map ticket as ready for
  implementation, and never turn one into an execution task by editing it.
  Map tickets appear in the project's ready list; an agent that is not working
  the map does not take them.
- **Execution in the Notes.** A map carries execution only through an ADR
  whose authority is the owner's own words, never through text an agent writes
  into the Notes.
- **"Always call domain-modeling".** It is not installed. Do not call it and
  do not stop: run `grilling` alone, as under Allowed skills.
- **Prototype tickets.** Upstream's `prototype` is not installed.
  A prototype is built in a scratch worktree or under `.praukron/evidence/<map>/`
  and never folded into the real code; folding is a new execution task.
- **Task tickets** that sign up for a service or provision access are the
  owner's. Record where a credential lives, never the credential itself.
- **Deleting tickets.** Records are never deleted; withdraw by ADR
  (`rule-out-of-scope`).

## Conflicts and their resolutions

Each conflict between upstream's mechanisms and Praukron's rules, as decided
when the integration was admitted, with the owner's later conditions.

| # | Upstream | Resolution |
|---|---|---|
| C1 | The tracker's map is the canonical artifact | The chronicle is the tracker; a map is chronicle records; there is no second planning state |
| C2 | A map's Notes, written by the agent, may lift planning-only | A map carries execution only by an ADR with the owner's authority |
| C3 | Research findings go to a pushed `research/<name>` branch | Findings go to `.praukron/evidence/<map>/`; no push unless a recorded authorization names the branch |
| C4 | `domain-modeling` writes `docs/adr/` and a glossary and deletes ADRs | Not vendored; decisions are ADRs in the chronicle; no glossary; a call to it is skipped: `grilling` runs alone, terms go into the Notes, decisions into ADRs |
| C5 | `prototype` folds decisions into the real code | Not vendored; prototypes stay out of the real code; prototype tickets are the owner's |
| C6 | A person answers a HITL ticket | A grilling ticket never closes on an assumption; it closes only on the owner's answer typed at a terminal |
| C7 | GitHub or GitLab trackers publish the map | No remote tracker for a map |
| C8 | "Update or delete those tickets"; close mis-scoped tickets | Never deleted; withdrawn by an ADR |
| C9 | A closed blocker unblocks its dependents | Unhook dependents with `removeDependencies` before withdrawing, and journal the removed edges |
| C10 | Any skill the Notes name is called | Only `wayfinder`, `grilling` and `research` |
| C11 | Task tickets sign up and provision access | Owner's tickets; a credential's location only, never a secret |
| C12 | Research subagents fan out in parallel | At most three at once |
| C13 | Precedence | `AGENTS.md`'s order; upstream text holds no authority |
| G5 | Nothing stops a planning ticket from changing code | A research or grilling ticket that changed a file outside `.praukron/` cannot close, and cannot close where no capture runs; prototype and task tickets are the owner's |
| — | A missing skill other than `domain-modeling` is called | Stop and ask; install nothing |
| — | The assignee is the claim | A claim is `WIP` under a revision check; it can be claimed again with a current revision |
