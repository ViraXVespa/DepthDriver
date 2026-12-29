import fnmatch
import importlib.util
import os
import re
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
                         {"tests.unit.test_bricks"})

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


    def test_pr_modules_for_a_docs_only_change_are_exactly_the_always_run_set(self):
        # The diff-based selection runs nothing for words; the PR path still
        # runs the cross-cutting set — that is the pre-merge read.
        self.assertEqual(at.pr_modules(["README.md"]), set(at.ALWAYS_RUN))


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
            "wheel", "code_map", "load_graph", "file_cap", "contracts", "fingerprint_records",
            "layers", "declared_deps"})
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
                      "load_graph", "file_cap", "contracts", "fingerprint_records",
                      "layers", "declared_deps"):
            self.assertNotIn(guard, needed, guard)

    def test_each_surface_runs_on_its_own_inputs(self):
        cases = [
            (["design/roadmap.yaml"], "roadmap"),
            (["workflows/catalog.yaml"], "vram"),
            (["profiles/16gb.toml"], "profiles"),
            (["depthdriver/mcp/server.py"], "mcp_doc"),
            (["depthdriver/imaging/cli.py"], "mcp_doc"),
            (["depthdriver/cli/main.py"], "cli_doc"),
            (["docs/INDEX.md"], "index_doc"),
            (["docs/FEATURES.md"], "showcase"),
            (["styles/nes/style.yaml"], "showcase"),
            (["tests/fixtures/minigame/depthdriver.toml"], "game_list"),
            (["tools/meshset/manifest.yaml"], "meshset"),
            (["depthdriver/mesh/corroborate.py"], "meshset"),
            (["depthdriver/studio/app/src/main.tsx"], "app_bundle"),
            (["pyproject.toml"], "wheel"),
            (["design/code-map-rows.md"], "code_map"),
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
            (["design/layer-baseline.json"], "layers"),
            (["depthdriver/core/store.py"], "layers"),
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

    def test_a_full_trigger_runs_every_guard(self):
        for trigger in ("tools/affected_tests.py", "tools/check_pr.py",
                        "pyproject.toml", "design/affected.yaml"):
            self.assertEqual(at.needed_guards([trigger]), set(at.ALL_GUARDS),
                             trigger)

    def test_a_workflow_change_runs_only_the_guards_that_name_it(self):
        # Issue #2925 — GR #2090's widening cure, applied here: the
        # workflows stood in the machinery set that ran every guard
        # on any workflow change. A workflow change now runs the
        # guards whose inputs it touches — contracts names
        # gameright.yml — plus release, which always runs.
        self.assertEqual(at.needed_guards([".github/workflows/ci.yml"]),
                         {"release"})
        self.assertEqual(at.needed_guards([".github/workflows/gameright.yml"]),
                         {"contracts", "release"})
        self.assertEqual(at.needed_guards([".github/workflows/nightly.yml"]),
                         {"release"})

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

    def test_landing_head_follows_the_base_tip(self):
        # Issue #2317: the landing head is the head that already contains
        # the base tip. The lifecycle, in a real repo: a branch off the
        # tip is a landing head; the base advancing leaves it behind;
        # merging the base up makes it one again.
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
                subprocess.run(git + ["commit", "-qam", "y"], cwd=root, check=True, capture_output=True)
                with unittest.mock.patch.object(at, "REPO", root):
                    self.assertTrue(at.is_ancestor("main", "work"))
                    self.assertTrue(at.is_ancestor("main", "main"))
                    subprocess.run(git + ["checkout", "-q", "main"], cwd=root, check=True, capture_output=True)
                    (root / "b.py").write_text("y = 1\n", encoding="utf-8")
                    subprocess.run(git + ["add", "."], cwd=root, check=True, capture_output=True)
                    subprocess.run(git + ["commit", "-qm", "z"], cwd=root, check=True, capture_output=True)
                    self.assertFalse(at.is_ancestor("main", "work"))
                    subprocess.run(git + ["checkout", "-q", "work"], cwd=root, check=True, capture_output=True)
                    subprocess.run(git + ["merge", "-q", "--no-edit", "main"], cwd=root, check=True, capture_output=True)
                    self.assertTrue(at.is_ancestor("main", "work"))
                    with self.assertRaises(RuntimeError):
                        at.is_ancestor("no-such-ref", "work")
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest(f"git not available: {exc}")


def _suite_map_sections() -> dict[str, list[list[str]]]:
    """design/suite-map.md's sections, each a list of table rows
    (a row is its cells, the suite's name first)."""
    text = (REPO / "design" / "suite-map.md").read_text(encoding="utf-8")
    sections: dict[str, list[list[str]]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif (current is not None and line.startswith("| ")
              and not line.startswith("| ---")
              and not line.startswith("| Suite")):
            sections[current].append(
                [cell.strip() for cell in line.strip().strip("|").split("|")])
    return sections


def _section(sections: dict[str, list[list[str]]], head: str) -> list[list[str]]:
    for name, rows in sections.items():
        if name.startswith(head):
            return rows
    raise AssertionError(f"design/suite-map.md has no {head!r} section")


def _unit_problems(record_names: set[str], tree_names: set[str]) -> list[str]:
    problems = [f"unit module {name} stands in tests/unit but the suite "
                f"record does not name it" for name in sorted(tree_names - record_names)]
    problems += [f"the suite record names unit module {name}, which does "
                 f"not stand in tests/unit" for name in sorted(record_names - tree_names)]
    return problems


# The prove umbrella's own checks among the registry's guards, as the
# suite record's population note states them. The umbrella denominates
# them (the carried CHECK_SYSTEMS table in gameright-prove, joined to
# this tree by issue #2367's step), not the guards phase, so the
# record's guards section does not carry them. The set is stated here
# rather than read from the carried package for a plain reason:
# nothing in this tree imports gameright — the coupling is the CLI and
# the coupled venv, and the CI environments that run this module
# (the floor job, the test shards) install requirements.txt only. The
# statement's provenance is the record's note and the carried table,
# both read at this check's landing (issue #2368); if the umbrella
# ever drops one of the three, the pin below fails naming it, and if
# it ever takes a fourth registry guard, the record's next edit is
# where that shows — the one direction this check cannot make loud,
# stated rather than hidden.
PROVE_GUARDS = {"contracts", "file_cap", "load_graph"}


def _guard_problems(record_names: set[str], registry: set[str]) -> list[str]:
    """The record's guards section names the guards registry minus the
    prove umbrella's own checks (PROVE_GUARDS), plus release."""
    expected = (registry - PROVE_GUARDS) | {"release"}
    problems = [f"guard {name} stands in the registry but the suite "
                f"record's guards section does not name it"
                for name in sorted(expected - record_names)]
    problems += [f"the suite record's guards section names {name}, which "
                 f"is not a guards-phase guard (a prove check is "
                 f"named by the prove ruleset, not this section)"
                 for name in sorted(record_names - expected)]
    return problems


class DeclarationForm(unittest.TestCase):
    """The registry's home is design/affected.yaml (issue #2925): the
    module's tables are read from it, the workflows stand out of the
    full triggers, and the coupled judge answers the same registry
    the same way on the cure's specimens."""

    def test_the_declaration_carries_the_registry(self):
        self.assertIn("design/affected.yaml", at.FULL_TRIGGERS)
        self.assertFalse(any(t.startswith(".github/") for t in at.FULL_TRIGGERS),
                         at.FULL_TRIGGERS)
        self.assertEqual(len(at.GUARD_INPUTS), 26)
        self.assertIn(".gitattributes", at.NO_TESTS)
        self.assertIn("depthdriver/studio/", at.E2E_PATTERNS)

    def test_the_literal_guard_table_agrees_with_the_declaration(self):
        # The workflow generator reads the tree's guard names from
        # the module's literal table (a mapping literal is the
        # only form its reader takes); the declaration is the
        # coupled judge's home. One registry on two surfaces:
        # this pin makes a drift between them fail on the change
        # that makes it.
        text = (REPO / "design" / "affected.yaml").read_text(encoding="utf-8")
        declared = {}
        in_guards = False
        current = None
        for line in text.splitlines():
            if line.startswith("guards:"):
                in_guards = True
                continue
            if not in_guards:
                continue
            if line and not line.startswith((" ", "#")):
                break
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if line.startswith("  ") and not line.startswith("    ") \
                    and stripped.endswith(":") and not stripped.startswith("- "):
                current = stripped[:-1]
                declared[current] = []
            elif stripped.startswith("- ") and current is not None:
                declared[current].append(stripped[2:].strip("\"'"))
        self.assertEqual({k: tuple(v) for k, v in declared.items()},
                         dict(at.GUARD_INPUTS))

    def test_a_workflow_change_selects_the_whole_suite(self):
        # The workflows are no longer triggers; a workflow file is
        # mapped by no branch and stands outside the no-tests
        # classes, so the selection answers whole — the same answer
        # the trigger gave, reached the coupled derivation's way.
        self.assertEqual(at.select_tests([".github/workflows/ci.yml"]),
                         at.all_test_modules())

    def test_the_coupled_judge_agrees_on_the_workflow_specimens(self):
        spec_rc = importlib.util.spec_from_file_location(
            "roadmap_check", REPO / "tools" / "roadmap_check.py")
        rc = importlib.util.module_from_spec(spec_rc)
        spec_rc.loader.exec_module(rc)
        exe = rc.find_gameright()
        if exe is None:
            self.skipTest("no gameright executable stands")
        def coupled(mode, files, guard=None):
            cmd = [exe, "prove", "affected-tests", "--root", str(REPO),
                   "--files", ",".join(files), mode]
            if guard:
                cmd.append(guard)
            out = subprocess.run(cmd, capture_output=True, text=True,
                                 timeout=300)
            self.assertEqual(out.returncode, 0, out.stderr)
            return out.stdout
        gameright_yml = [".github/workflows/gameright.yml"]
        self.assertIn("\ntrue\n", "\n" + coupled("--guard", gameright_yml, "contracts"))
        self.assertIn("\nfalse\n", "\n" + coupled("--guard", gameright_yml, "roadmap"))
        self.assertTrue(at.guard_needed("contracts", gameright_yml))
        self.assertFalse(at.guard_needed("roadmap", gameright_yml))
        out = coupled("--guards", [".github/workflows/ci.yml"])
        match = re.search(r"guards=\"?(\[[^\]]*\])\"?", out)
        self.assertIsNotNone(match, out)
        self.assertEqual(set(eval(match.group(1))), set())
        self.assertEqual(at.needed_guards([".github/workflows/ci.yml"]),
                         {"release"})


class ExtrasScoping(unittest.TestCase):
    """The extras legs' terrains (issue #3126): the declaration's
    extras section, read by the module beside the guards. A leg
    runs when the change touches its terrain, a full trigger
    stands every leg up, and a set with no declared terrain is
    never stood down. The terrains' agreement with the legs'
    actual suite selection is pinned in
    tests/unit/test_declared_extras.py, where that derivation
    already stands paid."""

    def test_the_declaration_carries_the_terrains(self):
        self.assertEqual(set(at.EXTRA_TERRAINS), {"cv", "studio"})
        self.assertIn("depthdriver/", at.EXTRA_TERRAINS["cv"])
        self.assertIn("depthdriver/", at.EXTRA_TERRAINS["studio"])

    def test_the_terrains_named_paths_stand(self):
        files = [p.relative_to(REPO).as_posix() for p in REPO.rglob("*")
                 if p.is_file() and ".git" not in p.parts]

        def stands(pattern: str) -> bool:
            if pattern.endswith("/"):
                return (REPO / pattern).is_dir()
            if "*" in pattern:
                return any(fnmatch.fnmatch(name, pattern) for name in files)
            return (REPO / pattern).is_file()

        for extra, patterns in at.EXTRA_TERRAINS.items():
            for pattern in patterns:
                self.assertTrue(
                    stands(pattern),
                    f"EXTRA_TERRAINS[{extra}] names {pattern}, which does not stand")

    def test_a_change_outside_both_terrains_stands_both_down(self):
        for files in (["README.md"], ["changelog/unreleased/next-x.md"],
                      ["docs/design/part-b.md"], ["design/roadmap.yaml"]):
            self.assertFalse(at.extra_needed("cv", files), files)
            self.assertFalse(at.extra_needed("studio", files), files)

    def test_a_suite_file_stands_its_own_leg_up_only(self):
        self.assertTrue(at.extra_needed("cv", ["tests/unit/test_smoke.py"]))
        self.assertFalse(at.extra_needed("studio", ["tests/unit/test_smoke.py"]))
        self.assertTrue(at.extra_needed("studio", ["tests/unit/test_studio.py"]))
        self.assertFalse(at.extra_needed("cv", ["tests/unit/test_studio.py"]))

    def test_a_product_change_stands_both_up(self):
        for files in (["depthdriver/imaging/key.py"],
                      ["depthdriver/cli/main.py"], ["dd.py"]):
            self.assertTrue(at.extra_needed("cv", files), files)
            self.assertTrue(at.extra_needed("studio", files), files)

    def test_a_full_trigger_stands_every_leg_up(self):
        for trigger in at.FULL_TRIGGERS:
            self.assertTrue(at.extra_needed("cv", [trigger]), trigger)
            self.assertTrue(at.extra_needed("studio", [trigger]), trigger)

    def test_a_set_with_no_declared_terrain_always_runs(self):
        self.assertTrue(at.extra_needed("e2e", ["README.md"]))
        self.assertTrue(at.extra_needed("e2e", []))


class SuiteMapAgreement(unittest.TestCase):
    """The suite record and the selection tables agree (issue #2368).

    design/suite-map.md is the suite record (issue #2367);
    the selection tables are the module's read of
    design/affected.yaml, the registry's home since issue #2925.
    These pins convert the drift between them from silent to loud: a
    suite added without its record line, a guard renamed on one side
    only, a table entry naming a path that does not stand — each
    fails here, on the change that makes it. The check verifies
    agreement, not judgement: which suites join ALWAYS_RUN and which
    inputs join a guard stay human calls, recorded in the tables'
    own comments. This module is itself in ALWAYS_RUN, so the pins
    run on every PR and in the full suite on main.
    """

    @classmethod
    def setUpClass(cls):
        cls.sections = _suite_map_sections()
        cls.unit_rows = _section(cls.sections, "Unit")
        cls.guard_rows = _section(cls.sections, "Guards")

    def test_the_records_unit_section_is_the_trees_unit_modules(self):
        record_names = [row[0] for row in self.unit_rows]
        self.assertEqual(len(record_names), len(set(record_names)),
                         "the record names a unit module twice")
        tree_names = {p.stem for p in (REPO / "tests" / "unit").glob("test_*.py")}
        self.assertEqual(_unit_problems(set(record_names), tree_names), [])

    def test_the_records_unit_rows_name_their_own_files(self):
        for row in self.unit_rows:
            named = f"tests/unit/{row[0]}.py"
            self.assertIn(f"`{named}`", row[2], row[0])
            self.assertTrue((REPO / named).is_file(), named)

    def test_the_records_guards_section_is_the_registry_minus_the_prove_checks(self):
        record_names = {row[0] for row in self.guard_rows}
        problems = _guard_problems(record_names, set(at.GUARD_INPUTS))
        self.assertEqual(problems, [])

    def test_the_check_names_a_dropped_or_renamed_line(self):
        # The pins above are not vacuous: feed the comparisons a
        # record with a unit line dropped and a guard renamed, and
        # the problems name both.
        tree_names = {p.stem for p in (REPO / "tests" / "unit").glob("test_*.py")}
        dropped = set(tree_names) - {sorted(tree_names)[0]}
        problems = _unit_problems(dropped, tree_names)
        self.assertEqual(len(problems), 1)
        self.assertIn(sorted(tree_names)[0], problems[0])
        record_names = {row[0] for row in self.guard_rows}
        renamed = (record_names - {"floor"}) | {"floors"}
        problems = _guard_problems(renamed, set(at.GUARD_INPUTS))
        self.assertTrue(any("floor" in p for p in problems), problems)

    def test_the_always_run_set_stands_in_the_record(self):
        record_names = {row[0] for row in self.unit_rows}
        always = {module.rsplit(".", 1)[1] for module in at.ALWAYS_RUN}
        self.assertLessEqual(always, record_names)

    def test_the_tables_named_paths_stand(self):
        files = [p.relative_to(REPO).as_posix() for p in REPO.rglob("*")
                 if p.is_file() and ".git" not in p.parts]

        def stands(pattern: str) -> bool:
            if pattern.endswith("/"):
                return (REPO / pattern).is_dir()
            if "*" in pattern:
                return any(fnmatch.fnmatch(name, pattern) for name in files)
            return (REPO / pattern).is_file()

        for pattern in list(at.FULL_TRIGGERS):
            self.assertTrue(stands(pattern),
                            f"the tables name {pattern}, which does not stand")
        for guard, patterns in at.GUARD_INPUTS.items():
            for pattern in patterns:
                self.assertTrue(
                    stands(pattern),
                    f"GUARD_INPUTS[{guard}] names {pattern}, which does not stand")

    def test_the_records_e2e_files_are_the_runners_files(self):
        runner_text = (REPO / "tools" / "check_pr.py").read_text(encoding="utf-8")
        runner_files = set(re.findall(r"(tests/e2e/[\w.]+)", runner_text))
        record_files = set()
        for row in _section(self.sections, "E2E"):
            record_files |= set(re.findall(r"`(tests/e2e/[\w.]+)`", row[2]))
        self.assertEqual(record_files, runner_files)

    def test_the_records_standalone_files_stand(self):
        for row in _section(self.sections, "Standalone"):
            for token in re.findall(r"`([^`]+)`", row[2]):
                if "/" in token and (token.endswith(".py") or token.endswith("/")):
                    self.assertTrue((REPO / token).exists(),
                                    f"{row[0]} names {token}, which does not stand")


if __name__ == "__main__":
    unittest.main()
