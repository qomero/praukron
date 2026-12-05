- The README states no version and no count of tests by hand any more
  (issue 143). A CI badge links to the runs on `main`; each run of the unit
  suite writes the version from `VERSION` and the number of tests it ran into
  its summary and a notice, and the README points to the release marked
  *Latest*. A new test, `tests/test_docs_figures.py`, fails when a count of
  tests or a present version is written into `README.md`, `CONTRIBUTING.md` or
  `docs/` again, and when the CI step that publishes them is removed. Measured
  claims whose raw output is not published (the two-agent audit, the
  continuity pilots, the write benchmarks, the session token study, the graph
  engine's resolution figures) now say in place that they are self-reported.
