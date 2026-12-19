"""Verify the reconstructed bytes independently of the command entry point."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from contextforge.context import assemble
from contextforge.delta import delta, reconstruct, snapshot


class PacketTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "repo"
        self.home = base / "settings"
        env = patch.dict(os.environ, CONTEXTFORGE_HOME=str(self.root / ".." / "settings"))
        env.start()
        self.addCleanup(env.stop)
        records = self.root / ".contextforge"
        records.mkdir(parents=True)
        (records / "project.md").write_bytes(b"# Notes\n" * 200)
        (records / "rules.md").write_bytes(b"\r\n")
        (self.root / "one.md").write_bytes("a\r\n## title\n````\n\n世界".encode())
        (self.root / "two.md").write_bytes(b"B")

    def full(self, *names):
        return assemble(self.root, "", 4000, list(names))

    def test_exact_chain_reordering_and_content_changes(self):
        full = self.full("one.md", "two.md")
        key = snapshot(self.root, full)
        previous = full["text"]
        for files in (("two.md", "one.md"), ("one.md",), ("two.md",), ()):
            current = self.full(*files)
            result = delta(self.root, current, key)
            self.assertEqual(result["mode"], "delta")
            previous = reconstruct(previous, result["text"])
            self.assertEqual(previous, current["text"])
            key = result["snapshot_id"]
            (self.root / "one.md").write_bytes(b"new body")
        with self.assertRaises(ValueError):
            reconstruct(full["text"], result["text"])
        with self.assertRaises(ValueError):
            reconstruct(previous, "")

    def test_modified_receipt_is_never_used(self):
        before = self.full()
        key = snapshot(self.root, before)
        receipt = next(self.home.rglob(key))
        receipt.write_bytes(b"invalid")
        result = delta(self.root, before, key)
        self.assertEqual(result["mode"], "full")
        self.assertEqual(result["text"], before["text"])
        with self.assertRaises(ValueError):
            delta(self.root, before, "../file")

    def test_tampered_new_body_fails_reconstruction(self):
        before = self.full()
        after = self.full("two.md")
        result = delta(self.root, after, snapshot(self.root, before))
        with self.assertRaises(ValueError):
            reconstruct(before["text"], result["text"].replace("\nB\n", "\nC\n"))

    def test_receipt_limit_and_location(self):
        for i in range(38):
            (self.root / "two.md").write_text(str(i))
            key = snapshot(self.root, self.full("two.md"))
        self.assertEqual(sum(p.is_file() for p in self.home.rglob("*")), 32)
        self.assertTrue(next(self.home.rglob(key)).is_file())
        with patch.dict(os.environ, CONTEXTFORGE_HOME=str(self.root / "cache")):
            with self.assertRaises(ValueError):
                snapshot(self.root, self.full())

    def test_dependency_selection_keeps_pins_and_avoids_sensitive_files(self):
        (self.root / "main.py").write_bytes(b"import util, credentials\n")
        (self.root / "util.py").write_bytes(b"answer = 42\n")
        (self.root / "credentials.py").write_bytes(b"NEVER_SEND")
        (self.root / "test_main.py").write_bytes(b"import main\n")
        ordinary = self.full("main.py")
        hinted = assemble(self.root, "", 4000, ["main.py"], dependencies=True)
        self.assertEqual(hinted["included"], ordinary["included"] + ["test_main.py", "util.py"])
        self.assertNotIn("NEVER_SEND", hinted["text"])
        limited = assemble(self.root, "", ordinary["estimated_tokens"], ["main.py"], dependencies=True)
        self.assertEqual(ordinary["text"], limited["text"])
