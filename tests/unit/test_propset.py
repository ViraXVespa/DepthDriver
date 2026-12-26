"""The prop-set gate (issue #1107): every check proven on a planted
defect and on a clean set — a check that has never been seen failing
on a defect it names is unproven. The fixtures are drawn pieces in
the shapes of a real production set this gate was built for (a gold
spiked ball, a steel chain coil, a wooden handle with a magenta
end-cap), drawn fresh here at the same palette and proportions, so
the numbers below are this test's own."""
import unittest

from PIL import Image

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)
from tests.unit.propset_fixtures import (  # noqa: F401  (the fixture
    GOLD, GOLD_HI, MAG, SPEC, STEEL, STEEL_D, VSPEC, WOOD, assembled,
    assembled_vertical, clean_set, draw_ball, draw_chain, draw_handle,
)  # family stands in the sibling; the names resolve here as they stood)

from depthdriver.imaging import propset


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
