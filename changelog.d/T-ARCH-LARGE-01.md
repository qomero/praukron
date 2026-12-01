- `praukron archive` now reaches the files that grew without end. A task's
  `CLOSED` briefs (`COORDINATION.md`) and its code references (`CODE.md`) move
  with it to `archive/<phase>/`, verbatim, under the same plan, digest,
  transaction, read-back, recovery and immutability rules; conventions never
  move, and an `ACTIVE` brief still keeps its task in place. Every apply also
  moves every `HANDOFF.md` section but the newest, in order, to the archive of
  the phase it names; `archive/HANDOFF.order.json` records the newest-first
  order of all sections so `restore`, in any order of phases, puts them back
  where they were. Packets, `retrieve` (including `"handoff <heading>"` and
  `"whole handoff"`), `refs`, `engine map`, validation and the dashboard read
  the archived records. `validate` reports a convention or an `ACTIVE` brief
  found in an archive (`archived-convention`, `archived-active-brief`).
- `status` and the generated `INDEX.md` (`## Archive due`) now say when
  archiving is due: each record file over 262,144 bytes
  (`archive.NOTICE_BYTES`) from which a plan would move a record, with its
  size, the phases and the `archive plan` command. It is a notice only; nothing
  moves without the owner's `archive apply`. It costs one `stat` per record
  file below the threshold and one in-memory plan per phase above it.
