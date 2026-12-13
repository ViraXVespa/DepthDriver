"""The prop-set gate (issue #1107): every check proven on a planted
defect and on a clean set — a check that has never been seen failing
on a defect it names is unproven. The fixtures are drawn pieces in
the shapes of a real production set this gate was built for (a gold
spiked ball, a steel chain coil, a wooden handle with a magenta
end-cap), drawn fresh here at the same palette and proportions, so
the numbers below are this test's own."""
import math
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import propset

GOLD = (240, 138, 12)
GOLD_HI = (255, 181, 46)
STEEL = (155, 160, 172)
STEEL_D = (108, 113, 125)
WOOD = (104, 66, 40)
WOOD_D = (72, 44, 24)
MAG = (206, 42, 148)

# The declared stations are this test's own composite geometry (the
# row the `assembled` helper builds: ball, chain, handle left to
# right, their colour-claimed centroids at 0.14 / 0.58 / 0.92 of the
# whole's width).
SPEC = {"pieces": [
    {"name": "ball", "colour": GOLD, "area_share": 0.40, "station": 0.14},
    {"name": "chain", "colour": STEEL, "area_share": 0.23, "station": 0.58},
    {"name": "handle", "colour": WOOD, "accent": MAG, "accent_min": 0.05,
     "area_share": 0.37, "station": 0.92},
]}


def _up(im, k=5):
    return im.resize((im.width * k, im.height * k), Image.NEAREST)


def draw_ball(colour=GOLD, hi=GOLD_HI):
    im = Image.new("RGBA", (15, 15), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = 7
    r = 5
    for a in range(0, 360, 45):
        x1 = cx + (r - 1) * math.cos(math.radians(a))
        y1 = cy + (r - 1) * math.sin(math.radians(a))
        x2 = cx + (r + 2) * math.cos(math.radians(a))
        y2 = cy + (r + 2) * math.sin(math.radians(a))
        d.line([x1, y1, x2, y2], fill=colour + (255,), width=2)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=colour + (255,))
    d.ellipse([cx - r, cy - r, cx + 1, cy + 1], fill=hi + (255,))
    return _up(im)


def draw_chain(colour=STEEL, dark=STEEL_D, scale=1):
    im = Image.new("RGBA", (22 * scale, 12 * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    links = [(2, 6), (7, 7), (12, 6), (17, 7), (4, 3), (10, 4), (16, 3)]
    for i, (x, y) in enumerate(links):
        x, y = x * scale, y * scale
        c = (colour if i % 2 == 0 else dark) + (255,)
        d.ellipse([x, y, x + 5 * scale, y + 3 * scale], outline=c,
                  width=max(1, scale))
    return _up(im)


def draw_handle(cap=True):
    im = Image.new("RGBA", (8, 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([3, 6, 4, 49], fill=WOOD_D + (255,))
    d.rectangle([3, 6, 3, 49], fill=WOOD + (255,))
    if cap:
        d.rectangle([2, 0, 5, 6], fill=MAG + (255,))
    return _up(im)


def clean_set():
    return [draw_ball(), draw_chain(), draw_handle()]


def assembled(pieces, order=(0, 1, 2)):
    """The whole: the pieces in a row, in the given order."""
    gap = 20
    w = sum(pieces[i].width for i in order) + gap * (len(order) - 1)
    h = max(pieces[i].height for i in order)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for i in order:
        out.alpha_composite(pieces[i], (x, h - pieces[i].height))
        x += pieces[i].width + gap
    return out


# The declared stations for the column the `assembled_vertical`
# helper builds: ball, chain, handle top to bottom, their
# colour-claimed centroids at 0.08 / 0.31 / 0.68 of the whole's
# height. The area shares are the split set's own, unchanged.
VSPEC = {"pieces": [
    {"name": "ball", "colour": GOLD, "area_share": 0.40, "station": 0.08},
    {"name": "chain", "colour": STEEL, "area_share": 0.23, "station": 0.31},
    {"name": "handle", "colour": WOOD, "accent": MAG, "accent_min": 0.05,
     "area_share": 0.37, "station": 0.68},
]}


def assembled_vertical(pieces, order=(0, 1, 2)):
    """The whole, stood up: the pieces in a column, in the given order."""
    gap = 20
    w = max(pieces[i].width for i in order)
    h = sum(pieces[i].height for i in order) + gap * (len(order) - 1)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for i in order:
        out.alpha_composite(pieces[i], (0, y))
        y += pieces[i].height + gap
    return out


class CleanSet(unittest.TestCase):
    def test_the_clean_set_passes_split_and_whole(self):
        pieces = clean_set()
        res = propset.prop_set_report(pieces, SPEC, assembled=assembled(pieces))
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual([p["name"] for p in res["pieces"]],
                         ["ball", "chain", "handle"])
        for pair in res["pairs"]:
            self.assertGreaterEqual(pair["distance"], propset.SHAPE_MIN_DISTANCE)
        self.assertEqual(list(res["stations"]), ["ball", "chain", "handle"])

    def test_measurements_carry_the_numbers(self):
        res = propset.prop_set_report(clean_set(), SPEC)
        ball = res["pieces"][0]
        self.assertAlmostEqual(ball["aspect"], 1.0, places=2)
        self.assertGreater(ball["anchor_share"], 0.9)
        handle = res["pieces"][2]
        self.assertGreater(handle["accent_share"], 0.05)
        self.assertIsNotNone(res["note"])  # no whole picture was given


class ColourDefects(unittest.TestCase):
    def test_swapped_colours_fail_and_name_the_other_piece(self):
        pieces = [draw_ball(STEEL, STEEL_D), draw_chain(GOLD, GOLD_HI), draw_handle()]
        res = propset.prop_set_report(pieces, SPEC)
        self.assertFalse(res["ok"])
        self.assertIn("not its declared colour", res["message"])
        self.assertIn("reads as", res["message"])

    def test_missing_accent_fails(self):
        pieces = [draw_ball(), draw_chain(), draw_handle(cap=False)]
        res = propset.prop_set_report(pieces, SPEC)
        self.assertFalse(res["ok"])
        self.assertIn("missing its declared accent", res["message"])


class SilhouetteDefects(unittest.TestCase):
    def test_two_alike_silhouettes_fail_however_good_the_colours(self):
        pieces = [draw_ball(), draw_ball(STEEL, STEEL_D), draw_handle()]
        spec = {"pieces": [
            {"name": "ball", "colour": GOLD, "area_share": 0.40, "station": 0.14},
            {"name": "chain", "colour": STEEL, "area_share": 0.40, "station": 0.58},
            {"name": "handle", "colour": WOOD, "accent": MAG, "accent_min": 0.05,
             "area_share": 0.20, "station": 0.92},
        ]}
        res = propset.prop_set_report(pieces, spec)
        self.assertFalse(res["ok"])
        self.assertIn("too alike in silhouette", res["message"])


class StationDefects(unittest.TestCase):
    def test_an_area_share_outside_the_band_fails(self):
        pieces = [draw_ball(), draw_chain(scale=2), draw_handle()]
        res = propset.prop_set_report(pieces, SPEC)
        self.assertFalse(res["ok"])
        self.assertIn("of the set's area against a declared", res["message"])

    def test_the_whole_in_the_wrong_order_fails(self):
        pieces = clean_set()
        res = propset.prop_set_report(pieces, SPEC,
                                      assembled=assembled(pieces, order=(2, 1, 0)))
        self.assertFalse(res["ok"])
        self.assertIn("the declared order", res["message"])

    def test_a_piece_missing_from_the_whole_fails(self):
        pieces = clean_set()
        whole = assembled(pieces[:2], order=(0, 1))
        res = propset.prop_set_report(pieces, SPEC, assembled=whole)
        self.assertFalse(res["ok"])
        self.assertIn("missing", res["message"])


class VerticalWhole(unittest.TestCase):
    """The whole stood up: stations run along the silhouette's
    height, so the span they are divided by is the height too
    (issue #1706 — the span stayed the width, and a correct
    vertical whole's stations inflated past the band)."""

    def test_a_correct_vertical_whole_passes(self):
        pieces = clean_set()
        res = propset.prop_set_report(pieces, VSPEC,
                                      assembled=assembled_vertical(pieces))
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(list(res["stations"]), ["ball", "chain", "handle"])
        for station in res["stations"].values():
            self.assertLessEqual(station, 1.0)

    def test_the_vertical_whole_in_the_wrong_order_fails(self):
        pieces = clean_set()
        res = propset.prop_set_report(
            pieces, VSPEC,
            assembled=assembled_vertical(pieces, order=(2, 1, 0)))
        self.assertFalse(res["ok"])
        self.assertIn("the declared order", res["message"])


class ChainOp(unittest.TestCase):
    """The gate as a recipe chain op — the surface a generated set
    answers to after generate + snap."""

    def test_the_op_gates_the_set_it_is_handed(self):
        import json

        from depthdriver.ops import chains, core
        spec = json.dumps(SPEC)
        res = chains.run_chain([{"op": "prop-set", "spec": spec}],
                               clean_set(), core.Context())
        self.assertTrue(res.ok)
        swapped = [draw_ball(STEEL, STEEL_D), draw_chain(GOLD, GOLD_HI), draw_handle()]
        res = chains.run_chain([{"op": "prop-set", "spec": spec}],
                               swapped, core.Context())
        self.assertFalse(res.ok)


class SpecShape(unittest.TestCase):
    def test_a_spec_that_does_not_match_the_pictures_is_refused(self):
        with self.assertRaises(ValueError):
            propset.check_prop_set(clean_set(), {"pieces": SPEC["pieces"][:2]})

    def test_shares_that_do_not_add_to_one_are_refused(self):
        bad = {"pieces": [dict(p, area_share=0.9) for p in SPEC["pieces"]]}
        with self.assertRaises(ValueError):
            propset.check_prop_set(clean_set(), bad)

    def test_an_empty_piece_is_named_not_crashed(self):
        blank = Image.new("RGBA", (40, 40), (0, 0, 0, 0))
        res = propset.prop_set_report([blank, draw_chain(), draw_handle()], SPEC)
        self.assertFalse(res["ok"])
        self.assertIn("no silhouette", res["message"])


if __name__ == "__main__":
    unittest.main()
