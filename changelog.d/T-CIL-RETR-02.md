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
