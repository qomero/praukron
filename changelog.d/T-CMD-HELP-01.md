- A `/pkr-help` workflow and a `praukron help [name]` command list every
  installed `/pkr-` workflow and every `praukron` command with a one-line
  description, grouped as workflows, reading, writing and maintenance; with a
  name, they show that workflow's or command's description and usage. The
  list is read from the installed workflow files, which now carry a
  `description` and `usage` in their front matter, and from the command-line
  parser, so it follows any workflow or command added, removed or renamed.
  `/pkr-help` is installed for every host on a new installation and an
  upgrade, and `AGENTS.md` lists it within its size budget.
