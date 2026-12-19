"""Run with python benchmarks/compare.py from the checkout. No API calls.

Compare the text a caller would transmit for each full read versus one initial
snapshot and a chain of updates. The receiver retains the previous packet.
Each full snapshot includes a one-line ID even though CLI text mode prints
it separately. Incremental sends count the entire update including framing. Exclude command arguments, JSON envelopes and diagnostics on both
sides. Round up one estimated token per three UTF-8 bytes on each send.
Results measure payload size and exact recovery only. Model quality, total
session tokens and provider billing require separate measurements.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contextforge.context import assemble
from contextforge.delta import delta, reconstruct, snapshot


def fixture(root: Path):
    """Simulate an edit, removal of obsolete guidance and a switch to export."""
    records = root / ".contextforge"
    records.mkdir()
    (records / "project.md").write_text(
        "# Catalog\n\nThe offline catalog serves a command-line client. Search returns "
        "matching product names in insertion order. The CSV exporter uses those results "
        "as displayed. Users rely on the original spelling for printed labels.\n",
        encoding="utf-8", newline="\n",
    )
    (records / "rules.md").write_text(
        "# Rules\n\nKeep the public function signatures stable. Preserve punctuation, "
        "accents and whitespace when displaying names. Test empty input and non-ASCII "
        "text. Avoid dependencies outside the Python standard library.\n",
        encoding="utf-8", newline="\n",
    )
    (records / "handoff.md").write_text(
        "Reproduce a mismatch when comparing STRASSE with Straße. "
        "Check the existing test before changing the comparison.\n",
        encoding="utf-8", newline="\n",
    )
    search = root / "search.py"
    source = '''def search(query, products):
    """Return original names matching a case-insensitive prefix."""
    prefix = query.lower()
    return [name for name in products if name.lower().startswith(prefix)]
'''
    search.write_text(source, encoding="utf-8", newline="\n")
    (root / "test_search.py").write_text(
        '''from search import search


def test_search():
    products = ["Straße", "Café", "Strawberry"]
    assert search("STRASSE", products) == ["Straße"]
    assert search("ca", products) == ["Café"]
    assert search("", products) == products
''', encoding="utf-8", newline="\n",
    )
    notes = root / "search.md"
    notes.write_text("Historical search behavior only covered ASCII.\n", encoding="utf-8", newline="\n")
    (root / "export.py").write_text(
        '''import csv


def export(names, stream):
    """Write one column with a header, including for an empty list."""
    writer = csv.writer(stream)
    writer.writerow(["name"])
    writer.writerows([name] for name in names)
''', encoding="utf-8", newline="\n",
    )

    query = "search"
    expected = {"search.py", "test_search.py", "search.md"}
    yield "initial", query, expected
    yield "unchanged", query, expected
    search.write_text(source.replace(".lower()", ".casefold()"), encoding="utf-8", newline="\n")
    yield "edited", query, expected
    notes.unlink()
    yield "deleted", query, expected - {"search.md"}
    yield "query-shift", "export", {"export.py"}


def compare(root: Path) -> dict:
    rows = []
    prior_id = None
    previous = ""
    for case, query, expected in fixture(root):
        full = assemble(root, query, 4000, [])
        selected = {p for p in full["included"] if not p.startswith(".contextforge/")}
        if selected != expected:
            raise AssertionError(f"Unexpected selection for {case}: {selected}")
        if prior_id is None:
            prior_id = snapshot(root, full)
            wire = f"ContextForge snapshot {prior_id}\n{full['text']}"
            previous = wire.split("\n", 1)[1]
            mode = "snapshot"
        else:
            update = delta(root, full, prior_id)
            wire = update["text"]
            previous = reconstruct(previous, wire)
            prior_id = update["snapshot_id"]
            mode = update["mode"]
            if mode == "full":
                wire = f"ContextForge snapshot {prior_id}\n{wire}"
        if previous != full["text"]:
            raise AssertionError(f"Packet mismatch after {case}")
        full_size = len(full["text"].encode("utf-8"))
        sent_size = len(wire.encode("utf-8"))
        rows.append({
            "case": case, "mode": mode, "exact": True,
            "full_bytes": full_size, "sent_bytes": sent_size,
            "full_estimated_tokens": (full_size + 2) // 3,
            "sent_estimated_tokens": (sent_size + 2) // 3,
        })
    totals = {
        key: sum(row[key] for row in rows)
        for key in ("full_bytes", "sent_bytes", "full_estimated_tokens", "sent_estimated_tokens")
    }
    totals["byte_reduction_pct"] = round(100 * (1 - totals["sent_bytes"] / totals["full_bytes"]), 2)
    return {"cases": rows, "total": totals}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp).resolve()
        project = base / "catalog"
        project.mkdir()
        with patch.dict(os.environ, CONTEXTFORGE_HOME=str(base / "local")):
            print(json.dumps(compare(project), indent=2))
