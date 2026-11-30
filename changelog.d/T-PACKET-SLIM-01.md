- Packets: a task packet (`praukron context <task>`, every `--role`) and
  `praukron retrieve "handoff"` now carry the newest handoff section in full,
  each older section of `HANDOFF.md` by its heading only, and one line saying
  how to read an older one: `praukron retrieve "handoff <its heading>"` returns
  that section in full, and `praukron retrieve "whole handoff"` the whole file.
  The newest section is the first, as a handoff is written newest on top. A
  handoff with one section or no `## ` heading is carried as before, and
  `HANDOFF.md` itself is unchanged. On this repository one task packet falls
  from 92,042 to 11,849 characters.
- Guidance: the coordinator's rules move word for word from `AGENTS.md` to a new
  installed workflow, `.praukron/commands/praukron-coordinate.md`
  (`/praukron-coordinate`, with Claude Code, OpenCode and Codex entries).
  `AGENTS.md` keeps a short pointer and every write payload example; its
  Praukron block falls from 13,607 to 12,918 bytes. Installing or upgrading
  adds the new file and the shorter block.
