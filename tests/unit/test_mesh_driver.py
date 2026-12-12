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


def write_plaque(path):
    """One piece: a figure column standing in front of a full-frame thin
    panel — the #641 specimen's shape. A joining triangle makes the two
    boxes one piece, as the baked mesh is one surface, and a ladder of
    vertices down the panel's face fills every height band, as the real
    mesh's vertices do."""
    v, f = box(0, -0.97, 0.98, -0.98, 0.98, -0.24, -0.20)
    extra_v, extra_f = box(len(v), -0.18, 0.18, -0.90, 0.95, -0.05, 0.25)
    base = len(v) + len(extra_v)
    ladder = [(0.0, -0.88 + i * 0.196, -0.22) for i in range(10)]
    rungs = [(0, base + i, base + i + 1) for i in range(len(ladder) - 1)]
    glb.write_glb(path, v + extra_v + ladder,
                  f + extra_f + [(0, len(v), len(v) + 1)] + rungs)


def _join(verts_faces, coords):
    """Append one box (coords are box()'s six bounds) to a growing
    (verts, faces) pair, with a joining triangle so the stack stays
    one piece, as a generated mesh is one surface."""
    v, f = verts_faces
    base = len(v)
    ev, ef = box(base, *coords)
    join = [(0, base, base + 1)] if base else []
    return v + ev, f + ef + join


def _ladder(v, f, y1=2.0, n=12):
    """Vertices down the figure's centre so every height band holds
    some, as a real mesh's surface does (the one-body check fails a
    mesh with an empty band). They sit inside every fixture's
    extents, so no read moves."""
    base = len(v)
    pts = [(0.0, y1 * (i + 0.5) / n, 0.0) for i in range(n)]
    tris = [(0, base + i, base + i + 1) for i in range(n - 1)]
    return v + pts, f + tris


def write_fin(path):
    """A figure column with a wide thin sheet fused to its side,
    rising to mid-height — the #1007 specimen's shape, one piece."""
    v, f = box(0, -0.2, 0.2, 0.0, 2.0, -0.2, 0.2)
    v, f = _join((v, f), (0.2, 1.05, 0.0, 1.0, -0.05, 0.05))
    v, f = _ladder(v, f)
    glb.write_glb(path, v, f)


def write_dress(path):
    """A figure in a floor-length dress: the flare is all below the
    mid bands (hem), the mid-height is waist and torso."""
    v, f = box(0, -0.31, 0.31, 0.0, 0.8, -0.16, 0.16)
    v, f = _join((v, f), (-0.2, 0.2, 0.8, 1.1, -0.12, 0.12))
    v, f = _join((v, f), (-0.22, 0.22, 1.1, 1.7, -0.13, 0.13))
    v, f = _join((v, f), (-0.1, 0.1, 1.7, 2.0, -0.1, 0.1))
    v, f = _ladder(v, f)
    glb.write_glb(path, v, f)


def write_cape(path):
    """A figure with a cape: backward spread at mid-height, spanning
    far less of the height than a sheet does."""
    v, f = box(0, -0.2, 0.2, 0.0, 2.0, -0.2, 0.2)
    v, f = _join((v, f), (-0.18, 0.18, 0.3, 1.9, -0.55, -0.2))
    v, f = _ladder(v, f)
    glb.write_glb(path, v, f)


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

    def test_opaque_still_is_cut_off_its_background_first(self):
        # A generated front still: the figure on its flat magenta plate, no
        # transparency anywhere. The plate must hand the mesh step the
        # figure alone — the whole frame used to go through, and the mesh
        # step baked the background into the mesh as a panel (#641).
        im = Image.new("RGB", (200, 200), (255, 0, 255))
        im.paste((235, 200, 180), (80, 40, 120, 160))
        out, height = M.plate(im, canvas=220)
        self.assertEqual(out.getpixel((2, 2)), (0, 0, 0))
        self.assertEqual(out.getpixel((110, 110)), (235, 200, 180))
        filled = sum(1 for px in out.getdata() if px != (0, 0, 0)) / (220 * 220)
        self.assertGreater(filled, 0.1)
        self.assertLess(filled, 0.5)  # the figure alone, not the whole frame


class Judge(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()

    def tearDown(self):
        cleanup(self.root)

    def test_plaque_fails_with_the_panels_own_reason(self):
        from depthdriver.drivers import proportion as P

        path = Path(self.root) / "plaque.glb"
        write_plaque(path)
        plain = M.judge(path)
        self.assertFalse(plain["ok"])
        self.assertIn("solid panel", plain["reason"])
        self.assertIn("panel", plain)
        gates = P.gates_for({"measures": [{"id": "head", "view": "front", "min": 0.75, "max": 1.2},
                                          {"id": "head", "view": "side", "min": 0.9, "max": 1.9}]})
        gated = M.judge(path, gates)
        self.assertFalse(gated["ok"])
        self.assertIn("solid panel", gated["proportion"])

    def test_a_plain_body_passes_the_judge(self):
        path = Path(self.root) / "tower.glb"
        write_tower(path)
        self.assertTrue(M.judge(path)["ok"])

    def test_a_fused_sheet_fails_with_the_appendage_reason(self):
        """Issue #1007: the kept smith body carried a curved sheet
        rising half its height from a ground sheet at its feet — one
        piece with the body, so the one-body check passed it, and the
        asset listed no measures, so no silhouette read ran at all.
        The flare read runs without measures: a column with a wide
        thin sheet fused to its side up to mid-height fails, naming
        the sheet."""
        path = Path(self.root) / "fin.glb"
        write_fin(path)
        got = M.judge(path)
        self.assertFalse(got["ok"])
        self.assertIn("attached sheet", got["reason"])
        self.assertIn("appendage", got)
        self.assertEqual(got["appendage"]["axis"], "front")

    def test_a_dress_and_a_cape_pass_the_appendage_read(self):
        """The flare read's stated limits: a floor-length dress flares
        below the mid bands, not through them, and a cape's backward
        spread at mid-height spans far less of the height than a
        sheet does — both are figures, and both pass."""
        dress = Path(self.root) / "dress.glb"
        write_dress(dress)
        self.assertTrue(M.judge(dress)["ok"], M.judge(dress))
        cape = Path(self.root) / "cape.glb"
        write_cape(cape)
        self.assertTrue(M.judge(cape)["ok"], M.judge(cape))


class Runs(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_run_mesh_sends_every_picture_of_a_multi_view_run(self):
        from types import SimpleNamespace
        from unittest import mock

        pictures = []
        for name in ("front", "left", "back", "right"):
            p = self.root / f"{name}.png"
            Image.new("RGB", (8, 8), "white").save(p)
            pictures.append(p)
        seen = {}

        def fake_run(game, kind, **kw):
            seen.update(kw)
            dest = Path(game.wip) / "review" / "slime-body" / "made.glb"
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_tower(dest)
            return SimpleNamespace(dest=dest)

        with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
            rep = M.run_mesh(self.game, subject="slime", type_id="slime", step="body",
                             images=pictures, workflow="hunyuan-2.0-mv")
        self.assertEqual(seen["images"], pictures)
        self.assertEqual(rep["status"], "pass", rep)

    def test_run_mesh_needs_a_picture(self):
        with self.assertRaises(ValueError):
            M.run_mesh(self.game, subject="slime", type_id="slime", step="body")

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


class Cancel(unittest.TestCase):
    """The cancel seam: run_mesh/run_refine forward the callback into the run's wait, and a
    ComfyCancelled out of a try propagates — it is not a failed try, and nothing is kept."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.pic = Path(self.game.wip) / "plate.png"
        self.pic.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (8, 8), (255, 255, 255, 255)).save(self.pic)
        self.seen = []

    def tearDown(self):
        cleanup(self.root)

    def fake_run(self, _game, kind, **kw):
        from types import SimpleNamespace

        self.seen.append((kind, kw.get("cancelled")))
        if kw.get("cancelled") and kw["cancelled"]():
            from depthdriver.comfy.client import ComfyCancelled

            raise ComfyCancelled("Cancelled")
        dest = Path(kw["dest"])
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / "made.glb"
        write_tower(out)
        return SimpleNamespace(dest=out)

    def test_run_mesh_cancel_interrupts_and_keeps_nothing(self):
        from unittest import mock

        from depthdriver.comfy.client import ComfyCancelled

        dest = Path(self.game.wip) / "review" / "rock-mesh"
        with mock.patch("depthdriver.drivers.run.run", side_effect=self.fake_run):
            with self.assertRaises(ComfyCancelled):
                M.run_mesh(self.game, subject="rock", image=self.pic, type_id="coin", step="mesh",
                           stages=[{}], client=object(), dest=dest, cancelled=lambda: True)
        self.assertEqual([c is not None for _k, c in self.seen], [True], "run_mesh never passed its callback on")
        self.assertFalse((dest / "report.json").exists(), "a cancelled run wrote a report")
        self.assertFalse((Path(self.game.wip) / "gen" / "rock-mesh.glb").exists(), "a cancelled run kept a mesh")

    def test_run_mesh_without_a_cancel_still_keeps(self):
        from unittest import mock

        dest = Path(self.game.wip) / "review" / "rock-mesh"
        with mock.patch("depthdriver.drivers.run.run", side_effect=self.fake_run):
            rep = M.run_mesh(self.game, subject="rock", image=self.pic, type_id="coin", step="mesh",
                             stages=[{}], client=object(), dest=dest, cancelled=lambda: False)
        self.assertEqual(rep["status"], "pass", rep)
        self.assertTrue((Path(self.game.wip) / "gen" / "rock-mesh.glb").is_file())

    def test_run_refine_cancel_interrupts(self):
        from unittest import mock

        from depthdriver.comfy.client import ComfyCancelled

        with mock.patch("depthdriver.drivers.run.run", side_effect=self.fake_run):
            with self.assertRaises(ComfyCancelled):
                M.run_refine(self.game, subject="rock", mesh=self.pic, image=self.pic, type_id="coin",
                             step="mesh", client=object(), cancelled=lambda: True)
        self.assertEqual([k for k, _c in self.seen], ["refine"])
        self.assertTrue(all(c is not None for _k, c in self.seen), "run_refine never passed its callback on")

    def test_tries_does_not_swallow_a_cancel(self):
        from depthdriver.comfy.client import ComfyCancelled

        dest = Path(self.game.wip) / "review" / "x"

        def one(index, widgets):
            raise ComfyCancelled("Cancelled")

        with self.assertRaises(ComfyCancelled):
            M._tries(self.game, "mesh", dest, [{}], one, subject="x", step="mesh", gates=None)
        self.assertFalse((dest / "report.json").exists(), "a cancelled run wrote a report")


if __name__ == "__main__":
    unittest.main()
