"""Seamless tiles: make a picture repeat without a visible seam, and check how well one repeats."""
from __future__ import annotations

import numpy as np
from PIL import Image


def make_seamless(im: Image.Image, blend: int = 10) -> Image.Image:
    """Make a picture tile: the picture is shifted by half so its old edges meet in the middle, a band of `blend` px
    around the seam is cross-faded, and it is shifted back. Works on the colour channels; alpha is kept as is."""
    rgba = im.convert("RGBA")
    arr = np.array(rgba, dtype=np.float32)
    rgb = arr[..., :3]
    h, w = rgb.shape[:2]
    rgb = np.roll(rgb, (h // 2, w // 2), axis=(0, 1))
    r = max(0, min(blend, w // 8, h // 8))
    cx, cy = w // 2, h // 2
    for i in range(r):
        t = (i + 1) / (r + 1)
        a_x, b_x = cx - r + i, cx + r - 1 - i
        rgb[:, a_x] = rgb[:, a_x] * (1.0 - t) + rgb[:, b_x] * t
        rgb[:, b_x] = rgb[:, a_x]
        a_y, b_y = cy - r + i, cy + r - 1 - i
        rgb[a_y, :] = rgb[a_y, :] * (1.0 - t) + rgb[b_y, :] * t
        rgb[b_y, :] = rgb[a_y, :]
    rgb = np.roll(rgb, (-(h // 2), -(w // 2)), axis=(0, 1))
    arr[..., :3] = rgb
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


def seam_score(im: Image.Image) -> dict:
    """How visible the wrap-around seam is. For each axis, the colour step across the wrap (last column to first)
    is compared with the typical step between neighbouring columns inside the picture. Ratio about 1 = seamless,
    well above 1 = visible seam. verdict: ok (< 1.6), soft (< 2.5), seam."""
    a = np.asarray(im.convert("RGB"), np.float32)

    def axis(arr):
        inner = np.abs(np.diff(arr, axis=1)).mean(axis=(0, 2))
        wrap = float(np.abs(arr[:, -1] - arr[:, 0]).mean())
        typical = float(np.median(inner)) if inner.size else 0.0
        return round(wrap / max(typical, 1.0), 3), round(wrap, 3)

    rx, wx = axis(a)
    ry, wy = axis(np.transpose(a, (1, 0, 2)))
    worst = max(rx, ry)
    return {"ratio_x": rx, "ratio_y": ry, "wrap_step_x": wx, "wrap_step_y": wy, "worst": worst,
            "verdict": "ok" if worst < 1.6 else "soft" if worst < 2.5 else "seam"}


def join_score(kind: str, tiles: dict) -> dict:
    """How visible the joins are in a wang / blob tile set. For every pair of
    tiles the peering rules admit side by side (`wfc.wang_compat`, east and
    south), the colour step across the join is compared with the typical step
    inside the two tiles — `seam_score`'s read, taken across the join between
    two tiles instead of across one tile's wrap. The worst pair on each axis
    carries the score. Ratio about 1 = the join reads like the tiles' own
    insides, well above 1 = a visible seam. verdict: ok (< 1.6), soft (< 2.5),
    seam — `seam_score`'s lines, so a set and a single tile are judged at the
    same bar. A seamless set is one tile, and its only admitted pair is itself:
    the read is its wrap, exactly `seam_score`'s."""
    from . import wang, wfc

    order = wang.masks(kind)
    compat = wfc.wang_compat(kind, order)
    index = {m: i for i, m in enumerate(order)}
    arrays = {m: np.asarray(tiles[m].convert("RGB"), np.float32) for m in order}

    def pair(a: np.ndarray, b: np.ndarray, axis: int) -> tuple[float, float]:
        if axis == 1:  # b east of a: a's last column against b's first
            step = float(np.abs(a[:, -1] - b[:, 0]).mean())
            inner = np.concatenate([np.abs(np.diff(a, axis=1)).mean(axis=(0, 2)),
                                    np.abs(np.diff(b, axis=1)).mean(axis=(0, 2))])
        else:          # b south of a: a's last row against b's first
            step = float(np.abs(a[-1, :] - b[0, :]).mean())
            inner = np.concatenate([np.abs(np.diff(a, axis=0)).mean(axis=(1, 2)),
                                    np.abs(np.diff(b, axis=0)).mean(axis=(1, 2))])
        typical = float(np.median(inner)) if inner.size else 0.0
        return step / max(typical, 1.0), step

    ratio_x = ratio_y = 0.0
    step_x = step_y = 0.0
    pairs = 0
    for a in order:
        for b in order:
            if index[b] in compat[1][index[a]]:
                ratio, step = pair(arrays[a], arrays[b], 1)
                pairs += 1
                if ratio > ratio_x:
                    ratio_x, step_x = ratio, step
            if index[b] in compat[2][index[a]]:
                ratio, step = pair(arrays[a], arrays[b], 0)
                pairs += 1
                if ratio > ratio_y:
                    ratio_y, step_y = ratio, step
    rx, ry = round(ratio_x, 3), round(ratio_y, 3)
    worst = max(rx, ry)
    return {"ratio_x": rx, "ratio_y": ry, "join_step_x": round(step_x, 3),
            "join_step_y": round(step_y, 3), "worst": worst, "pairs": pairs,
            "verdict": "ok" if worst < 1.6 else "soft" if worst < 2.5 else "seam"}


def tiled(im: Image.Image, nx: int = 2, ny: int = 2) -> Image.Image:
    """The picture repeated nx by ny times, to look at the seams."""
    rgba = im.convert("RGBA")
    out = Image.new("RGBA", (rgba.width * nx, rgba.height * ny))
    for y in range(ny):
        for x in range(nx):
            out.paste(rgba, (x * rgba.width, y * rgba.height))
    return out
