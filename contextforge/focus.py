"""Build a self-contained recovery packet from this checkout, without a session cache."""
from __future__ import annotations

import json
from pathlib import Path
import re

from .context import assemble
from .project import active_spec, read_record
from .specs import list_specs


def _references(handoff: str) -> list[str]:
    header = handoff.split("\n## ", 1)[0]
    lines = re.findall(r"^Files:(.*)$", header, re.M)
    if not lines:
        return []
    try:
        files = json.loads(lines[0])
        if len(lines) == 1 and isinstance(files, list) and all(isinstance(f, str) for f in files):
            return files
    except json.JSONDecodeError:
        pass
    raise ValueError("Invalid Files header. Repair .contextforge/handoff.md or save a new handoff.")


def focus(root: Path, query: str, budget: int | None, files: list[str], slug: str | None,
          verification: str) -> dict:
    handoff = read_record(root, "handoff.md")
    current = active_spec(handoff)
    specs = {s["slug"]: s for s in list_specs(root)}
    active = slug if slug is not None else current
    if slug is None:
        labels = re.findall(r"^Active spec:(.*)$", handoff.split("\n## ", 1)[0], re.M)
        if len(labels) > 1 or (labels and not current and labels[0].strip() != "(none)"):
            raise ValueError("Invalid active spec in handoff. Repair it or choose --spec.")
    if active is None and len(specs) > 1:
        raise ValueError("Multiple specs. Choose --spec from: " + ", ".join(specs))
    if active is None and specs:
        active = next(iter(specs))
    if active is not None and active not in specs:
        raise ValueError(f"Unknown spec {active!r}. Check the branch or select --spec from contextforge status.")

    pins = []
    warnings = []
    task = None
    header = ["# Current checkout", f"Spec: {active or '(none)'}", f"Local checks: {verification}"]
    if active:
        spec = specs[active]
        pins.extend(f".contextforge/specs/{active}/{name}.md" for name in ("requirements", "design", "tasks"))
        task = next((t for t in spec["tasks"] if not t["done"]), None)
        header.append(f"First open task: #{task['number']}" if task else "No open task recorded.")
        warnings.extend(spec["warnings"])
    if current == active or (current is None and len(specs) == 1):
        pins.append(".contextforge/handoff.md")
        pins.extend(_references(handoff))
        header.append("Handoff and chat summaries are historical. Check them against current requirements, "
                      "tasks, code and tests before editing.")
    else:
        header.append("Excluded the handoff and its files because the spec selection differs.")
    pins.extend(files)
    if not query:
        if task:
            query = task["description"]
        elif not active:
            query = handoff.partition("\n## Next action\n")[2].strip()
    packet = assemble(root, query, budget, pins, dependencies=True,
                      recovery_header="\n".join(header) + "\n\n")
    packet["warnings"].extend(warnings)
    return dict(packet, active=active, next_task=task, mode="full", verification=verification)
