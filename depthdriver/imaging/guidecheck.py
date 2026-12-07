"""Verify-against-the-guide: fit a generated frame back onto its guide
render and score how well the drawing agrees with the guide's geometry.

The architecture is borrowed from spritecast (thank-you-repos audit
2026-12-06 §7): a deterministic guide render carries the pose, proportions,
camera angle and shadow; an image model only redraws over it; and every
drawing is fitted back onto its render and checked against it. Failures are
REDRAWN and the better drawing kept — a wrong-pose frame is never squeezed
or warped to fit. This module is the check half of that loop, and it is
pure image/geometry work: no model, no GPU.

Architecture only: spritecast is MIT per its README and repo metadata, but
its LICENSE file was not read line-by-line during the audit, so no code is
copied from it; everything here is DepthDriver's own.

What the guide data actually supports, and what is therefore measured:

* **Silhouette overlap.** Both pictures are read as alpha masks (an opaque
  picture's mask is its non-background extent is NOT guessed — a picture
  with no transparency is compared by its luminance-against-corner
  background only when the guide itself is opaque; in practice guides and
  frames both carry alpha). The frame is fitted onto the guide by a bounded
  integer translation search that maximises overlap — fitting is a search
  over placement, never a warp: scale and shape are not changed to fit.
* **Bounding-box agreement** between the fitted frame and the guide.
* **Centroid agreement**, as a fraction of the guide's diagonal.
* **Where the disagreement is**: the canvas is split into a 3 x 3 grid and
  the worst cell is named in plain words ("upper right", "centre"), so a
  redraw request — and a person — can see which part moved. A limb that
  moved shows up as disagreement concentrated in the cells it left and
  entered.

Thresholds are parameters with plain-words defaults. The result is the
Verify shape every checker returns: {ok, fail, checked, message} plus the
scores, the fit that was found, the worst region, a `next` step that is
only ever "keep" or "redraw" (never "warp"), and a `notProven` list saying
what a pass did not establish.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import GUIDE_CHECK_NOT_PROVEN, not_proven

# Defaults: a frame that keeps at least 80% silhouette overlap with its
# guide, whose box agrees to 70%, and whose centre sits within 5% of the
# guide's diagonal, is keeping the guide's pose and proportions.
MIN_IOU = 0.80
MIN_BOX_IOU = 0.70
MAX_CENTROID_SHIFT = 0.05

_ROWS = ("upper", "middle", "lower")
_COLS = ("left", "centre", "right")


def _mask(im: Image.Image) -> np.ndarray:
    """The picture's silhouette: alpha where it has any, else luminance
    differing from the corner (background) colour."""
    rgba = im.convert("RGBA")
    alpha = np.asarray(rgba)[:, :, 3]
    if int(alpha.min()) < 250:
        return alpha > 127
    rgb = np.asarray(rgba.convert("RGB")).astype(int)
    corner = rgb[0, 0]
    return np.abs(rgb - corner).sum(axis=2) > 24


def _bbox(mask: np.ndarray) -> tuple[int, int, int, int] | None:
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _box_iou(a, b) -> float:
    if a is None or b is None:
        return 0.0
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def _shift(mask: np.ndarray, dx: int, dy: int) -> np.ndarray:
    out = np.zeros_like(mask)
    h, w = mask.shape
    sx0, sx1 = max(0, -dx), min(w, w - dx)
    sy0, sy1 = max(0, -dy), min(h, h - dy)
    dx0, dy0 = max(0, dx), max(0, dy)
    if sx1 > sx0 and sy1 > sy0:
        out[dy0:dy0 + (sy1 - sy0), dx0:dx0 + (sx1 - sx0)] = mask[sy0:sy1, sx0:sx1]
    return out


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    inter = int(np.logical_and(a, b).sum())
    union = int(np.logical_or(a, b).sum())
    return inter / union if union else 0.0


def _worst_region(guide: np.ndarray, frame: np.ndarray) -> tuple[str, float]:
    """The 3x3 cell with the largest share of the disagreement, named."""
    disagree = np.logical_xor(guide, frame)
    total = int(disagree.sum())
    if not total:
        return "nowhere — the silhouettes agree everywhere", 0.0
    h, w = disagree.shape
    worst, worst_n = "centre", -1
    for r in range(3):
        for c in range(3):
            cell = disagree[r * h // 3:(r + 1) * h // 3, c * w // 3:(c + 1) * w // 3]
            n = int(cell.sum())
            if n > worst_n:
                worst_n = n
                worst = "centre" if (r, c) == (1, 1) else f"{_ROWS[r]} {_COLS[c]}".replace(" middle", " centre-row").strip()
                if r == 1 and c != 1:
                    worst = f"middle {_COLS[c]}"
    return worst, worst_n / total


def check_guide(guide: Image.Image, frame: Image.Image, *,
                min_iou: float = MIN_IOU, min_box_iou: float = MIN_BOX_IOU,
                max_centroid_shift: float = MAX_CENTROID_SHIFT) -> dict:
    """Fit `frame` onto `guide` (translation only — never a warp) and score
    the agreement. Returns the Verify-shaped result dict."""
    guide_im = guide.convert("RGBA")
    frame_im = frame.convert("RGBA")
    if frame_im.size != guide_im.size:
        # Read back on the guide's canvas: a plain resize to the canvas the
        # guide defines (the sizing rule in docs/design/guide-redraw.md —
        # frames are generated larger and derived, never trusted at size).
        frame_im = frame_im.resize(guide_im.size, Image.LANCZOS)
    g = _mask(guide_im)
    f = _mask(frame_im)
    checked = ["silhouette overlap", "bounding-box agreement", "centroid agreement",
               "where the disagreement is"]
    if not g.any() or not f.any():
        empty = "guide" if not g.any() else "frame"
        return {"ok": False, "fail": True, "checked": checked,
                "message": f"The {empty} picture has no silhouette to check against — "
                           "it reads as empty, so there is nothing to fit.",
                "next": "redraw", "notProven": not_proven(GUIDE_CHECK_NOT_PROVEN)}
    # Fit: bounded translation search (up to a tenth of the canvas each way)
    # maximising silhouette overlap. Placement only; shape is untouched.
    h, w = g.shape
    reach_x, reach_y = max(1, w // 10), max(1, h // 10)
    best = (-1.0, 0, 0)
    for dy in range(-reach_y, reach_y + 1):
        for dx in range(-reach_x, reach_x + 1):
            score = _iou(g, _shift(f, dx, dy))
            if score > best[0]:
                best = (score, dx, dy)
    iou, dx, dy = best
    fitted = _shift(f, dx, dy)
    box_iou = _box_iou(_bbox(g), _bbox(fitted))
    gy, gx = np.nonzero(g)
    fy, fx = np.nonzero(fitted)
    diag = float(np.hypot(w, h)) or 1.0
    centroid_shift = float(np.hypot(gx.mean() - fx.mean(), gy.mean() - fy.mean())) / diag
    region, region_share = _worst_region(g, fitted)
    problems = []
    if iou < min_iou:
        problems.append(f"silhouette overlap is {iou:.0%}, below the {min_iou:.0%} the guide asks for")
    if box_iou < min_box_iou:
        problems.append(f"the drawing's box agrees with the guide's box only {box_iou:.0%} "
                        f"(needs {min_box_iou:.0%}) — its proportions or reach have moved")
    if centroid_shift > max_centroid_shift:
        problems.append(f"the drawing's centre sits {centroid_shift:.0%} of the picture away from "
                        f"the guide's (over the {max_centroid_shift:.0%} allowed) — the pose has shifted")
    ok = not problems
    if ok:
        message = (f"The drawing keeps its guide: silhouette overlap {iou:.0%}, box agreement "
                   f"{box_iou:.0%}, centre within {centroid_shift:.1%} of the guide's.")
    else:
        message = ("The drawing does not keep its guide: " + "; ".join(problems) +
                   f". The disagreement is concentrated in the {region} "
                   f"({region_share:.0%} of it). Redraw it — do not warp it to fit.")
    return {"ok": ok, "fail": not ok, "checked": checked, "message": message,
            "iou": round(iou, 4), "box_iou": round(box_iou, 4),
            "centroid_shift": round(centroid_shift, 4),
            "fit": {"dx": dx, "dy": dy, "warped": False},
            "worst_region": region,
            # The failure path of the whole flow: keep the drawing, or ask
            # for a redraw. There is deliberately no third option.
            "next": "keep" if ok else "redraw",
            "notProven": not_proven(GUIDE_CHECK_NOT_PROVEN)}


def better_of(guide: Image.Image, first: Image.Image, second: Image.Image, **kw) -> tuple[int, dict, dict]:
    """Two drawings of the same guide: which one to keep. Returns
    (index of the better drawing, its result, the other result). The worse
    drawing is discarded, never blended or warped into the better one."""
    a = check_guide(guide, first, **kw)
    b = check_guide(guide, second, **kw)
    if b["iou"] > a["iou"]:
        return 1, b, a
    return 0, a, b
