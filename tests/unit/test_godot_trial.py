"""dd godot trial: the self-contained trial folder — a real trial
game, its export and its art, built inside a Godot project that has
no DepthDriver of its own; refresh without rebuild; refusal of
hand-edited placed files."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store, now
from depthdriver.godot import trial as tr


class TrialTests(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.proj = self.root / "proj"
        self.proj.mkdir()
        (self.proj / "project.godot").write_text("config_version=5\n", encoding="utf-8")
        (self.proj / "main.tscn").write_text("[gd_scene format=3]\n", encoding="utf-8")

    def dest(self, rel=""):
        return self.proj / "dd_trial" / rel

    def build(self, **kw):
        return tr.build_trial(self.proj, **kw)

    def test_fresh_build_places_the_whole_trial(self):
        report = self.build()
        self.assertTrue(report["ok"], report["refused"])
        self.assertTrue(report["game_built"])
        self.assertEqual(sorted(report["subjects"]),
                         ["trial-cape", "trial-hero", "trial-red-hair", "trial-slime"])
        # the kit and the testbed landed
        for rel in ("trial.tscn", "trial_check.tscn", "dd_trial.gd", "TRIAL.md",
                    "dd_testbed.gd", "self_check.tscn", ".dd-testbed.json", ".dd-trial.json"):
            self.assertTrue(self.dest(rel).is_file(), rel)
        # the trial game is a real DD game that loads clean
        game = load_game(self.dest("game"))
        self.assertEqual(game.problems, [])
        self.assertEqual(sorted(game.types), ["character", "customization", "enemy"])
        # its export names the whole cast, and the contract lifts ride along
        index = json.loads(self.dest("game/depthdriver/export/index.json").read_text())
        self.assertEqual([r["id"] for r in index["subjects"]], sorted(report["subjects"]))
        hero = json.loads(self.dest("game/depthdriver/export/character/trial-hero.json").read_text())
        self.assertEqual([r["slot"] for r in hero["paperdoll"]], ["cape", "hair"])
        slime = json.loads(self.dest("game/depthdriver/export/enemy/trial-slime.json").read_text())
        self.assertEqual(slime["stats"], {"hp": 3})
        self.assertTrue(self.dest("game/depthdriver/export/data.json").is_file())
        # the art is laid out the way the testbed reads it
        for rel in ("art/character/trial-hero/front.png",
                    "art/customization/trial-red-hair/front.png",
                    "art/customization/trial-red-hair/layer-hair.png",
                    "art/customization/trial-cape/front.png",
                    "art/customization/trial-cape/layer-cape.png",
                    "art/enemy/trial-slime/front.png"):
            self.assertTrue(self.dest(rel).is_file(), rel)
        doc = json.loads(self.dest("trial.json").read_text())
        self.assertEqual(doc["hero"], "trial-hero")
        self.assertEqual(doc["choices"], {"cape": "trial-cape", "hair": "trial-red-hair"})
        # nothing outside the trial folder was touched
        self.assertEqual(sorted(p.name for p in self.proj.iterdir()),
                         ["dd_trial", "main.tscn", "project.godot"])

    def test_trial_game_checks_clean_relations(self):
        self.build()
        text = self.dest("game/depthdriver/relations.yaml").read_text()
        self.assertNotIn("lore", text)
        self.assertIn("relations: []", text)

    def test_cast_pictures_are_approved_in_the_store(self):
        self.build()
        game = load_game(self.dest("game"))
        store = Store(game, Layout.real(game))
        try:
            for sid in ("trial-hero", "trial-red-hair", "trial-cape", "trial-slime"):
                doc = store.load(sid)
                approvals = doc["studio"]["approvals"]
                self.assertEqual(len(approvals), 1)
                row = next(iter(approvals.values()))
                self.assertEqual(row["state"], "approved")
                self.assertTrue((game.root / row["kept"]).is_file())
        finally:
            store.close()

    def test_second_run_refreshes_but_never_rebuilds_the_game(self):
        self.build()
        game = load_game(self.dest("game"))
        store = Store(game, Layout.real(game))
        try:
            doc = store.load("trial-slime")
            doc["name"] = "Renamed Slime"
            store.save(doc, propagate=False)
        finally:
            store.close()
        report = self.build()
        self.assertTrue(report["ok"], report["refused"])
        self.assertFalse(report["game_built"])
        game = load_game(self.dest("game"))
        store = Store(game, Layout.real(game))
        try:
            self.assertEqual(store.load("trial-slime")["name"], "Renamed Slime")
        finally:
            store.close()
        exported = json.loads(self.dest("game/depthdriver/export/enemy/trial-slime.json").read_text())
        self.assertEqual(exported["name"], "Renamed Slime")

    def test_refresh_picks_up_a_subject_added_later(self):
        self.build()
        game = load_game(self.dest("game"))
        store = Store(game, Layout.real(game))
        try:
            doc = store.create("enemy", "Trial Bat", "trial-bat")
            doc["sections"]["details"]["data"] = {"summary": "Added after the trial was built."}
            folder = store.lay.subjects / "enemy" / "trial-bat"
            folder.mkdir(parents=True, exist_ok=True)
            from depthdriver.godot import trial_art
            png = folder / "front.png"
            png.write_bytes(trial_art.PICTURES["trial-slime"])
            rel = png.resolve().relative_to(game.root.resolve()).as_posix()
            stamp = now()
            doc["studio"] = {"schema": "dd.studio/1",
                             "stills": [{"path": rel, "cmd": "trial", "job": "test", "at": stamp,
                                         "simulated": False, "step": "model", "kind": "still",
                                         "state": "approved", "args": {}}],
                             "approvals": {rel: {"state": "approved", "kept": rel}},
                             "history": [], "steps": {}, "overrides": {}}
            store.save(doc, propagate=False)
        finally:
            store.close()
        report = self.build()
        self.assertIn("trial-bat", report["subjects"])
        self.assertTrue(self.dest("art/enemy/trial-bat/front.png").is_file())
        index = json.loads(self.dest("game/depthdriver/export/index.json").read_text())
        self.assertIn("trial-bat", [r["id"] for r in index["subjects"]])

    def test_hand_edited_kit_file_is_refused(self):
        self.build()
        target = self.dest("dd_trial.gd")
        target.write_text("extends Node2D\n# my edit\n", encoding="utf-8")
        report = self.build()
        self.assertFalse(report["ok"])
        self.assertTrue(any("dd_trial.gd" in r for r in report["refused"]))
        self.assertIn("my edit", target.read_text())
        forced = self.build(force=True)
        self.assertTrue(forced["ok"], forced["refused"])
        self.assertNotIn("my edit", target.read_text())

    def test_missing_folder_is_a_plain_refusal(self):
        with self.assertRaises(ValueError):
            tr.build_trial(self.root / "nope")

    def test_no_picture_files_ship_in_the_kit(self):
        pictures = [p for p in tr.TRIAL_SOURCE.rglob("*")
                    if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
        self.assertEqual(pictures, [])


if __name__ == "__main__":
    unittest.main()
