- `praukron engine search`: a built-in last fallback search beneath the code
  graph that needs neither the graph library nor ripgrep. Several words find
  the index's symbols ranked by BM25 through the standard library's SQLite
  FTS5, each with kind, path and lines; the answer names its source, says when
  and at which commit the index was built (`engine index` now records the
  commit in `.praukron/engine/build.json`), and marks a result whose file
  changed afterwards as older than the file. Without FTS5 or an index it says
  which step is unavailable and answers from ripgrep where present, else from
  a scan of the files in Python. `--exact` and `--regex` always read the files
  as they are now, never the index; `--hidden` and `--no-ignore` include hidden
  and Git-ignored files. The index is opened read only and never refreshed by
  a search.
