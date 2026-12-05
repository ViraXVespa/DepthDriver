"""Mesh/refine driver (drivers/mesh.py): plate framing, stage retry, checks and the keep-file rule. No ComfyUI."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from PIL import Image

from tests.helpers import cleanup, fresh_game

from depthdriver.config.load import load_game
from depthdriver.drivers import mesh as M
from depthdriver.mesh import glb


def box(origin, x0, x1, y0, y1, z0, z1):
    verts = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    quads = ((0, 1, 2, 3), (4, 6, 5, 7), (0, 4, 5, 1), (3, 2, 6, 7), (0, 3, 7, 4), (1, 5, 6, 2))
    faces = []
    for a, b, c, d in quads:
        faces += [(origin + a, origin + b, origin + c), (origin + a, origin + c, origin + d)]
    return verts, faces


def write_tower(path):
    """One tall connected column: passes the one-body check."""
    v, f = box(0, -0.2, 0.2, 0.0, 2.0, -0.2, 0.2)
    extra_v, extra_f = [], []
    for i in range(10):  # vertices inside every height band, still one piece
        y = (i + 0.5) * 0.2
        extra_v += [(-0.2, y, -0.2), (0.2, y, -0.2), (0.2, y, 0.2)]
        base = 8 + i * 3
        extra_f += [(base, base + 1, base + 2), (0, 1, base)]
    glb.write_glb(path, v + extra_v, f + extra_f)


def write_split(path):
    """A head floating far above a body: fails."""
    a, fa = box(0, -0.2, 0.2, 0.0, 0.6, -0.2, 0.2)
    b, fb = box(8, -0.1, 0.1, 1.8, 2.0, -0.1, 0.1)
    glb.write_glb(path, a + b, fa + fb)


class Plate(unittest.TestCase):
    def test_largest_mass_and_span(self):
        im = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
        im.paste((255, 255, 255, 255), (80, 40, 120, 160))
        im.paste((255, 255, 255, 255), (5, 5, 7, 7))  # a speck
        out, height = M.plate(im, canvas=220)
        self.assertEqual(out.mode, "RGB")
        self.assertEqual(out.size, (220, 220))
        self.assertAlmostEqual(height, 200, delta=3)
        self.assertEqual(out.getpixel((2, 2)), (0, 0, 0))


class Runs(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_oom_moves_to_the_smaller_stage_then_keeps(self):
        dest = Path(self.game.wip) / "review" / "rock-mesh"
        seen = []

        def one(index, widgets):
            seen.append(widgets)
            if index == 0:
                raise ValueError("CUDA out of memory")
            out = dest / "made.glb"
            write_tower(out)
            return out

        rep = M._tries(self.game, "mesh", dest, M.HUNYUAN_STAGES, one, subject="rock", step="mesh", gates=None)
        self.assertEqual(rep["status"], "pass", rep)
        self.assertEqual([s["action"] for s in rep["steps"]], ["smaller", "kept"])
        self.assertEqual(seen[1]["Decode"]["octree_resolution"], 128)
        kept = Path(self.game.wip) / "gen" / "rock-mesh.glb"
        self.assertTrue(kept.is_file())
        self.assertEqual(json.loads((dest / "report.json").read_text())["glb"], str(kept))
        # a second pass goes to -next and never replaces the kept file
        rep2 = M._tries(self.game, "mesh", dest, [{}], lambda i, w: (write_tower(dest / "b.glb"), dest / "b.glb")[1],
                        subject="rock", step="mesh", gates=None)
        self.assertTrue(rep2["glb"].endswith("rock-mesh-next.glb"))
        with self.assertRaises(ValueError):
            M.keep_path(self.game.wip, "rock", "mesh")

    def test_fragment_stops(self):
        dest = Path(self.game.wip) / "review" / "x"

        def one(index, widgets):
            write_split(dest / "s.glb")
            return dest / "s.glb"

        rep = M._tries(self.game, "mesh", dest, M.HUNYUAN_STAGES, one, subject="x", step="mesh", gates=None)
        self.assertEqual(rep["status"], "fail")
        self.assertEqual(len(rep["steps"]), 1)
        self.assertFalse((Path(self.game.wip) / "gen" / "x-mesh.glb").exists())


if __name__ == "__main__":
    unittest.main()
