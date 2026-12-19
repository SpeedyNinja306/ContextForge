"""Run locally approved checks and record evidence without storing command output."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

_SKIP = {
    ".git", ".hg", ".svn", ".venv", "venv", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", "node_modules", ".next",
    ".gradle", ".cache", "dist", "build", "target", "coverage", "htmlcov",
}
_TAIL = 4096


def _directory(path: Path, create: bool = False) -> Path:
    if path.is_symlink() or path.resolve() != path:
        raise ValueError(f"Refusing redirected verification directory {path}")
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.exists() and not path.is_dir():
        raise ValueError(f"Expected a directory at {path}")
    return path


def _settings(root: Path) -> tuple[Path, str]:
    base = Path(os.environ.get("CONTEXTFORGE_HOME", "~/.contextforge")).expanduser()
    if not base.is_absolute() or base.resolve().is_relative_to(root):
        raise ValueError("Set CONTEXTFORGE_HOME to an absolute path outside the project.")
    normalized = Path(os.path.abspath(base))
    if normalized != base.resolve() or normalized.is_relative_to(root):
        raise ValueError("Refusing redirected verification directory. Use a real absolute trust path.")
    base = normalized
    key = hashlib.sha256(os.fsencode(root)).hexdigest()
    return base, key


def _paths(root: Path, create: bool = False) -> tuple[Path, Path]:
    base, key = _settings(root)
    local = _directory(base / "trust" / key, create)
    runs = _directory(root / ".contextforge" / "runs", create)
    return local, runs


def _atomic(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


def _read(path: Path) -> bytes | None:
    if path.is_symlink():
        raise ValueError(f"Refusing symlink at {path}")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError(f"Invalid verification record at {path}")
    return path.read_bytes()


def _snapshot(root: Path) -> str:
    """Hash source and configuration, leaving out generated files and bookkeeping."""
    digest = hashlib.sha256()

    def on_error(error: OSError) -> None:
        raise error

    for directory, dirs, files in os.walk(root, onerror=on_error):
        parent = Path(directory)
        rel = parent.relative_to(root)
        dirs[:] = sorted(name for name in dirs if name not in _SKIP
                         and not name.endswith(".egg-info")
                         and (rel / name).as_posix() not in {".contextforge/runs", ".contextforge/local"})
        for name in dirs.copy():
            entry = parent / name
            if entry.is_symlink() or entry.resolve() != entry:
                dirs.remove(name)
                files.append(name)
        for name in sorted(files):
            path = parent / name
            relative = (rel / name).as_posix()
            parts = (rel / name).parts
            if (relative == ".contextforge/handoff.md"
                    or (len(parts) == 4 and parts[:2] == (".contextforge", "specs")
                        and name == "tasks.md")
                    or name in {".coverage", ".DS_Store"} or name.endswith((".pyc", ".pyo"))):
                continue
            digest.update(os.fsencode(relative) + b"\0")
            if path.is_symlink() or path.resolve() != path:
                digest.update(b"L" + os.fsencode(os.readlink(path)) + b"\0")
            elif path.is_file():
                digest.update(f"F{path.stat().st_mode}:".encode())
                with path.open("rb") as handle:
                    digest.update(hashlib.file_digest(handle, "sha256").digest())
    return digest.hexdigest()


def _run(root: Path, name: str, argv: list[str], timeout: int) -> dict:
    start = time.monotonic()
    output = bytearray()
    code = None
    try:
        proc = subprocess.Popen(
            argv, cwd=root, shell=False, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
            start_new_session=os.name == "posix",
        )
    except OSError as exc:
        status = "error"
        output.extend(str(exc).encode("utf-8", errors="replace"))
    else:
        # Drain continuously. A verbose test runner must not fill memory or block.
        def drain() -> None:
            assert proc.stdout is not None
            with proc.stdout as stream:
                while block := stream.read(8192):
                    output.extend(block)
                    del output[:-_TAIL]

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            code = proc.wait(timeout=timeout)
            status = "passed" if code == 0 else "failed"
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                proc.kill()
            code = proc.wait()
            if isinstance(exc, KeyboardInterrupt):
                raise
            status = "timeout"
        finally:
            reader.join(timeout=0.5)
    return {"name": name, "status": status, "returncode": code,
            "duration_ms": round(1000 * (time.monotonic() - start)),
            "output": output[-_TAIL:].decode("utf-8", errors="replace")}


def verify(root: Path, checks: dict[str, list[str]], timeout: int, approved: bool = False) -> dict:
    """Approve exact argv lists on this machine, run them and write a compact receipt."""
    if not checks or not isinstance(checks, dict):
        raise ValueError("No checks configured. Add commands under [checks] in .contextforge/config.toml.")
    if type(timeout) is not int or timeout <= 0:
        raise ValueError("Check timeout must be a positive integer in seconds.")
    for name, argv in checks.items():
        if (not isinstance(name, str) or not name.strip() or not isinstance(argv, list)
                or not argv or not all(isinstance(a, str) and "\0" not in a for a in argv)
                or not argv[0].strip()):
            raise ValueError(f"Invalid check {name!r}. Expected an array of command arguments.")
    root = root.resolve(strict=True)
    local, runs = _paths(root)
    raw = json.dumps(checks, ensure_ascii=True).encode()
    key = hashlib.sha256(raw).hexdigest()
    if not approved and _read(local / "approved") != key.encode():
        raise ValueError(
            "Unapproved project checks. Review these commands and the code they run, "
            f"then run contextforge verify --approve on a trusted project.\n{raw.decode()}"
        )
    _paths(root, True)
    if approved:
        _atomic(local / "approved", key.encode())
    # Interrupted checks must not leave a previous green receipt in force.
    (local / "latest").unlink(missing_ok=True)
    before = _snapshot(root)
    results = [_run(root, name, argv, timeout) for name, argv in checks.items()]
    _paths(root)  # A check might have replaced the receipts directory.
    stale = before != _snapshot(root)
    receipt = runs / (uuid.uuid4().hex + ".json")
    evidence = {
        "ok": not stale and all(item["status"] == "passed" for item in results),
        "stale": stale, "timestamp": datetime.now(timezone.utc).isoformat(),
        "snapshot": before, "checks_hash": key, "receipt": receipt.relative_to(root).as_posix(),
        "checks": [{k: v for k, v in item.items() if k != "output"} for item in results],
    }
    data = json.dumps(evidence, indent=2).encode()
    _atomic(receipt, data)
    # A repository cannot bless itself by committing a fabricated passing report.
    _atomic(local / "latest", f"{receipt.stem} {hashlib.sha256(data).hexdigest()}".encode())
    return {**evidence, "checks": results}


def latest(root: Path) -> dict | None:
    """Return the last locally witnessed receipt, marking changed sources stale."""
    root = root.resolve(strict=True)
    local, runs = _paths(root)
    reference = _read(local / "latest")
    if reference is None:
        return None
    run, _, expected = reference.partition(b" ")
    if len(run) != 32 or not all(c in b"0123456789abcdef" for c in run):
        raise ValueError("Malformed verification reference. Run contextforge verify again.")
    data = _read(runs / (run.decode() + ".json"))
    if data is None:
        return None
    if hashlib.sha256(data).hexdigest().encode() != expected:
        raise ValueError("Verification receipt modified. Run contextforge verify again.")
    record = json.loads(data)
    if record["snapshot"] != _snapshot(root):
        record.update(stale=True, ok=False)
    return record
