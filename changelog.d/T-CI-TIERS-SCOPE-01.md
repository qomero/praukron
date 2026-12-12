- A pull request that changes only the scope comparison
  (`src/praukron/scope_compare.py` and its test) gets the light CI tier.
  `scripts/ci_tier.py` now names the four scope test modules that run Git
  instead of every `tests/test_scope*.py`, and a test fails when a new scope
  test module is in neither list.
