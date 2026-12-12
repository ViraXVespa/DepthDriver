"""Practice results carry the real measure's shape (issue #928).

The five drifts were named: proportion and mesh reports missing the
real keys, a Wang sheet whose colours ignored the materials, a blob
preview that never painted corners, and a practice fill that answered
only the first check. Each test below calls the real function and
requires the practice result to agree with it.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core.jobs import Job
from depthdriver.drivers import proportion as P
from depthdriver.drivers.review import parse_review, prompt_for
from depthdriver.imaging import wang
from depthdriver.mesh import glb
from depthdriver.studio import fakes
from depthdriver.studio.ref_fills import _practice_ask
from depthdriver.studio.sim import SimBackend
from tests.helpers import cleanup, fresh_game
from tests.unit.test_proportion import figure, spec


def _job(cmd: str, args: dict) -> Job:
    return Job(cmd, None, args, gpu=False, simulated=True)


class PracticeShapes(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.sim = SimBackend(load_game(self.root))
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()
        cleanup(self.root)

    def test_proportion_uses_the_real_measure_keys(self):
        real = P.measure_mask(
            figure(220, 320, head=40, chest=36, thigh=14, calf=10, side=False),
            220, 320, P.gates_for(spec()))
        self.assertTrue(real["ok"], real["reason"])
        practice = fakes.proportion(1)
        self.assertEqual(set(practice) - {"simulated"}, set(real))
        self.assertIsInstance(practice["failed"], list)
        self.assertIsInstance(practice["view"], str)
        self.assertIsInstance(practice["aspect_ratio"], float)
        for key in ("head_px", "chest_px", "thigh_px", "calf_px"):
            self.assertIsInstance(practice[key], int, key)
        got = self.sim._sim_proportion(_job("proportion", {"image": "still.png"}), None, {"image": "still.png"})
        self.assertEqual(set(got) - {"simulated", "target"}, set(real))
        self.assertEqual(got["target"], "still.png")

    def test_proportion_can_produce_every_failure_it_names(self):
        # #1333: the head draw stopped at 1.1 while head_wide needs a ratio
        # above 1.2, so that failure was unreachable by construction and a
        # practice flow meant to exercise it exercised nothing. Sweep the
        # seeds and hold the fake to its whole named vocabulary.
        # #1445: the same for the rest of the vocabulary — the fake had no
        # low band for thigh and no failure at all for aspect, so
        # thigh_thin, aspect_wide and aspect_tall were unreachable too.
        # The whole vocabulary is the real measure's seven ratio fail ids,
        # read off the real measure's own gate table for a spec that asks
        # for every bound, so the two cannot drift apart silently.
        full = {"measures": [
            {"id": "head", "view": "front", "min": 0.75, "max": 1.20},
            {"id": "thigh", "view": "front", "min": 0.37, "max": 0.50},
            {"id": "calf", "view": "front", "max": 0.32},
            {"id": "aspect", "view": "front", "min": 0.45, "max": 0.75},
        ]}
        vocabulary = P.gate_names(P.gates_for(full))
        self.assertEqual(vocabulary, {"head_wide", "head_narrow", "thigh_thick", "thigh_thin",
                                      "calf_thick", "aspect_wide", "aspect_tall"})
        seen = set()
        oks = 0
        for seed in range(2000):
            got = fakes.proportion(seed)
            seen.update(got["failed"])
            oks += bool(got["ok"])
        self.assertTrue(vocabulary <= seen, seen)
        self.assertGreater(oks, 0, "the fake never passes either")

    def test_mesh_report_uses_the_real_analysis_keys(self):
        ys = np.linspace(0.0, 1.0, 20)
        points = np.stack([np.zeros(20), ys, np.zeros(20)], axis=1)
        faces = np.array([[0, 1, 2], [1, 2, 3]], np.int64)
        real = glb.analyse(points, faces)
        self.assertIsInstance(real["bands"], list)
        practice = fakes.mesh_report(1)
        self.assertEqual(set(practice) - {"simulated"}, set(real))
        self.assertIsInstance(practice["bands"], list)
        self.assertTrue(all(isinstance(n, int) for n in practice["bands"]))
        self.assertEqual(len(practice["bands"]), len(real["bands"]))
        self.assertEqual(len(practice["range"]), 2)
        got = self.sim._sim_mesh(_job("mesh", {"glb": "body.glb"}), None, {"glb": "body.glb"})
        self.assertEqual(set(got) - {"simulated", "glb", "proportion"}, set(real))
        self.assertEqual(got["glb"], "body.glb")
        self.assertEqual(got["proportion"], "")
        self.assertIsInstance(got["bands"], list)

    def test_wang_sheet_colours_follow_the_materials(self):
        moss, sand = fakes._material_rgba("moss"), fakes._material_rgba("sand")
        self.assertNotEqual(moss, sand)
        first = wang.tile(64, "wang-corner-16", 0, moss[:3], sand[:3])
        second = wang.tile(64, "wang-corner-16", 1, moss[:3], sand[:3])
        self.assertEqual(first.getpixel((8, 8)), moss)
        self.assertEqual(second.getpixel((8, 8)), sand)

        def corner(path: Path) -> tuple:
            with Image.open(path) as im:
                return im.getpixel((8, 24 + 8)), im.getpixel((64 + 8, 24 + 8))

        one = self.dir / "one.png"
        two = self.dir / "two.png"
        swapped = self.dir / "swapped.png"
        fakes.wang_sheet(one, kind="wang-corner-16", a="moss", b="sand", size=64, seed=1)
        fakes.wang_sheet(two, kind="wang-corner-16", a="moss", b="sand", size=64, seed=99)
        fakes.wang_sheet(swapped, kind="wang-corner-16", a="sand", b="moss", size=64, seed=1)
        self.assertEqual(corner(one), (moss, sand))
        self.assertEqual(corner(two), corner(one))
        self.assertEqual(corner(swapped)[0], sand)

        job = _job("wang", {"kind": "wang-corner-16", "from": "moss", "to": "sand", "size": 64})
        self.sim._sim_wang(job, "hero", job.args)
        sheets = list((self.sim.wip() / "gen").glob("*wang-corner-16*sheet.png"))
        self.assertEqual(len(sheets), 1)
        self.assertEqual(corner(sheets[0]), (moss, sand))

    def test_blob_preview_paints_corners_where_both_sides_meet(self):
        first, second = (70, 80, 90, 255), (190, 170, 110, 255)
        cells, cell = 8, 48
        path = self.dir / "blob.png"
        fakes.wang_preview(path, kind="blob-47", seed=3, cells=cells, cell=cell)
        grid = fakes._preview_grid(3, cells)
        saw_corner = False
        with Image.open(path) as im:
            for y in range(cells):
                for x in range(cells):
                    mask = fakes._preview_cell_mask("blob-47", grid, x, y, cells)
                    edge = fakes._preview_cell_mask("wang-edge-16", grid, x, y, cells)
                    self.assertEqual(edge & 0xF0, 0)
                    if mask & 16:
                        saw_corner = True
                    # Top-left corner of the tile is the NW bit (128). Top-right is NE (16).
                    nw = im.getpixel((x * cell + 2, y * cell + 24 + 2))
                    ne = im.getpixel((x * cell + cell - 3, y * cell + 24 + 2))
                    self.assertEqual(nw, second if mask & 128 else first)
                    self.assertEqual(ne, second if mask & 16 else first)
        self.assertTrue(saw_corner, "this seed never asked for a blob corner")

class PracticeAsk(unittest.TestCase):
    def test_practice_ask_answers_every_named_check(self):
        asked = {"checks": [
            {"id": "one_subject", "fail_if": "more than one subject"},
            {"id": "magenta", "fail_if": "the ground is not flat magenta"},
        ]}
        parsed = parse_review(_practice_ask(None, prompt_for(asked)), ["one_subject", "magenta"])
        self.assertEqual(parsed["verdict"], "pass")
        self.assertEqual([row["id"] for row in parsed["checks"]], ["one_subject", "magenta"])
        self.assertTrue(all(row["pass"] is True and isinstance(row["reason"], str) for row in parsed["checks"]))


if __name__ == "__main__":
    unittest.main()
