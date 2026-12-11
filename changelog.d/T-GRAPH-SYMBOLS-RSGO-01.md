- With the optional graph library present, a task's close now also records
  the changed functions, methods, structs, enums, traits, interfaces and type
  aliases of Rust (`.rs`) and Go (`.go`) files, by the same rules, limits and
  unresolved reasons as TypeScript. The library's outline
  (`praukron_graph_outline`) reads both languages. A Go method is named
  `Receiver.method`; a Rust method `Type.method` after its `impl` block's
  type, trait `impl`s included, or `Trait.method` when a trait declares it,
  with Rust modules kept as `module::Item`. Without the library the capture
  is unchanged.
