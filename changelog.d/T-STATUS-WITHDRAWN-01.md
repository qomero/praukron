- A task can now be `WITHDRAWN`: work a decision withdrew or superseded on
  purpose, which will never be done. It names the decision in `- Withdrawn by:`,
  and `validate` refuses the status without one. A withdrawn task counts as
  neither open nor done: it leaves ready, blocked, late, the critical path and
  every progress figure; `status` lists it on its own line; the dashboard draws
  it as a faint dashed ring. A task that depended on it stays blocked and says
  the dependency was withdrawn, and by which decision. `task update` sets it
  with `set.withdrawnBy`. A chronicle without a withdrawn task reads exactly as
  before.
