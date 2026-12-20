"""Command interface shared by humans and repository-aware coding assistants."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .context import assemble, validate_pins
from .focus import focus
from .project import (MODES, active_spec, configuration, diagnose, install, locate,
                      read_record, save_handoff)
from .setup import ADAPTERS, remove_adapters
from .specs import add_task, create_spec, list_specs, set_task
from .verify import latest, verify


def _budget_arg(value: str) -> int | None:
    if value == "unlimited":
        return None
    try:
        return int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a token count or 'unlimited'") from None


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="contextforge", description=__doc__)
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--root", type=Path, help="explicit project directory")
    p.add_argument("--json", action="store_true", help="machine-readable result")
    commands = p.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="install project records and tool instructions")
    init.add_argument("--agents", default=",".join(ADAPTERS), help="comma-separated codex,claude,cursor")
    detach = commands.add_parser("detach", help="remove managed instructions and keep project records")
    for cmd in (init, detach):
        cmd.add_argument("--dry-run", action="store_true", help="preview changes without writing")
    commands.add_parser("doctor", help="inspect configuration and project records")
    commands.add_parser("status", help="list tasks, draft gaps and verification state")
    commands.add_parser("resume", help="read the last handoff and find the next open task")
    commands.add_parser("workflow", help="read a workflow guide").add_argument("mode", choices=MODES)
    ctx = commands.add_parser("context", help="select relevant files for a task")
    ctx.add_argument("query")
    recover = commands.add_parser("focus", help="rebuild the current task from disk after a break or summary")
    recover.add_argument("query", nargs="?", default="", help="optional hint for related files")
    recover.add_argument("--spec", help="select a specific spec")
    for cmd in (ctx, recover):
        cmd.add_argument("--file", action="append", default=[], help="pin a project file (repeatable)")
        cmd.add_argument("--budget", type=_budget_arg, default=argparse.SUPPRESS,
                         metavar="N|unlimited", help="override the project's estimated token limit")
    ctx.add_argument("--dependencies", action="store_true", help="prefer imports of pinned Python or Luau files")
    reuse = ctx.add_mutually_exclusive_group()
    reuse.add_argument("--snapshot", action="store_true", help="send full context and save a digest receipt")
    reuse.add_argument("--since", metavar="ID", help="reuse a packet still available in this session")
    spec = commands.add_parser("spec", help="start a requirements, design and tasks draft")
    spec.add_argument("slug")
    spec.add_argument("--title", required=True)
    spec.add_argument("--brief", default="")
    tasks = commands.add_parser("task", help="update a Markdown checklist")
    actions = tasks.add_subparsers(dest="action", required=True)
    for action in ("add", "done", "reopen"):
        sub = actions.add_parser(action)
        sub.add_argument("slug")
        if action == "add":
            sub.add_argument("description")
        else:
            sub.add_argument("number", type=int)
        if action == "done":
            sub.add_argument("--manual", help="record an observation only when no checks are configured")
    check = commands.add_parser("verify", help="run the configured checks and record results")
    check.add_argument("--approve", action="store_true", help="trust these commands locally and run now")
    handoff = commands.add_parser("handoff", help="replace the shared session handoff")
    handoff.add_argument("--summary", required=True)
    handoff.add_argument("--next", required=True)
    handoff.add_argument("--spec", help="active spec slug")
    handoff.add_argument("--file", action="append", default=[], help="save a path for focus (repeatable)")
    handoff.add_argument("--blockers", default="")
    return p


def evidence(record: dict | None) -> str:
    if not record:
        return "No local verification on record."
    state = "Stale" if record["stale"] else "Passed" if record["ok"] else "Failed"
    details = ", ".join(f"{c['name']} {c['status']}" for c in record["checks"])
    return f"{state} at {record['timestamp']} ({details})."


def dispatch(args: argparse.Namespace) -> dict:
    cmd = args.command
    root = locate(args.root, initializing=cmd == "init")
    if cmd == "init":
        return install(root, [a.strip() for a in args.agents.split(",")], args.dry_run)
    if cmd == "detach":
        return remove_adapters(root, args.dry_run)
    config = configuration(root)
    if cmd == "workflow":
        return {"text": read_record(root, f"workflows/{args.mode}.md")}
    if cmd in ("context", "focus"):
        budget = getattr(args, "budget", config["budget"])
        if budget is not None and not 1 <= budget <= 1_000_000:
            raise ValueError("Budget must be between 1 and 1000000.")
        if cmd == "focus":
            return focus(root, args.query, budget, args.file, args.spec, evidence(latest(root)))
        full = assemble(root, args.query, budget, args.file, dependencies=args.dependencies)
        if args.snapshot or args.since is not None:
            from .delta import delta, snapshot

            if args.snapshot:
                return dict(full, snapshot_id=snapshot(root, full), mode="full", reused=[],
                            full_estimated_tokens=full["estimated_tokens"])
            return delta(root, full, args.since)
        return full
    if cmd == "verify":
        return verify(root, config["checks"], config["timeout"], args.approve)
    if cmd == "spec":
        return create_spec(root, args.slug, args.title, args.brief)
    if cmd == "task":
        if args.action == "add":
            return add_task(root, args.slug, args.description)
        if args.action == "reopen":
            return set_task(root, args.slug, args.number, False)
        if config["checks"]:
            if args.manual is not None:
                raise ValueError("Manual evidence cannot replace configured checks.")
            receipt = latest(root)
            if not receipt or not receipt["ok"]:
                raise ValueError(f"{evidence(receipt)} Run contextforge verify before closing this task.")
        elif not (args.manual or "").strip():
            raise ValueError("No checks configured. Supply --manual with a concrete observation.")
        return set_task(root, args.slug, args.number, True, manual=args.manual)
    specs = list_specs(root)
    if cmd == "doctor":
        return diagnose(root, config, specs)
    receipt = latest(root)
    if cmd == "handoff":
        if args.spec is not None and args.spec not in {s["slug"] for s in specs}:
            raise ValueError(f"Unknown spec {args.spec!r}. See contextforge status.")
        return save_handoff(root, args.summary, args.next, args.spec, args.blockers,
                            evidence(receipt), validate_pins(root, args.file))
    handoff = read_record(root, "handoff.md")
    active = active_spec(handoff)
    warnings = []
    if active and active not in {s["slug"] for s in specs}:
        warnings.append(f"Handoff refers to missing spec {active}. Check the branch or update the handoff.")
        active = None
    elif not active and len(specs) == 1:
        active = specs[0]["slug"]
    pending = next((t for s in specs if s["slug"] == active for t in s["tasks"] if not t["done"]), None)
    return {"root": str(root), "warnings": warnings, "active": active, "next_task": pending,
            "specs": specs, "handoff": handoff, "verification": receipt}


def describe(spec: dict) -> list[str]:
    lines = [f"{spec['slug']}  {spec['title']}"]
    for task in spec["tasks"]:
        mark = "x" if task["done"] else " "
        lines.append(f"  {task['number']}. [{mark}] {task['description']}")
    return lines + ["  Draft · " + w for w in spec["warnings"]]


def render(args: argparse.Namespace, data: dict) -> str:
    cmd = args.command
    lines = []
    if cmd in ("init", "detach"):
        if args.dry_run:
            lines.append("Preview only")
        for key in ("created", "updated", "unchanged"):
            if data[key]:
                lines.append(f"{key.capitalize()}  " + ", ".join(data[key]))
        if cmd == "init" and not args.dry_run and ".contextforge/project.md" in data["created"]:
            lines.append('Open a new coding chat and say "Onboard this repository with ContextForge."')
        if not lines:
            lines.append("No managed instructions found.")
    elif cmd == "doctor":
        lines.append("Records valid" if data["ok"] else "Project needs attention")
        lines.append("Instructions  " + (", ".join(data["agents"]) or "none"))
        for name, argv in data["checks"].items():
            lines.append(f"Check  {name}  {json.dumps(argv)}")
        lines.extend("Error  " + err for err in data["errors"])
    elif cmd in ("status", "resume"):
        if cmd == "resume":
            lines.append(data["handoff"].rstrip() + "\n")
        lines.append("Local checks  " + evidence(data["verification"]))
        if not data["specs"]:
            lines.append("No specs yet.")
        for spec in data["specs"]:
            if cmd == "status" or not data["active"] or data["active"] == spec["slug"]:
                lines.extend(describe(spec))
        if data["next_task"]:
            t = data["next_task"]
            lines.append(f"Next open task  {data['active']} #{t['number']}  {t['description']}")
    elif cmd in ("workflow", "context", "focus"):
        if cmd != "workflow":
            if "snapshot_id" in data and data["mode"] == "full":
                print("ContextForge snapshot " + data["snapshot_id"], file=sys.stderr)
            stats = f"~{data['estimated_tokens']} tokens, {len(data['omitted'])} omitted"
            if data.get("mode") == "delta":
                stats += f", {len(data['reused'])} reused (full ~{data['full_estimated_tokens']})"
            print(stats, file=sys.stderr)
            if cmd == "focus" and data["omitted"]:
                print("Inspect if relevant (first 5 omitted): " + ", ".join(data["omitted"][:5]),
                      file=sys.stderr)
            for warning in data["warnings"]:
                print(warning, file=sys.stderr)
            if "snapshot_id" in data:
                return data["text"].removesuffix("\n")
        return data["text"].rstrip()
    elif cmd in ("spec", "task"):
        return "\n".join(describe(data))
    elif cmd == "verify":
        for check in data["checks"]:
            lines.append(f"{check['name']}  {check['status']}  {check['duration_ms']} ms")
            if check["output"]:
                lines.append(check["output"].rstrip())
        if data["stale"]:
            lines.append("Files changed during verification. Inspect the changes and run again.")
        lines.append("Receipt  " + data["receipt"])
    elif cmd == "handoff":
        return "Saved " + data["path"]
    lines.extend("Warning  " + w for w in data.get("warnings", []))
    return "\n".join(lines)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    args = parser().parse_args()
    try:
        result = dispatch(args)
        if not args.json and "snapshot_id" in result and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", newline="")
        print(json.dumps(result) if args.json else render(args, result))
        return 0 if result.get("ok", True) else 1
    except (ValueError, OSError, RuntimeError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}))
        else:
            print(f"contextforge: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
