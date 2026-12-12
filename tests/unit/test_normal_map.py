"""Sprite normal maps: the model-free normal-map action (pillow + relief)."""
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import catalog, chain
from depthdriver.core.jobs import Job
from depthdriver.imaging import normal
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.sim import SimBackend

FIXTURE = Path("tests/fixtures/minigame")
FLAT = (128, 128, 255)


class TestNormalMapMath(unittest.TestCase):
    def test_flat_picture_gives_flat_normals(self):
        # One flat colour, fully solid: no slope anywhere inside, so every
        # normal is the flat normal — with relief off the pillow of a solid
        # rectangle still domes, so use strength on a picture with no height
        # change at all: a single pixel, and a flat picture at strength 0.
        one = Image.new("RGBA", (1, 1), (90, 90, 90, 255))
        self.assertEqual(normal.normal_map(one).getpixel((0, 0)), (*FLAT, 255))
        flat = Image.new("RGBA", (8, 8), (90, 90, 90, 255))
        out = normal.normal_map(flat, pillow=0)  # flat shading, no pillow: no slope
        self.assertTrue(all(px[:3] == FLAT for px in out.getdata()))
        out = normal.normal_map(flat, strength=0)
        self.assertTrue(all(px[:3] == FLAT for px in out.getdata()))

    def test_clear_picture_is_flat_and_keeps_its_alpha(self):
        im = Image.new("RGBA", (6, 4), (0, 0, 0, 0))
        out = normal.normal_map(im)
        self.assertEqual(out.size, im.size)
        self.assertTrue(all(px == (*FLAT, 0) for px in out.getdata()))

    def test_pillow_dom_the_silhouette(self):
        # A flat-coloured disc with relief off: only the pillow speaks. The
        # centre is the dome's top (flat normal); the left edge leans left
        # (red under 128) and the right edge leans right (red over 128).
        im = Image.new("RGBA", (21, 21), (0, 0, 0, 0))
        px = im.load()
        for y in range(21):
            for x in range(21):
                if (x - 10) ** 2 + (y - 10) ** 2 <= 100:
                    px[x, y] = (120, 120, 120, 255)
        out = normal.normal_map(im, relief=0)
        self.assertEqual(out.getpixel((10, 10))[:3], FLAT)
        self.assertLess(out.getpixel((1, 10))[0], 128)
        self.assertGreater(out.getpixel((19, 10))[0], 128)
        self.assertEqual(out.getpixel((0, 0)), (*FLAT, 0))

    def test_relief_follows_the_shading(self):
        # No silhouette change (fully solid), brightness rising to the right:
        # the surface slopes up to the right, so red leans one way throughout.
        arr = np.zeros((8, 16, 4), dtype=np.uint8)
        for x in range(16):
            arr[:, x, :3] = x * 16
        arr[..., 3] = 255
        out = normal.normal_map(Image.fromarray(arr, "RGBA"), pillow=0)
        reds = {px[0] for px in out.getdata()}
        self.assertEqual(len(reds), 1)
        self.assertLess(reds.pop(), 128)

    def test_height_field_bounds_and_bad_weights(self):
        im = Image.new("RGBA", (5, 5), (200, 200, 200, 255))
        h = normal.height_field(im)
        self.assertGreaterEqual(float(h.min()), 0.0)
        self.assertLessEqual(float(h.max()), 1.0)
        with self.assertRaisesRegex(ValueError, "cannot be under 0"):
            normal.height_field(im, pillow=-1)
        with self.assertRaisesRegex(ValueError, "cannot be under 0"):
            normal.normal_map(im, strength=-1)
        with self.assertRaisesRegex(ValueError, "over 0"):
            normal.height_field(im, bevel=0)

    def _flat_silhouette(self):
        # The shape of issue #1234's evidence: one flat colour, 300x130
        # (39,000 pixels) on a clear ground — a broad flat region whose
        # deep interior the unbounded pillow put off flat almost
        # everywhere (49% of it by more than a level, on this geometry).
        im = Image.new("RGBA", (384, 384), (0, 0, 0, 0))
        px = im.load()
        for y in range(127, 257):
            for x in range(42, 342):
                px[x, y] = (70, 70, 75, 255)
        return im

    def test_flat_silhouette_derives_a_flat_interior(self):
        # A flat region derives flat: deep inside the silhouette (past
        # the pillow's bevel) every normal is the flat normal, while the
        # edge ring still bevels and the clear ground stays flat.
        im = self._flat_silhouette()
        out = normal.normal_map(im)
        arr = np.asarray(out)
        solid = np.asarray(im)[..., 3] >= 16
        dist = normal._distance_inside(solid)
        interior = solid & (dist >= 9)  # past the pillow's 8-pixel bevel
        self.assertGreater(int(interior.sum()), 30000)
        self.assertTrue(all(tuple(px) == (*FLAT, 255) for px in arr[interior]))
        self.assertLess(out.getpixel((44, 192))[0], 128)      # left edge leans left
        self.assertGreater(out.getpixel((339, 192))[0], 128)  # right edge leans right
        self.assertGreater(out.getpixel((192, 129))[1], 128)  # top edge leans up
        self.assertLess(out.getpixel((192, 254))[1], 128)     # bottom edge leans down
        self.assertTrue(all(tuple(px) == (*FLAT, 0) for px in arr[~solid]))

    def test_unbounded_pillow_still_domes_when_asked(self):
        # The disposition, pinned (issue #1234): the bounded rise tops
        # out, so the field plateaus across a broad flat region; the
        # unbounded rise (bevel=None) still domes it, centre over flank.
        im = self._flat_silhouette()
        bounded = normal.height_field(im, relief=0)
        self.assertEqual(bounded[192, 60], bounded[192, 192])
        unbounded = normal.height_field(im, relief=0, bevel=None)
        self.assertGreater(unbounded[192, 192], unbounded[192, 60])


class TestNormalMapWiring(unittest.TestCase):
    def test_catalog_entry_and_op(self):
        spec = catalog.actions()["normal-map"]
        self.assertTrue(spec["wired"])
        self.assertFalse(spec["gpu"])
        self.assertEqual(spec["takes"], "picture")
        self.assertEqual(spec["makes"], "still")
        self.assertEqual(spec["ops"], ["normal-map"])
        self.assertIn("normal-map", chain.FINISH_ACTIONS)
        self.assertEqual(chain.kinds()["normal-map"]["takes"], ["picture"])
        self.assertEqual(chain.kinds()["normal-map"]["gives"], "picture")
        from depthdriver.ops import builtin_ops
        self.assertIn("normal-map", builtin_ops())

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

    def test_real_runner_makes_a_normal_map(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        job = Job("normal-map", doc["id"], {}, gpu=False, simulated=False)
        job.step = "art"
        out = backend.body_for("normal-map", doc["id"], {"image": backend.rel(src)})(job)
        self.assertTrue(out["ok"])
        made = backend.resolve_file(out["out"])
        with Image.open(made) as im:
            self.assertEqual(im.size, (16, 16))

    def test_real_runner_refuses_without_a_picture(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        job = Job("normal-map", doc["id"], {}, gpu=False, simulated=False)
        with self.assertRaisesRegex(ApiError, "pick a picture"):
            backend.body_for("normal-map", doc["id"], {})(job)

    def test_normal_map_still_inherits_the_source_view(self):
        # A normal map's file name carries no view, so its still row used to
        # demand a view label by hand. It belongs to its source picture's view.
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        gen = backend.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        src = gen / f"{doc['id']}-front-a.png"
        Image.new("RGBA", (16, 16), (100, 150, 200, 255)).save(src)
        nrm = gen / f"{doc['id']}-normal-b.png"
        Image.new("RGBA", (16, 16), (128, 128, 255, 255)).save(nrm)
        ui = backend._ui(doc)
        ui["stills"].append({"path": backend.rel(nrm), "cmd": "normal-map", "job": "j1",
                             "args": {"image": backend.rel(src)}, "at": "", "simulated": False, "step": None})
        backend.store.save(doc, propagate=False)
        rows = {r["path"]: r for r in backend.stills(doc)}
        self.assertEqual(rows[backend.rel(nrm)]["view"], "front")
        self.assertFalse(rows[backend.rel(nrm)]["view_set"], "inherited, not labelled by hand")

    def test_practice_runner_fakes_a_result(self):
        backend = SimBackend(self.game)
        doc = backend.store.create("hero", "Test hero")
        job = Job("normal-map", doc["id"], {}, gpu=False, simulated=True)
        job.step = "art"
        out = backend.body_for("normal-map", doc["id"], {})(job)
        self.assertTrue(out["ok"])
        self.assertTrue(out["simulated"])
        self.assertEqual(len(out["added"]), 1)


if __name__ == "__main__":
    unittest.main()
