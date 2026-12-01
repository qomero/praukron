- Owner responses are archived too. A response in `RESPONSES.md` moves,
  verbatim and with its number, to `archive/<phase>/RESPONSES.md` with the task
  or assumption it answers, once it no longer awaits reconciliation; a response
  that awaits reconciliation, or answers a record that stays, stays. Archived
  numbers count when the next response is numbered, so none repeats. Owner
  verification, `validate`, `explain`, `context`, `retrieve` and the dashboard
  read archived responses, and `restore` returns them in number order, byte for
  byte. Response order is now checked within each file. Only `ADR/` never moves.
