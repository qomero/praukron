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
