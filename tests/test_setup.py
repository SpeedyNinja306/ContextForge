import tempfile
import tomllib
import unittest
from pathlib import Path

from contextforge.setup import ADAPTERS, initialize, remove_adapters


class SetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.agents = list(ADAPTERS)

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_preview_matches_creation(self):
        preview = initialize(self.root, self.agents, True)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(preview, initialize(self.root, self.agents))
        for name in preview["created"]:
            self.assertTrue((self.root / name).exists())
        for agent, path in ADAPTERS.items():
            content = (self.root / path).read_text()
            self.assertIn("contextforge verify", content)
            self.assertIn("Never self-approve", content)
            self.assertIn(".contextforge/workflows/<mode>.md", content)
            if agent == "cursor":
                self.assertTrue(content.startswith("---\n"))
                self.assertIn("alwaysApply: true", content)

    def test_detect_without_enabling(self):
        for marker in ["pyproject.toml", "package.json", "pom.xml", "go.mod", "Cargo.toml"]:
            (self.root / marker).touch()
        initialize(self.root, [])
        self.assertFalse((self.root / "AGENTS.md").exists())
        config = (self.root / ".contextforge/config.toml").read_text()
        self.assertEqual(tomllib.loads(config), {"budget": 4000, "schema": 1, "checks": {}})
        self.assertIn('"npm", "test"', config)
        self.assertIn("pom.xml", (self.root / ".contextforge/project.md").read_text())
        self.assertIn("/runs/", (self.root / ".contextforge/.gitignore").read_text())

    def test_empty_repository_suggests_no_arbitrary_checks(self):
        initialize(self.root, [])
        self.assertNotIn("python", (self.root / ".contextforge/config.toml").read_text())

    def test_idempotent_and_preserves_manual_records(self):
        initialize(self.root, self.agents + ["codex"])
        for record in ["config.toml", "project.md", "rules.md", "handoff.md", ".gitignore"]:
            (self.root / ".contextforge" / record).write_text("mine")
        before = self.snapshot()
        report = initialize(self.root, self.agents)
        self.assertFalse(report["created"] or report["updated"])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(before["AGENTS.md"].count(b"contextforge:begin"), 1)

    def test_remove_only_owned_files(self):
        initialize(self.root, self.agents)
        before = self.snapshot()
        preview = remove_adapters(self.root, True)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(preview, remove_adapters(self.root))
        self.assertEqual(self.snapshot(), {k: v for k, v in before.items() if k not in ADAPTERS.values()})
        self.assertFalse(remove_adapters(self.root)["updated"])

    def test_preserve_original_bytes(self):
        dest = self.root / "AGENTS.md"
        for old in [b"", b"abc", b"abc\n", b"abc\n\n", b"a\r\nb\r\n", b"\xef\xbb\xbfhello"]:
            with self.subTest(old=old):
                dest.write_bytes(old)
                initialize(self.root, ["codex"])
                self.assertTrue(dest.read_bytes().startswith(old))
                self.assertNotEqual(dest.read_bytes(), old)
                remove_adapters(self.root)
                self.assertEqual(dest.read_bytes(), old)

    def test_custom_cursor_rule_is_never_overwritten(self):
        path = self.root / ADAPTERS["cursor"]
        path.parent.mkdir(parents=True)
        path.write_text("custom")
        self.assertTrue(initialize(self.root, self.agents)["warnings"])
        remove_adapters(self.root)
        self.assertEqual(path.read_text(), "custom")

    def test_duplicate_edited_or_partial_markers_are_preserved(self):
        path = self.root / "AGENTS.md"
        initialize(self.root, ["codex"])
        original = path.read_text()
        for changed in [original + original, original.replace("Build", "CHANGE"), original[:55]]:
            with self.subTest(changed=changed):
                path.write_text(changed)
                self.assertTrue(initialize(self.root, ["codex"])["warnings"])
                self.assertTrue(remove_adapters(self.root)["warnings"])
                self.assertEqual(path.read_text(), changed)

    def test_unmanaged_changes_outside_guides_are_preserved(self):
        path = self.root / "CLAUDE.md"
        initialize(self.root, ["claude"])
        path.write_bytes(b"other\n" + path.read_bytes() + b"after\n")
        remove_adapters(self.root)
        self.assertEqual(path.read_bytes(), b"other\nafter\n")

    def test_non_utf8_and_binary_are_preserved(self):
        for data in (b"\x00abc", b"\xff"):
            path = self.root / "CLAUDE.md"
            path.write_bytes(data)
            self.assertTrue(initialize(self.root, ["claude"])["warnings"])
            self.assertEqual(path.read_bytes(), data)

    def test_overrides_warn(self):
        (self.root / "AGENTS.override.md").write_text("Existing")
        self.assertIn("AGENTS.override.md", str(initialize(self.root, ["codex"])["warnings"]))

    def test_symlink_ancestor_and_leaf_refused_before_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, is_dir in [(".contextforge", True), (".cursor", True), ("CLAUDE.md", False)]:
                path = self.root / name
                try:
                    path.symlink_to(tmp if is_dir else Path(tmp) / "missing", target_is_directory=is_dir)
                except OSError:
                    self.skipTest("Symlinks unavailable")
                with self.assertRaises(ValueError):
                    initialize(self.root, self.agents)
                self.assertEqual(list(Path(tmp).iterdir()), [])
                self.assertEqual(list(self.root.iterdir()), [path])
                path.unlink()

    def test_reject_unknown_names_and_directory_in_place_of_file(self):
        with self.assertRaises(ValueError):
            initialize(self.root, ["other"])
        (self.root / "AGENTS.md").mkdir()
        with self.assertRaises(ValueError):
            initialize(self.root, self.agents)
        self.assertFalse((self.root / ".contextforge").exists())
