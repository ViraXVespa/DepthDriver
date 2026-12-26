import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path
from unittest import mock

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("check_pr", REPO / "tools" / "check_pr.py")
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


def step_names(steps):
    return [name for name, _cmd, _env in steps]


class GuardSteps(unittest.TestCase):

    def test_scoped_docs_change_skips_the_generated_surface_guards(self):
        names = step_names(cp.guard_steps(["docs/SMOKE.md"], Path("/tmp/x"),
                                          scoped=True))
        self.assertIn("docs copies agree with their sources", names)
        self.assertIn("release check", names)  # always: its scope is the PR's files
        for skipped in ("roadmap is current (GameRight check on design/roadmap.yaml)",
                        "VRAM figures agree with the catalog",
                        "MCP doc inventory matches the registry",
                        "CLI reference matches the parser",
                        "what-it-does index matches its sources",
                        "showcase page is current",
                        "hardware profiles are valid",
                        "generated game list is current",
                        "mesh set manifest holds its contract",
                        "dd check on the fake game"):
            self.assertNotIn(skipped, names, skipped)

    def test_scoped_python_change_runs_the_floor_guard(self):
        # Issue #1687: any .py change can carry a call newer than the
        # floor, so the floor scan runs on every Python change — and
        # a floor change itself (pyproject.toml) re-runs it.
        for change in (["tools/index_doc.py"], ["pyproject.toml"]):
            names = step_names(cp.guard_steps(change, Path("/tmp/x"),
                                              scoped=True))
            self.assertIn("Python floor: no syntax or stdlib call newer "
                          "than the floor", names, change)
        names = step_names(cp.guard_steps(["docs/SMOKE.md"], Path("/tmp/x"),
                                          scoped=True))
        self.assertNotIn("Python floor: no syntax or stdlib call newer "
                         "than the floor", names)

    def test_scoped_surface_change_still_runs_its_guard(self):
        names = step_names(cp.guard_steps(["depthdriver/mcp/server.py"],
                                          Path("/tmp/x"), scoped=True))
        self.assertIn("MCP doc inventory matches the registry", names)
        self.assertNotIn("CLI reference matches the parser", names)
        names = step_names(cp.guard_steps(["design/roadmap.yaml"],
                                          Path("/tmp/x"), scoped=True))
        self.assertIn("roadmap is current (GameRight check on design/roadmap.yaml)",
                      names)
        names = step_names(cp.guard_steps(["tools/meshset/manifest.yaml"],
                                          Path("/tmp/x"), scoped=True))
        self.assertIn("mesh set manifest holds its contract", names)

    def test_scoped_records_change_runs_the_fingerprint_records_guard(self):
        # Issue #2212: a change to the fingerprint records (or to the
        # check itself) runs the check that names a standing number
        # carried in flight; an unrelated change does not.
        names = step_names(cp.guard_steps(
            ["tests/unit/smoke_fingerprints/next-9001.json"],
            Path("/tmp/x"), scoped=True))
        self.assertIn("fingerprint records carry no standing number "
                      "in flight", names)
        names = step_names(cp.guard_steps(["docs/SMOKE.md"], Path("/tmp/x"),
                                          scoped=True))
        self.assertNotIn("fingerprint records carry no standing number "
                         "in flight", names)

    def test_app_bundle_step_judges_carriage_on_the_pr_path(self):
        # Issue #2107: the bundle is machine-carried. On the PR path
        # (scoped) the step is the carriage judge, which reads the
        # change's shape and pays the build only for a pure carry;
        # unscoped the step stays the tree-whole freshness build.
        change = ["depthdriver/studio/app/src/main.tsx"]
        scoped = {name: cmd for name, cmd, _env in
                  cp.guard_steps(change, Path("/tmp/x"), scoped=True)}
        self.assertEqual(scoped["studio app bundle is current"],
                         [cp.VENV, "tools/app_bundle_check.py"])
        unscoped = {name: cmd for name, cmd, _env in
                    cp.guard_steps(change, Path("/tmp/x"))}
        self.assertEqual(unscoped["studio app bundle is current"],
                         [cp.VENV, "tools/build_app.py", "--check"])

    def test_the_fresh_init_chain_stays_together(self):
        names = step_names(cp.guard_steps(["depthdriver/templates/project/depthdriver.toml"],
                                          Path("/tmp/x"), scoped=True))
        chain = [n for n in names if "fresh" in n or n == "dd check on the fresh game"
                 or n == "build-list on the fresh game"]
        self.assertEqual(chain, ["dd check on a fresh dd init",
                                 "dd check on the fresh game",
                                 "build-list on the fresh game"])
        names = step_names(cp.guard_steps(["docs/SMOKE.md"], Path("/tmp/x"),
                                          scoped=True))
        self.assertFalse(any("fresh" in n for n in names))


def py_step(name, code):
    return (name, [sys.executable, "-c", code], None)


class StepChains(unittest.TestCase):
    def test_all_passing_chains_report_no_failure(self):
        chains = [[py_step("a1", "")], [py_step("b1", ""), py_step("b2", "")]]
        self.assertIsNone(cp.run_step_chains(chains))

    def test_first_failure_in_original_order_is_named(self):
        chains = [[py_step("a1", "import sys; sys.exit(3)")],
                  [py_step("b1", "import sys; sys.exit(2)")]]
        self.assertEqual(cp.run_step_chains(chains), "a1")

    def test_a_chain_stops_at_its_own_first_failure(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "reached"
            chains = [[py_step("a1", "import sys; sys.exit(1)"),
                       py_step("a2", f"open({str(marker)!r}, 'w').write('x')")],
                      [py_step("b1", "")]]
            self.assertEqual(cp.run_step_chains(chains), "a1")
            self.assertFalse(marker.exists())


class StepChainsAll(unittest.TestCase):
    def test_all_passing_chains_report_no_failures(self):
        chains = [[py_step("a1", "")], [py_step("b1", ""), py_step("b2", "")]]
        self.assertEqual(cp.run_step_chains_all(chains), [])

    def test_every_failing_chain_is_named_in_original_order(self):
        chains = [[py_step("a1", "import sys; sys.exit(3)")],
                  [py_step("b1", "")],
                  [py_step("c1", "import sys; sys.exit(2)")]]
        self.assertEqual(cp.run_step_chains_all(chains), ["a1", "c1"])


class RunSteps(unittest.TestCase):
    def test_all_passing_steps_tally_nothing(self):
        failures, skipped = cp.run_steps([py_step("one", ""), py_step("two", "")])
        self.assertEqual(failures, [])
        self.assertEqual(skipped, [])

    def test_a_failure_does_not_stop_the_later_steps(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "reached"
            steps = [py_step("bad", "import sys; sys.exit(1)"),
                     py_step("after", f"open({str(marker)!r}, 'w').write('x')"),
                     py_step("also bad", "import sys; sys.exit(2)")]
            failures, skipped = cp.run_steps(steps)
            self.assertEqual(failures, ["bad", "also bad"])
            self.assertEqual(skipped, [])
            self.assertTrue(marker.exists())

    def test_a_failed_fresh_init_step_skips_the_rest_of_its_chain_only(self):
        init, check, build = cp.FRESH_INIT_CHAIN
        steps = [py_step(init, "import sys; sys.exit(1)"),
                 py_step(check, ""), py_step(build, ""),
                 py_step("release check", "")]
        failures, skipped = cp.run_steps(steps)
        self.assertEqual(failures, [init])
        self.assertEqual(skipped, [check, build])


OK_MODULE = (
    "test_one (tests.unit.test_ok.OkTests) ... ok\n"
    "test_two (tests.unit.test_ok.OkTests) ... ok\n"
    "\n----------------------------------------------------------------------\n"
    "Ran 2 tests in 0.01s\n\nOK\n")

FAIL_MODULE = (
    "test_fine (tests.unit.test_bad.BadTests) ... ok\n"
    "test_broken (tests.unit.test_bad.BadTests) ... FAIL\n"
    "\n======================================================================\n"
    "FAIL: test_broken (tests.unit.test_bad.BadTests)\n"
    "----------------------------------------------------------------------\n"
    "Traceback (most recent call last):\n"
    '  File "tests/unit/test_bad.py", line 9, in test_broken\n'
    "    self.assertEqual(93, 91)\n"
    "AssertionError: 93 != 91\n"
    "\n----------------------------------------------------------------------\n"
    "Ran 2 tests in 0.02s\n\nFAILED (failures=1)\n")


class RunUnits(unittest.TestCase):
    """The per-module unit phase (issue #859, finding 3): every module
    runs, every module is timed in the log, and a failure names its
    module without stopping the modules after it. Its output form is
    issue #2619's: the passing narration is not printed, and a red
    phase's bounded failure account stands before the measurement
    lines."""

    def _fake_run(self, outcomes):
        def fake(cmd, **kwargs):
            module = cmd[3]
            rc, stderr = outcomes[module]
            return subprocess.CompletedProcess(cmd, rc, stdout="", stderr=stderr)
        return fake

    def _run(self, outcomes):
        out = io.StringIO()
        with unittest.mock.patch.object(cp.subprocess, "run", self._fake_run(outcomes)):
            with contextlib.redirect_stdout(out):
                failures = cp.run_units(list(outcomes))
        return failures, out.getvalue()

    def test_a_failing_module_is_named_and_the_rest_still_run(self):
        outcomes = {
            "tests.unit.test_ok": (0, OK_MODULE),
            "tests.unit.test_bad": (1, FAIL_MODULE),
            "tests.unit.test_after": (0, OK_MODULE),
        }
        failures, _printed = self._run(outcomes)
        self.assertEqual([f.module for f in failures], ["tests.unit.test_bad"])
        self.assertEqual(failures[0].tests,
                         [("test_broken (tests.unit.test_bad.BadTests)",
                           "AssertionError: 93 != 91")])

    def test_all_passing_returns_no_failures(self):
        outcomes = {"tests.unit.test_ok": (0, OK_MODULE)}
        failures, _printed = self._run(outcomes)
        self.assertEqual(failures, [])

    def test_a_green_run_prints_counts_and_no_per_test_narration(self):
        outcomes = {"tests.unit.test_ok": (0, OK_MODULE)}
        _failures, printed = self._run(outcomes)
        self.assertIn("check_pr: module tests.unit.test_ok", printed)
        self.assertIn("2 tests, ", printed)
        self.assertNotIn("test_one (tests.unit.test_ok.OkTests) ... ok", printed)
        self.assertNotIn("unit failure account", printed)

    def test_the_failure_account_stands_before_the_measurement_lines(self):
        outcomes = {
            "tests.unit.test_ok": (0, OK_MODULE),
            "tests.unit.test_bad": (1, FAIL_MODULE),
        }
        _failures, printed = self._run(outcomes)
        account_at = printed.index("FAIL: test_broken")
        measured_at = printed.index("check_pr: module tests.unit.test_ok")
        self.assertLess(account_at, measured_at)
        self.assertIn("AssertionError: 93 != 91", printed)
        # The failing module's own passing narration is not the record either.
        self.assertNotIn("test_fine (tests.unit.test_bad.BadTests) ... ok", printed)

    def test_a_long_traceback_elides_its_middle_and_names_the_count(self):
        frames = "".join(
            f'  File "tests/unit/test_bad.py", line {n}, in helper_{n}\n'
            f"    helper_{n}()\n" for n in range(20, 40))
        long_module = (
            "test_deep (tests.unit.test_bad.BadTests) ... FAIL\n"
            "\n======================================================================\n"
            "FAIL: test_deep (tests.unit.test_bad.BadTests)\n"
            "----------------------------------------------------------------------\n"
            "Traceback (most recent call last):\n"
            f"{frames}"
            "ValueError: deep\n"
            "\n----------------------------------------------------------------------\n"
            "Ran 1 test in 0.02s\n\nFAILED (failures=1)\n")
        failures, printed = self._run({"tests.unit.test_bad": (1, long_module)})
        account = "\n".join(failures[0].account)
        self.assertLessEqual(len(failures[0].account),
                             cp.ACCOUNT_BODY_WHOLE + 2)
        self.assertIn("lines of this traceback elided", account)
        self.assertIn("ValueError: deep", account)
        self.assertIn('line 39, in helper_39', account)
        self.assertNotIn('line 25, in helper_25', account)
        self.assertIn("ValueError: deep", printed)

    def test_an_error_block_is_accounted_the_same_way(self):
        error_module = (
            "tests.unit.test_gone (unittest.loader._FailedTest) ... ERROR\n"
            "\n======================================================================\n"
            "ERROR: tests.unit.test_gone (unittest.loader._FailedTest)\n"
            "----------------------------------------------------------------------\n"
            "ImportError: Failed to import test module: tests.unit.test_gone\n"
            "ModuleNotFoundError: No module named 'gone'\n"
            "\n----------------------------------------------------------------------\n"
            "Ran 1 test in 0.01s\n\nFAILED (errors=1)\n")
        failures, _printed = self._run({"tests.unit.test_gone": (1, error_module)})
        self.assertEqual(failures[0].tests[0][0],
                         "tests.unit.test_gone (unittest.loader._FailedTest)")
        self.assertEqual(failures[0].tests[0][1],
                         "ModuleNotFoundError: No module named 'gone'")

    def test_a_module_that_crashes_without_a_block_contributes_its_tail(self):
        outcomes = {"tests.unit.test_crash": (2, "some noise\nfatal: the interpreter died\n")}
        failures, printed = self._run(outcomes)
        self.assertEqual(failures[0].module, "tests.unit.test_crash")
        self.assertIn("without a failure block", printed)
        self.assertIn("fatal: the interpreter died", printed)
        self.assertEqual(failures[0].tests[0][1], "fatal: the interpreter died")


class ShardPartition(unittest.TestCase):
    MODULES = {f"tests.unit.test_m{i:02d}" for i in range(23)}
    PINNED = {"tests.unit.test_m03", "tests.unit.test_m07"}

    def test_e2e_parallel_flag_is_wired_and_needs_e2e(self):
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"), "--help"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--e2e-parallel", r.stdout)
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"),
                            "--e2e-parallel"],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_bad_shard_specs_are_refused(self):
        for spec in ("4/4", "0/0", "x/y", "1"):
            r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"),
                                "--shard", spec],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, spec)


class SplitModulePartition(unittest.TestCase):
    """Issue #2847: a SPLIT_MODULES module is dealt by class, so its
    cost spreads over the shards instead of setting one shard's floor.
    The split is placement only — the class units' loads are the
    module's own load, test for test."""

    MODULE = "tests.unit.test_smoke"

    def test_split_module_is_dealt_by_class_across_shards(self):
        shards = cp.shard_partition({self.MODULE}, set(), 4)
        entries = [entry for shard in shards for entry in shard]
        classes = cp._split_classes(self.MODULE)
        self.assertEqual(sorted(entries),
                         sorted(f"{self.MODULE}.{name}" for name in classes))
        self.assertGreater(sum(1 for shard in shards if shard), 1)

    def test_class_units_partition_the_module_load(self):
        import importlib
        loader = unittest.TestLoader()

        def ids(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from ids(item)
                else:
                    yield item.id()

        module = importlib.import_module(self.MODULE)
        whole = set(ids(loader.loadTestsFromModule(module)))
        dealt = set()
        for shard in cp.shard_partition({self.MODULE}, set(), 4):
            for entry in shard:
                dealt.update(ids(loader.loadTestsFromName(entry)))
        self.assertEqual(dealt, whole)

    def test_unit_weight_reads_the_class_key_then_the_module_share(self):
        classes = cp._split_classes(self.MODULE)
        share = round(310.0 * 100) // len(classes)
        with mock.patch.object(cp, "_measured_weights",
                               return_value={self.MODULE: 310.0}):
            self.assertEqual(cp._unit_weight(f"{self.MODULE}.AnyClass"), share)
        table = {self.MODULE: 310.0, f"{self.MODULE}.AnyClass": 12.5}
        with mock.patch.object(cp, "_measured_weights", return_value=table):
            self.assertEqual(cp._unit_weight(f"{self.MODULE}.AnyClass"), 1250)


class TimingLog(unittest.TestCase):
    """Issue #2036: every check_pr run appends exactly one timing row
    (start, end, mode, verdict) to the durable log — pass, fail and
    killed runs alike — so gate cost is a read, not archaeology."""

    def _rows(self, path):
        import json
        text = Path(path).read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def _run_main(self, tmp, argv, run_steps_result):
        """main() with the work itself mocked out: the changed-files
        read, the guard steps and the wheel smoke are stubbed so the
        run is instant; what remains is main's own accounting."""
        log = Path(tmp) / "timing.jsonl"
        env = mock.patch.dict(os.environ, {cp.TIMING_LOG_ENV: str(log)})
        with env, \
                mock.patch.object(cp.affected_tests, "changed_files",
                                  return_value=[]), \
                mock.patch.object(cp.affected_tests, "all_test_modules",
                                  return_value=set()), \
                mock.patch.object(cp.affected_tests, "pr_modules",
                                  return_value=set()), \
                mock.patch.object(cp.affected_tests, "e2e_needed",
                                  return_value=False), \
                mock.patch.object(cp, "run_steps",
                                  return_value=run_steps_result), \
                mock.patch.object(cp, "wheel_smoke", return_value=0):
            rc = cp.main(argv)
        return rc, log

    def test_passing_run_appends_one_row_with_named_fields(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rc, log = self._run_main(tmp, [], ([], []))
            self.assertEqual(rc, 0)
            rows = self._rows(log)
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["verdict"], "pass")
            self.assertEqual(row["mode"], "affected")
            self.assertEqual(row["pid"], os.getpid())
            self.assertIn("start", row)
            self.assertIn("end", row)
            self.assertGreaterEqual(row["duration_s"], 0)

    def test_failing_run_appends_one_fail_row(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            rc, log = self._run_main(tmp, ["--only", "guards"],
                                     (["release check"], []))
            self.assertEqual(rc, 1)
            rows = self._rows(log)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["verdict"], "fail")
            self.assertEqual(rows[0]["mode"], "only-guards")

    def test_mode_names_the_selection_and_its_modifiers(self):
        import argparse
        base = dict(full=False, only="all", e2e=False, shard=None)
        self.assertEqual(cp.timing_mode(argparse.Namespace(**base)),
                         "affected")
        self.assertEqual(cp.timing_mode(argparse.Namespace(
            **{**base, "full": True})), "full")
        self.assertEqual(cp.timing_mode(argparse.Namespace(
            **{**base, "only": "units"})), "only-units")
        self.assertEqual(cp.timing_mode(argparse.Namespace(
            **{**base, "e2e": True, "shard": (2, 4)})),
            "affected+e2e+shard-2/4")

    def test_write_is_idempotent_so_a_run_never_rows_twice(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "timing.jsonl"
            recorder = cp.TimingRecorder(log, "affected")
            recorder.write("pass")
            recorder.write("fail")
            rows = self._rows(log)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["verdict"], "pass")

    def test_killed_run_still_appends_its_row(self):
        # A child that installs the recorder and then sleeps; the
        # parent kills it with SIGTERM (the cap-kill shape). The
        # signal handler must leave exactly one "killed" row behind,
        # and the child must still die by that signal.
        import signal as signal_module
        import tempfile
        import textwrap
        import time
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "timing.jsonl"
            child = Path(tmp) / "child.py"
            child.write_text(textwrap.dedent(f"""
                import importlib.util, time
                spec = importlib.util.spec_from_file_location(
                    "check_pr", {str(REPO / "tools" / "check_pr.py")!r})
                cp = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(cp)
                rec = cp.TimingRecorder(cp.Path({str(log)!r}), "affected")
                rec.install()
                print("armed", flush=True)
                time.sleep(60)
                """), encoding="utf-8")
            proc = subprocess.Popen([sys.executable, str(child)],
                                    stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(proc.stdout.readline().strip(), "armed")
                proc.send_signal(signal_module.SIGTERM)
                rc = proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.kill()
            self.assertEqual(rc, -signal_module.SIGTERM)
            rows = self._rows(log)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["verdict"], "killed")
            self.assertEqual(rows[0]["mode"], "affected")


if __name__ == "__main__":
    unittest.main()
