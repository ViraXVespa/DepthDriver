"""The workflow drift carry (issue #2184).

.github/workflows/gameright-workflows.yml is the landing-time
form of the drift check: on pushes to main that move one of the
generator's inputs it runs tools/workflow_drift.py over the
landed tree and fails in the open when the correspondence fails.
These tests hold the carry to the shape the sibling carries
established, with its one denominated difference: it commits
nothing (there is no render it may honestly write — GameRight
#806), so it carries read permissions and no token-pinned push.
"""
import importlib.util
import unittest

from tests.helpers import REPO

CARRY = ".github/workflows/gameright-workflows.yml"


def guard_inputs():
    spec = importlib.util.spec_from_file_location(
        "affected_tests", REPO / "tools" / "affected_tests.py")
    affected = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(affected)
    return affected.GUARD_INPUTS["workflow_drift"]


def rendered_paths():
    """The guard's inputs as GitHub's matcher takes them:
    directory entries carry their `**`, and the guard's `*.gd`
    (its matcher spans directories) is written `**/*.gd`."""
    out = []
    for item in guard_inputs():
        if item.endswith("/"):
            out.append(item + "**")
        elif item == "*.gd":
            out.append("**/*.gd")
        else:
            out.append(item)
    out.append(CARRY)
    return out


class GamerightWorkflowsCarry(unittest.TestCase):
    def setUp(self):
        import yaml

        text = (REPO / CARRY).read_text(encoding="utf-8")
        self.doc = yaml.safe_load(text)

    def test_trigger_paths_are_the_guards_inputs(self):
        trigger = self.doc["on"] if "on" in self.doc else self.doc[True]
        self.assertEqual(trigger["push"]["branches"], ["main"])
        self.assertEqual(trigger["push"]["paths"], rendered_paths())
        self.assertIn("workflow_dispatch", trigger)

    def test_the_carry_commits_nothing(self):
        self.assertEqual(self.doc["permissions"], {"contents": "read"})
        self.assertFalse(self.doc["concurrency"]["cancel-in-progress"])
        steps = self.doc["jobs"]["verify"]["steps"]
        text = "\n".join(str(step.get("run", "")) for step in steps)
        self.assertNotIn("git push", text)
        self.assertNotIn("git commit", text)

    def test_the_verify_step_runs_the_check_required(self):
        steps = self.doc["jobs"]["verify"]["steps"]
        verify = next(step for step in steps
                      if step.get("name") ==
                      "The workflow runs the tree's check surfaces")
        self.assertEqual(verify["run"], "python3 tools/workflow_drift.py")
        self.assertEqual(verify["env"]["WORKFLOW_DRIFT_REQUIRED"], "1")
        # The judging tooling is the coupled tree, installed the
        # guards job's way (issue #2112).
        install = next(step for step in steps
                       if step.get("name") == "Install gameright (coupled tree)")
        self.assertIn("tools/coupling.py setup", install["run"])
        self.assertIn(".coupling/GameRight", install["run"])


if __name__ == "__main__":
    unittest.main()
