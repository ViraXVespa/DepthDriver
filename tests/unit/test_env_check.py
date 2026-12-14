"""The environment check, tested without a real machine: every probe goes
through a fake runner and temp directories, so each fact can be broken one
at a time and the check must name exactly that fact."""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up while it loads
    spec.loader.exec_module(module)
    return module


env_check = load_tool("env_check")


class FakeRun:
    """Answers probe commands from (predicate, result) pairs, first match
    wins; anything unlisted fails, so an unexpected probe cannot pass."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, cmd, timeout=20):
        self.calls.append(cmd)
        for predicate, result in self.answers:
            if predicate(cmd):
                return result
        return 1, ""


class World:
    """A fake machine in a temp dir: a shared checkout with the venv, one
    linked worktree, a home with the Playwright cache. Every fact starts
    true; a test breaks one and checks the report names it."""

    def __init__(self, tmp: str):
        base = Path(tmp).resolve()
        self.main = base / "DepthDriver"
        self.work = base / "DD-work"
        self.home = base / "home"
        self.venv = self.main / ".venv"
        (self.venv / "bin").mkdir(parents=True)
        (self.venv / "bin" / "python").touch()
        self.work.mkdir()
        cache = self.home / ".cache" / "ms-playwright" / "chromium-1255"
        cache.mkdir(parents=True)
        self.version = "3.12.3"
        self.playwright_rc = 0
        self.gh = (0, "github.com\n  ✓ Logged in to github.com account testuser (x)\n")
        self.main_status = (0, "")
        self.cwd = self.work

    def runner(self) -> FakeRun:
        porcelain = (
            f"worktree {self.main}\nHEAD aaa\nbranch refs/heads/main\n\n"
            f"worktree {self.work}\nHEAD bbb\nbranch refs/heads/env-check\n"
        )
        return FakeRun([
            (lambda c: "rev-parse" in c, (0, f"{self.main}/.git\n")),
            (lambda c: "worktree" in c, (0, porcelain)),
            (lambda c: "branch" in c, (0, "main\n")),
            (lambda c: c[:1] == ["git"] and "status" in c and c[2] == str(self.main),
             self.main_status),
            (lambda c: c[:1] == ["git"] and "status" in c, (0, "")),
            (lambda c: c == ["git", "--version"], (0, "git version 2.43.0\n")),
            (lambda c: c[:1] == ["gh"], self.gh),
            (lambda c: "import playwright" in " ".join(c), (self.playwright_rc, "")),
            (lambda c: "sys.version_info" in " ".join(c), (0, self.version + "\n")),
        ])

    def collect(self, **overrides):
        args = dict(repo=self.work, cwd=self.cwd, env={}, home=self.home,
                    runner=self.runner(), prefix=str(self.venv))
        args.update(overrides)
        return env_check.collect(**args)

    def item(self, items, name):
        return next(i for i in items if i.name == name)


class EnvCheckWorld(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = World(tmp.name)

    def test_the_standard_setup_is_ready(self):
        items = self.world.collect()
        self.assertTrue(env_check.ready(items), env_check.report(items, self.world.work, self.world.work))
        by_name = {i.name: i for i in items}
        self.assertEqual(by_name["Repo venv"].status, "ok")
        self.assertIn("3.12.3", by_name["Repo venv"].detail)
        self.assertEqual(by_name["This interpreter"].status, "ok")
        self.assertEqual(by_name["Playwright"].status, "ok")
        self.assertIn("chromium-1255", by_name["Playwright"].detail)
        self.assertIn("testuser", by_name["GitHub CLI (gh)"].detail)
        self.assertEqual(by_name["Worktree"].status, "ok")
        self.assertIn("env-check", by_name["Worktree"].detail)
        self.assertEqual(by_name["Shared checkout"].status, "ok")
        # The optional facts never hold the verdict hostage.
        self.assertFalse(by_name["Godot (optional)"].required)
        self.assertFalse(by_name["Live-proof queue (optional)"].required)

    def test_the_wrong_interpreter_is_named(self):
        items = self.world.collect(prefix="/usr")
        item = self.world.item(items, "This interpreter")
        self.assertEqual(item.status, "fail")
        self.assertIn(str(self.world.venv / "bin" / "python"), item.fix)
        self.assertFalse(env_check.ready(items))

    def test_a_missing_venv_is_named_and_the_rest_degrade_to_notes(self):
        (self.world.venv / "bin" / "python").unlink()
        items = self.world.collect()
        item = self.world.item(items, "Repo venv")
        self.assertEqual(item.status, "fail")
        self.assertIn(str(self.world.venv), item.detail)
        self.assertEqual(self.world.item(items, "Playwright").status, "note")
        self.assertEqual(self.world.item(items, "This interpreter").status, "note")
        self.assertFalse(env_check.ready(items))

    def test_a_venv_in_the_worktree_itself_is_found(self):
        (self.world.venv / "bin" / "python").unlink()
        own = self.world.work / ".venv" / "bin"
        own.mkdir(parents=True)
        (own / "python").touch()
        items = self.world.collect(prefix=str(self.world.work / ".venv"))
        item = self.world.item(items, "Repo venv")
        self.assertEqual(item.status, "ok")
        self.assertIn("own venv", item.detail)

    def test_an_old_venv_python_is_named(self):
        self.world.version = "3.10.4"
        item = self.world.item(self.world.collect(), "Repo venv")
        self.assertEqual(item.status, "fail")
        self.assertIn("3.10.4", item.detail)
        self.assertIn("3.11", item.detail)

    def test_playwright_not_importable_is_named(self):
        self.world.playwright_rc = 1
        item = self.world.item(self.world.collect(), "Playwright")
        self.assertEqual(item.status, "fail")
        self.assertIn("not importable", item.detail)
        self.assertIn("pip", item.fix)

    def test_playwright_without_a_downloaded_browser_is_named(self):
        cache = self.world.home / ".cache" / "ms-playwright" / "chromium-1255"
        cache.rmdir()
        item = self.world.item(self.world.collect(), "Playwright")
        self.assertEqual(item.status, "fail")
        self.assertIn("playwright install chromium", item.fix)

    def test_working_in_the_shared_checkout_is_named(self):
        items = self.world.collect(cwd=self.world.main)
        item = self.world.item(items, "Worktree")
        self.assertEqual(item.status, "fail")
        self.assertIn("shared checkout", item.detail)
        self.assertIn("worktree add", item.fix)
        self.assertFalse(env_check.ready(items))

    def test_running_outside_the_repo_is_named(self):
        items = self.world.collect(cwd=self.world.home)
        item = self.world.item(items, "Worktree")
        self.assertEqual(item.status, "fail")
        self.assertIn("not inside this repo", item.detail)

    def test_a_dirty_shared_checkout_is_named(self):
        self.world.main_status = (0, " M depthdriver/core/check.py\n?? notes.txt\n")
        item = self.world.item(self.world.collect(), "Shared checkout")
        self.assertEqual(item.status, "fail")
        self.assertIn("2 uncommitted change(s)", item.detail)
        self.assertIn("check.py", item.detail)

    def test_gh_signed_out_is_named(self):
        self.world.gh = (1, "You are not logged into any GitHub hosts.")
        item = self.world.item(self.world.collect(), "GitHub CLI (gh)")
        self.assertEqual(item.status, "fail")
        self.assertIn("gh auth login", item.fix)


class OptionalFacts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()

    def test_godot_bin_pointing_at_a_real_binary_is_ok(self):
        binary = self.home / "godot"
        binary.touch()
        runner = FakeRun([(lambda c: c[1:] == ["--version"], (0, "4.7.2.stable\n"))])
        item = env_check.check_godot({"GODOT_BIN": str(binary)}, self.home, runner)
        self.assertEqual(item.status, "ok")
        self.assertIn("4.7.2", item.detail)
        self.assertFalse(item.required)

    def test_godot_bin_pointing_nowhere_is_a_note_not_a_failure(self):
        item = env_check.check_godot({"GODOT_BIN": str(self.home / "gone")},
                                     self.home, FakeRun([]), which=lambda name: None)
        self.assertEqual(item.status, "note")
        self.assertIn("missing file", item.detail)

    def test_no_godot_anywhere_is_a_note(self):
        item = env_check.check_godot({}, self.home, FakeRun([]), which=lambda name: None)
        self.assertEqual(item.status, "note")
        self.assertIn("game-side", item.detail)

    def test_the_queue_tool_is_found_by_its_usual_place(self):
        tool = self.home / "workspace" / "laptop-queue.py"
        tool.parent.mkdir(parents=True)
        tool.touch()
        item = env_check.check_queue({}, self.home)
        self.assertEqual(item.status, "ok")
        self.assertFalse(item.required)

    def test_no_queue_tool_is_a_note(self):
        item = env_check.check_queue({}, self.home)
        self.assertEqual(item.status, "note")


class ReportShape(unittest.TestCase):
    def test_parse_worktrees_reads_branches_and_detached(self):
        text = ("worktree /a\nHEAD 1\nbranch refs/heads/main\n\n"
                "worktree /b\nHEAD 2\ndetached\n")
        self.assertEqual(env_check.parse_worktrees(text),
                         [(Path("/a"), "main"), (Path("/b"), None)])

    def test_the_venv_remedy_names_this_platforms_python(self):
        # Issue #1851: the remedy text follows the platform the check
        # runs on — Scripts\python.exe on Windows, bin/python elsewhere.
        import tempfile as _tempfile

        with _tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(env_check.venv_paths, "_is_nt", return_value=True):
            item, _venv = env_check.check_venv(Path(tmp), None, lambda cmd: (0, ""))
        self.assertIn("Scripts", item.fix)
        self.assertIn("python.exe", item.fix)

    def test_main_returns_zero_when_ready_and_one_when_not(self):
        good = [env_check.Item("Repo venv", "ok", "fine")]
        bad = [env_check.Item("Repo venv", "fail", "gone", fix="make one")]
        for items, want in ((good, 0), (bad, 1)):
            with mock.patch.object(env_check, "collect", return_value=items):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(env_check.main(), want)
            self.assertIn("READY" if want == 0 else "NOT READY", out.getvalue())


if __name__ == "__main__":
    unittest.main()
