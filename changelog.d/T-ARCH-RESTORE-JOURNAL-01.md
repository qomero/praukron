- `praukron archive restore` no longer refuses a journal that is not in date
  order. An entry written after later-dated ones was placed back by date, so the
  restored journal differed from the original and the read-back refused with
  "the journal order read back differently after the move". Entries now return
  to the place they stood: `archive/JOURNAL.order.json` records headings in
  file order across the working and archived journals, and placement follows
  it, so an apply followed by a restore gives back the journal byte for byte.
  When that recorded order cannot hold, placement falls back to date order and
  the read-back still refuses a restore it cannot reproduce exactly.
- `praukron archive restore` now puts returned tasks, contracts and other
  records back where they stood instead of at the end of their file. Each
  apply records, in `archive/RECORDS.order.json`, the order of records in every
  file it changes and any line breaks after a moved record that are not one
  blank line; restore inserts each record before the record that followed it.
  After apply and restore, in either phase order, every working file equals its
  original byte for byte.
