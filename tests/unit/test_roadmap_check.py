"""The roadmap gate (tools/roadmap_check.py): the locator, the
absent-tooling pass, the required-mode failure CI demands (issue
#996), the verdict of the real check carried through, the
latest-always version contract (issue #1222: any install whose
version can be named is judged with and named; an install whose
version cannot be named is not judged with), and the
closure attribution (issue #1310) that separates a stale render a
closing merge explains from one it does not.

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
    def test_env_var_wins_the_locator(self):
        with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": "/somewhere/gameright"}):
            self.assertEqual(gate.find_gameright(), "/somewhere/gameright")

    def test_the_prescribed_venv_is_found_in_its_windows_layout(self):
        # Issue #1851: the documented install on Windows lands in
        # Scripts\gameright.exe; the locator looks there too.
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(gate.shutil, "which", return_value=None), \
                mock.patch.object(gate.Path, "home", return_value=Path(tmp)), \
                mock.patch.object(gate.venv_paths, "_is_nt", return_value=True):
            exe = Path(tmp) / ".venvs" / "gameright" / "Scripts" / "gameright.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            self.assertEqual(gate.find_gameright(), str(exe))

    def test_no_install_locates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(gate.shutil, "which", return_value=None), \
                mock.patch.object(gate.Path, "home", return_value=Path(tmp)):
            self.assertIsNone(gate.find_gameright())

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

    def test_required_flag_values(self):
        for value, want in (("1", True), ("true", True), ("yes", True),
                            ("0", False), ("false", False), ("no", False), ("", False)):
            with mock.patch.dict(os.environ, {gate.REQUIRED_ENV: value}):
                self.assertEqual(gate.required(), want, value)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(gate.required())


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


STALE_3 = ("3 roadmap problem(s):\n"
           "- ROADMAP.md is stale: run `gameright doc roadmap render`\n"
           "- roadmap-badge.json is stale: run `gameright doc roadmap render`\n"
           "- README.md roadmap block is stale: run `gameright doc roadmap render`\n"
           "RESULT FAIL action=check milestones=12 items=114 problems=3\n")

RENDER_AT = gate._when("2026-12-11T23:30:00+00:00")
SOURCE_AT = gate._when("2026-12-11T23:00:00+00:00")
CLOSED_778 = gate._when("2026-12-12T00:10:04+00:00")  # the #1196 merge


class ClosureDerived(unittest.TestCase):
    """Issue #1310: a merge closing a cited issue stales the renders
    at the moment of merge, and no PR CI can see it — the closure
    does not exist until the merge happens. The gate attributes a
    stale-only failure before carrying it: closure-derived staleness
    is a named INFO with the re-render owed; anything else keeps the
    failure. The first test is the #1196/#778 sequence replayed
    faithfully: renders committed at 23:30 with #778 open, the merge
    closing it at 00:10:04, the next full run reading the board
    against the pre-merge renders."""

    def run_gate(self, body=STALE_3, source_at=SOURCE_AT, closed=None, items=None,
                 dirty=False, render_at=None):
        import io
        from contextlib import redirect_stdout

        times = dict(render_at or {rel: RENDER_AT for rel in gate.RENDER_RELS})
        times[gate.SOURCE_REL] = source_at
        closed = {778: CLOSED_778} if closed is None else closed
        items = [{"id": "test-set-engine-implementation", "issue": 778,
                  "status": "planned"}] if items is None else items
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            exe = stub_gameright_speaking(tmp, body, 1, version="9.9.9")
            with mock.patch.dict(os.environ, {"GAMERIGHT_BIN": str(exe)}), \
                    mock.patch.object(gate, "tree_dirty", return_value=dirty), \
                    mock.patch.object(gate, "last_commit_time",
                                      side_effect=lambda rel: times[rel]), \
                    mock.patch.object(gate, "repo_slug",
                                      return_value="ViraXVespa/DepthDriver"), \
                    mock.patch.object(gate, "roadmap_items", return_value=items), \
                    mock.patch.object(gate, "closed_at",
                                      side_effect=lambda n, slug: closed.get(n)), \
                    redirect_stdout(out):
                code = gate.main()
        return code, out.getvalue()

    def test_the_1196_sequence_passes_as_a_named_info(self):
        code, out = self.run_gate()
        self.assertEqual(code, 0)
        self.assertIn("closure-derived", out)
        self.assertIn("issue #778 closed", out)
        self.assertIn("re-render is owed", out)

    def test_a_surface_the_render_left_unchanged_does_not_veto(self):
        # The #1196 branch's real shape: the badge (counts only) was
        # last committed the previous evening, the source edited at
        # 00:03, and ROADMAP.md re-rendered at 00:04 — one render,
        # three commit times. The render's time is the newest
        # surface commit, so the sequence still attributes.
        render_at = {"ROADMAP.md": gate._when("2026-12-12T00:04:24+00:00"),
                     "roadmap-badge.json": gate._when("2026-12-11T22:57:51+00:00")}
        code, out = self.run_gate(source_at=gate._when("2026-12-12T00:03:09+00:00"),
                                  render_at=render_at)
        self.assertEqual(code, 0)
        self.assertIn("closure-derived", out)

    def test_a_source_edit_after_the_render_stays_red(self):
        code, out = self.run_gate(source_at=gate._when("2026-12-12T01:00:00+00:00"))
        self.assertEqual(code, 1)
        self.assertIn("not closure-derived", out)
        self.assertIn("genuinely stale", out)

    def test_a_closure_before_the_render_explains_nothing(self):
        code, out = self.run_gate(closed={778: gate._when("2026-12-11T20:00:00+00:00")})
        self.assertEqual(code, 1)
        self.assertIn("no cited issue closed after the renders were committed", out)

    def test_a_structural_problem_beside_the_stale_surfaces_stays_red(self):
        body = ("2 roadmap problem(s):\n"
                "- item some-item: `status:` is 'bogus'; must be one of planned, "
                "in-progress, done, pending-verification\n"
                "- ROADMAP.md is stale: run `gameright doc roadmap render`\n"
                "RESULT FAIL action=check milestones=12 items=114 problems=2\n")
        code, out = self.run_gate(body=body)
        self.assertEqual(code, 1)
        self.assertNotIn("re-render is owed", out)

    def test_a_dirty_tree_stays_red(self):
        code, out = self.run_gate(dirty=True)
        self.assertEqual(code, 1)
        self.assertIn("uncommitted changes", out)

    def test_an_unreadable_issue_is_skipped_not_fatal(self):
        # A deleted cited issue derives nothing (the check falls back
        # to the item's stored status for it), so it must not veto an
        # attribution another item's closure fully explains.
        items = [{"id": "gone-item", "issue": 720, "status": "planned"},
                 {"id": "test-set-engine-implementation", "issue": 778,
                  "status": "planned"}]
        code, out = self.run_gate(items=items, closed={778: CLOSED_778})
        self.assertEqual(code, 0)
        self.assertIn("issue #778 closed", out)

    def test_stale_only_problems_reads_the_problem_block(self):
        self.assertEqual(len(gate.stale_only_problems(STALE_3)), 3)
        self.assertIsNone(gate.stale_only_problems("roadmap ok: 12 milestone(s)\n"))
        self.assertIsNone(gate.stale_only_problems(
            "1 roadmap problem(s):\n- item x: `status:` is 'bogus'\n"))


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
    to make the check exit 0 and compare the renders to stored status,
    so the public block could show a milestone at 0 done while its
    slice issues were closed. #1310's closure excuse never ran, because
    the check did not fail. The gate fails that shape. An offline run,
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
