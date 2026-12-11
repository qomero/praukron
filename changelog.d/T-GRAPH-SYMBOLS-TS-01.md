- A task's close now records the changed functions, methods, classes,
  interfaces, type aliases and enums of TypeScript, TSX and JavaScript files
  (`.ts`, `.tsx`, `.mts`, `.cts`, `.js`, `.jsx`, `.mjs`, `.cjs`) when the
  optional graph library is present, by the same rules and limits as Python
  symbols. The library gains an outline of one file, read with its own
  tree-sitter grammars and no index (`praukron_graph_outline`). A file the
  grammar cannot parse is listed under `symbolsUnresolved` with the reason,
  and the close goes on. Without the library the capture is unchanged:
  Python symbols only.
