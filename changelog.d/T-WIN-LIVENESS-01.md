- On Windows the index state no longer asks whether the indexing process lives
  with `os.kill(pid, 0)`, which there sent a Ctrl+C event to a live process and
  read an ended one as alive, so a stale marker showed the index as indexing for
  ever. It now asks Windows through the standard library (`OpenProcess` and
  `GetExitCodeProcess`) and sends nothing; Linux and macOS behave as before.
- The README now says Linux and macOS are tested automatically on every change
  and Windows is not yet covered by automated tests, and that on Windows you
  install from the release command rather than from a Git checkout that
  converts line endings.
