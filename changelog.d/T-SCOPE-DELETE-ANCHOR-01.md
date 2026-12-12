- `compile`, and so every structured write, no longer fails with a `TypeError`
  when a task names a file in `Files:` and the same file is recorded as
  deleted by that task. The scope comparison now reports the deletion:
  unexpected, unless the task also has a planned reference that deletes the
  file.
