"""Art drawn on a coarse grid (cells of several screen pixels, as pixel art or a mosaic is) is rarely on a perfect lattice
when a model makes it: cells drift a pixel and the grid starts at any offset. These tools find the picture's own cell edges,
read one colour per cell, and paint a small version back at full size. They are useful for any style that is built from
cells, and say "no grid" for art that is not."""
from __future__ import annotations

import numpy as np
from PIL import Image

from ._mask import erode

JIT = 1
GRID_AGREE = 0.9


def _comb(p: np.ndarray, pitches: np.ndarray) -> np.ndarray:
    p = p - p.mean()
    z = np.exp(2j * np.pi * np.arange(len(p))[None, :] / pitches[:, None]) @ p
    return z / max(float(np.abs(p).sum()), 1e-6)


def detect_pitch(im: Image.Image, lo: float = 2.0, hi: float = 16.0, tile: int = 192) -> dict:
    """The picture's uniform cell size: {pitch, phase_x, phase_y, confidence}. Brightness steps inside the subject are
    tested against combs of every pitch from `lo` to `hi` per tile, tiles are combined, and the confidence is 0 unless
    nearly all tiles agree. About 0.5 or more is a real grid; 0 means no grid was found."""
    rgba = im.convert("RGBA")
    g = np.asarray(rgba.convert("L"), np.float32)
    H, W = g.shape
    m = erode(np.asarray(rgba.getchannel("A")) >= 250, 3)
    gx, gy = np.abs(np.diff(g, axis=1)), np.abs(np.diff(g, axis=0))
    gx[~(m[:, 1:] & m[:, :-1])] = 0
    gy[~(m[1:] & m[:-1])] = 0
    pitches = np.arange(lo, hi, 0.02)
    T = min(tile, H, W)
    specs = []
    for y in range(0, H - T + 1, max(1, T // 2)):
        for x in range(0, W - T + 1, max(1, T // 2)):
            if m[y:y + T, x:x + T].mean() < 0.6:
                continue
            sx = np.abs(_comb(gx[y:y + T, x:x + T - 1].sum(0), pitches))
            sy = np.abs(_comb(gy[y:y + T - 1, x:x + T].sum(1), pitches))
            specs.append(np.minimum(sx, sy))
    if not specs:
        return {"pitch": 0.0, "phase_x": 0.0, "phase_y": 0.0, "confidence": 0.0}
    S = np.array(specs)
    mean = S.mean(0)

    def top(v):  # the last run of pitches within 85% of the best (a comb at a divisor of the pitch scores as high)
        i = j = int(np.nonzero(v >= 0.85 * v.max())[0][-1])
        while i > 0 and v[i - 1] >= 0.85 * v.max():
            i -= 1
        return i + int(np.argmax(v[i:j + 1]))
    k = top(mean)
    pitch = float(pitches[k])
    agree = float(np.mean([abs(pitches[top(v)] - pitch) / pitch < 0.03 for v in S]))
    ph = [float((np.angle(_comb(p, np.array([pitch]))[0]) * pitch / (2 * np.pi)) % pitch) for p in (gx.sum(0), gy.sum(1))]
    return {"pitch": round(pitch, 3), "phase_x": round(ph[0], 3), "phase_y": round(ph[1], 3),
            "confidence": round(float(mean[k]), 4) if agree >= GRID_AGREE else 0.0}


def _profile(a: np.ndarray, axis: int) -> np.ndarray:
    d = np.abs(np.diff(a.astype(np.float32), axis=axis)).sum(axis=2)
    p = d.sum(axis=1 - axis) if axis == 1 else d.sum(axis=1)
    return np.concatenate([[0.0], p, [0.0]])


def _axis(p: np.ndarray, size: int, seed: float = 0.0) -> tuple[int, int, list[int]]:
    inner = p[1:size]
    thr = 0.25 * float(np.percentile(inner, 95))
    peaks = [i for i in range(1, size) if p[i] > thr and p[i] >= p[i - 1] and p[i] > p[i + 1]]
    per = int(round(seed)) if seed >= 2.0 else (int(round(float(np.median(np.diff(peaks))))) if len(peaks) >= 3 else 1)
    if per <= 1:
        return 1, 0, list(range(size + 1))
    keep: list[int] = []
    for i in sorted(peaks, key=lambda i: -p[i]):
        if all(abs(i - k) >= max(2, per - 1 - JIT) for k in keep):
            keep.append(i)
    keep = sorted(keep)
    step = float(per)
    if len(keep) >= 3:
        step = (keep[-1] - keep[0]) / (len(keep) - 1)
        per = max(2, int(round(step)))
    edges = [0] + keep + [size]
    bounds = [0]
    for a, b in zip(edges, edges[1:]):
        k = max(1, int(round((b - a) / step))) if b - a > step + JIT else 1
        bounds += [a + round((b - a) * t / k) for t in range(1, k + 1)]
    return per, (keep[0] % per) if keep else 0, sorted(set(bounds))


def detect(im: Image.Image, seed: float | None = None) -> dict:
    """The picture's own cell edges per axis: {"x": (period, phase, bounds), "y": (...)} where bounds are the cell edges from
    0 to the size. `seed` is a known cell size; left out it comes from detect_pitch when that is confident (else the
    edges are found from the colour steps alone)."""
    if seed is None:
        r = detect_pitch(im)
        seed = r["pitch"] if r["confidence"] >= 0.5 else 0.0
    a = np.asarray(im.convert("RGBA")).astype(np.float32)
    a = a * np.concatenate([a[..., 3:] / 255.0] * 3 + [np.ones_like(a[..., 3:])], axis=2)
    h, w = a.shape[:2]
    return {"x": _axis(_profile(a, 1), w, seed), "y": _axis(_profile(a, 0), h, seed)}


def sample(im: Image.Image, g: dict) -> Image.Image:
    """One pixel per detected cell: the cell's most common colour. The result is the picture at its true (small) size."""
    a = np.asarray(im.convert("RGBA"))
    bx, by = g["x"][2], g["y"][2]
    out = np.zeros((len(by) - 1, len(bx) - 1, 4), np.uint8)
    for j in range(len(by) - 1):
        for i in range(len(bx) - 1):
            c = a[by[j]:by[j + 1], bx[i]:bx[i + 1]].reshape(-1, 4)
            vals, n = np.unique(c, axis=0, return_counts=True)
            out[j, i] = vals[int(np.argmax(n))]
    return Image.fromarray(out, "RGBA")


def fill(small: Image.Image, g: dict, size: tuple[int, int]) -> Image.Image:
    """Paint a small picture back at full size on the detected cell edges (the cleaned-up, grid-true version)."""
    s = np.asarray(small.convert("RGBA"))
    xi = np.searchsorted(g["x"][2], np.arange(size[0]), side="right") - 1
    yi = np.searchsorted(g["y"][2], np.arange(size[1]), side="right") - 1
    return Image.fromarray(s[np.clip(yi, 0, s.shape[0] - 1)][:, np.clip(xi, 0, s.shape[1] - 1)], "RGBA")
