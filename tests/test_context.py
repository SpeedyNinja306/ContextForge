import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contextforge.context import assemble


class ContextTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write(".contextforge/project.md", "Online store")
        self.write(".contextforge/rules.md", "Include unit tests")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_selection_and_determinism(self):
        self.write("src/refundProcessing.ts", "export function credit() {}")
        self.write("src/unrelated.ts", "export function credit() {}")
        self.write(".contextforge/standards/orders.md", "Follow these refund rules.")
        self.write(".contextforge/handoff.md", "Next item")
        self.write(".contextforge/specs/refund-policy/requirements.md", "Refine dates")
        self.write(".contextforge/specs/unrelated/design.md", "Refund handling")
        self.write("example.txt", "Sample ≥ 4.")
        one = assemble(self.root, "refund policy", 500, ["example.txt", "example.txt"])
        self.assertEqual(one, assemble(self.root, "refund policy", 500, ["example.txt"]))
        self.assertEqual(one["included"], [
            ".contextforge/project.md", ".contextforge/rules.md", "example.txt",
            ".contextforge/specs/refund-policy/requirements.md", ".contextforge/handoff.md",
            "src/refundProcessing.ts", ".contextforge/standards/orders.md",
        ])
        self.assertEqual(one["estimated_tokens"], (len(one["text"].encode()) + 2) // 3)
        self.assertEqual(one["omitted"], [])

    def test_budget_preserves_complete_documents(self):
        base = assemble(self.root, "", 500, [])
        self.write("src/order.py", "class Order: pass")
        limited = assemble(self.root, "order", base["estimated_tokens"], [])
        self.assertEqual(limited["text"], base["text"])
        self.assertEqual(limited["omitted"], ["src/order.py"])
        with self.assertRaisesRegex(ValueError, "Budget"):
            assemble(self.root, "", base["estimated_tokens"], ["src/order.py"])
        with self.assertRaisesRegex(ValueError, "Budget"):
            assemble(self.root, "", 1, [])
        with self.assertRaises(ValueError):
            assemble(self.root, "", 0, [])

    def test_explicit_path_checks_and_automatic_exclusions(self):
        private = [".env", "api_key.json", "keys/cert.key", "node_modules/a.md",
                   ".git/config", "src/credentials.yaml", "src/secrets.py",
                   ".contextforge/local/details.md", ".contextforge/runs/details.json",
                   "auth.json"]
        for path in private:
            self.write(path, "DO_NOT_INCLUDE")
        self.assertNotIn("DO_NOT_INCLUDE", assemble(self.root, "include", 5000, [])["text"])
        for path in [*private, "missing.md", "../x", "/etc/passwd", "p/../bad", "C:\\file.py"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                assemble(self.root, "", 5000, [path])

    def test_unlimited_can_exceed_the_largest_numeric_budget(self):
        names = [f"part{i}.md" for i in range(25)]
        for name in names:
            self.write(name, "a" * (120 * 1024))
        packet = assemble(self.root, "", None, names)
        self.assertGreater(packet["estimated_tokens"], 1_000_000)
        self.assertEqual(packet["included"][2:], names)
        self.assertEqual(packet["omitted"], [])

    def test_auth_source_and_password_reset_specs_are_selectable(self):
        self.write("src/auth/login.ts", "export function login() {}")
        self.write(".contextforge/specs/password-reset/design.md", "Reset")
        result = assemble(self.root, "password-reset", 500, ["./src/auth/login.ts"])
        self.assertIn("src/auth/login.ts", result["included"])
        self.assertIn(".contextforge/specs/password-reset/design.md", result["included"])

    def test_symlink_and_binary(self):
        file = self.write("foo.txt", "PRIVATE")
        self.write("binary.md", "PRIVATE\x00unsafe")
        try:
            (self.root / "bar.md").symlink_to(file)
            (self.root / "sym").symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink support unavailable")
        for name in ["binary.md", "bar.md", "sym/foo.txt"]:
            with self.assertRaises(ValueError):
                assemble(self.root, "", 5000, [name])
        self.assertNotIn("PRIVATE", assemble(self.root, "private", 5000, [])["text"])

    def test_search_is_bounded_but_explicit_files_still_work(self):
        self.write("a.md", "X" * 140000)
        self.write("b.md", "matching")
        with patch("contextforge.context._MAX_FILES", 1):
            result = assemble(self.root, "matching", 5000, ["b.md"])
        self.assertTrue(result["warnings"])
        self.assertIn("b.md", result["included"])
        with self.assertRaisesRegex(ValueError, "limit"):
            assemble(self.root, "", 500000, ["a.md"])

    @unittest.skipUnless(shutil.which("git"), "requires git")
    def test_gitignore_applies_before_selection(self):
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.write(".gitignore", "hidden.md\n")
        self.write("hidden.md", "PAYMENT")
        self.write("visible.md", "payment")
        result = assemble(self.root, "payment", 5000, [])
        self.assertNotIn("PAYMENT", result["text"])
        self.assertIn("payment", result["text"])
        with self.assertRaisesRegex(ValueError, "ignored"):
            assemble(self.root, "", 5000, ["hidden.md"])

    def test_missing_git_falls_back_without_leaking_ignored_files(self):
        self.write(".gitignore", "hidden.md\n")
        self.write("hidden.md", "PAYMENT")
        with patch("contextforge.context.subprocess.run", side_effect=FileNotFoundError):
            result = assemble(self.root, "payment", 5000, [])
        self.assertNotIn("PAYMENT", result["text"])
        self.assertTrue(result["warnings"])
