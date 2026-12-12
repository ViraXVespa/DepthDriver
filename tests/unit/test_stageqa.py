"""Staged-frame measures: the ported production reads proven on planted
staging — a figure at a known sole line and height share reads back its
numbers, soles that disagree are named as disagreeing, and a tracked
object's path reads back its ellipse ratio and dwell counts. A measure
that has never been seen naming the defect it exists for is unproven."""
import math
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import stageqa

NAVY = (40, 50, 120, 255)
GOLD = (240, 150, 0)
DARK = (20, 20, 30)


def _staged(crown=40, sole=159, feet=(72, 127), body=(80, 119), size=200):
    """A composited frame: one opaque figure on transparency. The body's
    bottom rows are its legs; the feet bar widens the lowest band, so the
    feet centroid is the band's mean, not the body's. Default geometry:
    crown 40, sole 159 (height 120 of 200 — a 0.6 share), feet centroid
    exactly x=99.5."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([body[0], crown, body[1], sole], fill=NAVY)
    d.rectangle([feet[0], sole - 7, feet[1], sole], fill=NAVY)
    return im


def _path_frames(park=3, rx=80, ry=20, centre=(120, 90), size=(240, 180)):
    """A gold disc travelling an ellipse of the given radii, parked at
    the apex (the path's topmost point) for `park` frames first — the
    dwell the read must count. The remaining frames visit the other
    extremes and the diagonals, so the extents are the planted ones."""
    frames = []

    def frame(cx, cy):
        im = Image.new("RGB", size, DARK)
        d = ImageDraw.Draw(im)
        d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], fill=GOLD)
        return im

    cx, cy = centre
    for _ in range(park):
        frames.append(frame(cx, cy - ry))
    for deg in (0, 45, 90, 135, 180, 225, 315):
        a = math.radians(deg)
        frames.append(frame(round(cx + rx * math.cos(a)),
                            round(cy + ry * math.sin(a))))
    return frames


class MeasureFrame(unittest.TestCase):
    def test_known_geometry_reads_back(self):
        m = stageqa.measure_frame(_staged())
        self.assertEqual(m["sole_y"], 159)
        self.assertEqual(m["crown_y"], 40)
        self.assertEqual(m["figure_height_px"], 120)
        self.assertAlmostEqual(m["height_share"], 0.6, places=3)
        self.assertAlmostEqual(m["feet_centroid_x"], 99.5, delta=0.6)

    def test_empty_frame_is_unmeasured_not_zero(self):
        m = stageqa.measure_frame(Image.new("RGBA", (64, 64), (0, 0, 0, 0)))
        self.assertIsNone(m["sole_y"])
        self.assertIsNone(m["feet_centroid_x"])


class Staging(unittest.TestCase):
    def test_shared_floor_passes(self):
        frames = [_staged(), _staged(body=(76, 123))]
        res = stageqa.check_staging(frames)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["sole_spread_px"], 0)
        self.assertEqual(res["measurements"]["floor_line_y"], 159.0)

    def test_disagreeing_soles_are_named(self):
        frames = [_staged(), _staged(crown=52, sole=171)]
        res = stageqa.check_staging(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("frame 2" in p and "do not share a floor" in p
                            for p in res["problems"]), res["problems"])
        self.assertEqual(res["measurements"]["sole_spread_px"], 12)

    def test_declared_floor_line_gates(self):
        self.assertTrue(stageqa.check_staging([_staged()], floor_y=159)["ok"])
        res = stageqa.check_staging([_staged()], floor_y=140)
        self.assertFalse(res["ok"])
        self.assertTrue(any("floor line at y=140" in p for p in res["problems"]),
                        res["problems"])

    def test_declared_station_and_height_share_gate(self):
        frame = _staged()
        self.assertTrue(stageqa.check_staging(
            [frame], station_x=99.5, height_share=0.6)["ok"])
        res = stageqa.check_staging([frame], station_x=60)
        self.assertTrue(any("off its mark" in p for p in res["problems"]),
                        res["problems"])
        res = stageqa.check_staging([frame], height_share=0.5)
        self.assertTrue(any("wrong scale" in p for p in res["problems"]),
                        res["problems"])

    def test_undeclared_station_is_measured_not_gated(self):
        frames = [_staged(), _staged(feet=(100, 155), body=(108, 147))]
        res = stageqa.check_staging(frames)
        self.assertTrue(res["ok"], res["problems"])
        self.assertGreater(res["measurements"]["feet_centroid_spread_px"], 20)
        self.assertIn("measured, not gated", res["note"])


class Path(unittest.TestCase):
    def test_ellipse_ratio_and_dwell_read_back(self):
        res = stageqa.track_path(_path_frames(), ratio_max=0.35)
        self.assertTrue(res["ok"], res["problems"])
        m = res["measurements"]
        self.assertAlmostEqual(m["ry_over_rx"], 0.25, delta=0.02)
        self.assertAlmostEqual(m["rx"], 80, delta=1.5)
        self.assertAlmostEqual(m["ry"], 20, delta=1.5)
        self.assertEqual(m["apex_dwell_samples"], 3)
        self.assertEqual(m["base_dwell_samples"], 1)
        self.assertEqual(m["x_range"], [40.0, 200.0])
        self.assertEqual(m["y_range"], [70.0, 110.0])

    def test_round_path_fails_a_tight_oblong_claim(self):
        res = stageqa.track_path(_path_frames(rx=50, ry=50), ratio_max=0.35)
        self.assertFalse(res["ok"])
        self.assertTrue(any("rounder than the staging claims" in p
                            for p in res["problems"]), res["problems"])
        self.assertAlmostEqual(res["measurements"]["ry_over_rx"], 1.0, delta=0.03)

    def test_ratio_ungated_without_a_cap(self):
        res = stageqa.track_path(_path_frames(rx=50, ry=50))
        self.assertTrue(res["ok"], res["problems"])
        self.assertAlmostEqual(res["measurements"]["ry_over_rx"], 1.0, delta=0.03)

    def test_absent_object_is_unmeasured_not_failed(self):
        frames = [Image.new("RGB", (240, 180), DARK)] * 3
        res = stageqa.track_path(frames, ratio_max=0.35)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["sampled_frames"], 0)
        self.assertIn("no path to read", res["note"])

    def test_production_gold_is_the_default_class(self):
        self.assertEqual(stageqa.TRACK_TARGET, (240, 150, 0))
        res = stageqa.track_path(_path_frames())
        self.assertEqual(res["measurements"]["target_colour"], [240, 150, 0])


class WholeCheck(unittest.TestCase):
    def test_clean_staging_passes_with_the_verify_shape(self):
        res = stageqa.check_stage([_staged(), _staged(body=(76, 123))],
                                  track_colour=stageqa.TRACK_TARGET,
                                  ratio_max=0.35)
        self.assertTrue(res["ok"], res["message"])
        self.assertFalse(res["fail"])
        self.assertEqual(res["frames"], 2)
        self.assertEqual(set(res["checks"]), {"staging", "path"})
        self.assertTrue(res["notProven"])
        self.assertIn("stand on one floor", res["message"])

    def test_no_tracking_without_a_named_colour(self):
        res = stageqa.check_stage([_staged()])
        self.assertEqual(set(res["checks"]), {"staging"})
        self.assertTrue(res["ok"], res["message"])

    def test_broken_staging_fails_and_names_it(self):
        res = stageqa.check_stage([_staged(), _staged(crown=52, sole=171)])
        self.assertTrue(res["fail"])
        self.assertIn("do not share a floor", res["message"])

    def test_mismatched_frames_are_refused(self):
        with self.assertRaises(ValueError):
            stageqa.check_stage([_staged(), _staged(size=64)])


class CliSurface(unittest.TestCase):
    """The measures are reachable where measures live: the stage-qa tool
    on the dd img surface, beside anim-qa."""

    def test_tool_registered_beside_anim_qa(self):
        from depthdriver.imaging import cli

        names = [name for _group, name, _help, _setup, _run in cli.TOOLS]
        self.assertIn("stage-qa", names)
        self.assertIn("anim-qa", names)


if __name__ == "__main__":
    unittest.main()
