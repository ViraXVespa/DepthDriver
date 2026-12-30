"""Chroma key for any key colour: cut a subject off a flat coloured background (a green or magenta "plate").

Two keyers, same result shape:

    key_simple   Pillow + numpy. Alpha comes from the distance to the key colour, with a soft edge, colour-to-alpha
                 un-mixing of edge pixels and despill. Fast and predictable; best on clean, evenly lit plates.
    key_staged   needs OpenCV (optional extra). Finds the plate on the border (it may drift in shade), builds a clean
                 plate under the subject, makes a trimap, solves alpha once over the edge band, un-mixes the colour and
                 limits spill. Best on generated pictures and JPEG noise.

`key` picks key_staged when OpenCV is installed, else key_simple. The key colour is a parameter (`colour`); left out,
it is found from the border. Nothing assumes magenta, green or any style.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from . import cv2, need_cv
from . import color as C
from ._mask import dilate, flood_border
from .imgio import hex_of

NOISE_K = 3.0   # plate = within NOISE_K sigma of the clean plate
MIN_T = 8.0     # floor of the plate distance threshold (YCrCb units)
TINT = 0.15     # plate-tinted: key excess at least this share of the local plate's
TINT_HUE = 30.0  # ...and the pixel's hue within this many degrees of the plate's (issue #2505)
RING_K = 2.0    # noise floor multiplier close to solid paint, outside tinted (glow) regions
POCKET = 4e-3   # a shadowed-plate patch at most this share of the picture is plate (an armpit), larger is paint
DEEP = 6        # pixels farther than DEEP x band from the plate are subject, even when they match the key hue


# ------------------------------------------------------------------ the key colour

def excess_fn(colour):
    """A function that measures how much of a pixel is "key colour spill" for this key colour.

    The key's strong channels (at least 60% of its brightest) must exceed its weak ones: for magenta
    min(R, B) - G, for green G - max(R, B), for blue B - max(R, G). Needs a saturated key colour."""
    k = np.array(colour, dtype=np.float32)
    hi = [i for i in range(3) if k[i] >= 0.6 * k.max()]
    lo = [i for i in range(3) if i not in hi]
    if not lo or k.max() - k.min() < 60:
        raise ValueError("the staged keyer needs a saturated key colour (not grey, black or white); use method='simple'")

    def excess(c: np.ndarray) -> np.ndarray:
        return np.min(c[..., hi], axis=-1) - np.max(c[..., lo], axis=-1)
    return excess


def detect_colour(rgb: np.ndarray, ring: int = 6, hue: float | None = None, hue_tol: float = 40.0):
    """(plate colour, hue, chroma spread) from the border, or (None, None, 0.0) when the border is not a plate.

    `hue` (degrees) restricts the search to that hue band; without it the most common saturated hue on the border
    is used. The plate colour is the median of the border pixels in the band that sit in one chroma cluster."""
    s = C.border_samples(rgb, ring)
    h, sat, v = C.hsv(s.reshape(-1, 1, 3))
    h, sat, v = h.reshape(-1), sat.reshape(-1), v.reshape(-1)
    sat_ok = (sat >= 0.43) & (v >= 0.35)
    if hue is None:
        if sat_ok.sum() < max(16, 0.05 * len(s)):
            return None, None, 0.0
        hist, edges = np.histogram(h[sat_ok], bins=36, range=(0, 360))
        peak = (edges[hist.argmax()] + edges[hist.argmax() + 1]) / 2
        near = sat_ok & (C.hue_gap(h, peak) <= 20)
        ang = np.deg2rad(h[near])
        hue = float(np.rad2deg(np.arctan2(np.sin(ang).mean(), np.cos(ang).mean())) % 360)
    ok = sat_ok & (C.hue_gap(h, hue) <= hue_tol)
    if ok.sum() < max(16, 0.05 * len(s)):
        return None, None, 0.0
    pick_px = s[ok]
    c = _ycc(pick_px.reshape(-1, 1, 3)).reshape(-1, 3)[:, 1:]
    c0 = np.median(c, axis=0)
    d = np.linalg.norm(c - c0, axis=1)
    keep = d <= max(6.0, 4.0 * float(np.median(d)))  # one cluster: drop border art that only shares the hue
    colour = tuple(int(round(v)) for v in np.median(pick_px[keep], axis=0))
    return colour, hue, float(np.percentile(d[keep], 95))


def _ycc(rgb: np.ndarray) -> np.ndarray:
    """YCrCb as float32. OpenCV when present, else the same BT.601 formula in numpy."""
    px = np.ascontiguousarray(np.clip(rgb, 0, 255).astype(np.uint8))
    if cv2 is not None:
        return cv2.cvtColor(px, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    f = px.astype(np.float32)
    y = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
    return np.stack([y, (f[..., 0] - y) * 0.713 + 128.0, (f[..., 2] - y) * 0.564 + 128.0], axis=-1)


# ------------------------------------------------------------------ simple keyer (Pillow + numpy)

def key_simple(im: Image.Image, colour=None, tol: float = 40.0, soft: float = 40.0, despill_amount: float = 1.0,
               hue: float | None = None) -> tuple[Image.Image, dict]:
    """Key by distance to the key colour. Pixels within `tol` (RGB distance) of it are clear, pixels further than
    tol + soft are opaque, in between is a soft edge. Edge pixels are un-mixed from the plate (colour-to-alpha)
    and lose key-colour spill (`despill_amount` 0-1). A picture whose border is not a plate (and no `colour` given)
    comes back unchanged."""
    src = im.convert("RGBA")
    arr = np.array(src)
    rgb = np.ascontiguousarray(arr[..., :3])
    if colour is None:
        colour, hue, _ = detect_colour(rgb, hue=hue)
        if colour is None:
            return src, {"method": "simple", "colour": None}
    colour = tuple(int(v) for v in colour)
    p = rgb.astype(np.float32)
    k = np.array(colour, np.float32)
    d = np.sqrt(((p - k) ** 2).sum(-1))
    a = np.clip((d - tol) / max(soft, 1e-3), 0.0, 1.0)
    a3 = a[..., None]
    mixed = (a > 0) & (a < 1)
    col = np.where(mixed[..., None], np.clip((p - (1.0 - a3) * k) / np.maximum(a3, 1e-3), 0, 255), p)
    if despill_amount > 0:
        try:
            ex = excess_fn(colour)
        except ValueError:
            ex = None
        if ex is not None:
            near = mixed | (dilate(a == 0, 1) & (a > 0))
            cut = np.clip(ex(col), 0, None) * despill_amount * near
            hi_ch = [i for i in range(3) if k[i] >= 0.6 * k.max()]
            for i in hi_ch:
                col[..., i] -= cut
            col = np.clip(col, 0, 255)
    out = np.zeros_like(arr)
    out[..., :3] = np.rint(col).astype(np.uint8)
    out[..., 3] = np.rint(a * arr[..., 3]).astype(np.uint8)
    out[out[..., 3] == 0] = 0
    return Image.fromarray(out, "RGBA"), {"method": "simple", "colour": hex_of(colour), "tol": tol, "soft": soft,
                                          "clear_px": int((out[..., 3] == 0).sum()), "opaque_px": int((out[..., 3] == 255).sum())}


# ------------------------------------------------------------------ staged keyer (OpenCV)

def _border_flood(accept: np.ndarray) -> np.ndarray:
    n, lab = cv2.connectedComponents(accept.astype(np.uint8), connectivity=8)
    edge = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    return np.isin(lab, edge[edge > 0])


def clean_plate(rgb: np.ndarray, known: np.ndarray) -> np.ndarray:
    """B(x): the plate colour everywhere, from the `known` plate pixels, filled in under the subject (at reduced size,
    plates are smooth) and blurred. float32 H x W x 3."""
    h, w = known.shape
    f = max(1, min(h, w) // 256)
    small = cv2.resize(rgb, (max(1, w // f), max(1, h // f)), interpolation=cv2.INTER_AREA)
    ks = cv2.resize(known.astype(np.uint8), small.shape[1::-1], interpolation=cv2.INTER_NEAREST).astype(bool)
    ks = cv2.erode(ks.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) | (
        ks & ~cv2.erode(np.ones_like(ks, np.uint8), np.ones((3, 3), np.uint8)).astype(bool))
    if not ks.any():
        ks = known[::f, ::f][: small.shape[0], : small.shape[1]]
    filled = cv2.inpaint(np.ascontiguousarray(small), (~ks).astype(np.uint8), 5, cv2.INPAINT_TELEA)
    filled = cv2.GaussianBlur(filled.astype(np.float32), (0, 0), 3.0)
    return cv2.resize(filled, (w, h), interpolation=cv2.INTER_LINEAR)


def _plate_dist(rgb: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Chroma distance to B(x) in YCrCb, brightness at half weight (dark paint is not plate)."""
    d = _ycc(rgb) - _ycc(np.clip(B, 0, 255))
    return np.sqrt((d[..., 1:] ** 2).sum(-1) + 0.25 * d[..., 0] ** 2)


def _background(rgb: np.ndarray, plate, spread: float, clear=None):
    """(background mask, B(x), noise sigma). Two rounds: a global plate seeds B(x), then the flood follows the local plate."""
    B = np.broadcast_to(np.array(plate, np.float32), rgb.shape).copy()
    t = max(MIN_T, 1.5 * spread)
    bg = None
    for _ in range(2):
        d = _plate_dist(rgb, B)
        flat = d <= t
        if clear is not None:
            flat |= clear
        bg = _border_flood(flat)
        n, lab, st, _ = cv2.connectedComponentsWithStats((flat & ~bg).astype(np.uint8), connectivity=8)
        keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= 6]
        if keep:
            bg |= np.isin(lab, keep)  # enclosed plate pockets (between strands, inside a ring)
        B = clean_plate(rgb, bg)
        inner = bg & ~cv2.dilate((~bg).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
        res = _plate_dist(rgb, B)[inner]
        sig = float(np.percentile(res, 68)) if res.size > 64 else t / NOISE_K
        t = max(MIN_T, NOISE_K * sig)
    return bg, B, t / NOISE_K


def _grow_from(accept: np.ndarray, seed: np.ndarray) -> np.ndarray:
    """Components of `accept` that touch `seed`."""
    n, lab = cv2.connectedComponents(accept.astype(np.uint8), connectivity=8)
    hit = np.unique(lab[cv2.dilate(seed.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & accept])
    return np.isin(lab, hit[hit > 0])


def edge_frame(mask: np.ndarray, depth: int = 3) -> np.ndarray:
    """Crop seams: 1-2 px lines along the picture's own border. Art that really reaches the border is thick there and survives."""
    h, w = mask.shape
    if h < 4 * depth or w < 4 * depth:
        return np.zeros_like(mask)
    k = np.ones((5, 5), np.uint8)
    thick = cv2.dilate(cv2.erode(mask.astype(np.uint8), k, borderType=cv2.BORDER_CONSTANT, borderValue=0), k).astype(bool)
    edge = np.zeros_like(mask)
    edge[:depth], edge[-depth:], edge[:, :depth], edge[:, -depth:] = True, True, True, True
    return mask & edge & ~thick


def _colour_field(p: np.ndarray, ref: np.ndarray, scales=(1.5, 4, 12, 36)) -> np.ndarray:
    """Colour of the `ref` pixels carried smoothly outward: near the edge the paint right behind dominates, further out the wider colour."""
    w = np.zeros(p.shape[:2], np.float32)
    acc = np.zeros(p.shape, np.float32)
    m = ref.astype(np.float32)
    for sg in scales:
        k = int(sg * 3) | 1
        w += cv2.GaussianBlur(m, (k, k), sg)
        acc += cv2.GaussianBlur(p * m[..., None], (k, k), sg)
    return acc / np.maximum(w[..., None], 1e-6)


def _solve_alpha(p, B, F, sig) -> np.ndarray:
    """One alpha for I = a F + (1 - a) B: the projection onto B -> F, raised to the least alpha that keeps the unmixed
    colour in 0..255; alpha inside the plate's own noise is 0."""
    dp = p - B
    fb = F - B
    gl = np.maximum((fb * fb).sum(-1), 1.0)
    a_line = (dp * fb).sum(-1) / gl
    lim = np.where(dp > 0, 255.0 - B, B)
    a_need = (np.abs(dp) / np.maximum(lim, 1.0)).max(-1)
    a = np.clip(np.maximum(a_line, a_need), 0.0, 1.0)
    floor = np.clip(NOISE_K * sig * 1.6 / np.sqrt(gl), 0.0, 0.3)
    return np.clip((a - floor) / np.maximum(1.0 - floor, 1e-3), 0.0, 1.0)


def key_staged(im: Image.Image, colour=None, band: int | None = None, hue: float | None = None, hue_tol: float = 40.0,
               debug: str | Path | None = None, name: str = "key") -> tuple[Image.Image, dict]:
    """Key one picture at full size with the staged keyer (needs OpenCV). Returns (RGBA picture, stats).

    colour: the plate colour (RGB); left out it is found on the border (optionally near `hue` degrees). band: width of
    the edge band in px (default about 1/120 of the short side). A picture with no plate on its border returns unchanged.
    debug: a folder to write the plate, trimap, alpha and result pictures to.
    """
    need_cv("the staged keyer")
    src = im.convert("RGBA")
    arr = np.array(src)
    rgb = np.ascontiguousarray(arr[..., :3])
    if colour is None:
        plate, _hue, spread = detect_colour(rgb, hue=hue, hue_tol=hue_tol)
    else:
        plate, _hue, spread = tuple(int(v) for v in colour), hue, 2.0
    if plate is None:
        return src, {"method": "staged", "plate": None}
    plate_hue = _hue if _hue is not None else float(C.hsv(np.array([[plate]], np.uint8))[0].reshape(-1)[0])
    excess = excess_fn(plate)
    if band is None:
        band = max(3, min(rgb.shape[:2]) // 120)
    bg, B, sig = _background(rgb, plate, spread, clear=arr[..., 3] < 8)
    p = rgb.astype(np.float32)
    dist = cv2.distanceTransform((~bg).astype(np.uint8), cv2.DIST_L2, 5)
    # plate-tinted: key excess at TINT of the local plate's, with the pixel's hue standing near the plate's.
    # Excess alone also matches warm subjects (wood, skin, fire) whose red-over-green the measure reads as
    # spill when the plate's blue channel drifts under the strong-channel line (issue #2505).
    hues = C.hsv(rgb.reshape(-1, 1, 3))[0].reshape(rgb.shape[:2])
    tinted = ~bg & (excess(p) >= TINT * np.maximum(excess(B), 1.0)) & (C.hue_gap(hues, plate_hue) <= TINT_HUE)
    deep = dist > DEEP * band
    seed = bg | (tinted & (_plate_dist(rgb, B) <= 4.0 * NOISE_K * sig))
    cand = ~bg & ~deep & ((dist <= band) | tinted)
    unknown = _grow_from(cand, seed)
    unknown |= _grow_from(tinted, tinted & (_plate_dist(rgb, B) <= 2.0 * NOISE_K * sig))
    n, lab, st, _ = cv2.connectedComponentsWithStats(tinted.astype(np.uint8), connectivity=8)
    shade = tinted & (excess(p) >= 0.5 * excess(B))
    small = [i for i in np.unique(lab[shade]) if i and st[i, cv2.CC_STAT_AREA] <= max(64, int(POCKET * lab.size))]
    if small:
        unknown |= np.isin(lab, small)
    fg = ~bg & ~unknown
    ref = ~bg & ~unknown & (~tinted | deep)
    ref |= ~bg & ~tinted & (_plate_dist(rgb, B) > 12.0 * max(sig, 1.0))  # a thin bright line has no inside
    F0 = _colour_field(p, ref if ref.any() else ~bg)
    alpha = fg.astype(np.float32)
    if unknown.any():
        ring = (cv2.distanceTransform((~fg).astype(np.uint8), cv2.DIST_L2, 5) <= 3) & ~tinted
        alpha[unknown] = _solve_alpha(p[unknown], B[unknown], F0[unknown], np.where(ring, RING_K * sig, sig)[unknown])
        keep = _grow_from(alpha > 0, fg | (alpha >= 0.5))
        alpha[~keep] = 0.0
    a3 = alpha[..., None]
    col = np.clip((p - (1.0 - a3) * B) / np.maximum(a3, 1e-3), 0, 255)
    w = np.clip(1.0 - alpha / 0.25, 0.0, 1.0)[..., None]
    col = w * F0 + (1 - w) * col
    # spill: mixed pixels and the edge band keep no more key excess than the subject's own colour.
    # Only a pixel the solver judged part plate (alpha < 1) carries spill to remove; a pixel judged
    # fully subject keeps its own colour — its excess is its own, not spill (issue #2505).
    mask = (unknown | (~bg & (dist <= band + 2))) & (alpha < 1.0)
    hi = [i for i in range(3) if np.array(plate)[i] >= 0.6 * max(plate)]
    cut = np.clip(excess(col) - np.maximum(excess(F0), 0.0), 0.0, None) * mask
    for i in hi:
        col[..., i] = col[..., i] - cut
    col = np.clip(col, 0, 255)
    col = np.where(fg[..., None], p, col)
    a8 = np.rint(alpha * arr[..., 3]).astype(np.uint8)
    out = np.zeros_like(arr)
    out[..., :3] = np.rint(col).astype(np.uint8)
    a8[edge_frame(a8 > 0)] = 0
    out[..., 3] = a8
    out[a8 == 0] = 0
    stats = {"method": "staged", "colour": hex_of(plate), "spread": round(spread, 1), "sigma": round(sig, 2), "band": band,
             "bg": int(bg.sum()), "unknown": int(unknown.sum()), "fg": int(fg.sum())}
    if debug:
        dd = Path(debug)
        dd.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.clip(B, 0, 255).astype(np.uint8)).save(dd / f"{name}-1-plate.png")
        tri = np.zeros(rgb.shape, np.uint8)
        tri[fg] = 255
        tri[unknown] = 128
        Image.fromarray(tri).save(dd / f"{name}-2-trimap.png")
        Image.fromarray(a8).save(dd / f"{name}-3-alpha.png")
        Image.fromarray(out).save(dd / f"{name}-4-keyed.png")
    return Image.fromarray(out, "RGBA"), stats


def key(im: Image.Image, colour=None, method: str = "auto", **kw) -> tuple[Image.Image, dict]:
    """Chroma key. method: 'staged' (needs OpenCV), 'simple', or 'auto' (staged when OpenCV is installed). Extra
    keyword arguments go to the chosen keyer."""
    if method not in ("auto", "simple", "staged"):
        raise ValueError("method is 'auto', 'simple' or 'staged'")
    if method == "auto":
        method = "staged" if cv2 is not None else "simple"
        if method == "staged" and colour is not None:
            try:
                excess_fn(colour)
            except ValueError:
                method = "simple"
    if method == "staged":
        allowed = {"band", "hue", "hue_tol", "debug", "name"}
        return key_staged(im, colour, **{k: v for k, v in kw.items() if k in allowed})
    allowed = {"tol", "soft", "despill_amount", "hue"}
    return key_simple(im, colour, **{k: v for k, v in kw.items() if k in allowed})


# ------------------------------------------------------------------ plate repaint

def remap_plate(im: Image.Image, colour=None, to=(255, 0, 255), tol: float = 24.0) -> tuple[Image.Image, dict]:
    """Repaint the flat plate as one exact colour `to` (opaque) so later steps can key it with a tight tolerance.

    colour: the plate colour, or found on the border. Pixels within `tol` (RGB distance) of the plate that connect to the
    border are plate; so is a one-pixel fringe around them that is within 2 x `tol` (mostly plate, a mix with the
    subject's edge). Returns (picture, report): the report names the plate colour found (or None) and how many
    pixels were repainted — a picture with no plate on its border, or with nothing standing within tolerance of
    the plate, comes back unchanged and the report says so (repainted 0), never a silent pass-through
    (issue #3076)."""
    src = im.convert("RGBA")
    arr = np.array(src)
    rgb = np.ascontiguousarray(arr[..., :3])
    if colour is None:
        colour, _h, _s = detect_colour(rgb)
        if colour is None:
            return src, {"plate": None, "repainted": 0}
    d = np.sqrt(((rgb.astype(np.float32) - np.array(colour, np.float32)) ** 2).sum(-1))
    plate = flood_border(d <= tol)
    sel = plate | (dilate(plate, 1) & (d <= 2.0 * tol))
    arr[sel, :3] = np.array(to, np.uint8)
    arr[sel, 3] = 255
    return Image.fromarray(arr, "RGBA"), {"plate": hex_of(colour), "repainted": int(sel.sum())}
