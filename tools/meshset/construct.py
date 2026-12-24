"""Construction recipes for the mesh set's defect entries (#801).

Each recipe is a recorded, deterministic geometry edit over a kept
base mesh, and each carries the claim class it exists to prove. A
construction enrols only when the corroboration check for its class,
run on the constructed mesh, ends CORROBORATED — the expected verdict
is verified by the checks at enrolment, never asserted from the recipe.
`verify_construction` is that gate; harvest refuses a construction
whose check does not corroborate.

One construction stands outside the recipes: the corpus v2 harvest's
good-side variant (#945) — the head region scaled at a stated factor
to land inside its band, where proportion_break searches for a factor
that breaks it. It proves no claim class, so it carries no
EXPECTED_CLASS entry and `verify_construction` does not gate it; its
enrolment check was the settle's own read reproducing its denominated
target with the entry's gates clean. recreate.py dispatches it as
`head_scaled` for a source in the variant form.

Axes: points are (x, y, z), y up. A vertex's top fraction is
(ymax - y) / height — 0 at the crown, 1 at the feet — the same frame
corroborate.py's part regions are written in.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb

RECIPES = ("headless", "limb_removed", "fragmented", "proportion_break",
           "duplicated_part", "panel")

# The claim class each recipe exists to prove.
EXPECTED_CLASS = {
    "headless": "missing_part",
    "limb_removed": "missing_part",
    "fragmented": "detachment",
    "proportion_break": "proportion",
    "duplicated_part": "duplicated_part",
    "panel": "panel",
}


def _frame(pts: np.ndarray) -> tuple[float, float, float]:
    """(ymin, ymax, height) of a point cloud."""
    ymin, ymax = float(pts[:, 1].min()), float(pts[:, 1].max())
    return ymin, ymax, (ymax - ymin) or 1.0


def _top_frac(pts: np.ndarray) -> np.ndarray:
    ymin, ymax, height = _frame(pts)
    return (ymax - pts[:, 1]) / height


def _prune(pts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Drop vertices no face uses, remapping the faces."""
    used = np.unique(faces)
    remap = {int(old): new for new, old in enumerate(used)}
    return pts[used], np.vectorize(remap.get)(faces)


def headless(pts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The #718 recipe: remove every face whose vertices all sit above
    80% of the body's height — the head goes, the body stays coherent,
    and the machine gates (whose bands are cut over the mesh's own
    span) still pass what is left."""
    frac = _top_frac(pts)
    keep = [f for f in faces if not (frac[f] < 0.20).all()]
    return _prune(pts, np.array(keep, dtype=np.int64))


def limb_removed(pts: np.ndarray, faces: np.ndarray, side: str = "right"
                 ) -> tuple[np.ndarray, np.ndarray]:
    """Cut one leg at the hip: every face on the chosen side of the
    body's centre plane through the lower body goes, so what remains
    stands on one leg. The leg is the limb this construction removes
    because the leg is the limb the checks can settle on a real
    generated mesh: a removed leg empties its side of the leg region,
    a mass reading that holds against the case's input-silhouette
    reference. A removed ARM cannot be settled that way today — the
    arm check reads reach band by band, a generated torso sits wider
    than its input silhouette in nearly every band, and the one band
    the arm occupied cannot carry the reading (found at this set's
    enrolment; the evidence and the numbers are on #830)."""
    ymin, ymax, height = _frame(pts)
    centre_x = (float(pts[:, 0].min()) + float(pts[:, 0].max())) / 2.0
    sign = 1.0 if side == "right" else -1.0
    centroids = pts[faces].mean(axis=1)
    offset = sign * (centroids[:, 0] - centre_x) / height
    frac = _top_frac(pts)
    cfrac = frac[faces].mean(axis=1)
    out = (offset > 0.02) & (cfrac >= 0.50)
    keep = faces[~out]
    return _prune(pts, np.array(keep, dtype=np.int64))


def fragmented(pts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Split the body at a height band and offset the top piece
    sideways, clear of the body: two pieces, the largest holding under
    the one-body line. The cut is chosen on vertex counts so the top
    piece holds roughly 45% of the body — the bottom piece then holds
    the rest, and neither side reaches the 0.6 line."""
    frac = _top_frac(pts)
    best = None
    for cut in np.arange(0.25, 0.65, 0.01):
        share = float((frac < cut).mean())
        if best is None or abs(share - 0.45) < abs(best[1] - 0.45):
            best = (float(cut), share)
    cut = best[0]
    upper_verts = np.array([i for i in range(len(pts)) if frac[i] < cut])
    ymin, ymax, height = _frame(pts)
    shifted = pts[upper_verts] + np.array([1.2 * height, 0.0, 0.0])
    remap = {int(old): len(pts) + n for n, old in enumerate(upper_verts)}
    faces = faces.copy()
    upper_faces = [i for i, f in enumerate(faces) if (frac[f] < cut).all()]
    for i in upper_faces:
        faces[i] = [remap[int(v)] for v in faces[i]]
    return np.vstack([pts, shifted]), faces


def proportion_break(pts: np.ndarray, faces: np.ndarray, gates: dict
                     ) -> tuple[np.ndarray, np.ndarray]:
    """Scale the head region outward around its own centre until the
    declared head measure reads wide past its band — the break the
    proportion check exists to corroborate. The factor is searched,
    not assumed: the first factor whose check_glb verdict carries the
    head's high token wins."""
    from depthdriver.drivers import proportion

    frac = _top_frac(pts)
    head_rows = [r for r in gates.get("measures") or [] if r.get("id") == "head"]
    if not head_rows:
        raise ValueError("proportion_break needs a declared head measure")
    token = head_rows[0].get("high")
    head = frac < 0.22
    centre = pts[head].mean(axis=0)
    import tempfile

    for factor in (1.3, 1.6, 2.0, 2.5, 3.0):
        out = pts.copy()
        scaled = centre + (pts[head] - centre) * np.array([factor, 1.0, factor])
        out[head] = scaled
        with tempfile.NamedTemporaryFile(suffix=".glb", delete=False) as fh:
            tmp = Path(fh.name)
        try:
            glb.write_glb(tmp, out, faces)
            verdict = proportion.check_glb(tmp, gates)
        finally:
            tmp.unlink(missing_ok=True)
        if token and any(token in f for f in verdict.get("failed") or []):
            return out, faces
    raise ValueError("no scale factor made the head measure read wide")


def head_scaled(pts: np.ndarray, faces: np.ndarray, factor: float
                ) -> tuple[np.ndarray, np.ndarray]:
    """Scale the head region around its own centre by a stated factor
    — the corpus v2 variant construction (#945): proportion_break's
    frame (the top 22% of the figure's height, x/z about the head's
    centre) with the factor given, landing the head measure at the
    entry's denominated place inside its band rather than past it.
    The factor is the entry's own record; nothing is searched."""
    frac = _top_frac(pts)
    head = frac < 0.22
    centre = pts[head].mean(axis=0)
    out = pts.copy()
    out[head] = centre + (pts[head] - centre) * np.array([factor, 1.0, factor])
    return out, faces


def duplicated_part(pts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Append a copy of the head band as a second mass beside the
    first. The copy is also a second component — the manifest says
    both, so no configuration is credited with 'duplication' for
    merely smelling detachment."""
    frac = _top_frac(pts)
    head_faces = [f for f in faces if (frac[f] < 0.22).all()]
    head_verts = np.unique(np.array(head_faces, dtype=np.int64))
    width = float(pts[head_verts][:, 0].max() - pts[head_verts][:, 0].min()) or 0.1
    shifted = pts[head_verts] + np.array([1.6 * width, 0.0, 0.0])
    remap = {int(old): len(pts) + n for n, old in enumerate(head_verts)}
    extra = np.array([[remap[int(v)] for v in f] for f in head_faces], dtype=np.int64)
    return np.vstack([pts, shifted]), np.vstack([faces, extra])


def panel(pts: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Append a thin, wide plate behind the body — the mesh carrying
    its background as a solid (#641's defect, constructed)."""
    lo = pts.min(axis=0)
    hi = pts.max(axis=0)
    height = float(hi[1] - lo[1]) or 1.0
    width = float(hi[0] - lo[0]) or 1.0
    z = float(lo[2]) - 0.05 * height
    thick = 0.02 * height
    x0, x1 = float(lo[0]) - 0.15 * width, float(hi[0]) + 0.15 * width
    y0, y1 = float(lo[1]) - 0.05 * height, float(hi[1]) + 0.05 * height
    corners = np.array([
        [x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z],
        [x0, y0, z - thick], [x1, y0, z - thick], [x1, y1, z - thick], [x0, y1, z - thick],
    ])
    base = len(pts)
    tris = [(0, 1, 2), (0, 2, 3), (5, 4, 7), (5, 7, 6),
            (0, 4, 5), (0, 5, 1), (1, 5, 6), (1, 6, 2),
            (2, 6, 7), (2, 7, 3), (3, 7, 4), (3, 4, 0)]
    extra = np.array([[base + v for v in t] for t in tris], dtype=np.int64)
    return np.vstack([pts, corners]), np.vstack([faces, extra])


BUILDERS = {
    "headless": lambda pts, faces, **kw: headless(pts, faces),
    "limb_removed": lambda pts, faces, **kw: limb_removed(pts, faces, kw.get("side", "right")),
    "fragmented": lambda pts, faces, **kw: fragmented(pts, faces),
    "proportion_break": lambda pts, faces, **kw: proportion_break(pts, faces, kw["gates"]),
    "head_scaled": lambda pts, faces, **kw: head_scaled(pts, faces, kw["factor"]),
    "duplicated_part": lambda pts, faces, **kw: duplicated_part(pts, faces),
    "panel": lambda pts, faces, **kw: panel(pts, faces),
}


def build(recipe: str, base_glb: Path, out_glb: Path, **kw) -> Path:
    """Run one recipe over a base GLB and write the construction."""
    pts, faces = glb.load(Path(base_glb))
    pts = np.asarray(pts, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    new_pts, new_faces = BUILDERS[recipe](pts, faces, **kw)
    glb.write_glb(Path(out_glb), new_pts, new_faces)
    return Path(out_glb)


def verify_construction(recipe: str, glb_path: Path, reference_path: Path | None,
                        *, declared_parts=None, gates: dict | None = None,
                        side: str | None = None) -> dict:
    """The enrolment gate for a construction: the corroboration check
    for the recipe's claim class, run on the constructed mesh, must end
    CORROBORATED. Returns the settled claim (its outcome is the
    verdict on the construction)."""
    ctx = cor.load_context(Path(glb_path), reference_path)
    cls = EXPECTED_CLASS[recipe]
    part = {"headless": "head", "limb_removed": "leg",
            "duplicated_part": "head", "proportion_break": "head"}.get(recipe)
    claim = {"class": cls, "part": part,
             "side": side if recipe == "limb_removed" else None,
             "direction": "high" if cls == "proportion" else None,
             "view": None, "text": f"construction recipe {recipe}"}
    return cor.check_claim(claim, ctx, declared_parts=declared_parts, gates=gates)
