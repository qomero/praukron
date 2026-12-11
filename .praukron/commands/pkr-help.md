---
description: List every Praukron workflow and command, or describe one
usage: /pkr-help [name]
---

# /pkr-help

Run from the project root:

```sh
.praukron/praukron help
```

It lists every installed `/pkr-` workflow and every `praukron` command, each
with a one-line description, grouped as workflows, reading, writing and
maintenance. With a name, `.praukron/praukron help <name>` shows that one's
description and usage; a workflow is named with or without `/pkr-`, a command
as `praukron` spells it, such as `task` or `engine`.

Show the output to the owner as printed. Do not add to it, shorten it or
describe commands from memory: the list is read from the installed workflow
files and the command-line parser, so it is the one that matches this
installation. If the name is unknown, say so and show the full list.
