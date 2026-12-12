"""Object-state tracking + station census (issue #1085).

Synthetic fixtures only: frames painted with known material-class pixel
counts, and staged frames whose station windows hold known colours. The
class colours are the production rules' own outputs — gold (240,150,40),
steel greyed from it (118,123,133), the plum cap (138,34,117) — and the
census cases pin the two production settles by shape: three distinct
station colours differ on every pair; three brightnesses of one gold
family do not.
"""
import json
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import census
from tests.unit.test_filters_wang import cli

GOLD = (240, 150, 40)
STEEL = (118, 123, 133)
PLUM = (138, 34, 117)
WOOD = (71, 60, 55)        # warm grey: steel's spread, the wrong ordering -> other
BLUE = (40, 80, 200)       # saturated, but neither warm nor plum -> other


def sprite(paint):
    """A 20x10 RGBA sprite; `paint` is a list of (colour, count) laid out in rows.
    The rest is transparent, so it never counts as the object."""
    im = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
    px = im.load()
    i = 0
    for colour, n in paint:
        for _ in range(n):
            px[i % 20, i // 20] = (*colour, 255)
            i += 1
    return im


class Classify(unittest.TestCase):
    def test_known_fractions_read_back(self):
        im = sprite([(GOLD, 100), (STEEL, 50), (PLUM, 25), (WOOD, 15), (BLUE, 10)])
        res = census.classify(im)
        self.assertEqual(res["pixels"], 200)
        self.assertEqual(res["counts"], {"gold": 100, "steel": 50, "plum": 25, "other": 25})
        self.assertEqual(res["fractions"],
                         {"gold": 0.5, "steel": 0.25, "plum": 0.125, "other": 0.125})

    def test_the_production_census_colours_classify_as_their_materials(self):
        # The settle-frame means from the production census: ball gold, chain
        # steel, handle wood — each must land in its own class under the rules.
        self.assertEqual(census.classify(sprite([((174, 115, 40), 10)]))["counts"]["gold"], 10)
        self.assertEqual(census.classify(sprite([((118, 123, 133), 10)]))["counts"]["steel"], 10)
        self.assertEqual(census.classify(sprite([((71, 60, 55), 10)]))["counts"]["other"], 10)

    def test_empty_object_measures_nothing(self):
        res = census.classify(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
        self.assertEqual(res["pixels"], 0)
        self.assertEqual(res["fractions"], {"gold": 0.0, "steel": 0.0, "plum": 0.0, "other": 0.0})

    def test_box_scopes_the_read(self):
        im = sprite([(GOLD, 100), (STEEL, 100)])   # gold fills rows 0-4, steel rows 5-9
        res = census.classify(im, box=(0, 0, 20, 5))
        self.assertEqual(res["counts"]["gold"], 100)
        self.assertEqual(res["counts"]["steel"], 0)


class Track(unittest.TestCase):
    def test_a_morphs_state_over_three_frames(self):
        frames = [sprite([(GOLD, 200)]),
                  sprite([(GOLD, 130), (STEEL, 70)]),
                  sprite([(GOLD, 80), (STEEL, 70), (PLUM, 50)])]
        res = census.track(frames, ["f0", "f1", "f2"])
        got = [(r["frame"], r["fractions"]) for r in res["frames"]]
        self.assertEqual(got[0], ("f0", {"gold": 1.0, "steel": 0.0, "plum": 0.0, "other": 0.0}))
        self.assertEqual(got[1][1]["steel"], 0.35)
        self.assertEqual(got[2][1]["plum"], 0.25)
        self.assertEqual(res["summary"]["gold"], {"min": 0.4, "max": 1.0})
        self.assertEqual(res["summary"]["plum"], {"min": 0.0, "max": 0.25})


def staged(stations, size=(300, 120)):
    """A black stage with one solid colour per station window.
    `stations` is a list of (colour, box)."""
    im = Image.new("RGB", size, (0, 0, 0))
    px = np.asarray(im).copy()
    for colour, (l, t, r, b) in stations:
        px[t:b, l:r] = colour
    return Image.fromarray(px)


BOXES = [(0, 0, 100, 120), (100, 0, 200, 120), (200, 0, 300, 120)]
NAMES = [("S1", BOXES[0]), ("S2", BOXES[1]), ("S3", BOXES[2])]


class Census(unittest.TestCase):
    def test_three_distinct_stations_differ(self):
        im = staged([((174, 115, 40), BOXES[0]), ((118, 123, 133), BOXES[1]), ((71, 60, 55), BOXES[2])])
        res = census.census(im, NAMES)
        self.assertEqual([s["mean"] for s in res["stations"]],
                         [[174.0, 115.0, 40.0], [118.0, 123.0, 133.0], [71.0, 60.0, 55.0]])
        self.assertTrue(all(p["differ"] for p in res["pairs"]))
        self.assertTrue(res["differ"])

    def test_one_family_at_three_brightnesses_does_not_differ(self):
        # The production counterexample: one gold family, the third piece
        # darker only because it fills less of its window.
        im = staged([((172, 119, 47), BOXES[0]), ((181, 141, 60), BOXES[1]), ((128, 81, 44), BOXES[2])])
        res = census.census(im, NAMES)
        self.assertFalse(res["differ"])
        self.assertTrue(any(not p["differ"] for p in res["pairs"]))

    def test_same_colour_stations_are_reported_not_differing(self):
        im = staged([((174, 115, 40), BOXES[0]), ((174, 115, 40), BOXES[1]), ((118, 123, 133), BOXES[2])])
        res = census.census(im, NAMES)
        pair = {(p["a"], p["b"]): p for p in res["pairs"]}
        self.assertEqual(pair[("S1", "S2")]["distance"], 0.0)
        self.assertFalse(pair[("S1", "S2")]["differ"])
        self.assertFalse(res["differ"])

    def test_a_dark_station_is_named_not_invented(self):
        im = staged([((174, 115, 40), BOXES[0]), ((118, 123, 133), BOXES[2])])
        res = census.census(im, NAMES)
        s2 = res["stations"][1]
        self.assertEqual(s2["bright_px"], 0)
        self.assertIsNone(s2["mean"])
        self.assertFalse(res["differ"])


class Cli(unittest.TestCase):
    def test_classes_and_census_run_as_img_tools(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            sprite([(GOLD, 150), (STEEL, 50)]).save(p / "f0.png")
            sprite([(GOLD, 100), (STEEL, 70), (PLUM, 30)]).save(p / "f1.png")
            out, _ = cli("classes", str(p / "f0.png"), str(p / "f1.png"), "--json")
            res = json.loads(out)
            self.assertEqual([r["frame"] for r in res["frames"]], ["f0.png", "f1.png"])
            self.assertEqual(res["frames"][1]["fractions"]["plum"], 0.15)

            staged([((174, 115, 40), BOXES[0]), ((118, 123, 133), BOXES[1]),
                    ((71, 60, 55), BOXES[2])]).save(p / "settle.png")
            out, _ = cli("census", str(p / "settle.png"), "--json",
                         "--station", "S1=0,0,100,120", "--station", "S2=100,0,100,120",
                         "--station", "S3=200,0,100,120")
            res = json.loads(out)
            self.assertTrue(res["differ"])
            self.assertEqual(res["stations"][1]["mean"], [118.0, 123.0, 133.0])


if __name__ == "__main__":
    unittest.main()
