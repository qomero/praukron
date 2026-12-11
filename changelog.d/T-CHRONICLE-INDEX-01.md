- `compile` and every structured write now also write
  `.praukron/compiled/chronicle.db`, a SQLite index derived from the chronicle:
  one row per record section, the relations between records (dependencies,
  governing decisions, criteria, references), the task-code references and the
  search index, with full-text search where the platform's SQLite has FTS5. It
  is refreshed by file hash and replaced atomically; a missing, stale or
  corrupt index is rebuilt from the Markdown, which stays the only authority.
- `project.json` no longer carries `references` and `searchIndex`. They are in
  `chronicle.db` (tables `refs` and `search`), and a new `chronicleIndex` key
  in their place names the file and counts each. Every other key is unchanged.
  A tool that read either key from `project.json` reads it from the index.
