# How the code relates to itself

The optional code graph, its five layers, and what is not there yet. This text was part of the [README](../README.md).

## How the code relates to itself

Praukron joins the layer where a project is governed, why it exists, what was
decided and what counts as done, to the layer where its code is written, and
carries both across generations of agents and of people. Two questions are
what that is for: why a piece of code is as it is, from a symbol back to the
tasks and decisions behind it, and what a planned change will run into, the
code within its reach and the decisions attached to that code. The first is
answered: `praukron why <path|path#symbol|directory>` lists the tasks that
touched the code, oldest first, with the decisions behind them, their
criteria and invariants, from the chronicle alone. The second is answered
too: `praukron engine impact <task>` follows the task's files and symbols
through the graph to the code that calls or depends on them, the tasks that
produced that code, and their decisions, frozen criteria and invariants. It
lists what the change must be checked against and does not decide whether the
change conflicts; the reader records the conclusion.

References say which task touched which file and symbol. They do not say how
that code relates to the rest: what a function calls, what calls it, what a
change to it would reach. An optional code graph adds that half. Its purpose
is to see: to look at a task and see the code it touched and that code's
neighbours, or to look at a symbol and see every task that touched it.

It is not there to make an agent find code better. Text search already finds
code, and a small retrieval benchmark run while the engine was being chosen
did not show any graph engine finding code better than plain text search.

The graph comes from a native library built from `native/graph/`:
crowbett/codegraph, which parses with tree-sitter, behind a small C interface.
Praukron loads it in process with Python's `ctypes`. No separate program,
daemon, service or account is involved. Without the library Praukron is
unchanged, and a missing graph is a normal state, not an error. The index the
library writes is derived output like `.praukron/compiled/`: no record cites
it, and `validate`, `compile`, `context` and `retrieve` never read it.

<p align="center">
  <img src="assets/code-graph-layers.svg" alt="Five numbered layers from most certain to most general, each with its source and its state: 1, the resolved graph from the embedded engine, in 4.2.0 through praukron engine index and export; 2, recorded reasoning, an agent reading the code and recording what it found, in 4.2.0, praukron engine map asks the agent to record it; 3, definitions read from the engine's index, in 4.3.0 through praukron engine query; 4, task-code references recorded when a task closes, in 4.0.0; 5, text search, built in since 4.3.0 as praukron engine search. A Question arrow runs down the left and stops at the first layer that answers; the Answer names its layer. A note says the graph is optional: without it, the lower layers still answer." width="800">
</p>

<p align="center"><em>The layers of the design, in the order a question falls through them. Each answer names the layer it came from.<br>
Since 4.3.0 <code>praukron engine query</code> walks the five in this order; <code>praukron engine map</code> joins the first two with task–code references.</em></p>

The design has five layers, from most certain to most general. A question
falls through them in this order and stops at the first one that answers, and
the answer says which layer it came from:

1. **Resolved graph.** Calls, imports, inheritance and references between
   symbols, with paths and lines, computed by the embedded engine.
2. **Recorded reasoning.** A relation the engine left unknown, worked out by an
   agent reading the code and written as a task–code reference with source
   `agent`, its evidence and confidence. It stays unverified until someone
   checks it.
3. **Definitions.** What a file defines, as the engine's index holds it, read
   without resolving anything.
4. **Task–code references.** Which task touched which file and symbol, as
   described above. With the library present, a task's close records the
   symbols of TypeScript, TSX, JavaScript, Rust and Go files beside those of
   Python; C and C++ files keep file references only.
5. **Text search.** Anything by name: `praukron engine search`, ranked over
   the index, or through ripgrep or a scan of the files where no index answers.

What the engine computed, what an agent reasoned, what Git capture recorded
and what a person wrote are shown apart and never blended. Where the engine
cannot tell which function a call reaches, the relation is shown as unknown,
never as no relation.

An agent is part of the design because tools give only the certain part. An
agent can read a function and tell which class a value belongs to, follow a
registry or a hook, or trace a value from input to storage; no engine that
was evaluated could. What Praukron adds is that the agent writes down what it
found, with its source, evidence and confidence, so the work is not repeated
and can be checked. It does this only for the symbols of the task in hand, so
the map fills in along the lines of real work. Where the engine leaves an edge
of a task's symbol unresolved, `engine map` and the agent's work instructions
tell the agent to read the code and record what it finds with `ref add` and
source `agent`.

The `engine` commands, every one the parser defines:

```sh
praukron engine status     # is a library present, which engine commit and interface version
praukron engine index      # build or refresh .praukron/engine/graph.db
praukron engine export     # the whole graph as one JSON document
praukron engine map <task|path|path#symbol> [--json]
                           # a task's code and its neighbours, or a symbol's tasks, by source
praukron engine layers [--json]
                           # the architecture map: code by recorded or derived layers, with findings
praukron engine impact <task> [--depth N] [--exact] [--json]
                           # what the task's change runs into, grouped by decision
praukron engine search <query> [--exact|--regex] [--limit N] [--json]
                           # text search by name: the index, else ripgrep, else a scan of the files
praukron engine query <operation> <subject> [--source S] [--json]
                           # callers, callees, definition, references or search, through the sources in order
praukron engine overlap [--json]
                           # information only: WIP tasks that touch the same code
```

`engine map` labels every item by its source: `engine`, `engine-unresolved`,
or `reference:` and the reference's own source. Below the task or path it
names, it says which index it read and when that index was built. Without an
index it answers from the references alone and says that no graph is present.

`engine impact` starts from the task's references, planned and observed, and
follows the edges into them backwards, two steps unless `--depth` says
otherwise, and says how many nodes it reached. Every path carries the marks of
its edges; `--exact` follows `exact` edges only. It groups what it reached by
decision: for each, the tasks and code through which the change reaches it,
with the shortest path spelled out, then their frozen criteria and invariants.
The task's own decisions are listed apart, a superseded decision is shown as
superseded, and each link says how its reference was recorded. A reference
with no node, or an unresolved edge on the code it follows, makes further
reach unknown, and the answer says so on the item. Without an index it covers
only the code the task references and says that reach through the graph is
unknown.

What is not there yet, and the limits of what is:

- **The installer does not deliver the library.** Today you download the
  `praukron-graph-<platform>` artifact of the `Graph library` workflow and put
  the file at `.praukron/lib/<platform>/`, or name it in `PRAUKRON_GRAPH_LIB`.
  The library is a built file and does not belong in the repository. Nothing
  ignores `.praukron/lib/` yet, so keep it out of your commits by hand for now.
  It is built for macOS ARM64 and x86_64 and Linux x86_64 and ARM64; the Linux
  builds need glibc 2.39. Windows is out of scope.
- **Most method calls in Python stay unresolved.** On this repository the
  engine resolved about 30 % of the edges that are not imports; most of the
  rest are method calls on a value whose type it does not know. A relative
  `from . import x` is attributed to the package file. SQL is not indexed.
- **TypeScript and JavaScript path aliases are read from tsconfig.json and
  jsconfig.json.** An import such as `from "@/lib/auth"` resolves through the
  `compilerOptions.paths` and `baseUrl` of the nearest `tsconfig.json` (or
  `jsconfig.json`) above the importing file, following `extends` by relative
  path and allowing comments and trailing commas; its calls then get the edge
  a relative import would give them. Left unresolved: an `extends` that names
  a package, a pattern with more than one `*`, an alias whose target is not an
  indexed file, and `package.json` `imports` and `exports`. A change to a
  `jsconfig.json` or to a configuration that is only extended (such as
  `tsconfig.base.json`) is seen when the importing file changes or on a full
  `engine index`; a change to any `tsconfig.json` re-reads the repository.
- **A resolved edge can be wrong.** On Rust (ripgrep 16.0.0, 105 files) the
  engine resolved 51 % of the non-import edges. An independent audit of a
  sample found 28 of 30 resolved call edges right and 2 wrong, 14 of 30
  unresolved edges to be misses inside the workspace, and 7 of 30 definitions
  with a shortened qualified name. These figures are self-reported: the raw
  output of the measurements and of the audit is not published. The engine marks each edge `exact` or
  `likely`, and `engine map` and `engine impact` show which.
- **Planned, in this order:** symbols of C and C++, the other bundled
  languages, recorded at a task's close; a view of the task map in the
  dashboard; the library
  delivered by the installer and the release; a
  container fallback for machines without the native library, and a
  PostgreSQL store for large codebases.

<p align="center">
  <img src="assets/code-graph-task-map.svg" alt="Task T-001 on the left, linked to the file orders.py and the symbols it touched, total() and Invoice.save. One step out are their neighbours in the graph, sum_line(), round_total() and Storage.write. One edge ends in unknown, where the engine could not resolve the call. One dashed edge is marked agent, unverified. A legend names four sources: embedded engine, Git capture when a task closes, agent (unverified), and person." width="800">
</p>

<p align="center"><em>A task map: one task, the symbols it touched, their neighbours, a relation marked unknown and one recorded by an agent.<br>
<code>praukron engine map &lt;task&gt;</code> gives it as text, or as JSON with <code>--json</code>; a view of it in the dashboard is planned.</em></p>

The data flow and user flow of a program are not produced by the engine; where
they are wanted, people and agents record them. The graph does not replace
reading the code, a language server or a type checker. How to get the library,
where the index lives and what its figures mean are in the
[guide](GUIDE.md#the-embedded-graph-library-optional); the normative part
is [SPEC §2.10](SPEC.md#210-the-code-graph).
