- `praukron engine overlap [--json]` reports overlapping work between WIP
  tasks as information: a direct file overlap or direct symbol overlap names
  both tasks, from planned and observed references, and where the graph index
  can be read a potential dependency overlap, labelled `derived`, names two
  tasks when one resolved edge links code each references. Without an index
  the direct overlaps are still reported and dependency overlap is unknown.
  It reads the index with `sqlite3` alone, never loads the graph library or
  refreshes the index, and refuses, locks or schedules nothing.
