"""The .glb single-body check, on meshes written here."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np

from depthdriver.cli.main import main
from depthdriver.mesh import glb


def strip(y0: float, y1: float, rows: int = 12, x: float = 0.0, base: int = 0):
    """A vertical ribbon of triangles from height y0 to y1 (2 vertices a row)."""
    ys = np.linspace(y0, y1, rows)
    pts = np.array([[x + dx, y, 0.0] for y in ys for dx in (0.0, 0.2)])
    faces = []
    for r in range(rows - 1):
        a, b, c, d = base + 2 * r, base + 2 * r + 1, base + 2 * r + 2, base + 2 * r + 3
        faces += [[a, b, c], [b, d, c]]
    return pts, np.array(faces)


def join(*parts):
    pts, faces, n = [], [], 0
    for p, f in parts:
        pts.append(p)
        faces.append(f + n)
        n += len(p)
    return np.vstack(pts), np.vstack(faces)


def cli(*argv, expect=0):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(["mesh", *argv])
    assert code == expect, (argv, code, out.getvalue(), err.getvalue())
    return out.getvalue()


class Glb(unittest.TestCase):
    def test_one_tall_body_passes(self):
        pts, faces = strip(0, 2)
        rep = glb.analyse(pts, faces, min_span=1.0, min_verts=10)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual((rep["pieces"], rep["share"]), (1, 1.0))
        self.assertEqual(rep["empty"], [])

    def test_two_pieces_are_fragmented(self):
        pts, faces = join(strip(0, 2), strip(0, 2, x=5.0))
        rep = glb.analyse(pts, faces, min_share=0.6)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["reason"], "fragmented")
        self.assertEqual(rep["pieces"], 2)
        self.assertTrue(glb.analyse(pts, faces, min_share=0.4)["ok"])         # the largest piece is half

    def test_a_gap_in_height_fails(self):
        pts, faces = join(strip(0, 0.8), strip(1.2, 2.0))
        rep = glb.analyse(pts, faces)
        self.assertFalse(rep["ok"])
        self.assertIn("empty height band", rep["reason"])
        self.assertTrue(rep["empty"])
        self.assertIsNone(rep["share"])
        self.assertIsNone(rep["pieces"])

    def test_a_point_cloud_that_also_fails_height_stays_failed(self):
        pts, _faces = strip(0, 0.2)
        empty = np.zeros((0, 3), np.int64)
        rep = glb.analyse(pts, empty, min_span=1.0)
        self.assertFalse(rep["ok"], rep)
        self.assertEqual(rep["reason"], "height span is short")     # the first failure keeps its name
        self.assertEqual(rep["pieces"], 0)
        self.assertIsNone(rep["share"])

    def test_a_point_cloud_file_fails_the_check_and_the_command(self):
        with tempfile.TemporaryDirectory() as d:
            cloud = Path(d, "cloud.glb")
            pts, _faces = strip(0, 2)
            glb.write_glb(cloud, pts)                 # positions only: no index accessor, no triangles
            rep = glb.check(cloud)
            self.assertFalse(rep["ok"], rep)
            self.assertEqual(rep["reason"], "no triangles")
            doc = json.loads(cli("check", str(cloud), "--json", expect=1))
            self.assertFalse(doc["ok"])
            self.assertEqual(doc["reason"], "no triangles")
            self.assertEqual(doc["triangles"], 0)

    def test_small_or_sparse_meshes_fail(self):
        pts, faces = strip(0, 0.2)
        short = glb.analyse(pts, faces, min_span=1.0)
        self.assertEqual(short["reason"], "height span is short")
        self.assertIsNone(short["share"])
        self.assertIsNone(short["pieces"])
        pts, faces = strip(0, 2, rows=3)
        sparse = glb.analyse(pts, faces, bands=2, min_verts=100)
        self.assertEqual(sparse["reason"], "too few vertices")
        self.assertIsNone(sparse["share"])
        self.assertIsNone(sparse["pieces"])

    def test_a_mesh_with_no_triangles_fails_with_an_honest_piece_report(self):
        pts, _ = strip(0, 2)
        rep = glb.analyse(pts, np.zeros((0, 3), int))
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["reason"], "no triangles")
        self.assertEqual(rep["pieces"], 0)                          # honestly none
        self.assertIsNone(rep["share"])                             # a share of nothing was never measured

    def test_the_up_axis_is_configurable(self):
        pts, faces = strip(0, 2)
        sideways = pts[:, [0, 2, 1]]            # the height moved to z
        self.assertTrue(glb.analyse(sideways, faces, up="z", min_span=1.0)["ok"])
        self.assertFalse(glb.analyse(sideways, faces, up="y", min_span=1.0)["ok"])

    def test_the_file_roundtrip_and_command(self):
        with tempfile.TemporaryDirectory() as d:
            good, bad = Path(d, "good.glb"), Path(d, "bad.glb")
            glb.write_glb(good, *strip(0, 2))
            glb.write_glb(bad, *join(strip(0, 2), strip(0, 2, x=5.0)))
            pts, faces = glb.load(good)
            self.assertEqual((len(pts), len(faces)), (24, 22))
            self.assertTrue(glb.check(good)["ok"])
            doc = json.loads(cli("check", str(good), "--json"))
            self.assertTrue(doc["ok"] and not doc.get("fail"))
            doc = json.loads(cli("check", str(bad), "--json", expect=1))
            self.assertEqual(doc["reason"], "fragmented")
            cli("check", str(Path(d, "none.glb")), expect=2)
            Path(d, "junk.glb").write_bytes(b"nope")
            cli("check", str(Path(d, "junk.glb")), expect=2)

    def test_the_preview_reads_the_same_document(self):
        # One container reader: the preview's chunk split and read_chunks
        # both come back with the document parse_glb produced. The writer
        # names a scene (issue #1034); the reader returns that document.
        from depthdriver.mesh import preview
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "body.glb")
            glb.write_glb(path, *strip(0, 2))
            data = path.read_bytes()
            doc, blob = glb.parse_glb(data)
            pdoc, pblob = preview._chunks(data)
            self.assertEqual((pdoc, pblob), (doc, blob))
            self.assertEqual(glb.read_chunks(path), (doc, blob))
            self.assertIn("meshes", doc)
            self.assertEqual(doc["scenes"], [{"nodes": [0]}])

    def test_a_written_file_names_a_scene_and_a_node(self):
        # Importers instantiate the default scene. A document that lists a
        # mesh and nothing else imports as an empty file (issue #1034).
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "body.glb")
            pts, faces = strip(0, 2)
            glb.write_glb(path, pts, faces)
            doc, _blob = glb.read_chunks(path)
            self.assertEqual(doc["scene"], 0)
            self.assertEqual(doc["scenes"], [{"nodes": [0]}])
            self.assertEqual(doc["nodes"], [{"mesh": 0}])
            acc = doc["accessors"][doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
            self.assertEqual(len(acc["min"]), 3)
            self.assertEqual(len(acc["max"]), 3)
            self.assertLessEqual(acc["min"][1], 0.01)
            self.assertGreater(acc["max"][1], 1.9)
            loaded, loaded_faces = glb.load(path)
            self.assertEqual(loaded.shape, (len(pts), 3))
            self.assertEqual(len(loaded_faces), len(faces))

            cloud = Path(d, "cloud.glb")
            glb.write_glb(cloud, pts, None)
            cloud_doc, _ = glb.read_chunks(cloud)
            self.assertEqual(cloud_doc["nodes"], [{"mesh": 0}])
            self.assertEqual(glb.load(cloud)[0].shape, (len(pts), 3))


if __name__ == "__main__":
    unittest.main()
