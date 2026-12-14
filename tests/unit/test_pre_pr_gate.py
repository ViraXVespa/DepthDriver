"""Unit tests for tools/pre_pr_gate.py — the runner's own logic:
branch/claim reading, verdict tallying, the GameRight incapacity
conversion, and the report shape. The checks the gate runs are the
repo's own tools, tested in their own modules; what is tested here
is only what the gate itself decides."""
import contextlib
import importlib.util
import io
import re
import sys
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("pre_pr_gate", REPO / "tools" / "pre_pr_gate.py")
pg = importlib.util.module_from_spec(spec)
sys.modules["pre_pr_gate"] = pg  # the tool's @dataclass resolves its module here
spec.loader.exec_module(pg)


def py(code: str) -> list[str]:
    return [sys.executable, "-c", code]


class IssueFromBranch(unittest.TestCase):
    def test_the_house_branch_shape(self):
        self.assertEqual(pg.issue_from_branch("dd-1994-pre-pr-gate"), 1994)
        self.assertEqual(pg.issue_from_branch("dd-7"), 7)

    def test_no_issue_in_the_name(self):
        for name in ("main", "feature-x", "dd-abc-x", "", "add-1994-thing"):
            self.assertIsNone(pg.issue_from_branch(name), name)


class ClaimVerdict(unittest.TestCase):
    def test_claimed_and_assigned_stands(self):
        ok, _why = pg.claim_verdict({"labels": [{"name": "claimed"}],
                                     "assignees": [{"login": "ViraXVespa"}]})
        self.assertTrue(ok)

    def test_label_without_assignee_fails_and_names_it(self):
        ok, why = pg.claim_verdict({"labels": [{"name": "claimed"}], "assignees": []})
        self.assertFalse(ok)
        self.assertIn("assignee", why)

    def test_assignee_without_label_fails_and_names_it(self):
        ok, why = pg.claim_verdict({"labels": [], "assignees": [{"login": "x"}]})
        self.assertFalse(ok)
        self.assertIn("claimed", why)

    def test_neither_names_both(self):
        ok, why = pg.claim_verdict({"labels": [], "assignees": []})
        self.assertFalse(ok)
        self.assertIn("claimed", why)
        self.assertIn("assignee", why)

    def test_empty_payload_is_a_miss_not_a_crash(self):
        ok, _why = pg.claim_verdict({})
        self.assertFalse(ok)


class Tally(unittest.TestCase):
    def test_all_pass_is_zero(self):
        self.assertEqual(pg.tally([pg.Result("a", pg.PASS), pg.Result("b", pg.PASS)]), 0)
        self.assertEqual(pg.tally([]), 0)

    def test_a_miss_is_one(self):
        self.assertEqual(pg.tally([pg.Result("a", pg.PASS), pg.Result("b", pg.MISS)]), 1)

    def test_not_run_without_a_miss_is_two(self):
        self.assertEqual(pg.tally([pg.Result("a", pg.PASS), pg.Result("b", pg.NOT_RUN)]), 2)

    def test_a_miss_outranks_not_run(self):
        self.assertEqual(pg.tally([pg.Result("a", pg.NOT_RUN), pg.Result("b", pg.MISS)]), 1)


class Timed(unittest.TestCase):
    def test_a_zero_exit_is_a_pass(self):
        r = pg.timed("ok", py("pass"))
        self.assertEqual(r.verdict, pg.PASS)
        self.assertEqual(r.name, "ok")

    def test_a_nonzero_exit_is_a_miss_with_the_output_tail(self):
        r = pg.timed("bad", py("print('the remediation words'); raise SystemExit(3)"))
        self.assertEqual(r.verdict, pg.MISS)
        self.assertIn("the remediation words", r.detail)

    def test_a_tooling_incapacity_is_not_run_not_a_miss(self):
        r = pg.timed("changelog",
                     py("import sys; print('error: invalid choice: prove', file=sys.stderr); "
                        "raise SystemExit(2)"),
                     gr_version="0.1.6")
        self.assertEqual(r.verdict, pg.NOT_RUN)
        self.assertIn("0.1.6", r.detail[0])

    def test_a_real_failure_with_tooling_present_stays_a_miss(self):
        r = pg.timed("changelog", py("print('no entry in the change set'); raise SystemExit(1)"),
                     gr_version="0.2.4")
        self.assertEqual(r.verdict, pg.MISS)


class GamerightArgv(unittest.TestCase):
    """The seam: both GameRight commands are built in the one place,
    on the install the finder resolved — and no version is pinned
    in either (Vira's ruling: pinning is optional, never required)."""

    def test_prove_maps_to_the_prove_command(self):
        argv = pg.gameright_argv("prove", "/x/gameright", "origin/main", Path("d"))
        self.assertEqual(argv, ["/x/gameright", "prove", "prove", "--root", ".",
                                "--range", "origin/main...HEAD"])

    def test_changelog_maps_to_the_changelog_command(self):
        argv = pg.gameright_argv("changelog", "/x/gameright", "origin/main",
                                 Path("/tmp/change.diff"))
        self.assertEqual(argv, ["/x/gameright", "doc", "changelog", "check",
                                "--root", ".", "--diff", "/tmp/change.diff",
                                "--base-ref", "origin/main"])

    def test_no_version_is_pinned_in_either_command(self):
        for check in ("prove", "changelog"):
            argv = pg.gameright_argv(check, "/x/gameright", "main", Path("d"))
            self.assertFalse(any(re.fullmatch(r"\d+\.\d+\.\d+", a) for a in argv))


class Report(unittest.TestCase):
    def test_a_miss_prints_its_fix(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pg.report(pg.Result("changelog", pg.MISS, 12.3, ["a problem"], "the fix"))
        out = buf.getvalue()
        self.assertIn("MISS", out)
        self.assertIn("changelog", out)
        self.assertIn("a problem", out)
        self.assertIn("fix: the fix", out)

    def test_a_pass_prints_no_fix_line(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            pg.report(pg.Result("prove", pg.PASS, 1.0))
        self.assertNotIn("fix:", buf.getvalue())


class ScopeAndExclusions(unittest.TestCase):
    def test_the_scope_limit_is_stated_in_the_docstring(self):
        self.assertIn("genuine test failures are signal, not", pg.__doc__)
        self.assertIn("test-red PR is a normal working state", pg.__doc__)

    def test_the_exclusions_name_the_test_surfaces(self):
        names = [name for name, _why in pg.EXCLUDED]
        self.assertIn("unit tests", names)
        self.assertIn("e2e suites", names)
        self.assertIn("wheel build + install smoke", names)
        for _name, why in pg.EXCLUDED:
            self.assertTrue(why.strip())

    def test_the_app_bundle_exclusion_uses_check_prs_step_name(self):
        self.assertEqual(pg.APP_BUNDLE_STEP, "studio app bundle is current")
        self.assertIn(pg.APP_BUNDLE_STEP, [name for name, _why in pg.EXCLUDED])


if __name__ == "__main__":
    unittest.main()
