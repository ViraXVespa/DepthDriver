"""The preview-grade mesh copy (issue #708): the same shape at a
fraction of the weight, the kept file never touched."""
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.mesh import glb, preview


def dense_glb(nu: int = 200, nv: int = 130, tex: int = 1024) -> bytes:
    """A textured UV-sphere grid: 2*nu*nv triangles, one big PNG texture."""
    verts, uvs, idx = [], [], []
    for j in range(nv + 1):
        v, theta = j / nv, (j / nv) * np.pi
        for i in range(nu + 1):
            u, phi = i / nu, (i / nu) * 2 * np.pi
            verts.append((np.sin(theta) * np.cos(phi), np.cos(theta), np.sin(theta) * np.sin(phi)))
            uvs.append((u, v))
    for j in range(nv):
        for i in range(nu):
            a = j * (nu + 1) + i
            b, c, d = a + 1, a + nu + 1, a + nu + 2
            idx += [(a, c, b), (b, c, d)]
    P = np.array(verts, np.float32)
    N = P / np.linalg.norm(P, axis=1, keepdims=True)
    UV = np.array(uvs, np.float32)
    I = np.array(idx, np.uint32).reshape(-1)
    buf = io.BytesIO()
    Image.new("RGB", (tex, tex // 2), (180, 60, 60)).save(buf, "PNG")
    png = buf.getvalue()
    parts, views, accs = [], [], []

    def add(data, target=None):
        pad = (-sum(len(p) for p in parts)) % 4
        if pad:
            parts.append(b"\x00" * pad)
        off = sum(len(p) for p in parts)
        parts.append(data)
        view = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            view["target"] = target
        views.append(view)
        return len(views) - 1

    def acc(view, ct, typ, count, lo=None, hi=None):
        a = {"bufferView": view, "componentType": ct, "type": typ, "count": count}
        if lo is not None:
            a["min"], a["max"] = lo, hi
        accs.append(a)
        return len(accs) - 1

    ip = acc(add(P.tobytes(), 34962), 5126, "VEC3", len(P), P.min(axis=0).tolist(), P.max(axis=0).tolist())
    inr = acc(add(N.astype(np.float32).tobytes(), 34962), 5126, "VEC3", len(N))
    iu = acc(add(UV.tobytes(), 34962), 5126, "VEC2", len(UV))
    ii = acc(add(I.tobytes(), 34963), 5125, "SCALAR", len(I))
    iv = add(png)
    doc = {"asset": {"version": "2.0", "generator": "test"},
           "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": ip, "NORMAL": inr, "TEXCOORD_0": iu},
                                       "indices": ii, "material": 0}]}],
           "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [1, 0.9, 0.9, 1],
                                                   "baseColorTexture": {"index": 0}}}],
           "textures": [{"source": 0}], "images": [{"bufferView": iv, "mimeType": "image/png"}],
           "bufferViews": views, "accessors": accs,
           "buffers": [{"byteLength": sum(len(p) for p in parts)}]}
    blob = b"".join(parts)
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    blob += b"\x00" * ((-len(blob)) % 4)
    return (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob))
            + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\x00") + blob)


def strips_glb(n: int = 8, rows: int = 101) -> bytes:
    """n separate triangle strips, 2 * (rows - 1) triangles each, no texture."""
    parts, views, accs = [], [], []

    def add(data, target=None):
        pad = (-sum(len(p) for p in parts)) % 4
        if pad:
            parts.append(b"\x00" * pad)
        off = sum(len(p) for p in parts)
        parts.append(data)
        view = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            view["target"] = target
        views.append(view)
        return len(views) - 1

    def acc(view, ct, typ, count, lo=None, hi=None):
        a = {"bufferView": view, "componentType": ct, "type": typ, "count": count}
        if lo is not None:
            a["min"], a["max"] = lo, hi
        accs.append(a)
        return len(accs) - 1

    primitives = []
    for p in range(n):
        pts = []
        for r in range(rows):
            y = r / (rows - 1)
            pts.append((float(p), y, 0.0))
            pts.append((float(p) + 0.2, y, 0.0))
        idx = []
        for r in range(rows - 1):
            a = 2 * r
            idx += [(a, a + 1, a + 2), (a + 1, a + 3, a + 2)]
        P = np.array(pts, np.float32)
        I = np.array(idx, np.uint32).reshape(-1)
        ip = acc(add(P.tobytes(), 34962), 5126, "VEC3", len(P),
                 P.min(axis=0).tolist(), P.max(axis=0).tolist())
        ii = acc(add(I.tobytes(), 34963), 5125, "SCALAR", len(I))
        primitives.append({"attributes": {"POSITION": ip}, "indices": ii, "mode": 4})
    doc = {"asset": {"version": "2.0", "generator": "test"},
           "meshes": [{"primitives": primitives}],
           "bufferViews": views, "accessors": accs,
           "buffers": [{"byteLength": sum(len(part) for part in parts)}]}
    blob = b"".join(parts)
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    blob += b"\x00" * ((-len(blob)) % 4)
    return (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob))
            + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\x00") + blob)


class PreviewBytes(unittest.TestCase):
    def test_a_dense_mesh_comes_back_under_budget_and_valid(self):
        data = dense_glb()
        out = preview.preview_bytes(data, max_tris=20_000)
        self.assertLess(len(out), len(data) // 2)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "preview.glb")
            p.write_bytes(out)
            verts, tris = glb.load(p)
        self.assertLessEqual(len(tris), 20_000)
        self.assertGreater(len(tris), 5_000)  # still a shape, not a husk
        # The shape survives: the sphere's span is still ~2 on every axis.
        span = verts.max(axis=0) - verts.min(axis=0)
        for axis in range(3):
            self.assertGreater(span[axis], 1.8)

    def test_the_texture_shrinks_to_the_cap(self):
        out = preview.preview_bytes(dense_glb(), max_tris=20_000, max_texture=256)
        doc, blob = preview._chunks(out)
        (img,) = doc["images"]
        view = doc["bufferViews"][img["bufferView"]]
        raw = blob[view.get("byteOffset", 0):view.get("byteOffset", 0) + view["byteLength"]]
        with Image.open(io.BytesIO(raw)) as im:
            self.assertLessEqual(max(im.size), 256)

    def test_a_small_mesh_is_returned_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "small.glb")
            pts, faces = [], []
            glb.write_glb(src, *self._cube())
            data = src.read_bytes()
        self.assertEqual(preview.preview_bytes(data), data)

    def _cube(self):
        pts = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)], float)
        faces = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                          [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
        return pts, faces

    def test_the_output_is_deterministic(self):
        data = dense_glb(nu=60, nv=40)
        self.assertEqual(preview.preview_bytes(data, max_tris=2_000),
                         preview.preview_bytes(data, max_tris=2_000))

    def test_junk_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError):
            preview.preview_bytes(b"not a glb at all")

    def test_many_primitives_stay_inside_the_total_budget(self):
        # Eight strips of 200 triangles at a 1000 budget: a 128 floor on
        # each would promise 1024. The floor yields, and the file comes
        # back inside the total.
        self.assertEqual(preview._shares([200] * 8, 1000), [125] * 8)
        # Two primitives still keep the floor when the floors fit.
        self.assertEqual(preview._shares([10_000, 50], 1000)[1], 128)
        out = preview.preview_bytes(strips_glb(), max_tris=1000)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, "preview.glb")
            path.write_bytes(out)
            _verts, tris = glb.load(path)
        self.assertLessEqual(len(tris), 1000)
        self.assertGreater(len(tris), 0)


class BuildPreview(unittest.TestCase):
    def test_the_kept_file_is_never_touched(self):
        with tempfile.TemporaryDirectory() as d:
            src, dest = Path(d, "kept.glb"), Path(d, "cache", "preview.glb")
            src.write_bytes(dense_glb(nu=80, nv=55))
            before = src.read_bytes()
            stats = preview.build_preview(src, dest, max_tris=5_000)
            self.assertEqual(src.read_bytes(), before)
            self.assertEqual(stats["bytes_before"], len(before))
            self.assertLess(stats["bytes_after"], stats["bytes_before"])
            self.assertTrue(dest.is_file())


if __name__ == "__main__":
    unittest.main()
