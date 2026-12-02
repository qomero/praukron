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
