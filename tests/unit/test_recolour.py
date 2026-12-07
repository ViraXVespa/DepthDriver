"""The described colour change, made exactly: the ask parser's
conservatism, the selective recolour's exactness (only the source
colour's pixels change, shading survives), the colour-word palettes the
variant's detection floor compares, and the structural signature that
tells an SD repaint from the other edit mechanisms."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.drivers import run as runner
from depthdriver.imaging import color, palette, recolour
from depthdriver.smoke import fixtures, verdicts


def _card(size: int = 256) -> Image.Image:
    with tempfile.TemporaryDirectory() as td:
        path = fixtures.card(Path(td) / "card.png", size)
        with Image.open(path) as im:
            return im.convert("RGBA")


def _centre(im: Image.Image, region: str) -> tuple[int, int, int]:
    fx, fy = fixtures.CARD_REGIONS[region][0]
    return im.convert("RGB").getpixel((int(fx * im.width), int(fy * im.height)))


class ParseTests(unittest.TestCase):
    def test_the_named_asks_parse(self):
        self.assertEqual(recolour.parse_colour_change(
            "Change the blue circle to a yellow circle."), ("blue", "yellow"))
        self.assertEqual(recolour.parse_colour_change(
            "Turn the red cloak blue."), ("red", "blue"))
        self.assertEqual(recolour.parse_colour_change(
            "Make the green background white."), ("green", "white"))
        self.assertEqual(recolour.parse_colour_change(
            "repaint the gray wall black"), ("grey", "black"))
        self.assertEqual(recolour.parse_colour_change(
            "Swap the purple gem for a pink one."), ("purple", "pink"))

    def test_anything_less_certain_does_not(self):
        for text in (
            "", "make it taller",                       # no colour words
            "Paint the fence white.",                   # no source colour
            "Make the circle yellow.",                  # the source is a shape, not a colour
            "Change the blue circle to a yellow circle on the green ground.",  # a third colour
            "Change the blue circle to yellow and the red square to purple.",  # two changes
            "Make a picture with a blue circle and a yellow triangle.",        # no change asked
            "The cloak is red and the sky is blue.",                            # no change verb
            "Change the blue circle to blue.",                                  # no change at all
        ):
            self.assertIsNone(recolour.parse_colour_change(text), text)

    def test_colour_words_in_names_what_the_words_name(self):
        self.assertEqual(recolour.colour_words_in("a gray wall, then a red door"),
                         ["grey", "red"])
        self.assertEqual(recolour.colour_words_in("no colours here"), [])


class RecolourTests(unittest.TestCase):
    def test_only_the_source_colour_changes(self):
        card = _card()
        out = recolour.recolour(card, "blue", "yellow")
        before = np.asarray(card, dtype=np.int16)
        after = np.asarray(out, dtype=np.int16)
        changed = np.abs(after - before).sum(axis=-1) > 0
        names = color.pixel_colour_names(np.asarray(card)[..., :3])
        # Every changed pixel was blue; every blue pixel changed; the
        # circle's centre now reads as the target colour.
        self.assertTrue(bool((names[changed] == "blue").all()))
        self.assertTrue(bool(changed[names == "blue"].all()))
        self.assertEqual(verdicts._colour_name(_centre(out, "circle")), "yellow")
        self.assertEqual(verdicts._colour_name(_centre(out, "square")), "red")
        self.assertEqual(verdicts._colour_name(_centre(out, "background")), "green")

    def test_shading_survives_a_chromatic_change(self):
        # A blue disc shaded from light to dark: the recolour rotates the
        # hue and keeps the value gradient, so the disc stays shaded.
        im = Image.new("RGBA", (64, 16), (255, 255, 255, 255))
        px = im.load()
        for x in range(64):
            v = 90 + x * 2  # a blue gradient, darker to lighter
            for y in range(16):
                px[x, y] = (30, 60, v, 255)
        out = recolour.recolour(im, "blue", "yellow")
        # imaging.color's hsv() normalises value by the picture's own max,
        # so the gradient is read off the raw pixels: a yellow pixel's
        # brightness is its red channel, which the rotation leaves
        # carrying the original blue channel's climb.
        values = [out.getpixel((x, 8))[0] for x in (4, 32, 60)]
        self.assertLess(values[0], values[1])
        self.assertLess(values[1], values[2])
        self.assertEqual(verdicts._colour_name(out.getpixel((32, 8))[:3]), "yellow")

    def test_achromatic_targets(self):
        card = _card()
        white = recolour.recolour(card, "green", "white")
        self.assertEqual(verdicts._colour_name(_centre(white, "background")), "grey")
        shares = palette.colour_shares(white)
        self.assertGreater(shares.get("white", 0.0), 0.4)
        black = recolour.recolour(card, "green", "black")
        self.assertGreater(palette.colour_shares(black).get("black", 0.0), 0.4)

    def test_an_achromatic_source_takes_the_colour(self):
        im = Image.new("RGBA", (32, 32), (240, 240, 240, 255))
        out = recolour.recolour(im, "white", "red")
        self.assertEqual(verdicts._colour_name(out.getpixel((16, 16))[:3]), "red")

    def test_a_colour_the_picture_has_not_got_is_refused(self):
        with self.assertRaises(ValueError):
            recolour.recolour(_card(), "cyan", "red")

    def test_clear_pixels_never_change(self):
        im = Image.new("RGBA", (16, 16), (32, 88, 232, 255))
        px = im.load()
        for x in range(8, 16):
            for y in range(16):
                px[x, y] = (32, 88, 232, 0)
        out = recolour.recolour(im, "blue", "yellow")
        self.assertTrue(bool((np.asarray(out)[:, 8:] == np.asarray(im)[:, 8:]).all()))
        self.assertFalse(bool((np.asarray(out)[:, :8] == np.asarray(im)[:, :8]).all()))


class PaletteTests(unittest.TestCase):
    def test_the_card_palette_names_its_colours(self):
        shares = palette.colour_shares(_card())
        self.assertEqual(set(shares), {"red", "blue", "yellow", "purple", "green"})
        self.assertAlmostEqual(sum(shares.values()), 1.0, places=2)
        self.assertGreater(shares["green"], shares["red"])

    def test_a_recolour_moves_the_palette_by_the_region(self):
        card = _card()
        out = recolour.recolour(card, "blue", "yellow")
        before, after = palette.colour_shares(card), palette.colour_shares(out)
        self.assertAlmostEqual(palette.share_delta(before, after), before["blue"], places=2)
        self.assertAlmostEqual(after["yellow"], before["yellow"] + before["blue"], places=2)

    def test_a_picture_against_itself_does_not_move(self):
        shares = palette.colour_shares(_card())
        self.assertEqual(palette.share_delta(shares, shares), 0.0)


class SignatureTests(unittest.TestCase):
    def test_the_three_sd_repaints_and_no_other_edit_workflow(self):
        from depthdriver.core import catalog

        edits = {w["id"]: w for w in catalog.workflows()
                 if (w.get("kind") or "").endswith("edit") or w["id"].endswith("-edit")}
        self.assertGreaterEqual(len(edits), 8)
        for wid, w in edits.items():
            self.assertEqual(runner.is_sd_repaint(w), wid in {"sdxl-edit", "sd15-edit", "sd3-edit"}, wid)

    def test_an_unsaved_workflow_is_not_a_repaint(self):
        self.assertFalse(runner.is_sd_repaint({"id": "x", "file": None}))
        self.assertFalse(runner.is_sd_repaint({"id": "x", "file": "no-such-file.json"}))


if __name__ == "__main__":
    unittest.main()
