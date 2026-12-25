"""The tween painter (issue #864, Gap 2): per-layer tweening for sprite
animation, generalised from the Video B production's hand-rolled layer
tweens — positions lerped between keyed stations on named easing
curves, the step-bob arcing the layer between stations, the lean
turning it about its anchor, scale eased between its own keys. The
synthetic layer is flat gold with markers on and beside its anchor.
"""
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import tween
from depthdriver.imaging.cli import TOOLS, _tween_easing, _tween_keys

GOLD = (255, 186, 54)
RED = (200, 40, 40)
BLUE = (40, 80, 220)
SIZE = (240, 120)
ANCHOR = (20.0, 15.0)


def layer() -> Image.Image:
    """40x30 gold; a red 3x3 marker on the anchor (20, 15), blue at (34, 15)."""
    arr = np.zeros((30, 40, 4), dtype=np.uint8)
    arr[:] = (*GOLD, 255)
    arr[14:17, 19:22] = (*RED, 255)
    arr[14:17, 33:36] = (*BLUE, 255)
    return Image.fromarray(arr, "RGBA")


def frame(keys, f, **kw):
    kw.setdefault("anchor", ANCHOR)
    kw.setdefault("size", SIZE)
    return tween.tween_frame(layer(), keys, f, **kw)


def centroid(im: Image.Image, colour) -> tuple[float, float]:
    arr = np.array(im)
    hits = np.argwhere((arr[..., :3] == colour).all(axis=2) & (arr[..., 3] > 0))
    return float(hits[:, 1].mean()), float(hits[:, 0].mean())


def mass(im: Image.Image) -> int:
    return int((np.array(im)[..., 3] > 0).sum())


MOVE = [{"frame": 0, "x": 60.0, "y": 45.0}, {"frame": 10, "x": 160.0, "y": 45.0}]


class Endpoints(unittest.TestCase):
    def test_the_first_frame_is_the_keyed_placement_exactly(self):
        out, report = frame(MOVE, 0)
        expected = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        expected.alpha_composite(layer(), (40, 30))
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))
        self.assertEqual(report["at"], [60.0, 45.0])

    def test_the_last_frame_is_the_keyed_placement_exactly(self):
        out, _ = frame(MOVE, 10)
        expected = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        expected.alpha_composite(layer(), (140, 30))
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))

    def test_a_frame_at_a_key_reads_the_key(self):
        keys = [{"frame": 0, "x": 60.0, "y": 45.0, "scale": 1.0},
                {"frame": 6, "x": 90.0, "y": 45.0, "scale": 2.0},
                {"frame": 10, "x": 160.0, "y": 45.0, "scale": 2.0}]
        _, report = frame(keys, 6)
        self.assertEqual(report["at"], [90.0, 45.0])
        self.assertEqual(report["scale"], 2.0)


class Midpoints(unittest.TestCase):
    def test_linear_midpoint_is_halfway(self):
        out, report = frame(MOVE, 5, easing="linear")
        self.assertEqual(report["at"], [110.0, 45.0])
        cx, _cy = centroid(out, RED)
        self.assertAlmostEqual(cx, 110.0, delta=1.0)

    def test_smooth_midpoint_follows_the_curve_not_the_line(self):
        _, lin = frame(MOVE, 2, easing="linear")
        _, smo = frame(MOVE, 2, easing="smooth")
        self.assertEqual(lin["at"][0], 80.0)
        self.assertAlmostEqual(smo["at"][0], 70.4, delta=0.05)
        self.assertLess(smo["at"][0], lin["at"][0])

    def test_each_property_takes_its_own_curve(self):
        keys = [{"frame": 0, "x": 60.0, "y": 45.0, "scale": 1.0},
                {"frame": 10, "x": 160.0, "y": 45.0, "scale": 2.0}]
        _, report = frame(keys, 2, easing={"x": "linear"})
        self.assertEqual(report["at"][0], 80.0)  # x on the line
        self.assertAlmostEqual(report["scale"], 1.104, delta=0.001)  # scale smooth

    def test_scale_midpoint_scales_the_footprint(self):
        keys = [{"frame": 0, "x": 120.0, "y": 60.0, "scale": 1.0},
                {"frame": 10, "x": 120.0, "y": 60.0, "scale": 3.0}]
        out, report = frame(keys, 5, easing="linear")
        self.assertEqual(report["scale"], 2.0)
        full = mass(frame(keys, 0)[0])
        self.assertAlmostEqual(mass(out) / full, 4.0, delta=0.3)

    def test_the_scale_endpoint_keeps_the_anchor_home(self):
        keys = [{"frame": 0, "x": 120.0, "y": 60.0, "scale": 1.0},
                {"frame": 10, "x": 120.0, "y": 60.0, "scale": 3.0}]
        out, _ = frame(keys, 10)
        big = layer().resize((120, 90), Image.Resampling.NEAREST)
        expected = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        expected.alpha_composite(big, (60, 15))
        self.assertTrue(np.array_equal(np.array(out), np.array(expected)))


class HoldsOutsideTheSpan(unittest.TestCase):
    KEYS = [{"frame": 0, "x": 60.0, "y": 45.0},
            {"frame": 2, "scale": 1.0},
            {"frame": 6, "scale": 2.0},
            {"frame": 10, "x": 160.0, "y": 45.0}]

    def test_before_its_first_key_a_property_holds(self):
        _, report = frame(self.KEYS, 0)
        self.assertEqual(report["scale"], 1.0)

    def test_after_its_last_key_a_property_holds(self):
        _, report = frame(self.KEYS, 10)
        self.assertEqual(report["scale"], 2.0)

    def test_between_its_keys_it_travels(self):
        _, report = frame(self.KEYS, 4, easing="linear")
        self.assertEqual(report["scale"], 1.5)


class TheBob(unittest.TestCase):
    def test_the_bob_lifts_the_middle_and_lands_on_the_keys(self):
        _, mid = frame(MOVE, 5, move="bob", bob=12.0)
        self.assertEqual(mid["at"][1], 33.0)
        for f in (0, 10):
            _, end = frame(MOVE, f, move="bob", bob=12.0)
            self.assertEqual(end["at"][1], 45.0)

    def test_the_plain_lerp_does_not_lift(self):
        _, mid = frame(MOVE, 5)
        self.assertEqual(mid["at"][1], 45.0)

    def test_the_bobbed_picture_rises(self):
        bobbed, _ = frame(MOVE, 5, move="bob", bob=12.0)
        plain, _ = frame(MOVE, 5)
        _x, by = centroid(bobbed, RED)
        _x, py = centroid(plain, RED)
        self.assertAlmostEqual(py - by, 12.0, delta=1.0)


class TheLean(unittest.TestCase):
    KEYS = [{"frame": 0, "x": 120.0, "y": 60.0, "lean": 0.0},
            {"frame": 10, "x": 120.0, "y": 60.0, "lean": 90.0}]

    def test_no_lean_at_the_first_key(self):
        out, _ = frame(self.KEYS, 0)
        bx, by = centroid(out, BLUE)
        self.assertAlmostEqual(bx, 134.0, delta=1.0)
        self.assertAlmostEqual(by, 60.0, delta=1.0)

    def test_a_quarter_turn_puts_the_right_hand_marker_overhead(self):
        out, report = frame(self.KEYS, 10)
        self.assertEqual(report["lean"], 90.0)
        bx, by = centroid(out, BLUE)
        self.assertAlmostEqual(bx, 120.0, delta=2.0)
        self.assertAlmostEqual(by, 46.0, delta=2.0)
        rx, ry = centroid(out, RED)
        self.assertAlmostEqual(rx, 120.0, delta=1.0)
        self.assertAlmostEqual(ry, 60.0, delta=1.0)

    def test_halfway_the_lean_is_half_the_turn(self):
        _, report = frame(self.KEYS, 5, easing="linear")
        self.assertEqual(report["lean"], 45.0)


class Refusals(unittest.TestCase):
    def test_one_key_is_a_still(self):
        with self.assertRaises(ValueError):
            frame([{"frame": 0, "x": 1.0, "y": 2.0}], 0)

    def test_unsorted_and_duplicate_frames_refuse(self):
        with self.assertRaises(ValueError):
            frame([{"frame": 10, "x": 1.0}, {"frame": 0, "x": 2.0}], 0)
        with self.assertRaises(ValueError):
            frame([{"frame": 0, "x": 1.0}, {"frame": 0, "x": 2.0}], 0)

    def test_a_property_keyed_once_refuses(self):
        keys = [{"frame": 0, "x": 1.0, "y": 2.0}, {"frame": 10, "y": 5.0}]
        with self.assertRaisesRegex(ValueError, "keyed only once"):
            frame(keys, 5)

    def test_scale_and_lean_out_of_range_refuse(self):
        for bad in ({"scale": 0.0}, {"scale": 17.0}, {"lean": 400.0}):
            keys = [{"frame": 0, "x": 1.0, **bad}, {"frame": 10, "x": 2.0, **bad}]
            with self.assertRaises(ValueError, msg=str(bad)):
                frame(keys, 5)

    def test_an_empty_layer_refuses(self):
        clear = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            tween.tween_frame(clear, MOVE, 0, size=SIZE)

    def test_a_frame_needs_a_stage(self):
        with self.assertRaises(ValueError):
            tween.tween_frame(layer(), MOVE, 0, anchor=ANCHOR)

    def test_unknown_property_and_empty_key_refuse(self):
        with self.assertRaises(ValueError):
            frame([{"frame": 0, "wobble": 1.0}, {"frame": 10, "wobble": 2.0}], 0)
        with self.assertRaises(ValueError):
            frame([{"frame": 0}, {"frame": 10, "x": 2.0}], 0)

    def test_bad_curves_and_anchor_refuse(self):
        with self.assertRaises(ValueError):
            frame(MOVE, 5, easing="bounce")
        with self.assertRaises(ValueError):
            frame(MOVE, 5, easing={"wobble": "in"})
        with self.assertRaises(ValueError):
            frame(MOVE, 5, anchor=(99.0, 15.0))


class Prepared(unittest.TestCase):
    """Issue #2767: a run of frames prepares once — the prepared
    travel draws every frame the per-frame call draws, pixel for
    pixel, and the preparation carries the refusals the call did."""

    TRAVEL = [{"frame": 0, "x": 60.0, "y": 45.0, "scale": 1.0, "lean": 0.0},
              {"frame": 10, "x": 160.0, "y": 50.0, "scale": 1.5, "lean": 30.0}]

    def test_a_prepared_run_matches_the_per_frame_call(self):
        travel = tween.prepare_tween(layer(), self.TRAVEL, anchor=ANCHOR,
                                     easing={"lean": "in"}, move="bob")
        for f in range(11):
            got, got_report = travel.frame(f, size=SIZE)
            want, want_report = tween.tween_frame(
                layer(), self.TRAVEL, f, anchor=ANCHOR,
                easing={"lean": "in"}, move="bob", size=SIZE)
            self.assertEqual(got.tobytes(), want.tobytes(), f"frame {f}")
            self.assertEqual(got_report, want_report, f"frame {f}")

    def test_the_preparation_refuses_what_the_call_refused(self):
        clear = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        with self.assertRaises(ValueError):
            tween.prepare_tween(clear, MOVE)
        with self.assertRaises(ValueError):
            tween.prepare_tween(layer(), [{"frame": 0, "x": 1.0}])
        with self.assertRaises(ValueError):
            tween.prepare_tween(layer(), MOVE, easing="bounce")
        with self.assertRaises(ValueError):
            tween.prepare_tween(layer(), MOVE, anchor=(99.0, 15.0))

    def test_a_prepared_frame_still_needs_its_stage_and_its_number(self):
        travel = tween.prepare_tween(layer(), MOVE, anchor=ANCHOR)
        with self.assertRaises(ValueError):
            travel.frame(0)
        with self.assertRaises(ValueError):
            travel.frame(-1, size=SIZE)


class TheSpec(unittest.TestCase):
    def test_the_cli_spec_becomes_keys(self):
        keys = _tween_keys("0: x=0, y=0, scale=1; 24: x=200, y=0, lean=20, scale=2")
        self.assertEqual(keys, [{"frame": 0, "x": 0.0, "y": 0.0, "scale": 1.0},
                                {"frame": 24, "x": 200.0, "y": 0.0, "lean": 20.0,
                                 "scale": 2.0}])

    def test_a_bad_spec_refuses_in_plain_words(self):
        with self.assertRaises(ValueError):
            _tween_keys("soon: x=1")
        with self.assertRaises(ValueError):
            _tween_keys("0: x")
        with self.assertRaises(ValueError):
            _tween_keys("")

    def test_the_easing_spec(self):
        self.assertEqual(_tween_easing("in"), "in")
        self.assertEqual(_tween_easing("x=linear, lean=in"),
                         {"x": "linear", "lean": "in"})
        with self.assertRaises(ValueError):
            _tween_easing("bounce")



class PlacementWarnings(unittest.TestCase):
    """Issue #2559: a position key that places the layer mostly
    outside the frame is named in the op's result — the visible
    fraction and the placed box — never a refusal, never a default
    change. The layer is 40x30, its default anchor its centre
    (20, 15); the frame is SIZE (240x120)."""

    def test_the_drive_specimen_warns_with_its_fraction_and_box(self):
        keys = [{"frame": 0, "x": 0.0, "y": 0.0},
                {"frame": 10, "x": 120.0, "y": 60.0}]
        warnings = tween.placement_warnings(layer(), keys, SIZE)
        self.assertEqual(len(warnings), 1)
        self.assertIn("frame 0", warnings[0])
        self.assertIn("25%", warnings[0])
        self.assertIn("(-20, -15) to (20, 15)", warnings[0])
        self.assertIn("240x120", warnings[0])

    def test_a_key_fully_inside_warns_nothing(self):
        self.assertEqual(tween.placement_warnings(layer(), MOVE, SIZE,
                                                  anchor=ANCHOR), [])

    def test_exactly_half_shown_is_not_mostly_outside(self):
        keys = [{"frame": 0, "x": 0.0, "y": 15.0},
                {"frame": 10, "x": 120.0, "y": 60.0}]
        self.assertEqual(tween.placement_warnings(layer(), keys, SIZE), [])

    def test_a_key_fully_outside_names_zero(self):
        keys = [{"frame": 0, "x": -100.0, "y": 60.0},
                {"frame": 10, "x": 120.0, "y": 60.0}]
        warnings = tween.placement_warnings(layer(), keys, SIZE)
        self.assertEqual(len(warnings), 1)
        self.assertIn("0%", warnings[0])

    def test_the_keys_scale_is_priced_into_the_box(self):
        keys = [{"frame": 0, "x": 0.0, "y": 0.0, "scale": 2.0},
                {"frame": 10, "x": 120.0, "y": 60.0, "scale": 2.0}]
        warnings = tween.placement_warnings(layer(), keys, SIZE)
        self.assertEqual(len(warnings), 1)
        self.assertIn("25%", warnings[0])
        self.assertIn("(-40, -30) to (40, 30)", warnings[0])

    def test_the_op_result_carries_the_warnings(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace

        from depthdriver.imaging import cli
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "layer.png"
            layer().save(src)
            a = SimpleNamespace(layer=str(src), base=None, anchor=None,
                                easing="smooth", move="lerp", bob=10.0,
                                frame=None, size="240x120",
                                keys="0: x=0, y=0; 10: x=120, y=60",
                                out_dir=str(Path(td) / "out"), out=None)
            result = cli.t_tween(a)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertIn("25%", result["warnings"][0])


if __name__ == "__main__":
    unittest.main()
