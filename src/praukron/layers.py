"""The layers of a project's architecture, and the map drawn by them.

A project may record its layers in `LAYERS.md` in the chronicle: each layer a
name, an order and the paths that belong to it. Order 1 is the top layer
(entry points, say); a layer is meant to depend only on layers with a larger
order. Without the record, or with a record that holds no layer, the layers
are derived from the resolved imports of the graph index, and the map says so.

`praukron engine layers` and the dashboard draw the map. It is derived output,
never authority: it groups the indexed code under the layer names in order,
counts the imports between layers, and marks a dependency from a lower layer
to a higher one, or a cycle between layers, with the files and lines that
cause it. Such a mark is a finding for a reader to judge, never a validate
error, and it never blocks a write. Validate only checks the record itself:
a path two layers claim, and a path that matches nothing, are warnings.

Paths, as written in `Paths:`:

- a path with no `*`, `?` or `[` claims that file, or everything under that
  directory: `src/app` claims `src/app/main.py`;
- any other path is a pattern over the whole repository-relative path, in
  which `*` also crosses `/`: `src/*/views.py`, `tests/*`;
- a file two layers claim belongs to the first in order, and validate warns.

Derived layers: files are grouped into parts by their directory. Parts that
import each other, directly or through other parts, form one group, and that
cycle is a finding. A group's layer is the longest chain of imports below it;
the top layer is the one with the longest chain. The layers are named
`Layer 1`, `Layer 2` and so on, from the top.

Imports are the edges the engine resolved, read with `sqlite3` as
`engine map` reads them. An import the engine resolved only to a package's
`__init__.py` (`from . import a, b`) counts as an import of the modules it
binds when the index holds them; its source is then `binding`, else `engine`.

Standard library only.
"""

from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from . import layout
from .model import Finding, Layer, Project

RECORD = "LAYERS.md"
RECORDED = "recorded"
DERIVED = "derived"
UNASSIGNED = "unassigned"
NOTE = ("Derived from the graph index, never authority. A dependency against the order "
        "is a finding to read, not a verdict.")

_WILD = set("*?[")
# Directories never walked when looking for the files a path claims.
_SKIP = {".git"}


def index_path(root: Path) -> Path:
    """The graph index, the file `engine.index_path` names, without importing
    the engine module: only `praukron engine` loads it."""
    return root / layout.HOME_DIR / "engine" / "graph.db"


# Paths ----------------------------------------------------------------------


def _clean(pattern: str) -> str:
    text = pattern.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text.rstrip("/")


def claims(pattern: str, path: str) -> bool:
    """Whether a path or pattern of `Paths:` claims a repository-relative file."""
    pattern = _clean(pattern)
    if not pattern:
        return False
    if not _WILD & set(pattern):
        return path == pattern or path.startswith(pattern + "/")
    return fnmatch.fnmatchcase(path, pattern)


def ordered(layers: Iterable[Layer]) -> List[Layer]:
    """Layers top first: by order, then by id; a layer with no valid order last."""
    return sorted(layers, key=lambda layer: (layer.rank is None, layer.rank or 0, layer.id))


def layer_of(layers: List[Layer], path: str) -> Optional[Layer]:
    """The first layer in order that claims the path, or None: unassigned."""
    for layer in layers:
        if any(claims(pattern, path) for pattern in layer.paths):
            return layer
    return None


def _base(pattern: str) -> str:
    """The directory a pattern can only match under: the parts before a wildcard."""
    parts: List[str] = []
    for part in _clean(pattern).split("/"):
        if _WILD & set(part):
            break
        parts.append(part)
    return "/".join(parts)


def working_files(root: Path, patterns: Iterable[str]) -> List[str]:
    """Files in the working tree that any of the patterns could claim,
    repository relative with `/`, found by walking only below each pattern's
    fixed directory."""
    bases = sorted({_base(p) for p in patterns if _clean(p)})
    # A base under another base is walked with it.
    kept = [b for b in bases if not any(o != b and (o == "" or b.startswith(o + "/")) for o in bases)]
    found: Set[str] = set()
    for base in kept:
        start = root / base if base else root
        if start.is_file():
            found.add(base)
            continue
        if not start.is_dir():
            continue
        for directory, subdirectories, files in os.walk(start):
            subdirectories[:] = sorted(d for d in subdirectories if d not in _SKIP)
            relative = Path(directory).relative_to(root).as_posix()
            for name in files:
                found.add(name if relative == "." else f"{relative}/{name}")
    return sorted(found)


# Validation -----------------------------------------------------------------


def findings(project: Project) -> List[Finding]:
    """Validate's checks of LAYERS.md. Errors for a malformed layer; warnings
    for a path two layers claim and for a path that matches no file. What the
    code does against the layers is never checked here."""
    found: List[Finding] = []
    if not project.layers:
        return found
    seen: Dict[str, Layer] = {}
    orders: Dict[int, str] = {}
    for layer in project.layers:
        where = f"{layer.source.file}#{layer.id}"
        if layer.id in seen:
            found.append(Finding("error", "duplicate-layer", f"layer {layer.id} is defined more than once", where))
        seen.setdefault(layer.id, layer)
        if layer.rank is None:
            found.append(Finding("error", "invalid-layer-order",
                                 f"layer {layer.id} needs an Order that is a whole number of 1 or more, "
                                 f"not '{layer.order or ''}'", where))
        elif layer.rank in orders and orders[layer.rank] != layer.id:
            found.append(Finding("error", "duplicate-layer-order",
                                 f"layer {layer.id} has Order {layer.rank}, as {orders[layer.rank]} has", where))
        else:
            orders.setdefault(layer.rank, layer.id)
        if not layer.paths:
            found.append(Finding("error", "layer-without-paths", f"layer {layer.id} names no Paths", where))
    root = Path(project.root)
    patterns = [p for layer in project.layers for p in layer.paths]
    files = working_files(root, patterns)
    claimed: Dict[Tuple[str, str], List[str]] = {}
    for layer in project.layers:
        for pattern in layer.paths:
            claimed[(layer.id, pattern)] = [f for f in files if claims(pattern, f)]
    for layer in project.layers:
        where = f"{layer.source.file}#{layer.id}"
        for pattern in layer.paths:
            if not claimed[(layer.id, pattern)]:
                found.append(Finding("warning", "layer-path-unmatched",
                                     f"layer {layer.id} claims {pattern}, which matches no file", where))
    # One warning per pair of paths in two layers that claim the same files.
    keys = list(claimed)
    for i, (first, first_pattern) in enumerate(keys):
        for second, second_pattern in keys[i + 1:]:
            if first == second:
                continue
            both = sorted(set(claimed[(first, first_pattern)]) & set(claimed[(second, second_pattern)]))
            if not both and _clean(first_pattern) != _clean(second_pattern):
                continue
            example = both[0] if both else _clean(first_pattern)
            more = f" and {len(both) - 1} more" if len(both) > 1 else ""
            found.append(Finding(
                "warning", "layer-path-claimed-twice",
                f"{example}{more} is claimed by layer {first} ({first_pattern}) and by layer {second} "
                f"({second_pattern}); the first in order keeps it",
                f"{project.layers[0].source.file}#{second}"))
    return found


# The map --------------------------------------------------------------------


def _part(path: str) -> str:
    parent = PurePosixPath(path).parent.as_posix()
    return "." if parent in ("", ".") else parent


def _imports(index: Any) -> Tuple[Dict[int, str], List[Tuple[str, int, str, str]]]:
    """Indexed files by id, and resolved imports between files as
    (importing file, line, imported file, source)."""
    conn = index._conn
    ids = tuple(index._repo_ids) or (-1,)
    marks = ",".join("?" * len(ids))
    files = dict(conn.execute(f"SELECT id, path FROM files WHERE repo_id IN ({marks})", ids).fetchall())
    by_path = {path: file_id for file_id, path in files.items()}
    rows = conn.execute(
        "SELECT e.file_id, e.line, COALESCE(e.to_file, s.file_id), e.extra FROM edges e "
        "LEFT JOIN symbols s ON s.id = e.to_symbol "
        f"WHERE e.kind = 'import' AND e.file_id IN (SELECT id FROM files WHERE repo_id IN ({marks})) "
        "AND (e.to_file IS NOT NULL OR e.to_symbol IS NOT NULL) ORDER BY e.id", ids).fetchall()
    found: List[Tuple[str, int, str, str]] = []
    for file_id, line, target_id, extra in rows:
        origin, target = files.get(file_id), files.get(target_id)
        if origin is None or target is None:
            continue
        targets = [(target, "engine")]
        if PurePosixPath(target).name == "__init__.py":
            bound = _bound_modules(target, extra, by_path)
            if bound:
                targets = [(module, "binding") for module in bound]
        for imported, source in targets:
            if imported != origin:
                found.append((origin, int(line or 0), imported, source))
    return files, found


def _bound_modules(package: str, extra: Optional[str], by_path: Dict[str, int]) -> List[str]:
    """The modules of a package an import binds by name, where the index holds them."""
    try:
        bindings = (json.loads(extra) if extra else {}).get("bindings") or []
    except (ValueError, AttributeError):
        return []
    directory = PurePosixPath(package).parent.as_posix()
    found: List[str] = []
    for binding in bindings:
        name = binding.get("name") if isinstance(binding, dict) else None
        if not name or not str(name).isidentifier():
            continue
        for candidate in (f"{directory}/{name}.py", f"{directory}/{name}/__init__.py"):
            if candidate in by_path and candidate not in found:
                found.append(candidate)
                break
    return found


def _components(nodes: List[str], edges: Dict[str, Set[str]]) -> List[List[str]]:
    """Strongly connected components, each sorted, iteratively (Tarjan)."""
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    result: List[List[str]] = []
    counter = 0
    for start in nodes:
        if start in index:
            continue
        work = [(start, iter(sorted(edges.get(start, ()))))]
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(edges.get(child, ())))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index[child])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                group = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    group.append(member)
                    if member == node:
                        break
                result.append(sorted(group))
    return result


def _parts(paths: Iterable[str]) -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for path in paths:
        counts[_part(path)] = counts.get(_part(path), 0) + 1
    return [{"path": part, "files": counts[part]} for part in sorted(counts)]


def _edge(origin: str, line: int, target: str, source: str) -> Dict[str, Any]:
    return {"from": origin, "line": line, "to": target, "source": source}


def _recorded(layers: List[Layer], paths: List[str], imports: List[Tuple[str, int, str, str]]) -> Dict[str, Any]:
    layers = ordered(layers)
    owner = {path: layer_of(layers, path) for path in paths}
    lanes = []
    for layer in layers:
        mine = [p for p in paths if owner[p] is layer]
        lanes.append({"id": layer.id, "name": layer.name, "order": layer.rank, "paths": list(layer.paths),
                      "files": len(mine), "parts": _parts(mine)})
    rest = [p for p in paths if owner[p] is None]
    rank = {layer.id: position for position, layer in enumerate(layers)}
    pairs: Dict[Tuple[str, str], List[Tuple[str, int, str, str]]] = {}
    for item in imports:
        source, target = owner.get(item[0]), owner.get(item[2])
        first = source.id if source else UNASSIGNED
        second = target.id if target else UNASSIGNED
        if first != second:
            pairs.setdefault((first, second), []).append(item)
    dependencies = []
    found: List[Dict[str, Any]] = []
    for (first, second), items in sorted(pairs.items(), key=lambda kv: (rank.get(kv[0][0], len(rank)),
                                                                        rank.get(kv[0][1], len(rank)), kv[0])):
        against = first in rank and second in rank and rank[first] > rank[second]
        dependencies.append({"from": first, "to": second, "count": len(items), "against": against})
        if against:
            found.append({"kind": "upward", "layers": [first, second],
                          "edges": [_edge(*item) for item in items]})
    graph: Dict[str, Set[str]] = {}
    for first, second in pairs:
        if first in rank and second in rank:
            graph.setdefault(first, set()).add(second)
    for group in _components([layer.id for layer in layers], graph):
        if len(group) < 2:
            continue
        members = set(group)
        edges = [_edge(*item) for (first, second), items in sorted(pairs.items())
                 if first in members and second in members for item in items]
        found.append({"kind": "cycle", "layers": sorted(group, key=lambda i: rank[i]), "edges": edges})
    return {"lanes": lanes, "unassigned": {"files": len(rest), "parts": _parts(rest)},
            "dependencies": dependencies, "findings": found}


def _derived(paths: List[str], imports: List[Tuple[str, int, str, str]]) -> Dict[str, Any]:
    parts = sorted({_part(p) for p in paths})
    pairs: Dict[Tuple[str, str], List[Tuple[str, int, str, str]]] = {}
    for item in imports:
        first, second = _part(item[0]), _part(item[2])
        if first != second:
            pairs.setdefault((first, second), []).append(item)
    graph: Dict[str, Set[str]] = {}
    for first, second in pairs:
        graph.setdefault(first, set()).add(second)
    groups = _components(parts, graph)
    group_of = {part: number for number, group in enumerate(groups) for part in group}
    below: Dict[int, Set[int]] = {}
    for first, second in pairs:
        if group_of[first] != group_of[second]:
            below.setdefault(group_of[first], set()).add(group_of[second])
    height: Dict[int, int] = {}
    # Tarjan returns components in reverse topological order: below first.
    for number in range(len(groups)):
        height[number] = 1 + max((height[g] for g in below.get(number, ())), default=-1)
    levels = sorted({h for h in height.values()}, reverse=True)
    level_of = {h: position for position, h in enumerate(levels)}
    lane_of = {part: level_of[height[group_of[part]]] for part in parts}
    lanes = []
    for position in range(len(levels)):
        mine = [p for p in paths if lane_of[_part(p)] == position]
        lanes.append({"id": f"layer-{position + 1}", "name": f"Layer {position + 1}", "order": position + 1,
                      "paths": [part for part in parts if lane_of[part] == position],
                      "files": len(mine), "parts": _parts(mine)})
    counted: Dict[Tuple[str, str], int] = {}
    for (first, second), items in pairs.items():
        key = (f"layer-{lane_of[first] + 1}", f"layer-{lane_of[second] + 1}")
        if key[0] != key[1]:
            counted[key] = counted.get(key, 0) + len(items)
    dependencies = [{"from": first, "to": second, "count": count, "against": False}
                    for (first, second), count in sorted(counted.items())]
    found = []
    for group in groups:
        if len(group) < 2:
            continue
        members = set(group)
        found.append({"kind": "cycle", "layers": [f"layer-{lane_of[group[0]] + 1}"], "parts": group,
                      "edges": [_edge(*item) for (first, second), items in sorted(pairs.items())
                                if first in members and second in members for item in items]})
    return {"lanes": lanes, "unassigned": {"files": 0, "parts": []},
            "dependencies": dependencies, "findings": found}


def architecture(project: Project, root: Path, db: Path) -> Dict[str, Any]:
    """The architecture map: `praukron engine layers` and the dashboard view.

    `db` is the graph index; without a readable one the recorded layers are
    listed with no code, and none are derived."""
    from . import codemap

    recorded = bool(project.layers)
    result: Dict[str, Any] = {
        "layers": RECORDED if recorded else DERIVED,
        "record": f"{RECORD}" if recorded else None,
        "note": NOTE,
    }
    index = None
    graph: Dict[str, Any] = {"present": False, "index": codemap._relative(root, db)}
    if not db.is_file():
        graph["reason"] = f"no graph index at {graph['index']}; run `praukron engine index`"
    else:
        try:
            index = codemap.Index(db, root)
            graph = {**graph, **index.summary()}
        except codemap.IndexUnreadable as error:
            graph["reason"] = str(error)
    result["graph"] = graph
    try:
        if index is None:
            paths: List[str] = []
            imports: List[Tuple[str, int, str, str]] = []
        else:
            files, imports = _imports(index)
            paths = sorted(set(files.values()))
    finally:
        if index is not None:
            index.close()
    result.update(_recorded(project.layers, paths, imports) if recorded else _derived(paths, imports))
    return result


def render(result: Dict[str, Any]) -> str:
    recorded = result["layers"] == RECORDED
    lines = ["Architecture map: layers " + (f"recorded in {result['record']}" if recorded
                                            else "derived from imports")]
    graph = result["graph"]
    if graph.get("present"):
        lines.append(f"Index: {graph['index']}, indexed {graph.get('indexedAt') or 'at an unknown time'}")
    else:
        lines.append(f"Index: none ({graph.get('reason', 'absent')})")
    lines.append(result["note"])
    lines.append("")
    names = {lane["id"]: lane["name"] for lane in result["lanes"]}
    names[UNASSIGNED] = "unassigned"
    for lane in result["lanes"]:
        head = f"{lane['order']}. {lane['name']}" + (f" ({lane['id']})" if recorded else "")
        lines.append(f"{head}: {lane['files']} files")
        for part in lane["parts"]:
            lines.append(f"   {part['path']} ({part['files']})")
    if recorded or result["unassigned"]["files"]:
        lines.append(f"Unassigned: {result['unassigned']['files']} files")
        for part in result["unassigned"]["parts"]:
            lines.append(f"   {part['path']} ({part['files']})")
    lines.append("")
    lines.append("Dependencies between layers:" if result["dependencies"] else "Dependencies between layers: none")
    for dependency in result["dependencies"]:
        mark = "  against the order" if dependency["against"] else ""
        lines.append(f"   {names.get(dependency['from'], dependency['from'])} -> "
                     f"{names.get(dependency['to'], dependency['to'])}: {dependency['count']}{mark}")
    lines.append("")
    if not result["findings"]:
        lines.append("Findings: none")
    else:
        lines.append(f"Findings ({len(result['findings'])}, to read, not verdicts):")
    for finding in result["findings"]:
        layers = [names.get(i, i) for i in finding["layers"]]
        if finding["kind"] == "upward":
            lines.append(f"   {layers[0]} depends on {layers[1]}, a higher layer:")
        elif "parts" in finding:
            lines.append(f"   cycle between {', '.join(finding['parts'])}:")
        else:
            lines.append(f"   cycle between {', '.join(layers)}:")
        for edge in finding["edges"]:
            lines.append(f"      {edge['from']}:{edge['line']} -> {edge['to']}"
                         + (" (binding)" if edge["source"] == "binding" else ""))
    return "\n".join(lines) + "\n"
