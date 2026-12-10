import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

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


class E2eGate(unittest.TestCase):
    def test_flag_on_and_needed_runs_both_suites(self):
        steps, notice = cp.plan_e2e(STUDIO_CHANGE, True, STARTER, HOST)
        self.assertIsNone(notice)
        cmds = commands(steps)
        self.assertEqual(len([c for c in cmds if "tests/e2e/e2e.py" in c]), 2)
        self.assertTrue(any("--shots e2e-shots/minigame" in c for c in cmds))
        self.assertTrue(any(f"--game {STARTER}" in c and "--shots e2e-shots/starter" in c
                            for c in cmds))
        init = [s for s in steps if "init" in " ".join(str(c) for c in s[1])]
        self.assertEqual(len(init), 1)
        self.assertEqual(init[0][2], {"DD_HOST_FILE": str(HOST)})

    def test_flag_off_and_needed_prints_the_notice_and_runs_nothing(self):
        steps, notice = cp.plan_e2e(STUDIO_CHANGE, False, STARTER, HOST)
        self.assertEqual(steps, [])
        self.assertEqual(notice, "check_pr: e2e: needed for this change but not run — "
                                 "pass --e2e to run it locally, or CI will run it")

    def test_flag_off_and_not_needed_is_unchanged(self):
        steps, notice = cp.plan_e2e(PLAIN_CHANGE, False, STARTER, HOST)
        self.assertEqual(steps, [])
        self.assertIsNone(notice)

    def test_flag_on_and_not_needed_still_runs_nothing(self):
        steps, notice = cp.plan_e2e(PLAIN_CHANGE, True, STARTER, HOST)
        self.assertEqual(steps, [])
        self.assertIsNone(notice)

    def test_the_flag_is_wired_into_the_parser(self):
        r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"), "--help"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertIn("--e2e", r.stdout)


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

    def test_bad_shard_specs_are_refused(self):
        for spec in ("4/4", "0/0", "x/y", "1"):
            r = subprocess.run([sys.executable, str(REPO / "tools" / "check_pr.py"),
                                "--shard", spec],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, spec)


if __name__ == "__main__":
    unittest.main()
