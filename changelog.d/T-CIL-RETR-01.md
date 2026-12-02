- `praukron retrieve` answers a question in ordinary words: it matches task
  titles, decision titles, acceptance criteria and assumptions, loads the
  records that match, and lists them under `FOUND` (JSON `found`) with the
  files and symbols they reference. Results are ranked exact identifier,
  verified, at the current revision, active, governance, then historical and
  indirect, deterministically; tests are kept and labelled `test`. Standard
  library only, bounded to 25 results.
