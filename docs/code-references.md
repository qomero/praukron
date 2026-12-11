# Which work touched which code

How a task's files and symbols are recorded, and the limits of that capture. This text was part of the [README](../README.md).

## Which work touched which code

A task says what was meant to change. A commit says which lines changed. What
usually goes missing is the link between them. Months later someone opens a
file and asks which task changed this function, under which decision, and
against which acceptance criteria. The reverse question is just as common: a
task is marked done, so what did it actually touch? Commit messages answer
this only when someone remembered to write the task identifier, and an agent
that is asked to record its files by hand forgets as often as a person does.

Praukron records the link itself. When a task is claimed through a structured
write in a Git repository, the claim notes the commit that is checked out.
When the task is closed the same way, the closing write records every file
changed since that commit, the working tree and untracked files included, and
for Python files the functions, classes and methods whose lines changed (and,
when the optional graph library is present, those of TypeScript, TSX,
JavaScript, Rust, Go, C and C++ files, with their interfaces, traits and types). They
are written to `.praukron/chronicle/CODE.md` as *observed* references of that
task. There is no extra command to run.

In a small synthetic repository, an agent claims a task:

```console
$ echo '{"id":"T-BILL-01","expectRevision":"d0a71ca157351098","set":{"status":"WIP","owner":"agent/builder"}}' | praukron task update --input -
{"ok":true,"operation":"task.update","recordId":"T-BILL-01",…,"capture":{"status":"recorded","commit":"2ad8fafd1f0d823550701da785b47b0cf984d1c8"}}
```

It changes `src/billing/invoice.py` and `web/app.js`, adds a test, passes the
task's criterion, and closes it:

```console
$ echo '{"id":"T-BILL-01","expectRevision":"ceb70f5ce7896bb5","set":{"status":"DONE","evidence":"AC-T-BILL-01-01 PASS: tests/test_invoice.py"}}' | praukron task update --input -
{"ok":true,"operation":"task.update","recordId":"T-BILL-01",…,"capture":{"status":"captured",
  "references":9,"files":3,"symbols":6,
  "base":"2ad8fafd1f0d823550701da785b47b0cf984d1c8","head":"4d3db3177202fc2329b5e19ea22f36a6f5889573",
  "workingTree":true,"alreadyRecorded":0,"unresolved":0,
  "symbolsUnresolved":[{"path":"web/app.js","reason":"no deterministic symbol extractor for this file type"}]}}
```

Three files and six Python symbols were recorded. `web/app.js` keeps its file
reference, and the reply says why it has no symbols. Either direction can
now be asked:

```console
$ praukron refs T-BILL-01
T-BILL-01 — Apply a discount to an invoice [DONE] — TASKS.md#T-BILL-01
  10 references: 1 planned, 9 observed
  - src/billing/invoice.py#Invoice.total · modifies · planned · unverified · proposed — CODE.md#CR-T-BILL-01-01
  - src/billing/invoice.py · modifies · observed · verified · not_applicable · revision 4d3db31… · evidence: git diff 2ad8fafd1f0d to 4d3db3177202: modified — CODE.md#CR-T-BILL-01-02
  - src/billing/invoice.py#Invoice · modifies · observed · verified · …
  - src/billing/invoice.py#Invoice.__init__ · modifies · observed · verified · …
  - src/billing/invoice.py#Invoice.apply_discount · creates · observed · verified · …
  - src/billing/invoice.py#Invoice.total · modifies · observed · verified · …
  - tests/test_invoice.py · creates · observed · verified · not_applicable · evidence: git diff 2ad8fafd1f0d to the working tree at 4d3db3177202: added — CODE.md#CR-T-BILL-01-07
  - tests/test_invoice.py#DiscountTest · creates · observed · verified · …
  - tests/test_invoice.py#DiscountTest.test_ten_percent · creates · observed · verified · …
  - web/app.js · modifies · observed · verified · … · evidence: git diff 2ad8fafd1f0d to 4d3db3177202: modified; symbols unresolved: no deterministic symbol extractor for this file type — CODE.md#CR-T-BILL-01-10

$ praukron refs src/billing/invoice.py
src/billing/invoice.py — referenced by 2 tasks through 8 references

T-BILL-01 — Apply a discount to an invoice [DONE] — TASKS.md#T-BILL-01
  - src/billing/invoice.py#Invoice.total · modifies · planned · unverified · proposed — CODE.md#CR-T-BILL-01-01
  - src/billing/invoice.py · modifies · observed · verified · …
  …
  criterion AC-T-BILL-01-01 [PASS] — ACCEPTANCE.md#AC-T-BILL-01

T-BILL-02 — Round totals to cents [DONE] — TASKS.md#T-BILL-02
  - src/billing/invoice.py · modifies · observed · verified · …
  - src/billing/invoice.py#format_total · modifies · observed · verified · …
  decision ADR-001 [ACCEPTED] Round invoice totals half up to whole cents — ADR/ADR-001.md
  criterion AC-T-BILL-02-01 [PASS] — ACCEPTANCE.md#AC-T-BILL-02
```

The first reference is *planned*: the agent wrote it with `praukron ref add`
before starting, to say what it expected to touch. Planned and observed
references sit side by side and neither replaces the other. Neither one is
permission to make the change, either: a planned change stays `proposed`
until an owner response or an accepted decision authorizes it.

An agent that picks the task up later gets the same references in its packet,
with the paths and symbol names it can start searching from:

```console
$ praukron context T-BILL-01
{
  …
  "references": {
    "total": 10,
    "counts": { "planned": 1, "observed": 9 },
    "first": [
      { "id": "CR-T-BILL-01-06", "path": "src/billing/invoice.py", "symbol": "Invoice.total",
        "relation": "modifies", "scope": "observed", "verification": "verified",
        "authorization": "not_applicable", "revision": "4d3db3177202fc2329b5e19ea22f36a6f5889573",
        "evidence": "git diff 2ad8fafd1f0d to 4d3db3177202: method Invoice.total modified (Python ast)",
        "authority": "CODE.md#CR-T-BILL-01-06" },
      …
    ],
    "rest": null
  }
}
```

A person sees them in the dashboard: the task registry counts each task's Files
and Symbols, and every task's record, in the side panel and in Audit, carries a
Code References section.

<p align="center">
  <img src="assets/dashboard-code.png" alt="The Code References section of task T-BILL-01 in the side panel: one planned symbol, three observed files and three observed symbols, each with relation, authorization, verification, revision and how it was recorded; one file notes that T-BILL-02 also references it, and a scope deviations table lists the unplanned symbol, the new test file and the two unplanned changes to web/app.js." width="900">
</p>

<p align="center"><em>A task like the one in the example above, in <code>praukron dashboard</code>, after the corrections shown in the guide: the planned reference verified, and the JavaScript function added by hand.<br>
Each row says where the reference came from: <code>agent</code> for one written by hand, <code>git_diff</code> for a file and <code>static_analysis</code> for a symbol captured at the close.</em></p>

What the capture does not do, stated where you will meet it:

- **Symbols are captured for Python, and for TypeScript, TSX, JavaScript,
  Rust, Go, C and C++ only with the graph library.** Without the library, only Python
  (`.py`, `.pyi`, read with the standard library's parser, never imported or
  run). With the library present (`praukron engine status` says where it
  looked), also `.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`,
  `.rs`, `.go`, `.c`, `.h`, `.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh` and `.hxx`, read by the library's tree-sitter outline: functions,
  methods, classes, structs and enums (recorded as `type`), interfaces and
  traits (recorded as `interface`), and type aliases. A Go method is named
  `Receiver.method`; a Rust method `Type.method` after its `impl` block's
  type, a trait `impl` included (`Ledger.fmt` in `impl Display for Ledger`),
  or `Trait.method` when the trait declares it; Rust modules keep `::`
  (`audit::Check.pass`). C and C++ namespaces keep `::` too, and a C++
  method is `Class.method` after its class, also when defined outside it
  (`billing::Ledger.post`); overloads are one symbol. A `.h` file is read as
  C. A file in any other
  language, or one the grammar cannot parse, keeps its file reference, and the
  reply lists it under `symbolsUnresolved` with the reason. Add its symbols
  yourself with `ref add`.
- **Two tasks open at once in one working tree cannot be told apart.** Git does
  not record which task made a change. If another task was claimed earlier and
  is still `WIP` or `BLOCKED` when this one closes, every file of the closing
  task is recorded with `Lifecycle: unresolved`, and its evidence names the
  other task, instead of a guess. The exception is a range you name yourself:
  `praukron scope capture <task> --base <rev> --head <rev>` takes your word
  that the range is the task's own, attributes it to the task, marks nothing
  unresolved, and says in the evidence that the range was named by the caller.
  That is how a coordinator whose builders work in other worktrees captures
  each merged task.
- **Caches are left out.** Besides what Git's ignore rules ignore, a capture
  leaves out untracked cache files even when the repository has no ignore rule
  for them: anything under a `__pycache__`, `.pytest_cache`, `.mypy_cache`,
  `.ruff_cache`, `.tox` or `node_modules` directory, and files named
  `.DS_Store` or `Thumbs.db` or ending in `.pyc` or `.pyo`. A tracked file is
  always recorded, and the reply counts what was left out in
  `untrackedLeftOut`.
- **Work that arrived from elsewhere is not claimed for the task.** A file
  changed by a commit that entered the range through a merge's second parent,
  or by a commit the checkout's own HEAD reflog does not show as made here (a
  pull, a fast-forward, a rebase onto others' work), is recorded with
  `Lifecycle: unresolved` and `Verification: unverified`, and the evidence
  names the commits. A reference of unresolved attribution is never recorded
  as verified; `refs`, `why`, `engine map`, `engine impact` and the packet mark
  it `UNRESOLVED ATTRIBUTION`. Settle it with a named capture (`--base` and
  `--head`) or `ref set`. A patch of others committed here by hand counts as
  made here.
- **Capture needs Git.** Without a repository, or for a task that has no
  recorded claim commit, the write still succeeds and its reply says capture
  was skipped and why. A task worked in another worktree or claimed
  elsewhere can be captured afterwards with `praukron scope capture`.
- **No graph provider is needed.** Capture, `refs`, the packet and the
  dashboard use Git and the standard library only. A graph provider such as
  CodeGraph is optional; it is a third-party program, and what it sends over
  the network, telemetry included, is yours to check and handle. Praukron
  itself sends nothing.

How to add a reference by hand, correct one, and read its history is in the
[guide](GUIDE.md#which-code-each-task-touched); the record format is in
[SPEC §2.9](SPEC.md#29-taskcode-references).
