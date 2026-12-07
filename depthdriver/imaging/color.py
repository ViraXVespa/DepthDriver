"""Colour helpers: distance, Lab, hue, background colours, contrast ratio."""
from __future__ import annotations

import math

import numpy as np

from . import cv2


def dist(a, b) -> float:
    """Euclidean distance between two colour tuples."""
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """uint8 H x W x 3 (or N x 3) RGB to float32 Lab (L 0-100). Pure numpy (D65), so no OpenCV is needed."""
    p = rgb.astype(np.float32) / 255.0
    lin = np.where(p > 0.04045, ((p + 0.055) / 1.055) ** 2.4, p / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], dtype=np.float32)
    xyz = (lin @ m.T) / np.array([0.95047, 1.0, 1.08883], dtype=np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], axis=-1).astype(np.float32)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """uint8 ... x 3 RGB to float32 OKLab (Ottosson 2020): L 0-1, a/b chroma around 0.

    Adapted from agent-sprite-forge's forge_palette.to_oklab (MIT, Copyright
    (c) 2026 0x0funky); see imaging/sequence.py for the full attribution."""
    c = rgb.astype(np.float32) / np.float32(255.0)
    linear = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)
    lms = linear @ np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                             [0.2119034982, 0.6806995451, 0.1073969566],
                             [0.0883024619, 0.2817188376, 0.6299787005]], np.float32).T
    return np.cbrt(lms) @ np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                                    [1.9779984951, -2.4285922050, 0.4505937099],
                                    [0.0259040371, 0.7827717662, -0.8086757660]], np.float32).T


def oklab_to_rgb(lab: np.ndarray) -> np.ndarray:
    """OKLab ... x 3 to uint8 RGB. Out-of-gamut colours are clipped in linear RGB;
    channels round half-up, so oklab_to_rgb(rgb_to_oklab(c)) == c for 8-bit colours.

    Adapted from agent-sprite-forge's forge_palette.from_oklab (MIT, Copyright
    (c) 2026 0x0funky)."""
    lab = np.asarray(lab, np.float64)
    big_l, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    l_ = (big_l + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m_ = (big_l - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s_ = (big_l - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = np.stack([4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
                       -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
                       -0.0041960863 * l_ - 0.7034186147 * m_ + 1.7076147010 * s_], axis=-1)
    linear = np.clip(linear, 0.0, 1.0)
    srgb = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.power(linear, 1.0 / 2.4) - 0.055)
    return np.floor(np.clip(srgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def hsv(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """uint8 H x W x 3 to (hue degrees 0-360, saturation 0-1, value 0-1)."""
    p = rgb.astype(np.float32) / 255.0
    mx, mn = p.max(axis=-1), p.min(axis=-1)
    d = mx - mn
    r, g, b = p[..., 0], p[..., 1], p[..., 2]
    h = np.zeros_like(mx)
    nz = d > 0
    with np.errstate(divide="ignore", invalid="ignore"):
        h = np.where(nz & (mx == r), (60.0 * ((g - b) / d) + 360.0) % 360.0, h)
        h = np.where(nz & (mx == g) & (mx != r), 60.0 * ((b - r) / d) + 120.0, h)
        h = np.where(nz & (mx == b) & (mx != r) & (mx != g), 60.0 * ((r - g) / d) + 240.0, h)
    s = np.where(mx > 0, d / np.where(mx > 0, mx, 1), 0.0)
    return h % 360.0, s.astype(np.float32), mx


# ---- colour words -------------------------------------------------------------
# The plain colour words pictures are described in and judged by. The hue
# bands are the smoke card judge's (smoke/verdicts.py reads them from here):
# a colour's name is decided by its hue, and a colour with little saturation
# has no hue to name — it is grey. The centres are each band's middle, the
# hue a recolour aims a band at when it becomes another colour.
HUE_STOPS = ((12.0, "red"), (32.0, "orange"), (68.0, "yellow"), (168.0, "green"),
             (192.0, "cyan"), (258.0, "blue"), (310.0, "purple"), (343.0, "pink"))
COLOUR_CENTRES = {"red": 0.0, "orange": 22.0, "yellow": 50.0, "green": 118.0,
                  "cyan": 180.0, "blue": 225.0, "purple": 284.0, "pink": 326.5}
# Below this saturation a colour has no hue to name.
SATURATION_NAME_FLOOR = 0.2
# The value lines that split the no-hue colours into white / grey / black
# when a whole picture's palette is named (colour_shares, recolour masks):
# the judge names a single patch grey anywhere under the saturation floor,
# but a palette that called a white ground "grey" would mislead.
WHITE_VALUE = 0.85
BLACK_VALUE = 0.18


def hue_name(h) -> str:
    """The colour word for one hue in degrees (0-360)."""
    for stop, name in HUE_STOPS:
        if h < stop:
            return name
    return "red"


def colour_name(rgb) -> str:
    """A plain colour word for one RGB colour, by hue. A colour with little
    saturation has no hue to name, so it is grey."""
    _h, sat, _v = hsv(np.asarray([[rgb]], dtype=np.uint8))
    h, s = float(_h[0, 0]), float(sat[0, 0])
    if s < SATURATION_NAME_FLOOR:
        return "grey"
    return hue_name(h)


def pixel_colour_names(rgb: np.ndarray) -> np.ndarray:
    """Every pixel's colour word, as an H x W array of names: the hue bands
    for colours with saturation, and white / grey / black split by value
    for the ones without (see WHITE_VALUE / BLACK_VALUE)."""
    h, s, v = hsv(rgb)
    stops = np.array([stop for stop, _name in HUE_STOPS])
    words = np.array([name for _stop, name in HUE_STOPS] + ["red"], dtype=object)
    names = words[np.digitize(h, stops)]
    flat = s < SATURATION_NAME_FLOOR
    names = np.where(flat & (v >= WHITE_VALUE), "white", names)
    names = np.where(flat & (v <= BLACK_VALUE), "black", names)
    names = np.where(flat & (v > BLACK_VALUE) & (v < WHITE_VALUE), "grey", names)
    return names


def rgb_from_hsv(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    """(hue degrees 0-360, saturation 0-1, value 0-1) arrays to uint8 RGB —
    the inverse of hsv()."""
    h = (np.asarray(h, dtype=np.float32) % 360.0) / 60.0
    s = np.clip(np.asarray(s, dtype=np.float32), 0.0, 1.0)
    v = np.clip(np.asarray(v, dtype=np.float32), 0.0, 1.0)
    c = v * s
    x = c * (1.0 - np.abs(h % 2.0 - 1.0))
    m = v - c
    z = np.zeros_like(c)
    sector = np.floor(h).astype(int) % 6
    conds = [sector == i for i in range(6)]
    r = np.select(conds, [c, x, z, z, x, c])
    g = np.select(conds, [x, c, c, x, z, z])
    b = np.select(conds, [z, z, x, c, c, x])
    rgb = np.stack([r, g, b], axis=-1) + m[..., None]
    return np.floor(np.clip(rgb, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


def hue_gap(h, ref: float):
    """Distance in degrees (0-180) between a hue (or an array of hues) and `ref`."""
    d = np.abs(np.asarray(h) - ref) % 360.0
    return np.minimum(d, 360.0 - d)


def hue_of(rgb) -> float:
    h, _s, _v = hsv(np.array(rgb, dtype=np.uint8).reshape(1, 1, 3))
    return float(h[0, 0])


def delta_e(rgb: np.ndarray, refs) -> np.ndarray:
    """Lab distance of every pixel to the nearest of `refs` (RGB tuples). H x W float32."""
    lab = rgb_to_lab(rgb)
    out = None
    for ref in refs:
        rl = rgb_to_lab(np.array(ref, dtype=np.uint8).reshape(1, 1, 3))[0, 0]
        d = np.sqrt(((lab - rl) ** 2).sum(axis=-1))
        out = d if out is None else np.minimum(out, d)
    return out


def border_samples(rgb: np.ndarray, ring: int = 4) -> np.ndarray:
    """N x 3 uint8 pixels from a ring of `ring` px around the picture's edge."""
    h, w = rgb.shape[:2]
    ring = max(1, min(ring, h // 2, w // 2))
    return np.concatenate([rgb[:ring].reshape(-1, 3), rgb[-ring:].reshape(-1, 3),
                           rgb[ring:-ring, :ring].reshape(-1, 3), rgb[ring:-ring, -ring:].reshape(-1, 3)])


def background_refs(rgb: np.ndarray, k: int = 3, hue: float | None = None, hue_tol: float = 40.0,
                    sat_min: float = 0.35, val_min: float = 0.35, min_share: float = 0.05) -> list[tuple[int, int, int]]:
    """Background colours sampled from the border: up to k RGB tuples, biggest group first.

    With `hue` (degrees) only border pixels in that hue band count, so a subject touching the edge does not
    pollute the references. Several shades are told apart with OpenCV when it is installed; without it the
    result is one median colour.
    """
    s = border_samples(rgb)
    if hue is not None:
        h, sat, v = hsv(s.reshape(-1, 1, 3))
        ok = (hue_gap(h, hue) <= hue_tol) & (sat >= sat_min) & (v >= val_min)
        picked = s[ok.reshape(-1)]
        if len(picked) >= 8:
            s = picked
    if len(s) == 0:
        return [(0, 0, 0)]
    kk = max(1, min(k, len(s) // 8))
    if kk == 1 or cv2 is None:
        return [tuple(int(v) for v in np.median(s, axis=0))]
    lab = rgb_to_lab(s.reshape(-1, 1, 3)).reshape(-1, 3)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 0.5)
    cv2.setRNGSeed(7)
    _c, labels, _ = cv2.kmeans(lab.astype(np.float32), kk, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    labels = labels.reshape(-1)
    refs = []
    for i in np.argsort(-np.bincount(labels, minlength=kk)):
        sel = s[labels == i]
        if len(sel) >= max(2, min_share * len(s)):
            refs.append(tuple(int(v) for v in np.median(sel, axis=0)))
    return refs or [tuple(int(v) for v in np.median(s, axis=0))]


def luminance(rgb) -> float:
    """WCAG relative luminance of an RGB tuple (0-255)."""
    def ch(v: float) -> float:
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def contrast_ratio(a, b) -> float:
    """WCAG contrast ratio between two RGB tuples, 1.0 to 21.0."""
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)
