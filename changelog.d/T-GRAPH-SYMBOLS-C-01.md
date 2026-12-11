- With the optional graph library present, a task's close now also records
  the changed functions, methods, classes, structs, unions, enums and type
  aliases of C (`.c`, `.h`) and C++ (`.cc`, `.cpp`, `.cxx`, `.hpp`, `.hh`,
  `.hxx`) files, by the same rules, limits and unresolved reasons as the
  other outlined languages. The library's outline (`praukron_graph_outline`)
  reads both languages; a `.h` file is read as C. Namespaces keep `::` and a
  method is joined to its class with `.` (`billing::Ledger.post`), whether it
  is defined in its class or outside it (`void billing::Ledger::post()`).
  Overloads, and a method declared in its class and defined outside it, are
  one symbol whose range spans every definition. Without the library the
  capture is unchanged.
