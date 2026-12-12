"""Material-map companions: height, roughness, emissive + the lit preview."""
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.config.load import load_game
from depthdriver.core import catalog, chain
from depthdriver.imaging import material, normal
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.sim import SimBackend

FIXTURE = Path("tests/fixtures/minigame")
FLAT = (128, 128, 255)


def disc(size=21, colour=(120, 120, 120, 255)):
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = im.load()
    c = size // 2
    for y in range(size):
        for x in range(size):
            if (x - c) ** 2 + (y - c) ** 2 <= c * c:
                px[x, y] = colour
    return im


class TestHeightMap(unittest.TestCase):
    def test_height_is_the_normal_maps_field(self):
        im = disc()
        out = material.height_map(im, relief=0)
        field = normal.height_field(im, relief=0)
        grey = np.asarray(out)[..., 0].astype(np.float64) / 255.0
        self.assertTrue(np.allclose(grey, field, atol=1 / 255))
        self.assertEqual(out.getpixel((10, 10))[:3], (255, 255, 255))  # dome top
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 0))  # clear stays clear

    def test_height_plateaus_on_a_broad_flat_silhouette(self):
        # Issue #1234: the height map shares the normal map's field, so
        # the disposition is shared — a broad flat region plateaus past
        # the bevel instead of doming to its centreline, and the
        # unbounded rise (bevel=None) still domes it when asked.
        im = Image.new("RGBA", (384, 384), (0, 0, 0, 0))
        px = im.load()
        for y in range(127, 257):
            for x in range(42, 342):
                px[x, y] = (70, 70, 75, 255)
        grey = np.asarray(material.height_map(im, relief=0))[..., 0]
        self.assertEqual(int(grey[192, 60]), int(grey[192, 192]))
        self.assertEqual(int(grey[192, 192]), 255)
        domed = np.asarray(material.height_map(im, relief=0, bevel=None))[..., 0]
        self.assertGreater(int(domed[192, 192]), int(domed[192, 60]))


class TestRoughnessMap(unittest.TestCase):
    def test_highlights_read_smooth_matte_reads_at_base(self):
        # Left half: bright washed-out (a polished highlight). Right half:
        # saturated mid-tone (matte paint). The highlight must come out
        # clearly smoother (darker) than the matte side.
        im = Image.new("RGBA", (16, 8), (0, 0, 0, 0))
        px = im.load()
        for y in range(8):
            for x in range(16):
                px[x, y] = (235, 235, 230, 255) if x < 8 else (160, 40, 30, 255)
        out = material.roughness_map(im)
        left = np.asarray(out)[:, :8, 0].astype(np.float64).mean()
        right = np.asarray(out)[:, 8:, 0].astype(np.float64).mean()
        self.assertLess(left, right - 40)
        self.assertAlmostEqual(right / 255.0, 0.85, delta=0.08)  # near the matte base

    def test_gloss_zero_keeps_everything_at_base(self):
        im = Image.new("RGBA", (6, 6), (250, 250, 250, 255))
        out = material.roughness_map(im, gloss=0)
        self.assertTrue(all(px[:3] == (217, 217, 217) for px in out.getdata()))  # 0.85 * 255

    def test_bad_values_refused(self):
        im = Image.new("RGBA", (4, 4), (10, 10, 10, 255))
        with self.assertRaisesRegex(ValueError, "between 0 and 1"):
            material.roughness_map(im, base=1.5)
        with self.assertRaisesRegex(ValueError, "cannot be under 0"):
            material.roughness_map(im, gloss=-1)


class TestEmissiveMap(unittest.TestCase):
    def test_chosen_colour_glows_others_do_not(self):
        im = Image.new("RGBA", (8, 4), (30, 30, 30, 255))
        px = im.load()
        for y in range(4):
            for x in range(4):
                px[x, y] = (255, 60, 20, 255)  # a hot orange gem
        out = material.emissive_map(im, color=(255, 60, 20))
        self.assertEqual(out.getpixel((1, 1))[:3], (255, 60, 20))
        self.assertEqual(out.getpixel((6, 1))[:3], (0, 0, 0))

    def test_unchosen_bright_pixels_emit_their_own_colour(self):
        im = Image.new("RGBA", (8, 4), (40, 40, 40, 255))
        px = im.load()
        for y in range(4):
            for x in range(4):
                px[x, y] = (255, 255, 255, 255)
        out = material.emissive_map(im)
        self.assertEqual(out.getpixel((1, 1))[:3], (255, 255, 255))
        self.assertEqual(out.getpixel((6, 1))[:3], (0, 0, 0))

    def test_strength_scales_and_clear_never_glows(self):
        im = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        px = im.load()
        px[1, 1] = (255, 255, 255, 255)
        out = material.emissive_map(im, strength=0.5)
        self.assertAlmostEqual(out.getpixel((1, 1))[0], 128, delta=1)
        self.assertEqual(out.getpixel((0, 0)), (0, 0, 0, 0))
        with self.assertRaisesRegex(ValueError, "cannot be under 0"):
            material.emissive_map(im, strength=-1)


class TestLitPreview(unittest.TestCase):
    def test_shape_is_a_row_of_panels(self):
        out = material.lit_preview(disc(12))
        self.assertEqual(out.size, (12 * 3 + material.PREVIEW_GAP * 2, 12))
        self.assertEqual(out.mode, "RGB")

    def test_key_light_lights_the_side_it_stands_on(self):
        # A smooth dome (flat colour, relief off in the normals' making is
        # not a preview knob — the dome comes from the silhouette pillow).
        # Panel 1's light stands upper-left: the dome's upper-left flank must
        # read brighter than its lower-right flank.
        out = np.asarray(material.lit_preview(disc(41)).convert("L")).astype(np.float64)
        panel = out[:, :41]
        upper_left = panel[8:16, 8:16].mean()
        lower_right = panel[25:33, 25:33].mean()
        self.assertGreater(upper_left, lower_right + 12)

    def test_every_light_actually_lights(self):
        # Issue #1235: a mid-tone figure with lit and shadowed masses.
        # Every panel's figure must read clearly above its own ground —
        # the fill and the low light used to arrive so weak (far outside
        # the frame, at the one shared intensity) that their figures sat
        # at the backdrop's own brightness and vanished into it.
        im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.ellipse([24, 16, 104, 112], fill=(140, 90, 60, 255))
        d.ellipse([40, 30, 75, 75], fill=(180, 130, 85, 255))
        d.ellipse([75, 65, 100, 105], fill=(90, 60, 40, 255))
        out = np.asarray(material.lit_preview(im)).astype(np.float64)
        bright = out.mean(axis=-1)
        figure = np.asarray(im)[..., 3] >= 128
        w = 128
        for i, (words, *_rest) in enumerate(material.PREVIEW_LIGHTS):
            panel = bright[:, i * (w + material.PREVIEW_GAP):
                           i * (w + material.PREVIEW_GAP) + w]
            margin = panel[figure].mean() - panel[~figure].mean()
            self.assertGreater(margin, 5.0,
                               f"the {words} panel's figure reads {margin:.1f} "
                               "points above its ground — the light lit nothing")

    def test_emissive_glows_the_same_under_every_light(self):
        # A flat black sprite with one white-hot pixel: nothing for the
        # lights to shade, so every panel shows the glow and only the glow.
        im = Image.new("RGBA", (9, 9), (0, 0, 0, 255))
        im.load()[4, 4] = (255, 255, 255, 255)
        out = np.asarray(material.lit_preview(im)).astype(np.float64)
        w = 9
        centres = [out[4, i * (w + material.PREVIEW_GAP) + 4, 0] for i in range(3)]
        self.assertTrue(all(c > 200 for c in centres))
        self.assertLess(max(centres) - min(centres), 30)


class TestMaterialMapsWiring(unittest.TestCase):
    def test_catalog_entry_ops_and_chain(self):
        spec = catalog.actions()["material-maps"]
        self.assertTrue(spec["wired"])
        self.assertFalse(spec["gpu"])
        self.assertEqual(spec["takes"], "picture")
        self.assertEqual(spec["makes"], "still")
        self.assertEqual(spec["ops"], ["height-map", "roughness-map", "emissive-map"])
        self.assertIn("material-maps", chain.FINISH_ACTIONS)
        from depthdriver.ops import builtin_ops
        for op in ("height-map", "roughness-map", "emissive-map"):
            self.assertIn(op, builtin_ops())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        self.game = load_game(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def _picture(self, backend) -> Path:
        src = backend.wip() / "gen" / "src.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (16, 16), (100, 150, 200, 255)).save(src)
        return src

    def _run(self, backend, doc, args):
        from depthdriver.core.jobs import Job
        job = Job("material-maps", doc["id"], args, gpu=False, simulated=backend.simulated)
        job.step = "art"
        return backend.body_for("material-maps", doc["id"], args)(job)

    def test_real_runner_makes_the_whole_set(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        out = self._run(backend, doc, {"image": backend.rel(src)})
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["added"]), 4)
        roles = sorted(r.get("map") for r in out["added"])
        self.assertEqual(roles, ["emissive", "height", "lit", "roughness"])
        for row in out["added"]:
            with Image.open(backend.resolve_file(row["path"])) as im:
                self.assertEqual(im.size, (16, 16) if row["map"] != "lit" else (16 * 3 + 8, 16))

    def test_real_runner_refuses_without_a_picture(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        with self.assertRaisesRegex(ApiError, "pick a picture"):
            self._run(backend, doc, {})

    def test_real_runner_refuses_a_bad_emissive_colour(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        with self.assertRaisesRegex(ApiError, "not a colour"):
            self._run(backend, doc, {"image": backend.rel(src), "emissive_color": "banana"})

    def test_material_stills_inherit_the_source_view(self):
        # Like the normal map: the set belongs to its source picture's view.
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        gen = backend.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        src = gen / f"{doc['id']}-front-a.png"
        Image.new("RGBA", (16, 16), (100, 150, 200, 255)).save(src)
        out = self._run(backend, doc, {"image": backend.rel(src)})
        rows = {r["path"]: r for r in backend.stills(backend.store.load(doc["id"]))}
        for row in out["added"]:
            self.assertEqual(rows[row["path"]]["view"], "front")
            self.assertEqual(rows[row["path"]]["map"], row["map"])

    def test_practice_runner_fakes_the_set(self):
        backend = SimBackend(self.game)
        doc = backend.store.create("hero", "Test hero")
        out = self._run(backend, doc, {})
        self.assertTrue(out["ok"])
        self.assertTrue(out["simulated"])
        self.assertEqual(sorted(r.get("map") for r in out["added"]),
                         ["emissive", "height", "lit", "roughness"])


if __name__ == "__main__":
    unittest.main()
