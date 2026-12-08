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


if __name__ == "__main__":
    unittest.main()
