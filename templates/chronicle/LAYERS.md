# Architecture layers

The layers of this project's architecture, as the project names them. The
owner or an agent records them here, by hand, when the project wants its own
layering; this file is optional, and without a layer in it the architecture
map derives its layers from the imports of the graph index and says so.

Format:

    ## L-ENTRY: Entry points
    - Order: 1
    - Paths: src/app/cli.py, src/app/server.py

    ## L-CORE: Core
    - Order: 2
    - Paths: src/app/core/, src/app/*_service.py

`Order` is a whole number; 1 is the top layer, and a layer is meant to depend
only on layers with a larger order. No two layers share one. `Paths` are
repository-relative: a path with no `*`, `?` or `[` claims that file or
everything under that directory; any other is a pattern over the whole path,
in which `*` also crosses `/`. A file no layer claims is shown as unassigned.

`praukron validate` warns when two layers claim the same file (the first in
order keeps it) and when a path matches no file. `praukron engine layers`
and the dashboard draw the map. The map is derived from the graph index and is
never authority. A dependency from a lower layer to a higher one, or a cycle
between layers, is marked with the files and lines that cause it: a finding
to read, not a verdict. It is never a validate error and never blocks a write.

No layers recorded yet.
