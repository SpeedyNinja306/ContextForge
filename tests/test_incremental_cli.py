"""Check the incremental protocol across independent CLI processes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class IncrementalCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.root = base / "checkout one"
        self.root.mkdir()
        self.home = base / "settings"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(CONTEXTFORGE_HOME=str(self.home), HOME=str(base), USERPROFILE=str(base),
                        GIT_CONFIG_NOSYSTEM="1", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
        self.cli("init", "--agents", "codex")
        self.source = self.root / "truffle.py"
        self.source.write_bytes(b"# original_observation\n" + b"# filler\n" * 240)

    def cli(self, *args):
        result = subprocess.run(
            [sys.executable, "-m", "contextforge", "--root", str(self.root), "--json", *args],
            cwd=Path(__file__).resolve().parents[1], env=self.env,
            capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout[:350])
        return json.loads(result.stdout)

    def packet(self, *args):
        return self.cli("context", "truffle", *args)

    def test_repeat_suppresses_body_only_for_explicit_continuation(self):
        before = self.packet("--snapshot")
        self.assertIn("original_observation", before["text"])
        after = self.packet("--since", before["snapshot_id"])
        self.assertEqual(after["mode"], "delta")
        self.assertIn(self.source.name, after["reused"])
        self.assertNotIn("original_observation", after["text"])
        self.assertLess(len(after["text"].encode()), len(before["text"].encode()))
        self.assertIn("original_observation", self.packet()["text"])
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(b"original_observation", path.read_bytes())

    def test_same_size_and_restored_timestamp_cannot_hide_edit(self):
        before = self.packet("--snapshot")
        old = self.source.stat()
        self.source.write_bytes(self.source.read_bytes().replace(b"original", b"modified"))
        os.utime(self.source, ns=(old.st_atime_ns, old.st_mtime_ns))
        self.assertEqual(old.st_size, self.source.stat().st_size)
        delta = self.packet("--since", before["snapshot_id"])
        self.assertNotIn(self.source.name, delta["reused"])
        self.assertIn("modified_observation", delta["text"])
        self.assertNotIn("original_observation", delta["text"])
        self.assertNotEqual(before["snapshot_id"], delta["snapshot_id"])
        self.assertIn(self.source.name, self.packet("--since", delta["snapshot_id"])["reused"])

    def test_snapshot_unknown_in_another_checkout_returns_full_text(self):
        before = self.packet("--snapshot")
        self.root = shutil.copytree(self.root, self.root.parent / "checkout two")
        result = self.packet("--since", before["snapshot_id"])
        self.assertEqual(result["mode"], "full")
        self.assertIn("original_observation", result["text"])

    def test_missing_receipt_returns_full_text(self):
        before = self.packet("--snapshot")
        self.env["CONTEXTFORGE_HOME"] = str(self.home.parent / "fresh home")
        result = self.packet("--since", before["snapshot_id"])
        self.assertEqual(result["mode"], "full")
        self.assertIn("original_observation", result["text"])

    def test_budget_reselects_files_and_next_packet_resends_dropped_source(self):
        first = self.packet("--snapshot")
        small_args = ("--budget", "850")
        small = self.packet("--since", first["snapshot_id"], *small_args)
        ordinary = self.packet(*small_args)
        self.assertNotIn(self.source.name, ordinary["included"])
        self.assertEqual(small["included"], ordinary["included"])
        self.assertNotIn(self.source.name, small["reused"])
        self.assertNotIn("original_observation", small["text"])
        enlarged = self.packet("--since", small["snapshot_id"])
        self.assertIn("original_observation", enlarged["text"])

    @unittest.skipUnless(shutil.which("git"), "requires Git ignore processing")
    def test_eligibility_rechecked_even_when_old_packet_is_available(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, env=self.env,
                       capture_output=True, check=True, timeout=15)
        other = self.root / "truffle_old.py"
        other.write_bytes(b"# former_content\n")
        before = self.packet("--snapshot")
        self.assertIn("former_content", before["text"])
        self.assertIn("original_observation", before["text"])
        other.unlink()
        (self.root / ".gitignore").write_bytes(b"truffle.py\n")
        after = self.packet("--since", before["snapshot_id"])
        for name in (other.name, self.source.name):
            self.assertNotIn(name, after["included"])
            self.assertNotIn(name, after["reused"])
        self.assertNotIn("former_content", after["text"])
        self.assertNotIn("original_observation", after["text"])

    def test_changed_project_guidance_is_sent_on_a_warm_query(self):
        before = self.packet("--snapshot")
        rules = self.root / ".contextforge" / "rules.md"
        rules.write_bytes(rules.read_bytes() + b"\nPreserve the existing retry policy.\n")
        result = self.packet("--since", before["snapshot_id"])
        self.assertNotIn(".contextforge/rules.md", result["reused"])
        self.assertIn("Preserve the existing retry policy.", result["text"])

    def test_query_shift_admits_only_current_matches_and_newly_pinned_inputs(self):
        extra = self.root / "cilantro.py"
        extra.write_text("# candidate_eligible_now\n", encoding="utf-8")
        pin = self.root / "chives.py"
        pin.write_text("# required_reference\n", encoding="utf-8")
        before = self.packet("--snapshot")
        self.assertNotIn(extra.name, before["included"])
        args = ("context", "cilantro", "--file", pin.name)
        after = self.cli(*args, "--since", before["snapshot_id"])
        self.assertEqual(after["included"], self.cli(*args)["included"])
        self.assertIn("candidate_eligible_now", after["text"])
        self.assertIn("required_reference", after["text"])
        self.assertNotIn("original_observation", after["text"])
        self.assertNotIn(self.source.name, after["reused"])

    def test_json_preserves_mixed_newlines_utf8_and_embedded_markdown(self):
        before = self.packet("--snapshot")
        body = "# jalapeño\r\n\n## sample.py\n```\nexample\n```\n\n# 🫑"
        self.source.write_bytes(body.encode())
        after = self.packet("--since", before["snapshot_id"])
        self.assertIn(body, after["text"])
        self.assertIn(self.source.name, self.packet("--since", after["snapshot_id"])["reused"])
