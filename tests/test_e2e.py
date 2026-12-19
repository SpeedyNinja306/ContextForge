"""Exercise the public CLI in fresh processes, as separate coding sessions would."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SOURCE_ROOT = Path(__file__).resolve().parents[1]


class CLISessions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.root = base / "project with spaces"
        self.root.mkdir()
        self.state = self.root / ".contextforge"
        self.env = {
            **os.environ,
            "CONTEXTFORGE_HOME": str(base / "settings"),
            "HOME": str(base),
            "USERPROFILE": str(base),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUTF8": "1",
        }

    def cli(self, *args, ok=True):
        result = subprocess.run(
            [sys.executable, "-m", "contextforge", "--root", str(self.root), *args],
            cwd=SOURCE_ROOT, capture_output=True, encoding="utf-8",
            env=self.env, timeout=20,
        )
        message = f"{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}"
        self.assertNotIn("Traceback", message, message)
        if ok:
            self.assertEqual(result.returncode, 0, message)
        else:
            self.assertGreater(result.returncode, 0, message)
        return result.stdout if ok else result.stderr + result.stdout

    def set_check(self, *cmd):
        (self.state / "config.toml").write_text(
            "schema = 1\nbudget = 4000\n[checks]\nsmoke = "
            + json.dumps(cmd) + "\n", encoding="utf-8"
        )

    def tree(self):
        return {
            p.relative_to(self.root): p.read_bytes() if p.is_file() else None
            for p in self.root.rglob("*")
        }

    def start_feature(self):
        self.cli("init")
        self.cli("spec", "case-fold", "--title", "Case folding", "--brief", "Ignore case.")
        folder = self.state / "specs" / "case-fold"
        for name, section, content in (
            ("requirements.md", "Acceptance criteria", "AC1. Match Alpha to alpha."),
            ("design.md", "Approach", "Use str.casefold() before comparing tokens."),
        ):
            file = folder / name
            text = file.read_text(encoding="utf-8")
            text = text.replace(f"## {section}\n", f"## {section}\n\n{content}\n")
            file.write_text(text, encoding="utf-8")
        self.cli("task", "add", "case-fold", "Normalize search text")

    def test_install_refresh_and_detach_preserve_existing_instructions(self):
        existing = {
            Path("AGENTS.md"): b"Keep the agreed identifiers.\n",
            Path("CLAUDE.md"): b"All changes require review.\n",
            Path(".cursor/rules/team.mdc"): b"---\nalwaysApply: true\n---\nUse fixtures.\n",
        }
        for path, content in existing.items():
            target = self.root / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(content)
        before = self.tree()
        self.cli("init", "--dry-run")
        self.assertEqual(before, self.tree())
        self.cli("init")
        for filename in ("AGENTS.md", "CLAUDE.md", ".cursor/rules/contextforge.mdc"):
            self.assertIn("contextforge", (self.root / filename).read_text(encoding="utf-8").lower())
        for mode in ("onboard", "discuss", "plan", "spec", "build", "review"):
            self.assertTrue((self.state / "workflows" / f"{mode}.md").is_file())
        (self.state / "project.md").write_text("Local project knowledge\n", encoding="utf-8")
        installed = self.tree()
        self.cli("init")
        self.assertEqual(installed, self.tree())
        self.cli("detach")
        for path, content in existing.items():
            self.assertEqual((self.root / path).read_bytes(), content)
        self.assertFalse((self.root / ".cursor/rules/contextforge.mdc").exists())
        self.assertEqual((self.state / "project.md").read_bytes(), installed[Path(".contextforge/project.md")])

    def test_new_chat_can_resume_an_existing_spec(self):
        self.start_feature()
        self.cli("task", "add", "case-fold", "Check Unicode handling")
        self.set_check(sys.executable, "-c", "pass")
        self.cli("verify", "--approve")
        self.cli("task", "done", "case-fold", "1")
        self.cli("handoff", "--summary", "Normalized text", "--next", "Try Unicode names",
                 "--spec", "case-fold")
        resumed = self.cli("resume")
        self.assertIn("Try Unicode names", resumed)
        self.assertIn("case-fold", resumed)
        self.assertIn("case-fold", self.cli("--json", "status"))
        tasks = (self.state / "specs/case-fold/tasks.md").read_text(encoding="utf-8")
        self.assertIn("[x] Normalize search text", tasks)
        self.assertIn("[ ] Check Unicode handling", tasks)
        self.cli("spec", "case-fold", "--title", "Duplicate", ok=False)
        self.assertEqual(tasks, (self.state / "specs/case-fold/tasks.md").read_text(encoding="utf-8"))

    def test_missing_active_spec_does_not_hide_surviving_work(self):
        self.start_feature()
        self.cli("handoff", "--summary", "Planned", "--next", "Add a test", "--spec", "case-fold")
        self.cli("spec", "another-feature", "--title", "Another feature")
        shutil.rmtree(self.state / "specs/case-fold")
        result = self.cli("resume")
        self.assertIn("missing spec case-fold", result)
        self.assertIn("another-feature", result)
        self.assertIn("missing spec case-fold", self.cli("doctor", ok=False))

    def test_task_completion_requires_current_passing_checks(self):
        self.start_feature()
        implementation = self.root / "search.py"
        check = self.root / "check.py"
        self.set_check(sys.executable, "check.py")
        implementation.write_text("def normalize(s): return s\n", encoding="utf-8")
        check.write_text(
            "from search import normalize\n"
            "raise SystemExit(int(normalize('Alpha') != normalize('alpha')))\n", encoding="utf-8",
        )
        args = ("task", "done", "case-fold", "1")
        self.cli(*args, ok=False)
        self.cli("verify", "--approve", ok=False)
        self.cli(*args, ok=False)
        implementation.write_text("def normalize(s): return s.casefold()\n", encoding="utf-8")
        self.cli("verify")
        implementation.write_text("def normalize(s): return s\n", encoding="utf-8")
        self.cli(*args, ok=False)
        self.cli(*args, "--manual", "Skipping the configured checks", ok=False)
        implementation.write_text("def normalize(s): return s.casefold()\n", encoding="utf-8")
        self.cli("verify")
        self.cli(*args)

    def test_no_checks_requires_an_explicit_manual_observation(self):
        self.start_feature()
        self.cli("verify", ok=False)
        self.cli("task", "done", "case-fold", "1", ok=False)
        self.cli("task", "done", "case-fold", "1", "--manual", "Alpha matched alpha in search.")
        tasks = self.state / "specs/case-fold/tasks.md"
        self.assertIn("Alpha matched alpha in search.", tasks.read_text(encoding="utf-8"))
        self.cli("task", "reopen", "case-fold", "1")
        self.assertEqual(json.loads(self.cli("--json", "resume"))["next_task"]["number"], 1)

    def test_selective_adapter_and_editable_workflow(self):
        self.cli("init", "--agents", "codex")
        self.assertTrue((self.root / "AGENTS.md").exists())
        self.assertFalse((self.root / "CLAUDE.md").exists())
        self.assertFalse((self.root / ".cursor").exists())
        self.assertIn("Build", self.cli("workflow", "build"))
        guide = self.state / "workflows/build.md"
        guide.write_text("# Build\n\nCheck résumé formatting.\n", encoding="utf-8")
        self.cli("init", "--agents", "claude")
        self.assertTrue((self.root / "CLAUDE.md").exists())
        self.assertTrue((self.root / "AGENTS.md").exists())
        self.assertIn("Check résumé formatting.", self.cli("workflow", "build"))

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_clone_carries_handoff_but_not_command_approval_or_receipts(self):
        self.env = {k: v for k, v in self.env.items() if not k.startswith("GIT_")}
        self.env["GIT_CONFIG_NOSYSTEM"] = "1"

        def git(*args):
            subprocess.run(
                ["git", *args], cwd=self.root, env=self.env,
                check=True, capture_output=True, timeout=20,
            )

        git("init", "-q")
        self.start_feature()
        self.set_check(sys.executable, "-c", "pass")
        self.cli("verify", "--approve")
        self.cli("handoff", "--summary", "Checked locally", "--next", "Review case folding",
                 "--spec", "case-fold")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "-qm", "Local developer handoff")
        clone = self.root.parent / "another checkout"
        git("clone", "--quiet", "--no-local", ".", str(clone))
        self.root = clone
        self.assertFalse((clone / ".contextforge/runs").exists())
        self.assertIn("Review case folding", self.cli("resume"))
        self.cli("verify", ok=False)
        self.cli("task", "done", "case-fold", "1", ok=False)
        self.cli("verify", "--approve")

    def test_context_from_explicit_file_obeys_budget_and_rejects_escape(self):
        self.cli("init")
        (self.root / "example.py").write_text("def normalize(): pass\n", encoding="utf-8")
        context = json.loads(self.cli("--json", "context", "normalize", "--file", "example.py",
                                      "--budget", "4000"))
        self.assertIn("def normalize(): pass", context["text"])
        self.assertLessEqual(context["estimated_tokens"], 4000)
        hidden = self.root.parent / "outside.py"
        hidden.write_text("SENSITIVE_CONTENT", encoding="utf-8")
        error = self.cli("context", "normalize", "--file", "../outside.py", ok=False)
        self.assertNotIn("SENSITIVE_CONTENT", error)

    def test_command_approval_is_specific_to_the_configured_argv(self):
        self.cli("init")
        marker = self.root.parent / "invoked"
        self.set_check(sys.executable, "-c", "from pathlib import Path; Path('../invoked').touch()")
        self.cli("verify", ok=False)
        self.assertFalse(marker.exists())
        self.cli("verify", "--approve")
        self.assertTrue(marker.exists())
        marker.unlink()
        self.cli("verify")
        self.assertTrue(marker.exists())
        marker.unlink()
        self.set_check(sys.executable, "-c",
                       "from pathlib import Path; Path('../invoked').touch(); raise SystemExit(4)")
        self.cli("verify", ok=False)
        self.assertFalse(marker.exists())
        self.cli("verify", "--approve", ok=False)
        self.assertTrue(marker.exists())

    def test_malformed_config_gives_a_recoverable_diagnostic(self):
        self.cli("init")
        (self.state / "config.toml").write_text("schema = [\n", encoding="utf-8")
        self.assertIn("config.toml", self.cli("doctor", ok=False))
        self.set_check(sys.executable, "-c", "pass")
        self.cli("doctor")
        self.assertIsInstance(json.loads(self.cli("--json", "status")), dict)


if __name__ == "__main__":
    unittest.main()
