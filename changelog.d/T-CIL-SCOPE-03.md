- Artifact history survives renames and deletions. A captured rename records
  Git's own report (`git diff -M: R087`) in its evidence, and a modified symbol
  of a renamed file records its earlier `path#symbol` in `Was`. `praukron refs`
  on a path or symbol now returns `renamedTo` and `renamedFrom`, each with the
  record, its evidence and revision, and the earlier references; and `deleted`
  with `deletedBy` when the latest observed record deletes the artifact or its
  file. The text output shows the same.
- Identity is never guessed. A capture that deletes one artifact and creates
  another sharing only its name, or deletes and creates symbols in one file or
  under one qualified name (a rename, a move, a split or a merge), keeps them
  as separate records, and each records why identity is not shown in a new
  `Uncertainty:` field. A change to an artifact that another record changed on
  a line of work that is neither an ancestor nor a descendant is recorded the
  same way, and `refs` marks the earlier record with `uncertainWith`.
