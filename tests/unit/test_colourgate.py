"""The colour gate and correction (issue #1112): every check proven
on a planted defect and on a clean sprite — a gate that has never
been seen failing on a miss it names is unproven. The fixtures are
drawn figures whose locked colours land on canon, drift in hue,
balloon in value, sit across the 0/360 seam, or are absent. The
planted cases behind the module are real ones (a subject's orbs
arriving magenta-pink against canon deep red at 352 degrees; a
family's coat shipped ~2.2x brighter than its dark-plum canon);
they are transcribed here as drawn shapes, the way the marker tests
transcribe their production sprite."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import colourgate

# Canon deep red at 352 degrees, the production canon; the orb's
# selection window spans the seam so both the canon red and a
# magenta-pink drift fall inside it.
ORB = {"name": "orb",
       "select": {"hue": [[300.0, 360.0], [0.0, 14.0]],
                  "sat": [0.42, 1.0], "val": [0.22, 1.0]},
       "canon": {"hue": 352.0, "sat": 0.84, "val": 0.80}}
ROBE = {"name": "robe", "select": "purple",
        "canon": {"hue": 281.0, "sat": 0.71, "val": 0.55}}
SPEC = [ORB, ROBE]

DEEP_RED = (205, 32, 44)       # hue ~355.8: on canon, across the seam
MAGENTA = (230, 40, 180)       # hue ~315.8: the planted hue drift
SEAM_RED = (220, 38, 30)       # hue ~2.5: canon read the short way round
PLUM = (110, 40, 140)          # the robe on canon
BRIGHT_PLUM = (200, 120, 235)  # the same robe ~1.7x too bright in value


def _sprite(orb=DEEP_RED, robe=PLUM):
    """A robed figure on transparency with a chest orb; pass
    orb=None to leave the locked colour out entirely."""
    im = Image.new("RGBA", (100, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 90, 80, 199], fill=robe + (255,))
    if orb is not None:
        d.ellipse([44, 60, 56, 72], fill=orb + (255,))
    return im


class Gate(unittest.TestCase):
    def test_clean_sprite_passes_with_numbers(self):
        rep = colourgate.colours_report(_sprite(), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        orb, robe = rep["assignments"]
        self.assertAlmostEqual(orb["measured"]["hue"], 355.8, delta=1.5)
        self.assertAlmostEqual(orb["deltas"]["hue"], 3.8, delta=1.5)
        self.assertAlmostEqual(robe["measured"]["val"], 0.549, delta=0.01)
        self.assertTrue(rep["notProven"])

    def test_planted_hue_drift_fails_and_names_the_delta(self):
        rep = colourgate.colours_report(_sprite(orb=MAGENTA), SPEC)
        self.assertFalse(rep["ok"])
        orb, robe = rep["assignments"]
        self.assertFalse(orb["ok"])
        self.assertTrue(robe["ok"])
        self.assertAlmostEqual(orb["deltas"]["hue"], -36.2, delta=2.0)
        self.assertIn("orb", rep["message"])
        self.assertIn("hue measures", orb["problem"])
        note = colourgate.check_colours(_sprite(orb=MAGENTA), SPEC)["note"]
        self.assertEqual(note, "first failing assignment: orb")

    def test_planted_value_gap_fails_with_the_ratio(self):
        rep = colourgate.colours_report(_sprite(robe=BRIGHT_PLUM), SPEC)
        self.assertFalse(rep["ok"])
        robe = rep["assignments"][1]
        self.assertFalse(robe["ok"])
        self.assertAlmostEqual(robe["deltas"]["val"], 0.373, delta=0.01)
        self.assertIn("1.68x the canon's brightness", robe["problem"])

    def test_absent_colour_fails_as_absent(self):
        rep = colourgate.colours_report(_sprite(orb=None), SPEC)
        self.assertFalse(rep["ok"])
        orb = rep["assignments"][0]
        self.assertFalse(orb["ok"])
        self.assertIn("not present to measure", orb["problem"])
        self.assertEqual(orb["measured"]["pixels"], 0)

    def test_region_without_the_colour_reads_absent(self):
        spec = [dict(ORB, region={"x": [0.0, 0.25], "y": [0.0, 0.25]})]
        rep = colourgate.colours_report(_sprite(), spec)
        self.assertFalse(rep["ok"])
        self.assertIn("not present to measure", rep["assignments"][0]["problem"])

    def test_empty_picture_fails_plainly(self):
        rep = colourgate.colours_report(
            Image.new("RGBA", (40, 40), (0, 0, 0, 0)), SPEC)
        self.assertFalse(rep["ok"])
        self.assertIn("no figure", rep["message"])


class HueWrap(unittest.TestCase):
    def test_pixels_across_the_seam_measure_degrees_not_the_long_way(self):
        """Canon sits at 352; the drawn red sits at ~2.5 degrees.
        The circular read is ~10 degrees out and passes the default
        band; an arithmetic read would call it ~350 degrees out."""
        rep = colourgate.colours_report(_sprite(orb=SEAM_RED), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        orb = rep["assignments"][0]
        self.assertAlmostEqual(orb["measured"]["hue"], 2.5, delta=1.5)
        self.assertAlmostEqual(orb["deltas"]["hue"], 10.5, delta=1.5)

    def test_correction_takes_the_short_way_below_the_seam(self):
        """Pixels at 340 degrees against canon 352 under a tight
        band: the correction rotates +12 degrees, not -348."""
        spec = [dict(ORB, band={"hue": 8.0, "sat": 0.10, "val": 0.08})]
        im = _sprite(orb=(204, 33, 90))  # hue 340.0, sat 0.838, val 0.80
        before = colourgate.colours_report(im, spec)
        self.assertFalse(before["ok"])
        self.assertAlmostEqual(before["assignments"][0]["deltas"]["hue"],
                               -12.0, delta=1.5)
        out, rep = colourgate.correct_colours(im, spec)
        self.assertTrue(rep["ok"], rep["message"])
        shift = rep["corrections"][0]["shifts"]["hue_degrees"]
        self.assertAlmostEqual(shift, 12.0, delta=1.5)

    def test_correction_wraps_down_through_the_seam(self):
        """Pixels at ~2.5 degrees against canon 352 under a tight
        band: the correction rotates -10.5 degrees, wrapping the
        selection's hues down through 0 onto 352."""
        spec = [dict(ORB, band={"hue": 8.0, "sat": 0.10, "val": 0.08})]
        before = colourgate.colours_report(_sprite(orb=SEAM_RED), spec)
        self.assertFalse(before["ok"])
        out, rep = colourgate.correct_colours(_sprite(orb=SEAM_RED), spec)
        self.assertTrue(rep["ok"], rep["message"])
        shift = rep["corrections"][0]["shifts"]["hue_degrees"]
        self.assertAlmostEqual(shift, -10.5, delta=1.5)
        after_hue = rep["after"][0]["measured"]["hue"]
        self.assertAlmostEqual(after_hue, 352.0, delta=2.0)


class Correction(unittest.TestCase):
    def test_hue_drift_is_corrected_and_regated(self):
        out, rep = colourgate.correct_colours(_sprite(orb=MAGENTA), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        corr = rep["corrections"][0]
        self.assertTrue(corr["applied"])
        self.assertAlmostEqual(corr["shifts"]["hue_degrees"], 36.2,
                               delta=2.0)
        after = rep["after"][0]
        self.assertTrue(after["ok"])
        self.assertAlmostEqual(after["deltas"]["hue"], 0.0, delta=2.0)
        # the corrected picture itself passes the gate standalone
        self.assertTrue(colourgate.check_colours(out, SPEC)["ok"])

    def test_value_gap_is_scaled_down_to_canon(self):
        out, rep = colourgate.correct_colours(_sprite(robe=BRIGHT_PLUM), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        corr = rep["corrections"][1]
        self.assertTrue(corr["applied"])
        self.assertAlmostEqual(corr["shifts"]["val_ratio"], 0.597,
                               delta=0.02)
        self.assertTrue(rep["after"][1]["ok"])

    def test_absent_colour_is_reported_uncorrected_never_invented(self):
        out, rep = colourgate.correct_colours(_sprite(orb=None), SPEC)
        self.assertFalse(rep["ok"])
        corr = rep["corrections"][0]
        self.assertFalse(corr["applied"])
        self.assertIn("not present to measure", corr["reason"])
        # and the robe, already on canon, is untouched
        robe = rep["corrections"][1]
        self.assertFalse(robe["applied"])
        self.assertEqual(robe["shifts"], {})
        self.assertIn("already inside its band", robe["reason"])

    def test_clean_sprite_is_untouched(self):
        out, rep = colourgate.correct_colours(_sprite(), SPEC)
        self.assertTrue(rep["ok"], rep["message"])
        self.assertTrue(all(not c["applied"] for c in rep["corrections"]))


class SpecLoading(unittest.TestCase):
    def test_subject_record_homes(self):
        doc = {"id": "x", "colours": SPEC}
        self.assertEqual(colourgate.colours_from_subject(doc)[0]["name"], "orb")
        doc = {"facets": {"colours": SPEC}}
        self.assertEqual(colourgate.colours_from_subject(doc)[0]["name"], "orb")
        doc = {"facets": {"colours": {"colours": SPEC}}}
        self.assertEqual(colourgate.colours_from_subject(doc)[0]["name"], "orb")
        doc = {"sections": {"colours": {"data": {"colours": SPEC}}}}
        self.assertEqual(colourgate.colours_from_subject(doc)[0]["name"], "orb")
        self.assertIsNone(colourgate.colours_from_subject({"id": "x"}))

    def test_load_spec_shapes(self):
        self.assertEqual(colourgate.load_spec(SPEC)[1]["name"], "robe")
        self.assertEqual(colourgate.load_spec({"colours": SPEC})[0]["name"],
                         "orb")
        with self.assertRaises(ValueError):
            colourgate.load_spec({"id": "nothing here"})

    def test_malformed_specs_raise_plain_words(self):
        for bad in ([], [{"select": "red", "canon": {"hue": 352}}],
                    [{"name": "x", "canon": {"hue": 352}}],
                    [{"name": "x", "select": "red"}],
                    [{"name": "x", "select": "red", "canon": {}}],
                    [{"name": "x", "select": "red", "canon": {"hue": 360}}],
                    [{"name": "x", "select": "red", "canon": {"sat": 1.5}}],
                    [{"name": "x", "select": "red", "canon": {"hue": 352},
                      "band": {"hue": 0}}]):
            with self.assertRaises(ValueError):
                colourgate.validate_colours(bad)

    def test_unknown_colour_raises(self):
        spec = [{"name": "x", "select": "octarine", "canon": {"hue": 352}}]
        with self.assertRaises(ValueError):
            colourgate.check_colours(_sprite(), spec)


def _speck_sprite(n_px):
    """The robe alone, with n_px of the orb's deep red sprinkled on
    it — the locked colour at speck scale, on canon, so only the
    presence floor can refuse it."""
    im = _sprite(orb=None)
    d = ImageDraw.Draw(im)
    left = n_px // 2
    d.rectangle([30, 100, 30 + left - 1, 100], fill=DEEP_RED + (255,))
    d.rectangle([30, 101, 30 + (n_px - left) - 1, 101],
                fill=DEEP_RED + (255,))
    return im


class PresenceFloor(unittest.TestCase):
    """Issue #1717: the old floor (0.0002 of the figure) let ~2 px
    of a locked colour read as present and pass on their median.
    The floor is now the face register's feature share (0.0015)
    plus the pose gate's absolute leg (under 8 px there is no
    colour to take a median of)."""

    def test_two_pixels_of_the_locked_colour_read_absent(self):
        rep = colourgate.colours_report(_speck_sprite(2), [ORB])
        orb = rep["assignments"][0]
        self.assertFalse(rep["ok"])
        self.assertFalse(orb["ok"])
        self.assertEqual(orb["measured"]["pixels"], 2)
        self.assertIn("not present to measure", orb["problem"])

    def test_the_share_leg_binds_above_the_pixel_leg(self):
        # 10 px is past the 8 px leg but under 0.15% of the figure.
        rep = colourgate.colours_report(_speck_sprite(10), [ORB])
        orb = rep["assignments"][0]
        self.assertFalse(orb["ok"])
        self.assertEqual(orb["measured"]["pixels"], 10)
        self.assertEqual(orb["measured"]["floor_share"], 0.0015)
        self.assertIn("not present to measure", orb["problem"])

    def test_the_pixel_leg_binds_on_a_small_figure(self):
        # A 400 px figure: 5 px is 1.25% of it — past the share
        # floor — but under 8 px there is no median to take.
        im = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([2, 2, 21, 21], fill=PLUM + (255,))
        d.rectangle([4, 4, 8, 4], fill=DEEP_RED + (255,))
        rep = colourgate.colours_report(im, [ORB])
        orb = rep["assignments"][0]
        self.assertFalse(orb["ok"])
        self.assertEqual(orb["measured"]["pixels"], 5)
        self.assertEqual(orb["measured"]["floor_share"], 0.02)
        # and exactly 8 px on the same figure is present, and lands
        d.rectangle([4, 5, 6, 5], fill=DEEP_RED + (255,))
        rep = colourgate.colours_report(im, [ORB])
        self.assertTrue(rep["ok"], rep["message"])

    def test_a_declared_floor_still_binds(self):
        spec = [dict(ORB, min_share=0.05)]
        rep = colourgate.colours_report(_sprite(), spec)
        orb = rep["assignments"][0]
        self.assertFalse(orb["ok"])
        self.assertIn("not present to measure", orb["problem"])

    def test_the_production_feature_sits_well_over_the_floor(self):
        rep = colourgate.colours_report(_sprite(), [ORB])
        orb = rep["assignments"][0]
        self.assertTrue(orb["ok"], rep["message"])
        self.assertGreater(orb["measured"]["share"], 0.015)

    def test_a_speck_is_reported_uncorrected_never_invented(self):
        out, rep = colourgate.correct_colours(_speck_sprite(2), [ORB])
        self.assertFalse(rep["ok"])
        corr = rep["corrections"][0]
        self.assertFalse(corr["applied"])
        self.assertIn("not present to measure", corr["reason"])


if __name__ == "__main__":
    unittest.main()
