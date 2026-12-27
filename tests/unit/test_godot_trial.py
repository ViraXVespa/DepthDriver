"""dd godot trial: the self-contained trial folder — a real trial
game, its export and its art, built inside a Godot project that has
no DepthDriver of its own; refresh without rebuild; refusal of
hand-edited placed files."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.grammar import now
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
        # trial.json names the cast the trial was built with, so the
        # headless check has an expected cast to compare against
        self.assertEqual(doc["subjects"], [c["id"] for c in tr.CAST])
        # the finished build leaves its completion record in the game
        marker = json.loads(self.dest("game/.dd-trial-game.json").read_text())
        self.assertEqual(marker["schema"], "dd.trial-game/1")
        self.assertEqual(sorted(marker["subjects"]),
                         ["trial-cape", "trial-hero", "trial-red-hair", "trial-slime"])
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
                entries = list(doc["pictures"].values())
                self.assertEqual(len(entries), 1)
                row = entries[0]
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

    def test_failed_first_build_is_rebuilt_on_the_next_run(self):
        # A build that dies mid-cast leaves the config behind (it is
        # copied before any subject exists) but no completion record.
        real_create = Store.create

        def flaky_create(self, type_name, name, subject_id=None, template=None):
            if subject_id == "trial-cape":
                raise RuntimeError("the store died mid-cast")
            return real_create(self, type_name, name, subject_id, template)

        with mock.patch.object(Store, "create", flaky_create):
            with self.assertRaises(RuntimeError):
                self.build()
        self.assertTrue(self.dest("game/depthdriver.toml").is_file())
        self.assertFalse(self.dest("game/.dd-trial-game.json").exists())
        # The next run names the unfinished game and builds it whole,
        # instead of refreshing the two-subject remnant forever.
        report = self.build()
        self.assertTrue(report["ok"], report["refused"])
        self.assertTrue(report["game_built"])
        self.assertEqual(sorted(report["subjects"]),
                         ["trial-cape", "trial-hero", "trial-red-hair", "trial-slime"])
        self.assertTrue(any("never finished building" in n for n in report["notes"]),
                        report["notes"])
        game = load_game(self.dest("game"))
        self.assertEqual(game.problems, [])

    def test_config_only_tombstone_is_rebuilt(self):
        # The other way a build dies: after the template copy, before
        # the game is even loaded. Config present, no subjects at all.
        tr._init_game(self.dest("game"))
        report = self.build()
        self.assertTrue(report["ok"], report["refused"])
        self.assertTrue(report["game_built"])
        self.assertEqual(sorted(report["subjects"]),
                         ["trial-cape", "trial-hero", "trial-red-hair", "trial-slime"])
        self.assertTrue(any("never finished building" in n for n in report["notes"]),
                        report["notes"])

    def test_finished_game_without_a_record_is_adopted_not_rebuilt(self):
        # A game finished by an older DepthDriver has no completion
        # record. Its cast is whole, so it is adopted as built — the
        # owner's edits survive and only the record is written.
        self.build()
        self.dest("game/.dd-trial-game.json").unlink()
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
        self.assertTrue(self.dest("game/.dd-trial-game.json").is_file())
        game = load_game(self.dest("game"))
        store = Store(game, Layout.real(game))
        try:
            self.assertEqual(store.load("trial-slime")["name"], "Renamed Slime")
        finally:
            store.close()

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

    def test_a_missing_kit_is_named_as_the_trial_kit(self):
        # Issue #1835: the shared delivery step's missing-folder message
        # named the testbed whatever was being delivered, so a wheel
        # without the trial kit blamed the wrong folder.
        with mock.patch.object(tr, "TRIAL_SOURCE", self.root / "no-kit"):
            with self.assertRaises(ValueError) as caught:
                self.build()
        self.assertIn("the trial kit is missing", str(caught.exception))
        self.assertNotIn("the testbed is missing", str(caught.exception))

    def test_the_check_compares_the_export_against_the_named_cast(self):
        # Issue #1499: the headless check once asserted only that the
        # export "has subjects" — an export holding part of the cast,
        # with index and data.json in agreement, printed TRIAL OK.
        # The check now reads the expected cast from trial.json's
        # "subjects" and fails on any missing member. The check is
        # GDScript, so pin its shape at the source: the cast read and
        # the comparison are present, the hollow assertion is gone.
        source = (tr.TRIAL_SOURCE / "dd_trial_check.gd").read_text(encoding="utf-8")
        self.assertIn('trial.get("subjects", [])', source)
        self.assertIn("the trial export holds the whole cast", source)
        self.assertNotIn("the trial export has subjects", source)

    def test_no_picture_files_ship_in_the_kit(self):
        pictures = [p for p in tr.TRIAL_SOURCE.rglob("*")
                    if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
        self.assertEqual(pictures, [])


if __name__ == "__main__":
    unittest.main()
