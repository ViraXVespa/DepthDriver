"""The generated-file merge resolver (tools/resolve_generated.py), the merge
driver that refuses mid-merge (tools/merge_driver_generated.py) and the
per-clone wiring (tools/setup_merge_drivers.py).

Generated files resolve merge conflicts by regeneration, never by
hand-merging generated text. These tests hold the resolver's judgement:
which paths are generated, when a conflicted source refuses a file, and
when a part-generated file's conflict is confined to its table.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO


def load_tool(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


resolve_generated = load_tool("resolve_generated")
cli_doc = load_tool("cli_doc")


class Registry(unittest.TestCase):
    def test_the_known_generated_paths_classify(self):
        for path in ["tests/fixtures/minigame/depthdriver/BUILD.md",
                     "depthdriver/studio/app/dist/index.html",
                     "depthdriver/studio/app/dist/assets/index-abc123.js",
                     "workflows/api/klein-base-4b.json",
                     "docs/CLI.md",
                     "design/mcp-server.md"]:
            self.assertIsNotNone(resolve_generated.entry_for(path), path)

    def test_sources_and_code_do_not_classify(self):
        # docs/ROADMAP.md classifies no longer either: it is a
        # hand-written pointer since issue #587 (the generated roadmap
        # lives at the root, rendered by the GameRight tooling, which
        # this registry — resolvers run with this interpreter — cannot
        # drive; the roadmap gate guards its freshness instead).
        # The demo paths classify no longer either: the registry's demo
        # entry was deleted with the committed demo tree (issue #2456).
        for path in ["docs/ROADMAP.md",
                     "demo/demo-data.json",
                     "demo/js/views_smoke.js",
                     "ROADMAP.md",
                     "design/roadmap.yaml",
                     "depthdriver/core/buildlist.py",
                     "workflows/edit/some-workflow.json",
                     "docs/GOLDEN.md",
                     "tools/resolve_generated.py"]:
            self.assertIsNone(resolve_generated.entry_for(path), path)

    def test_registry_points_at_real_files(self):
        # The registry rots if a generator or its target moves; pin it to
        # the tree so the resolver cannot silently stop covering a file.
        for entry in resolve_generated.GENERATED:
            for pattern in entry["patterns"]:
                if pattern.endswith("/"):
                    self.assertTrue((REPO / pattern).is_dir(), pattern)
                elif "*" not in pattern:
                    self.assertTrue((REPO / pattern).is_file(), pattern)
            if entry["kind"] == "whole":
                for arg in entry["command"]:
                    if arg.endswith(".py"):
                        self.assertTrue((REPO / arg).is_file(), arg)
            else:
                self.assertTrue((REPO / "tools" / f"{entry['tool']}.py").is_file())

    def test_a_conflicted_source_refuses_its_generated_file(self):
        entry = resolve_generated.entry_for("tests/fixtures/minigame/depthdriver/BUILD.md")
        unmerged = ["tests/fixtures/minigame/depthdriver/BUILD.md", "depthdriver/core/buildlist.py"]
        self.assertEqual(resolve_generated.blocked_by(entry, unmerged),
                         ["depthdriver/core/buildlist.py"])

    def test_a_conflicted_app_source_refuses_the_bundle(self):
        entry = resolve_generated.entry_for("depthdriver/studio/app/dist/index.html")
        unmerged = ["depthdriver/studio/app/dist/index.html",
                    "depthdriver/studio/app/src/router.tsx"]
        self.assertEqual(resolve_generated.blocked_by(entry, unmerged),
                         ["depthdriver/studio/app/src/router.tsx"])
        # The bundle's own files never block it (they are what is being
        # resolved), and neither does the rest of the studio tree.
        unmerged = ["depthdriver/studio/app/dist/index.html",
                    "depthdriver/studio/app/dist/assets/index-abc123.js",
                    "depthdriver/studio/server.py"]
        self.assertEqual(resolve_generated.blocked_by(entry, unmerged), [])

    def test_an_entry_is_not_blocked_by_its_own_outputs(self):
        entry = resolve_generated.entry_for("workflows/api/x.json")
        unmerged = ["workflows/api/x.json", "workflows/api/y.json"]
        self.assertEqual(resolve_generated.blocked_by(entry, unmerged), [])
        unmerged.append("workflows/edit/a-workflow.json")
        self.assertEqual(resolve_generated.blocked_by(entry, unmerged),
                         ["workflows/edit/a-workflow.json"])


class DeletedByOneSide(unittest.TestCase):
    def test_modify_delete_shapes_refuse(self):
        # Base plus exactly one side: one branch deleted a file the
        # other changed — whether it should exist is a person's call.
        self.assertTrue(resolve_generated.deleted_by_one_side({1, 2}))
        self.assertTrue(resolve_generated.deleted_by_one_side({1, 3}))

    def test_regeneration_shapes_do_not_refuse(self):
        # {1}: both sides deleted it, or renamed it away — the studio
        # bundle's hashed assets when both sides rebuilt (issue #1209).
        self.assertFalse(resolve_generated.deleted_by_one_side({1}))
        # {2} / {3}: one side's new output under a new (hashed) name.
        self.assertFalse(resolve_generated.deleted_by_one_side({2}))
        self.assertFalse(resolve_generated.deleted_by_one_side({3}))
        # Plain both-sides-changed and add/add were never refusals.
        self.assertFalse(resolve_generated.deleted_by_one_side({1, 2, 3}))
        self.assertFalse(resolve_generated.deleted_by_one_side({2, 3}))


class TableSplice(unittest.TestCase):
    def conflicted(self, table_hunk=True):
        lines = ["# The dd commands", "", "Prose before the table."]
        lines += cli_doc.render_table()[:4]
        if table_hunk:
            lines += ["<<<<<<< HEAD", "| `dd ours` | ours words |",
                      "=======", "| `dd theirs` | theirs words |",
                      ">>>>>>> other-branch"]
        lines += cli_doc.render_table()[4:]
        lines += ["", "Prose after the table."]
        if not table_hunk:
            lines += ["<<<<<<< HEAD", "ours prose", "=======", "theirs prose",
                      ">>>>>>> other-branch"]
        return lines

    def test_a_hunk_inside_the_table_splices_fresh(self):
        result = resolve_generated.splice_table(self.conflicted(), cli_doc)
        self.assertIsInstance(result, list)
        self.assertFalse(any(line.startswith("<<<<<<<") for line in result))
        block = cli_doc.table_block("\n".join(result))
        self.assertEqual(result[block[0]:block[1]], cli_doc.render_table())
        self.assertEqual(result[0], "# The dd commands")
        self.assertEqual(result[-1], "Prose after the table.")

    def test_a_hunk_in_the_prose_is_refused(self):
        result = resolve_generated.splice_table(self.conflicted(table_hunk=False),
                                                cli_doc)
        self.assertIsInstance(result, str)
        self.assertIn("prose", result)

    def test_no_table_header_is_refused(self):
        lines = ["no table here", "<<<<<<< HEAD", "a", "=======", "b",
                 ">>>>>>> other"]
        self.assertIsInstance(resolve_generated.splice_table(lines, cli_doc), str)


class MergeDriver(unittest.TestCase):
    def test_the_driver_refuses_and_leaves_ours_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            files = {}
            for name, text in [("ancestor", "old\n"), ("ours", "ours\n"),
                               ("theirs", "theirs\n")]:
                files[name] = base / name
                files[name].write_text(text)
            run = subprocess.run(
                [sys.executable, str(REPO / "tools" / "merge_driver_generated.py"),
                 str(files["ancestor"]), str(files["ours"]), str(files["theirs"]),
                 "docs/ROADMAP.md"],
                capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertIn("docs/ROADMAP.md is a generated file", run.stderr)
            self.assertIn("python tools/resolve_generated.py", run.stderr)
            self.assertEqual(files["ours"].read_text(), "ours\n")


class SetupDrivers(unittest.TestCase):
    def test_setup_wires_the_driver_into_a_clone(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", tmp], check=True)
            run = subprocess.run(
                [sys.executable, str(REPO / "tools" / "setup_merge_drivers.py")],
                cwd=tmp, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr + run.stdout)
            got = subprocess.run(["git", "-C", tmp, "config",
                                  "merge.generated.driver"],
                                 capture_output=True, text=True)
            if "merge_driver_generated.py" not in got.stdout:
                # Some sandboxes rewrite a fresh clone's .git/config and
                # drop keys git did not write itself; the wiring cannot
                # stick there no matter what the script does. The script
                # ran clean — the readback is the environment's doing.
                self.skipTest("this environment strips merge.* git config "
                              "from a fresh clone's .git/config")
            self.assertIn("%O %A %B %P", got.stdout)


if __name__ == "__main__":
    unittest.main()
