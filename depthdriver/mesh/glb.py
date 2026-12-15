"""Read a binary glTF (.glb) and check that the mesh is one body.

Three checks, all on vertex positions and triangles:
  holes       the height axis is cut into `bands` equal bands; a band with no vertices is a gap (the failure where a head
              floats away from a body).
  size        the height span must be at least `min_span` (model units) and the mesh must have `min_verts` vertices.
  one piece   the largest connected piece must hold at least `min_share` of the vertices that triangles use; a shred
              made of many loose pieces fails.

glTF says height is Y (``up="y"``); Blender shows that axis as Z after import. Every mesh primitive in the file is
read and merged; node transforms are not applied (the check is about shape, not placement). Only float positions and
unsigned 8/16/32-bit indices are supported; anything else is reported as a bad input, not guessed.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

FLOAT = 5126
INDEX_TYPES = {5121: np.dtype("<u1"), 5123: np.dtype("<u2"), 5125: np.dtype("<u4")}
AXES = {"x": 0, "y": 1, "z": 2}


def parse_glb(data: bytes) -> tuple[dict, bytes]:
    """(the JSON document, the binary chunk) of GLB bytes.

    One container reader for the package. ``read_chunks`` and the mesh
    preview both enter here, so a change to how a chunk is found lands
    once (issue #949). The preview still applies node transforms,
    materials and texture coordinates itself; this function only splits
    the container. A file with no scene is still a valid document —
    callers that walk scenes keep their own fallback.
    """
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a .glb (binary glTF) file")
    n, kind = struct.unpack_from("<I4s", data, 12)
    if kind != b"JSON":
        raise ValueError("GLB has no JSON chunk")
    doc = json.loads(data[20:20 + n])
    at = 20 + n
    at += (-at) % 4
    blob = b""
    if at + 8 <= len(data):
        blen, bkind = struct.unpack_from("<I4s", data, at)
        if bkind == b"BIN\x00":
            blob = data[at + 8:at + 8 + blen]
    return doc, blob


def read_chunks(path) -> tuple[dict, bytes]:
    """(the JSON document, the binary chunk) of a .glb."""
    path = Path(path)
    try:
        return parse_glb(path.read_bytes())
    except ValueError as exc:
        raise ValueError(f"{path.name}: {exc}") from exc


def _accessor(doc: dict, blob: bytes, index: int, dtype: np.dtype, comps: int) -> np.ndarray:
    acc = doc["accessors"][index]
    if "bufferView" not in acc:
        return np.zeros((acc["count"], comps), dtype)
    view = doc["bufferViews"][acc["bufferView"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", 0) or dtype.itemsize * comps
    count = acc["count"]
    if start + (count - 1) * stride + dtype.itemsize * comps > len(blob) and count:
        raise ValueError("an accessor reaches past the end of the binary chunk")
    if stride == dtype.itemsize * comps:
        return np.frombuffer(blob, dtype, count * comps, start).reshape(count, comps)
    rows = np.empty((count, comps), dtype)
    for i in range(count):
        rows[i] = np.frombuffer(blob, dtype, comps, start + i * stride)
    return rows


def load(path) -> tuple[np.ndarray, np.ndarray]:
    """(vertices N x 3 float32, triangles M x 3 int64) of every primitive, merged. Point clouds give no triangles."""
    path = Path(path)
    doc, blob = read_chunks(path)
    pts, tris, base = [], [], 0
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "POSITION" not in prim.get("attributes", {}):
                continue
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            if acc.get("componentType") != FLOAT or acc.get("type") != "VEC3":
                raise ValueError(f"{path.name}: positions are not float vectors")
            p = _accessor(doc, blob, prim["attributes"]["POSITION"], np.dtype("<f4"), 3).astype(np.float32)
            pts.append(p)
            if "indices" in prim and prim.get("mode", 4) == 4:
                iacc = doc["accessors"][prim["indices"]]
                dt = INDEX_TYPES.get(iacc.get("componentType"))
                if dt is None or iacc.get("type") != "SCALAR":
                    raise ValueError(f"{path.name}: indices are not unsigned integers")
                idx = _accessor(doc, blob, prim["indices"], dt, 1).reshape(-1).astype(np.int64)
                idx = idx[: len(idx) - len(idx) % 3].reshape(-1, 3)
                if len(idx) and int(idx.max()) >= len(p):
                    raise ValueError(f"{path.name}: an index points past the last vertex")
                tris.append(idx + base)
            base += len(p)
    if not pts:
        raise ValueError(f"{path.name} has no mesh with positions")
    return np.concatenate(pts), (np.concatenate(tris) if tris else np.zeros((0, 3), np.int64))


# The hooking rounds pieces() may spend. Each round hooks every piece
# to its smallest neighbouring piece and compresses the hooks to roots,
# so a round that merges anything at least halves the piece count and
# log2(n_verts) rounds always suffice; 64 covers any vertex count a
# file can name. The label propagation this replaced was bounded only
# by range(n_verts + 1): a shuffled vertex order spent 448 rounds on a
# 2,000-vertex chain in the #2092 diagnosis, each round a full pass
# over the face array — the same stall shape as the raster's, one
# floor down.
_PIECES_MAX_ROUNDS = 64


def pieces(faces: np.ndarray, n_verts: int) -> np.ndarray:
    """Connected-piece label of every vertex (vertices no triangle uses keep their own label): the smallest
    vertex index of the vertex's piece, by Borůvka-style hooking.

    Each round, every piece hooks to the smallest piece it shares a
    triangle with and the hooks are pointer-jumped to their roots, so
    the labelling is exact whenever the rounds stop (no triangle
    crosses between two labels) and the round count is bounded by
    _PIECES_MAX_ROUNDS regardless of the mesh's size or vertex order.
    Exhausting the rounds raises rather than returning a labelling
    that might still split a piece."""
    labels = np.arange(n_verts)
    if len(faces) == 0:
        return labels
    parent = np.arange(n_verts)
    for _ in range(_PIECES_MAX_ROUNDS):
        hooks = np.arange(n_verts)
        merged = False
        for i, j in ((0, 1), (1, 2), (0, 2)):
            ru, rv = parent[faces[:, i]], parent[faces[:, j]]
            hi, lo = np.maximum(ru, rv), np.minimum(ru, rv)
            if (hi != lo).any():
                merged = True
                np.minimum.at(hooks, hi, lo)
        if not merged:
            return parent
        while True:  # pointer jumping: compress the hooks to roots
            jumped = hooks[hooks]
            if (jumped == hooks).all():
                break
            hooks = jumped
        parent = hooks[parent]
    raise ValueError("the piece labels did not converge")


def largest_share(faces: np.ndarray, n_verts: int | None = None) -> tuple[float, int]:
    """(share of the vertices that triangles use which sit in the largest piece, number of pieces).

    A face array with no triangles has no pieces to read: refused in
    plain words rather than answered with a vacuous (1.0, 0) — a point
    cloud is not a body whose largest piece holds all of it. Callers
    that can meet an empty mesh say what it means in their own surface
    first (corroborate's INDETERMINATE, the meshset enrolment's
    unmeasured share)."""
    if len(faces) == 0:
        raise ValueError("no triangles to read pieces from")
    n = int(n_verts if n_verts is not None else faces.max() + 1)
    labels = pieces(faces, n)
    used = np.unique(faces)
    _vals, counts = np.unique(labels[used], return_counts=True)
    return float(counts.max() / len(used)), int(len(counts))


def height_report(points: np.ndarray, up: str = "y", bands: int = 10, min_span: float = 0.0, min_verts: int = 1) -> dict:
    """Band the height axis. An empty band, a short span or too few vertices fails."""
    if bands < 2:
        raise ValueError("bands must be at least 2")
    if up not in AXES:
        raise ValueError("up is x, y or z")
    ys = np.asarray(points, np.float64).reshape(-1, 3)[:, AXES[up]]
    if len(ys) == 0:
        return {"verts": 0, "span": 0.0, "bands": [], "empty": [], "ok": False, "reason": "no vertices"}
    lo, hi = float(ys.min()), float(ys.max())
    span = hi - lo
    counts = np.zeros(bands, int)
    if span > 0:
        idx = np.minimum(bands - 1, ((ys - lo) / span * bands).astype(int))
        counts = np.bincount(idx, minlength=bands)
    empty = [int(i) for i in np.nonzero(counts == 0)[0]]
    reason = ""
    if empty:
        reason = "empty height band"
    elif span < min_span:
        reason = "height span is short"
    elif len(ys) < min_verts:
        reason = "too few vertices"
    return {"verts": int(len(ys)), "span": round(span, 4), "range": [round(lo, 4), round(hi, 4)], "bands": [int(c) for c in counts],
            "empty": empty, "ok": reason == "", "reason": reason}


def analyse(points: np.ndarray, faces: np.ndarray, up: str = "y", bands: int = 10, min_span: float = 0.0, min_verts: int = 1,
            min_share: float = 0.6) -> dict:
    """The full check on positions and triangles. `ok` false carries a `reason`.

    A mesh with no triangles is not a body at all — it fails however
    its vertices read, because there is nothing in the file to be one
    piece *of*."""
    rep = height_report(points, up, bands, min_span, min_verts)
    rep["triangles"] = int(len(faces))
    if len(points):
        p = np.asarray(points, np.float64)
        rep["bbox"] = [[round(float(v), 4) for v in p.min(axis=0)], [round(float(v), 4) for v in p.max(axis=0)]]
    # No triangles: the piece count is honestly zero, and the share has
    # nothing to be a share of, so it stays unmeasured (None) — the
    # historical 1.0 / 0 pair certified a point cloud as one body
    # whenever the height leg passed on the vertices alone. Triangles
    # the height leg already refused were never measured either —
    # publishing 1.0 / 1 there told a consumer the body was one solid
    # piece.
    if len(faces) == 0:
        rep["share"], rep["pieces"] = None, 0
        if rep["ok"]:
            rep["ok"], rep["reason"] = False, "no triangles"
    elif rep["ok"]:
        share, n_pieces = largest_share(faces, len(points))
        rep["share"], rep["pieces"] = round(share, 4), n_pieces
        if share < min_share:
            rep["ok"], rep["reason"] = False, "fragmented"
    else:
        rep["share"] = rep["pieces"] = None
    return rep


def check(path, **kw) -> dict:
    """analyse() on a .glb file. Keywords: up, bands, min_span, min_verts, min_share."""
    pts, faces = load(path)
    rep = analyse(pts, faces, **kw)
    rep["file"] = str(path)
    return rep


def write_glb(path, points: np.ndarray, faces: np.ndarray | None = None) -> Path:
    """Write positions (and triangles) as a minimal .glb. For tests and for building small fixtures in code."""
    pos = np.asarray(points, "<f4")
    pos_bytes = pos.tobytes()
    idx = np.asarray(faces, "<u4").tobytes() if faces is not None and len(faces) else b""
    blob = pos_bytes + idx
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes)}]
    pos_acc: dict = {"bufferView": 0, "componentType": FLOAT, "count": len(points), "type": "VEC3"}
    if len(pos):
        # Importers use the accessor bounds; a POSITION with no min/max is
        # legal glTF but several of them warn or skip the primitive.
        lo = pos.min(axis=0)
        hi = pos.max(axis=0)
        pos_acc["min"] = [float(v) for v in lo]
        pos_acc["max"] = [float(v) for v in hi]
    accs = [pos_acc]
    prim: dict = {"attributes": {"POSITION": 0}}
    if idx:
        views.append({"buffer": 0, "byteOffset": len(pos_bytes), "byteLength": len(idx)})
        accs.append({"bufferView": 1, "componentType": 5125, "count": int(np.asarray(faces).size), "type": "SCALAR"})
        prim["indices"] = 1
    # A mesh with no scene and no node is invisible to an importer: Blender
    # (and any glTF loader that instantiates the default scene) creates no
    # object. DepthDriver's own load() reads meshes directly, so the missing
    # scene never showed up in DD's tests (issue #1034).
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0}],
           "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accs,
           "meshes": [{"primitives": [prim]}]}
    raw = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    raw += b" " * (-len(raw) % 4)
    blob += b"\x00" * (-len(blob) % 4)
    body = struct.pack("<I4s", len(raw), b"JSON") + raw + struct.pack("<I4s", len(blob), b"BIN\x00") + blob
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body)
    return out
