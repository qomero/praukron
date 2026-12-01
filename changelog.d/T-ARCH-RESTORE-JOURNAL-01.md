- `praukron archive restore` no longer refuses a journal that is not in date
  order. An entry written after later-dated ones was placed back by date, so the
  restored journal differed from the original and the read-back refused with
  "the journal order read back differently after the move". Entries now return
  to the place they stood: `archive/JOURNAL.order.json` records headings in
  file order across the working and archived journals, and placement follows
  it, so an apply followed by a restore gives back the journal byte for byte.
  When that recorded order cannot hold, placement falls back to date order and
  the read-back still refuses a restore it cannot reproduce exactly.
