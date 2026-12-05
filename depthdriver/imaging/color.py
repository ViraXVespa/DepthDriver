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
