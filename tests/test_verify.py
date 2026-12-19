"""Integration tests for approval, execution, receipts and staleness."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contextforge.verify import latest, verify


def python(code="pass"):
    return [sys.executable, "-c", code]


class VerifyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "project"
        self.home = base / "local"
        self.root.mkdir()
        self.cf = self.root / ".contextforge"
        self.cf.mkdir()
        env = patch.dict(os.environ, CONTEXTFORGE_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.checks = {"test": python("print('hello')")}

    def test_local_approval_is_bound_to_project_and_argv(self):
        self.assertIsNone(latest(self.root))
        with self.assertRaisesRegex(ValueError, "--approve"):
            verify(self.root, self.checks, 5)
        self.assertFalse(self.home.exists())
        report = verify(self.root, self.checks, 5, approved=True)
        self.assertTrue(report["ok"])
        self.assertEqual(report["checks"][0]["output"].strip(), "hello")
        self.assertTrue(verify(self.root, self.checks, 5)["ok"])
        with self.assertRaisesRegex(ValueError, "--approve"):
            verify(self.root, {"test": python("raise Exception()")}, 5)
        other = self.root.parent / "copy"
        other.mkdir()
        with self.assertRaisesRegex(ValueError, "--approve"):
            verify(other, self.checks, 5)

    def test_trust_path_can_have_parent_segments(self):
        with patch.dict(os.environ, CONTEXTFORGE_HOME=str(self.root / ".." / "local")):
            self.assertTrue(verify(self.root, self.checks, 5, True)["ok"])
        self.assertTrue(latest(self.root)["ok"])

    def test_cannot_store_trust_in_checkout(self):
        with patch.dict(os.environ, CONTEXTFORGE_HOME=str(self.root / ".cache")):
            with self.assertRaisesRegex(ValueError, "outside the project"):
                verify(self.root, self.checks, 5, True)

    def test_empty_and_invalid_checks(self):
        for checks in [{}, {"a": []}, {"test": "echo x"}, {"a": [None]}, {"a": ["\0"]}]:
            with self.subTest(checks=checks), self.assertRaises(ValueError):
                verify(self.root, checks, 5, True)
        with self.assertRaises(ValueError):
            verify(self.root, self.checks, 0, True)

    def test_output_is_bounded_and_never_in_receipts(self):
        results = verify(self.root, {
            "failing": python("print('a' * 1000000 + 'diagnostic'); raise SystemExit(5)"),
            "missing": [str(self.root / "no-such-binary")],
            "passing": python(),
        }, 10, True)
        self.assertFalse(results["ok"])
        self.assertEqual([c["status"] for c in results["checks"]], ["failed", "error", "passed"])
        failure = results["checks"][0]
        self.assertEqual(failure["returncode"], 5)
        self.assertLessEqual(len(failure["output"]), 4096)
        self.assertIn("diagnostic", failure["output"])
        self.assertNotIn("diagnostic", (self.root / results["receipt"]).read_text())
        self.assertFalse(latest(self.root)["ok"])

    def test_timeout(self):
        report = verify(self.root, {"slow": python("import time; time.sleep(30)")}, 1, True)
        self.assertFalse(report["ok"])
        self.assertEqual(report["checks"][0]["status"], "timeout")

    def test_interrupted_run_invalidates_previous_pass(self):
        self.assertTrue(verify(self.root, self.checks, 5, True)["ok"])
        with patch("contextforge.verify._run", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                verify(self.root, self.checks, 5)
        self.assertIsNone(latest(self.root))

    def test_mutation_during_check_invalidates_evidence(self):
        result = verify(self.root, {
            "write": python("from pathlib import Path; Path('main.py').write_text('pass')"),
        }, 5, True)
        self.assertTrue(result["stale"])
        self.assertFalse(result["ok"])
        self.assertTrue(latest(self.root)["stale"])

    def test_staleness_excludes_bookkeeping_but_covers_source_and_config(self):
        src = self.root / "demo.py"
        src.write_text("pass")
        verify(self.root, self.checks, 5, True)
        tasks = self.cf / "specs" / "new" / "tasks.md"
        tasks.parent.mkdir(parents=True)
        tasks.write_text("done")
        (self.cf / "handoff.md").write_text("finished")
        self.assertTrue(latest(self.root)["ok"])
        src.write_text("fail")
        self.assertTrue(latest(self.root)["stale"])
        self.assertFalse(latest(self.root)["ok"])
        src.write_text("pass")
        (self.cf / "config.toml").write_text("schema = 1")
        self.assertTrue(latest(self.root)["stale"])

    def test_receipt_tampering_rejected(self):
        report = verify(self.root, self.checks, 5, True)
        (self.root / report["receipt"]).write_text('{"ok":true}')
        with self.assertRaisesRegex(ValueError, "modified"):
            latest(self.root)

    def test_receipts_directory_cannot_redirect_writes(self):
        try:
            (self.cf / "runs").symlink_to(self.root.parent, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaisesRegex(ValueError, "redirected"):
            verify(self.root, self.checks, 5, True)
