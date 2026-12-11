- A `/pkr-dashboard` workflow opens the dashboard from an agent host, installed
  beside the other workflows for Claude Code, OpenCode and Codex on a new
  installation and an upgrade. With no argument the agent runs
  `praukron dashboard --serve --open --port 0` in the background, records the
  server's process, and reports the address with its token, that the server
  listens on 127.0.0.1 only, that the token is not to be shared, and how to
  stop it. `static` writes and opens the page without a server, `stop` stops
  only the server the workflow recorded, and `--lang <code>` is passed to the
  command. `AGENTS.md` lists it within its size budget.
