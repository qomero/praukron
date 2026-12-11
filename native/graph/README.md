# Praukron graph library

An optional native library that gives Praukron a code graph. It is a thin C
ABI over [crowbett/codegraph](https://github.com/crowbett/codegraph), pinned by
commit in `Cargo.toml`, which parses with tree-sitter and keeps its graph in a
SQLite file. `praukron engine status|index|export` (`src/praukron/engine.py`)
loads it when it is present; Praukron works the same without it. Where it is
looked for and where the index goes are in the guide, under "The embedded
graph library".

## Building

The library is built in continuous integration (`.github/workflows/graph-library.yml`)
for macOS ARM64, macOS x86_64, Linux x86_64 and Linux ARM64. Each run uploads
the library with its size and SHA-256 as an artifact. To build it locally:

```sh
cargo build --release --locked --manifest-path native/graph/Cargo.toml
```

## ABI

Every call takes and returns UTF-8 JSON text.

| Function | Returns |
| --- | --- |
| `char *praukron_graph_info(void)` | library, ABI and engine versions |
| `void *praukron_graph_open(const char *config)` | a handle for `{"db": "<path>"}`, or null |
| `const char *praukron_graph_last_error(void)` | why the last open on this thread failed |
| `char *praukron_graph_call(void *handle, const char *request)` | `{"ok": true, "result": ...}` or `{"ok": false, "error": "..."}` |
| `char *praukron_graph_outline(const char *request, const unsigned char *text, size_t length)` | the definitions of one file, `{"ok": true, "result": ...}` or `{"ok": false, "error": "..."}` |
| `void praukron_graph_free(char *text)` | frees text returned by `info`, `call` or `outline` |
| `void praukron_graph_close(void *handle)` | closes the store |

`praukron_graph_outline` needs no handle and no index. Its request is
`{"path": "<path>"}`: the extension names the language, and only TypeScript
(`.ts`, `.mts`, `.cts`), TSX (`.tsx`), JavaScript (`.js`, `.jsx`, `.mjs`,
`.cjs`), Rust (`.rs`), Go (`.go`), C (`.c`, `.h`) and C++ (`.cc`, `.cpp`,
`.cxx`, `.c++`, `.hpp`, `.hh`, `.hxx`, `.h++`, `.ipp`, `.inl`) are outlined;
any other path is an error. A `.h` file is read as C, as the engine reads it
when it has no directory to look at. `text` is the file's bytes,
read with the engine's own grammars and tag queries (`src/outline.rs`). The
result is `{path, lang, lines, has_errors, limited, symbols}`, each symbol
`{kind, name, qname, start_line, end_line, parent}`: `qname` is qualified
inside the file (`Class.method`), lines are 1-based, and `parent` is the index
of the enclosing symbol or null. Kinds are the engine's (`function`, `method`,
`class`, `struct`, `interface`, `trait`, `type`, `enum`, `module`, `macro`,
`const`, `var`). A Go method's `qname` is `Receiver.method` (`Set.Add` for
`func (s *Set[T]) Add`), an interface method's `Interface.method`. Rust keeps
the engine's `::` between modules and nested items (`audit::run::inner`) but
joins a method to its type with `.`: `Ledger.post` in `impl Ledger`,
`Ledger.fmt` in `impl Display for Ledger` (a trait `impl`'s method is named
after the implementing type, not the trait), `Account.balance` for a method
`trait Account` declares, `audit::Check.pass` inside `mod audit`; an `impl`'s
associated type is `Ledger.Unit`. C and C++ follow Rust: namespaces and
nested definitions keep `::` (`billing::audit::check`, `ledger_post::row`),
and a C++ method is joined to its class with `.` (`billing::Ledger.post`),
also when it is defined outside the class: `void Ledger::post()` inside
`namespace billing` and `void billing::Ledger::post()` outside it are both
`billing::Ledger.post`, `void Box<T>::put(T)` is `Box.put`. Such a definition
is a method when the last name of its scope starts with a capital letter or
names a type of the file, and otherwise a function of its namespace
(`detail::twice`); a scope of several names is read from the definition's
first line. Overloads, and a declaration in the class with its definition
outside it, keep one `qname` each time they appear; the capture merges them
into one symbol whose range spans them all. A typedef is no scope: in
`typedef struct ledger {...} ledger_t;` the struct is `ledger`. A destructor
is `~Ledger`, an operator `operator==`; a constructor declared in its class is
not reported by the engine. A `#define` ends on the line after it, the
grammar's node holding its newline. `has_errors` says the grammar met a syntax
error, `limited` that the engine bounded its reading.

A request is `{"op": "<operation>", ...}`:

| Operation | Arguments |
| --- | --- |
| `index` | `roots` (list of directories), `full` (bool) |
| `refresh` | `root`, `name` |
| `repos`, `status` | optional `repo` |
| `find_files` | `path` |
| `find` | `query`, `limit` |
| `resolve`, `def` | `symbol` |
| `refs` | `symbol`, optional `kind`, `limit` |
| `callers`, `callees` | `symbol`, `depth` |
| `path` | `from`, `to`, `depth` |
| `impact` | `target`, `depth`, `limit` |
| `graph` | optional `repo` |

All but `graph` are the engine's own queries. After `index` and `refresh`
the library also resolves TypeScript and JavaScript imports written through a
path alias of the nearest `tsconfig.json` or `jsconfig.json` (`src/tsalias.rs`):
it rewrites such an import's specifier in the store to the relative path of the
file the alias names, keeps the original in the edge's `extra` as `specifier`,
and runs the engine's resolver again. Their result adds `path_alias_imports`,
the number of imports rewritten. `graph` returns everything the engine holds:

- `repos`: `{id, name, root}`.
- `nodes`: files `{id: "f:<n>", kind: "file", repo, path, lang, start_line, end_line}`
  and symbols `{id: "s:<n>", kind, repo, file, path, parent, name, qname,
  start_line, end_line, exported}`. Paths are relative to the repository root.
- `edges`: `{id, kind, source, target, name, qualifier, path, line, col,
  confidence}`. `kind` is the engine's (`call`, `ref`, `impl`, `inherit`,
  `import`, `value`); an import's `name` is the specifier as written.
  `source` is the enclosing symbol, or the file for a
  file-level reference; `target` is the resolved symbol, else the resolved file
  for an import, else null.
- `counts`: files, symbols, nodes, edges, and import, non-import and resolved
  edges, which match the engine's `status`.

## Tests

```sh
PRAUKRON_GRAPH_LIB=native/graph/target/release/libpraukron_graph.dylib \
    python3 -I native/graph/tests/test_library.py
```

The test uses the standard library only. It indexes `tests/fixture/shop`,
checks the callers of known functions, and compares the whole-graph export with
the engine's statistics and with the rows of its SQLite store. It indexes
`tests/fixture/tsalias` to check imports through path aliases, and copies of it
without a usable configuration file to check that nothing changes then.

## Third-party code

`THIRD-PARTY-NOTICES.txt` and `sbom.cdx.json` list every crate and grammar the
library compiles in, with its licence. `tools/notices.py` generates both from
`Cargo.lock` and fails on a crate with no licence or one outside its allowed
list; the workflow checks that both files are up to date.
