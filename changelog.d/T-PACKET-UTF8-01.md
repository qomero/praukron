- `context`, `retrieve --json`, `explain --json`, `engine`, `scope`, `ref`,
  `archive --json` and the JSON replies of every structured write, including
  `--schema` and `--dry-run`, now print non-ASCII text as written in UTF-8
  instead of `\u` escapes, so Vietnamese titles, responses and journal entries
  cost agents their plain size. The JSON parses to the same values. Standard
  output is still switched to UTF-8 when the console or pipe uses another
  encoding, as on Windows. Files whose bytes are pinned (`project.json`, the
  compiled views and the dashboard) are unchanged.
