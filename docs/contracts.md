# Done is a contract

Acceptance contracts, the arbitration order, and what Praukron refuses to make up. This text was part of the [README](../README.md).

## Done is a contract, not an opinion

A task is not done because someone says it is done. It is done when every
mandatory criterion of its contract holds and its evidence is recorded.

Each criterion is written as Given / When / Then, carries an evidence class
(`TEST`, `MUTATION`, `INSPECTION`, `RUNTIME`, `MANUAL`), and holds a state. A
contract freezes the moment its task starts. Changing it afterwards takes an
Acceptance Change Request, not a quiet edit — and a reviewer's preference is not
an acceptance criterion.

Completion and confidence stay separate. A task can be `DONE` and still be
`UNTESTED`; only a named human may record `HUMAN_VERIFIED`, and only against
manual evidence, or by confirming a grilling ticket at a terminal, which is the
owner's verification of that decision. An agent the owner has granted `verify` may verify an owner
task it did not build; that is `DELEGATE_VERIFIED`, shown and counted apart.

<p align="center">
  <img src="assets/dashboard-contract.png" alt="Task T-BILL-03, Issue credit notes, selected on the lanes with its decision ADR-003 linked below; the side panel shows it WIP and untested, its done dependency, the task it blocks, three acceptance criteria marked pass, fail and not run, its acceptance obstacle and its operational events." width="900">
</p>

<p align="center"><em>Select any task and the side panel shows its contract, its criteria, and the evidence behind each one.<br>
One criterion passes, one fails, one has not run — so the task cannot close, and the panel says why. Further down are the files and symbols the task plans to touch.</em></p>

That last part matters more than it looks. When two people — or two agents —
disagree about whether something is finished, the contract makes the
disagreement **decidable** instead of an argument. Praukron ships an explicit
arbitration order: product authority, then the contract, then invariants, then
accepted decisions, then reproducible evidence, then existing convention, and
only last, reviewer preference.

Taken together, that is as much governance as Praukron has, and it is deliberately
small: decisions are explicit and dated, dependencies are visible, completion has
conditions agreed in advance, conflicting evidence can be surfaced and settled by
a stated order — and no single participant owns the project's context.

### What it refuses to make up

A project tool that invents numbers is worse than no tool. Praukron reports a
duration only when someone recorded one, a date only when someone set one, and
`UNKNOWN` the rest of the time. Dependency ordering and calendar scheduling are
deliberately kept in separate views so one never quietly becomes the other.

Completion is also kept apart from confidence. The validation table counts how
strongly each finished task is actually backed, which is a different question
from whether it is done.

<p align="center">
  <img src="assets/dashboard-views.png" alt="Work's Views tab with Critical path, Phases, Gates and Calendar Gantt: the critical path drawn natively as four boxes, T-BILL-03 WIP then T-BILL-04, T-BILL-05 and T-BILL-06 to do, above a closed Mermaid source disclosure and a schedule note that no task carries schedule metadata." width="900">
</p>

<p align="center"><em>Beside the lanes, force and 3D views, four views draw offline: critical path, phases, gates and calendar Gantt.<br>
Each drawing keeps its Mermaid source beside it. Calendar bars use recorded schedules only.</em></p>
