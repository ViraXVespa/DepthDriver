import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import set_field
from depthdriver.data.dataset import MATTE, write_dataset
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


if __name__ == "__main__":
    unittest.main()
