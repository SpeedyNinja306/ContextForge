"""Small, editable feature specs. Task numbers are one-based positions in tasks.md."""

from __future__ import annotations

import os
import re
import stat
import tempfile
from pathlib import Path

_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_RESERVED = re.compile(r"con|prn|aux|nul|com[1-9]|lpt[1-9]")
_TASK = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\[([ xX])\][ \t]+(\S.*)$")
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_RECORDS = ("requirements.md", "design.md", "tasks.md")
_MAX_BYTES = 512 * 1024


def _valid(slug: str) -> bool:
    return bool(len(slug) <= 80 and _SLUG.fullmatch(slug) and not _RESERVED.fullmatch(slug))


def _directory(root: Path, slug: str | None = None) -> Path:
    if slug is not None and not _valid(slug):
        raise ValueError("Use a slug like 'export-csv' (lowercase letters, digits and dashes, up to 80 characters).")
    path = root.resolve(strict=True)
    for segment in [".contextforge", "specs"] + ([] if slug is None else [slug]):
        path /= segment
        if path.is_symlink() or path.resolve() != path or (path.exists() and not path.is_dir()):
            raise ValueError(f"Expected a directory without symlinks at {path}")
    return path


def _single_line(value: str, field: str) -> str:
    value = value.strip()
    if not value or len(value.splitlines()) != 1 or "\x00" in value:
        raise ValueError(f"{field} must be one non-empty line.")
    return value


def _read(file: Path) -> str:
    if file.is_symlink() or (file.exists() and not file.is_file()):
        raise ValueError(f"Expected a regular file without symlinks at {file}")
    with file.open("rb") as stream:
        data = stream.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError(f"Record too large: {file}. Keep spec files below 512 KiB.")
    return data.decode("utf-8")


def _parse(text: str) -> tuple[list[tuple[int, dict]], list[str]]:
    """Return checkbox offsets in the original text. Ignore fenced examples and comments."""
    tasks, warnings = [], []
    fence = ""
    comment = False
    offset = 0
    if text.startswith("\ufeff"):
        text, offset = text[1:], 1
    for line in text.splitlines(keepends=True):
        start = offset
        offset += len(line)
        raw = line.rstrip("\r\n")
        if fence:
            stripped = raw.strip()
            if len(stripped) >= len(fence) and not stripped.strip(fence[0]):
                fence = ""
        elif comment:
            comment = "-->" not in raw
        elif raw.lstrip().startswith("<!--"):
            comment = "-->" not in raw
        elif match := _FENCE.match(raw):
            fence = match[1]
        elif match := _TASK.match(raw):
            task = {
                "number": len(tasks) + 1,
                "description": match[2].rstrip(),
                "done": match[1].lower() == "x",
            }
            tasks.append((start + match.start(1), task))
    if fence or comment:
        warnings.append("Close the open Markdown code block or comment in tasks.md.")
    return tasks, warnings


def _filled(text: str, heading: str) -> bool:
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    section = re.search(rf"(?im)^##[ \t]+{heading}[ \t]*\r?$", body)
    if section:
        body = re.split(r"(?m)^##[ \t]+", body[section.end():], maxsplit=1)[0]
    return bool(section and body.strip())


def _record(path: Path) -> dict:
    warnings = []
    records = {}
    for name in _RECORDS:
        try:
            records[name] = _read(path / name)
        except FileNotFoundError:
            warnings.append(f"Missing {name}.")
        except UnicodeDecodeError:
            warnings.append(f"{name} must be UTF-8.")
    requirements = records.get("requirements.md", "")
    heading = re.search(r"(?m)^#[ \t]+([^\r\n]+)", requirements.lstrip("\ufeff"))
    title = heading[1].strip() if heading else path.name
    if "requirements.md" in records and not _filled(requirements, "Acceptance criteria"):
        warnings.append("Fill in Acceptance criteria in requirements.md.")
    if "design.md" in records and not _filled(records["design.md"], "Approach"):
        warnings.append("Fill in Approach in design.md.")
    tasks, issues = _parse(records.get("tasks.md", ""))
    warnings.extend(issues)
    if not tasks and "tasks.md" in records:
        warnings.append("Add at least one task to tasks.md.")
    return {"slug": path.name, "title": title, "tasks": [t for _, t in tasks], "warnings": warnings}


def list_specs(root: Path) -> list[dict]:
    """Return all recognized specs in a deterministic order, including drafts."""
    base = _directory(root)
    if not base.exists():
        return []
    return [
        _record(_directory(root, p.name))
        for p in sorted(base.iterdir())
        if _valid(p.name) and (p.is_dir() or p.is_symlink())
    ]


def create_spec(root: Path, slug: str, title: str, brief: str = "") -> dict:
    """Create a draft without inventing acceptance criteria or tasks."""
    path = _directory(root, slug)
    title = _single_line(title, "Title")
    goal = brief.strip() or "<!-- Who needs this change, and what should become possible? -->"
    contents = {
        "requirements.md": f"""# {title}

## Goal

{goal}

## Acceptance criteria

<!-- Give each behavior an ID. Include failure cases and behavior that must stay unchanged. -->

## Boundaries

<!-- Specify constraints and exclusions. -->
""",
        "design.md": """# Design

## Approach

<!-- Identify affected components, existing patterns, and any interface or data changes. -->

## Verification

<!-- Map each acceptance criterion to an automated check or a repeatable manual observation. -->

## Risks and open questions

<!-- Record tradeoffs, migration or rollback needs, and decisions still required. -->
""",
        "tasks.md": """# Tasks

<!-- Use one Markdown checkbox per independently verifiable change, in dependency order.
Reference acceptance criteria and name the check that demonstrates completion. -->
""",
    }
    if any(len(s.encode("utf-8")) > _MAX_BYTES for s in contents.values()):
        raise ValueError("Keep spec files below 512 KiB.")
    try:
        path.mkdir(parents=True)
    except FileExistsError as exc:
        raise ValueError(f"Spec '{slug}' already exists. Choose a different slug.") from exc
    created = []
    try:
        for name, data in contents.items():
            with (path / name).open("x", encoding="utf-8", newline="\n") as f:
                created.append(path / name)
                f.write(data)
    except BaseException:
        for file in created:
            file.unlink(missing_ok=True)
        path.rmdir()
        raise
    return _record(path)


def _edit(root: Path, slug: str, *, description: str | None = None,
          number: int = 0, done: bool = False, manual: str | None = None) -> dict:
    path = _directory(root, slug)
    if not path.is_dir():
        raise ValueError(f"Unknown spec '{slug}'.")
    # Validate all records before mutating any file.
    _record(path)
    file = path / "tasks.md"
    lock = path / ".tasks.lock"
    try:
        lock.touch(exist_ok=False)
    except FileExistsError as exc:
        raise ValueError(f"Task update in progress. If interrupted, remove the stale lock {lock}.") from exc
    try:
        try:
            before = _read(file)
        except FileNotFoundError as exc:
            raise ValueError(f"Missing {file}. Restore tasks.md first.") from exc
        tasks, warnings = _parse(before)
        if warnings:
            raise ValueError(warnings[0])
        if description is not None:
            eol = "\r\n" if "\r\n" in before else "\n"
            sep = "" if not before or before.endswith("\n") else eol
            after = f"{before}{sep}- [ ] {description}{eol}"
        else:
            if not 1 <= number <= len(tasks):
                raise ValueError(f"No task {number} in '{slug}'. Task numbers start at 1.")
            offset, task = tasks[number - 1]
            if task["done"] == done:
                return _record(path)
            after = before[:offset] + ("x" if done else " ") + before[offset + 1:]
            if manual and done:
                observation = _single_line(manual, "Manual observation")
                eol = "\r\n" if "\r\n" in before else "\n"
                end = after.find("\n", offset)
                split = end + 1 if end != -1 else len(after)
                prefix = "" if end != -1 else eol
                after = after[:split] + prefix + "  > Manual check: " + observation + eol + after[split:]
        if len(after.encode("utf-8")) > _MAX_BYTES:
            raise ValueError("Keep tasks.md below 512 KiB.")
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path, delete=False) as output:
                temp = Path(output.name)
                output.write(after.encode("utf-8"))
            temp.chmod(stat.S_IMODE(file.stat().st_mode))
            if _read(file) != before:
                raise ValueError("tasks.md changed during the update. Retry against the latest version.")
            os.replace(temp, file)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    finally:
        lock.unlink(missing_ok=True)
    return _record(path)


def add_task(root: Path, slug: str, description: str) -> dict:
    """Append one unchecked task without rewriting user-authored content."""
    return _edit(root, slug, description=_single_line(description, "Task description"))


def set_task(root: Path, slug: str, number: int, done: bool, *, manual: str | None = None) -> dict:
    """Update one checkbox. The caller decides whether the evidence supports it."""
    if type(number) is not int or type(done) is not bool:
        raise ValueError("Expected an integer task number and a boolean completion state.")
    return _edit(root, slug, number=number, done=done, manual=manual)
