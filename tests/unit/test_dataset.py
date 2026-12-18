import io
import json
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_ref, set_field
from depthdriver.data.dataset import KOHYA_CONFIG, MATTE, kohya_repeats, write_dataset
from tests.helpers import GameCase, cleanup


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class DatasetExport(GameCase):
    """The LoRA dataset holds a game's approved pictures only: seed a subject
    with a picture in every review state and check the dataset takes exactly
    the approved ones, with captions from the record and a manifest that
    names what was left out and why."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper of the gate.")
        set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        self._seed_hero()

    # ---- seeding ---------------------------------------------------------------

    def _png(self, rel: str, size: tuple[int, int], colour=(220, 60, 60, 255)) -> str:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.paste(colour, (size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4))
        im.save(path)
        return rel

    def _seed_hero(self):
        gen = "depthdriver/wip/gen"
        kept = "depthdriver/subjects/hero/hero/hero-front.png"
        self._png(f"{gen}/hero-front.png", (200, 120))
        self._png(kept, (690, 690))  # the kept copy is bigger: its size proves it was the source
        self._png(f"{gen}/hero-side.png", (300, 300))
        self._png(f"{gen}/hero-bad.png", (100, 100))
        self._png(f"{gen}/hero-waiting.png", (100, 100))
        self._png(f"{gen}/hero-hidden.png", (100, 100))
        self._png(f"{gen}/hero-extra.png", (100, 80))
        self._png(f"{gen}/hero-walk.png", (200, 50))
        (self.root / f"{gen}/hero.glb").write_bytes(b"glTF")
        doc = self.store.load("hero")
        ui = doc.setdefault("studio", {})
        ui["stills"] = [
            {"path": f"{gen}/hero-front.png", "cmd": "generate"},
            {"path": f"{gen}/hero-side.png", "cmd": "generate"},
            {"path": f"{gen}/hero-bad.png", "cmd": "generate"},
            {"path": f"{gen}/hero-waiting.png", "cmd": "generate"},
            {"path": f"{gen}/hero-hidden.png", "cmd": "generate"},
            {"path": f"{gen}/hero-gone.png", "cmd": "generate"},
            {"path": f"{gen}/hero.glb", "cmd": "mesh"},
            {"path": f"{gen}/hero-walk.png", "cmd": "animate", "clip": "walk"},
        ]
        ui["approvals"] = {
            f"{gen}/hero-front.png": {"state": "approved", "view": "front", "kept": kept},
            f"{gen}/hero-side.png": {"state": "approved"},
            f"{gen}/hero-bad.png": {"state": "rejected"},
            f"{gen}/hero-hidden.png": {"state": "hidden"},
            f"{gen}/hero-gone.png": {"state": "approved", "kept": "depthdriver/subjects/hero/hero/gone.png"},
            f"{gen}/hero.glb": {"state": "approved"},
            f"{gen}/hero-walk.png": {"state": "approved"},
            # Approved in the studio but never registered as a still row.
            f"{gen}/hero-extra.png": {"state": "approved"},
        }
        self.store.save(doc, propagate=False)

    # ---- the export --------------------------------------------------------------

    def test_dataset_holds_exactly_the_approved_pictures(self):
        folder, doc = write_dataset(self.store)
        self.assertEqual(folder, self.root / "depthdriver" / "datasets" / "minigame_style")
        self.assertEqual([e["file"] for e in doc["entries"]],
                         ["hero-hero-extra.png", "hero-hero-front.png", "hero-hero-side.png"])
        reasons = {Path(e["path"]).name: e["reason"] for e in doc["excluded"]}
        self.assertEqual(reasons, {
            "hero-bad.png": "rejected in review",
            "hero-waiting.png": "not approved yet",
            "hero-hidden.png": "hidden in the studio",
            "hero-gone.png": "approved, but the picture file is missing",
            "hero.glb": "a 3D model, not a picture",
            "hero-walk.png": "an animation clip, not a single picture",
        })
        self.assertEqual(doc["quiet"], ["gold"])
        for e in doc["entries"]:
            for key in ("file", "caption_file", "mask"):
                self.assertTrue((folder / e[key]).is_file(), e)

    def test_captions_come_from_the_record(self):
        folder, doc = write_dataset(self.store)
        by_file = {e["file"]: e for e in doc["entries"]}
        front = by_file["hero-hero-front.png"]
        self.assertEqual(front["caption"],
                         "minigame_style, Hero, front view, brave, keeper, "
                         "A brave keeper of the gate.")
        self.assertEqual((folder / front["caption_file"]).read_text(encoding="utf-8"),
                         front["caption"] + "\n")
        side = by_file["hero-hero-side.png"]
        self.assertIn("side view", side["caption"])  # inferred from the file name

    def test_rendering_uses_the_kept_copy_at_native_buckets(self):
        folder, doc = write_dataset(self.store)
        by_file = {e["file"]: e for e in doc["entries"]}
        front = by_file["hero-hero-front.png"]
        self.assertEqual(front["bucket"], 768)  # the kept copy is 690px; the scratch one was 200px
        with Image.open(folder / front["file"]) as im:
            self.assertEqual(im.size, (768, 768))
            self.assertEqual(im.mode, "RGB")
            # The frame stands on the dataset matte. Asserted against
            # the MATTE constant, not its current values (issue #859,
            # design-lock item 5): the behaviour is that the fill IS
            # the matte colour; retuning the colour is a palette
            # change, not a behaviour break.
            self.assertEqual(im.getpixel((0, 0)), MATTE)  # the matte
        side = by_file["hero-hero-side.png"]
        self.assertEqual(side["bucket"], 384)  # 300px native fits the 384 bucket, never upscaled
        with Image.open(folder / side["mask"]) as mask:
            self.assertEqual(mask.size, (384, 384))
            self.assertEqual(mask.mode, "L")
            self.assertEqual(mask.getpixel((192, 192)), 255)  # the subject's middle is opaque
            self.assertEqual(mask.getpixel((0, 0)), 0)

    def test_manifest_md_names_what_was_left_out(self):
        folder, _doc = write_dataset(self.store)
        text = (folder / "manifest.md").read_text(encoding="utf-8")
        self.assertIn("## What went in (3 picture(s))", text)
        self.assertIn("hero-bad.png — rejected in review", text)
        self.assertIn("Trigger word: `minigame_style`", text)

    def test_rerun_replaces_its_own_files_and_is_deterministic(self):
        folder, _ = write_dataset(self.store)
        first = (folder / "manifest.json").read_bytes()
        stray = folder / "keep-me.txt"
        stray.write_text("not DepthDriver's", encoding="utf-8")
        write_dataset(self.store)
        self.assertEqual((folder / "manifest.json").read_bytes(), first)
        self.assertTrue(stray.is_file())

    def test_rerun_still_cleans_its_own_stale_files(self):
        # The cleanup's legitimate shapes: a bare file and a mask under
        # masks/ — both are still replaced on a rerun.
        folder, _ = write_dataset(self.store)
        stale_pic = folder / "stale-old.png"
        stale_pic.write_bytes(b"old")
        stale_mask = folder / "masks" / "stale-old.png"
        stale_mask.write_bytes(b"old")
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        manifest["entries"].append({"file": "stale-old.png", "caption_file": "stale-old.txt",
                                    "mask": "masks/stale-old.png"})
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        write_dataset(self.store)
        self.assertFalse(stale_pic.exists())
        self.assertFalse(stale_mask.exists())

    def test_rerun_refuses_a_manifest_naming_a_file_outside_the_folder(self):
        # Issue #1353: the stale-file cleanup unlinked whatever the
        # previous manifest named — folder / "../../x" escapes the
        # folder, so a manifest DepthDriver did not write could delete
        # files anywhere. It refuses in plain words now, and the named
        # file is untouched.
        folder, _ = write_dataset(self.store)
        victim = folder.parent / "victim.txt"
        victim.write_text("not the dataset's", encoding="utf-8")
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        manifest["entries"] = [{"file": "../victim.txt"}]
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "refusing to delete outside"):
            write_dataset(self.store)
        self.assertTrue(victim.is_file())

    def test_rerun_refuses_a_manifest_with_a_malformed_entry(self):
        # Issue #1353: a non-object entry crashed with AttributeError,
        # which the CLI let traceback; it refuses in plain words now.
        folder, _ = write_dataset(self.store)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        manifest["entries"] = ["not-an-object"]
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not an object"):
            write_dataset(self.store)

    def test_kohya_config_on_the_pictures_source(self):
        folder, doc = write_dataset(self.store, kohya=True)
        self.assertEqual(doc["kohya"], {"file": KOHYA_CONFIG, "repeats": 100,
                                        "instances": 300, "resolution": 1024,
                                        "trigger": "minigame_style"})
        cfg = tomllib.loads((folder / KOHYA_CONFIG).read_text(encoding="utf-8"))
        self.assertEqual(cfg["datasets"][0]["subsets"][0]["class_tokens"], "minigame_style")

    def test_no_trigger_and_resolution_cap(self):
        folder, doc = write_dataset(self.store, resolution=512, no_trigger=True)
        self.assertIsNone(doc["trigger"])
        self.assertTrue(all(not e["caption"].startswith("minigame_style") for e in doc["entries"]))
        self.assertTrue(all(e["bucket"] <= 512 for e in doc["entries"]))

    def test_export_folder_is_refused(self):
        with self.assertRaisesRegex(ValueError, "export folder"):
            write_dataset(self.store, self.game.export_dir)

    def test_cli(self):
        code, out = run("data", "export-dataset", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("3 approved picture(s), 6 left out", out)
        folder = self.root / "depthdriver" / "datasets" / "minigame_style"
        self.assertTrue((folder / "manifest.json").is_file())
        doc = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["schema"], "dd.dataset/1")


class RefsDatasetExport(GameCase):
    """The ref-pool source (issue #1013): a dataset built from subjects'
    pools holds every current picture, placed or loose, with its pool
    provenance in the manifest; superseded pictures, videos and missing
    files are left out with their reasons. A subject scope builds one
    subject's dataset, with a trigger made from the subject's own name."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        set_field(self.store, "hero", "hero", "lore.description", "A brave keeper of the gate.")
        set_field(self.store, "hero", "hero", "tags", "brave, keeper")
        self.outside = self.root.parent / "outside-refs"
        self.outside.mkdir(exist_ok=True)
        self._seed_pools()

    # ---- seeding ---------------------------------------------------------------

    def _png(self, name: str, size: tuple[int, int] = (200, 150)) -> Path:
        path = self.outside / name
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.paste((220, 60, 60, 255), (size[0] // 4, size[1] // 4,
                                      size[0] * 3 // 4, size[1] * 3 // 4))
        im.save(path)
        return path

    def _seed_pools(self):
        add_ref(self.store, "hero", "hero", self._png("front-a.png"),
                family="identity", slot="front", source_kind="provided")
        # A newer front takes the slot: front-a stays in the pool, superseded.
        add_ref(self.store, "hero", "hero", self._png("front-b.png"),
                family="identity", slot="front", source_kind="provided")
        add_ref(self.store, "hero", "hero", self._png("side.png"),
                family="identity", slot="side", source_kind="generated")
        add_ref(self.store, "hero", "hero", self._png("loose.png"), source_kind="kept")
        clip = self.outside / "idle.mp4"
        clip.write_bytes(b"not really a video, but the suffix is the filing")
        add_ref(self.store, "hero", "hero", clip, source_kind="provided")
        add_ref(self.store, "hero", "hero", self._png("gone.png"), source_kind="external")
        add_ref(self.store, "coin", "gold", self._png("coin-loose.png"), source_kind="provided")
        # The gone ref's file is deleted after filing: the pool names a
        # picture that is not there.
        doc = self.store.load("hero")
        gone = next(e for e in doc["refs"]["pool"] if e["path"].endswith("gone.png"))
        (self.root / "depthdriver" / gone["path"]).unlink()

    # ---- the refs source ---------------------------------------------------------

    def test_refs_dataset_holds_the_current_pictures_with_provenance(self):
        folder, doc = write_dataset(self.store, source="refs")
        self.assertEqual(doc["source"], "refs")
        self.assertEqual([e["file"] for e in doc["entries"]],
                         ["gold-coin-loose.png", "hero-front-b.png",
                          "hero-side.png", "hero-loose.png"])
        reasons = {Path(e["path"]).name: e["reason"] for e in doc["excluded"]}
        self.assertEqual(reasons, {
            "front-a.png": "superseded — the design has moved past it",
            "idle.mp4": "a video, not a single picture",
            "gone.png": "in the pool, but the picture file is missing",
        })
        self.assertEqual(doc["quiet"], [])
        by_file = {e["file"]: e for e in doc["entries"]}
        front = by_file["hero-front-b.png"]
        self.assertEqual((front["family"], front["slot"], front["ref_source"]),
                         ("identity", "front", "provided"))
        self.assertEqual(by_file["hero-side.png"]["ref_source"], "generated")
        loose = by_file["hero-loose.png"]
        self.assertNotIn("family", loose)
        self.assertNotIn("slot", loose)
        self.assertEqual(loose["ref_source"], "kept")
        for e in doc["entries"]:
            for key in ("file", "caption_file", "mask"):
                self.assertTrue((folder / e[key]).is_file(), e)
        on_disk = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["source"], "refs")

    def test_ref_captions_take_their_view_from_the_placement(self):
        _folder, doc = write_dataset(self.store, source="refs")
        by_file = {e["file"]: e for e in doc["entries"]}
        self.assertEqual(by_file["hero-front-b.png"]["caption"],
                         "minigame_style, Hero, front view, brave, keeper, "
                         "A brave keeper of the gate.")
        self.assertIn("side view", by_file["hero-side.png"]["caption"])
        self.assertEqual(by_file["hero-loose.png"]["caption"],
                         "minigame_style, Hero, brave, keeper, "
                         "A brave keeper of the gate.")
        text = (self.root / "depthdriver" / "datasets" / "minigame_style"
                / "manifest.md").read_text(encoding="utf-8")
        self.assertIn("subjects' ref pools", text)
        self.assertIn("(identity/front)", text)
        self.assertIn("front-a.png — superseded — the design has moved past it", text)

    # ---- the subject scope ---------------------------------------------------------

    def test_subject_scope_builds_one_subject_with_its_own_trigger(self):
        folder, doc = write_dataset(self.store, source="refs", subject=("hero", "hero"))
        self.assertEqual(doc["trigger"], "hero")
        self.assertEqual(folder, self.root / "depthdriver" / "datasets" / "hero")
        self.assertEqual([e["file"] for e in doc["entries"]],
                         ["hero-front-b.png", "hero-side.png", "hero-loose.png"])
        self.assertTrue(all(e["subject"] == "hero" for e in doc["entries"]))
        self.assertTrue(all(e["subject"] == "hero" for e in doc["excluded"]))
        self.assertEqual(doc["quiet"], [])
        self.assertTrue(doc["entries"][0]["caption"].startswith("hero, Hero, "))

    def test_subject_scope_applies_to_the_pictures_source_too(self):
        gen = "depthdriver/wip/gen"
        path = self.root / gen / "hero-front.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (120, 120), (10, 20, 30, 255)).save(path)
        doc = self.store.load("hero")
        ui = doc.setdefault("studio", {})
        ui["stills"] = [{"path": f"{gen}/hero-front.png", "cmd": "generate"}]
        ui["approvals"] = {f"{gen}/hero-front.png": {"state": "approved", "view": "front"}}
        self.store.save(doc, propagate=False)
        _folder, doc = write_dataset(self.store, subject=("hero", "hero"))
        self.assertEqual(doc["source"], "pictures")
        self.assertEqual(doc["trigger"], "hero")
        self.assertEqual([e["file"] for e in doc["entries"]], ["hero-hero-front.png"])
        self.assertEqual(doc["quiet"], [])

    def test_subject_scope_refusals_are_plain(self):
        with self.assertRaisesRegex(ValueError, "no subject nobody"):
            write_dataset(self.store, source="refs", subject=("hero", "nobody"))
        with self.assertRaisesRegex(ValueError, "gold is a coin, not a hero"):
            write_dataset(self.store, source="refs", subject=("hero", "gold"))
        with self.assertRaisesRegex(ValueError, "the dataset's source is one of"):
            write_dataset(self.store, source="bogus")

    def test_cli_refs_scope(self):
        code, out = run("data", "export-dataset", "--source", "refs",
                        "--subject", "hero/hero", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("3 ref picture(s), 3 left out", out)
        folder = self.root / "depthdriver" / "datasets" / "hero"
        doc = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["source"], "refs")
        self.assertEqual(doc["trigger"], "hero")

    def test_cli_refusals_are_plain(self):
        code, out = run("data", "export-dataset", "--source", "refs",
                        "--subject", "hero/nobody", "--game", str(self.root))
        self.assertEqual(code, 1, out)
        self.assertIn("no subject nobody", out)
        code, out = run("data", "export-dataset", "--subject", "hero",
                        "--game", str(self.root))
        self.assertEqual(code, 1, out)
        self.assertIn("say which subject, as type/id", out)


class KohyaDatasetConfig(GameCase):
    """The kohya emission (issue #1013, piece A): a dataset built with
    kohya=True also carries the sd-scripts dataset config for its
    folder — the config parses, names the folder it stands in, and its
    trigger, repeats and resolution match the manifest's own record;
    the repeats default lands the set in the denominated instance
    band. The seeding mirrors the refs class: hero's pool holds three
    current pictures, coin's one, and gem has no pool at all."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.store.create("coin", "Gold", "gold")
        self.store.create("coin", "Gem", "gem")
        self.outside = self.root.parent / "outside-refs"
        self.outside.mkdir(exist_ok=True)
        self._seed_pools()

    def _png(self, name: str, size: tuple[int, int] = (200, 150)) -> Path:
        path = self.outside / name
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.paste((220, 60, 60, 255), (size[0] // 4, size[1] // 4,
                                      size[0] * 3 // 4, size[1] * 3 // 4))
        im.save(path)
        return path

    def _seed_pools(self):
        add_ref(self.store, "hero", "hero", self._png("front.png"),
                family="identity", slot="front", source_kind="provided")
        add_ref(self.store, "hero", "hero", self._png("side.png"),
                family="identity", slot="side", source_kind="generated")
        add_ref(self.store, "hero", "hero", self._png("loose.png"), source_kind="kept")
        add_ref(self.store, "coin", "gold", self._png("coin-loose.png"),
                source_kind="provided")

    def _config(self, folder: Path) -> dict:
        return tomllib.loads((folder / KOHYA_CONFIG).read_text(encoding="utf-8"))

    # ---- the config itself ------------------------------------------------------

    def test_config_describes_the_set(self):
        folder, doc = write_dataset(self.store, source="refs",
                                    subject=("hero", "hero"), kohya=True)
        self.assertEqual(doc["kohya"], {"file": KOHYA_CONFIG, "repeats": 100,
                                        "instances": 300, "resolution": 1024,
                                        "trigger": "hero"})
        cfg = self._config(folder)
        self.assertEqual(cfg["general"], {"caption_extension": ".txt",
                                          "shuffle_caption": True, "keep_tokens": 1})
        (ds,) = cfg["datasets"]
        self.assertEqual(ds["resolution"], 1024)
        self.assertEqual(ds["batch_size"], 1)
        self.assertEqual(ds["enable_bucket"], True)
        self.assertEqual(ds["min_bucket_reso"], 256)
        self.assertEqual(ds["max_bucket_reso"], 1024)
        self.assertEqual(ds["bucket_reso_steps"], 64)
        self.assertEqual(ds["bucket_no_upscale"], True)
        (subset,) = ds["subsets"]
        self.assertEqual(subset["image_dir"], str(folder))
        self.assertEqual(subset["class_tokens"], "hero")
        self.assertEqual(subset["num_repeats"], 100)
        # Every picture the manifest names stands inside the subset's folder.
        for e in doc["entries"]:
            self.assertTrue((Path(subset["image_dir"]) / e["file"]).is_file(), e)
            self.assertTrue((Path(subset["image_dir"]) / e["caption_file"]).is_file(), e)
        text = (folder / "manifest.md").read_text(encoding="utf-8")
        self.assertIn("Trainer config: `dataset_config.toml`", text)
        self.assertIn("100 repeat(s) over these pictures, 300 training instances", text)

    def test_config_for_a_whole_game_build(self):
        folder, doc = write_dataset(self.store, source="refs", kohya=True)
        self.assertEqual(len(doc["entries"]), 4)
        cfg = self._config(folder)
        (subset,) = cfg["datasets"][0]["subsets"]
        self.assertEqual(subset["class_tokens"], "minigame_style")
        self.assertEqual(subset["num_repeats"], kohya_repeats(4))

    def test_repeats_band_arithmetic(self):
        # The denominated example: 47 pictures take 6 repeats, 282 instances.
        self.assertEqual(kohya_repeats(47), 6)
        self.assertEqual(kohya_repeats(47) * 47, 282)
        self.assertEqual(kohya_repeats(1), 300)
        self.assertEqual(kohya_repeats(1000), 1)
        self.assertEqual(kohya_repeats(47, 2), 2)
        for n in (2, 3, 7, 40, 90, 150, 260):
            self.assertTrue(200 <= kohya_repeats(n) * n <= 400, n)
        with self.assertRaisesRegex(ValueError, "one or more"):
            kohya_repeats(47, 0)
        with self.assertRaisesRegex(ValueError, "at least one picture"):
            kohya_repeats(0)

    def test_repeats_override_is_recorded(self):
        folder, doc = write_dataset(self.store, source="refs",
                                    subject=("hero", "hero"), kohya=True, repeats=2)
        self.assertEqual(doc["kohya"]["repeats"], 2)
        self.assertEqual(doc["kohya"]["instances"], 6)
        self.assertEqual(self._config(folder)["datasets"][0]["subsets"][0]["num_repeats"], 2)

    def test_no_trigger_omits_the_trigger_fields(self):
        folder, doc = write_dataset(self.store, source="refs", kohya=True, no_trigger=True)
        self.assertIsNone(doc["kohya"]["trigger"])
        cfg = self._config(folder)
        self.assertNotIn("keep_tokens", cfg["general"])
        self.assertNotIn("class_tokens", cfg["datasets"][0]["subsets"][0])

    def test_resolution_flows_to_the_config(self):
        folder, doc = write_dataset(self.store, source="refs", kohya=True, resolution=512)
        self.assertEqual(doc["kohya"]["resolution"], 512)
        ds = self._config(folder)["datasets"][0]
        self.assertEqual((ds["resolution"], ds["max_bucket_reso"]), (512, 512))
        self.assertEqual(ds["min_bucket_reso"], 256)

    # ---- refusals -----------------------------------------------------------------

    def test_empty_dataset_refuses_a_kohya_config(self):
        with self.assertRaisesRegex(ValueError, "nothing for a trainer to read"):
            write_dataset(self.store, source="refs", subject=("coin", "gem"), kohya=True)

    def test_repeats_without_kohya_refuses(self):
        with self.assertRaisesRegex(ValueError, "ask for the kohya config too"):
            write_dataset(self.store, source="refs", repeats=2)

    # ---- re-runs --------------------------------------------------------------------

    def test_rerun_without_kohya_removes_the_stale_config(self):
        folder, _ = write_dataset(self.store, source="refs", kohya=True)
        self.assertTrue((folder / KOHYA_CONFIG).is_file())
        _folder, doc = write_dataset(self.store, source="refs")
        self.assertNotIn("kohya", doc)
        self.assertFalse((folder / KOHYA_CONFIG).exists())

    def test_rerun_with_kohya_replaces_the_config(self):
        folder, _ = write_dataset(self.store, source="refs", kohya=True, repeats=2)
        write_dataset(self.store, source="refs", kohya=True, repeats=3)
        self.assertEqual(self._config(folder)["datasets"][0]["subsets"][0]["num_repeats"], 3)

    # ---- the command ------------------------------------------------------------------

    def test_cli_kohya(self):
        code, out = run("data", "export-dataset", "--source", "refs",
                        "--subject", "hero/hero", "--kohya", "--game", str(self.root))
        self.assertEqual(code, 0, out)
        self.assertIn("kohya dataset config: 100 repeat(s), 300 training instance(s)", out)
        folder = self.root / "depthdriver" / "datasets" / "hero"
        self.assertTrue((folder / KOHYA_CONFIG).is_file())
        doc = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["kohya"]["repeats"], 100)


if __name__ == "__main__":
    unittest.main()
