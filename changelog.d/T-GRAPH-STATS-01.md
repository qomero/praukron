- The counts that the embedded graph reports after `engine index` and a
  refresh (`symbols`, `edges`, `resolved_edges` and each changed repository's
  `resolve`) now describe the graph after path alias imports are resolved.
  Before, they were taken before that step and left out the calls resolved
  through a path alias, so they could be lower than what `engine status` and
  `engine export` report for the same graph.
