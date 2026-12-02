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
