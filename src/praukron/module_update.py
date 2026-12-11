"""Change a module's Notes or Not yet specified in place, under a revision check."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import mutate
from .layout import AUTHORITY_DIR
from .model import Project
from .parse import _fields, _named
from .task_update import _lines, _render

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "minLength": 1, "description": "Module id, e.g. M-EXAMPLE", "examples": ["M-EXAMPLE"]},
        "expectRevision": {"type": "string", "minLength": 16,
                           "description": "16 hex revision of the module section, from the last result or a stale-revision refusal",
                           "examples": ["0123456789abcdef"]},
        "set": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "notes": {"type": "string", "minLength": 1,
                          "description": "The whole Notes text, replacing it; single spaces, no blank line; none clears it",
                          "examples": ["Read the audit before charting."]},
                "notYetSpecified": {"type": "string", "minLength": 1,
                                    "description": "The whole Not yet specified text, replacing it; none clears it",
                                    "examples": ["How exports are versioned."]},
            },
        },
    },
    "required": ["id", "expectRevision", "set"],
}
EXAMPLE = {"id": "M-EXAMPLE", "expectRevision": "0123456789abcdef", "set": {"notes": "Read the audit before charting."}}

SCHEMA["description"] = "\n".join(mutate.GUIDANCE["module.update"])
mutate.SCHEMAS["module.update"] = (SCHEMA, ("set.notes",))

_LABELS = {"notes": "Notes", "notYetSpecified": "Not yet specified"}
_FIELD = re.compile(r"- ([A-Za-z][A-Za-z ]*): ?(.*)")


def _edit(section: bytes, changes: dict[str, str]) -> bytes:
    """Rewrite the named field lines of one module section, or add them after its last field."""
    text = section.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    if re.search(r"\r|\n", text.replace(newline, "")):
        raise mutate.WriteError("mixed-newlines", "the module section mixes line endings")
    lines = text.split(newline)
    for label, value in changes.items():
        starts = [i for i, line in enumerate(lines) if (m := _FIELD.match(line)) and m.group(1).strip() == label]
        if len(starts) > 1:
            raise mutate.WriteError("duplicate-field", f"{label} appears more than once", label.lower())
        block = _render(label, value)
        if starts:
            end = starts[0] + 1
            while end < len(lines) and lines[end].startswith("  ") and lines[end].strip():
                end += 1
            lines[starts[0]:end] = block
            continue
        fields = [i for i, line in enumerate(lines) if _FIELD.match(line)]
        at = fields[-1] + 1 if fields else 1
        while at < len(lines) and lines[at].startswith("  ") and lines[at].strip():
            at += 1
        lines[at:at] = block
    updated = newline.join(lines)
    fields = _fields(updated)
    for label, value in changes.items():
        if fields.get(label) != value:
            raise mutate.WriteError("invalid-value", f"{label} would not read back as given", label.lower())
    return updated.encode("utf-8")


def update(root: Path, payload: dict, *, dry_run: bool = False) -> dict:
    root = root.resolve()
    operation = "module.update"
    stale: dict = {}
    try:
        mutate.validate_payload(payload, SCHEMA)
        module_id, expected, changes = payload["id"], payload["expectRevision"], payload["set"]
        if not re.fullmatch(r"[0-9a-f]{16}", expected):
            raise mutate.WriteError("invalid-value", "expectRevision must be 16 lowercase hex characters",
                                    "expectRevision")
        if not changes:
            raise mutate.WriteError("empty-set", "set must change notes or notYetSpecified", "set")
        edits = {_LABELS[key]: " ".join(_lines(key, value, False)) for key, value in changes.items()}

        def prepare(project: Project) -> mutate.Plan:
            module = project.module(module_id)
            if module is None:
                raise mutate.WriteError("record-not-found", f"no module {module_id}", "id")
            current = mutate.working_section(root, module.source)
            if current.revision != expected:
                stale.update(currentRevision=current.revision,
                             section=current.data.decode("utf-8").rstrip("\r\n"))
                raise mutate.WriteError(
                    "stale-revision", f"{module_id} changed: expected revision {expected}, current "
                    f"{current.revision}; retry with currentRevision", "expectRevision")
            now = {"Notes": module.notes, "Not yet specified": module.unspecified}
            if all(_named(value) == now[label] for label, value in edits.items()):
                raise mutate.WriteError("no-change", "the update would change nothing")
            path = root / AUTHORITY_DIR / module.source.file
            data = mutate.read_bytes(path)
            located = mutate.section(data, module.source.anchor)
            start, end = located.span
            return mutate.Plan({path: data[:start] + _edit(located.data, edits) + data[end:]}, module_id,
                               f"{module.source.file}#{module.source.anchor}")

        result = mutate.transaction(root, operation, prepare, dry_run=dry_run)
    except mutate.WriteError as error:
        return mutate.refusal(operation, error)
    if stale and not result.get("ok", True) and result.get("error", {}).get("code") == "stale-revision":
        result["error"].update(stale)
    return result


def command(root: Path, args) -> int:
    if args.schema:
        result = {"schema": SCHEMA, "example": EXAMPLE}
    else:
        try:
            result = update(root, mutate.load_payload(args.input, SCHEMA), dry_run=args.dry_run)
        except mutate.WriteError as error:
            result = mutate.refusal("module.update", error)
    print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return 0 if result.get("ok", args.schema) else 1
