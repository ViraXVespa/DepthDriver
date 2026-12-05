"""Small mask helpers shared by the tools (bool H x W arrays). OpenCV is used when present, never required."""
from __future__ import annotations

from collections import deque

import numpy as np
from PIL import Image, ImageFilter

from . import cv2


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square (Chebyshev) dilation of a bool mask by `radius` pixels."""
    if radius <= 0:
        return mask.astype(bool)
    im = Image.fromarray(mask.astype(np.uint8) * 255, "L").filter(ImageFilter.MaxFilter(2 * radius + 1))
    return np.asarray(im) > 0


def erode(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square erosion of a bool mask by `radius` pixels (outside the picture counts as empty)."""
    if radius <= 0:
        return mask.astype(bool)
    padded = np.pad(mask.astype(np.uint8) * 255, radius)
    im = Image.fromarray(padded, "L").filter(ImageFilter.MinFilter(2 * radius + 1))
    return np.asarray(im)[radius:-radius, radius:-radius] > 0


def components(mask: np.ndarray):
    """8-connected labels of a bool mask: (count, labels int32 H x W, areas list indexed by label, border-touch set)."""
    mask = mask.astype(bool)
    h, w = mask.shape
    if cv2 is not None:
        n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
        areas = [0] + [int(v) for v in st[1:, cv2.CC_STAT_AREA]]
        count = n - 1
    else:
        lab = np.zeros((h, w), dtype=np.int32)
        areas = [0]
        count = 0
        for sy, sx in zip(*np.nonzero(mask)):
            if lab[sy, sx]:
                continue
            count += 1
            lab[sy, sx] = count
            q = deque([(sx, sy)])
            cnt = 0
            while q:
                x, y = q.popleft()
                cnt += 1
                for ny in range(max(0, y - 1), min(h, y + 2)):
                    for nx in range(max(0, x - 1), min(w, x + 2)):
                        if mask[ny, nx] and not lab[ny, nx]:
                            lab[ny, nx] = count
                            q.append((nx, ny))
            areas.append(cnt)
    edge = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    return count, lab, areas, {int(v) for v in np.unique(edge) if v}


def flood_border(accept: np.ndarray) -> np.ndarray:
    """Pixels of `accept` that connect (8-way) to the picture's border. Returns a bool mask."""
    n, lab, _areas, touch = components(accept.astype(bool))
    if n == 0 or not touch:
        return np.zeros(accept.shape, dtype=bool)
    return np.isin(lab, np.fromiter(touch, dtype=np.int32))


def region_boxes(mask: np.ndarray, merge: int = 8, limit: int = 12, min_area: int = 1) -> list[tuple[int, int, int, int]]:
    """Bounding boxes (l, t, r, b) of the true regions of a mask; regions within `merge` px join; biggest first."""
    if not mask.any():
        return []
    grown = dilate(mask, merge) if merge > 0 else mask
    n, lab, _areas, _touch = components(grown)
    out = []
    for i in range(1, n + 1):
        ys, xs = np.nonzero((lab == i) & mask)
        if len(xs) >= min_area:
            out.append((len(xs), (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)))
    out.sort(key=lambda t: -t[0])
    return [b for _n, b in out[:limit]]


def foreground_mask(arr: np.ndarray, tol: int = 0, bg=None, fg=None, alpha_min: int = 128) -> np.ndarray:
    """Opaque pixels (alpha >= alpha_min), minus pixels within `tol` of colour `bg`, and only pixels within `tol`
    of colour `fg` when that is given. `arr` is uint8 H x W x 3 or 4."""
    rgb = arr[:, :, :3].astype(int)
    alpha = arr[:, :, 3] if arr.shape[2] > 3 else np.full(rgb.shape[:2], 255, dtype=int)
    mask = alpha >= alpha_min
    if bg is not None:
        mask &= np.abs(rgb - np.array(bg)).max(axis=2) > tol
    if fg is not None:
        mask &= np.abs(rgb - np.array(fg)).max(axis=2) <= tol
    return mask


def runs_of(row: np.ndarray) -> list[tuple[int, int]]:
    """Inclusive [start, end] columns where a bool row is True."""
    found: list[tuple[int, int]] = []
    start = -1
    for index, on in enumerate(row):
        if on and start < 0:
            start = index
        elif not on and start >= 0:
            found.append((start, index - 1))
            start = -1
    if start >= 0:
        found.append((start, len(row) - 1))
    return found
