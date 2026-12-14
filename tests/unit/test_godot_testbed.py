"""dd godot testbed: the delivery step (idempotent, hand-edit refusal,
removals, link mode) and the shipped testbed's contents."""
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from depthdriver.godot import deliver as dv


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


class DeliverTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.source = _tree(self.root / "src", {"a.gd": "A", "sub/b.tscn": "B"})
        self.into = self.root / "proj"
        self.into.mkdir()
        (self.into / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    def run_step(self, **kw):
        return dv.deliver(self.into, source=self.source, **kw)

    def dest(self, rel=""):
        return self.into / "dd_testbed" / rel

    def test_fresh_copy_places_everything_and_reports(self):
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertEqual(sorted(report["placed"]), ["a.gd", "sub/b.tscn"])
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "A")
        self.assertTrue(self.dest(dv.MANIFEST_NAME).is_file())

    def test_second_run_changes_nothing(self):
        self.run_step()
        before = {p: p.read_bytes() for p in self.dest().rglob("*") if p.is_file()}
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertEqual(report["placed"], [])
        self.assertEqual(report["updated"], [])
        self.assertEqual(sorted(report["current"]), ["a.gd", "sub/b.tscn"])
        after = {p: p.read_bytes() for p in self.dest().rglob("*") if p.is_file()}
        self.assertEqual(before, after)

    def test_source_change_updates_the_untouched_copy(self):
        self.run_step()
        (self.source / "a.gd").write_text("A2", encoding="utf-8")
        report = self.run_step()
        self.assertEqual(report["updated"], ["a.gd"])
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "A2")

    def test_hand_edit_is_refused_and_kept(self):
        self.run_step()
        (self.dest("a.gd")).write_text("mine", encoding="utf-8")
        (self.source / "a.gd").write_text("A2", encoding="utf-8")
        report = self.run_step()
        self.assertFalse(report["ok"])
        self.assertEqual(len(report["refused"]), 1)
        self.assertIn("changed by hand", report["refused"][0])
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "mine")
        forced = self.run_step(force=True)
        self.assertTrue(forced["ok"])
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "A2")

    def test_unknown_file_in_the_way_is_refused(self):
        self.dest().mkdir(parents=True)
        (self.dest("a.gd")).write_text("someone else's", encoding="utf-8")
        report = self.run_step()
        self.assertFalse(report["ok"])
        self.assertIn("did not place", report["refused"][0])
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "someone else's")

    def test_dropped_file_is_removed_unless_hand_edited(self):
        self.run_step()
        (self.source / "sub/b.tscn").unlink()
        report = self.run_step()
        self.assertEqual(report["removed"], ["sub/b.tscn"])
        self.assertFalse(self.dest("sub/b.tscn").exists())
        # and the hand-edited variant of the same story
        (self.source / "a.gd").write_text("A", encoding="utf-8")
        self.run_step()
        (self.dest("a.gd")).write_text("mine", encoding="utf-8")
        (self.source / "a.gd").unlink()
        report = self.run_step()
        self.assertFalse(report["ok"])
        self.assertIn("no longer part of the testbed", report["refused"][0])
        self.assertTrue(self.dest("a.gd").exists())

    def test_a_source_project_file_is_never_placed(self):
        # Issue #1995: the step places its folder inside a host
        # project, where any project.godot under the host's root is
        # a nested project — Godot's import scan ignores the folder
        # holding it, so the folder's classes never register. A
        # source's project file (the testbed's is the repo-side
        # warnscan scan project) never travels, at any depth.
        (self.source / "project.godot").write_text("config_version=5\n", encoding="utf-8")
        (self.source / "sub/project.godot").write_text("config_version=5\n", encoding="utf-8")
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertEqual(sorted(report["placed"]), ["a.gd", "sub/b.tscn"])
        self.assertFalse(self.dest("project.godot").exists())
        self.assertFalse(self.dest("sub/project.godot").exists())
        import json
        manifest = json.loads((self.dest(dv.MANIFEST_NAME)).read_text(encoding="utf-8"))
        self.assertNotIn("project.godot", manifest["files"])
        self.assertNotIn("sub/project.godot", manifest["files"])

    def test_a_previously_placed_project_file_is_removed_on_refresh(self):
        # The migration the fix owes every project an older run of
        # the step already delivered into (issue #1995): the nested
        # project file the old step placed is recorded in its
        # manifest, so refresh removes it like any file the testbed
        # no longer ships — unless a hand changed it, which the
        # usual refusal protects.
        import hashlib
        import json
        self.run_step()
        placed = self.dest("project.godot")
        placed.write_text("config_version=5\n", encoding="utf-8")
        manifest_path = self.dest(dv.MANIFEST_NAME)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"]["project.godot"] = hashlib.sha256(
            placed.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertEqual(report["removed"], ["project.godot"])
        self.assertFalse(placed.exists())
        # the hand-edited variant of the same story
        placed.write_text("config_version=5\n", encoding="utf-8")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"]["project.godot"] = hashlib.sha256(
            placed.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                                 encoding="utf-8")
        placed.write_text("mine\n", encoding="utf-8")
        report = self.run_step()
        self.assertFalse(report["ok"])
        self.assertIn("no longer part of the testbed", report["refused"][0])
        self.assertTrue(placed.exists())

    def test_extra_files_are_kept_and_companions_ignored(self):
        self.run_step()
        (self.dest("my-notes.txt")).write_text("hello", encoding="utf-8")
        (self.dest("a.gd.uid")).write_text("uid://whatever", encoding="utf-8")
        (self.dest("sub/b.tscn.import")).write_text("import", encoding="utf-8")
        report = self.run_step()
        self.assertEqual(report["kept"], ["my-notes.txt"])
        self.assertTrue((self.dest("my-notes.txt")).exists())

    def test_missing_project_file_warns_but_places(self):
        (self.into / "project.godot").unlink()
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertTrue(any("project.godot" in n for n in report["notes"]))

    def test_missing_folder_is_a_plain_refusal(self):
        with self.assertRaises(ValueError):
            dv.deliver(self.root / "nope", source=self.source)

    def test_link_mode_links_and_stays_current(self):
        if os.name == "nt":
            self.skipTest("symlink creation needs privileges on Windows")
        report = self.run_step(link=True)
        self.assertTrue(report["ok"])
        self.assertTrue((self.dest("a.gd")).is_symlink())
        again = self.run_step(link=True)
        self.assertEqual(sorted(again["current"]), ["a.gd", "sub/b.tscn"])

    def test_link_then_copy_replaces_the_links_with_copies(self):
        # Issue #1388: a copy run after a link run read the links'
        # targets, called every file current, and recorded mode
        # "copy" in the manifest while the disk kept the links.
        if os.name == "nt":
            self.skipTest("symlink creation needs privileges on Windows")
        self.run_step(link=True)
        self.assertTrue((self.dest("a.gd")).is_symlink())
        report = self.run_step()
        self.assertTrue(report["ok"])
        self.assertEqual(report["current"], [])
        self.assertEqual(sorted(report["updated"]), ["a.gd", "sub/b.tscn"])
        self.assertFalse((self.dest("a.gd")).is_symlink())
        self.assertFalse((self.dest("sub/b.tscn")).is_symlink())
        self.assertEqual((self.dest("a.gd")).read_text(encoding="utf-8"), "A")
        import json
        manifest = json.loads((self.dest(dv.MANIFEST_NAME)).read_text(encoding="utf-8"))
        self.assertEqual(manifest["mode"], "copy")
        settled = self.run_step()
        self.assertEqual(sorted(settled["current"]), ["a.gd", "sub/b.tscn"])

    def test_copy_then_link_replaces_the_copies_with_links(self):
        if os.name == "nt":
            self.skipTest("symlink creation needs privileges on Windows")
        self.run_step()
        self.assertFalse((self.dest("a.gd")).is_symlink())
        report = self.run_step(link=True)
        self.assertTrue(report["ok"])
        self.assertEqual(report["current"], [])
        self.assertEqual(sorted(report["updated"]), ["a.gd", "sub/b.tscn"])
        self.assertTrue((self.dest("a.gd")).is_symlink())
        self.assertTrue((self.dest("sub/b.tscn")).is_symlink())
        settled = self.run_step(link=True)
        self.assertEqual(sorted(settled["current"]), ["a.gd", "sub/b.tscn"])


class ShippedTestbedTests(unittest.TestCase):
    """The testbed DepthDriver ships: the portable core the setup
    step delivers, with its sample and self-check."""

    def test_core_files_ship(self):
        for rel in ("README.md", "dd_export_loader.gd", "dd_paperdoll.gd",
                    "dd_subject_stage.gd", "dd_testbed.gd", "dd_self_check.gd",
                    "dd_preview_stage.gd", "preview_stage.tscn",
                    "subject_stage.tscn", "testbed.tscn", "self_check.tscn",
                    "sample/record.json", "sample/export/index.json",
                    "sample/export/data.json",
                    "sample/export/character/sample-hero.json",
                    "sample/export/enemy/sample-slime.json"):
            self.assertTrue((dv.SOURCE / rel).is_file(), rel)

    def test_every_shipped_json_record_reader_guards_on_existence(self):
        # Issue #1391: the "read a JSON dictionary, {} if unusable"
        # reader is hand-copied across the delivered scripts, and the
        # self-check's copy had drifted — no file-exists guard, so a
        # missing record file met engine error noise instead of the
        # quiet {}. Every shipped copy carries the guard before the
        # read; a future copy that drops it fails here.
        godot = Path(dv.SOURCE).parent
        readers = [dv.SOURCE / "dd_export_loader.gd", dv.SOURCE / "dd_testbed.gd",
                   dv.SOURCE / "dd_self_check.gd", godot / "trial" / "dd_trial.gd",
                   godot / "trial" / "dd_trial_check.gd"]
        for path in readers:
            text = path.read_text(encoding="utf-8")
            self.assertIn("FileAccess.get_file_as_string", text, path.name)
            self.assertLess(text.index("FileAccess.file_exists"),
                            text.index("FileAccess.get_file_as_string"), path.name)

    def test_no_picture_files_ship_in_the_testbed(self):
        # The repo's picture rule: the sample art is drawn by the
        # setup step (sample_art.py), never stored as picture files.
        pictures = [p for p in dv.SOURCE.rglob("*")
                    if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
        self.assertEqual(pictures, [])

    def test_sample_export_is_contract_shaped(self):
        import json
        index = json.loads((dv.SOURCE / "sample/export/index.json").read_text(encoding="utf-8"))
        self.assertEqual(index["schema"], "dd.export.index/1")
        data = json.loads((dv.SOURCE / "sample/export/data.json").read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], "dd.data-export/1")
        self.assertEqual({r["id"] for r in index["subjects"]},
                         {r["id"] for r in data["subjects"]})
        hero = json.loads((dv.SOURCE / "sample/export/character/sample-hero.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual(hero["schema"], "dd.export/1")
        self.assertEqual([r["slot"] for r in hero["paperdoll"]], ["cape", "hair", "hat"])
        self.assertEqual([r["layer"] for r in hero["paperdoll"]], [-1, 2, 3])

    def test_sample_export_matches_the_current_schema(self):
        """The shipped sample is dated, and a version string alone
        does not keep it on the export schema (issue #973). Every
        document under sample/export has to validate against the
        schema it names, so a schema change the sample missed fails
        here."""
        import json

        from depthdriver.config.schema import validate

        root = dv.SOURCE / "sample" / "export"
        kind = {
            "dd.export.index/1": "export-index",
            "dd.export/1": "export",
            "dd.data-export/1": "data-export",
        }
        files = sorted(p for p in root.rglob("*.json"))
        self.assertGreaterEqual(len(files), 8)
        for path in files:
            doc = json.loads(path.read_text(encoding="utf-8"))
            problems = validate(doc, kind[doc["schema"]], path.name)
            rel = path.relative_to(root).as_posix()
            self.assertEqual(problems, [], f"{rel}: {problems}")

    def test_delivery_of_the_real_testbed(self):
        with TemporaryDirectory() as tmp:
            into = Path(tmp)
            (into / "project.godot").write_text("config_version=5\n", encoding="utf-8")
            report = dv.deliver(into)
            self.assertTrue(report["ok"], report["refused"])
            self.assertTrue((into / "dd_testbed/dd_self_check.gd").is_file())
            # Issue #1995: the testbed's own scan project stays in
            # this repo — a placed copy would read as a nested
            # project and Godot would ignore the whole folder.
            self.assertFalse((into / "dd_testbed/project.godot").exists())
            art = into / "dd_testbed/sample/art/character/sample-hero/front.png"
            self.assertTrue(art.is_file())
            self.assertEqual(art.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
            again = dv.deliver(into)
            self.assertEqual(again["placed"], [])
            self.assertEqual(again["updated"], [])


if __name__ == "__main__":
    unittest.main()
