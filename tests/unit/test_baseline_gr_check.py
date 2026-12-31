"""The GameRight baselines gate (tools/baseline_gr_check.py):
the locator, the absent-tooling pass, the required-mode failure
CI demands, and the verdict of the real adjudication carried
through — the parallel adoption of issue #2241, run beside the
baseline pawl.

What it runs is GameRight's own adjudication, `gameright prove
file-cap --baseline-base <base>`: an entry that rose since the
base without a raise record standing on it fails the run.
GameRight is installed tooling, never a runtime dependency, so
the tool is located (env, PATH, the prescribed venv), never
imported.
"""
import importlib.util
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "baseline_gr_check", REPO / "tools" / "baseline_gr_check.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

locate_spec = importlib.util.spec_from_file_location(
    "gameright_locate", REPO / "tools" / "gameright_locate.py")
locate = importlib.util.module_from_spec(locate_spec)
locate_spec.loader.exec_module(locate)


def stub_gameright(tmp: str, exit_code: int, version: str = "9.9.9") -> Path:
    """A stand-in `gameright` executable: answers --version with the
    given version, records any other call's arguments, and exits with
    the given code."""
    path = Path(tmp) / "gameright"
    path.write_text("#!/bin/sh\n"
                    "if [ \"$1\" = \"--version\" ]; then\n"
                    f"  echo \"gameright {version}\"\n"
                    "  exit 0\n"
                    "fi\n"
                    f"echo \"$@\" > {tmp}/args.txt\n"
                    f"exit {exit_code}\n")
    path.chmod(0o755)
    return path


def run_gate(argv: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with mock.patch.object(gate.sys, "argv", ["baseline_gr_check.py", *argv]), \
            redirect_stdout(out), redirect_stderr(out):
        code = gate.main()
    return code, out.getvalue()


class BaselineGrCheck(unittest.TestCase):
    def test_env_var_wins_the_locator(self):
        with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": "/somewhere/gameright"}):
            self.assertEqual(gate.find_gameright(), "/somewhere/gameright")

    def test_no_install_locates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(locate.shutil, "which", return_value=None), \
                mock.patch.object(locate.Path, "home", return_value=Path(tmp)):
            self.assertIsNone(gate.find_gameright())

    def test_absent_tooling_passes_with_the_skip_named(self):
        with mock.patch.object(gate, "find_gameright", return_value=None), \
                mock.patch.dict(os.environ, {}, clear=True):
            code, out = run_gate(["--base", "HEAD"])
        self.assertEqual(code, 0)
        self.assertIn("cannot run here", out)

    def test_absent_tooling_fails_when_required(self):
        with mock.patch.object(gate, "find_gameright", return_value=None), \
                mock.patch.dict(os.environ, {"BASELINE_GR_REQUIRED": "1"}, clear=True):
            code, out = run_gate(["--base", "HEAD"])
        self.assertEqual(code, 1)
        self.assertIn("has failed, not passed", out)

    def test_the_adjudication_runs_against_the_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 0)
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}, clear=True):
                code, out = run_gate(["--base", "BASESHA"])
            self.assertEqual(code, 0)
            args = Path(tmp, "args.txt").read_text()
            self.assertIn("prove file-cap", args)
            self.assertIn("--baseline-base BASESHA", args)
            self.assertIn("no upward re-save without its raise record", out)

    def test_the_adjudications_refusal_is_carried(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 3)
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}, clear=True):
                code, out = run_gate(["--base", "BASESHA"])
            self.assertEqual(code, 1)
            self.assertIn("refuses this change", out)
            self.assertIn("claim row under the branch's context", out)
            self.assertIn("baselines_depthdriver", out)

    def test_an_unnamed_version_is_not_judged_with(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 0, version="")
            # An empty --version answer names no version: the stub
            # still exits 0, so blank the line it prints instead.
            exe.write_text("#!/bin/sh\n"
                           "if [ \"$1\" = \"--version\" ]; then\n"
                           "  echo \"gameright\"\n"
                           "  exit 0\n"
                           "fi\n"
                           "exit 0\n")
            exe.chmod(0o755)
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}, clear=True):
                code, out = run_gate(["--base", "HEAD"])
            self.assertEqual(code, 0)
            self.assertIn("cannot be named", out)


if __name__ == "__main__":
    unittest.main()
