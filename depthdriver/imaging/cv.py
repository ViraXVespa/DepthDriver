"""Checks that use OpenCV (the optional extra): find a template, edge density, sharpness. Plus the key-colour rim check.

Without OpenCV these raise NeedsOpenCV with the install command; every other tool keeps working."""
from __future__ import annotations

import numpy as np
from PIL import Image

from . import need_cv
from . import color as C
from ._mask import components, dilate


def find(shot: Image.Image, template: Image.Image, threshold: float = 0.9, limit: int = 8) -> list[dict]:
    """Where `template` appears in `shot`: [{x, y, w, h, score}], best first. Normalised correlation; a template with
    transparency is matched through its alpha."""
    cv2 = need_cv("find (template matching)")
    s = np.ascontiguousarray(np.asarray(shot.convert("RGB")))
    t_rgba = np.asarray(template.convert("RGBA"))
    t = np.ascontiguousarray(t_rgba[..., :3])
    if t.shape[0] > s.shape[0] or t.shape[1] > s.shape[1]:
        return []
    if (t_rgba[..., 3] < 255).any():
        mask = np.ascontiguousarray(np.repeat((t_rgba[..., 3:4] > 0).astype(np.uint8) * 255, 3, axis=2))
        res = cv2.matchTemplate(s, t, cv2.TM_CCORR_NORMED, mask=mask)
    else:
        res = cv2.matchTemplate(s, t, cv2.TM_CCOEFF_NORMED)
    res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
    th, tw = t.shape[:2]
    out, work = [], res.copy()
    while len(out) < limit:
        _mn, mx, _a, loc = cv2.minMaxLoc(work)
        if mx < threshold:
            break
        x, y = loc
        out.append({"x": int(x), "y": int(y), "w": tw, "h": th, "score": round(float(mx), 4)})
        work[max(0, y - th // 2):y + th // 2 + 1, max(0, x - tw // 2):x + tw // 2 + 1] = -1.0
    return out


def edges(im: Image.Image, low: int = 80, high: int = 160) -> dict:
    """Edge density: the share of pixels on a Canny edge."""
    cv2 = need_cv("edges")
    g = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2GRAY)
    e = cv2.Canny(g, low, high)
    return {"edge_pct": round(100.0 * float((e > 0).mean()), 2)}


def sharpness(im: Image.Image) -> dict:
    """How sharp the picture is: the variance of its Laplacian (higher = sharper; compare pictures of the same size and
    kind, there is no universal limit), measured over the opaque pixels."""
    cv2 = need_cv("sharpness")
    rgba = np.asarray(im.convert("RGBA"))
    g = cv2.cvtColor(np.ascontiguousarray(rgba[..., :3]), cv2.COLOR_RGB2GRAY)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    m = rgba[..., 3] >= 128
    return {"laplacian_variance": round(float(lap[m].var() if m.any() else 0.0), 3)}


def rim_tint(im: Image.Image, hue: float, hue_tol: float = 40.0) -> dict:
    """Colour bleed on a cut-out's rim: the share of rim pixels (opaque pixels next to clear ones) tinted with `hue`
    (the old background's hue, in degrees), compared with the interior, plus leftover bright pixels of that hue anywhere.
    Use after keying to see whether a coloured fringe is left. verdict: clean or check."""
    arr = np.asarray(im.convert("RGBA"))
    rgb = np.ascontiguousarray(arr[..., :3])
    h, s, v = C.hsv(rgb)
    tint = (C.hue_gap(h, hue) <= hue_tol) & (s >= 0.25) & (v >= 0.2)
    opaque = arr[..., 3] >= 8
    rim = opaque & dilate(~opaque, 1)
    inner = opaque & ~dilate(~opaque, 3)
    leftover = (C.hue_gap(h, hue) <= 30.0) & (s >= 0.55) & (v >= 0.6) & opaque
    n_rim = int(rim.sum())
    halo_pct = round(100.0 * float((tint & rim).sum()) / max(1, n_rim), 2)
    inner_pct = round(100.0 * float((tint & inner).sum()) / max(1, int(inner.sum())), 2)
    blobs = components(leftover)[0]
    return {"rim_px": n_rim, "halo_px": int((tint & rim).sum()), "halo_pct": halo_pct, "interior_tint_pct": inner_pct,
            "leftover_px": int(leftover.sum()), "leftover_blobs": blobs,
            "verdict": "clean" if int(leftover.sum()) == 0 and halo_pct <= inner_pct + 2.0 else "check",
            "mask": tint & rim}
