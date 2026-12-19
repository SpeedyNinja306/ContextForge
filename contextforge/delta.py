"""Explicit same-session reuse of complete Markdown sections. Store digests only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .verify import _atomic, _directory, _read, _settings

_ID = re.compile(r"[0-9a-f]{64}")
_KEEP = 32
_PREFIX = "ContextForge delta "
_NOTICE = "Use only these paths in order. Reuse missing bodies from that packet. If unavailable, request full context."


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sections(text: str) -> dict[str, str]:
    """Read the exact framing emitted by assemble, including embedded Markdown."""
    result = {}
    offset = 0
    while offset < len(text):
        header = re.compile(r"## ([^\n]+)\n(`{3,})\n").match(text, offset)
        if not header or header[1] in result:
            raise ValueError("Invalid context header. Request full context.")
        end = "\n" + header[2] + "\n\n"
        pos = text.find(end, header.end())
        if pos < 0:
            raise ValueError("Incomplete section. Request full context.")
        result[header[1]] = text[offset:pos + len(end)]
        offset = pos + len(end)
    return result


def _manifest(sections: dict[str, str]) -> bytes:
    return "".join(_hash(body.encode()) + "\n" for body in sections.values()).encode()


def _cache(root: Path) -> Path:
    base, key = _settings(root.resolve())
    return _directory(base / "snapshots" / key, True)


def _store(cache: Path, sections: dict[str, str]) -> str:
    data = _manifest(sections)
    key = _hash(data)
    _atomic(cache / key, data)
    try:
        entries = [p for p in cache.iterdir() if _ID.fullmatch(p.name) and p.name != key]
        for old in sorted(entries, key=lambda p: p.lstat().st_mtime_ns, reverse=True)[_KEEP - 1:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass  # Concurrent pruning or a read-only old entry cannot affect correctness.
    return key


def snapshot(root: Path, full: dict) -> str:
    return _store(_cache(root), _sections(full["text"]))


def delta(root: Path, full: dict, prior_id: str) -> dict:
    """Reselect first. A missing, damaged or unhelpful snapshot sends the full packet."""
    if not _ID.fullmatch(prior_id):
        raise ValueError("Expected a 64-character snapshot ID from --snapshot.")
    cache = _cache(root)
    try:
        old = _read(cache / prior_id)
    except (OSError, ValueError):
        old = None
    sections = _sections(full["text"])
    key = _store(cache, sections)
    result = dict(full, mode="full", snapshot_id=key, reused=[],
                  full_estimated_tokens=full["estimated_tokens"])
    if not old or _hash(old) != prior_id:
        result["warnings"] = [*full["warnings"], "Snapshot unavailable. Sending full context."]
        return result

    known = set(old.splitlines())
    reused = [p for p, body in sections.items() if _hash(body.encode()).encode() in known]
    skip = set(reused)
    body = "".join(section for p, section in sections.items() if p not in skip)
    order = json.dumps(list(sections), ensure_ascii=False, separators=(",", ":"))
    text = f"{_PREFIX}{key} from {prior_id}\n{_NOTICE}\n{order}\n{body}"
    size = len(text.encode())
    if reused and size < len(full["text"].encode()):
        result.update(mode="delta", text=text, reused=reused, estimated_tokens=(size + 2) // 3)
    return result


def reconstruct(previous_text: str, delta_text: str) -> str:
    """Reference consumer. Verify both packet identities before returning the result."""
    if not delta_text.startswith(_PREFIX):
        if not _sections(delta_text):
            raise ValueError("Empty context. Request full context.")
        return delta_text
    header, notice, packed, body = delta_text.split("\n", 3)
    key, prior = header[len(_PREFIX):].split(" from ")
    before = _sections(previous_text)
    if notice != _NOTICE or _hash(_manifest(before)) != prior:
        raise ValueError("Wrong prior packet. Request full context.")
    order = json.loads(packed)
    updated = _sections(body)
    available = before | updated
    if (not isinstance(order, list) or not all(isinstance(p, str) and p in available for p in order)
            or len(set(order)) != len(order) or not updated.keys() <= set(order)):
        raise ValueError("Invalid packet order. Request full context.")
    after = {p: available[p] for p in order}
    if _hash(_manifest(after)) != key:
        raise ValueError("Packet contents changed. Request full context.")
    return "".join(after.values())
