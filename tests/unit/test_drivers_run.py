"""Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tests.helpers import cleanup, fresh_game

from depthdriver.cli.main import main
from depthdriver.comfy import workflows as W
from depthdriver.config.load import load_game
from depthdriver.drivers import finish
from depthdriver.drivers import run as R
from depthdriver.style.compose import compose


class Base(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)


class Compose(Base):
    def test_order_and_dedupe(self):
        c = compose(self.game, "coin", "art", fields={"look": "Gold, worn edge."}, adjust="Brighter.")
        self.assertTrue(c["prompt"].endswith("One coin, centered. Gold, worn edge. Brighter."))
        self.assertTrue(c["prompt"].startswith(self.game.style_for("coin")["prompt"]))
        self.assertIn("extra coins", c["negative"])

    def test_write_my_own_keeps_the_style_lock(self):
        c = compose(self.game, "coin", "art", prompt="A square coin.")
        self.assertIn("A square coin.", c["prompt"])
        self.assertNotIn("One coin, centered.", c["prompt"])
        self.assertIn(self.game.style_for("coin")["prompt"], c["prompt"])


class Plan(Base):
    def test_still_has_no_pictures_and_a_seed(self):
        p = R.plan(self.game, "still", type_id="coin", step="art", seed=7)
        self.assertEqual(p.workflow["id"], "qwen-int8")
        self.assertFalse(W.by_class(p.api, "LoadImage"))
        self.assertEqual(W.by_title(p.api, "DD:seed")[1]["inputs"]["seed"], 7)
        enc = W.by_title(p.api, "DD:prompt")[1]["inputs"]
        self.assertIn("One coin, centered.", enc["prompt"])
        self.assertEqual(enc["resolution"], self.game.export["source_px"])

    def test_edit_takes_pictures_in_order(self):
        p = R.plan(self.game, "edit", type_id="coin", step="art", images=[Path("a.png"), Path("b.png")], seed=1)
        self.assertEqual([n["inputs"]["image"] for _i, n in W.by_class(p.api, "LoadImage")], ["a.png", "b.png"])
        self.assertEqual([x.name for x in p.uploads], ["a.png", "b.png"])

    def test_missing_workflow_is_not_set_up_yet(self):
        with self.assertRaisesRegex(R.RunError, "not set up yet"):
            R.plan(self.game, "video", type_id="coin", step="art")

    def test_explicit_workflow_and_mesh(self):
        p = R.plan(self.game, "refine", type_id="coin", step="art", images=[Path("s.png")], mesh=Path("m.glb"),
                   workflow="hi3d-int8", passes=("512",), seed=3)
        self.assertEqual(W.by_title(p.api, "DD:mesh")[1]["inputs"]["model_file"], "m.glb")
        self.assertEqual(len(W.by_class(p.api, "Hi3DRefineStage")), 1)

    def test_protected_subject_refuses(self):
        self.game.config.setdefault("protect", []).append({"subject": "locked", "actions": ["edit"]})
        with self.assertRaisesRegex(R.RunError, "protected"):
            R.plan(self.game, "edit", type_id="coin", step="art", subject="locked")

    def test_audio_seconds(self):
        p = R.plan(self.game, "audio", type_id="coin", step="art", seconds=1.5, seed=2)
        secs = [n["inputs"].get("seconds") or n["inputs"].get("seconds_total") for n in p.api.values()
                if "seconds" in n["inputs"] or "seconds_total" in n["inputs"]]
        self.assertEqual(secs, [1.5, 1.5])

    def test_cli_dry_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["run", "still", "--game", str(self.root), "--type", "coin", "--step", "art", "--seed", "4",
                       "--set", "DD:seed.steps=8", "--dry-run"])
        self.assertEqual(rc, 0)
        doc = json.loads(out.getvalue())
        sampler = [n for n in doc["api"].values() if n["class_type"] == "KSampler"][0]
        self.assertEqual((sampler["inputs"]["seed"], sampler["inputs"]["steps"]), (4, 8))


class Finish(unittest.TestCase):
    def test_pixel(self):
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        for x in range(64, 192):
            for y in range(64, 192):
                im.putpixel((x, y), (200, 40 + x // 8, 30, 255 if x < 180 else 100))
        out = finish.pixel(im, 128, colors=4)
        self.assertEqual(out.size, (128, 128))
        self.assertTrue(set(out.getchannel("A").tobytes()) <= {0, 255})
        with self.assertRaises(ValueError):
            finish.pixel(Image.new("RGBA", (200, 200)), 128)

    def test_strip(self):
        sheet, spec = finish.strip([Image.new("RGBA", (8, 8), (i, 0, 0, 255)) for i in range(3)])
        self.assertEqual(sheet.size, (24, 8))
        self.assertEqual(spec, {"count": 3, "columns": 3, "w": 8, "h": 8, "origin": [0, 0]})


if __name__ == "__main__":
    unittest.main()
