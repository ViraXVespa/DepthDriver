"""The style gate (issue #1113): a generated picture checked against
a locked style profile on the picture as generated. Every measure
proven on a planted defect and on a faithful picture — a gate that
has never been seen failing on the drift it names is unproven. The
fixtures are drawn: a faithful sprite built on its grid in flat
locked colours, and the three drifts planted one at a time (too
many colours on the grid's own geometry, a smooth gradient the
grid cannot hold, a flat region in a colour the palette never
locked). The planted case behind the module is a real one (the
production findings log's observation #7: generator rounds drifting
toward detailed illustration, homogenised by the mandatory finish);
it is transcribed here as drawn shapes, the way the marker tests
transcribe their production sprite."""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import stylegate

CELL = 8
CANVAS = 64  # 8x8 cells of 8 px

RED = (168, 32, 40)
BROWN = (96, 58, 36)
TAN = (196, 158, 110)
DARK = (30, 26, 34)
BONE = (232, 224, 208)
GOLD = (216, 164, 48)
PALETTE = [RED, BROWN, TAN, DARK, BONE, GOLD]

PROFILE = {"grid": [8, 8], "palette_cap": 24, "palette": PALETTE}


def _cells(paint):
    """A 64x64 picture painted cell by cell: paint(cx, cy) -> colour
    or None (clear). Every figure cell is fully covered, so the
    finish's majority vote reproduces the picture exactly."""
    im = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for cy in range(8):
        for cx in range(8):
            colour = paint(cx, cy)
            if colour is not None:
                d.rectangle([cx * CELL, cy * CELL, (cx + 1) * CELL - 1,
                             (cy + 1) * CELL - 1], fill=colour + (255,))
    return im


def _faithful():
    """A robed figure on its grid in locked colours."""
    def paint(cx, cy):
        if cy == 0 and 3 <= cx <= 4:
            return BONE
        if 1 <= cy <= 2 and 2 <= cx <= 5:
            return RED if cx == 3 else DARK
        if 3 <= cy <= 7 and 1 <= cx <= 6:
            return BROWN
        return None
    return _cells(paint)


def _many_colours():
    """Forty flat colours on the grid's own geometry: the colour
    measure alone must fail — nothing here is finer than a cell."""
    colours = [(i * 37 % 256, i * 91 % 256, i * 53 % 256) for i in range(40)]
    return _cells(lambda cx, cy: colours[(cy * 8 + cx) % 40]
                  if 1 <= cx <= 6 and 1 <= cy <= 6 else None)


def _gradient():
    """A smooth gradient figure: detail the grid cannot hold."""
    arr = np.zeros((CANVAS, CANVAS, 4), dtype=np.uint8)
    for x in range(CANVAS):
        arr[:, x] = (x * 4, 60, 200 - x * 2, 255)
    return Image.fromarray(arr, "RGBA")


def _off_palette():
    """Faithful geometry, but a third of the figure wears a green
    the palette never locked."""
    green = (20, 200, 60)

    def paint(cx, cy):
        base = _faithful_pixel(cx, cy)
        if base is not None and cy >= 5:
            return green
        return base
    return _cells(paint)


def _faithful_pixel(cx, cy):
    if cy == 0 and 3 <= cx <= 4:
        return BONE
    if 1 <= cy <= 2 and 2 <= cx <= 5:
        return RED if cx == 3 else DARK
    if 3 <= cy <= 7 and 1 <= cx <= 6:
        return BROWN
    return None


class StyleGateTests(unittest.TestCase):
    def test_faithful_picture_passes_every_measure(self):
        report = stylegate.style_report(_faithful(), PROFILE)
        self.assertTrue(report["ok"], report["message"])
        m = report["measurements"]
        self.assertEqual(m["effective_colours"], 4)
        self.assertEqual(m["detail_loss"], 0.0)
        self.assertEqual(m["off_palette"], 0.0)

    def test_many_flat_colours_fail_the_cap_alone(self):
        report = stylegate.style_report(_many_colours(),
                                        {"grid": [8, 8], "palette_cap": 24})
        self.assertFalse(report["ok"])
        check = stylegate.check_style(_many_colours(),
                                      {"grid": [8, 8], "palette_cap": 24})
        self.assertEqual(len(check["problems"]), 1)
        self.assertIn("effective colours", check["problems"][0])
        self.assertEqual(check["measurements"]["detail_loss"], 0.0)

    def test_gradient_fails_colours_and_detail(self):
        check = stylegate.check_style(_gradient(), PROFILE)
        self.assertFalse(check["ok"])
        words = " ".join(check["problems"])
        self.assertIn("effective colours", words)
        self.assertIn("does not survive", words)
        self.assertGreater(check["measurements"]["detail_loss"], 0.20)

    def test_off_palette_region_fails_the_palette_alone(self):
        check = stylegate.check_style(_off_palette(), PROFILE)
        self.assertFalse(check["ok"])
        self.assertEqual(len(check["problems"]), 1)
        self.assertIn("off the locked palette", check["problems"][0])
        self.assertGreater(check["measurements"]["off_palette"], 0.10)

    def test_no_figure_fails_plainly(self):
        empty = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
        check = stylegate.check_style(empty, PROFILE)
        self.assertFalse(check["ok"])
        self.assertIn("no figure", check["note"])

    def test_profile_derived_from_refs_gates_the_drift(self):
        prof = stylegate.profile_from_refs([_faithful(), _faithful()],
                                           grid=[8, 8])
        self.assertEqual(prof["palette_cap"], 4)
        self.assertIn(RED, prof["palette"])
        self.assertTrue(stylegate.check_style(_faithful(), prof)["ok"])
        self.assertFalse(stylegate.check_style(_gradient(), prof)["ok"])

    def test_derived_cap_never_fails_its_own_reference(self):
        # A reference's minor colours sit outside the shared palette;
        # the cap is set from the references' own effective counts,
        # so a reference passes the cap its derivation set.
        ref = _off_palette()  # the faithful figure plus one extra colour
        prof = stylegate.profile_from_refs([ref], grid=[8, 8])
        check = stylegate.check_style(ref, prof)
        self.assertNotIn("effective colours", " ".join(check["problems"]))

    def test_conditioning_names_the_lock(self):
        terms = stylegate.conditioning(PROFILE)
        self.assertIn("8x8", terms["prompt"])
        self.assertIn("24 colours", terms["prompt"])
        self.assertIn("#A82028", terms["prompt"])
        self.assertIn("detailed illustration", terms["negative"])

    def test_profile_from_lock_reads_a_hex_palette(self):
        prof = stylegate.profile_from_lock(
            {"palette": "#a82028, #603a24"}, grid=[256, 144])
        self.assertEqual(prof["palette"], [RED, BROWN])
        self.assertEqual(prof["palette_cap"], 2)

    def test_profile_from_lock_file_palette_locks_grid_and_cap_alone(self):
        prof = stylegate.profile_from_lock(
            {"palette": "palettes/game.gpl"}, grid=[256, 144],
            palette_cap=24)
        self.assertEqual(prof["palette"], [])
        self.assertEqual(prof["palette_cap"], 24)

    def test_load_spec_shapes(self):
        bare = stylegate.load_spec({"grid": [8, 8], "palette_cap": 24})
        self.assertEqual(bare["grid"], [8, 8])
        wrapped = stylegate.load_spec({"style": {"grid": [8, 8],
                                                 "palette_cap": 24}})
        self.assertEqual(wrapped["palette_cap"], 24)
        record = {"facets": {"style": {"grid": [16, 16],
                                       "palette_cap": 12}}}
        self.assertEqual(stylegate.load_spec(record)["grid"], [16, 16])

    def test_validation_refusals(self):
        for bad in ({"palette_cap": 24},
                    {"grid": [0, 8], "palette_cap": 24},
                    {"grid": [8, 8], "palette_cap": 0},
                    {"grid": [8, 8], "palette_cap": 24,
                     "palette": ["not-a-colour"]},
                    {"grid": [8, 8], "palette_cap": 24,
                     "max_detail_loss": 1.5}):
            with self.assertRaises(ValueError, msg=str(bad)):
                stylegate.validate_profile(bad)


if __name__ == "__main__":
    unittest.main()
