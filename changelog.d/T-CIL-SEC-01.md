- `refs`, `why`, `engine map` and `engine query` now also refuse a path that
  passes through a directory that is a symbolic link out of the repository
  (`invalid-reference-path`); absolute, `..`, drive and backslash (UNC) paths
  were already refused. A link's own path is still accepted. `engine query`
  with `--source engine` or `--source definitions` now applies the same path
  rule to a path subject. New tests prove the task-code layer refuses paths
  outside the repository, records no content of any file in a capture or a
  reference write, keeps ignored files out of a capture, and hands the graph
  library only the repository root. The documentation now says that the graph
  library reads and indexes every file Git does not ignore and that is not
  hidden, that a file holding a secret is kept out by ignoring it, and that
  handling what CodeGraph sends over the network is the user's.
