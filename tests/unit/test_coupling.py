"""The coupling tool (tools/coupling.py, issue #2112): the advance
guards are the pattern's safety — a partner is fast-forwarded only
when it stands clean on its declared branch, and every other state
is a printed note with the tree left alone and exit 0. These tests
build real git repos in a temp dir and run the advance verb against
them; the pip/venv half of setup is not exercised here (it is
proven by the coupling's own demonstrations), only its config
half, and only where the host's git keeps repo-local config.
"""
import argparse
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "coupling", REPO / "tools" / "coupling.py")
coupling = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coupling)

IDENT = ("-c", "user.name=Coupling Test", "-c",
         "user.email=coupling-test@example.invalid")


def git(cwd: Path, *args: str) -> str:
    run = subprocess.run(["git", "-C", str(cwd), *args],
                         capture_output=True, text=True)
    if run.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {run.stderr}")
    return run.stdout.strip()


def make_repo(path: Path, text: str = "one\n") -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main", ".")
    (path / "file.txt").write_text(text, encoding="utf-8")
    git(path, "add", ".")
    git(path, *IDENT, "commit", "-q", "-m", "first")
    return path


def commit_more(path: Path, text: str, message: str) -> str:
    (path / "file.txt").write_text(text, encoding="utf-8")
    git(path, "add", ".")
    git(path, *IDENT, "commit", "-q", "-m", message)
    return git(path, "rev-parse", "HEAD")


class CouplingAdvanceTests(unittest.TestCase):
    """Layout per test: <tmp>/host (the consumer repo), <tmp>/Partner
    (a clone of <tmp>/origin), so the declared sibling default
    resolves the partner with no config at all."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="dd-coupling-")
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.origin = make_repo(base / "origin-src")
        git(base, "clone", "-q", "--bare", str(self.origin),
            str(base / "origin"))
        self.partner = base / "Partner"
        git(base, "clone", "-q", str(base / "origin"), str(self.partner))
        self.host = make_repo(base / "host")
        self.partners = [{"name": "partner",
                          "url": str(base / "origin"),
                          "dir": "Partner", "branch": "main"}]

    def advance(self) -> tuple[int, str]:
        import io
        from contextlib import redirect_stdout
        out = io.StringIO()
        with redirect_stdout(out):
            rc = coupling.cmd_advance(self.host, self.partners)
        return rc, out.getvalue()

    def partner_head(self) -> str:
        return git(self.partner, "rev-parse", "HEAD")

    def publish(self, text: str = "two\n") -> str:
        """A new commit on the origin's main, from a side clone."""
        side = Path(self._tmp.name) / "side"
        if not side.exists():
            git(Path(self._tmp.name), "clone", "-q",
                str(Path(self._tmp.name) / "origin"), str(side))
        head = commit_more(side, text, "second")
        git(side, "push", "-q", "origin", "main")
        return head

    def test_advance_fast_forwards_a_clean_partner(self) -> None:
        new_head = self.publish()
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertEqual(self.partner_head(), new_head)
        self.assertIn("advanced", out)

    def test_advance_at_main_is_a_quiet_note(self) -> None:
        before = self.partner_head()
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertEqual(self.partner_head(), before)
        self.assertIn("already at main", out)

    def test_advance_leaves_a_dirty_partner_alone(self) -> None:
        new_head = self.publish()
        (self.partner / "file.txt").write_text("wip\n", encoding="utf-8")
        before = self.partner_head()
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertNotEqual(before, new_head)
        self.assertEqual(self.partner_head(), before)
        self.assertIn("uncommitted work", out)

    def test_advance_leaves_a_wrong_branch_alone(self) -> None:
        self.publish()
        git(self.partner, "checkout", "-q", "-b", "feature")
        before = self.partner_head()
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertEqual(self.partner_head(), before)
        self.assertIn("not main", out)

    def test_advance_leaves_a_diverged_partner_alone(self) -> None:
        self.publish()
        commit_more(self.partner, "local\n", "local only")
        before = self.partner_head()
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertEqual(self.partner_head(), before)
        self.assertIn("diverged", out)

    def test_advance_missing_partner_is_a_note_not_a_failure(self) -> None:
        import shutil
        shutil.rmtree(self.partner)
        rc, out = self.advance()
        self.assertEqual(rc, 0)
        self.assertIn("no checkout", out)


class CouplingConfigTests(unittest.TestCase):
    """The config half, where the host's git keeps repo-local keys.
    A wrapping git (this VM's agent shells) quarantines keys it
    does not recognise; there the read-back never matches and the
    test skips itself, naming the environment as the reason."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="dd-coupling-cfg-")
        self.addCleanup(self._tmp.cleanup)
        self.host = make_repo(Path(self._tmp.name) / "host")

    def config_stands(self, key: str, value: str) -> bool:
        coupling._set_config(self.host, key, value)
        run = subprocess.run(["git", "-C", str(self.host), "config", key],
                             capture_output=True, text=True)
        return run.returncode == 0 and run.stdout.strip() == value

    def test_partner_path_config_wins_over_the_sibling_default(self) -> None:
        if not self.config_stands("coupling.partner.path", "/elsewhere/Partner"):
            self.skipTest("this host's git wrapper quarantines "
                          "repo-local config keys (protocol/coupling.md)")
        partner = {"name": "partner", "dir": "Partner", "branch": "main"}
        self.assertEqual(coupling.partner_path(self.host, partner),
                         Path("/elsewhere/Partner"))

    def test_sibling_default_without_config(self) -> None:
        partner = {"name": "partner", "dir": "Partner", "branch": "main"}
        self.assertEqual(coupling.partner_path(self.host, partner),
                         self.host.parent / "Partner")


class VenvCouplingScopeTests(unittest.TestCase):
    """An advance refreshes only the venv coupled to the tree that
    advanced — never a venv coupled to another checkout."""

    def test_marker_naming_the_tree(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dd-scope-") as tmp:
            base = Path(tmp)
            tree = make_repo(base / "GameRight")
            venv = base / "venv"
            venv.mkdir()
            (venv / "coupling.json").write_text(
                '{"partner": "gameright", "path": "%s", "head": null, '
                '"packages": []}' % tree, encoding="utf-8")
            self.assertTrue(coupling._venv_coupled_to(venv, tree))
            other = make_repo(base / "Other")
            self.assertFalse(coupling._venv_coupled_to(venv, other))

    def test_no_marker_no_coupling(self) -> None:
        with tempfile.TemporaryDirectory(prefix="dd-scope-") as tmp:
            base = Path(tmp)
            self.assertFalse(
                coupling._venv_coupled_to(base / "venv", base / "tree"))


class CouplingStampTests(unittest.TestCase):
    """roadmap_check's stamp: a venv carrying the coupling marker
    names the coupled tree's live HEAD; a venv without one earns
    no stamp."""

    def load_gate(self):
        spec = importlib.util.spec_from_file_location(
            "roadmap_check", REPO / "tools" / "roadmap_check.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        return gate

    def test_stamp_names_the_coupled_tree(self) -> None:
        gate = self.load_gate()
        with tempfile.TemporaryDirectory(prefix="dd-stamp-") as tmp:
            base = Path(tmp)
            tree = make_repo(base / "GameRight")
            venv = base / "venv"
            (venv / "bin").mkdir(parents=True)
            exe = venv / "bin" / "gameright"
            exe.write_text("#!/bin/sh\n", encoding="utf-8")
            (venv / "coupling.json").write_text(
                '{"partner": "gameright", "path": "%s", "head": null, '
                '"packages": []}' % tree, encoding="utf-8")
            stamp = gate.coupling_stamp(str(exe))
            head = git(tree, "rev-parse", "--short", "HEAD")
            self.assertEqual(stamp, f"coupled tree gameright @ {head}")

    def test_no_marker_no_stamp(self) -> None:
        gate = self.load_gate()
        with tempfile.TemporaryDirectory(prefix="dd-stamp-") as tmp:
            venv = Path(tmp) / "venv"
            (venv / "bin").mkdir(parents=True)
            exe = venv / "bin" / "gameright"
            exe.write_text("#!/bin/sh\n", encoding="utf-8")
            self.assertIsNone(gate.coupling_stamp(str(exe)))


if __name__ == "__main__":
    unittest.main()
