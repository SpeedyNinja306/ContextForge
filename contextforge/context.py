"""Deterministic, offline context selection. No model, embeddings or index required."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

_HOME = ".contextforge"
_REQUIRED = (f"{_HOME}/project.md", f"{_HOME}/rules.md")
_HANDOFF = f"{_HOME}/handoff.md"
_DOCS = {"standards", "decisions", "templates", "workflows", "specs"}
_SKIP = {
    "node_modules", "__pycache__", "venv", "dist", "target", "vendor", "build",
    "coverage", "out", "generated", "bin", "obj", "bower_components",
}
_SOURCE = set(
    ".c .cc .cpp .cs .css .go .h .hpp .html .java .js .jsx .json .kt .lua .luau "
    ".mjs .md .php .py .rb .rs .sh .sql .swift .toml .ts .tsx .vue .xml .yaml .yml".split()
)
_SENSITIVE = re.compile(
    r"(?:^|[._-])(?:env|secrets?|credentials?|(?:tokens?|passwords?|private)(?=\.|$)|api[_-]?keys?|"
    r"id_rsa|id_ed25519|service[_-]?accounts?)(?:$|[._-])|"
    r"^auth\.(?:json|toml|ini|ya?ml)$|"
    r"\.(?:pem|p12|pfx|key|jks|keystore|kdbx)$", re.I,
)
_MAX_FILES = 5000
_MAX_BYTES = 128 * 1024
_SAMPLE = 4096


def _words(value: str) -> set[str]:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", value)
    return set(re.findall(r"[a-z0-9]{2,}", split.lower())) - {
        "the", "to", "for", "and", "add", "of", "in", "on", "is", "with", "fix",
        "this", "from", "it", "an", "update", "implement", "new", "please", "use",
    }


def _allowed(part: str) -> bool:
    return (
        not part.startswith(".") and part.lower() not in _SKIP
        and not _SENSITIVE.search(part) and not re.search(r'[\\:\x00-\x1f\x7f]', part)
    )


def _path(root: Path, name: str) -> Path:
    parts = name.replace("\\", "/").split("/")
    if parts[0] == _HOME and name not in (*_REQUIRED, _HANDOFF):
        if len(parts) < 3 or parts[1] not in _DOCS:
            raise ValueError(f"Excluded framework record: {name!r}")
    path = root
    for index, part in enumerate(parts):
        if not part or not (_allowed(part) or (index == 0 and part == _HOME)):
            raise ValueError(f"Unsafe or excluded context path: {name!r}")
        path /= part
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Symlink in context path: {name!r}")
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError(f"Missing or invalid context file: {name!r}")
    return path


def _discover(root: Path, warnings: list[str]) -> list[str]:
    names = []
    for i, (folder, dirs, files) in enumerate(os.walk(root)):
        if i >= _MAX_FILES or len(names) >= _MAX_FILES:
            warnings.append("Context scan capped. Pin relevant files explicitly.")
            break
        here = Path(folder)
        dirs[:] = [d for d in dirs if not (here / d).is_symlink()
                   and (here / d).resolve() == here / d]
        if here == root / _HOME:
            dirs[:] = sorted(set(dirs) & _DOCS)
            continue
        dirs[:] = sorted(
            d for d in dirs if _allowed(d) or (here == root and d == _HOME)
        )
        for file in sorted(files):
            if not _allowed(file) or Path(file).suffix.lower() not in _SOURCE:
                continue
            names.append((here / file).relative_to(root).as_posix())
            if len(names) == _MAX_FILES:
                warnings.append("Context scan capped. Pin relevant files explicitly.")
                return names
    return names


def _ignored(root: Path, names: list[str], warnings: list[str]) -> set[str]:
    """Ask Git about tracked and untracked paths before reading file contents."""
    try:
        run = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "check-ignore", "--no-index", "-z", "--stdin"],
            cwd=root, input=os.fsencode("\0".join(names) + "\0"), capture_output=True,
            timeout=10, env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        )
        if run.returncode in (0, 1):
            return set(os.fsdecode(run.stdout).split("\0"))
    except (OSError, subprocess.TimeoutExpired):
        pass
    warnings.append("Git ignore checks unavailable. Skipping source under .gitignore files.")
    # Keep framework documents usable in plain folders, including before git init.
    return {
        name for name in names if not name.startswith(f"{_HOME}/")
        and any((root / parent / ".gitignore").exists() for parent in Path(name).parents)
    }


def _read(path: Path, limit: int, *, sample: bool = False) -> str:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not sample and len(data) > limit:
        raise ValueError("exceeds 128 KiB per-file limit")
    if b"\0" in data:
        raise ValueError("binary content")
    return data.decode("utf-8", errors="ignore" if sample else "strict")


def validate_pins(root: Path, files: list[str]) -> list[str]:
    """Check shared references before replacing a handoff. Recheck on every read."""
    names = list(dict.fromkeys(f.replace("\\", "/").removeprefix("./") for f in files))
    for name in names:
        _path(root, name)
    if names:
        ignored = _ignored(root, names, [])
        for name in names:
            if name in ignored:
                raise ValueError(f"Context file is ignored by Git or cannot be checked: {name}")
            _read(_path(root, name), _MAX_BYTES)
    return names


def assemble(root: Path, query: str, budget: int | None, files: list[str], *,
             dependencies: bool = False, recovery_header: str = "") -> dict:
    """Select whole files. A None budget disables only the aggregate token limit."""
    if budget is not None and budget < 1:
        raise ValueError("Token budget must be positive.")
    root = root.resolve()
    warnings: list[str] = []
    pinned = dict.fromkeys(_REQUIRED)
    for file in files:
        name = file.replace("\\", "/").removeprefix("./")
        pinned[name] = None
    for name in pinned:
        _path(root, name)
    candidates = list(dict.fromkeys([*pinned, _HANDOFF, *_discover(root, warnings)]))
    ignored = _ignored(root, candidates, warnings)
    priority = set()
    sources = {}
    if dependencies and files:
        from .dependencies import related

        for name in pinned:
            if not name.startswith(".") and name not in ignored:
                try:
                    sources[name] = _read(_path(root, name), _MAX_BYTES)
                except (OSError, ValueError) as exc:
                    raise ValueError(f"Cannot include {name}: {exc}") from exc
        eligible = {name for name in candidates if name not in ignored and not name.startswith(".")}
        priority = set(related(sources, eligible))
    test_hits = []
    words = _words(query)
    ranked = []
    for name in candidates:
        if name in ignored:
            if name in pinned:
                raise ValueError(f"Context file is ignored by Git or cannot be checked: {name}")
            continue
        if name in pinned:
            ranked.append((0, 0, name))
            continue
        if name == _HANDOFF:
            if not recovery_header and (root / name).is_file():
                ranked.append((2, 0, name))
            continue
        parts = name.split("/")
        if recovery_header and (name.startswith((".contextforge/workflows/", ".contextforge/templates/"))
                                or Path(name).suffix.lower() in {".json", ".xml", ".yaml", ".yml", ".toml"}):
            continue
        if parts[:2] == [_HOME, "specs"]:
            if recovery_header or len(parts) != 4 or parts[3] not in {"requirements.md", "design.md", "tasks.md"}:
                continue
            slug_words = _words(parts[2])
            if parts[2].lower() in query.lower() or (slug_words and slug_words <= words):
                ranked.append((1, 0, name))
            continue
        try:
            path = _path(root, name)
            sample = _read(path, _SAMPLE, sample=True)
        except (OSError, ValueError):
            continue
        stem = _words(path.stem)
        path_match = len(words & stem)
        score = 4 * path_match + 2 * len(words & _words(name))
        score += len(words & _words(sample))
        if sources and (
            "tests" in parts or path.name.startswith("test_") or ".spec." in path.name
        ):
            # Use the complete test if possible. Python's AST cannot parse a partial sample.
            try:
                test_source = _read(path, _MAX_BYTES)
            except (OSError, ValueError):
                continue
            if sources.keys() & set(related({name: test_source}, eligible)):
                test_hits.append((-score, name))
                continue
        if name in priority:
            # Preserve explicitly named imports ahead of a potentially large test.
            ranked.append((3 if stem and stem <= words else 5, -score, name))
        elif score and (not recovery_header or path_match):
            ranked.append((7, -score, name))

    for i, (score, name) in enumerate(sorted(test_hits)):
        ranked.append((4 if i == 0 else 6, score, name))

    sections = [recovery_header]
    included, omitted = [], []
    used = len(recovery_header.encode("utf-8"))
    # Stable ordering preserves mandatory and explicit paths ahead of ranked results.
    for _, _, name in sorted(ranked, key=lambda item: item[:2]):
        try:
            content = sources[name] if name in sources else _read(_path(root, name), _MAX_BYTES)
        except (OSError, ValueError) as exc:
            if name in pinned:
                raise ValueError(f"Cannot include {name}: {exc}") from exc
            omitted.append(name)
            continue
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", content)), default=0))
        body = content.removesuffix("\n") if recovery_header else content.rstrip()
        section = f"## {name}\n{fence}\n{body}\n{fence}\n\n"
        size = len(section.encode("utf-8"))
        if budget is not None and used + size > budget * 3:
            if name in pinned:
                raise ValueError(
                    f"Budget too small for {name}. Increase to at least {(used + size + 2) // 3} "
                    "estimated tokens with --budget or shorten the required files."
                )
            omitted.append(name)
            continue
        sections.append(section)
        included.append(name)
        used += size
    return {"text": "".join(sections), "included": included, "omitted": omitted,
            "estimated_tokens": (used + 2) // 3, "warnings": warnings}
