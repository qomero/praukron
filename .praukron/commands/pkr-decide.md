---
description: Record or supersede a Praukron decision
usage: /pkr-decide [decision]
---

# /pkr-decide

Use this workflow as soon as a material project choice is made, accepted, or
acted on; do not wait for `/pkr-decide` to be invoked. Append an ADR as its own
file in `.praukron/chronicle/ADR/`, numbered in sequence, with date, authority, context,
decision, consequences, affected tasks, and any `Supersedes` links. Add it to
`.praukron/chronicle/ADR/README.md`. Never rewrite an earlier ADR, including its original
status. Update affected tasks, contracts, modules, phases, and the compiled views
when the decision changes project work. A decision that moves a task to
another module, or a module to another phase, names both in the ADR, so the
thesis → phase → module → task lineage stays traceable.
