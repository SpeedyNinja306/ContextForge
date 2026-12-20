"""Project discovery, configuration, installation and durable session records."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import re
import tomllib

from .setup import ADAPTERS, _target, _write, initialize

HOME = ".contextforge"
MODES = ("onboard", "discuss", "plan", "spec", "build", "review")
RESOURCES = [f"workflows/{mode}.md" for mode in MODES] + [
    "standards/testing.md", "templates/decision.md",
]


def locate(explicit: Path | None, initializing: bool = False) -> Path:
    root = (explicit or Path.cwd()).resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Expected a directory at {root}")
    if explicit is None and not initializing:
        for folder in (root, *root.parents):
            if (folder / HOME / "config.toml").exists() or (folder / ".git").exists():
                return folder
    return root


def read_record(root: Path, name: str) -> str:
    path = _target(root, f"{HOME}/{name}")
    if not path.exists():
        raise ValueError(f"Missing {HOME}/{name}. Run contextforge init in the project root.")
    if path.stat().st_size > 512 * 1024:
        raise ValueError(f"Record too large: {name}. Keep project records below 512 KiB.")
    return path.read_text(encoding="utf-8-sig")


def configuration(root: Path) -> dict:
    try:
        config = tomllib.loads(read_record(root, "config.toml"))
    except (tomllib.TOMLDecodeError, UnicodeError) as exc:
        raise ValueError(f"{HOME}/config.toml: {exc}") from exc
    extras = config.keys() - {"schema", "budget", "timeout", "checks"}
    if extras:
        raise ValueError(f"Unknown config.toml keys: {', '.join(sorted(extras))}")
    if type(config.get("schema")) is not int or config["schema"] != 1:
        raise ValueError("config.toml requires schema = 1")
    budget = config.setdefault("budget", 4000)
    if budget == "unlimited":
        config["budget"] = None
    elif type(budget) is not int or not 1 <= budget <= 1_000_000:
        raise ValueError('Invalid budget in config.toml. Use 1 to 1000000 or "unlimited".')
    timeout = config.setdefault("timeout", 120)
    if type(timeout) is not int or not 1 <= timeout <= 86400:
        raise ValueError("Invalid timeout in config.toml. Use 1 to 86400 seconds.")
    checks = config.setdefault("checks", {})
    if not isinstance(checks, dict):
        raise ValueError("config.toml needs a [checks] table.")
    for name, argv in checks.items():
        if (not re.fullmatch(r"[a-zA-Z0-9_.-]+", name) or not isinstance(argv, list)
                or not argv or not all(isinstance(a, str) and "\x00" not in a for a in argv)
                or not argv[0].strip()):
            raise ValueError(f"Invalid check {name!r} in config.toml. Use a name and an argv array.")
    return config


def install(root: Path, agents: list[str], dry_run: bool) -> dict:
    package = Path(__file__).parent
    sources = {}
    for rel in RESOURCES:
        path = _target(root, f"{HOME}/{rel}")
        source = package / rel if rel.startswith("workflows/") else package / "resources" / rel
        sources[path] = source.read_bytes()
    result = initialize(root, agents, dry_run)
    for path, data in sources.items():
        key = "unchanged" if path.exists() else "created"
        result[key].append(path.relative_to(root).as_posix())
        if key == "created" and not dry_run:
            path.parent.mkdir(exist_ok=True, parents=True)
            _write(path, None, data)
    return result


def active_spec(handoff: str) -> str | None:
    match = re.search(r"^Active spec: ([a-z0-9-]+)$", handoff.split("\n## ", 1)[0], re.M)
    return match[1] if match else None


def save_handoff(root: Path, summary: str, next_action: str, slug: str | None,
                 blockers: str, evidence: str, files: list[str] | None = None) -> dict:
    def line(value):
        return " ".join(value.split())

    if not line(summary) or not line(next_action):
        raise ValueError("Provide a summary and next action.")
    references = f"Files: {json.dumps(files)}\n" if files else ""
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    body = (f"# Handoff\n\nUpdated: {timestamp}\n"
            f"Active spec: {slug or '(none)'}\n{references}\n"
            f"## Progress\n\n{line(summary)}\n\n## Verification\n\n{line(evidence)}\n\n"
            f"## Blockers\n\n{line(blockers) or 'None recorded'}\n\n"
            f"## Next action\n\n{line(next_action)}\n")
    path = _target(root, f"{HOME}/handoff.md")
    if len(body.encode()) > 32768:
        raise ValueError("Keep the handoff under 32 KiB.")
    _write(path, path.read_bytes() if path.exists() else None, body.encode())
    return {"handoff": body, "path": f"{HOME}/handoff.md"}


def diagnose(root: Path, config: dict, specs: list[dict]) -> dict:
    errors, warnings, installed = [], [], []
    records = {}
    for rel in ["project.md", "rules.md", "handoff.md", *RESOURCES]:
        try:
            records[rel] = read_record(root, rel).strip()
            if not records[rel]:
                errors.append(f"Empty record: {rel}")
        except (ValueError, OSError) as exc:
            errors.append(str(exc))
    for agent, name in ADAPTERS.items():
        path = _target(root, name)
        if path.exists() and path.stat().st_size > 1_000_000:
            warnings.append(f"{name} exceeds 1 MB. Review manually.")
        elif path.exists() and b"<!-- contextforge:begin" in path.read_bytes():
            findings = initialize(root, [agent], dry_run=True)["warnings"]
            if any("managed block" in msg for msg in findings):
                errors.append(f"Check managed instructions in {name}.")
            else:
                installed.append(agent)
            warnings.extend(findings)
    if not installed:
        warnings.append("No managed agent instructions found. Run init to attach a coding tool.")
    if not config["checks"]:
        warnings.append("No automatic checks. Edit .contextforge/config.toml to enable verification.")
    if "Record who uses this project" in records.get("project.md", ""):
        warnings.append("Project overview is a template. Ask your assistant to onboard this repository.")
    current = active_spec(records.get("handoff.md", ""))
    if current and current not in {s["slug"] for s in specs}:
        errors.append(f"Handoff refers to missing spec {current}.")
    for spec in specs:
        warnings.extend(f"{spec['slug']}: {msg}" for msg in spec["warnings"])
    return {"ok": not errors, "agents": installed, "checks": config["checks"],
            "errors": errors, "warnings": warnings}
