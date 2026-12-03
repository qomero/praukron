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
