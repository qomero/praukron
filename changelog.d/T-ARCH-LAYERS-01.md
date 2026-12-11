- A project can name the layers of its architecture in an optional
  `LAYERS.md` in the chronicle: one `## L-<id>: <name>` section per layer
  with `Order:` (1 is the top) and `Paths:` (files, directories or patterns).
  A new installation adds the file with no layer in it; an upgrade neither
  adds nor replaces it.
  `validate` warns about a path two layers claim and a path that matches no
  file; a malformed layer is an error of the record.
- `praukron engine layers` and a new Architecture map section in the
  dashboard's Audit › Records draw the indexed code by those layers, in
  order, with the paths no layer claims as unassigned, or by layers derived
  from imports when none are recorded, and say which. A dependency from a
  lower layer to a higher one, or a cycle between layers, is listed with the
  files and lines that cause it, as a finding to read: never a validate error
  and never a block on a write. The map is derived and never authority.
