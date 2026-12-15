"""`dd nodes`: the shared pack registry, the three-way status read and
the pinned install (issue #2024).

The disagreement cases are the point of the surface, so each is named
and pinned: declared-not-installed, installed at the wrong rev,
installed where its rev cannot be read, pinned-not-declared,
declared-not-registered, and the two sources pinning one pack
differently — plus the agreeing case, and the shipped registry
agreeing with the catalog it was seeded from. Install runs against a
fake git runner and temp folders: no network, no real clones.
"""
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver import yamlio
from depthdriver.nodes import cli as nodes_cli
from depthdriver.nodes import core


def reg_entry(pack="PackA", rev="aaa111", workflows=("wf-a",), **kw):
    entry = {"pack": pack, "repo": "https://example.invalid/PackA", "license": "MIT",
             "rev": rev, "path": None, "platform": None, "note": None,
             "workflows": list(workflows)}
    entry.update(kw)
    return entry


def dec_entry(pack="PackA", rev="aaa111", workflows=("wf-a",), **kw):
    entry = {"pack": pack, "repo": "https://example.invalid/PackA", "license": "MIT",
             "rev": rev, "path": None, "platform": None,
             "workflows": list(workflows), "pin_conflict": None}
    entry.update(kw)
    return entry


def problems_of(rows):
    return [p for row in rows for p in row["problems"]]


class Registry(unittest.TestCase):
    def test_the_shipped_registry_agrees_with_the_catalog(self):
        """Seeded from the catalog's declarations, so at birth the two
        sources name the same packs, repos, licenses, revs and
        workflows — `dd check`'s registry problems are none."""
        self.assertEqual(core.registry_problems(), [])
        registry = core.load_registry()
        declared = core.declared_packs()
        self.assertEqual(sorted(registry), sorted(declared))
        for name, entry in registry.items():
            self.assertEqual(entry["license"], declared[name]["license"])
            self.assertEqual(sorted(entry["workflows"]), sorted(declared[name]["workflows"]))

    def test_pinned_not_declared_is_a_registry_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "packs.yaml"
            doc = {"schema": "dd.node-packs/1", "packs": [
                {"pack": "GhostPack", "repo": "https://example.invalid/ghost",
                 "license": "MIT", "rev": "abc123", "workflows": ["wf-a"]}]}
            path.write_text(yamlio.dumps(doc), encoding="utf-8")
            problems = core.registry_problems(path)
        self.assertTrue(any("GhostPack" in p and "no workflow" in p for p in problems), problems)

    def test_declared_not_registered_is_a_registry_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "packs.yaml"
            doc = {"schema": "dd.node-packs/1", "packs": [
                {"pack": "ComfyUI-Hi3D", "repo": "https://github.com/Aero-Ex/ComfyUI-Hi3D",
                 "license": "Hi3D Open License Agreement 1.0",
                 "rev": "d1ad696c461893e55e1069bcf956e488c80d2463", "workflows": ["hi3d-int8"]}]}
            path.write_text(yamlio.dumps(doc), encoding="utf-8")
            problems = core.registry_problems(path)
        self.assertTrue(any("ComfyUI_IPAdapter_plus" in p and "missing from nodes/packs.yaml" in p
                            for p in problems), problems)

    def test_a_pin_disagreement_is_a_registry_problem(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "packs.yaml"
            doc = yamlio.load(core.registry_path())
            for entry in doc["packs"]:
                if entry["pack"] == "ComfyUI-Hi3D":
                    entry["rev"] = "0" * 40
            path.write_text(yamlio.dumps(doc), encoding="utf-8")
            problems = core.registry_problems(path)
        self.assertTrue(any("ComfyUI-Hi3D" in p and "pinned rev" in p for p in problems), problems)


class Status(unittest.TestCase):
    def rows(self, registry=None, declared=None, installed=None):
        return core.status_rows(
            {"PackA": reg_entry()} if registry is None else registry,
            {"PackA": dec_entry()} if declared is None else declared,
            {"PackA": {"rev": "aaa111", "remote": "https://example.invalid/PackA"}}
            if installed is None else installed)

    def test_the_agreeing_case(self):
        rows = self.rows()
        self.assertEqual(problems_of(rows), [])
        self.assertIn("Everything agrees", core.render_status(rows, Path("custom_nodes")))

    def test_declared_not_installed(self):
        rows = self.rows(installed={})
        self.assertTrue(any("not installed" in p for p in problems_of(rows)), problems_of(rows))

    def test_installed_at_the_wrong_rev(self):
        rows = self.rows(installed={"PackA": {"rev": "bbb222", "remote": None}})
        problems = problems_of(rows)
        self.assertTrue(any("bbb222" in p and "aaa111" in p for p in problems), problems)

    def test_installed_where_its_rev_cannot_be_read(self):
        rows = self.rows(installed={"PackA": {"rev": None, "remote": None}})
        self.assertTrue(any("cannot be read" in p for p in problems_of(rows)), problems_of(rows))

    def test_pinned_not_declared(self):
        rows = self.rows(declared={}, installed={})
        self.assertTrue(any("no workflow's catalog entry declares it" in p
                            for p in problems_of(rows)), problems_of(rows))

    def test_declared_not_registered(self):
        rows = self.rows(registry={}, installed={})
        self.assertTrue(any("missing from nodes/packs.yaml" in p
                            for p in problems_of(rows)), problems_of(rows))

    def test_the_catalog_and_the_registry_pinning_differently(self):
        rows = self.rows(registry={"PackA": reg_entry(rev="ccc333")})
        self.assertTrue(any("ccc333" in p and "aaa111" in p for p in problems_of(rows)),
                        problems_of(rows))

    def test_an_installed_pack_nobody_knows(self):
        rows = self.rows(installed={"PackA": {"rev": "aaa111", "remote": None},
                                    "Mystery": {"rev": "ddd444", "remote": None}})
        self.assertTrue(any("Mystery" in r["pack"] and "does not know this pack" in p
                            for r in rows for p in r["problems"]), problems_of(rows))

    def test_an_unpinned_pack_is_named(self):
        rows = self.rows(registry={"PackA": reg_entry(rev=None)}, installed={})
        self.assertTrue(any("no pinned rev" in p for p in problems_of(rows)), problems_of(rows))

    def test_installed_state_not_read_is_a_note_not_a_disagreement(self):
        rows = core.status_rows({"PackA": reg_entry()}, {"PackA": dec_entry()}, None)
        self.assertEqual(problems_of(rows), [])
        self.assertTrue(any("not read" in n for row in rows for n in row["notes"]))


class FakeGit:
    """Answers rev-parse/remote for the folders it is told about and
    records every other command instead of running it."""

    def __init__(self, revs=None, remotes=None):
        self.revs = revs or {}
        self.remotes = remotes or {}
        self.calls = []

    def __call__(self, cmd):
        if "rev-parse" in cmd:
            rev = self.revs.get(Path(cmd[2]).name)
            return (0, rev) if rev else (1, "not a git repository")
        if "get-url" in cmd:
            remote = self.remotes.get(Path(cmd[2]).name)
            return (0, remote) if remote else (1, "no such remote")
        self.calls.append(cmd)
        return 0, ""


class Installed(unittest.TestCase):
    def test_installed_packs_reads_each_folders_rev(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp)
            (custom / "PackA").mkdir()
            (custom / "PackB").mkdir()
            git = FakeGit(revs={"PackA": "aaa111"})
            found = core.installed_packs(custom, runner=git)
        self.assertEqual(found["PackA"]["rev"], "aaa111")
        self.assertIsNone(found["PackB"]["rev"])  # not a git checkout: rev unread, not guessed


class Install(unittest.TestCase):
    def setUp(self):
        self.registry = {"PackA": reg_entry(),
                         "ShipPack": reg_entry(pack="ShipPack", rev=None,
                                               path="comfy_nodes/dd_seamless_tile",
                                               workflows=("wf-b",))}

    def test_install_needs_a_selector(self):
        with self.assertRaises(core.NodesError):
            core.plan_install(self.registry, {}, Path("custom_nodes"))

    def test_workflow_selection_takes_only_that_workflows_packs(self):
        steps = core.plan_install(core.load_registry(), {}, Path("custom_nodes"),
                                  workflow="hi3d-int8")
        self.assertEqual([s["pack"] for s in steps], ["ComfyUI-Hi3D"])
        with self.assertRaises(core.NodesError):
            core.plan_install(self.registry, {}, Path("custom_nodes"), workflow="no-such")

    def test_a_missing_pack_is_cloned_at_its_pin(self):
        git = FakeGit()
        said = []
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            steps = core.plan_install(self.registry, {}, custom, all_packs=False,
                                      workflow="wf-a")
            problems = core.run_install(steps, custom, runner=git, say=said.append)
        self.assertEqual(problems, [])
        self.assertEqual(git.calls[0][:2], ["git", "clone"])
        self.assertIn("aaa111", git.calls[1])
        self.assertTrue(any("cloning" in line for line in said))

    def test_a_pack_at_its_pin_is_skipped(self):
        git = FakeGit()
        steps = core.plan_install(self.registry,
                                  {"PackA": {"rev": "aaa111", "remote": None}},
                                  Path("custom_nodes"), workflow="wf-a")
        self.assertEqual(steps[0]["action"], "skip")
        problems = core.run_install(steps, Path("custom_nodes"), runner=git, say=lambda line: None)
        self.assertEqual(problems, [])
        self.assertEqual(git.calls, [])

    def test_a_wrong_rev_is_moved_to_the_pin(self):
        git = FakeGit()
        steps = core.plan_install(
            self.registry,
            {"PackA": {"rev": "bbb222", "remote": "https://example.invalid/PackA"}},
            Path("custom_nodes"), workflow="wf-a")
        self.assertEqual(steps[0]["action"], "checkout")
        problems = core.run_install(steps, Path("custom_nodes"), runner=git, say=lambda line: None)
        self.assertEqual(problems, [])
        self.assertIn("fetch", git.calls[0])
        self.assertIn("aaa111", git.calls[1])

    def test_an_unpinned_pack_is_refused_by_name(self):
        registry = {"Loose": reg_entry(pack="Loose", rev=None)}
        steps = core.plan_install(registry, {}, Path("custom_nodes"), all_packs=True)
        self.assertEqual(steps[0]["action"], "refuse")
        said = []
        problems = core.run_install(steps, Path("custom_nodes"), runner=FakeGit(), say=said.append)
        self.assertTrue(any("Loose" in p and "no pinned rev" in p for p in problems), problems)

    def test_a_shipped_pack_is_copied_not_cloned(self):
        git = FakeGit()
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            steps = core.plan_install(self.registry, {}, custom, workflow="wf-b")
            self.assertEqual(steps[0]["action"], "copy")
            problems = core.run_install(steps, custom, runner=git, say=lambda line: None)
            self.assertEqual(problems, [])
            self.assertTrue((custom / "ShipPack").is_dir())
        self.assertEqual(git.calls, [])

    def test_a_shipped_pack_this_install_does_not_carry_is_refused(self):
        registry = {"ShipPack": reg_entry(pack="ShipPack", rev=None,
                                          path="comfy_nodes/no_such_pack",
                                          workflows=("wf-b",))}
        steps = core.plan_install(registry, {}, Path("custom_nodes"), workflow="wf-b")
        self.assertEqual(steps[0]["action"], "refuse")
        self.assertIn("does not carry", steps[0]["detail"])

    def test_requirements_are_named_not_run(self):
        git = FakeGit()
        said = []
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            dest = custom / "PackA"
            dest.mkdir(parents=True)
            (dest / "requirements.txt").write_text("somepackage\n", encoding="utf-8")
            steps = core.plan_install(self.registry, {}, custom, workflow="wf-a")
            problems = core.run_install(steps, custom, runner=git, say=said.append)
        self.assertEqual(problems, [])
        self.assertTrue(any("requirements.txt" in line and "does not run it" in line
                            for line in said), said)
        self.assertFalse(any("pip" in " ".join(call) for call in git.calls))


class Cli(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = nodes_cli_main(list(argv))
        return code, out.getvalue()

    def test_status_with_no_comfy_root_reports_the_unread_half(self):
        with mock.patch.object(nodes_cli, "_custom_nodes", return_value=None):
            code, out = self.run_cli("nodes", "status")
        self.assertEqual(code, 0)
        self.assertIn("not read", out)
        self.assertIn("ComfyUI_IPAdapter_plus", out)

    def test_status_on_an_empty_custom_nodes_names_the_disagreements(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            custom.mkdir()
            with mock.patch.object(nodes_cli, "_custom_nodes", return_value=custom):
                code, out = self.run_cli("nodes", "status")
        self.assertEqual(code, 1)
        self.assertIn("DISAGREE", out)
        self.assertIn("not installed", out)

    def test_install_dry_run_touches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            with mock.patch.object(nodes_cli, "_custom_nodes", return_value=custom):
                code, out = self.run_cli("nodes", "install", "--all", "--dry-run")
            self.assertEqual(code, 0)
            self.assertIn("Install plan", out)
            self.assertFalse(custom.exists())

    def test_install_declined_touches_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            custom = Path(tmp) / "custom_nodes"
            with mock.patch.object(nodes_cli, "_custom_nodes", return_value=custom), \
                    mock.patch.object(nodes_cli, "_ask", return_value="n"):
                code, out = self.run_cli("nodes", "install", "--workflow", "hi3d-int8")
            self.assertEqual(code, 0)
            self.assertIn("Not installed", out)
            self.assertFalse(custom.exists())


def nodes_cli_main(argv):
    from depthdriver.cli.main import main

    return main(argv)


if __name__ == "__main__":
    unittest.main()
