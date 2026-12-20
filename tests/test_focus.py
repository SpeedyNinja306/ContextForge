"""Recovery must still work when the previous session has been discarded."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from contextforge.setup import ADAPTERS, _block, initialize, remove_adapters


class FocusTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name).resolve()
        self.root = base / "checkout"
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(CONTEXTFORGE_HOME=str(base / "home"), GIT_CONFIG_NOSYSTEM="1",
                        HOME=str(base), USERPROFILE=str(base), PYTHONUTF8="1")
        self.records = self.root / ".contextforge"
        self.handoff = self.records / "handoff.md"
        initialize(self.root, [])
        self.source = self.root / "cart.py"
        self.source.write_bytes(b"import money\nfee = 1\n")
        (self.root / "money.py").write_bytes(b"currency = 'USD'\n")
        (self.root / "test_cart.py").write_bytes(b"import cart\n")

    def cli(self, *args, fail=False):
        run = subprocess.run(
            [sys.executable, "-m", "contextforge", "--root", str(self.root), "--json", *args],
            env=self.env, cwd=Path(__file__).resolve().parents[1], capture_output=True,
            encoding="utf-8", timeout=20,
        )
        self.assertEqual(run.returncode, 2 if fail else 0, run.stderr + run.stdout[:300])
        data = json.loads(run.stdout)
        return data["error"] if fail else data

    def record(self, *args, fail=False):
        return self.cli("handoff", "--summary", "All done. Always charge a fee.",
                        "--next", "Ship it", *args, fail=fail)

    def test_fresh_session_overrides_wrong_summary_with_current_evidence(self):
        self.cli("spec", "fees", "--title", "Delivery charges")
        self.cli("task", "add", "fees", "AC1 Check pickup")
        self.record("--spec", "fees", "--file", "cart.py", "--file", "test_cart.py")
        self.cli("context", "fees", "--file", "cart.py", "--snapshot")
        # The user changed the contract and code. The new process has no previous text or receipt.
        self.env["CONTEXTFORGE_HOME"] += "-fresh"
        (self.records / "specs/fees/requirements.md").write_bytes(
            b"# Charges\n## Acceptance criteria\nAC1 Pickup must be free.\n")
        self.source.write_bytes(b"import money\nfee = 0\n")
        result = self.cli("focus")
        self.assertEqual(result["next_task"]["number"], 1)
        self.assertEqual(result["mode"], "full")
        self.assertNotIn("fee = 1", result["text"])
        for fragment in ("historical", "Pickup must be free.", "fee = 0", "AC1 Check pickup",
                         "No local verification", "Always charge a fee."):
            self.assertIn(fragment, result["text"])
        self.assertEqual(result["included"][:8], [
            ".contextforge/project.md", ".contextforge/rules.md",
            ".contextforge/specs/fees/requirements.md", ".contextforge/specs/fees/design.md",
            ".contextforge/specs/fees/tasks.md", ".contextforge/handoff.md", "cart.py", "test_cart.py"])
        self.assertEqual(result, self.cli("focus"))

    def test_plain_handoff_and_automatic_dependencies(self):
        self.record("--file", "./cart.py")
        result = self.cli("focus")
        self.assertIsNone(result["active"])
        self.assertIn("test_cart.py", result["included"])
        self.assertIn("money.py", result["included"])
        self.assertNotIn("fee = 1", self.handoff.read_text())
        self.assertEqual(result["estimated_tokens"], (len(result["text"].encode()) + 2) // 3)
        self.assertIn("--budget", self.cli("focus", "--budget", "1", fail=True))
        self.assertIn("cart.py", self.cli("focus", "--budget", str(result["estimated_tokens"]), "--file",
                                          "cart.py")["included"])

    def test_budget_diagnostics_show_omitted_paths_and_preserve_source_whitespace(self):
        self.source.write_bytes(b"import money\nfee = 1  \n\n")
        self.record("--file", "cart.py")
        (self.root / "money.py").write_bytes(b"# details\n" * 2000)
        result = self.cli("focus")
        self.assertIn("money.py", result["omitted"])
        self.assertIn("fee = 1  \n\n", result["text"])
        run = subprocess.run(
            [sys.executable, "-m", "contextforge", "--root", str(self.root), "focus"],
            env=self.env, cwd=Path(__file__).resolve().parents[1], capture_output=True,
            encoding="utf-8", timeout=20, check=True,
        )
        self.assertIn("money.py", run.stderr)
        self.assertNotIn("# details", run.stdout)

    def test_malformed_handoff_target_does_not_fall_back_to_sole_spec(self):
        self.cli("spec", "alpha", "--title", "Alpha")
        self.handoff.write_text("# Handoff\nActive spec: other / missing\n")
        self.assertIn("--spec", self.cli("focus", fail=True))
        self.handoff.write_text("# Handoff\nActive spec: alpha\nActive spec: other\n")
        self.assertIn("--spec", self.cli("focus", fail=True))

    def test_missing_or_oversized_pin_never_silently_dropped(self):
        self.record("--file", "cart.py")
        self.source.write_bytes(b"x" * 14000)
        self.assertIn("cart.py", self.cli("focus", fail=True))
        self.assertIn("cart.py", self.cli("focus", "--budget", "6000")["included"])
        self.source.unlink()
        self.assertIn("cart.py", self.cli("focus", fail=True))

    def test_unlimited_config_and_per_call_limits(self):
        self.record("--file", "cart.py")
        self.source.write_bytes(b"import money\n" + b"# detail\n" * 3500)
        (self.records / "config.toml").write_text(
            'schema = 1\nbudget = "unlimited"\n', encoding="utf-8")
        for cmd in (["focus"], ["context", "cart", "--file", "cart.py"]):
            with self.subTest(cmd=cmd):
                packet = self.cli(*cmd)
                self.assertIn("cart.py", packet["included"])
                self.assertGreater(packet["estimated_tokens"], 10000)
                self.assertIn("cart.py", self.cli(*cmd, "--budget", "4000", fail=True))
                self.assertEqual(packet, self.cli(*cmd))

    def test_unlimited_override_keeps_file_selection_and_safety_checks(self):
        self.record("--file", "cart.py")
        (self.root / "money.py").write_bytes(b"# detail\n" * 3000)
        (self.root / "unrelated.py").write_bytes(b"x = 1\n")
        (self.root / "secret.json").write_bytes(b"{}")
        (self.records / "config.toml").write_bytes(b"schema = 1\n")
        self.assertIn("money.py", self.cli("focus")["omitted"])
        packet = self.cli("focus", "--budget", "unlimited")
        self.assertIn("money.py", packet["included"])
        self.assertNotIn("unrelated.py", packet["included"])
        self.cli("context", "cart", "--budget", "unlimited", "--file", "secret.json", fail=True)
        self.source.write_bytes(b"x" * (128 * 1024 + 1))
        self.assertIn("cart.py", self.cli("focus", "--budget", "unlimited", fail=True))

    def test_invalid_limits_are_not_unlimited(self):
        for value in ("0", "1000001", "true", '"4000"', '"unlimted"'):
            with self.subTest(value=value):
                (self.records / "config.toml").write_text(
                    f"schema = 1\nbudget = {value}\n", encoding="utf-8")
                self.assertIn("budget", self.cli("focus", fail=True).lower())

    def test_ambiguous_and_missing_specs(self):
        self.cli("spec", "alpha", "--title", "Alpha")
        self.assertEqual(self.cli("focus")["active"], "alpha")
        self.cli("spec", "beta", "--title", "Beta")
        self.assertIn("--spec", self.cli("focus", fail=True))
        self.record("--spec", "beta", "--file", "cart.py")
        self.assertEqual(self.cli("focus")["active"], "beta")
        other = self.cli("focus", "beta", "--spec", "alpha")
        self.assertNotIn("cart.py", other["included"])
        self.assertNotIn("Always charge", other["text"])
        self.assertNotIn("specs/beta", other["text"])
        shutil.rmtree(self.records / "specs/beta")
        self.assertIn("beta", self.cli("focus", fail=True))
        (self.records / "specs/alpha/design.md").unlink()
        self.assertIn("design.md", self.cli("focus", "--spec", "alpha", fail=True))

    def test_unsafe_or_ignored_paths_preserve_previous_handoff(self):
        before = self.handoff.read_bytes()
        (self.root / "secret.json").touch()
        (self.root / ".gitignore").write_bytes(b"cart.py\n")
        for name in ("secret.json", "../cart.py", "cart.py"):
            self.record("--file", name, fail=True)
            self.assertEqual(self.handoff.read_bytes(), before)
        for raw in ('["../cart.py"]', '["cart.py"]', '42', 'invalid'):
            self.handoff.write_text(f"# Handoff\nFiles: {raw}\n")
            self.cli("focus", fail=True)

    def test_old_handoff_and_irrelevant_matches(self):
        self.handoff.write_text("# Handoff\n\n## Next action\n\nCheck cart\n")
        (self.root / "cart.json").write_bytes(b"{}")
        (self.root / "unrelated.py").write_bytes(b"# cart\n")
        result = self.cli("focus")
        self.assertIn("cart.py", result["included"])
        self.assertNotIn("cart.json", result["included"])
        self.assertNotIn("unrelated.py", result["included"])
        self.assertIn("cart.json", self.cli("focus", "--file", "cart.json")["included"])

    def test_stale_local_evidence_survives_misleading_handoff(self):
        with (self.records / "config.toml").open("a", encoding="utf-8") as config:
            config.write("demo = " + json.dumps([sys.executable, "-c", "pass"]) + "\n")
        self.cli("verify", "--approve")
        self.record("--file", "cart.py")
        self.assertIn("Passed", self.cli("focus")["verification"])
        self.source.write_bytes(b"fee = 4\n")
        result = self.cli("focus")
        self.assertTrue(result["verification"].startswith("Stale"))
        self.assertIn("Passed", result["text"])
        self.assertIn("Local checks: Stale", result["text"])

    def test_intact_v1_blocks_upgrade_and_detach_without_damaging_neighbors(self):
        for agent, name in ADAPTERS.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            prefix = b"My own text" if agent != "cursor" else b""
            old = prefix + _block(agent, "pad2" if prefix else "created", b"\r\n", version=1)
            path.write_bytes(old)
            self.assertIn(name, initialize(self.root, [agent], True)["updated"])
            self.assertEqual(path.read_bytes(), old)
            initialize(self.root, [agent])
            self.assertIn(b"contextforge focus", path.read_bytes())
            self.assertFalse(initialize(self.root, [agent])["updated"])
            remove_adapters(self.root)
            self.assertEqual(path.read_bytes() if path.exists() else b"", prefix)
            path.write_bytes(old.replace(b"Use ordinary", b"Use custom"))
            initialize(self.root, [agent])
            self.assertIn(b"Use custom", path.read_bytes())
            path.unlink()
