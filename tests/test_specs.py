"""Behavior and failure recovery for editable task records."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from contextforge.specs import add_task, create_spec, list_specs, set_task


class SpecTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.slug = "report-2"
        self.base = self.root / ".contextforge" / "specs"
        self.spec = self.base / self.slug
        self.tasks = self.spec / "tasks.md"

    def create(self):
        return create_spec(self.root, self.slug, "  Export 📚  ", "Support CSV.\nHandle missing fields.")

    def test_create_is_non_destructive_and_readable(self):
        self.assertEqual(list_specs(self.root), [])
        self.assertFalse(self.base.exists())
        record = self.create()
        self.assertEqual(record["tasks"], [])
        self.assertEqual(record["title"], "Export 📚")
        self.assertTrue(record["warnings"])
        self.assertIn("Handle missing fields.", (self.spec / "requirements.md").read_text("utf-8"))
        self.assertEqual([record], list_specs(self.root))
        self.tasks.write_text("my work")
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.create()
        self.assertEqual(self.tasks.read_text(), "my work")

    def test_records_survive_reloading_and_drafts_have_warnings(self):
        self.create()
        (self.spec / "requirements.md").write_text("# CSV\n## Acceptance criteria\n1. Export the rows.")
        (self.spec / "design.md").write_text("# Design\n## Approach\nWrite the rows individually.")
        add_task(self.root, self.slug, "  Stream rows from memory  ")
        second = add_task(self.root, self.slug, "Test missing data")
        self.assertEqual(second["warnings"], [])
        self.assertEqual(second["tasks"][0], {"number": 1, "description": "Stream rows from memory", "done": False})
        done = set_task(self.root, self.slug, 2, True)
        self.assertEqual(done, list_specs(self.root)[0])
        self.assertEqual([t["done"] for t in done["tasks"]], [False, True])
        self.assertEqual(done, set_task(self.root, self.slug, 2, True))
        self.assertEqual(second, set_task(self.root, self.slug, 2, False))
        (self.spec / "design.md").unlink()
        self.assertTrue(any("design.md" in w for w in list_specs(self.root)[0]["warnings"]))
        self.tasks.unlink()
        with self.assertRaisesRegex(ValueError, "Missing"):
            add_task(self.root, self.slug, "Do something")

    def test_markdown_comments_examples_nesting_and_line_endings(self):
        self.create()
        text = ("# Пример\r\n<!--\r\n- [x] comment\r\n-->\r\n"
                "````md\r\n- [ ] example\r\n```\r\n````\r\n"
                "1. [X] parent\r\n  *   [ ]  Étape 2  \r\n+ [x] next")
        self.tasks.write_bytes(text.encode())
        changed = set_task(self.root, self.slug, 2, True)
        expected = text.replace("[ ]  Étape", "[x]  Étape")
        self.assertEqual(self.tasks.read_bytes(), expected.encode())
        self.assertEqual([t["description"] for t in changed["tasks"]], ["parent", "Étape 2", "next"])
        add_task(self.root, self.slug, "finish")
        self.assertEqual(self.tasks.read_bytes(), (expected + "\r\n- [ ] finish\r\n").encode())

    def test_preserve_bom_and_reject_oversize_drafts(self):
        with self.assertRaisesRegex(ValueError, "512 KiB"):
            create_spec(self.root, self.slug, "Too big", "a" * 524288)
        self.assertFalse(self.spec.exists())
        self.create()
        self.tasks.write_bytes("\ufeff- [ ] Test".encode())
        set_task(self.root, self.slug, 1, True)
        self.assertEqual(self.tasks.read_bytes(), "\ufeff- [x] Test".encode())

    def test_unknown_invalid_and_injected_values(self):
        for slug in ["", "../tmp", "/dev/null", "CON", "com2", "test.", "word--word", "a/b", ".hidden"]:
            with self.subTest(slug=slug), self.assertRaises(ValueError):
                create_spec(self.root, slug, "bad")
        with self.assertRaises(ValueError):
            create_spec(self.root, self.slug, "Title\n# Inject")
        with self.assertRaises(ValueError):
            add_task(self.root, self.slug, "nonexistent")
        self.create()
        for description in ["  ", "abc\n- [x] injected", "abc\rtest", "\x00"]:
            with self.subTest(description=description), self.assertRaises(ValueError):
                add_task(self.root, self.slug, description)
        for number in [1, 0, -1, True, "1"]:
            with self.subTest(number=number), self.assertRaises(ValueError):
                set_task(self.root, self.slug, number, False)

    def test_unclosed_examples_and_concurrent_writes(self):
        self.create()
        self.tasks.write_text("~~~\n- [x] test")
        with self.assertRaisesRegex(ValueError, "code block"):
            add_task(self.root, self.slug, "new task")
        self.tasks.write_text("existing")
        lock = self.spec / ".tasks.lock"
        lock.touch()
        with self.assertRaisesRegex(ValueError, "in progress"):
            add_task(self.root, self.slug, "new task")
        self.assertTrue(lock.exists())
        lock.unlink()
        with patch("contextforge.specs.os.replace", side_effect=OSError("disk error")):
            with self.assertRaisesRegex(OSError, "disk error"):
                add_task(self.root, self.slug, "new task")
        self.assertFalse(lock.exists())
        self.assertEqual(self.tasks.read_text(), "existing")
        self.assertEqual(len(list(self.spec.iterdir())), 3)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks")
    def test_reject_symlinks_at_each_level(self):
        outside = self.root / "other"
        outside.mkdir()
        for component in (self.root / ".contextforge", self.base, self.spec):
            try:
                component.symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(str(error))
            with self.assertRaises(ValueError):
                self.create()
            with self.assertRaises(ValueError):
                list_specs(self.root)
            component.unlink()
            if component != self.spec:
                component.mkdir()
        self.create()
        outside_file = outside / "text"
        outside_file.write_text("- [ ] do not change")
        self.tasks.unlink()
        self.tasks.symlink_to(outside_file)
        with self.assertRaises(ValueError):
            set_task(self.root, self.slug, 1, True)
        self.assertEqual(outside_file.read_text(), "- [ ] do not change")


if __name__ == "__main__":
    unittest.main()
