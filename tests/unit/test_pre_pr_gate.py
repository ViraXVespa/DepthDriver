"""Unit tests for tools/pre_pr_gate.py — the runner's own logic:
branch/claim reading, verdict tallying, the landing-check
consumption (including the GameRight incapacity conversion, which
lives there and nowhere else — issue #2233), and the report shape.
The checks the gate runs are the repo's own tools, tested in their
own modules; what is tested here is only what the gate itself
decides."""
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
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

    def test_a_direct_step_never_converts_an_incapacity_to_not_run(self):
        """Issue #2233: the step runner carries no incapacity
        conversion — a direct step's nonzero exit is a MISS even
        when its output names a tooling incapacity, because no
        direct step runs a GameRight command. The conversion lives
        once, in check_declared (see LandingConsumption's incapable
        install test). Before the #2013 swap this runner judged
        incapacity itself; that second judgment is retired."""
        r = pg.timed("claim",
                     py("import sys; print('error: invalid choice: prove', file=sys.stderr); "
                        "raise SystemExit(2)"))
        self.assertEqual(r.verdict, pg.MISS)
        self.assertIn("invalid choice", r.detail[-1])


LANDING_SAMPLE = """\
landing check: MISS — 1 of 2 declared check(s) passed, 1 missed, 0 unrunnable (declaration /x/landing.yaml, tree /x)
This gate runs the preventable checks the declaration names. Test suites are not landing checks: a failing test is signal, not a discipline miss, and this verdict says nothing about tests.
ok prove — exit 0 in 5.2s (gameright prove prove --root . --range origin/main...HEAD)
MISS changelog — exit 1 in 210.4s (gameright doc changelog check --root . --range origin/main...HEAD --base-ref origin/main)
Fix: add one entry under changelog/unreleased/, named as the check directs (changelog/README.md)
output (last 2 of 4 line(s)):
  problem: no changelog entry in the change set
  the remediation words
provenance: the declaration read fresh from /x/landing.yaml at 2026-12-14T00:00:00Z; entries ran in declaration order in /x; the gate wrote nothing.
"""


def stub_gameright(directory: Path, body: str) -> str:
    """An executable standing in for a GameRight install: it ignores
    its argv and runs the given python body."""
    path = directory / "gameright"
    path.write_text(f"#!{sys.executable}\n{body}", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


class LandingConsumption(unittest.TestCase):
    """The seam after the swap (issue #2013): the gate's one
    GameRight invocation is `status landing-check` over the tree's
    own declaration, and its rendered verdict maps back into the
    gate's Results — with no version pinned anywhere (Vira's
    ruling: pinning is optional, never required)."""

    def test_the_invocation_is_landing_check_over_the_declaration(self):
        argv = pg.landing_argv("/x/gameright", Path("/x/landing.yaml"))
        self.assertEqual(argv, ["/x/gameright", "status", "landing-check",
                                "--root", ".", "--config", "/x/landing.yaml"])

    def test_no_version_is_pinned_in_the_invocation_or_the_declaration(self):
        argv = pg.landing_argv("/x/gameright", Path("/x/landing.yaml"))
        self.assertFalse(any(re.fullmatch(r"\d+\.\d+\.\d+", a) for a in argv))
        text = pg.DECLARATION.read_text(encoding="utf-8")
        runs = [ln.split(":", 1)[1] for ln in text.splitlines()
                if ln.strip().startswith("run:")]
        self.assertEqual(len(runs), len(pg.DECLARED))
        for run in runs:
            self.assertFalse(any(re.fullmatch(r"\d+\.\d+\.\d+", tok)
                                 for tok in run.split()))

    def test_the_declaration_covers_exactly_the_declared_checks(self):
        text = pg.DECLARATION.read_text(encoding="utf-8")
        for name in pg.DECLARED:
            self.assertIn(f"  {name}:", text)
        self.assertIn("gameright prove prove", text)
        self.assertIn("gameright doc changelog check", text)
        self.assertIn("gameright doc code-map check", text)

    def test_the_declaration_names_the_direct_steps(self):
        """Issue #2055: the gate's direct steps live in the
        declaration's direct: section (GameRight #659's grammar),
        not only in a programme record — the distance between the
        two lists is where the code-map check fell through."""
        text = pg.DECLARATION.read_text(encoding="utf-8")
        self.assertIn("direct:", text)
        for name in ("claim", "scoped guards"):
            self.assertIn(f"  {name}:", text)

    def test_parse_landing_maps_a_pass_and_a_miss(self):
        results = pg.parse_landing(LANDING_SAMPLE)
        self.assertEqual(results["prove"].verdict, pg.PASS)
        self.assertAlmostEqual(results["prove"].seconds, 5.2)
        miss = results["changelog"]
        self.assertEqual(miss.verdict, pg.MISS)
        self.assertEqual(miss.fix, "add one entry under "
                         "changelog/unreleased/, named as the check "
                         "directs (changelog/README.md)")
        self.assertEqual(miss.detail,
                         ["problem: no changelog entry in the change set",
                          "the remediation words"])

    def test_parse_landing_maps_an_unrunnable_entry_to_not_run(self):
        out = ("UNRUNNABLE prove — it timed out after 900s and was "
               "killed — the check did not answer (gameright prove "
               "prove --root . --range origin/main...HEAD); this entry "
               "did not run, and nothing was skipped silently\n")
        r = pg.parse_landing(out)["prove"]
        self.assertEqual(r.verdict, pg.NOT_RUN)
        self.assertIn("timed out", r.detail[0])

    def test_declaration_for_the_default_base_is_the_committed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(pg.declaration_for("origin/main", Path(tmp)),
                             pg.DECLARATION)

    def test_declaration_for_another_base_substitutes_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            made = pg.declaration_for("origin/some-base", Path(tmp))
            text = made.read_text(encoding="utf-8")
            self.assertIn("origin/some-base...HEAD", text)
            self.assertNotIn("origin/main", text)
            self.assertIn("origin/main",
                          pg.DECLARATION.read_text(encoding="utf-8"))

    def test_check_declared_without_an_install_is_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = pg.check_declared(None, None, "origin/main", Path(tmp))
        for name in pg.DECLARED:
            self.assertEqual(results[name].verdict, pg.NOT_RUN)
            self.assertIn("no GameRight install", results[name].detail[0])

    def test_check_declared_with_an_incapable_install_is_not_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            gr = stub_gameright(
                Path(tmp),
                "import sys; print('error: invalid choice: status', "
                "file=sys.stderr); raise SystemExit(2)")
            results = pg.check_declared(gr, "0.1.6", "origin/main", Path(tmp))
        for name in pg.DECLARED:
            self.assertEqual(results[name].verdict, pg.NOT_RUN)
            self.assertIn("0.1.6", results[name].detail[0])

    def test_check_declared_maps_a_landing_verdict(self):
        body = ("import sys\n"
                f"sys.stdout.write({LANDING_SAMPLE!r})\n"
                "raise SystemExit(1)\n")
        with tempfile.TemporaryDirectory() as tmp:
            gr = stub_gameright(Path(tmp), body)
            results = pg.check_declared(gr, "0.3.1", "origin/main", Path(tmp))
        self.assertEqual(results["prove"].verdict, pg.PASS)
        self.assertEqual(results["changelog"].verdict, pg.MISS)
        self.assertIn("changelog/unreleased/", results["changelog"].fix)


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


class CheckMessages(unittest.TestCase):
    """The commit-message step (issue #2133): a branch whose commit
    message carries a refused string is a MISS naming the commit and
    the class — and the gate's own output never prints the string.
    The refused form here is assembled from fragments, like every
    fixture of this class."""

    ARMED = "[" + "s" + "kip " + "c" + "i" + "]"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="dd-gate-messages-")
        self.repo = Path(self._tmp.name)
        self._run("init", "-q")
        self._run("config", "user.email", "gate@example.invalid")
        self._run("config", "user.name", "Gate Test")
        self._run("config", "commit.gpgsign", "false")
        (self.repo / "f.txt").write_text("x\n", encoding="utf-8")
        self._run("add", ".")
        self._run("commit", "-q", "-m", "the base commit")
        self._saved_repo = pg.REPO
        pg.REPO = self.repo

    def tearDown(self):
        pg.REPO = self._saved_repo
        self._tmp.cleanup()

    def _run(self, *args: str) -> str:
        proc = subprocess.run(["git", "-C", str(self.repo), *args],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def _commit(self, message: str) -> str:
        (self.repo / "f.txt").write_text(message + "\n", encoding="utf-8")
        self._run("add", ".")
        self._run("commit", "-q", "-m", message)
        return self._run("rev-parse", "HEAD").strip()

    def test_a_clean_branch_passes(self):
        self._commit("an ordinary change")
        r = pg.check_messages("HEAD~1")
        self.assertEqual(r.verdict, pg.PASS)

    def test_a_refused_string_is_a_miss_naming_the_commit(self):
        sha = self._commit(f"carry the regenerated file {self.ARMED}")
        r = pg.check_messages("HEAD~1")
        self.assertEqual(r.verdict, pg.MISS)
        joined = "\n".join(r.detail)
        self.assertIn(sha[:12], joined)
        self.assertIn("CI-skip directive, bracketed form", joined)
        self.assertNotIn(self.ARMED, joined)
        self.assertTrue(r.fix)


class GateSlot(unittest.TestCase):
    """The host cap (issue #2349): at most GATE_SLOTS gates run
    their checks on this host at once; a gate past the cap waits,
    and the wait is printed — announced, heartbeated, and closed
    with the acquisition line — never silent."""

    def acquire(self, directory: Path, slots: int = 2) -> pg.GateSlot:
        return pg.GateSlot.acquire(slots=slots, slot_dir=directory,
                                   poll=0.05, heartbeat=0.2)

    def test_a_free_slot_is_taken_silently(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                slot = self.acquire(Path(tmp))
            self.assertLess(slot.waited, 1.0)
            self.assertEqual(out.getvalue(), "")
            slot.release()

    def test_the_slot_file_names_its_holder(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            slot = self.acquire(directory, slots=1)
            named = (directory / "slot-0").read_text(encoding="utf-8").split()
            self.assertEqual(int(named[0]), os.getpid())
            slot.release()

    def test_release_frees_the_slot_for_the_next_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            first = self.acquire(directory, slots=1)
            first.release()
            second = self.acquire(directory, slots=1)
            self.assertLess(second.waited, 1.0)
            second.release()

    def test_the_third_gate_waits_and_says_so_until_a_slot_frees(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            one = self.acquire(directory)
            two = self.acquire(directory)
            taken: list[pg.GateSlot] = []
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                worker = threading.Thread(
                    target=lambda: taken.append(self.acquire(directory)))
                worker.start()
                time.sleep(0.6)
                self.assertTrue(worker.is_alive())  # the cap holds it
                one.release()
                worker.join(timeout=10)
            self.assertFalse(worker.is_alive())
            self.assertEqual(len(taken), 1)
            said = out.getvalue()
            self.assertIn("waiting for one to free", said)
            self.assertIn("still waiting for a gate slot", said)
            self.assertIn("gate slot acquired after", said)
            taken[0].release()
            two.release()


class Marker(unittest.TestCase):
    """The delta-scoping marker (issue #2602): the decision is a
    pure function of the marker and the tree's facts, and every
    road that is not a sound delta ends at a full run."""

    MARKER = {"branch": "dd-1-x", "head": "a" * 40, "tree": "b" * 40,
              "base": "c" * 40, "at": "2026-12-19T00:00:00+00:00"}

    def plan(self, **over):
        facts = dict(marker=self.MARKER, problem=None, branch="dd-1-x",
                     head="d" * 40, tree="e" * 40, ancestor=True,
                     clean=True, base_ref="origin/main", path=None)
        facts.update(over)
        return pg.plan_run(**facts)

    def test_no_marker_is_a_full_run_that_writes_one(self):
        plan = self.plan(marker=None)
        self.assertEqual(plan.mode, "full")
        self.assertEqual(plan.base, "origin/main")
        self.assertIn("no green marker", plan.reason)

    def test_an_unreadable_marker_is_a_full_run_never_a_carry(self):
        plan = self.plan(marker=None, problem="the gate marker cannot be read")
        self.assertEqual(plan.mode, "full")
        self.assertIn("cannot be read", plan.reason)

    def test_a_marker_for_another_branch_is_a_full_run(self):
        plan = self.plan(branch="dd-2-y")
        self.assertEqual(plan.mode, "full")
        self.assertIn("dd-1-x", plan.reason)

    def test_a_dirty_tree_is_a_full_run(self):
        plan = self.plan(clean=False)
        self.assertEqual(plan.mode, "full")
        self.assertIn("uncommitted", plan.reason)

    def test_a_marker_head_left_behind_is_a_full_run(self):
        plan = self.plan(ancestor=False)
        self.assertEqual(plan.mode, "full")
        self.assertIn("not an ancestor", plan.reason)

    def test_a_byte_identical_tree_carries(self):
        plan = self.plan(tree="b" * 40)
        self.assertEqual(plan.mode, "carried")
        self.assertEqual(plan.marker_head, "a" * 40)

    def test_an_advanced_tree_is_a_delta_from_the_marker_head(self):
        plan = self.plan()
        self.assertEqual(plan.mode, "delta")
        self.assertEqual(plan.base, "a" * 40)
        self.assertEqual(plan.marker_head, "a" * 40)

    def test_the_marker_round_trips_through_its_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / pg.MARKER_NAME
            self.assertEqual(pg.load_marker(path), (None, None))
            self.assertTrue(pg.store_marker(path, "dd-1-x", "a" * 40,
                                            "b" * 40, "c" * 40))
            marker, problem = pg.load_marker(path)
            self.assertIsNone(problem)
            self.assertEqual(marker["branch"], "dd-1-x")
            self.assertEqual(marker["head"], "a" * 40)
            self.assertEqual(marker["tree"], "b" * 40)

    def test_a_corrupt_marker_file_is_a_problem_not_a_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / pg.MARKER_NAME
            path.write_text("not json", encoding="utf-8")
            marker, problem = pg.load_marker(path)
            self.assertIsNone(marker)
            self.assertIn("cannot be read", problem)

    def test_a_shapeless_marker_file_is_a_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / pg.MARKER_NAME
            path.write_text('{"branch": "dd-1-x"}', encoding="utf-8")
            marker, problem = pg.load_marker(path)
            self.assertIsNone(marker)
            self.assertIn("no branch, head and tree", problem)


if __name__ == "__main__":
    unittest.main()
