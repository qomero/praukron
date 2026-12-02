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
