"""Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict.

The pure half of the #1006 slice-3 rig script. Blender is not run; the fused-fixture geometry here
is the Bone Heat failure class in miniature, checked through the same maths the script runs.
"""
from __future__ import annotations

import math
import unittest

from depthdriver.blender import rig_math as R

BONES = [
    ("thigh.L", (0.12, 0.0, 0.85), (0.12, 0.0, 0.45)),
    ("shin.L", (0.12, 0.0, 0.45), (0.12, 0.0, 0.08)),
    ("foot.L", (0.12, 0.0, 0.08), (0.12, -0.16, 0.04)),
    ("thigh.R", (-0.12, 0.0, 0.85), (-0.12, 0.0, 0.45)),
    ("shin.R", (-0.12, 0.0, 0.45), (-0.12, 0.0, 0.08)),
    ("foot.R", (-0.12, 0.0, 0.08), (-0.12, -0.16, 0.04)),
    ("upper_arm.L", (0.30, 0.0, 1.32), (0.30, 0.0, 0.92)),
    ("upper_arm.R", (-0.30, 0.0, 1.32), (-0.30, 0.0, 0.92)),
]
NAMES = [name for name, _h, _t in BONES]


def box_points(centre, size, step=0.09):
    """A coarse grid of points filling a box — a stand-in body volume for weight tests."""
    cx, cy, cz = centre
    sx, sy, sz = (s / 2.0 for s in size)
    pts = []
    x = cx - sx
    while x <= cx + sx + 1e-9:
        y = cy - sy
        while y <= cy + sy + 1e-9:
            z = cz - sz
            while z <= cz + sz + 1e-9:
                pts.append((x, y, z))
                z += step
            y += step
        x += step
    return pts


def body_points():
    """Two overlapping boxes as one point set: a fused, intersecting 'body' — the geometry class
    Blender's heat weighting fails on — plus a torso block so every bone has flesh near it."""
    pts = box_points((0.12, 0.0, 0.45), (0.20, 0.20, 0.85))          # left leg, thigh+shin fused
    pts += box_points((0.12, -0.06, 0.05), (0.18, 0.30, 0.10))       # left foot, intersecting the leg
    pts += box_points((-0.12, 0.0, 0.45), (0.20, 0.20, 0.85))        # right leg
    pts += box_points((-0.12, -0.06, 0.05), (0.18, 0.30, 0.10))      # right foot
    pts += box_points((0.0, 0.0, 1.15), (0.75, 0.30, 0.60))          # torso, arms fused into it
    return pts


class Fit(unittest.TestCase):
    def test_scale_by_height_and_anchor(self):
        fit = R.fit_transform((-0.6, -0.3, -0.98), (0.6, 0.3, 0.99))
        self.assertAlmostEqual(fit["mesh_height"], 1.97)
        self.assertAlmostEqual(fit["scale"], 1.97 / R.FIGURE_HEIGHT)
        # Skeleton feet (z 0) land on the mesh base; skeleton centre lands on the mesh centre.
        self.assertAlmostEqual(R.fit_point((0.0, 0.0, 0.0), fit)[2], -0.98)
        self.assertAlmostEqual(R.fit_point((0.0, 0.0, 0.0), fit)[0], 0.0)
        # The figure's top lands on the mesh's top.
        self.assertAlmostEqual(R.fit_point((0.0, 0.0, R.FIGURE_HEIGHT), fit)[2], 0.99)

    def test_figure_height_is_the_pose_spec_span(self):
        # The skeleton is fitted by pose_spec's part boxes. FIGURE_HEIGHT is
        # only the fallback, and it has to stay the same span (issue #1382).
        from depthdriver.drivers.animate import pose_spec

        spec = pose_spec("hero", "hero.blend", {
            "camera": {"ortho_scale": 3.2, "location": [0.0, -8.0, 1.2], "euler_x": 1.4},
        })
        span = R.figure_span(spec["parts"])
        self.assertAlmostEqual(span, 1.68)
        self.assertAlmostEqual(spec["figure_height"], span)
        self.assertAlmostEqual(R.FIGURE_HEIGHT, span)
        with self.assertRaises(ValueError):
            R.figure_span([])

    def test_fit_skeleton_keeps_names_and_parents(self):
        rows = [{"name": "thigh.L", "head": [0.12, 0.0, 0.85], "tail": [0.12, 0.0, 0.45], "parent": ""},
                {"name": "shin.L", "head": [0.12, 0.0, 0.45], "tail": [0.12, 0.0, 0.08], "parent": "thigh.L"}]
        fit = R.fit_transform((-1.0, -1.0, 0.0), (1.0, 1.0, 3.36))
        out = R.fit_skeleton(rows, fit)
        self.assertEqual([r["name"] for r in out], ["thigh.L", "shin.L"])
        self.assertEqual(out[1]["parent"], "thigh.L")
        self.assertAlmostEqual(out[0]["head"][2], 0.85 * 2.0)

    def test_flat_mesh_is_an_error_not_a_fit(self):
        with self.assertRaises(ValueError):
            R.fit_transform((0.0, 0.0, 1.0), (1.0, 1.0, 1.0))


class SegmentDistance(unittest.TestCase):
    def test_on_segment_and_past_the_ends(self):
        self.assertAlmostEqual(R.segment_distance((0.0, 0.0, 0.5), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), 0.0)
        self.assertAlmostEqual(R.segment_distance((0.3, 0.0, 0.5), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), 0.3)
        # Past the tail: distance is to the tail point, not the infinite line.
        self.assertAlmostEqual(R.segment_distance((0.0, 0.0, 2.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)), 1.0)


class ProximityWeights(unittest.TestCase):
    def test_fused_fixture_gets_full_coverage(self):
        weights = R.proximity_weights(body_points(), BONES, softening=0.08)
        cov = R.coverage(weights, NAMES)
        self.assertTrue(cov["ok"], cov)
        self.assertEqual(cov["unweighted"], 0)
        self.assertEqual(cov["bones_without_verts"], [])

    def test_weights_sum_to_one_and_nearest_bone_wins(self):
        weights = R.proximity_weights([(0.12, 0.0, 0.65), (0.30, 0.0, 1.12)], BONES, softening=0.08)
        for row in weights:
            self.assertAlmostEqual(sum(row.values()), 1.0)
        self.assertEqual(max(weights[0], key=weights[0].get), "thigh.L")
        self.assertEqual(max(weights[1], key=weights[1].get), "upper_arm.L")

    def test_joint_blends_between_the_two_bones_that_share_it(self):
        # A point at the knee (thigh.L's tail = shin.L's head) is pulled by both, ahead of the rest.
        row = R.proximity_weights([(0.12, 0.0, 0.45)], BONES, softening=0.08)[0]
        top_two = sorted(row, key=row.get, reverse=True)[:2]
        self.assertEqual(set(top_two), {"thigh.L", "shin.L"})
        self.assertAlmostEqual(row["thigh.L"], row["shin.L"], places=2)

    def test_softening_must_be_positive(self):
        with self.assertRaises(ValueError):
            R.proximity_weights([(0.0, 0.0, 0.0)], BONES, softening=0.0)


class Coverage(unittest.TestCase):
    def test_unweighted_vertices_and_empty_bones_fail(self):
        weights = [{"thigh.L": 1.0}, {}, {"thigh.L": 0.6, "shin.L": 0.4}]
        cov = R.coverage(weights, NAMES)
        self.assertFalse(cov["ok"])
        self.assertEqual(cov["unweighted"], 1)
        self.assertIn("foot.L", cov["bones_without_verts"])
        self.assertEqual(cov["per_bone"]["thigh.L"], 2)

    def test_dust_is_not_coverage(self):
        # A bone listed everywhere at dust level owns nothing.
        weights = [{"thigh.L": 1.0, "foot.L": R.WEIGHT_EPS / 2.0}]
        cov = R.coverage(weights, ["thigh.L", "foot.L"])
        self.assertEqual(cov["per_bone"]["foot.L"], 0)
        self.assertFalse(cov["ok"])


class Motion(unittest.TestCase):
    def test_stats_and_a_moving_rig_passes(self):
        stats = R.motion_stats([0.0] * 90 + [0.5] * 10, mesh_height=1.68)
        self.assertAlmostEqual(stats["moved_fraction"], 0.10)
        self.assertTrue(R.motion_verdict(stats, 1.68)["ok"])

    def test_frozen_rig_fails_in_plain_words(self):
        # Issue #1005's shape: nothing moves at all.
        stats = R.motion_stats([0.0] * 100, mesh_height=1.68)
        verdict = R.motion_verdict(stats, 1.68)
        self.assertFalse(verdict["ok"])
        self.assertIn("barely moves", verdict["reason"])

    def test_one_moving_vertex_is_not_a_walking_mesh(self):
        stats = R.motion_stats([0.0] * 999 + [0.9], mesh_height=1.68)
        verdict = R.motion_verdict(stats, 1.68)
        self.assertFalse(verdict["ok"])
        self.assertIn("too little of the mesh moves", verdict["reason"])

    def test_no_vertices_is_a_failure_not_a_pass(self):
        verdict = R.motion_verdict(R.motion_stats([], 1.68), 1.68)
        self.assertFalse(verdict["ok"])


class ScriptShape(unittest.TestCase):
    """The Blender script's load-bearing order, pinned as text (the test_animate style): automatic
    weights, then the coverage check, then the fallback, then the motion proof — and the blend is
    saved only after every check, never before."""

    @classmethod
    def setUpClass(cls):
        from depthdriver.drivers import animate as A
        cls.script = (A.SCRIPTS / "rig_mesh.py").read_text()

    def test_marker_and_import(self):
        self.assertIn("RIG_RESULT ", self.script)
        self.assertIn("import_scene.gltf", self.script)
        self.assertIn("import rig_math", self.script)

    def test_two_attempts_in_order_with_coverage_between(self):
        auto = self.script.index("ARMATURE_AUTO")
        check = self.script.index("rig_math.coverage(read_weights()")
        fallback = self.script.index("rig_math.proximity_weights")
        self.assertLess(auto, check)
        self.assertLess(check, fallback)

    def test_motion_proof_and_checks_come_before_the_save(self):
        motion = self.script.index("rig_math.motion_verdict")
        save = self.script.index("save_as_mainfile")
        self.assertLess(motion, save)
        # The failure path prints the result and never reaches the save.
        fail_body = self.script[self.script.index("def fail"):self.script.index("bpy.ops.wm.read_factory_settings")]
        self.assertIn("RIG_RESULT ", fail_body)
        self.assertIn("SystemExit", fail_body)
        self.assertNotIn("save_as_mainfile", fail_body)


class Clay(unittest.TestCase):
    def test_the_prototypes_clay_values_live_here(self):
        # Issue #486, Variant A, as prototyped; pose.py and capture.py
        # read these constants instead of carrying copies (issue #1383).
        self.assertEqual(R.CLAY_COLOR, (0.72, 0.64, 0.55))
        self.assertEqual(R.CLAY_ROUGHNESS, 0.92)


if __name__ == "__main__":
    unittest.main()
