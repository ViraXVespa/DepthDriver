"""The grow painter (issue #864, Gap 3): growth moments for sprite
animation, generalised from the Video B production's hand-rolled
stage-up painter — a structure scaling in from its seam, or revealed
by a front sweeping out from the seam, under a glow that peaks
mid-growth and settles as the growth completes.

Synthetic pictures are built in-test — a flat gold structure with a red
marker on its seam, over a transparent base — so the start state, the
completion, the seam's registration and the glow's envelope are all
known exactly.
"""
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import grow
from depthdriver.imaging.cli import TOOLS

GOLD = (255, 186, 54)
RED = (200, 40, 40)
BASE_SIZE = (160, 120)
AT = (40.0, 30.0)
NO_GLOW = {"glow_peak": 0.0, "glow_floor": 0.0}


def structure() -> Image.Image:
    """40x30 of solid gold, with a red 3x3 marker centred on (20, 15)."""
    arr = np.zeros((30, 40, 4), dtype=np.uint8)
    arr[:] = (*GOLD, 255)
    arr[14:17, 19:22] = (*RED, 255)
    return Image.fromarray(arr, "RGBA")


def base() -> Image.Image:
    return Image.new("RGBA", BASE_SIZE, (0, 0, 0, 0))


def frame(t, **kw):
    kw.setdefault("seam", (20.0, 15.0))
    kw.update(NO_GLOW)
    return grow.grow_frame(base(), structure(), at=AT, t=t, **kw)


def mass(im: Image.Image) -> int:
    return int((np.array(im)[..., 3] > 0).sum())


def bottom_row(im: Image.Image) -> int:
    rows = np.nonzero(np.array(im)[..., 3] > 0)[0]
    return int(rows.max())


class StartAndCompletion(unittest.TestCase):
    def test_frame_zero_is_the_starting_scale_and_no_more(self):
        out, report = frame(0.0)
        self.assertEqual(report["scale"], grow.FROM_SCALE)
        full = mass(frame(1.0)[0])
        start = mass(out)
        self.assertGreater(start, 0)
        # A uniform scale s covers about s^2 of the full footprint.
        self.assertLess(start, full * grow.FROM_SCALE ** 2 * 1.6)

    def test_the_final_frame_is_the_structure_at_its_true_pixels(self):
        out, _ = frame(1.0)
        expected = base()
        expected.alpha_composite(structure(), (int(AT[0]), int(AT[1])))
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))
        self.assertEqual(out.getpixel((60, 45)), (*RED, 255))  # the seam marker, home
        self.assertEqual(out.getpixel((45, 35)), (*GOLD, 255))

    def test_reveal_frame_zero_shows_only_the_root(self):
        # The seam on the structure's right edge: nothing stands behind
        # it, so the first frame is the base alone.
        out, report = grow.grow_frame(base(), structure(), at=AT, seam=(40.0, 15.0),
                                      t=0.0, mode="reveal", **NO_GLOW)
        self.assertEqual(mass(out), 0)
        self.assertEqual(report["front"], 40.0)

    def test_reveal_completion_is_the_whole_structure(self):
        out, _ = grow.grow_frame(base(), structure(), at=AT, seam=(40.0, 15.0),
                                 t=1.0, mode="reveal", **NO_GLOW)
        expected = base()
        expected.alpha_composite(structure(), (int(AT[0]), int(AT[1])))
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))


class MonotonicGrowth(unittest.TestCase):
    def test_scale_grows_monotonically_from_the_seam(self):
        masses = [mass(frame(t)[0]) for t in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)]
        self.assertTrue(all(a < b for a, b in zip(masses, masses[1:])), masses)

    def test_reveal_grows_monotonically(self):
        masses = []
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            out, _ = grow.grow_frame(base(), structure(), at=AT, seam=(40.0, 15.0),
                                     t=t, mode="reveal", **NO_GLOW)
            masses.append(mass(out))
        self.assertTrue(all(a < b for a, b in zip(masses, masses[1:])), masses)

    def test_the_easing_names_its_curve(self):
        self.assertEqual(grow.ease("linear", 0.5), 0.5)
        self.assertAlmostEqual(grow.ease("smooth", 0.5), 0.5)
        self.assertLess(grow.ease("smooth", 0.25), 0.25)
        self.assertLess(grow.ease("in", 0.5), 0.5)
        self.assertGreater(grow.ease("out", 0.5), 0.5)


class SeamRegistration(unittest.TestCase):
    def test_the_seam_marker_never_leaves_its_canvas_point(self):
        # The marker sits on the seam (structure (20, 15) -> canvas
        # (60, 45)); at every stage of the growth it reads within a
        # pixel of that point.
        for t in (0.0, 0.3, 0.6, 1.0):
            out, _ = frame(t)
            arr = np.array(out)
            hits = np.argwhere((arr[..., :3] == RED).all(axis=2) & (arr[..., 3] > 0))
            self.assertGreater(len(hits), 0, f"t={t}")
            ys, xs = hits[:, 0], hits[:, 1]
            self.assertLessEqual(abs(int(xs.mean()) - 60), 1, f"t={t}")
            self.assertLessEqual(abs(int(ys.mean()) - 45), 1, f"t={t}")

    def test_the_base_line_does_not_drift(self):
        # Grown from its bottom-centre seam, the structure's lowest
        # opaque row is the same canvas row at every stage.
        rows = []
        for t in (0.0, 0.25, 0.5, 0.75, 1.0):
            out, _ = grow.grow_frame(base(), structure(), at=AT, seam=(20.0, 30.0),
                                     t=t, **NO_GLOW)
            rows.append(bottom_row(out))
        self.assertLessEqual(max(rows) - min(rows), 1, rows)
        self.assertEqual(rows[-1], int(AT[1]) + 29)


class Glow(unittest.TestCase):
    def _halo_alpha(self, t):
        """The glow's alpha 30px above its centre, over clear base —
        only the glow disc reaches there. Reveal mode, a wide
        structure, a big disc."""
        wide = Image.new("RGBA", (100, 20), (*GOLD, 255))
        out, report = grow.grow_frame(Image.new("RGBA", (200, 120), (0, 0, 0, 0)),
                                      wide, at=(20.0, 40.0), seam=(100.0, 10.0), t=t,
                                      mode="reveal", glow_size=120)
        cx, cy = report["glow"]["at"]
        return out.getpixel((int(round(cx)), int(round(cy)) - 30))[3], report

    def test_the_envelope_peaks_mid_growth_and_settles(self):
        start, _ = self._halo_alpha(0.0)
        mid, report = self._halo_alpha(0.5)
        end, _ = self._halo_alpha(1.0)
        self.assertGreater(mid, start)
        self.assertLess(end, mid)
        self.assertAlmostEqual(start, end, delta=4)
        self.assertEqual(report["glow"]["strength"], grow.GLOW_PEAK)

    def test_the_glow_is_the_structures_own_colour(self):
        _, report = self._halo_alpha(0.5)
        self.assertEqual(report["glow"]["colour"], "#FFBA36")  # gold, the dominant colour
        out, report = grow.grow_frame(base(), structure(), at=AT, seam=(20.0, 15.0), t=0.5,
                                      glow_size=90)
        cx, cy = report["glow"]["at"]
        halo = out.getpixel((int(round(cx)), int(round(cy)) - 25))
        self.assertGreater(halo[3], 0)
        self.assertEqual(halo[:3], GOLD)

    def test_no_glow_when_both_strengths_are_zero(self):
        out, report = frame(0.5)
        self.assertIsNone(report["glow"])
        expected, _ = grow.grow_frame(base(), structure(), at=AT, seam=(20.0, 15.0),
                                      t=0.5, **NO_GLOW)
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))


class Refusals(unittest.TestCase):
    def test_progress_outside_the_growth_refuses(self):
        with self.assertRaises(ValueError):
            frame(1.5)
        with self.assertRaises(ValueError):
            frame(-0.1)

    def test_unknown_shapes_refuse_in_plain_words(self):
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), structure(), t=0.5, mode="spin")
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), structure(), t=0.5, easing="bounce")
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), structure(), t=0.5, direction="sideways")

    def test_a_clear_structure_has_nothing_to_grow(self):
        clear = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), clear, t=0.5)

    def test_the_seam_must_be_a_point_of_the_structure(self):
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), structure(), seam=(99.0, 15.0), t=0.5)

    def test_a_starting_scale_of_one_leaves_nothing_to_grow(self):
        with self.assertRaises(ValueError):
            grow.grow_frame(base(), structure(), t=0.5, from_scale=1.0)


class Registration(unittest.TestCase):
    def test_the_tool_is_registered(self):
        self.assertIn("grow", [name for _g, name, _h, _s, _r in TOOLS])


if __name__ == "__main__":
    unittest.main()
