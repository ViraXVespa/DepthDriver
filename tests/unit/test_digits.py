"""Mesh digits: a paddle T-pose grows separated fingers, a thumb and toe lobes; a cube is not a T-pose."""
import tempfile
import unittest
from pathlib import Path

from depthdriver.drivers.digits import _append, _frame, apply, require_spec, write_glb

Vec = tuple
Tri = tuple


def _box(lo, hi):
    corners = []
    for z in (lo[2], hi[2]):
        for y in (lo[1], hi[1]):
            for x in (lo[0], hi[0]):
                corners.append((x, y, z))
    quads = (
        (0, 1, 3, 2), (4, 6, 7, 5), (0, 2, 6, 4),
        (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6),
    )
    tris = []
    for a, b, c, d in quads:
        tris.append((a, b, c))
        tris.append((a, c, d))
    return corners, tris


def _join(parts):
    points = []
    faces = []
    for extra, tris in parts:
        points, faces = _append(points, faces, extra, tris)
    return points, faces


def _figure():
    """A box T-pose with paddle hands and block feet. Not a character."""
    parts = [
        _box((-0.2, 0.45, -0.1), (0.2, 1.35, 0.16)),
        _box((-0.15, 0.9, -0.08), (0.15, 1.2, 0.22)),
        _box((-0.12, 1.4, -0.08), (0.12, 1.85, 0.08)),
        _box((0.2, 1.05, -0.04), (0.85, 1.16, 0.04)),
        _box((0.85, 1.0, -0.09), (1.12, 1.18, 0.09)),
        _box((-0.85, 1.05, -0.04), (-0.2, 1.16, 0.04)),
        _box((-1.12, 1.0, -0.09), (-0.85, 1.18, 0.09)),
        _box((0.06, 0.08, -0.04), (0.16, 0.45, 0.05)),
        _box((-0.16, 0.08, -0.04), (-0.06, 0.45, 0.05)),
        _box((0.04, 0.0, -0.05), (0.2, 0.09, 0.16)),
        _box((-0.2, 0.0, -0.05), (-0.04, 0.09, 0.16)),
    ]
    return _join(parts)


def _runs(values, gap):
    if not values:
        return 0
    ordered = sorted(values)
    runs = 1
    for left, right in zip(ordered, ordered[1:]):
        if right - left > gap:
            runs += 1
    return runs



class Digits(unittest.TestCase):
    def test_spec_is_required(self):
        with self.assertRaises(ValueError):
            require_spec({"fingers": 4})
        with self.assertRaises(ValueError):
            require_spec({"fingers": 4, "thumb": True, "toes": 0})

    def test_cube_is_not_a_tpose(self):
        with self.assertRaises(ValueError):
            _frame([(0.0, 0.0, 0.0), (1.0, 0.2, 0.2), (0.2, 0.1, 1.0)] * 40)

    def test_paddle_figure_grows_digits(self):
        points, faces = _figure()
        new_points, new_faces, report = apply(points, faces, {"fingers": 4, "thumb": True, "toes": 2})
        self.assertEqual(report["front"], 1)
        for row in report["hands"]:
            self.assertEqual(len(row["fingers"]), 4)
            self.assertTrue(row["thumb"])
        for row in report["feet"]:
            self.assertEqual(len(row["toes"]), 2)
        old_toe = max(p[2] for p in points if p[1] < 0.1 and p[0] > 0)
        new_toe = max(p[2] for p in new_points if p[1] < 0.2 and p[0] > 0)
        self.assertGreater(new_toe, old_toe)
        tip = [p[2] for p in new_points if p[0] > 1.0 and 0.9 < p[1] < 1.3]
        self.assertGreaterEqual(_runs(tip, 0.008), 3)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "d.glb"
            write_glb(out, new_points, new_faces)
            self.assertEqual(out.read_bytes()[:4], b"glTF")


if __name__ == "__main__":
    unittest.main()
