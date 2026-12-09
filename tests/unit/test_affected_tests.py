import importlib.util
import os
import subprocess
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("affected_tests", REPO / "tools" / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)


class Selector(unittest.TestCase):
    def test_a_studio_change_runs_the_studio_tests(self):
        got = at.select_tests(["depthdriver/studio/backend.py"])
        self.assertIn("tests.unit.test_studio", got)
        self.assertNotIn("tests.unit.test_config", got)

    def test_a_test_file_change_runs_itself(self):
        self.assertEqual(at.select_tests(["tests/unit/test_data.py"]), {"tests.unit.test_data"})

    def test_a_catalog_change_runs_the_catalog_tests(self):
        got = at.select_tests(["depthdriver/catalog/actions.yaml"])
        self.assertIn("tests.unit.test_config", got)
        self.assertIn("tests.unit.test_comfy", got)
        self.assertIn("tests.unit.test_studio", got)  # the studio loads the catalog
        # test_mcp stood here while it read the spec through buildlist;
        # since issue #588 it reads the roadmap through core.roadmap
        # instead (the roadmap mapping below), and it is in ALWAYS_RUN,
        # so the PR path runs it on every change regardless.

    def test_a_roadmap_change_runs_the_roadmap_tests(self):
        # design/roadmap.yaml is the roadmap's source of truth since
        # issue #587; the tests that read it through core.roadmap run
        # when it changes (issue #588 wired this mapping).
        got = at.select_tests(["design/roadmap.yaml"])
        self.assertIn("tests.unit.test_config", got)
        self.assertIn("tests.unit.test_mcp", got)
        self.assertIn("tests.unit.test_vocabularies", got)

    def test_a_workflow_file_change_runs_the_workflow_tests(self):
        got = at.select_tests(["workflows/catalog.yaml"])
        self.assertIn("tests.unit.test_comfy", got)

    def test_a_docs_only_change_runs_nothing(self):
        self.assertEqual(at.select_tests(["README.md"]), set())
        self.assertEqual(at.select_tests(["docs/design/part-b.md"]), {"tests.unit.test_bricks"})

    def test_a_design_doc_change_runs_the_tests_that_read_it(self):
        # The settled designs live in design/ since the promotion (issue #589);
        # the grep test reads them there, and the MCP doc carries the generated
        # inventory the mcp_doc guard holds against the registry.
        self.assertEqual(at.select_tests(["design/bricks.md"]), {"tests.unit.test_bricks"})
        self.assertEqual(at.select_tests(["design/mcp-server.md"]),
                         {"tests.unit.test_bricks", "tests.unit.test_mcp_doc"})

    def test_a_cross_cutting_change_runs_everything(self):
        # The guards still run either way; the unit step runs the full suite.
        self.assertEqual(at.select_tests(["pyproject.toml"]), at.all_test_modules())
        self.assertEqual(at.select_tests([".github/workflows/ci.yml"]), at.all_test_modules())
        self.assertEqual(at.select_tests(["tests/helpers.py"]), at.all_test_modules())
        self.assertEqual(at.select_tests(["tools/affected_tests.py"]), at.all_test_modules())

    def test_an_unmapped_change_runs_everything(self):
        self.assertEqual(at.select_tests(["some-new-thing.txt"]), at.all_test_modules())

    def test_a_module_with_no_tests_runs_everything(self):
        # A brand-new module nobody imports yet must not pass by running nothing.
        self.assertEqual(at.select_tests(["depthdriver/brandnew/mod.py"]), at.all_test_modules())

    def test_an_empty_change_runs_everything(self):
        self.assertEqual(at.select_tests([]), at.all_test_modules())

    def test_the_always_run_set_names_real_modules(self):
        self.assertTrue(at.ALWAYS_RUN)
        self.assertLessEqual(at.ALWAYS_RUN, at.all_test_modules())

    def test_the_always_run_set_stays_small(self):
        # The set runs on every PR; growing it is a deliberate, reviewed act.
        self.assertLessEqual(len(at.ALWAYS_RUN), 10)

    def test_pr_modules_for_a_docs_only_change_are_exactly_the_always_run_set(self):
        # The diff-based selection runs nothing for words; the PR path still
        # runs the cross-cutting set — that is the pre-merge read.
        self.assertEqual(at.pr_modules(["README.md"]), set(at.ALWAYS_RUN))

    def test_pr_modules_are_the_affected_plus_the_always_run_set(self):
        files = ["depthdriver/studio/backend.py"]
        self.assertEqual(at.pr_modules(files),
                         at.select_tests(files) | set(at.ALWAYS_RUN))

    def test_pr_modules_cover_the_selector_for_a_test_file_change(self):
        # The PR #378 shape: a test file gaining an import staled the
        # selector's expectations, and the change selected only itself, so
        # no PR ran the selector's tests and the failure reached main. The
        # PR path now runs the cross-cutting set on that change too.
        got = at.pr_modules(["tests/unit/test_mcp.py"])
        self.assertIn("tests.unit.test_mcp", got)
        self.assertIn("tests.unit.test_affected_tests", got)
        self.assertLessEqual(set(at.ALWAYS_RUN), got)

    def test_e2e_gate(self):
        self.assertTrue(at.e2e_needed(["depthdriver/studio/server.py"]))
        self.assertTrue(at.e2e_needed(["tests/e2e/e2e.py"]))
        self.assertTrue(at.e2e_needed(["dd.py"]))
        self.assertFalse(at.e2e_needed(["design/roadmap.yaml"]))
        self.assertFalse(at.e2e_needed(["README.md"]))

    def test_changed_files_from_a_real_diff(self):
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                subprocess.run(git + ["init", "-q"], cwd=root, check=True, capture_output=True)
                subprocess.run(git + ["branch", "-m", "main"], cwd=root, check=True, capture_output=True)
                (root / "a.py").write_text("x = 1\n", encoding="utf-8")
                subprocess.run(git + ["add", "."], cwd=root, check=True, capture_output=True)
                subprocess.run(git + ["commit", "-qm", "x"], cwd=root, check=True, capture_output=True)
                subprocess.run(git + ["checkout", "-qb", "work"], cwd=root, check=True, capture_output=True)
                (root / "a.py").write_text("x = 2\n", encoding="utf-8")
                (root / "b.py").write_text("y = 1\n", encoding="utf-8")
                with unittest.mock.patch.object(at, "REPO", root):
                    got = at.changed_files("main")
                self.assertEqual(got, ["a.py", "b.py"])
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest(f"git not available: {exc}")


if __name__ == "__main__":
    unittest.main()
