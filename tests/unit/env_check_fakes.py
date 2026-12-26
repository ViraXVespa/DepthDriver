"""The env-check tests' fake machine: the tool loader, the fake
runner and the fake world the tests in test_env_check run against, so
each fact can be broken one at a time in a temp directory."""
import importlib.util
import sys
from pathlib import Path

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
