"""The roadmap gate (tools/roadmap_check.py): the locator, the
absent-tooling pass, the required-mode failure CI demands (issue
#996), the verdict of the real check carried through, the
latest-always version contract (issue #1222: any install whose
version can be named is judged with and named; an install whose
version cannot be named is not judged with). Since the publish
form (issue #2937) the check judges the source alone — the renders
stand at the publish, unversioned — and the closure attribution
that once excused a stale committed render (issue #1310) stands
retired with the committed renders it excused.

The gate replaces `dd build-list --roadmap --check`, which guarded the
retired spec.yaml-generated docs/ROADMAP.md (issue #588). What it runs
is the GameRight tooling's own `gameright doc roadmap check` against
design/roadmap.yaml — GameRight is installed tooling, never a runtime
dependency, so the tool is located (env, PATH, the prescribed venv),
never imported.
"""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("roadmap_check", REPO / "tools" / "roadmap_check.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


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


class RoadmapCheck(unittest.TestCase):

    def test_absent_tooling_passes_with_a_plain_words_notice(self):
        import io
        from contextlib import redirect_stdout

        out = io.StringIO()
        with mock.patch.object(gate, "find_gameright", return_value=None), \
                mock.patch.dict(os.environ), redirect_stdout(out):
            # The local pass holds whatever the ambient environment says:
            # CI sets the required flag on the check steps, and these very
            # tests run under them, so the flag is cleared explicitly.
            os.environ.pop(gate.REQUIRED_ENV, None)
            self.assertEqual(gate.main(), 0)
        self.assertIn("not installed", out.getvalue())

    def test_the_check_runs_against_this_repo_and_carries_its_verdict(self):
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            for code in (0, 3):
                exe = stub_gameright(tmp, code, version="9.9.9")
                out = io.StringIO()
                with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}), redirect_stdout(out):
                    self.assertEqual(gate.main(), code)
                self.assertEqual((Path(tmp) / "args.txt").read_text().split(),
                                 ["doc", "roadmap", "check", "--root", str(REPO)])
                # The verdict names the version that produced it
                # (issue #1222): latest-always installs are told apart
                # by their provenance line, never by a pin.
                self.assertIn("judging with GameRight 9.9.9", out.getvalue())

    def test_a_version_that_cannot_be_named_is_not_judged_with(self):
        # An install that will not state its version (a broken or
        # half-installed tree) must not produce a verdict: under
        # latest-always there is no pin to compare against, so the
        # version's nameability is the whole guard (issue #1222, the
        # stale-edge answer GameRight #392 adopted). The gate reports
        # it in plain words, passes, and never runs the check.
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 1, version="not-a-version")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}), redirect_stdout(out):
                os.environ.pop(gate.REQUIRED_ENV, None)
                self.assertEqual(gate.main(), 0)
            self.assertIn("cannot be named", out.getvalue())
            self.assertFalse((Path(tmp) / "args.txt").exists())

    def test_required_mode_fails_when_tooling_is_absent(self):
        # CI sets ROADMAP_CHECK_REQUIRED on the check steps: there, a
        # gate that cannot run has failed, not passed — the vacuous
        # green is what issue #996 closes.
        import io
        from contextlib import redirect_stdout

        out = io.StringIO()
        with mock.patch.object(gate, "find_gameright", return_value=None), \
                mock.patch.dict(os.environ, {gate.REQUIRED_ENV: "1"}), redirect_stdout(out):
            self.assertEqual(gate.main(), 1)
        self.assertIn("must run here", out.getvalue())

    def test_required_mode_fails_when_the_version_cannot_be_named(self):
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 0, version="not-a-version")
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe),
                                              gate.REQUIRED_ENV: "1"}), redirect_stdout(out):
                self.assertEqual(gate.main(), 1)
            self.assertIn("failed, not passed", out.getvalue())
            self.assertFalse((Path(tmp) / "args.txt").exists())

    def test_required_mode_judges_with_a_named_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright(tmp, 3, version="9.9.9")
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe),
                                              gate.REQUIRED_ENV: "1"}):
                self.assertEqual(gate.main(), 3)
            self.assertEqual((Path(tmp) / "args.txt").read_text().split(),
                             ["doc", "roadmap", "check", "--root", str(REPO)])


def stub_gameright_speaking(tmp: str, body: str, exit_code: int,
                            version: str = "9.9.9") -> Path:
    """A stand-in `gameright` executable that answers --version, and
    for any other call prints the given body and exits with the
    given code — the failing check's voice, canned."""
    (Path(tmp) / "body.txt").write_text(body)
    path = Path(tmp) / "gameright"
    path.write_text("#!/bin/sh\n"
                    "if [ \"$1\" = \"--version\" ]; then\n"
                    f"  echo \"gameright {version}\"\n"
                    "  exit 0\n"
                    "fi\n"
                    f"cat {tmp}/body.txt\n"
                    f"exit {exit_code}\n")
    path.chmod(0o755)
    return path


BLANKED = (
    "roadmap ok: 12 milestone(s), 114 item(s), 65 done\n"
    "state NOT derived: the issue(s) cited by item agent-subject-creation "
    "(issue 720) could not be read on ViraXVespa/DepthDriver through `gh` "
    "— the issue(s) may not exist; the state shown is the source's stored "
    "status — source-state, UNMEASURED against the board\n"
    "RESULT INFO action=check problems=0\n")

OFFLINE = (
    "roadmap ok: 12 milestone(s), 114 item(s), 65 done\n"
    "state NOT derived: the GitHub CLI (`gh`) is not on PATH; the derivation "
    "was not run; the state shown is the source's stored status — "
    "source-state, UNMEASURED against the board\n"
    "RESULT INFO action=check problems=0\n")


class BlankedDerivation(unittest.TestCase):
    """Issue #956, read with #1310. A cited issue the purge deleted used
    to make the check exit 0 and compare against stored status,
    so the published block could show a milestone at 0 done while its
    slice issues were closed. The gate fails that shape. An offline run,
    which says the derivation was not run, still passes."""

    def _run(self, body: str) -> tuple[int, str]:
        import io
        from contextlib import redirect_stdout

        version = mock.Mock(returncode=0, stdout="gameright 9.9.9\n", stderr="")
        check = mock.Mock(returncode=0, stdout=body, stderr="")

        def run(args, **_kwargs):
            if "--version" in args:
                return version
            return check

        out = io.StringIO()
        with mock.patch.object(gate, "find_gameright", return_value="gameright"), \
                mock.patch.object(gate.subprocess, "run", side_effect=run), \
                redirect_stdout(out):
            code = gate.main()
        return code, out.getvalue()

    def test_an_unreadable_citation_blanking_derivation_fails(self):
        code, out = self._run(BLANKED)
        self.assertEqual(code, 1)
        self.assertIn("UNMEASURED", out)
        self.assertIn("issue #956", out)
        self.assertIn("issue #1310", out)

    def test_an_offline_unmeasured_run_still_passes(self):
        code, _out = self._run(OFFLINE)
        self.assertEqual(code, 0)
        self.assertFalse(gate.derivation_blanked(OFFLINE))

    def test_a_live_derivation_is_not_blanked(self):
        live = ("state derived live from GitHub issues: every cited "
                "item's derived state agrees with the source\n"
                "RESULT PASS action=check problems=0\n")
        code, _out = self._run(live)
        self.assertEqual(code, 0)
        self.assertFalse(gate.derivation_blanked(live))
        self.assertTrue(gate.derivation_blanked(BLANKED))


if __name__ == "__main__":
    unittest.main()
