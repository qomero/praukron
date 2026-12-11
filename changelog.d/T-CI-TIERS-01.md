- CI runs in two tiers. A pull request whose code is outside the
  platform-sensitive areas runs one Ubuntu job, the unit and installer suites
  on Python 3.9, instead of the full platform matrix. The full matrix runs on a
  pull request that touches the native library, the dashboard server, SQLite,
  file system or process handling, the installer or CI, on a release pull
  request, on `integration/**` branches and on `main`. A documentation-only
  pull request keeps its one job. `scripts/ci_tier.py` chooses the tier and
  holds the list of areas; `CONTRIBUTING.md` says how pull requests are batched
  on an integration branch and how a failing job is traced to its task.
