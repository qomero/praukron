# Changelog

Praukron records its own history in `.praukron/chronicle/JOURNAL.md` and its
decisions in `.praukron/chronicle/ADR/`. This file is the short version, for
people arriving from a release page.

From 4.5.0, version numbers follow semantic versioning: a patch release only
fixes, a minor release adds and breaks nothing, and a major release breaks
something people depend on. Earlier numbers were not always chosen that way;
4.4.0, for one, removed the old workflow names. The rule is in
[`CONTRIBUTING.md`](CONTRIBUTING.md#choosing-the-version-number).

## 4.7.1 — 2026-12-12

- CI runs in two tiers. A pull request whose code is outside the
  platform-sensitive areas runs one Ubuntu job, the unit and installer suites
  on Python 3.9, instead of the full platform matrix. The full matrix runs on a
  pull request that touches the native library, the dashboard server, SQLite,
  file system or process handling, the installer or CI, on a release pull
  request, on `integration/**` branches and on `main`. A documentation-only
  pull request keeps its one job. `scripts/ci_tier.py` chooses the tier and
  holds the list of areas; `CONTRIBUTING.md` says how pull requests are batched
  on an integration branch and how a failing job is traced to its task.
- An upgrade no longer keeps unedited guidance as edited because of line
  endings. A release before 4.6.0 installed from a Windows checkout recorded
  checksums of CRLF text, which did not match the same files checked out with
  LF, so every guidance file was staged under `.praukron/upgrade/` and the old
  `praukron-<name>` workflows stayed. A change of line endings alone, in either
  direction, now counts as unedited. The block in `AGENTS.md` and `CLAUDE.md`
  keeps the line endings of its file.
- A staged version that a person accepts whole is unedited at the next upgrade.
  The installer now records what it stages; for releases up to 4.7.0, which did
  not, it compares the file with what the installed release shipped. A file a
  person edited is still kept byte for byte, with the new version beside it.
- `compile`, and so every structured write, no longer slows down with tasks
  times code references: the comparison of planned and observed scope now
  indexes the references once instead of reading all of them for each task.
  Its output is unchanged.
- `compile`, and so every structured write, no longer fails with a `TypeError`
  when a task names a file in `Files:` and the same file is recorded as
  deleted by that task. The scope comparison now reports the deletion:
  unexpected, unless the task also has a planned reference that deletes the
  file.

## 4.7.0 — 2026-12-12

- A project can name the layers of its architecture in an optional
  `LAYERS.md` in the chronicle: one `## L-<id>: <name>` section per layer
  with `Order:` (1 is the top) and `Paths:` (files, directories or patterns).
  A new installation adds the file with no layer in it; an upgrade neither
  adds nor replaces it.
  `validate` warns about a path two layers claim and a path that matches no
  file; a malformed layer is an error of the record.
- `praukron engine layers` and a new Architecture map section in the
  dashboard's Audit › Records draw the indexed code by those layers, in
  order, with the paths no layer claims as unassigned, or by layers derived
  from imports when none are recorded, and say which. A dependency from a
  lower layer to a higher one, or a cycle between layers, is listed with the
  files and lines that cause it, as a finding to read: never a validate error
  and never a block on a write. The map is derived and never authority.
- `compile` and every structured write now also write
  `.praukron/compiled/chronicle.db`, a SQLite index derived from the chronicle:
  one row per record section, the relations between records (dependencies,
  governing decisions, criteria, references), the task-code references and the
  search index, with full-text search where the platform's SQLite has FTS5. It
  is refreshed by file hash and replaced atomically; a missing, stale or
  corrupt index is rebuilt from the Markdown, which stays the only authority.
- `project.json` no longer carries `references` and `searchIndex`. They are in
  `chronicle.db` (tables `refs` and `search`), and a new `chronicleIndex` key
  in their place names the file and counts each. Every other key is unchanged.
  A tool that read either key from `project.json` reads it from the index.
- A pull request that changes documentation only (Markdown, files under
  `docs/` or `changelog.d/`, never `AGENTS.md` or the guidance the installer
  delivers) now runs one CI job on Ubuntu, the unit suite and a check that
  every relative link in the changed files resolves, instead of the full
  platform matrix. Every other pull request, and every push to `main`, runs
  the full matrix as before. `scripts/ci_docs.py` classifies the changed
  files and checks the links, with the standard library only.
- A `/pkr-dashboard` workflow opens the dashboard from an agent host, installed
  beside the other workflows for Claude Code, OpenCode and Codex on a new
  installation and an upgrade. With no argument the agent runs
  `praukron dashboard --serve --open --port 0` in the background, records the
  server's process, and reports the address with its token, that the server
  listens on 127.0.0.1 only, that the token is not to be shared, and how to
  stop it. `static` writes and opens the page without a server, `stop` stops
  only the server the workflow recorded, and `--lang <code>` is passed to the
  command. `AGENTS.md` lists it within its size budget.
- A `/pkr-help` workflow and a `praukron help [name]` command list every
  installed `/pkr-` workflow and every `praukron` command with a one-line
  description, grouped as workflows, reading, writing and maintenance; with a
  name, they show that workflow's or command's description and usage. The
  list is read from the installed workflow files, which now carry a
  `description` and `usage` in their front matter, and from the command-line
  parser, so it follows any workflow or command added, removed or renamed.
  `/pkr-help` is installed for every host on a new installation and an
  upgrade, and `AGENTS.md` lists it within its size budget.
- The documentation names C and C++ among the languages whose symbols a
  task's close records with the graph library present. The README's limits,
  the code graph document, the guide and the `/pkr-work` workflow no longer
  list C and C++ as planned or as file references only.
- The documentation now matches 4.7.0. The README's limits say that a
  task's close records Python symbols, and with the graph library those of
  TypeScript, TSX, JavaScript, Rust and Go, while C and C++ keep file
  references. The code graph document and the guide list C and C++ symbols
  as what is planned, the guide describes path alias resolution under the
  engine's limits, and the overview of what lives where names `LAYERS.md`
  and `compiled/chronicle.db`.
- The counts that the embedded graph reports after `engine index` and a
  refresh (`symbols`, `edges`, `resolved_edges` and each changed repository's
  `resolve`) now describe the graph after path alias imports are resolved.
  Before, they were taken before that step and left out the calls resolved
  through a path alias, so they could be lower than what `engine status` and
  `engine export` report for the same graph.
- With the optional graph library present, a task's close now also records
  the changed functions, methods, classes, structs, unions, enums and type
  aliases of C (`.c`, `.h`) and C++ (`.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`,
  `.hxx`) files, by the same rules, limits and unresolved reasons as the
  other outlined languages. The library's outline (`praukron_graph_outline`)
  reads both languages; a `.h` file is read as C. Namespaces keep `::` and a
  method is joined to its class with `.` (`billing::Ledger.post`), whether it
  is defined in its class or outside it (`void billing::Ledger::post()`).
  Overloads, and a method declared in its class and defined outside it, are
  one symbol whose range spans every definition. Without the library the
  capture is unchanged.
- With the optional graph library present, a task's close now also records
  the changed functions, methods, structs, enums, traits, interfaces and type
  aliases of Rust (`.rs`) and Go (`.go`) files, by the same rules, limits and
  unresolved reasons as TypeScript. The library's outline
  (`praukron_graph_outline`) reads both languages. A Go method is named
  `Receiver.method`; a Rust method `Type.method` after its `impl` block's
  type, trait `impl`s included, or `Trait.method` when a trait declares it,
  with Rust modules kept as `module::Item`. Without the library the capture
  is unchanged.
- A task's close now records the changed functions, methods, classes,
  interfaces, type aliases and enums of TypeScript, TSX and JavaScript files
  (`.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`) when the
  optional graph library is present, by the same rules and limits as Python
  symbols. The library gains an outline of one file, read with its own
  tree-sitter grammars and no index (`praukron_graph_outline`). A file the
  grammar cannot parse is listed under `symbolsUnresolved` with the reason,
  and the close goes on. Without the library the capture is unchanged:
  Python symbols only.
- The embedded graph resolves TypeScript and JavaScript imports written through
  a path alias, such as `from "@/lib/auth"`. It reads `compilerOptions.paths`
  and `baseUrl` from the nearest `tsconfig.json` or `jsconfig.json` above each
  file, follows `extends` by relative path, and accepts comments and trailing
  commas. A call through such an import now gets the same edge as a call
  through a relative import, so `engine query callers` finds it. A project
  without such a file is indexed as before.
- `context`, `retrieve --json`, `explain --json`, `engine`, `scope`, `ref`,
  `archive --json` and the JSON replies of every structured write, including
  `--schema` and `--dry-run`, now print non-ASCII text as written in UTF-8
  instead of `\u` escapes, so Vietnamese titles, responses and journal entries
  cost agents their plain size. The JSON parses to the same values. Standard
  output is still switched to UTF-8 when the console or pipe uses another
  encoding, as on Windows. Files whose bytes are pinned (`project.json`, the
  compiled views and the dashboard) are unchanged.
- What an owner response records is narrower. The owner's decisions,
  approvals, refusals, choices and feedback on the product or the work, given
  outside `RESPONSES.md`, are still recorded there verbatim, attached to the
  task, assumption or decision they concern. An operational instruction
  (report progress, checkpoint, stop the machine, read CI, clean up) is
  carried out and noted in the journal when it matters, not recorded as a
  response, so it no longer rides in the packet every later agent on a task
  reads. When unsure, the agent records it. `AGENTS.md`, the coordinate and
  checkpoint workflows, the skill, the `RESPONSES.md` template, the guide and
  the specification say so; `AGENTS.md` stays within its byte budget, and no
  existing response changes.

## 4.6.0 — 2026-12-09

- The dashboard has one right panel with two tabs, **Waiting for you** and
  **Details**, and two levels of navigation: the four tabs Home, Work, Review
  and Audit, and one row of subtabs under each tab that holds more than one
  view. The panel opens on Waiting for you when something waits and nothing is
  selected, and a selection switches it to Details; the waiting strip above the
  tabs, Home's right-hand column and the strip of lists at the bottom are gone.
  Work has Map, List and Breakdown, and the critical path, phases, gates and
  Gantt diagrams are a switch inside the map; Review has Now, Upcoming,
  Assumptions and Agent permissions; Audit has Evidence, Decisions, Records,
  Operations and Journal, which take the former lists and accordions. Every
  section is in exactly one subtab, and links from before the change (tabs,
  `#work-view-…`, `#tasks`, `#graph`, `#waiting` and record anchors) still
  land on the same content. The main area no longer scrolls 20 px sideways:
  the sticky tab bar reached into the scroll container's padding, so the gutters
  now belong to the content. Wide tables (the code tables of Audit › Records,
  the agent permissions) scroll inside their own box, and a long path in a
  heading breaks at the edge, so no section widens the page. The Work map opens at a scale where node labels
  read at 11 px or more, with Fit all kept as a control. `Shift+W` now opens
  the Waiting tab, and `b` is gone with the bottom panel.
- Windows is tested on every change: CI runs the unit suite and the installer
  suite on Windows with Python 3.13, with Git for Windows' default
  configuration. `.gitattributes` checks text out with LF on every system, so a
  Windows checkout holds the bytes the installer and the tests compare against;
  the tests that wrote fixtures in text mode, decoded `node` output with the
  locale's encoding, or looked for an extensionless command on `PATH` now do
  what they meant on Windows too. The README says which platforms and Python
  versions CI covers.

## 4.5.1 — 2026-12-08

- Marking a dashboard out of date after a write no longer shifts its
  translations. The notice used to be inserted near the top of the page, so the
  page script paired every later text node with the source text of a node three
  places earlier and wrote the wrong label everywhere (tabs, headings, the side
  panel). The notice now goes at the end of `<body>`, after every recorded text
  node, so pages rendered by 4.4.0 and 4.5.0 stay aligned too. CSS still shows
  it at the top of the window, in the page flow: the header moves down below it
  instead of being covered. Pages rendered from now on also skip it by
  its `data-i18n-skip` attribute. The notice's text and when it appears are
  unchanged.

## 4.5.0 — 2026-12-07

- `docs/code-graph.md` lists every `engine` subcommand the parser defines (`search`, `query` and `overlap` were missing) and no longer states a count; a test ties the list to the parser and to the README's command table.
- `retrieve <task> --package --expand` brings back the code parts the first budget removed, as far as the expanded budget holds them, and no longer reports the package as over budget while its tokens are under the expanded budget.
- A routed `engine query` for an operation other than `search` keeps the first partial answer an earlier source gave, such as the engine's exact `callees` edge, instead of ending on the built-in search's match of the symbol's own definition; the search step is still recorded, with the reason `not-chosen`. When no earlier source answered, the search answers as before.
- A written rule for renames and removals. From the release after 4.4.0, a renamed or removed command, workflow name, flag or installed path keeps working under its old name for at least one minor release, and says, when used, what replaces it and in which release it goes away; an exception needs the project owner's decision and is named as breaking in the changelog. `CONTRIBUTING.md` states the rule and the README's "Releases" section links to it. The 4.4.0 rename of the workflows stays as it is, with no alias. `scripts/changelog.py assemble` now puts a fragment named `<task id>.deprecated.md` under `### Deprecated` and one named `<task id>.breaking.md` under `### Breaking changes`, and `changelog.d/README.md` tells authors when to use each.
- The README says what the core needs and what each optional part adds. A new section, "What the core needs", linked from the top, states that the core runs on Python 3.9 or newer and Git, with no package outside the standard library, no network and no model, and gives for CodeGraph, the embedded graph library and the Wayfinder extension how each is turned on, what it adds and what you see without it. `tests/test_core_alone.py` installs a project with none of the three and runs every command the section names; it fails if the section names a command it does not run.
- The chronicle's own guide, installed as `.praukron/chronicle/README.md`, now tells an agent to write the handoff with `.praukron/praukron handoff set --input -` in its working rules and its checkpoint steps, instead of updating or rewriting `HANDOFF.md` by hand; the guide's troubleshooting row for a stale reference in the handoff says the same. A new test reads every shipped guidance surface and fails when one tells an agent to rewrite, update or edit `HANDOFF.md` without naming `handoff set`.
- `praukron handoff set --input -` writes the working handoff as one section and moves every older section, byte for byte, into `archive/P-NONE/HANDOFF.md`, placed and restored by `archive/HANDOFF.order.json` like the sections `archive apply` moves. Any agent may run it: it takes no phase, no plan digest and no owner step, and it moves handoff sections and nothing else. `/pkr-checkpoint` uses it instead of rewriting `HANDOFF.md`, so a resume reads one checkpoint instead of the whole history; a handoff of 86 sections and 234,601 bytes drops to 261 bytes, and a task packet's `handoff` from 13,297 to 259 bytes. Upgrading changes no `HANDOFF.md`; the first `handoff set` does.
- `praukron preflight <task> [--role builder|reviewer] [--base <rev>] [--brief [<BR-id>]] [--json]` is a read-only check a coordinator or a host runs before it starts an agent. It refuses, with every reason in one run and a nonzero exit, when the task or its contract is missing in the working chronicle or at the Git revision named by `--base` (read with Git, nothing checked out), when the task's state does not fit the role (a builder on a `DONE` or `WITHDRAWN` task or one with an unfinished dependency, a reviewer on a `WITHDRAWN` task), when `--brief` finds no brief that is not `CLOSED` and names the task, and when a criterion's text or class differs between the base and the working chronicle. `--json` prints the same as one line. It writes nothing and does not detect a live session in a worktree. `/pkr-coordinate` says to run it before starting an agent.
- The README states no version and no count of tests by hand any more
  (issue 143). A badge reads the version from GitHub Releases, a CI badge
  links to the runs on `main`, and each run of the unit suite writes the
  version from `VERSION` and the number of tests it ran into its summary and
  a notice. A new test, `tests/test_docs_figures.py`, fails when a count of
  tests or a present version is written into `README.md`, `CONTRIBUTING.md` or
  `docs/` again, and when the CI step that publishes them is removed; the
  test that required the README to name `VERSION` now requires it to name no
  present version and to link to the release marked *Latest*. Measured claims
  whose raw output is not published (the two-agent audit, the continuity
  pilots, the write benchmarks, the session token study, the graph engine's
  resolution figures) now say in place that they are self-reported. The README
  and the guide no longer state a count of write commands that had gone stale.
- The README is shorter and starts with what a new reader needs: the problem,
  the one-line install, what you get (the dashboard and a context packet), a
  recorded demo of a cold resume, and a section "How is this different?" that
  compares Praukron with plain `CLAUDE.md` or `AGENTS.md` files and ADR
  folders and with other memory tools, including where Praukron is the weaker
  choice. The longer sections moved unchanged to `docs/how-it-works.md`,
  `docs/contracts.md`, `docs/code-references.md` and `docs/code-graph.md`.
  `docs/demo.md` gives the steps that reproduce the demo.
- Tests that compare a date the product writes with today's date now fix the day for the test, so a run of the suite that crosses midnight no longer fails for no reason. Only the tests changed.
- A grilling ticket of a map that the owner confirmed with `praukron respond <ticket> GUIDE --confirm` is now `HUMAN_VERIFIED`: the owner's typed confirmation is the owner's verification of the ticket. The structured write that sets such a ticket `DONE` records `Validation: HUMAN_VERIFIED` and appends `Verified by the owner: <response ids>` to its evidence, naming the owner's typed answers to it in `RESPONSES.md`, so `status` lists no `VALIDATION_GAP` for it. A confirmation counts when it is a `GUIDE` response typed at a terminal by a login named in `Owners`, not recorded by a delegate; a ticket closed on any other answer stays `UNTESTED`.
- An existing project marks a grilling ticket it closed before this release with `task update` setting `{"validation":"HUMAN_VERIFIED"}` on the `DONE` ticket; the evidence it already holds is kept and the same phrase appended. The write is refused as `grilling-unconfirmed`, naming what is missing, when the ticket has no such confirmation, and as `grilling-not-done` before the ticket is `DONE`. For every other task `HUMAN_VERIFIED` is refused as before. `validate` reports a grilling ticket marked `HUMAN_VERIFIED` without the owner's typed confirmation (`grilling-verified-without-confirmation`).

## 4.4.0 — 2026-12-04

**The slash commands are renamed.** They are now `/pkr-<name>` (`/pkr-work`,
`/pkr-resume` and the other five). After an upgrade the old `/praukron-<name>`
names are gone and there is no alias. Also in this release: a liveness check
that is safe on Windows, a README that says Windows is not yet covered by
automated tests, and five clearer messages.

- Five messages say each thing once and name the right fix. A refusal relayed
  by `batch apply` no longer repeats its next step: the `ticket-changed-files`
  and `grilling-unanswered` hints, and every other refusal an operation in a
  batch returns, now read as they do through the command on its own. A
  `module update` refused with `empty-set` names `notes` (Notes) and
  `notYetSpecified` (Not yet specified) instead of task fields.
  `ticket-needs-owner` states the rule once and the fix once. After
  `install.sh --allow-downgrade` over views a newer release wrote, the
  installer names that cause and gives
  `praukron compile --force && praukron graph --force && praukron dashboard --force`
  instead of sending the reader to `validate`, which reports nothing. The
  `praukron --help` summary of `engine` lists `overlap`, and a test keeps it in
  step with the parser.
- The slash commands are shorter. They are now `/pkr-init`, `/pkr-work`,
  `/pkr-decide`, `/pkr-checkpoint`, `/pkr-resume`, `/pkr-coordinate` and
  `/pkr-baseline`, installed as `.praukron/commands/pkr-<name>.md` with their
  Claude Code and OpenCode entries under the same names. After an upgrade the
  old names are gone: `/praukron-work` and the other six no longer exist, and
  there is no alias. The installer removes each `praukron-<name>.md` workflow
  file and host entry it installed that nobody edited since; one that someone
  edited is kept, with its replacement staged beside it in
  `.praukron/upgrade/`, as for any other edited guidance. Nothing else was
  renamed: the command-line tool is still `praukron`, the directory is still
  `.praukron/`, and Codex still runs `$praukron <workflow>`.
- `vendor/wayfinder/UPSTREAM.md` now says, step by step, how to move the
  vendored Wayfinder, grilling and research skills to a later upstream commit:
  choosing the commit, listing what changed, fetching and comparing the files,
  reviewing licence, calls and security before copying, updating the record,
  the installer list and the test that pins the commit, and running both
  suites. Documentation only; no vendored or installed byte changes.
- On Windows the index state no longer asks whether the indexing process lives
  with `os.kill(pid, 0)`, which there sent a Ctrl+C event to a live process and
  read an ended one as alive, so a stale marker showed the index as indexing for
  ever. It now asks Windows through the standard library (`OpenProcess` and
  `GetExitCodeProcess`) and sends nothing; Linux and macOS behave as before.
- The README now says Linux and macOS are tested automatically on every change
  and Windows is not yet covered by automated tests, and that on Windows you
  install from the release command rather than from a Git checkout that
  converts line endings.

## 4.3.0 — 2026-12-04

This release adds the optional Wayfinder extension and completes task-code
intelligence. `install.sh --with-wayfinder` installs it: maps that plan what is
not yet known, tickets with a typed kind, and the owner's typed confirmation
that closes a grilling ticket. Task-code intelligence gains routed structural
queries with their provenance, scope comparison, rename and deletion history,
bounded code context packages and a built-in fallback search. For someone
upgrading, one thing changes: `praukron respond <ticket> GUIDE --confirm` on a
grilling ticket now refuses, recording nothing, when the ticket is not claimed
or no proposed decision names it. Nothing else changes without opting in; a
chronicle without maps compiles, validates and renders as before.

- `praukron engine overlap [--json]` reports overlapping work between WIP
  tasks as information: a direct file overlap or direct symbol overlap names
  both tasks, from planned and observed references, and where the graph index
  can be read a potential dependency overlap, labelled `derived`, names two
  tasks when one resolved edge links code each references. Without an index
  the direct overlaps are still reported and dependency overlap is unknown.
  It reads the index with `sqlite3` alone, never loads the graph library or
  refreshes the index, and refuses, locks or schedules nothing.
- One shape for structural answers about code, from five sources asked in a
  decided order (engine edges, agent relations, index definitions, task-code
  references, the built-in search). `praukron engine query <operation>
  <subject> --source <source>` asks one named source one question; every
  answer names its source, the engine commit and interface version where the
  source is the engine, the indexed revision, a status, its completeness (and
  the basis for calling it complete) and whether it was truncated. A source
  that lacks an operation answers `unsupported` with nothing else; a graph
  library that is absent, cannot be loaded or fails inside a call gives that
  status and exit code 0. Diagnostics carry no environment value, credential
  or token.
- `praukron engine status` (text and `--json`) and the dashboard's *Code
  sources* list the sources in order with availability and version, and the
  index as fresh, stale, indexing, unavailable or unknown, with its revision
  and the times it was created and last refreshed. A working tree changed
  since indexing is never fresh. `status` also reports the engine's
  incremental indexing, branch isolation and working-tree indexing as
  supported, unsupported or unknown, with how each was established.
  `engine index` records the working tree and creation time in `build.json`
  and marks a run in progress; no query refreshes an index.
- `praukron engine query` without `--source` routes the question. A task id,
  a decision id, a file path or an exact `path#symbol` is answered from the
  records and task-code references without asking the graph. Any other
  question walks the sources in the decided order, leaving each one that lacks
  the operation, cannot be used, fails, reads a stale or incompatible index or
  finds nothing, and treating an answer that misses what was named, says it is
  incomplete or leaves a relationship unresolved as partial. The result names
  each source asked, why it was left, its latency, output size and the
  artifacts it added, and says when graph data was not used. With `--source`
  the command is unchanged.
- `praukron retrieve` answers a question in ordinary words: it matches task
  titles, decision titles, acceptance criteria and assumptions, loads the
  records that match, and lists them under `FOUND` (JSON `found`) with the
  files and symbols they reference. Results are ranked exact identifier,
  verified, at the current revision, active, governance, then historical and
  indirect, deterministically; tests are kept and labelled `test`. Standard
  library only, bounded to 25 results.
- `praukron retrieve <task> --package [--expand] [--limit N] [--json]` builds a
  task's bounded code context package: the governing decisions and their
  standing, active assumptions, acceptance criteria and authority constraints
  first; then planned and observed scope and their comparison, risk signals,
  and the code (entry points, relevant symbols, dependencies, execution paths,
  relevant tests), each labelled with its source and the index revision, or
  marked unavailable without an index; then provenance and retrieval metrics.
  Budgets default to 1,000 tokens for the first retrieval, 4,000 expanded and
  8,000 per package (`--first-budget`, `--expanded-budget`,
  `--package-budget`), estimated as a quarter of the characters. Over a budget
  the governance, the task's own scope and the provenance are kept, duplicates
  are removed, and the package says it was truncated and how to continue. With
  no `--limit`, at most twenty code artifacts are returned. Code names, paths
  and source lines are labelled untrusted data and never followed. The graph
  library is never loaded and no index is refreshed; `retrieve` without
  `--package` and `context` are unchanged.
- Artifact history survives renames and deletions. A captured rename records
  Git's own report (`git diff -M: R087`) in its evidence, and a modified symbol
  of a renamed file records its earlier `path#symbol` in `Was`. `praukron refs`
  on a path or symbol now returns `renamedTo` and `renamedFrom`, each with the
  record, its evidence and revision, and the earlier references; and `deleted`
  with `deletedBy` when the latest observed record deletes the artifact or its
  file. The text output shows the same.
- Identity is never guessed. A capture that deletes one artifact and creates
  another sharing only its name, or deletes and creates symbols in one file or
  under one qualified name (a rename, a move, a split or a merge), keeps them
  as separate records, and each records why identity is not shown in a new
  `Uncertainty:` field. A change to an artifact that another record changed on
  a line of work that is neither an ancestor nor a descendant is recorded the
  same way, and `refs` marks the earlier record with `uncertainWith`.
- `praukron scope compare <task> [--json]` compares a task's planned references
  with its observed ones and reports each artifact once, as an expected
  modification, newly introduced artifact, unplanned modification, expected
  artifact not modified, unexpected deletion, symbol-level scope deviation,
  unresolved attribution, insufficient scope information or potential indirect
  impact. A difference is a deviation; it is called a violation only when it
  cites an ACCEPTED ADR by which the change was rejected. The compiled model
  carries the comparison under `scope`, and a task's Code References section in
  the dashboard lists its scope deviations with their kinds. A task with no
  planned scope, or nothing observed, gets one finding that counts the artifacts
  not compared (`--every-artifact` lists them).
- `praukron scope extend --input -` records a scope extension: its reason, in a
  new `Extension:` field, and one planned reference per added artifact, always
  `proposed`. The owner authorizes an artifact through a `ref set` replacement,
  which keeps the extension; earlier references are unchanged.
- `refs`, `why`, `engine map` and `engine query` now also refuse a path that
  passes through a directory that is a symbolic link out of the repository
  (`invalid-reference-path`); absolute, `..`, drive and backslash (UNC) paths
  were already refused. A link's own path is still accepted. `engine query`
  with `--source engine` or `--source definitions` now applies the same path
  rule to a path subject. New tests prove the task-code layer refuses paths
  outside the repository, records no content of any file in a capture or a
  reference write, keeps ignored files out of a capture, and hands the graph
  library only the repository root. The documentation now says that the graph
  library reads and indexes every file Git does not ignore and that is not
  hidden, that a file holding a secret is kept out by ignoring it, and that
  handling what CodeGraph sends over the network is the user's.
- Documentation for 4.3.0: README introduces the optional Wayfinder
  extension; the guide walks through it in one section, from installing it to
  the owner's typed answer to a grilling ticket, with output from a real run;
  the specification adds the refusals of `module update` and
  `respond --confirm`, the map packet's `responses`, and the extension's
  files. The dashboard images are regenerated from the current interface, and
  a new one shows a map in the product hierarchy. The guide and README say how
  to write the generated views again after a downgrade.
- `engine map` resolves a Go method with a receiver (`Store.Open`) and a Rust
  method in an `impl` block (`Engine::open`) under their type. The engine
  stores such a method with no parent and names the type in its `container`
  column; the match places the method under the one symbol of its file with
  that name, or under the container alone when the file holds none. Where two
  symbols of the file carry the name, nothing is guessed, and a bare method
  name matches as before.
- `praukron engine search`: a built-in last fallback search beneath the code
  graph that needs neither the graph library nor ripgrep. Several words find
  the index's symbols ranked by BM25 through the standard library's SQLite
  FTS5, each with kind, path and lines; the answer names its source, says when
  and at which commit the index was built (`engine index` now records the
  commit in `.praukron/engine/build.json`), and marks a result whose file
  changed afterwards as older than the file. Without FTS5 or an index it says
  which step is unavailable and answers from ripgrep where present, else from
  a scan of the files in Python. `--exact` and `--regex` always read the files
  as they are now, never the index; `--hidden` and `--no-ignore` include hidden
  and Git-ignored files. The index is opened read only and never refreshed by
  a search.
- Maps: a module marked `- Map: wayfinder` plans what is not yet known, its
  tasks are tickets and a blocking edge is a dependency. Optional module fields
  `Map`, `Notes` and `Not yet specified` reach `project.json`, every task
  packet's lineage and the module view, each only when authored; a chronicle
  without them compiles exactly as before. `praukron module update` rewrites
  `Notes` or `Not yet specified` under a revision check, alone or in
  `batch apply`.
- `praukron context --module <M>` (JSON, or `--text`) returns a module's
  fields, its frontier by the rule of the global ready list (owner-held
  tickets marked), what is claimed, blocked, resolved and withdrawn, and the
  tickets to review after an assumption under them was revised or rejected or
  a decision under a resolved one was superseded, with their dependents.
- `task update` adds and removes dependencies of a `TODO` task
  (`addDependencies`, `removeDependencies`), writing only its `Dependencies:`
  line; an unknown id, the task itself, a cycle, a stale revision and a task
  that is not `TODO` are each refused with their own code.
- `task add` takes `ticket` (`research`, `prototype`, `grilling`, `task`) for a
  task of a map only; a `prototype` or `task` ticket needs `authority` `owner`.
  `validate` reports the same rules for hand-written records.
- The write that closes a research or grilling ticket is refused when its
  capture shows a file changed outside `.praukron/`, naming the files, or when
  the capture cannot run. A grilling ticket closes only after the owner's
  answer, typed and confirmed at a terminal with
  `praukron respond <task> GUIDE --confirm`; `respond` refuses that record's
  `Via` from every other path, and a `--via` with a line break. Every other
  task closes exactly as before.
- The installer can install into the checkout it runs from: a file that is
  its own source is no longer copied onto itself, and a repeated run adds the
  Agent skills pointer only once. An edited Praukron block in `AGENTS.md` is
  still kept, but now gains the Agent skills pointer with `--with-wayfinder`
  and loses it with `--without-wayfinder` when its lines are exactly the
  shipped ones.
- The Wayfinder tracker document no longer stops a new map at `domain-modeling`:
  the agent runs `grilling` alone, terms go into the map's Notes and decisions
  into ADRs. It also says when an agent may edit a map's `Outcome:` line, that
  a grilling ticket is claimed and its recommended answers proposed as an ADR
  before the owner confirms, and that open owner `responses` in a map packet
  are acted on and cited.
- `praukron context --module` lists, under `responses`, each owner response
  on a closed ticket of the map that no ADR `Authority` line and no evidence
  of the map cites; `praukron respond <ticket> GUIDE --confirm` on a grilling
  ticket refuses, recording nothing, unless the ticket is WIP and a proposed
  ADR names it in `Affects`, and otherwise shows the ticket and each proposed
  decision before asking for the answer.
- `install.sh --with-wayfinder` installs an opt-in extension: upstream's
  `wayfinder`, `grilling` and `research` skills, byte-identical at a pinned
  commit of `mattpocock/skills` (vendored in `vendor/wayfinder/` with
  upstream's MIT licence and an `UPSTREAM.md` record of source, hashes and
  dependencies), into `.agents/skills/`; Praukron's tracker document
  `.praukron/wayfinder/TRACKER.md`, which gives every Wayfinder tracker
  operation as an exact command and states the steps Praukron refuses; and an
  `## Agent skills` pointer in the Praukron block of `AGENTS.md`. Upgrades keep
  the extension and any edited copy of its files; `--without-wayfinder`
  removes it and leaves every map record in the chronicle. Without the flag
  the installation is unchanged.
- `install.sh --with-wayfinder` also installs the `SKILL.md` of the
  `wayfinder`, `grilling` and `research` skills under `.claude/skills/`, where
  Claude Code reads skills, byte-identical to the copies under
  `.agents/skills/`, which hosts such as Codex read; `agents/openai.yaml`
  stays under `.agents/skills/` only. An installation that already has the
  extension gets them on its next install. They follow the extension's upgrade
  and removal rules: an edited copy is kept with the new version staged, and
  `--without-wayfinder` removes them or refuses when one was edited. A skill
  of the same name under `.claude/skills/` that the installer did not write is
  never overwritten or removed; the installer says so and stages its own copy
  under `.praukron/upgrade/`.
- Maps show where agents and the owner already look. `INDEX.md` gains a
  `## Maps` section naming each map module with its frontier, claimed,
  blocked and resolved counts and the `praukron context --module` command.
  In the dashboard, a map's block in the product hierarchy shows its
  destination, notes, what is not yet specified, its frontier, resolved
  tickets and what is out of scope, from a `view` that `project.json` now
  carries for each map; Review lists the grilling tickets that wait for the
  owner's answer typed at a terminal. No tab or workspace is added. A project
  without maps gets a byte-identical `INDEX.md` and page.
- A resolved ticket in the module view lists, under `handoff`, the tasks
  outside its map that depend on it, with the ticket's decisions that govern
  them; a task packet marks a dependency that is a ticket of a map with
  `map`, `ticket` and the ticket's `decisions`.

## 4.2.0 — 2026-12-02

- `praukron archive` now reaches the files that grew without end. A task's
  `CLOSED` briefs (`COORDINATION.md`) and its code references (`CODE.md`) move
  with it to `archive/<phase>/`, verbatim, under the same plan, digest,
  transaction, read-back, recovery and immutability rules; conventions never
  move, and an `ACTIVE` brief still keeps its task in place. Every apply also
  moves every `HANDOFF.md` section but the newest, in order, to the archive of
  the phase it names; `archive/HANDOFF.order.json` records the newest-first
  order of all sections so `restore`, in any order of phases, puts them back
  where they were. Packets, `retrieve` (including `"handoff <heading>"` and
  `"whole handoff"`), `refs`, `engine map`, validation and the dashboard read
  the archived records. `validate` reports a convention or an `ACTIVE` brief
  found in an archive (`archived-convention`, `archived-active-brief`).
- `status` and the generated `INDEX.md` (`## Archive due`) now say when
  archiving is due: each record file over 262,144 bytes
  (`archive.NOTICE_BYTES`) from which a plan would move a record, with its
  size, the phases and the `archive plan` command. It is a notice only; nothing
  moves without the owner's `archive apply`. It costs one `stat` per record
  file below the threshold and one in-memory plan per phase above it.
- Owner responses are archived too. A response in `RESPONSES.md` moves,
  verbatim and with its number, to `archive/<phase>/RESPONSES.md` with the task
  or assumption it answers, once it no longer awaits reconciliation; a response
  that awaits reconciliation, or answers a record that stays, stays. Archived
  numbers count when the next response is numbered, so none repeats. Owner
  verification, `validate`, `explain`, `context`, `retrieve` and the dashboard
  read archived responses, and `restore` returns them in number order, byte for
  byte. Response order is now checked within each file. Only `ADR/` never moves.
- `praukron archive restore` no longer refuses a journal that is not in date
  order. An entry written after later-dated ones was placed back by date, so the
  restored journal differed from the original and the read-back refused with
  "the journal order read back differently after the move". Entries now return
  to the place they stood: `archive/JOURNAL.order.json` records headings in
  file order across the working and archived journals, and placement follows
  it, so an apply followed by a restore gives back the journal byte for byte.
  When that recorded order cannot hold, placement falls back to date order and
  the read-back still refuses a restore it cannot reproduce exactly.
- `praukron archive restore` now puts returned tasks, contracts and other
  records back where they stood instead of at the end of their file. Each
  apply records, in `archive/RECORDS.order.json`, the order of records in every
  file it changes and any line breaks after a moved record that are not one
  blank line; restore inserts each record before whatever followed it. That
  order also names every other level-one or level-two heading in the file, so
  text that is not a record, such as a `# Migrated contracts` heading or a
  convention between briefs, keeps its place around restored records. After
  several phases are applied and restored, in either order, every working file
  equals its original byte for byte.
- `praukron archive` now moves a `WITHDRAWN` task as it moves a `DONE` one,
  under the same rules: with its contract, briefs, code references, responses
  and journal entries, and kept in place by an `ACTIVE` brief or, under
  `P-NONE`, by a working task that depends on it. `restore` returns it byte for
  byte, and a task that depends on it reports the same blocker throughout.
- A task can now be `WITHDRAWN`: work a decision withdrew or superseded on
  purpose, which will never be done. It names the decision in `- Withdrawn by:`,
  and `validate` refuses the status without one. A withdrawn task counts as
  neither open nor done: it leaves ready, blocked, late, the critical path and
  every progress figure; `status` lists it on its own line; the dashboard draws
  it as a faint dashed ring. A task that depended on it stays blocked and says
  the dependency was withdrawn, and by which decision. `task update` sets it
  with `set.withdrawnBy`. A chronicle without a withdrawn task reads exactly as
  before.

## 4.1.1 — 2026-12-01

- Packets: a task packet (`praukron context <task>`, every `--role`) and
  `praukron retrieve "handoff"` now carry the newest handoff section in full,
  each older section of `HANDOFF.md` by its heading only, and one line saying
  how to read an older one: `praukron retrieve "handoff <its heading>"` returns
  that section in full, and `praukron retrieve "whole handoff"` the whole file.
  The newest section is the first, as a handoff is written newest on top. A
  handoff with one section or no `## ` heading is carried as before, and
  `HANDOFF.md` itself is unchanged. On this repository one task packet falls
  from 92,042 to 11,849 characters.
- Guidance: the coordinator's rules move word for word from `AGENTS.md` to a new
  installed workflow, `.praukron/commands/praukron-coordinate.md`
  (`/praukron-coordinate`, with Claude Code, OpenCode and Codex entries).
  `AGENTS.md` keeps a short pointer and every write payload example; its
  Praukron block falls from 13,607 to 12,918 bytes. Installing or upgrading
  adds the new file and the shorter block.

## 4.1.0 — 2026-11-28

This release rebuilds the dashboard around the shape of the project, lets the
owner hand the verification of owner tasks to a named agent, stops capture from
claiming work it cannot attribute, and adds an optional code graph that answers
what a planned change runs into and why a piece of code is as it is. The page
is now one shell that opens on Work, where the lanes, a force view and a 3D view
draw the same tasks, decisions and assumptions, and a strip lists what waits for
the owner. A 4.0.0 chronicle needs no change: the one new chronicle file,
`AUTHORITY.md`, is optional and grants nothing when it is absent.

- Dashboard shell: the page is one shell around Home, Work, Review and Audit,
  with a header and search, a **Waiting for you** strip, a side panel and a
  bottom panel that share one project, one selection and one set of filters.
  It opens on Work on a first visit; an address fragment or the last workspace
  still wins. The strip lists open owner tasks, DONE owner tasks without the
  owner's verification and open assumptions, each once, split into *now* and
  *upcoming*, with what each blocks (transitive first, direct beside it) or
  affects, and dates only from records; kinds the project does not record are
  named, not counted as zero. A task opens in the side panel, which shows
  everything the task dialog showed. Each panel hides, shows and resizes:
  `s`, `b` and `Shift+W` toggle the side panel, the bottom panel and the strip,
  and `f` hides them all. `/`, arrows, Enter and Escape work without a pointer,
  and a text view and a relations list carry the graph as words. The page stays
  a derived view and writes nothing new (T-DASH-SHELL-01).
- Three views of Work draw the same nodes, lines, selection, filters, search
  and side panel, with the same shapes and words, and the chosen view is
  remembered. The **lanes** (`1`, the default) put phases in columns, modules in
  bands and a task's dependency depth from left to right, with decisions and
  assumptions below the tasks they bear on; positions are computed in Python.
  The **force** view (`2`) shows tasks clustered by module, each cluster a named
  circle, with a decision or assumption shared across modules between them; it
  is computed in the page when first opened, seeded so the same input gives the
  same positions, and settles by itself (T-DASH-SHELL-01, T-DASH-FORCE-01).
- The **3D** view (`3`) is an immersive view for exploring the project rather
  than working it:
  phases are stacked floors, modules cluster on their floor, and decisions and
  assumptions float near what they bear on. Far modules fold into a counted
  bubble, labels never print over one another, and the selection, its chain and
  waiting items are always labelled. By default it turns by itself on two axes,
  one vertical turn in about 60 seconds and one tilt turn for every two; `m`
  switches to one axis, `p` pauses, `[` and `]` change the speed, drag orbits,
  the wheel or `+` `-` `0` zoom, and Shift with an arrow pans. Resting the
  pointer on a node moves the view toward it, which a button turns off. A stored
  choice wins over the default. With reduced motion the force and 3D views are
  drawn at rest and no view change is animated. Nothing of the 3D view is
  computed before it first opens, no frame is drawn while it is not shown, and
  it uses no library and no network (T-DASH-3D-01).
- Removed from Work, because the three views replace them: the "Complete
  dependency graph" drawing and its task dependency list, and the "Task graph"
  and "Dependency ordering" views, with the code, styles, sources and
  translations only they used. The Views tab (formerly "Dependency graph")
  keeps the critical path, phases, gates and calendar Gantt with their Mermaid
  sources; the state board, Review's decision inbox and Audit's task records are
  unchanged. `praukron graph` writes the same files as before, `task-graph.mmd`
  and `timeline.mmd` included. The page is about 3 % smaller (T-DASH-PRUNE-01).
- Agent authority: `praukron authority` lists every capability an agent can be
  given on the owner's authority, its state, who set it and when (`--json`; also
  on Review). Grants live in a new optional chronicle file, `AUTHORITY.md`, one
  `## AG-<nn>` record each: capability, scope (`project` or task, module and
  phase ids, always stated), delegate, granting `gh` login (named in `Owners:`),
  date, end (`Until: none` for no end), `Via: cli|dashboard`, and its
  revocation. `authority grant` and `authority revoke` run only for the owner in
  person, at an interactive terminal or from `praukron dashboard --serve`; the
  existing assumption policy is listed unchanged. Task packets carry
  `capabilities`, and the installer adds the template (T-AGENT-AUTHORITY-01).
- Delegated verification: under a grant of `verify`, the named agent records
  `praukron respond <task> VERIFY --delegate "<agent>"` for an `Authority: owner`
  task it did not build. The response keeps `By:` and adds `Delegate:`,
  `On authority of:` and `Grant:`, with `Via: delegate (cli)`. The task takes
  the new validation state `DELEGATE_VERIFIED`, which closes an owner task like
  `HUMAN_VERIFIED` but is shown and counted apart everywhere, and gives way to
  `HUMAN_VERIFIED` when the owner verifies in person. `validate` reports a
  delegated verification whose grant is missing, does not cover the task, was
  not in force on its date, or whose delegate built the task
  (T-VERIFY-DELEGATE-01).
- Fixed: capture never records as verified a change it cannot attribute. An
  automatic capture (a `DONE` write, or `scope capture` without `--head`) writes
  `Lifecycle: unresolved` with `Verification: unverified` when another claimed
  task overlaps a path; for every file and symbol changed by a commit that
  entered the range only through a merge's second or later parent, the evidence
  naming the merge commits; and for every one changed by a first-parent,
  non-merge commit the checkout's own HEAD reflog does not show as made here (a
  linked worktree reads its own), which catches others' work that arrives with
  no merge commit: a squash or rebase merge pulled by fast-forward,
  `git pull --rebase`, `git reset` to a remote tip, a checkout. That evidence
  names each commit by short id and how it arrived (`pull`, `fetch`, `merge`,
  `reset`, `checkout`, `rebase`, `clone` or `other`, never the action's
  arguments, which can hold a credential), or says the reflog could not show
  where it was made. Git's ancestry and reflog alone decide. The reply's
  `capture` carries `merges`, `mergesInvolved`, `notMadeHere`,
  `notMadeHereInvolved` and one `warning` sentence naming the two ways to
  settle; the write still succeeds. A named capture (`--base` and `--head`) does
  not read the reflog, is otherwise unchanged, and now replaces the task's
  unresolved records for what it records (`settled`, `stillUnresolved`)
  (T-SCOPE-ATTRIB-01, T-SCOPE-REFLOG-01).
- `refs`, `why`, `engine map`, `engine impact` and the task packet mark each
  unresolved observed reference `"attribution": "unresolved"` (text:
  `UNRESOLVED ATTRIBUTION`) and count them; a task reached only through such
  references is marked. `ref set` settling an unresolved reference needs
  evidence and appends a successor that replaces it, so the unresolved record
  stays as history; it refuses to set one `verified` in place. `validate` warns
  once per task (`unattributed-verified-references`) about references an
  earlier version recorded verified although their attribution was unresolved.
  Limit: a patch of others applied and committed here by hand (`git merge
  --squash` then `git commit`, `git cherry-pick`, `git am`, `git commit
  --amend` of a commit made elsewhere) counts as made here; settle it with a
  named capture or `ref set` (T-SCOPE-ATTRIB-01, T-SCOPE-REFLOG-01).
- Added `praukron why <path|path#symbol|directory>`, which answers why a piece of
  code is as it is from the chronicle alone: the tasks whose current references
  reach it, oldest first, how each reference was recorded, the decisions that
  reach it through `Governed by:` or `Affects:` with their standing (a
  superseded decision names what replaced it; one not accepted is marked), its
  acceptance criteria and inherited invariants, each with its record. Archived
  tasks are included, and a symbol no reference names is answered with the
  history of the nearest enclosing symbol, file or directory that has one.
  `--json` gives the same answer as data; nothing is written (T-GRAPH-WHY-01).
- An optional code graph. `native/graph/` is a small C interface over
  crowbett/codegraph (pinned by commit) with third-party notices and a CycloneDX
  bill of materials; a `Graph library` workflow builds and tests it on macOS
  ARM64 and x86_64 and Linux x86_64 and ARM64. `praukron engine status`,
  `engine index` and `engine export` load it in process with `ctypes`, check its
  interface version, index the repository into `.praukron/engine/graph.db`
  (derived, ignored by Git, never authority) and export the whole graph as one
  JSON document. Praukron looks for the library at `PRAUKRON_GRAPH_LIB`, then at
  `.praukron/lib/<platform>/`; the installer does not deliver it yet. Without
  one the `engine` commands say so and succeed, and every other command is
  unchanged and never loads it (T-GRAPH-BUILD-01, T-GRAPH-LOAD-01).
- Added `praukron engine map <task|path|path#symbol>`, which joins the graph's
  index to the task–code references: for a task, its files and symbols, the
  engine nodes they match, the resolved edges among them and to their direct
  neighbours, the edges left unresolved, and the references that match no node;
  for a file or symbol, the tasks that touched it and its neighbours. Every item
  names its source (`engine`, `engine-unresolved`, `reference:<Source>`), and an
  unresolved edge is shown as unknown, never as "no relation". The index is read
  with `sqlite3` alone, so no library is needed to read one; without an index
  the command answers from the references alone. The agent workflow now says to
  read the code behind an unresolved edge and record it with `ref add` and
  source `agent` (T-GRAPH-JOIN-01).
- Added `praukron engine impact <task> [--depth N] [--exact] [--json]`, which
  answers what a planned change runs into. From the task's references, planned
  and observed, it follows the graph backwards to the code that calls or
  depends on them (default depth 2) and lists the tasks whose references lie on
  that code with their decisions, frozen criteria and inherited invariants,
  grouped by decision with the shortest path to each. Every path carries the
  `exact`, `likely` or `name_only` mark of its edges, and `--exact` follows
  `exact` edges only. The task's own decisions are listed apart, a superseded
  decision is shown as superseded, and a reference with no node or an
  unresolved edge marks further reach as unknown. It is what the change must be
  checked against, not a verdict; nothing is written. The installed guidance
  tells an agent to ask for the impact before changing existing code
  (T-GRAPH-IMPACT-01).
- Documentation: README's "How the code relates to itself", the guide and SPEC
  §2.10 describe the code graph, its five layers and their fallback order, how
  to get the library from the `Graph library` workflow, what its figures mean
  and its limits, including that a resolved edge can be wrong. README, the guide
  and the dashboard document describe the rebuilt page, agent authority,
  delegated verification, capture attribution and `engine impact` as they are;
  a view of the code or of architecture layers is stated as not built. The
  dashboard images are new, made offline by `scripts/screenshots.py` from the
  synthetic chronicle of an invented project, and a test holds the documents to
  their links, the removed parts and the command count (T-DOCS-GRAPH-01,
  T-DOCS-SYNC-02).

## 4.0.0 — 2026-11-26

This release links every task to the files and symbols it touched, and records
them by itself when the task is closed: a task claimed and closed through the
structured writes ends up with its changed files and Python symbols in
`.praukron/chronicle/CODE.md` with no extra step. Version 3 is skipped. A
version 3 was released once and withdrawn, and the archive still holds its
record, so no 3.x identifier is used and this release follows 2.3.1 as 4.0.0.

- Task–code references (SPEC §2.9) are typed links from a task to files and
  symbols, kept as records in `.praukron/chronicle/CODE.md`. They are read,
  validated and compiled into `project.json` as `references` and `artifacts`.
  Each task's existing `Files:` and `Symbols:` anchors are also listed as planned
  references with manual provenance and `legacy: true`; anchors are never
  rewritten and every existing field compiles unchanged. A chronicle without
  `CODE.md` stays valid, and `install.sh` installs the empty `CODE.md` template
  when it is absent, never replacing one (T-CIL-MAP-01).
- A task's observed files are captured from Git by themselves (ADR-092). In a Git
  repository a structured write that claims a task (`task update` to `WIP`, alone
  or in `batch apply`) records the current commit as `- Claimed at: <sha>`; a task
  claimed again keeps its first. The write that sets the task `DONE` records, in
  the same all-or-nothing write, every file changed since that commit, the
  working tree and untracked files included, as observed references
  (`Source: git_diff`, `Base`, `Head`, `Verification: verified`,
  `Authorization: not_applicable`): added `creates`, modified `modifies`, deleted
  `deletes` with `Lifecycle: deleted`, renamed `modifies` with `Was`. Files Git
  ignores and `.praukron/` are not recorded, a file already recorded is not
  recorded again, and a change another claimed task may have made is recorded
  `Lifecycle: unresolved` with `unresolved attribution` in its evidence. Capture
  never blocks: without Git, outside a repository, without a claim commit or
  when Git fails, the write is unchanged and its reply's `capture` member says
  why capture was skipped; otherwise `capture` gives how many files and symbols
  were recorded (T-CIL-SCOPE-01).
- Changed Python symbols are captured with their files. Each changed Python file
  is parsed with the standard library's `ast`, the old text at `Base` and the new
  text at `Head` or in the working tree, never run, and every function, async
  function, class and method whose range holds a changed line is recorded as an
  observed reference (`Source: static_analysis`, `Kind`, qualified `Symbol`,
  `Lines` as a hint): `creates`, `modifies`, or `deletes` with
  `Lifecycle: deleted` and `Revision: <Base>`. Another language, a file that does
  not parse, a file over 512 KiB, a file past the capture's 4 MiB source budget
  or its cap of 200 symbol records, or a capture with more than 200 changed
  Python files keeps its file reference, whose evidence says its symbols are
  unresolved, and the reply lists it in `capture.symbolsUnresolved`; no symbol is
  recorded without a real name (T-CIL-SCOPE-02).
- Capture leaves out untracked cache files a repository forgot to ignore. Besides
  Git's own ignore rules, a short built-in list applies to untracked files only:
  a file under a directory named `__pycache__`, `.pytest_cache`, `.mypy_cache`,
  `.ruff_cache`, `.tox` or `node_modules` at any depth, and a file named
  `.DS_Store` or `Thumbs.db` or ending in `.pyc` or `.pyo`. The reply's `capture`
  gives the number left out as `untrackedLeftOut`, omitted when none were. A
  tracked file is always recorded whatever its path, and `build`, `dist`,
  `target` and `vendor` are not on the list (T-CIL-SCOPE-05).
- `praukron scope capture <task> --base <rev> [--head <rev>]` makes the same
  capture between named revisions. With both revisions named, the caller vouches
  for the range, so the changes are attributed to the task even when other tasks
  were claimed over it; each record's evidence says `range named by the caller`
  and the reply's `capture` has `rangeNamed: true`. A coordinator whose builders
  work in other worktrees, and so claims their tasks at one commit, captures each
  merged task this way. The capture a `DONE` write makes, and `scope capture`
  without `--head`, keep the overlap rule (T-CIL-SCOPE-06).
- References are written and corrected through structured commands, never by
  hand. `praukron ref add` appends one reference to `CODE.md`, creating the file
  from its template header when absent, and assigns its `CR-<task>-<nn>`
  identifier. `praukron ref set` changes a reference's verification, lifecycle or
  evidence in place under `expectRevision`, or appends a record that withdraws or
  replaces it while the earlier record stays byte for byte. Both are also
  `batch apply` operations, and every record carries `Source` and
  `Recorded: <date> · <who>` (an in-place `set` adds `Updated: <date> · <who>`).
  A planned `creates`, `modifies` or `deletes` is written `proposed` unless
  `authorizedBy` names an owner response or an accepted ADR. `praukron ref
  history <CR-id>` prints a reference and every record it replaces, oldest first
  (T-CIL-MAP-02).
- `praukron refs <target>` looks up code from a task and tasks from code. For a
  task it lists every file and symbol reference with relation, scope,
  verification, authorization, revision, evidence and its `file#anchor`; for a
  path or `path#Qualified.symbol` it names every task that holds a current
  reference to it, with their governing ADRs, acceptance criteria and
  assumptions. A reference is current while no record replaces it and it is not
  withdrawn; `refs` lists every record and marks a superseded one
  `replaced by CR-…`. `--json` prints JSON, and a path outside the repository is
  refused. `context <task>` and `retrieve <task>` now carry a `references` field:
  counts by scope, the first twelve current references, and the command that
  returns the rest. No existing packet field changes, and no graph provider is
  consulted (T-CIL-MAP-02, T-CIL-MAP-03).
- The dashboard shows task–code references. The task registry has Files and
  Symbols columns counting each task's current references, and its search also
  finds tasks by an exact or partial path or a symbol name. Each task record in
  Audit, and the task dialog that shows it, has a Code References section:
  planned and observed files and symbols with relation, authorization,
  verification, revision, provenance and up to three other tasks that reference
  the same artifact; unresolved, stale, replaced and withdrawn references are
  marked, not hidden. A new Code artifacts group in Audit gives each file or
  symbol its current path, earlier paths (`Was`), referencing tasks and their
  decisions. Every label is in English and Vietnamese, and the page reads
  without JavaScript (T-CIL-MAP-04).
- The installed guidance tells an agent how a task gets its files and symbols.
  The `AGENTS.md` block, the `praukron-work` and `praukron-checkpoint`
  workflows, the skill and the chronicle README say that a claimed task's
  changed files and Python symbols are recorded by the write that sets it
  `DONE`, to read that reply's `capture` and report a skip, and to record with
  `praukron ref add` only what the tool cannot know: planned scope when a task is
  created or claimed, the symbols of files `capture.symbolsUnresolved` lists, and
  files a task reads, verifies or documents without changing them
  (T-CIL-MAP-05).
- The README, `docs/GUIDE.md` and `docs/SPEC.md` §2.9 describe task–code
  references and their capture: the claim, the close and its `capture` reply,
  `praukron refs` in both directions, the packet's `references` field,
  correcting references with `ref set` and `ref history`, planned against
  observed scope, the dashboard views, `scope capture`, and the limits (symbols
  for Python only, unresolved attribution when two tasks are open over the same
  commits, capture needing Git, no graph provider needed). The command, file and
  task-field tables list `refs`, `ref add`, `ref set`, `ref history`,
  `scope capture`, `CODE.md` and `Claimed at` (T-DOCS-CIL-01).

## 2.3.1 — 2026-11-10

- The task dialog and the Audit task record show a schedule as labelled Start, End and Estimate values (Bắt đầu, Kết thúc, Ước tính in Vietnamese) instead of raw JSON. Fields a task does not record are hidden, and a task with no schedule still reads Unscheduled (T-DASH-SCHED-01).
- The dashboard's one-tick Verify/Confirm controls no longer sit inside a review item's summary, a refused approval returns keyboard focus to the control that started it, a recorded approval is shown and announced once in a page-level status region, whichever workspace it started from, and each tick sits inside its card's divider.
- Structured writes (journal append, task add/update, criterion set, batch apply, respond) now work when
  `.praukron/chronicle` is a directory symlink or Windows junction to a folder outside the repository,
  instead of failing with `write-failed` (T-WRITE-LINK-01).
- `archive apply` in backup mode, `contract add` and `acr add` now work when `.praukron/chronicle` is a directory
  symlink or Windows junction to a folder outside the repository, naming each backed-up file relative to the
  chronicle (T-WRITE-LINK-02).

## 2.3.0 — 2026-10-28

- Writes stay fast on large chronicles. Structured writes, `respond`, `archive`
  and `compile` refresh what agents read (`INDEX.md`, `project.json`, the
  Markdown and Mermaid views) and no longer re-render the dashboard; an
  existing page gets a visible "out of date" notice instead, in its language
  (ADR-086). `praukron dashboard` renders it, and `--serve` renders it per
  request as before. Quadratic scans in journal-order checking, section
  location and orphan-contract validation are now linear, and task lookup is
  indexed. On a synthetic 100k-line chronicle one write takes 2.2 s instead of
  21 s, and `compile` 1.0 s instead of 4.8 s.
- `status` folds more than three COMPLETE phases into one line, so its output no
  longer grows with the project's history.
- Add `tests/bench_scale.py` and a scale section in `docs/benchmarks.md`:
  deterministic synthetic chronicles of 10k, 40k and 100k lines show that what
  an agent reads (`INDEX.md`, `context`, `retrieve`, one write) stays flat as
  the chronicle grows.

## 2.2.5 — 2026-10-22

- Bring the README and guide up to the shipped dashboard. All five README
  screenshots are regenerated from a synthetic chronicle: Home with its Verify
  tick, the Work state board, a task dialog with passing, failing and unrun
  criteria, Audit, and the native critical path. The README and guide now
  document `dashboard --serve`, `respond`, one-click Verify/Confirm and
  "Approve selected", and the dashboard language; stale tab names, the command
  total and the test count are corrected.

## 2.2.4 — 2026-10-19

- Add one-click Verify and Confirm ticks to eligible Review items and Home's next action, plus atomic "Approve selected" batches in the served dashboard. Static controls remain disabled; English and Vietnamese labels, keyboard controls and announced results are included.

## 2.2.3 — 2026-10-18

- Localize the complete offline dashboard in English or Vietnamese using the optional thesis `Language:` field, a `dashboard --lang` override, and a persistent viewer language selector. Preserve authored records and response actions; cover static pages, live review, accessible labels, counts and dates with catalogue and regression checks.
- Work now groups execution states into a compact board, with narrow empty
  columns, task metadata and a separate Completed disclosure. Root blockers and
  the next gate share a row; five keyboard-accessible inspection tabs replace the
  stacked accordions. Scope counts, search destinations, legacy links and task
  details are preserved, with horizontal board scrolling on phones and anchored
  sections when JavaScript is unavailable.
- Keep empty state columns short with single-line headings, preview three cards
  in busy states with a native "+M more" disclosure, and show current-phase and
  overall Completed counts together. Inspection panels have one accessible name.

## 2.2.2 — 2026-10-18

- Home now leads with the current phase and module completion, with accessible,
  deterministic inline charts for phases, modules and execution states. Review
  shows each item's purpose and action before a single disclosure, keeps group
  counts visible, and preserves the existing response pathway and no-JavaScript
  reading experience.
- Review distinguishes owner decisions from verification using recorded
  acceptance state, exposes downstream counts and recorded owner-action
  validation errors, and includes them in Home's action count. Execution status
  is one patterned stacked bar with a compact non-zero legend and full text table.
- Redesign dashboard Home around a phase timeline, a current-phase card with inline module progress, gate and active work, and a next-action column with compact execution, validation and operations figures. On phones the action follows the scrolling timeline. Detailed completion/status tables and milestones remain available in Work; both themes and no-JavaScript reading are preserved.
- Keep the current step visible on phones (wrap without JavaScript), clear the sticky navigation when opening a phase, distinguish other owner actions from assumptions, and retain deduplicated downstream totals in Work.
- Classify later-phase owner work as Upcoming in Work and Review even when its
  dependencies are met. Current-phase verified owner work remains Ready for
  agent reconciliation; scope changes never make future owner work actionable.
  Home, Work and Review name upcoming owner decisions that block current work,
  including their downstream impact, without making them actionable early.
- Draw the dashboard's critical path, phase flow, gates, dependency ordering and
  calendar Gantt natively, with each Mermaid source alongside its drawing.
  All six views work offline without JavaScript or third-party libraries, use
  light/dark tokens and explicit status labels, and scroll within their own boxes.

## 2.2.1 — 2026-10-18

- Add offline global dashboard search across tasks, decisions, assumptions, responses,
  criteria, phases, modules and journal entries, with keyboard navigation and source links.
- Reorganize the dashboard into Home, Work, Review and Audit. Aggregate graph-derived
  root blockers and distinct downstream impact, separate future owner obligations
  from current decisions, and retain evidence, response controls and offline views.
- Keep recovered retries out of active failures; show source-linked recorded dates,
  rank recorded permission/HIGH sensitivity, and preserve no-JavaScript navigation.
- The dashboard no longer fetches Mermaid from a CDN and loads no external resource. The
  dependency graph is drawn natively; the critical path, phases, gates, ordering and Gantt
  views are shown as their Mermaid source (ADR-084).
- AGENTS.md payload examples now show closing a task with evidence (`task update` sets
  `DONE` and `evidence`) and a whole lifecycle in one `batch apply`: claim, pass the criteria,
  close, and append a journal entry. A revision read once serves every operation on that
  record in the batch, even after an earlier operation changed it (T-WRITE-GUIDE-02).

## 2.2.0 — 2026-10-16

- Fixed: upgrades now show validation failures even when no compiled views exist.
  Owner-held tasks marked `HUMAN_VERIFIED` before `VERIFY` existed are each named
  with the interactive owner command that resolves the missing verification.
  Historical records and owner identity requirements are preserved.
- Refuse a batch that clears a task's failing criterion and marks the task DONE
  in the same transaction, naming the failing criteria and leaving all files unchanged.
- Clarify failed-criterion context, closure refusals and write guidance: leave the task
  open until actual corrective work and supporting evidence exist; a request to mark
  DONE does not justify relabelling FAIL as PASS or splitting a refused batch.
  Legitimate standalone corrections and later closure remain supported.

## 2.1.0 — 2026-10-16

### Upgrading to 2.1

2.1 cuts the turns an agent needs to write the chronicle. In isolated agent sessions on one machine, a set of
five common writes cost 1.5–1.9× fewer input tokens than on 1.3.0, across four models; see
[docs/write-tokens-2026-10-16.md](docs/write-tokens-2026-10-16.md). Most of it is additive. These changes can
affect an existing 2.0 chronicle:

- **Owner verification is enforced.** `HUMAN_VERIFIED` on an `Authority: owner` task now needs a `VERIFY`
  response from a login named in an ACCEPTED ADR's `Owners:` field (`verification-without-owner`). A malformed
  `Owners:` field is `invalid-owners`, and an unknown response action is `invalid-response-action`. Owner-held
  work with no ADR naming owners is the warning `owners-missing`. Add `Owners: <your gh login>` to the ADR that
  governs ownership, then verify each owner-held task with `praukron respond <task> VERIFY` or from
  `praukron dashboard --serve`. See Known issues for tasks verified before 2.1.
- **`COORDINATION.md` is validated when present.** Its errors are `duplicate-coordination-record`,
  `brief-without-conventions`, `invalid-brief-status`, `invalid-convention-status`, `invalid-convention-role`,
  `unknown-brief-task`, `unknown-brief-convention`, `retired-brief-convention` and `multiple-active-briefs`. A
  chronicle without the file is unchanged.
- **Frozen criteria are fingerprinted.** A task that becomes `WIP` through `task update` gains a `Frozen:` field.
  From then on, a hand change to that task's criterion text or class, or an added or removed criterion, is
  `frozen-criterion-changed`, `-added` or `-removed`, and a malformed field is `invalid-frozen`. Tasks without the
  field are not checked, so existing chronicles upgrade without these errors. Change a frozen criterion with
  `acr add`, then let the owner decide.

Run `praukron validate` after upgrading and fix what it names. To install 2.1, run the install command again so
agents get the new `AGENTS.md` block, with the payload examples and the `acr add` and `batch apply` commands.

### Known issues

- **Owner-held tasks verified before `VERIFY` existed fail `validate`** (T-UPGRADE-VERIFY-01). A 2.0 chronicle
  with an `Authority: owner` task already set `HUMAN_VERIFIED` and no `VERIFY` response reports
  `verification-without-owner` after the upgrade, so `compile` and every write command refuse to run. Until a fix
  ships, the owner records a `VERIFY` for each named task (after adding `Owners:` as above), or stays on 2.0.0.
- **A batch can pass a failing criterion and close its task** (T-WRITE-FLIP-01). `criterion set` may turn `FAIL`
  into `PASS`, and `batch apply` can then set the task `DONE` in the same call. One of four models did so when
  asked to close a task with a failing criterion. Review a `FAIL` → `PASS` change before accepting the work. A
  fix will refuse that combination.

### Changes

- Owner identity (ADR-060, ADR-066): `praukron respond` and the served
  dashboard record `By:` as the active `gh` login and refuse typed `--by`.
  `VERIFY` records an owner's interactive verification of an `Authority: owner`
  task; `HUMAN_VERIFIED` requires a VERIFY from a login named in an ADR's
  `Owners:` field.
- Added: coordination conventions and task briefs live in the chronicle (ADR-075). An optional
  `COORDINATION.md` holds `## CV-<id>` conventions and one `## BR-<id>` brief per task; `context <task>`
  carries the task's `brief` and the conventions it rests on (filtered by `--role`, which now also takes
  `coordinator`), `retrieve <task>` adds them as labelled `BRIEF` and `CONVENTION` items after the task's ADRs,
  and `retrieve CV-…`/`BR-…` returns one. `validate` reports dangling, duplicate and malformed records, a brief
  without its required `Conventions` field, and text that looks like a credential. `archive` never moves the file and keeps a task with an `ACTIVE`
  brief. The installer ships the template and never overwrites an existing file; a chronicle without it is
  unchanged.
- Journal references understand range shorthand. `T-P0-01..05`, `T-P0-01..T-P0-05` and `ADR-003..005` name each
  id they span; `unknown-journal-reference` names only the members that do not exist, and a range that cannot be
  read (different stems or tail widths, backwards, non-numeric, or more than 100 ids) is one warning naming it.
  Archive journal eligibility reads the same expansion, so an entry moves only when every member is archived.
- **Writes take fewer turns.** `AGENTS.md` now gives a one-line minimal payload for each write command,
  tested against a synthetic chronicle. It says the commands validate and refresh every view themselves, so
  `validate` and `compile && graph && dashboard` follow only a direct edit, and that a write naming its record
  may go straight to `context <task>`. A payload refused for its shape carries `example`, a minimal accepted
  payload built from the command's schema. A field beside the object it belongs in, such as `status` beside
  `set`, is refused as `misplaced-field` and shown in its place. `--schema` gains the `examples` annotation.
  Writes no longer leave `__pycache__` under `.praukron/runtime`, and a committed write removes its recovery
  record and only the recovery directory and ignore file it created (T-WRITE-GUIDE-01, T-WRITE-REFUSAL-01).
- **`acr add` records an Acceptance Change Request** (ADR-076). For a criterion of a `WIP` or `DONE` task's
  own contract, it appends a `### ACR-<n>` record to the `## Acceptance Change Requests` log of `ACCEPTANCE.md`,
  with the template's seven fields and `Decision: PENDING`. The tool assigns the id. The criterion never changes, and
  the owner still decides the request. A `TODO` task, an inherited invariant, an unknown task or criterion, and a
  second undecided request for the same criterion are refused (T-WRITE-ACR-01).
- `batch apply` runs several structured writes in one call: each entry is a write command's payload plus `op`, applied
  in order under one lock with one validation and one refresh, all or nothing. A record's revision read before the batch
  serves every operation on it, so recording several criteria needs no revision round trip per criterion (T-WRITE-BATCH-01).
- Task context, explain and retrieve carry write revisions; task packets report whether DONE is allowed and why.
- **`validate` detects a frozen criterion changed by hand** (ADR-078). `task update` records a `Frozen:`
  fingerprint of each criterion's id, class and text when a task becomes `WIP`. `validate`, `compile`, the
  write commands and `context` report a `WIP` or `DONE` task whose criterion text or class changed, or whose
  criteria were added or removed, naming the task and criterion; state and evidence are not covered. Accepted
  Acceptance Change Requests are replayed, so an accepted change applied in place passes. Tasks without a
  fingerprint are not checked, so existing chronicles upgrade without errors (T-WRITE-FREEZE-01).
- Changelog fragments: a pull request now records its change in `changelog.d/<task id>.md` instead of editing
  `CHANGELOG.md`, so pull requests stop conflicting. `scripts/changelog.py assemble <version> <date>` merges the
  fragments into the release section at release time. A repository tool; it is not installed.

## 2.0.0 — 2026-10-16

### Upgrading to 2.0

2.0 is the largest Praukron release so far. It adds structured writes for agents and a full archive lifecycle,
and it redesigns the dashboard. Most of it is additive, but these changes can affect an existing 1.x chronicle
or script:

- **`validate` reports new errors.** `invalid-journal-heading`, `invalid-archive-input` and
  `invalid-archive-file` are errors. New warnings cover the journal order file, duplicate journal headings
  across files, unresolved journal references, records in the wrong phase archive, and paths under `archive/`
  that `restore` would refuse. A chronicle that validated under 1.3 can fail now. Run `praukron validate`
  after upgrading and fix what it names.
- **`archive` moves more.** `archive <phase>` and the new `archive plan` / `archive apply --plan <digest>`
  cover more than a COMPLETE phase's tasks and contracts:
  - `P-NONE` tasks;
  - closed assumptions, debt and trace events;
  - journal entries whose named records are all archived.

  The first journal move creates `archive/JOURNAL.order.json`. Commit it with the archive and never edit it by
  hand.
- **Git-tracked chronicles must be clean to archive.** In Git mode, `archive apply` and `restore` refuse a
  dirty or partly untracked chronicle. Commit or stash first. Chronicles outside Git, or ones where Git would
  convert newlines, get byte-exact backups instead.
- **stdin is strict UTF-8.** `respond` and every `--input -` command read stdin as UTF-8 bytes, with an
  optional BOM, whatever the console code page is. Input that is not valid UTF-8 is refused instead of being
  decoded with the locale.
- **Dashboard links changed.** The location hash is `#tab?dim=v1,v2`. Old `#tab` links still open the tab. The
  Overview opens on the attention band.

Agents should use the five structured write commands instead of editing `TASKS.md`, `ACCEPTANCE.md` or
`JOURNAL.md`: `journal append`, `criterion set`, `task add`, `contract add` and `task update`. To install 2.0,
run the install command again. It updates the `AGENTS.md` block and the workflows; anything you edited is
staged under `.praukron/upgrade/` for you to merge, so agents learn the new commands.

### Changes

- Fixed: the dashboard sorted events and chose an operation's latest event lexically (`Extra 9` after
  `Extra 11`); every view now uses one event order (`model.event_order`), checked across context, retrieve,
  analytics and the dashboard before archive, after archive and after restore. `validate` now warns
  (`unsupported-archive-path`) about any path in `archive/<phase>/` that `restore` would refuse.
- Fixed: `respond` and every `--input -` write command now read stdin as strict UTF-8 bytes (optional BOM)
  instead of the console code page, so non-ASCII text no longer fails with UnicodeEncodeError on Windows;
  invalid UTF-8 is refused with a clear error.

- `task update` (ADR-074, amending ADR-068) sets a task's validation level (`set.validation`: `UNTESTED`, `SYNTHETIC` or `AI_REVIEWED`;
  `HUMAN_VERIFIED` is refused) and links it to further governing ADRs (`addGovernedBy`: existing ids are
  appended once in order, ids already listed are skipped and reported, unknown ids are refused, and entries
  are never removed or reordered).
- Validate permanent archive invariants: archive paths and records, task phase placement, journal headings,
  and journal-named references now validate across working and archived files; archive apply and restore both
  report a committed authoritative move when any projection refresh step fails.

- Fixed: `context`'s `events.recent` (and every view that takes the last N events) depended on which file held
  an event, so archiving or restoring a phase could change it. Events are now ordered at load by their own
  time, then the number in their id, then the id; an event without a time sorts first.
- Document the archive lifecycle in the owner guide, specification (§2.7), README, `AGENTS.md`, the product
  thesis and the chronicle README template: `archive plan`, `apply --plan` and `restore`; eligibility per record
  type on the phase axis; destinations; what is never archived and why; and the exact Git (unstaged, staged,
  committed) and no-Git (byte-exact backup) recovery procedures. The permanent archive invariants (with their findings and severities) and the
  refresh contract of T-ARCH-VERIFY-01 are documented from the merged code.
- Add archive parity tests on a synthetic large chronicle (every record type, many phases, `P-NONE`, Vietnamese
  text, LF and CRLF) comparing records, derived facts, `context` and `retrieve` before and after archive and
  restore, an `install.sh` runtime-module check, and `tests/bench_archive.py`, whose Git and no-Git results on a
  real chronicle copy are added to the benchmarks page.
- Add Git-aware archive recovery with a clean-chronicle guard and exact undo commands,
  persistent byte-exact backups outside Git, and `archive restore <phase>` after later edits;
  apply and restore share durable rollback across all record files. Detect partial ignores and nested
  repositories, keep backups private, and print POSIX sh and PowerShell recovery procedures; restore
  validates the proposed restored snapshot before writing and follows the working file's line endings.
  Use exact backups when Git newline or smudge conversion could change recovery bytes.

- Archive eligible P-NONE tasks and closed, reconciled assumptions, technical debt and trace events;
  load and retrieve those lifecycle records from phase archives while preserving their provenance.

- Dashboard review fixes: every figure that counts tasks (progress cards, phase progress, module
  counts, the Governance validation table, operations counts, the attention band and group counts)
  now follows the cross-filters; the live Needs you count uses the submit rule, so Feedback without
  words is not answered and an owner item with no form no longer holds it above zero; filtered-out
  chart marks keep their colour as an outline at 3:1 instead of fading; long chart labels no longer
  scroll the page sideways on phones; the submit bar stays pinned on phones; removing the last filter
  keeps focus visible; and in-page links keep the filters in the address. A contract shared by
  several tasks counts once while any of them passes the filters; Clear all, Escape and Show all
  keep focus visible; shares round half up in both the compiler and the page.
- Archive journal entries with the records they name: a dated `JOURNAL.md` entry moves, as an exact byte
  span placed by entry date, to the latest phase's archive when it names at least one archivable record and
  all are archived or moving; entries naming nothing, only ADRs, an open or unknown record, or a duplicate
  heading stay and are reported; a read-back check covers journal sections; `retrieve` resolves
  `JOURNAL.md#<heading>` pointers into archives.
- Preserve same-date journal order across phase archive and restore operations with shared
  `archive/JOURNAL.order.json` heading metadata, written with each move and covered by plan digests,
  backups and durable recovery; preserve journal sections verbatim and retain the exact-span parity check.
- Validate journal ordering metadata and duplicate headings (ADR-072); hold only journal entries
  with unknowable cross-file ties when metadata is missing or incomplete, preserve record moves,
  and reconcile owner reorders from the journals. Document metadata recovery and date-first placement.
- Keep unrelated journal and record moves working with undecodable ordering metadata; hold missing
  archive history, retain stale names on held dates, and validate only journal inputs, reusing loaded
  project diagnostics.
- Preserve new or renamed working journal headings' same-date neighbour order on split dates;
  follow saved ties only when no known working neighbour constrains placement, so archive and restore
  agree with read-back even for retained entries and unrelated-date moves.
- Redesign the dashboard to put attention first: a "Needs attention" band (blocked tasks, failing
  work, owner input, review gaps, debt at its trigger, unresolved operational failures) above progress;
  cross-filtering Status, Domain, Validation, Phase and Module charts that narrow every chart, table,
  obstacle list and the Needs you panel, with removable filter chips, Clear all, and the filters kept in
  the URL hash; a served Needs you panel marked live, with a submit bar that stays in reach and a count
  that falls as cards are answered; a System / Light / Dark control; WCAG AA contrast tokens for both
  themes, checked by a test; and reduced-motion support. The page stays one deterministic,
  self-contained, read-only file.
- Add `archive plan <phase>` with per-record move/stay reasons and a SHA-256 plan digest,
  and `archive apply <phase> --plan <digest>` with stale-plan refusal under the shared lock;
  preserve legacy archive/dry-run, shared-contract eligibility and durable recovery. Plans,
  writes and recovery originals share one captured byte inventory; split destinations,
  full-heading section locators and directory recovery support later lifecycle rules.
  Preserve native filesystem case aliases in captured lookups, and record exact replacement
  staging paths so recovery also handles a kill after the temporary file is flushed.
  Resolve the project and captured authority roots consistently for symlinked temp paths.

- Document the structured writes: a "Structured writes" section in the specification (pipeline,
  field permissions, freeze and owner rules, revisions, results, exit codes and retry semantics),
  copy-paste examples in the guide, a README command row for each, and the commands in the `AGENTS.md`
  block, `praukron-work` and `praukron-checkpoint`. Agents are told to use them instead of editing
  `TASKS.md`, `ACCEPTANCE.md` or `JOURNAL.md`.
- The five write commands' `--help` and `--schema` descriptions state WHEN, WHEN NOT, RETURNS and EXAMPLE,
  and every refusal names the rule and the next valid step. The `task update` evidence description no longer calls line breaks
  wrap points.
- Add `tests/bench_writes.py` and `docs/benchmarks.md`: bytes and estimated tokens to add a task, record a
  criterion result, update a task and append a journal entry, by full read, targeted read and command,
  before and after archiving.
- Correct the specification: the resume read order starts with `INDEX.md`; `retrieve --budget` bounds
  selected record bodies, not the whole output; `INDEX.md`'s token budget warns and does not cap.
- Bring the product thesis up to date: the tool's small governed write set, one owner role, what
  `HUMAN_VERIFIED` enforces, the full records table, the index, `retrieve` and served dashboard, bounded
  cost, domains and the owner loop, CodeGraph and the local server, and the private chronicle (ADR-042).
- Contract creation refuses IDs named by other tasks; contract attachment requires the task revision.
  An unfrozen target may resolve its own already-named missing contract without rewriting the task.
  Accept criteria without prescribed wording and empty AC sentinels; align task field order and payload schemas.
- Add `praukron task add` and `contract add` with strict payloads, frozen-contract checks,
  and recoverable transactions for task and contract creation.
- Add `praukron criterion set` for revision-guarded criterion results and one-line evidence.
- Structured transactions normalize symlinked project paths before target lookup and recovery.
- Add `praukron task update` to change a task's status, owner, claim or evidence under a revision check,
  refusing DONE without passing criteria and evidence, owner-held DONE, archived tasks and stale revisions.
- Structured writes now preserve committed results on lock-release failure, resolve full journal headings exactly,
  keep revisions stable across appends, and accept UTF-8 BOM payloads.
- Add `praukron journal append` with strict JSON payloads, dry runs, and shared recoverable write transactions.
- Locks no longer reclaim live writers or release another writer's lock.
- Archiving now moves a shared contract once every working task that uses it has moved.
- Journal pointers rendered in the index resolve to their complete headings.
- Interrupted archives are rolled back from a durable recovery record before later writes.
- Agents are told to read only the target section (or the file's end) when editing a large chronicle file directly.

## 1.3.0 — 2026-10-13

- Windows: the command prints as UTF-8. Piped, as agents run it, stdout
  defaulted to cp1252 and `retrieve` crashed with `UnicodeEncodeError` on
  the first record that held text such as Vietnamese.
- `retrieve` keeps to a token budget (`--budget`, default 4000, 0 for none).
  Records load most relevant first; those past the budget are listed as
  pointers with the command that fetches each, instead of growing the pack
  without bound on a long chronicle.
- `praukron archive <phase>` (ADR-067), run only when the owner asks, moves a
  COMPLETE phase's DONE tasks and their contracts, verbatim, from `TASKS.md`
  and `ACCEPTANCE.md` into `chronicle/archive/<phase>/`. Archived records stay
  authority and every command reads them as before; only `source` changes,
  and old `TASKS.md#…` pointers still resolve. A task stays while an open
  assumption, unresolved debt or failure, or awaiting response points at it;
  a contract stays while it holds an invariant. The move is refused on any
  validation error and undone byte for byte unless the records read back
  identical. On Qopilot, archiving P0–P8 takes `TASKS.md` from 48 KB to 17 KB
  and `ACCEPTANCE.md` from 167 KB to 57 KB.
- Windows installer: run as `sh E:\path\install.sh`, it now recognises the
  checkout instead of silently downloading the latest release. Upgrading a
  Prokron installation without the symlink privilege makes the `.prokron`
  alias a junction; before, `ln -s` copied the directory, leaving two
  chronicles and refusing the next install.
- The test suite passes on Windows: symlink-only cases skip where links
  cannot exist, and the fakes and checksums no longer assume POSIX.

## 1.2.2 — 2026-10-12

- Windows: `praukron` now runs from PowerShell and cmd, not only Git Bash.
  The installer puts a `praukron.cmd` beside the project entry and, on
  Windows, beside the `praukron` launcher; both find the nearest project as
  the POSIX launcher does. Before, PowerShell opened the shell script as a
  text file.
- The project entry `.praukron/praukron` picks a working Python 3.9 or newer
  itself instead of trusting `python3`, which on Windows is often a Microsoft
  Store placeholder. It says so plainly when there is none.

## 1.2.1 — 2026-10-11

- Windows: every chronicle file is read and written as UTF-8. The locale
  default (cp1252) broke `compile`, `respond` and the dashboard as soon as a
  record held text such as Vietnamese, and failed the test suite on setup.
  A test now refuses any runtime text read or write that names no encoding.

## 1.2.0 — 2026-10-09

- Dashboard: a "Needs you" side panel on the right, visible on every tab,
  holds everything waiting on the owner at once: open assumptions
  (permission first) and every obstacle only the owner can clear, with
  Guide. Under `--serve` all forms and the one submit bar live there
  (ADR-065).

## 1.1.0 — 2026-10-04

- Rename the project, repository, commands, package and owned directory to
  Praukron / `praukron` / `.praukron/`.
- Preserve DOI identifiers and Git history. Upgrade existing Prokron
  installations without rewriting their chronicle; keep compatibility aliases
  for old launchers and preserve edited guidance.

- Record provisional assumptions and owner responses explicitly; expose owner-held
  blockers and an Assumptions review queue in the dashboard.
- Add `praukron respond` and `praukron dashboard --serve` for validated,
  append-only owner guidance. GitHub-account-based owner verification remains
  planned and is not claimed by this release.
- Reduce task/context packets and make progress metrics state what they measure.

### Upgrading from Prokron 1.0.0

Run the published Praukron installer. It moves `.prokron/` to `.praukron/`
without rewriting project records, keeps an alias for old launchers, and stages
edited guidance for review. Use `praukron` for current commands. Existing
release tags and DOI identifiers remain intact.

## 1.0.0 — 2026-09-24

Praukron 1.0 freezes its core scope (ADR-051): Praukron knows the project; it
does not run the project. A fresh agent can enter a repository, find
legitimate work, get the minimum authoritative context, see unresolved state
and other actors' claims, and avoid conflicting work without reading the
repository wholesale.

### Upgrading from 0.8

- Run the installer as usual. It adds `THESIS.md` and `MODULES.md` to the
  chronicle and never rewrites existing records.
- Existing tasks that name `Phase:` keep compiling. `validate` warns
  `legacy-task-phase` for each one, and `missing-thesis` until `THESIS.md` has a
  `Statement:` (ADR-036).
- To convert: author the thesis, author modules in `MODULES.md` (each with one
  `Phase:` or `P-NONE`), then replace each task's `Phase:` line with the
  `Module:` it belongs to. Once any module exists, a missing thesis, an unknown
  module, or a task naming both `Module:` and `Phase:` is an error.

### Added

- The project hierarchy thesis → phase → module → task (ADR-035). `THESIS.md`
  holds the product thesis; `MODULES.md` authors modules, each in one phase or
  `P-NONE`; a task names one `Module:` and takes its phase from it. The lineage
  appears in `project.json`, `STATE.md`, `TASK_GRAPH.md`, `explain`, `context`,
  and a new Product hierarchy section on the dashboard Overview.
- Init, work, decide, checkpoint, and resume follow the hierarchy, and the
  chronicle README, templates, AGENTS.md, the skill, and the public documents
  describe it.

- `praukron context` without a task prints an orientation packet projected from
  the compiled report: phase, execution in flight, ready and blocked work, the
  critical path, the main blocker, the next gate, and where authority lives
  (ADR-050).
- `praukron context <task>` adds `authority` (the exact `file#anchor` records to
  read), `problems` (dependencies, decisions, phases, and contracts that do not
  resolve), and each dependency's status.
- `praukron context <task>` exposes `task.claim` (`active`, `holder`, `claimed`),
  read from the existing `WIP`, `Owner:`, and `Claimed:` fields, so an agent
  can see that another actor holds a task (ADR-051).

### Scope

- Core scope is frozen (ADR-051): Praukron knows the project; it does not run
  the project. Later changes come from failures demonstrated while dogfooding
  real repositories.

### Changed

- AGENTS.md makes `praukron context <task>` the step after `INDEX.md`, says that
  compiled output and packets are derived maps whose disagreement with a record
  is reported rather than reconciled, and forbids starting a task merely
  because unrelated work is visible. The CLAUDE.md block is now a thin adapter
  that defers to AGENTS.md.

## 0.8.0 — 2026-09-24

### Added

- **`TECH_DEBT.md`**: known technical debt with lifecycle (`OPEN`,
  `ACCEPTED`, `SCHEDULED`, `RESOLVED`, `INVALIDATED`), trigger and trigger
  state, interest, exit condition, evidence, and lineage from the decision
  that created it to the task that repays it. Validated, compiled, shown under
  Governance, and carried into task context. ADR-046.
- **`INDEX.md`**, generated into the chronicle by `compile`: a compact,
  deterministic map of what matters now with `file#anchor` pointers. The one
  generated file in the chronicle; never read as authority, and `validate`
  warns when it is stale. ADR-047.
- **Agent boot protocol**: AGENTS.md and a managed CLAUDE.md block tell
  agents to read `INDEX.md` first, then only the records it points to, then
  code. The chronicle read order starts with it.
- **`praukron retrieve`**: the records a question or id needs, routed by the
  index, each labelled with its source, with nothing written. ADR-048.
- **Optional CodeGraph**: `praukron codegraph status|setup|doctor|uninit`,
  `praukron retrieve <task> --code`, and optional `Files:`/`Symbols:` task
  anchors. Never required, never part of project state, and never allowed to
  change agent configuration without consent. ADR-049.

## 0.7.0 — 2026-09-23

### Changed

- **Execution and operations are separate domains.** Every task resolves to
  `execution` or `operations`, declared with `Domain:` or inferred as
  execution from phase membership, exit authority, or gate verification —
  never from a title. Phases, gates, the critical path, completion,
  acceptance and validation figures, work in flight, and the main blocker are
  computed from execution only, so completion and validation figures can
  differ from 0.6.0 for the same records. An operations task that execution
  depends on is reported as an external blocker and keeps its domain.
  ADR-045.
- The main blocker, work in flight, and next gate are selected by analytics
  and carried in `project.json` under `execution`; the dashboard no longer
  chooses them.
- `validate` reports "consistent" when there are warnings but no errors.

### Added

- **`TRACE.md`**, an append-only record of operational events — tool calls,
  commands, mini-actions, mutations, failures, retries — with validation of
  its structure and a warning for anything that looks like a credential.
- **An Operations tab**: summary, open operations with their traces, failures
  and warnings, tool calls, mini-actions, changes, retries, and a timeline.
  Execution failures link to the events that name them.
- `praukron domains`: how each task's domain was decided, which tasks need a
  `Domain:`, and what operational history exists. Read-only.
- The task graph groups operations tasks in their own dashed group; All Tasks
  filters by domain; the task dialog shows domain and related events.

## 0.6.0 — 2026-09-23

### Changed

- **The dashboard is six tabs.** Overview (the default) opens with the current
  phase, the work in flight, the main blocker and the next gate; Execution,
  Graph, Governance, Decisions and All Tasks hold the rest. Obstacles are
  grouped, with dependency blockers waiting on blocked work collapsed; the
  critical path is a vertical chain; decisions and tasks are searchable and
  filterable. The tab lives in the URL hash. The embedded project data is
  unchanged. ADR-044.
- **Light and Dark themes**, chosen explicitly and remembered in the browser,
  with the system setting as the fallback.

### Fixed

- In the graph, the zoom buttons and clicking a task node did nothing in
  Chromium browsers: the canvas captured the pointer and the click never
  reached them.
- Redrawing a diagram (switching views, or now the theme) measured labels at
  the current zoom and drew them that much too small.

## 0.5.0 — 2026-09-23

### Changed

- **Reinstalling upgrades guidance.** The installer records a checksum of each
  guidance file it writes. Unedited guidance is replaced on the next install;
  edited guidance is kept and the new version staged under
  `.praukron/upgrade/`. The Praukron block in `AGENTS.md` is handled the same
  way without touching the rules around it. ADR-040.
- **The one-line install installs the latest release**, not `main`, by running
  that release's own installer. `--ref <tag|branch>` picks another, and an
  older runtime no longer replaces a newer one without `--allow-downgrade`.

- **An older runtime no longer rewrites a newer one's views.** `compile`,
  `graph` and `dashboard` refuse unless given `--force`, and `status` says to
  upgrade rather than recompile. ADR-041.
- `status` counts done tasks that nobody has reviewed or verified.
- A migrated v0.1 handoff now names `.praukron/compiled/STATE.md`, where
  generated state has lived since ADR-024.

### Added

- **Branch-safe records.** In a Git repository the installer maintains a
  marked `.gitattributes` block: `JOURNAL.md` and the ADR index merge by
  union, and compiled output is marked generated. The resume and checkpoint
  workflows say how to settle `INTENT.md` and `HANDOFF.md` after a merge.
- A `stale-reference` warning for backticked file paths in `HANDOFF.md` or
  `INTENT.md` that no longer exist.
- **`/praukron-baseline`**, an opt-in workflow for existing repositories. On
  the owner's request it proposes at most ten ADRs for decisions the code
  already depends on, each marked `Origin: RECONSTRUCTED` with an `Evidence:`
  field naming what it was inferred from. It creates no tasks, journal history
  or intent, and `existing` initialization still starts empty. ADR-037.
- Validation errors `reconstruction-without-evidence`,
  `unconfirmed-reconstruction` (an `ACCEPTED` reconstruction naming no
  authority) and `invalid-origin`.
- Compiled decisions carry `origin` and `evidence`; context packets carry
  `origin`. The dashboard gains a Decisions section and labels reconstructed
  decisions there and in the task drill-down.

## 0.4.6 — 2026-09-22

### Added

- **Archive and citation metadata.** `.zenodo.json` and `CITATION.cff` record
  the title, description, licence, keywords and authorship, so the archived
  deposit says what the project is rather than what could be inferred from the
  repository on the day it was read. Releases from here on are preserved
  independently of the code host and carry a persistent identifier. ADR-032.

  Authorship is recorded as the organisation. A personal name and an ORCID are
  the author's to give; the deposited record can be edited.

- A test asserting `CITATION.cff` names the version in `VERSION`, the same
  drift guard the README already has.

## 0.4.5 — 2026-09-22

### Added

- **[`docs/GUIDE.md`](docs/GUIDE.md)** — using Praukron day to day: every
  command and flag, the agent workflows and when you actually need them, what
  an ordinary session looks like, and a table of symptoms with their causes.
  Written from an audit, so every command in it is one that was run against a
  fresh installation.

### Fixed

- **Claude Code's slash menu showed the plumbing.** `/praukron-work` read
  `Follow .praukron/commands/praukron-work.md` where the same command in OpenCode
  read `Start or continue one Praukron task`. All five now carry a description
  and an argument hint.

### Checked

- Every command, flag and documented failure mode, run in a freshly installed
  project. Every agent-host pointer — ten command files, the skill, and the
  workflow references in `AGENTS.md` — resolves to a file that exists.

## 0.4.4 — 2026-09-22

Upgrading left the old dashboard in place. Reported from real use.

### Fixed

- **Upgrading now refreshes the generated views.** Installing replaced the
  runtime but left `.praukron/compiled/` alone, so an upgraded project ran a
  current tool beside a page the previous release had written — and a shipped
  feature looked missing. If you hit this, `praukron dashboard` fixes it; the
  installer now does it for you.

  The refresh runs only when an installation already has generated views and
  the chronicle holds work, so a fresh install still creates compiled state
  only when you compile. If authority does not validate, installation still
  succeeds, says the refresh failed, and names the command. ADR-031.

### Added

- **Compiled output records the version that wrote it** (`generatorVersion` in
  `project.json`), and `praukron status` reports when it differs from the
  running tool. That covers the reader who never reinstalls.

### Note

No test could have caught this: every fixture installs into a directory with no
generated output, so the upgrade path had never been exercised in any release.
The suite now covers it.

## 0.4.3 — 2026-09-22

CI found a determinism defect on its first run.

### Fixed

- **Compiled output no longer depends on the directory the repository sits in.**
  The project name came from `root.name`, so the same chronicle compiled to
  `Praukron` in one checkout and `praukron` in another, and three generated files
  differed. The regeneration claim had therefore only ever held within one
  machine's directory naming.

  A project can now name itself with a `Project:` line above the first heading
  of `PHASES.md`. A chronicle without one keeps using the directory name, so
  **nothing existing needs migrating**, and the shipped template carries the
  field empty. ADR-030.

  The fix was to make the record more complete, not to make the check less
  strict — checking out into a fixed directory name would have turned a green
  pipeline into a lie.

## 0.4.2 — 2026-09-22

Nothing ran the tests except a person typing the command. Now something does.

### Added

- **Continuous integration** ([`ci.yml`](.github/workflows/ci.yml)) that
  enforces this project's own claims rather than only running `unittest`:
  - `tests` — the unit and installer suites on Ubuntu and macOS, Python 3.9
    through 3.13, with no dependency installed.
  - `invariants` — validates the real chronicle, then deletes
    `.praukron/compiled/`, rebuilds it, and fails if the result differs from
    what is committed. This makes Gate B and `AC-T-P2-14-01` continuously
    enforced instead of periodically remembered.
  - `no network, no dependencies` — asserts the runtime imports nothing outside
    the standard library.
- **[`CONTRIBUTING.md`](CONTRIBUTING.md)** — how a change is accepted here: a
  task, a contract frozen before the work, an ADR for a material choice, and
  evidence before `DONE`. The same workflow the tool installs.
- **[`SECURITY.md`](SECURITY.md)** — the four parts of the surface worth
  attacking, and three things that are not vulnerabilities.
- **[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)**, issue templates for a
  chronicle gap and a bug, and a pull request template that asks for the task,
  the contract and the evidence.

Reports route through GitHub's private advisory form; no maintainer address is
published. ADR-029.

### Decided

- `.praukron/compiled/` stays committed. The diff is now the mechanism that
  proves regeneration, which settles an open question the handoff had carried.

## 0.4.1 — 2026-09-22

The continuity pilot ran in full. Every phase is closed and every gate is green.

### Changed

- **Gate P1-CONTINUITY is green and P1 is COMPLETE.** The pilot ran end to end
  against v0.4.0 across two disposable projects and three participants — Codex
  CLI 0.155.1 for install, uncommanded work, a reversed decision, a mid-task
  stop and re-initialization; a cold Gemini 3.8 Flash session for resume; the
  product owner for the human reading. All seven criteria pass. Results in
  [`docs/pilot-2026-09-22.md`](docs/pilot-2026-09-22.md). ADR-028.
- The partial run of 2026-09-21 is superseded rather than reused: it was
  measured against v0.2.1 and cites an entry point and a directory that no
  longer exist.
- **The documentation no longer points at a red gate as proof of honesty**,
  because there isn't one. The README and the product thesis were corrected and
  the four dashboard figures regenerated.

### Still not proven, and still said so

- No host exposed a real limit warning to observe during the pilot, and nothing
  was simulated in its place. Checkpointing against an actual quota boundary is
  untested, not passed.
- The human reading passed on the owner's attestation across two projects,
  without a point-by-point account or a comparison against an agent's reading
  of the same chronicle.

### Fixed

- `HANDOFF.md` directed the next agent at a path that moved when phase
  specifications became internal. Found by a cold agent during the pilot, which
  silently used the correct location — a prose path is not a reference the
  compiler resolves, so no test could have caught it.

## 0.4.0 — 2026-09-22

Installing and running Praukron both got shorter.

### Changed

- **Installing takes one line with no arguments.**

  ```sh
  curl -fsSL https://raw.githubusercontent.com/qomero/praukron/main/install.sh | sh
  ```

  `existing` is the default mode; `new` and a target directory are still
  accepted. A misspelled mode is now an error rather than being read as a
  target directory.
- **The command is `praukron`.** The installer writes a small launcher into a
  directory already on your `PATH`, so it works from anywhere in the project
  instead of `.praukron/praukron` from the root only. The launcher carries no
  behaviour: it finds the nearest project and runs that project's own runtime,
  so two repositories on different releases stay independent. ADR-027.

  It creates no directories, changes no shell configuration, and never replaces
  a `praukron` it did not write. `--no-link` skips it, and `.praukron/praukron`
  keeps working — which is still what the installed agent instructions use,
  since an agent may run with a different `PATH`.

### Fixed

- The README showed `praukron status` in its examples while telling readers to
  type `.praukron/praukron status`. A test now holds the published examples to
  one form.

## 0.3.3 — 2026-09-22

Documentation only. No behaviour changed.

### Fixed

- **A destructive instruction in the README.** It told readers to run
  `rm -rf .praukron && praukron compile` to demonstrate that compiled output
  regenerates. That was accurate until v0.3.0 moved the whole installation into
  `.praukron/`; afterwards it deleted the chronicle, the runtime and the command.
  It now names `.praukron/compiled/`.
- **`docs/SPEC.md` contradicted the product.** §8 listed a CLI and a dashboard
  as out of scope, both shipped in P2. §4.1 cited `DECISIONS.md`, removed in
  v0.2. §6 named a directory that moved in v0.3. The compiled-file table was
  missing `project.json`, the Mermaid views and the dashboard.
- A dead link to `commands/`, a stale test count, and a stale release number.

### Changed

- **The README leads with the problem.** A session ends and the next
  participant — another agent, another model, a teammate — loses what the code
  meant. That comes before any record, command or file is named.
- **Both projections of project state are shown rather than asserted.** The
  dashboard for a person, and real `praukron context` output for an agent, from
  this repository.
- **What is implemented, what is designed, and what is unproven are separated.**
  Nothing specified-only is described as available.
- Phase specifications are internal working documents and are no longer
  published (ADR-026).

### Added

- [`docs/PRODUCT-THESIS.md`](docs/PRODUCT-THESIS.md) — why shared project state,
  and how the model is built. Every claim labelled implemented, designed, or
  thesis.
- Three tests holding the published documents to their own facts: every
  relative link resolves, no `rm -rf` names anything but the compiled
  directory, and the release the README cites matches `VERSION`.

Every existing image is preserved, unmodified and unrenamed.

## 0.3.2 — 2026-09-22

### Added

- **Clicking a task in a diagram opens its detail.** The same dialog the task
  tables open, reading the same embedded project, so the two routes cannot
  show different things. Panning does not count as a click, and nodes that are
  not tasks — gates, phases — are neither offered as clickable nor respond to
  one.

## 0.3.1 — 2026-09-22

### Added

- **The task graph is legible.** Every diagram opens at a readable scale
  instead of being shrunk to fit its panel, with zoom, pan, trackpad pinch, a
  percentage readout and a Fit button. A graph that only fits below 60% opens
  at 60% centred on what is in flight, then what is ready, then the critical
  path.
- **Hovering a task traces its chain.** The hovered task, everything it
  transitively depends on, and everything that transitively depends on it stay
  lit; the rest dims. The chain is walked over the compiled dependencies
  embedded in the page, never over the drawing, so it cannot disagree with
  `praukron explain`. ADR-025.

### Fixed

- Resizing the window no longer collapses the diagram back to a fit-to-panel
  scale.

The page remains one deterministic file, and still falls back to diagram
source with every number intact when the diagram library cannot be loaded.

## 0.3.0 — 2026-09-22

Installing Praukron used to put five entries at the root of a repository it does
not own. It now puts one.

### Changed

- **One directory.** Everything Praukron installs lives under `.praukron/`:
  `chronicle/` for the authored records, `compiled/` for generated state,
  `runtime/` for the tool's code, `commands/` for the workflows, and `praukron`
  as the command. The separation between authored authority and compiled output
  is unchanged — it is two subdirectories now instead of two root directories,
  and the compiler still writes only into `compiled/`. ADR-024.
- **Outside that directory, only fixed addresses.** `AGENTS.md`, `CLAUDE.md`,
  `.claude/commands/`, `.opencode/commands/` and `.agents/skills/praukron/` are
  read by agent hosts at paths Praukron does not choose. Nothing else is written.
- **The command moved** from `./bin/praukron` to `.praukron/praukron`.

### Added

- **`praukron migrate` relocates a v0.2 installation.** Coming from v0.2 the
  records move byte for byte and nothing is archived, because nothing is
  transformed. Coming from v0.1 it still rewrites and archives as before. Host
  command files are repointed at the workflows' new location.

### Removed

- `templates/.praukron/README.md`, a template nothing installed. The compiled
  directory's README is generated, and the unused copy had already drifted from
  what the compiler writes.

## 0.2.5 — 2026-09-22

Rewrites the README around what Praukron actually is now: project tracking and
project management, read by a person in a browser and by an agent as text.

### Fixed

- **The Gates view never rendered.** Gates are identified by their heading, so
  `Gate A` reached Mermaid with a space in it, and Mermaid ends an identifier
  at the first space — failing the whole diagram rather than one node. Node
  identifiers now drop every character outside `[0-9A-Za-z_]`. Task identifiers
  are unchanged. Found by opening every dashboard tab while capturing the
  README screenshots, which no test had ever done.

### Changed

- **The README leads with project management.** Phase 2 shipped contracts,
  phases, gates, obstacles, a critical path and a dashboard, and the previous
  README still described a six-file Markdown convention for agent continuity.
  People and AI sharing one record is now presented as the mechanism that makes
  the state trustworthy, rather than as the headline. ADR-022 records the
  reframing and what it costs.
- **It shows the product instead of describing it.** Four screenshots of the
  generated dashboard: project metrics with phases and gates, the ready and
  blocked view with the critical path, a task drill-down with its contract and
  recorded evidence, and the dependency graph.
- **Every figure is current and real.** The `status` and `explain` blocks are
  copied from runs against the committed chronicle. The previous README quoted
  37 of 39 tasks from an earlier release.
- A new section separates what is verified — the deterministic compiler, 104
  tests, byte-for-byte regeneration, two agents auditing one contract — from
  what is not, which is cross-session agent behaviour. This repository's own red
  gate and unfinished task stay visible in both the text and the screenshots.

## 0.2.4 — 2026-09-22

Stops installation depending on a GitHub rename redirect.

### Fixed

- **Installation addresses the owner by its current name.** The account was
  renamed from `qomerovn` to `qomero`, and every old URL kept working through
  GitHub's redirect, which is why it went unnoticed. A freed GitHub username is
  claimable by anyone, and the README's headline command pipes that URL into
  `sh`, so a stale owner name in an installer hands code execution to whoever
  claims the abandoned name. `install.sh` and `README.md` now use the current
  name. ADR-021 records the rule: redirects are a migration convenience with an
  expiry nobody controls, never an address.

### Changed

- The anonymous `curl` install is now the documented default, since the
  repository is public. The GitHub CLI command remains as an alternative. The
  README no longer says the repository is private or that anonymous delivery is
  unverified; it was verified against a disposable repository.

## 0.2.3 — 2026-09-22

Closes Phase 2 and writes down what it left unfinished. No code changed; this
release is a governance record, and it is versioned because the chronicle
shipped beside the runtime is part of what a user installs.

### Changed

- **Phase 2 is `COMPLETE`.** All 17 tasks done, Gates A through E green on
  recorded evidence, every exit criterion met. The exit was accepted by the
  owner rather than computed, so it is recorded as ADR-020 rather than as a
  status edit.
- **The continuity pilot is parked, not dropped.** T-PILOT-01 returns to `TODO`
  at step 3 of 7 with its contract still frozen and its two passing criteria
  intact. Gate P1-CONTINUITY stays RED and P1 stays `EXIT_PENDING`; the gate
  never governed P2's exit. ADR-020 names where the debt is paid: the Phase 3
  exit audit runs the pilot procedure against the Phase 3 build itself, in a
  real repository across real sessions, instead of restarting it in a
  disposable project.
- The accepted risk is stated in the decision rather than implied: Phase 3 gets
  built on a workflow whose cross-session agent compliance is unverified, and a
  pilot failure at that audit lands against work already written.

### Fixed

- Restored `docs/Phase 2.md`, which had been deleted from the working tree
  while ADR-013, ADR-014, ADR-015 and the P2 phase record all cite it as
  governing authority.

### Added

- `docs/Phase 3.md` — the Phase 3 specification, Execution Intelligence. Not
  yet accepted as governing authority; that is a decision P3 opens with.

## 0.2.2 — 2026-09-21

Fixes the upgrade path. 0.2.0 moved authority from `.praukron/` to `praukron/`
and shipped without a migration, so a real project that updated kept every
record and reported an empty project. Preserving files is not the same as
carrying a project forward.

### Added

- **`praukron migrate`.** Moves a v0.1 chronicle into the v0.2 layout: tasks,
  decisions, intent and journal to `praukron/`, prose acceptance converted into
  contracts with their original wording, `DECISIONS.md` split into
  `praukron/ADR/` with a supersession index. It reports by default and changes
  nothing without `--apply`. Every original file is archived unchanged; nothing
  is deleted. `--phase` assigns a phase when you have one.
- Installation and `praukron status` both detect a stranded v0.1 chronicle and
  name the command to run.

### Fixed

- Task completion counts every task. Excluding phase-independent work made a
  freshly migrated project report `0 / 0`, which reads as "nothing here" rather
  than "none of this belongs to a phase yet". Phase-independent work now has its
  own line, and the phase split stays in phase completion.

### Notes

`TASK_GRAPH.md` is not carried over: it is wholly derivable and the compiler
regenerates it. `STATE.md` is — its risks and next steps are judgement rather
than derivation, so that prose moves into `HANDOFF.md`. That is the one thing a
careless migration would actually have destroyed.

## 0.2.1 — 2026-09-21

Phase 2 closes. Every task resolves to a contract, every criterion passes, and
five of six gates are green on recorded evidence.

### Fixed

- **The calendar Gantt no longer dates unscheduled work.** A dateless Mermaid
  milestone inherits the previous entry's end date, so the "unscheduled" row was
  quietly given a calendar position — the exact fabrication the two-renderer
  split exists to prevent. Unscheduled work is now counted in the title and
  never drawn; with nothing scheduled, the output has no date axis at all. Found
  by an independent Codex audit and confirmed by rendering both variants in a
  browser.
- **Context packets are scoped to their own task** (ADR-018). `INTENT.md` and
  `HANDOFF.md` are included only when they mention the task. A packet that
  carried narrative about other work handed a cold agent contradictory
  statements, and it refused to start — correctly. Packets now also state which
  task they are for, whether it is closed, which dependencies are met, and what
  blocks it.
- A phase awaiting exit is reported as the current phase rather than "none".

### Changed

- `AC-T-P2-13-03` and `AC-T-P2-14-03` reclassified from `MANUAL` to `RUNTIME`
  through the change-request mechanism (ACR-001, ACR-002). Both name an agent as
  their subject, so a human's report was never the right evidence. The
  requirements are unchanged.

### Notes

Gate E is green: two different coding agents audited the same implementation
against the same contract, disagreed once, and the disagreement was settled by
reproducible evidence rather than by seniority. Gate P1-CONTINUITY remains red —
it needs a real multi-session pilot, and nothing else will do.

## 0.2.0 — 2026-09-21

Phase 2: the chronicle becomes machine-readable. Project state, completion
authority, progression, blockers, and evidence can now be compiled and reported
deterministically, without a model in the loop.

### Added

- **Acceptance contracts.** `praukron/ACCEPTANCE.md` is the completion authority.
  A task is done when its frozen contract has sufficient evidence, not when
  someone says so. Criteria carry stable identifiers, one of five evidence
  classes, and a state. Contracts freeze when work starts and change only
  through an accepted change request.
- **Phases and gates.** `praukron/PHASES.md` records each phase's outcome, entry,
  exit, exit authority, and status. Gates are explicit release conditions that
  can block a phase exit. Every task names a phase or is marked `P-NONE`.
- **A deterministic runtime.** `praukron validate | compile | status | graph |
  dashboard | explain | context`. Standard-library Python, no dependencies, no
  package to install, no network, no model provider.
- **Compiled project state.** `.praukron/project.json` with provenance on every
  object, plus generated Markdown views, six Mermaid diagrams, and a
  self-contained HTML dashboard with task drill-down.
- **Analytics.** Ready work, blockers, a typed obstacle taxonomy, critical path,
  and six progress metrics reported separately rather than rolled into one
  invented number.
- **Agent context packets.** `praukron context <task>` emits the minimal packet an
  agent needs to start, with a reviewer variant carrying the finding taxonomy.
- **A builder and reviewer contract** in `AGENTS.md`, including which findings
  block completion and a seven-level hierarchy for settling disagreements.

### Changed

- **Authored and compiled state are now separate.** Authority lives in
  `praukron/`; `.praukron/` is generated and safe to delete. Deleting it and
  recompiling reproduces every file byte for byte.
- `DECISIONS.md` became one file per ADR under `praukron/ADR/`, with an index
  that records supersession without editing history.
- `STATE.md` and `TASK_GRAPH.md` are generated rather than hand-maintained.
- Task acceptance moved from prose in `TASKS.md` to a contract reference.

### Notes

Two gates are deliberately red. Agent interoperability and the continuity pilot
need a real multi-session run, not a test, and neither is claimed until then.

## 0.1.1 — 2026-09-15

Relicensed to Apache-2.0 with a separate trademark policy. The v0.1 MIT grant
and its artifacts remain unchanged.

## 0.1 — 2026-09-15

First release: the Markdown chronicle, agent instructions, host adapters, and a
one-command installer.
