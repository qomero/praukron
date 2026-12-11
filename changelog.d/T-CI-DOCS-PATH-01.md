- A pull request that changes documentation only (Markdown, files under
  `docs/` or `changelog.d/`, never `AGENTS.md` or the guidance the installer
  delivers) now runs one CI job on Ubuntu, the unit suite and a check that
  every relative link in the changed files resolves, instead of the full
  platform matrix. Every other pull request, and every push to `main`, runs
  the full matrix as before. `scripts/ci_docs.py` classifies the changed
  files and checks the links, with the standard library only.
