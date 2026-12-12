"""A preview-grade copy of a mesh: the same shape, a fraction of the weight.

The studio's mesh viewer used to fetch the kept file itself — a Hunyuan
body is ~2 MB and ~110k triangles, the largest on the reference machine
5.7 MB and ~310k — and a review queue full of those, each in its own
WebGL context, froze the page (issue #708). The viewer only ever judges
shape, so the studio serves it a derivative instead:

- triangles are cut to a budget by vertex clustering (vertices in a
  grid cell merge to their average; degenerate triangles drop out),
- embedded textures shrink to a maximum side,
- the kept file is never touched — this module only reads it and
  writes a separate file beside it.

Node transforms are baked and skins/animations are dropped: a preview
shows the model's resting shape, which is what a review judges. A file
the reader cannot understand (a compressed GLB, say) raises ValueError
and the caller falls back to serving the original — a preview that
cannot be made must never break the review.
"""
from __future__ import annotations

import io
import json
import struct
from pathlib import Path

import numpy as np

from depthdriver.mesh import glb

MAX_TRIS = 30_000
MAX_TEXTURE = 512


def _chunks(data: bytes) -> tuple[dict, bytes]:
    """(the JSON document, the binary chunk) of GLB bytes.

    The container split lives in ``depthdriver.mesh.glb.parse_glb`` so
    the package has one GLB reader (issue #949). Node transforms,
    materials and texture coordinates stay in this module.
    """
    return glb.parse_glb(data)

_DTYPES = {5120: np.dtype("<i1"), 5121: np.dtype("<u1"), 5122: np.dtype("<i2"),
           5123: np.dtype("<u2"), 5125: np.dtype("<u4"), 5126: np.dtype("<f4")}
_NORM = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}
_COMPS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _read(doc: dict, blob: bytes, index: int) -> np.ndarray:
    """One accessor as float32 rows, with glTF normalization applied."""
    acc = doc["accessors"][index]
    comps = _COMPS[acc["type"]]
    dtype = _DTYPES[acc["componentType"]]
    count = acc["count"]
    if "bufferView" not in acc:
        return np.zeros((count, comps), np.float32)
    view = doc["bufferViews"][acc["bufferView"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", 0) or dtype.itemsize * comps
    if stride == dtype.itemsize * comps:
        raw = np.frombuffer(blob, dtype, count * comps, start).reshape(count, comps)
    else:
        raw = np.empty((count, comps), dtype)
        for i in range(count):
            raw[i] = np.frombuffer(blob, dtype, comps, start + i * stride)
    out = raw.astype(np.float32)
    if acc.get("normalized") and acc["componentType"] in _NORM:
        out = np.maximum(out / _NORM[acc["componentType"]], -1.0)
    return out


def _read_indices(doc: dict, blob: bytes, prim: dict, count: int) -> np.ndarray:
    if "indices" not in prim:
        return np.arange(count, dtype=np.int64)
    acc = doc["accessors"][prim["indices"]]
    dtype = _DTYPES[acc["componentType"]]
    view = doc["bufferViews"][acc["bufferView"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", 0) or dtype.itemsize
    if stride == dtype.itemsize:
        return np.frombuffer(blob, dtype, acc["count"], start).astype(np.int64)
    return np.array([np.frombuffer(blob, dtype, 1, start + i * stride)[0]
                     for i in range(acc["count"])], dtype=np.int64)


def _node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], np.float64).reshape(4, 4).T.copy()
    t = node.get("translation", [0, 0, 0])
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    m = np.eye(4)
    m[:3, :3] = rot * np.array(s)
    m[:3, 3] = t
    return m


def _primitives(doc: dict, blob: bytes) -> list[dict]:
    """Every triangle primitive, transforms baked, attributes as rows:
    P (n×3), N (n×3 or None), UV (n×2 or None), C (n×4), idx (m×3),
    factor (4,), image (source image index or None)."""
    required = [e for e in doc.get("extensionsRequired") or []
                if any(k in e.lower() for k in ("draco", "meshopt", "quantiz"))]
    if required:
        raise ValueError(f"compressed GLB ({', '.join(required)}) cannot be previewed")
    nodes = doc.get("nodes") or []
    scenes = doc.get("scenes") or []
    roots = (scenes[doc.get("scene", 0)]["nodes"] if scenes
             else list(range(len(nodes))))
    out: list[dict] = []

    def add_prim(prim: dict, world: np.ndarray) -> None:
        if prim.get("mode", 4) != 4:
            return
        attrs = prim["attributes"]
        pos = _read(doc, blob, attrs["POSITION"])
        hom = np.concatenate([pos, np.ones((len(pos), 1), np.float32)], 1)
        world_p = (hom @ world.T)[:, :3].astype(np.float32)
        nrm = None
        if "NORMAL" in attrs:
            raw_n = _read(doc, blob, attrs["NORMAL"])
            nmat = np.linalg.inv(world[:3, :3]).T
            nrm = raw_n @ nmat.T
            ln = np.linalg.norm(nrm, axis=1, keepdims=True)
            nrm = (nrm / np.where(ln == 0, 1, ln)).astype(np.float32)
        uv = _read(doc, blob, attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else None
        col = np.ones((len(pos), 4), np.float32)
        if "COLOR_0" in attrs:
            raw_c = _read(doc, blob, attrs["COLOR_0"])
            col[:, :raw_c.shape[1]] = raw_c
        mat = (doc.get("materials") or [{}])[prim["material"]] \
            if "material" in prim and doc.get("materials") else {}
        pbr = mat.get("pbrMetallicRoughness") or {}
        # The colour the studio viewer actually shows: its own
        # default factor is 0.8 grey when a file names none, so
        # the effective factor is baked here and the preview's
        # own materials declare a factor of 1 (see _write).
        factor = np.array(pbr.get("baseColorFactor") or [0.8, 0.8, 0.8, 1], np.float32)
        col = col * factor
        image = None
        if pbr.get("baseColorTexture") is not None:
            tex = doc["textures"][pbr["baseColorTexture"]["index"]]
            image = tex.get("source")
        idx = _read_indices(doc, blob, prim, len(pos)).reshape(-1, 3)
        out.append({"P": world_p, "N": nrm, "UV": uv, "C": col,
                    "idx": idx, "image": image})

    def walk(ni: int, parent: np.ndarray) -> None:
        node = nodes[ni]
        world = parent @ _node_matrix(node)
        if "mesh" in node:
            for prim in doc["meshes"][node["mesh"]]["primitives"]:
                add_prim(prim, world)
        for child in node.get("children") or []:
            walk(child, world)

    if roots:
        for ni in roots:
            walk(ni, np.eye(4))
    else:
        # No scene at all (the repo's own fixture writer makes these):
        # every mesh in the file, untransformed — the same reading
        # depthdriver.mesh.glb.load gives it.
        for mesh in doc.get("meshes") or []:
            for prim in mesh["primitives"]:
                add_prim(prim, np.eye(4))
    if not out:
        raise ValueError("GLB has no triangle mesh")
    return out


def _cluster(prim: dict, cell: float) -> dict:
    """Merge vertices sharing a grid cell; drop the triangles that fold."""
    P = prim["P"]
    keys = np.floor(P / cell).astype(np.int64)
    _, inverse = np.unique(keys, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    n = int(inverse.max()) + 1 if len(inverse) else 0

    def avg(rows: np.ndarray) -> np.ndarray:
        sums = np.zeros((n, rows.shape[1]), np.float64)
        np.add.at(sums, inverse, rows)
        counts = np.bincount(inverse, minlength=n).astype(np.float64)
        return (sums / counts[:, None]).astype(np.float32)

    idx = inverse[prim["idx"]]
    keep = (idx[:, 0] != idx[:, 1]) & (idx[:, 1] != idx[:, 2]) & (idx[:, 0] != idx[:, 2])
    idx = idx[keep]
    if not len(idx):
        return {"P": avg(P), "N": None, "UV": None, "C": avg(prim["C"]),
                "idx": idx, "image": prim["image"]}
    new_p = avg(P)
    a, b, c = new_p[idx[:, 0]], new_p[idx[:, 1]], new_p[idx[:, 2]]
    area2 = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    idx = idx[area2 > 1e-12]
    used = np.unique(idx)
    remap = np.full(len(new_p), -1, np.int64)
    remap[used] = np.arange(len(used))
    out = {"P": new_p[used], "idx": remap[idx], "image": prim["image"],
           "C": avg(prim["C"])[used]}
    out["N"] = None
    if prim["N"] is not None:
        nrm = avg(prim["N"])
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        out["N"] = (nrm / np.where(ln == 0, 1, ln)).astype(np.float32)[used]
    out["UV"] = avg(prim["UV"])[used] if prim["UV"] is not None else None
    return out


def _decimate(prim: dict, budget: int) -> dict:
    tris = len(prim["idx"])
    if tris <= budget:
        return prim
    span = prim["P"].max(axis=0) - prim["P"].min(axis=0)
    diag = float(np.linalg.norm(span)) or 1.0
    cell = diag / 128.0
    best = prim
    for _ in range(10):
        cand = _cluster(prim, cell)
        best = cand
        if len(cand["idx"]) <= budget:
            break
        cell *= 1.6
    return best


def _shrink_image(doc: dict, blob: bytes, index: int,
                  max_side: int) -> tuple[bytes, str, bool]:
    """(bytes, mime, changed) for one embedded image, shrunk to max_side."""
    from PIL import Image

    img = doc["images"][index]
    view = doc["bufferViews"][img["bufferView"]]
    start = view.get("byteOffset", 0)
    data = blob[start:start + view["byteLength"]]
    with Image.open(io.BytesIO(data)) as im:
        im.load()
        if max(im.size) <= max_side:
            return data, img.get("mimeType") or "image/png", False
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
            im.convert("RGBA").save(buf, "PNG")
            return buf.getvalue(), "image/png", True
        im.convert("RGB").save(buf, "JPEG", quality=82)
        return buf.getvalue(), "image/jpeg", True


def _write(prims: list[dict], images: list[tuple[bytes, str]]) -> bytes:
    bin_parts: list[bytes] = []
    views: list[dict] = []
    accessors: list[dict] = []

    def add_view(data: bytes, target: int | None = None) -> int:
        pad = (-sum(len(p) for p in bin_parts)) % 4
        if pad:
            bin_parts.append(b"\x00" * pad)
        off = sum(len(p) for p in bin_parts)
        bin_parts.append(data)
        view = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target is not None:
            view["target"] = target
        views.append(view)
        return len(views) - 1

    def add_accessor(view: int, ctype: int, typ: str, count: int,
                     lo: list | None = None, hi: list | None = None) -> int:
        acc = {"bufferView": view, "componentType": ctype, "type": typ, "count": count}
        if lo is not None:
            acc["min"] = lo
        if hi is not None:
            acc["max"] = hi
        accessors.append(acc)
        return len(accessors) - 1

    img_views = [add_view(data) for data, _ in images]
    out_prims = []
    materials = []
    textures = []
    out_images = []
    for prim in prims:
        P, idx = prim["P"], prim["idx"]
        attrs = {}
        attrs["POSITION"] = add_accessor(
            add_view(P.astype("<f4").tobytes(), 34962), 5126, "VEC3", len(P),
            P.min(axis=0).tolist(), P.max(axis=0).tolist())
        if prim["N"] is not None:
            attrs["NORMAL"] = add_accessor(
                add_view(prim["N"].astype("<f4").tobytes(), 34962), 5126, "VEC3", len(prim["N"]))
        if prim["UV"] is not None:
            attrs["TEXCOORD_0"] = add_accessor(
                add_view(prim["UV"].astype("<f4").tobytes(), 34962), 5126, "VEC2", len(prim["UV"]))
        attrs["COLOR_0"] = add_accessor(
            add_view(prim["C"].astype("<f4").tobytes(), 34962), 5126, "VEC4", len(prim["C"]))
        flat = idx.reshape(-1)
        itype, idtype = (5125, "<u4") if len(P) > 65535 else (5123, "<u2")
        # Every preview prim carries a material whose factor is 1: the
        # source's effective colour already lives in COLOR_0 (see
        # _primitives), so the viewer must not multiply it in twice.
        pbr = {"baseColorFactor": [1, 1, 1, 1]}
        if prim["image"] is not None:
            data, mime = images[prim["image"]]
            out_images.append({"bufferView": img_views[prim["image"]], "mimeType": mime})
            textures.append({"source": len(out_images) - 1})
            pbr["baseColorTexture"] = {"index": len(textures) - 1}
        materials.append({"pbrMetallicRoughness": pbr, "alphaMode": "OPAQUE"})
        out_prims.append({"attributes": attrs,
                          "indices": add_accessor(
                              add_view(flat.astype(idtype).tobytes(), 34963),
                              itype, "SCALAR", len(flat)),
                          "mode": 4, "material": len(materials) - 1})
    blob = b"".join(bin_parts)
    doc = {"asset": {"version": "2.0", "generator": "DepthDriver preview"},
           "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": out_prims}], "materials": materials,
           "bufferViews": views, "accessors": accessors,
           "buffers": [{"byteLength": len(blob)}]}
    if textures:
        doc["textures"] = textures
        doc["images"] = out_images
        doc["samplers"] = [{"magFilter": 9729, "minFilter": 9729,
                            "wrapS": 33071, "wrapT": 33071}]
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    blob += b"\x00" * ((-len(blob)) % 4)
    return (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob))
            + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\x00") + blob)


def _shares(counts: list[int], max_tris: int) -> list[int]:
    """Triangles each primitive may keep. The share is proportional, and at
    least 128 when those floors still fit the budget. When the floors alone
    would pass it, the floor yields: the preview promises a total, and a
    file of many primitives must not buy its way past that total."""
    total = sum(counts)
    if not total:
        return [max_tris for _ in counts]
    floor = 128 if 128 * len(counts) <= max_tris else 0
    return [max(floor, round(max_tris * count / total)) for count in counts]


def preview_bytes(data: bytes, *, max_tris: int = MAX_TRIS,
                  max_texture: int = MAX_TEXTURE) -> bytes:
    """The preview-grade GLB for a GLB's bytes. When the source already
    fits the budget it is returned unchanged."""
    doc, blob = _chunks(data)
    prims = _primitives(doc, blob)
    total = sum(len(p["idx"]) for p in prims)
    images: dict[int, tuple[bytes, str]] = {}
    shrunk = False
    for prim in prims:
        if prim["image"] is not None and prim["image"] not in images:
            raw, mime, changed = _shrink_image(doc, blob, prim["image"], max_texture)
            images[prim["image"]] = (raw, mime)
            shrunk = shrunk or changed
    if total <= max_tris and not shrunk:
        return data
    out = [_decimate(prim, share)
           for prim, share in zip(prims, _shares([len(p["idx"]) for p in prims], max_tris))]
    kept = [p for p in out if len(p["idx"])]
    if kept:
        out = kept
    ordered = [images[i] for i in sorted(images)]
    remap = {old: n for n, old in enumerate(sorted(images))}
    for prim in out:
        if prim["image"] is not None:
            prim["image"] = remap[prim["image"]]
    return _write(out, ordered)


def build_preview(src: Path, dest: Path, *, max_tris: int = MAX_TRIS,
                  max_texture: int = MAX_TEXTURE) -> dict:
    """Write the preview of `src` at `dest` (atomically) and report the
    before/after weight. The source file is only read."""
    src = Path(src)
    data = src.read_bytes()
    out = preview_bytes(data, max_tris=max_tris, max_texture=max_texture)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_bytes(out)
    tmp.replace(dest)
    return {"bytes_before": len(data), "bytes_after": len(out)}
