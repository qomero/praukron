- CI runs the Windows suite as four parallel jobs, the unit suite in three parts
  and the installer suite alone, so the full matrix no longer waits on one long
  Windows job. `scripts/ci_parts.py` divides the suite: every test that one
  discovery finds runs in exactly one part, and a part that runs no test fails.
