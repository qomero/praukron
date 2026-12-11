- `context`, `retrieve` and `explain` now take their parsed records from
  `.praukron/compiled/chronicle.db` when it was built from the chronicle files
  exactly as they are now. Compile and every structured write store the parsed
  project in the index (a new `project` table, schema 2) with a fingerprint of
  every chronicle file, of where the project is, and of the code that parses
  it. Routing, selection, ranking and output do not change: each answer is
  byte for byte the one the Markdown path gives.
- A missing, stale or corrupt index, or one from an older schema, is not
  rebuilt by these commands: they parse the Markdown as before, with the same
  output.
- Retrieve keeps its present ranking on both paths. An experiment that ranked
  word matches with SQLite FTS5 (BM25) changed the order of answers on a real
  chronicle, so it was not shipped; `tests/bench_fts5_ranking.py` reproduces it.
