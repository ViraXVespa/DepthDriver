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

    def test_a_deleted_test_file_selects_nothing(self):
        # A deleted test file stands in the diff but not in the tree
        # (issue #2312's whole-file cuts were the first to meet this):
        # its module cannot run, and the deletion alone must not read
        # as an unmapped change that answers with the whole suite.
        self.assertEqual(at.select_tests(["tests/unit/test_gone.py"]), set())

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

    def test_the_paths_every_pr_carries_do_not_run_everything(self):
        # Issue #859, finding 3 (measured 2026-12-12): every PR carries
        # a changelog entry, and changelog/, the fingerprint records,
        # the generated demo/showcase surfaces and .gitignore were all
        # unmapped, so 12 of 12 sampled PRs selected the whole suite
        # and affected mode saved nothing. They are mapped now: words
        # and generated surfaces select nothing (their freshness is
        # the guards' and the always-run set's business), and a
        # fingerprint record selects the suite that folds it.
        self.assertEqual(at.select_tests(["changelog/unreleased/0.9.99-x.md"]), set())
        self.assertEqual(at.select_tests(["demo/demo-data.json"]), set())
        self.assertEqual(at.select_tests(["showcase/index.html"]), set())
        self.assertEqual(at.select_tests([".gitignore"]), set())
        self.assertEqual(at.select_tests(["tests/unit/smoke_fingerprints/050-x.json"]),
                         {"tests.unit.test_smoke"})

    def test_a_package_data_file_runs_its_packages_tests(self):
        # A data file under depthdriver/ selects the tests that import
        # the nearest enclosing package, as a .py file there does.
        got = at.select_tests(["depthdriver/godot/testbed/project.godot"])
        self.assertIn("tests.unit.test_godot_testbed", got)
        self.assertIn("tests.unit.test_godot_trial", got)
        self.assertNotIn("tests.unit.test_smoke", got)

    def test_a_submodule_import_counts_as_importing_the_package(self):
        # test_trigger_evals does `from depthdriver.mcp.evals import
        # ...`; until #859 that form was invisible to the selector and
        # no MCP change ever ran it.
        got = at.select_tests(["depthdriver/mcp/server.py"])
        self.assertIn("tests.unit.test_trigger_evals", got)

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

    def test_guard_scoping_names_real_guards_and_stays_bounded(self):
        # Every guard id the workflows gate on must exist in the registry,
        # and the registry must not silently grow past the surfaces the
        # issue named (plus the GameRight workflow's own jobs).
        self.assertEqual(set(at.GUARD_INPUTS), {
            "roadmap", "vram", "mcp_doc", "cli_doc", "index_doc", "showcase", "docs",
            "profiles", "game_list", "dd_check", "meshset", "fresh_init",
            "verb_registration", "floor", "front_door", "baseline_pawl", "baselines_gr", "app_bundle",
            "wheel", "code_map", "load_graph", "file_cap", "contracts", "fingerprint_records"})
        self.assertEqual(at.ALL_GUARDS, set(at.GUARD_INPUTS) | {"release"})

    def test_release_guard_always_runs(self):
        # Its scope is the PR's own files; there is no change it skips.
        self.assertTrue(at.guard_needed("release", []))
        self.assertTrue(at.guard_needed("release", ["docs/SMOKE.md"]))

    def test_a_docs_only_change_runs_no_generated_surface_guard(self):
        needed = at.needed_guards(["docs/SMOKE.md"])
        self.assertIn("docs", needed)       # the docs copies read docs/
        self.assertIn("release", needed)    # always
        for guard in ("roadmap", "vram", "mcp_doc", "cli_doc", "index_doc", "showcase",
                      "profiles", "game_list", "dd_check", "meshset",
                      "fresh_init", "verb_registration", "floor", "front_door",
                      "baseline_pawl", "baselines_gr", "app_bundle", "wheel", "code_map",
                      "load_graph", "file_cap", "contracts", "fingerprint_records"):
            self.assertNotIn(guard, needed, guard)

    def test_each_surface_runs_on_its_own_inputs(self):
        cases = [
            (["design/roadmap.yaml"], "roadmap"),
            (["ROADMAP.md"], "roadmap"),
            (["workflows/catalog.yaml"], "vram"),
            (["profiles/16gb.toml"], "profiles"),
            (["depthdriver/mcp/server.py"], "mcp_doc"),
            (["depthdriver/imaging/cli.py"], "mcp_doc"),
            (["depthdriver/cli/main.py"], "cli_doc"),
            (["docs/INDEX.md"], "index_doc"),
            (["docs/FEATURES.md"], "showcase"),
            (["styles/nes/style.yaml"], "showcase"),
            (["tests/fixtures/minigame/depthdriver.toml"], "game_list"),
            (["tests/fixtures/minigame/depthdriver/style/checks.yaml"], "docs"),
            (["tools/meshset/manifest.yaml"], "meshset"),
            (["depthdriver/mesh/corroborate.py"], "meshset"),
            (["depthdriver/studio/app/src/main.tsx"], "app_bundle"),
            (["pyproject.toml"], "wheel"),
            (["design/code-map.md"], "code_map"),
            (["design/routes.yaml"], "load_graph"),
            (["depthdriver/core/store.py"], "file_cap"),
            ([".github/workflows/gameright.yml"], "contracts"),
            (["tools/index_doc.py"], "floor"),
            (["design/front-door-claims.yaml"], "front_door"),
            (["depthdriver/smoke/cases.py"], "front_door"),
            (["pyproject.toml"], "floor"),
            (["design/file-cap-baseline.json"], "baseline_pawl"),
            (["design/docs-baseline.json"], "baseline_pawl"),
            (["design/baseline-growth.json"], "baseline_pawl"),
            (["design/baseline-growth.d/2179-x.json"], "baseline_pawl"),
            (["tools/baseline_pawl.py"], "baseline_pawl"),
            (["tools/baseline_growth.py"], "baseline_pawl"),
            (["design/file-cap-baseline.json"], "baselines_gr"),
            (["design/baseline-growth.d/2241-x.json"], "baselines_gr"),
            (["tools/baseline_gr_check.py"], "baselines_gr"),
            (["tests/unit/smoke_fingerprints/next-9001.json"], "fingerprint_records"),
            (["tools/fingerprint_records.py"], "fingerprint_records"),
        ]
        for files, guard in cases:
            self.assertTrue(at.guard_needed(guard, files), (files, guard))

    def test_a_surface_is_not_staled_by_an_unrelated_change(self):
        # The #894 receipts, as selections: another branch's registry work
        # does not put the showcase on this branch, a catalog landing does
        # not put the roadmap here, and a Python landing elsewhere does
        # not move the file caps under a docs change.
        self.assertFalse(at.guard_needed("showcase", ["docs/SMOKE.md"]))
        self.assertFalse(at.guard_needed("roadmap", ["workflows/catalog.yaml"]))
        self.assertFalse(at.guard_needed("file_cap", ["docs/SMOKE.md"]))
        self.assertFalse(at.guard_needed("contracts", ["depthdriver/mcp/server.py"]))
        self.assertFalse(at.guard_needed("mcp_doc", ["depthdriver/cli/main.py"]))
        self.assertFalse(at.guard_needed("cli_doc", ["depthdriver/mcp/server.py"]))
        self.assertTrue(at.guard_needed("index_doc", ["docs/FEATURES.md"]))
        self.assertTrue(at.guard_needed("index_doc", ["depthdriver/mcp/server.py"]))
        self.assertFalse(at.guard_needed("index_doc", ["docs/SMOKE.md"]))
        # Only the checklist copy inside the minigame fixture is a docs
        # input. The rest of that fixture must not pull the docs guard in.
        self.assertFalse(at.guard_needed(
            "docs", ["tests/fixtures/minigame/depthdriver.toml"]))

    def test_guard_machinery_runs_every_guard(self):
        for machinery in ("tools/affected_tests.py", "tools/check_pr.py",
                          ".github/workflows/ci.yml",
                          ".github/workflows/gameright.yml",
                          ".github/workflows/nightly.yml"):
            self.assertEqual(at.needed_guards([machinery]), set(at.ALL_GUARDS),
                             machinery)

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
