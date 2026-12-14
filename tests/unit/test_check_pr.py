import importlib.util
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

STARTER = Path("/tmp/starter")
HOST = Path("/tmp/starter-host.toml")
STUDIO_CHANGE = ["depthdriver/studio/server.py"]
PLAIN_CHANGE = ["README.md"]


def commands(steps):
    return [" ".join(str(c) for c in cmd) for _name, cmd, _env in steps]


def flatten(chains):
    return [step for chain in chains for step in chain]


class E2eGate(unittest.TestCase):
    def test_flag_on_and_needed_runs_both_suites(self):
        chains, notice = cp.plan_e2e(STUDIO_CHANGE, True, STARTER, HOST)
        self.assertIsNone(notice)
        steps = flatten(chains)
        cmds = commands(steps)
        self.assertEqual(len([c for c in cmds if "tests/e2e/e2e.py" in c]), 2)
        self.assertTrue(any("--shots e2e-shots/minigame" in c for c in cmds))
        self.assertTrue(any(f"--game {STARTER}" in c and "--shots e2e-shots/starter" in c
                            for c in cmds))
        init = [s for s in steps if "init" in " ".join(str(c) for c in s[1])]
        self.assertEqual(len(init), 1)
        self.assertEqual(init[0][2], {"DD_HOST_FILE": str(HOST)})

    def test_suites_are_two_chains_and_the_starter_chain_keeps_its_order(self):
        chains, _notice = cp.plan_e2e(STUDIO_CHANGE, True, STARTER, HOST)
        self.assertEqual(len(chains), 2)
        self.assertEqual([s[0] for s in chains[0]], ["e2e, practice mode, fake game"])
        self.assertEqual([s[0] for s in chains[1]],
                         ["e2e starter game, from a fresh dd init",
                          "e2e, practice mode, starter types"])

    def test_flag_off_and_needed_prints_the_notice_and_runs_nothing(self):
        chains, notice = cp.plan_e2e(STUDIO_CHANGE, False, STARTER, HOST)
        self.assertEqual(chains, [])
        self.assertEqual(notice, "check_pr: e2e: needed for this change but not run — "
                                 "pass --e2e to run it locally, or CI will run it")

    def test_flag_off_and_not_needed_is_unchanged(self):
        chains, notice = cp.plan_e2e(PLAIN_CHANGE, False, STARTER, HOST)
        self.assertEqual(chains, [])
        self.assertIsNone(notice)

    def test_flag_on_and_not_needed_still_runs_nothing(self):
        chains, notice = cp.plan_e2e(PLAIN_CHANGE, True, STARTER, HOST)
        self.assertEqual(chains, [])
        self.assertIsNone(notice)


def step_names(steps):
    return [name for name, _cmd, _env in steps]


class GuardSteps(unittest.TestCase):
    def test_unscoped_runs_every_guard_as_before(self):
        names = step_names(cp.guard_steps(["docs/SMOKE.md"], Path("/tmp/x")))
        for expected in ("roadmap is current (GameRight check on design/roadmap.yaml)",
                         "MCP doc inventory matches the registry",
                         "CLI reference matches the parser",
                         "what-it-does index matches its sources",
                         "showcase page is current",
                         "mesh set manifest holds its contract",
                         "Python floor: no syntax or stdlib call newer "
                         "than the floor",
                         "release check"):
            self.assertIn(expected, names)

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

    def test_the_fresh_init_chain_stays_together(self):
        names = step_names(cp.guard_steps(["depthdriver/templates/game/depthdriver.toml"],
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

    def test_the_flag_is_wired_into_the_parser(self):
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"), "--help"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--e2e", r.stdout)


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


class RunUnits(unittest.TestCase):
    """The per-module unit phase (issue #859, finding 3): every module
    runs, every module is timed in the log, and a failure names its
    module without stopping the modules after it."""

    def _fake_run(self, outcomes):
        def fake(cmd, **kwargs):
            module = cmd[3]
            rc, stderr = outcomes[module]
            return subprocess.CompletedProcess(cmd, rc, stdout="", stderr=stderr)
        return fake

    def test_a_failing_module_is_named_and_the_rest_still_run(self):
        outcomes = {
            "tests.unit.test_ok": (0, "Ran 3 tests in 0.01s\n\nOK\n"),
            "tests.unit.test_bad": (1, "Ran 5 tests in 0.02s\n\nFAILED (failures=1)\n"),
            "tests.unit.test_after": (0, "Ran 1 test in 0.01s\n\nOK\n"),
        }
        with unittest.mock.patch.object(cp.subprocess, "run", self._fake_run(outcomes)):
            failures = cp.run_units(list(outcomes))
        self.assertEqual(failures, ["tests.unit.test_bad"])

    def test_all_passing_returns_no_failures(self):
        outcomes = {"tests.unit.test_ok": (0, "Ran 3 tests in 0.01s\n\nOK\n")}
        with unittest.mock.patch.object(cp.subprocess, "run", self._fake_run(outcomes)):
            self.assertEqual(cp.run_units(list(outcomes)), [])


class ShardPartition(unittest.TestCase):
    MODULES = {f"tests.unit.test_m{i:02d}" for i in range(23)}
    PINNED = {"tests.unit.test_m03", "tests.unit.test_m07"}

    def test_union_is_the_selection_and_no_module_appears_twice(self):
        shards = cp.shard_partition(self.MODULES, self.PINNED, 4)
        flat = [m for shard in shards for m in shard]
        self.assertEqual(sorted(flat), sorted(self.MODULES))
        self.assertEqual(len(flat), len(set(flat)))

    def test_deterministic_across_calls(self):
        self.assertEqual(cp.shard_partition(self.MODULES, self.PINNED, 4),
                         cp.shard_partition(set(self.MODULES), set(self.PINNED), 4))

    def test_pinned_set_lands_whole_in_shard_zero(self):
        shards = cp.shard_partition(self.MODULES, self.PINNED, 4)
        self.assertTrue(self.PINNED <= set(shards[0]))
        for shard in shards[1:]:
            self.assertFalse(self.PINNED & set(shard))

    def test_more_shards_than_modules_leaves_empty_shards(self):
        shards = cp.shard_partition({"tests.unit.test_only"}, set(), 4)
        self.assertEqual(sum(len(s) for s in shards), 1)
        self.assertEqual(shards[0], ["tests.unit.test_only"])

    def test_shards_are_sorted_and_roughly_balanced_by_weight(self):
        modules = cp.affected_tests.all_test_modules()
        shards = cp.shard_partition(modules, cp.affected_tests.ALWAYS_RUN, 4)
        for shard in shards:
            self.assertEqual(shard, sorted(shard))
        weights = [sum(cp._module_weight(m) for m in shard) for shard in shards]
        # The heaviest single module bounds how even any partition can be.
        heaviest = max(cp._module_weight(m) for m in modules)
        self.assertLessEqual(max(weights) - min(weights), heaviest)

    def test_the_new_flags_are_wired_into_the_parser(self):
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"), "--help"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--shard", r.stdout)
        self.assertIn("--only", r.stdout)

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


class VenvPathsAndScratch(unittest.TestCase):
    def test_venv_bin_picks_the_platform_layout(self):
        # Issues #1838/#1851: bin/<name> on POSIX, Scripts/<name>.exe
        # on Windows — the one helper every tool now asks.
        with mock.patch.object(cp.venv_paths, "_is_nt", return_value=False):
            self.assertEqual(cp.venv_paths.venv_bin(Path("/v"), "dd"), Path("/v/bin/dd"))
        with mock.patch.object(cp.venv_paths, "_is_nt", return_value=True):
            self.assertEqual(cp.venv_paths.venv_bin(Path("/v"), "dd"),
                             Path("/v") / "Scripts" / "dd.exe")

    def test_scratch_root_honours_tmpdir_and_defaults_under_home(self):
        # Issue #1741: TMPDIR wins when set; otherwise the scratch
        # lives under the user's home, never the system temp dir.
        with mock.patch.dict(os.environ, {"TMPDIR": "/somewhere/tmp"}):
            self.assertEqual(cp.scratch_root(), Path("/somewhere/tmp"))
        with mock.patch.dict(os.environ, {}, clear=True):
            root = cp.scratch_root()
            self.assertTrue(str(root).startswith(str(Path.home())))
            self.assertNotEqual(root, Path("/tmp"))


if __name__ == "__main__":
    unittest.main()
