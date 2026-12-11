"""Write the working handoff as one section; roll the older ones into the archive.

`praukron handoff set` puts a new `## CHECKPOINT <date time>: <title>` section
on top of HANDOFF.md and moves every older working section, verbatim, to
`archive/P-NONE/HANDOFF.md` through the archive's own handoff rule. Any agent
may run it: it needs no phase and no owner step, and it moves handoff
sections and nothing else.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

from . import analytics, archive, mutate
from .layout import AUTHORITY_DIR
from .model import Project
from .snapshot import Snapshot

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "minLength": 1, "description": "Non-empty, one line",
                  "examples": ["Parser done; tests next"]},
        "body": {"type": "string", "minLength": 1,
                 "description": "The current position, the active task, what is not done and the next action; "
                                "Markdown without level one or two headings",
                 "examples": ["T-1 is WIP. Next: run the tests."]},
        "at": {"type": "string", "description": "YYYY-MM-DD HH:MM for the heading; defaults to the local clock"},
    },
    "required": ["title", "body"],
}
EXAMPLE = {"title": "Parser done; tests next", "body": "T-1 is WIP. Next: run the tests."}
OPERATION = "handoff.set"
FILENAME = "HANDOFF.md"
_PLACEHOLDER = re.compile(r"(?m)^No handoff recorded\.[ \t]*(?:\r?\n)?\Z")

SCHEMA["description"] = "\n".join(mutate.GUIDANCE[OPERATION])
mutate.SCHEMAS[OPERATION] = (SCHEMA, ())


def _time(value: str | None) -> str:
    if value is None:
        return dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}", value):
            raise ValueError
        dt.datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError as error:
        raise mutate.WriteError("invalid-time", "at must be a real time written YYYY-MM-DD HH:MM", "at") from error
    return value


def _with(snapshot: Snapshot, files: dict[str, bytes]) -> Snapshot:
    merged = dict(snapshot.files)
    merged.update(files)
    return replace(snapshot, files=MappingProxyType(merged))


def set_handoff(root: Path, payload: dict, *, dry_run: bool = False) -> dict:
    """Keep one working section: the new one. Older sections move, byte for byte."""
    try:
        mutate.validate_payload(payload, SCHEMA)
        title, body = payload["title"], payload["body"]
        if not title.strip() or len(title.splitlines()) != 1 or title.endswith(("\r", "\n")):
            raise mutate.WriteError("invalid-title", "title must be non-empty and one line", "title")
        body = body.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        if not body.strip():
            raise mutate.WriteError("empty-body", "body must not be empty", "body")
        if re.search(r"(?m)^#{1,2} ", body):
            raise mutate.WriteError("invalid-body", "body may not contain level one or two headings", "body")
        heading = f"CHECKPOINT {_time(payload.get('at'))}: {title}"

        def prepare(project: Project) -> mutate.Plan:
            snapshot = Snapshot.capture(Path(project.root) / AUTHORITY_DIR)
            authority = snapshot.authority
            name = snapshot.resolve(FILENAME)
            original = snapshot.original(FILENAME)
            text = original.decode("utf-8") if original is not None else "# Handoff\n\n"
            newline = "\r\n" if "\r\n" in text else "\n"
            preamble, sections = analytics.handoff_sections(text)
            if not sections:
                # The template's placeholder is not a section; it gives way to the first one.
                preamble = _PLACEHOLDER.sub("", preamble)
                if preamble and not preamble.endswith(newline * 2):
                    preamble += newline if preamble.endswith("\n") else newline * 2
            entry = f"## {heading}\n\n{body}\n\n".replace("\n", newline)
            digest = archive.section_digest(entry)
            if digest in archive.handoff_digests(snapshot):
                raise mutate.WriteError(
                    "duplicate-section", "this section is already in the handoff or its archive", "body")
            older = text[len(preamble):] if sections else ""
            # The new section on top of the working file; the archive's rule
            # then keeps it and moves every section below it.
            staged = _with(snapshot, {name: (preamble + entry + older).encode("utf-8")})
            roll = archive.handoff_roll(Path(project.root), staged)
            working = (preamble + entry).encode("utf-8")
            changes = {authority / name: working}
            for path, data in roll.writes.items():
                if path.resolve() == (authority / name).resolve():
                    if data.encode("utf-8") != working:
                        raise mutate.WriteError("write-failed", "the handoff could not be split as planned")
                    continue
                changes[path] = data.encode("utf-8")
            expected = sorted([*archive.handoff_digests(snapshot), digest])
            planned = _with(snapshot, {p.relative_to(authority).as_posix(): d for p, d in changes.items()})
            if archive.handoff_digests(planned) != expected:
                raise mutate.WriteError("write-failed", "the planned handoff would not keep every section")

            def check() -> None:
                if archive.handoff_digests(Snapshot.capture(authority)) != expected:
                    raise mutate.WriteError("write-failed", "the handoff sections read back differently")

            destination = sorted({c.destination for c in roll.candidates if c.moves})
            return mutate.Plan(changes, heading, f"{FILENAME}#{heading}", rolls_handoff=True, check=check,
                               extra={"moved": len(roll.handoff), "archive": destination[0] if destination else None})

        return _with_example(mutate.transaction(root, OPERATION, prepare, dry_run=dry_run))
    except mutate.WriteError as error:
        return _with_example(mutate.refusal(OPERATION, error))


def _with_example(result: dict) -> dict:
    """Every refusal carries a minimal accepted payload, not only those about its shape."""
    error = result.get("error") if not result.get("ok", True) and not result.get("written") else None
    if isinstance(error, dict) and "example" not in error:
        error["example"] = dict(EXAMPLE)
    return result


def command(root: Path, args) -> int:
    if args.schema:
        result = {"schema": SCHEMA, "example": EXAMPLE}
    else:
        try:
            result = set_handoff(root, mutate.load_payload(args.input, SCHEMA), dry_run=args.dry_run)
        except mutate.WriteError as error:
            result = _with_example(mutate.refusal(OPERATION, error))
    print(json.dumps(result, separators=(",", ":"), ensure_ascii=False))
    return 0 if result.get("ok", args.schema) else 1
