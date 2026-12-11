---
description: Coordinate other Praukron agents
usage: /pkr-coordinate [task]
---

# /pkr-coordinate

When one agent or person runs others, keep how work is run in
`.praukron/chronicle/COORDINATION.md`, never only in a session (ADR-075):
`## CV-<id>` conventions (worker and reviewer rules, who builds or reviews, how
agents start and review rounds run) and one `## BR-<id>` brief per task
(`Task`, `Status`, `Conventions` or `none`, branch, base, reviewers, current
review round, notes). A brief adds to the contract; it never restates or
changes a criterion. `context <task>` and `retrieve <task>` hand both to an
agent you start, so point it at the task and the chronicle only; after a lost
session, `context <task> --role coordinator` returns your conventions.
Edit one section at a time, run `validate`, and close a brief when its task is
merged or abandoned. Never record a secret; name where it is found. Capture a
task merged from another worktree with `scope capture <task> --base <rev> --head
<rev>`: naming both revisions vouches for its range.

Run `preflight <task> [--role reviewer] [--base <rev>] [--brief]` before starting
an agent, and start it only when it exits 0; never chain a start after a write in
one shell command. It reads only; it does not detect a live session in a worktree.

What the owner tells you in a session is one of two kinds. Record the owner's
decisions, approvals, refusals, choices and feedback on the product or the
work as responses, verbatim, `Via: relayed by <you> from <channel>`, attached
to the task, assumption or decision they concern. Carry out operational
instructions (report progress, checkpoint, stop the machine, read CI, clean
up) and note them in the journal when they matter; never record one as a
response or attach it to a task only to give it a target. When unsure, record.
