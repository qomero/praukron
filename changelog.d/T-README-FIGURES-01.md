- The README states no version and no count of tests by hand any more
  (issue 143). A badge reads the version from GitHub Releases, a CI badge
  links to the runs on `main`, and each run of the unit suite writes the
  version from `VERSION` and the number of tests it ran into its summary and
  a notice. A new test, `tests/test_docs_figures.py`, fails when a count of
  tests or a present version is written into `README.md`, `CONTRIBUTING.md` or
  `docs/` again, and when the CI step that publishes them is removed; the
  test that required the README to name `VERSION` now requires it to name no
  present version and to link to the release marked *Latest*. Measured claims
  whose raw output is not published (the two-agent audit, the continuity
  pilots, the write benchmarks, the session token study, the graph engine's
  resolution figures) now say in place that they are self-reported. The README
  and the guide no longer state a count of write commands that had gone stale.
