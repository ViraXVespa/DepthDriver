"""The smear painter (issue #864, Gap 1): a motion smear and ghost
afterimages for a sprite travelling an elliptical path, generalised from
the Video B production's hand-rolled spin painter.

Synthetic sprites are built in-test — flat squares of known colours on a
known ellipse — so the wake's side, its graduation, the ghosts' phases and
the palette discipline are all known exactly.
"""
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import smear
from depthdriver.imaging.cli import TOOLS

GOLD = (255, 186, 54)
RED = (160, 30, 30)
BLUE = (40, 60, 200)
CENTER = (70.0, 50.0)
RADII = (45.0, 25.0)
SIZE = (140, 100)


def sprite(size=10, colour=GOLD) -> Image.Image:
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[:] = (*colour, 255)
    return Image.fromarray(arr, "RGBA")


def two_colour_sprite() -> Image.Image:
    """10x10: the left 6 columns gold, the right 4 red — gold dominates."""
    arr = np.zeros((10, 10, 4), dtype=np.uint8)
    arr[:, :6] = (*GOLD, 255)
    arr[:, 6:] = (*RED, 255)
    return Image.fromarray(arr, "RGBA")


def px(im: Image.Image, x: float, y: float) -> tuple[int, int, int, int]:
    return im.getpixel((int(round(x)), int(round(y))))


def at_angle(angle: float) -> tuple[float, float]:
    return smear.path_point(CENTER, RADII, angle)


def frame(**kw):
    kw.setdefault("ghosts", 0)
    return smear.smear_frame(sprite(), CENTER, RADII, 0.0, size=SIZE, **kw)


class TrailingSide(unittest.TestCase):
    def test_the_wake_trails_behind_never_ahead(self):
        # Head at angle 0 (3 o'clock), travelling ccw (angles shrink): the
        # wake fills the +angle side, down and under; the -angle side the
        # sprite is travelling toward stays clear.
        out, _ = frame(direction=-1)
        self.assertGreater(px(out, *at_angle(90))[3], 0)     # below centre: in the wake
        self.assertEqual(px(out, *at_angle(-90))[3], 0)      # above centre: ahead, clear
        self.assertEqual(px(out, *at_angle(-20))[3], 0)      # just ahead of the head: clear
        self.assertEqual(px(out, *at_angle(180))[3], 0)      # past the tail (144 degrees): clear

    def test_cw_travel_mirrors_the_wake(self):
        out, _ = frame(direction=1)
        self.assertGreater(px(out, *at_angle(-90))[3], 0)
        self.assertEqual(px(out, *at_angle(90))[3], 0)


class Graduation(unittest.TestCase):
    def test_alpha_grows_toward_the_sprite(self):
        out, _ = frame(direction=-1)
        near_tail = px(out, *at_angle(130))[3]
        near_head = px(out, *at_angle(20))[3]
        self.assertLessEqual(near_tail, 80)
        self.assertGreaterEqual(near_head, 200)
        self.assertLess(near_tail, near_head)

    def test_thickness_grows_toward_the_sprite(self):
        out, _ = frame(direction=-1)
        arr = np.array(out)

        def extent(angle):
            x, y = at_angle(angle)
            col = arr[:, int(round(x)), 3]
            rows = np.nonzero(col > 0)[0]
            return rows.max() - rows.min() if len(rows) else 0

        # A near-vertical cut through the path: near the head (angle 20) the
        # band is near its 32px full thickness; near the tail (angle 130)
        # it is near its 9px start.
        self.assertGreaterEqual(extent(20), 22)
        self.assertLessEqual(extent(130), 18)
        self.assertGreater(extent(20), extent(130))


class Ghosts(unittest.TestCase):
    def test_ghosts_sit_at_earlier_phases_fading(self):
        # A short trail (30 degrees) and a wide ghost step leave the ghost
        # phases on clear ground, so each ghost's own alpha is read exactly.
        out, report = frame(direction=-1, trail=30.0, ghosts=3, ghost_step=40.0)
        self.assertEqual(px(out, *at_angle(40))[3], round(255 * 0.32))
        self.assertEqual(px(out, *at_angle(80))[3], round(255 * 0.16))
        self.assertEqual(px(out, *at_angle(120))[3], round(255 * 0.08))
        self.assertEqual(px(out, *at_angle(-40))[3], 0)  # ahead: no ghost
        self.assertEqual([g["alpha"] for g in report["ghosts"]], [0.32, 0.16, 0.08])

    def test_no_ghosts_when_zero(self):
        out, report = frame(direction=-1, trail=30.0, ghosts=0, ghost_step=40.0)
        self.assertEqual(px(out, *at_angle(40))[3], 0)
        self.assertEqual(report["ghosts"], [])


class Palette(unittest.TestCase):
    def test_the_band_is_one_flat_sprite_colour(self):
        # Along the wake, away from the head sprite, every pixel is the
        # dominant colour exactly — alpha is the only thing that graduates.
        out, report = smear.smear_frame(two_colour_sprite(), CENTER, RADII, 0.0,
                                        size=SIZE, ghosts=0)
        for angle in (40, 70, 100, 130):
            self.assertEqual(px(out, *at_angle(angle))[:3], GOLD)
        self.assertEqual(report["colour"], "#FFBA36")  # gold, the dominant colour

    def test_ghosts_carry_the_sprites_own_colours(self):
        # On clear ground a ghost is the sprite itself, faded: its gold
        # heart and red edge both read as the sprite's own colours.
        out, _ = smear.smear_frame(two_colour_sprite(), CENTER, RADII, 0.0,
                                   size=SIZE, trail=30.0, ghosts=1, ghost_step=40.0)
        gx, gy = at_angle(40)
        self.assertEqual(px(out, gx, gy)[:3], GOLD)
        self.assertEqual(px(out, gx + 3, gy)[:3], RED)

    def test_a_named_colour_replaces_the_dominant_one(self):
        out, report = smear.smear_frame(sprite(), CENTER, RADII, 0.0, size=SIZE,
                                        ghosts=0, colour=BLUE)
        band_px = px(out, *at_angle(90))
        self.assertEqual(band_px[:3], BLUE)
        self.assertEqual(report["colour"], "#283CC8")


class Refusals(unittest.TestCase):
    def test_a_clear_sprite_has_no_colour_to_smear(self):
        clear = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            smear.smear_frame(clear, CENTER, RADII, 0.0, size=SIZE)

    def test_bad_geometry_refuses_in_plain_words(self):
        with self.assertRaises(ValueError):
            smear.smear_frame(sprite(), CENTER, (0.0, 25.0), 0.0, size=SIZE)
        with self.assertRaises(ValueError):
            smear.smear_frame(sprite(), CENTER, RADII, 0.0, size=SIZE, trail=400.0)
        with self.assertRaises(ValueError):
            smear.smear_frame(sprite(), CENTER, RADII, 0.0, size=SIZE, direction=0)


class Registration(unittest.TestCase):
    def test_the_tool_is_registered(self):
        self.assertIn("smear", [name for _g, name, _h, _s, _r in TOOLS])


if __name__ == "__main__":
    unittest.main()
