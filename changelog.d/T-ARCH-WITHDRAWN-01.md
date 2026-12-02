- `praukron archive` now moves a `WITHDRAWN` task as it moves a `DONE` one,
  under the same rules: with its contract, briefs, code references, responses
  and journal entries, and kept in place by an `ACTIVE` brief or, under
  `P-NONE`, by a working task that depends on it. `restore` returns it byte for
  byte, and a task that depends on it reports the same blocker throughout.
