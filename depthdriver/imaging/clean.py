"""Clean up a cut-out: drop specks, keep the main mass."""
from __future__ import annotations

import numpy as np
from PIL import Image

from ._mask import components, dilate


def keep_largest(im: Image.Image, alpha_min: int = 128) -> Image.Image:
    """Keep only the largest connected mass of opaque pixels (8-way); everything else becomes clear. A speck left by a
    keyer must not shrink the subject when the picture is fitted to a canvas."""
    arr = np.array(im.convert("RGBA"))
    solid = arr[..., 3] >= alpha_min
    n, lab, areas, _touch = components(solid)
    if n == 0:
        return Image.fromarray(arr, "RGBA")
    best = int(np.argmax(areas[1:]) + 1)
    drop = (arr[..., 3] > 0) & ~dilate(lab == best, 1)  # the mass plus its one-pixel soft edge stays
    arr[drop] = 0
    return Image.fromarray(arr, "RGBA")


def drop_specks(im: Image.Image, min_area: int = 8, alpha_min: int = 128) -> tuple[Image.Image, int]:
    """Clear every separate opaque mass smaller than `min_area` pixels. Returns (picture, how many specks went)."""
    arr = np.array(im.convert("RGBA"))
    solid = arr[..., 3] >= alpha_min
    n, lab, areas, _touch = components(solid)
    small = [i for i in range(1, n + 1) if areas[i] < min_area]
    if small:
        hit = np.isin(lab, small)
        arr[dilate(hit, 1) & (arr[..., 3] < alpha_min) | hit] = 0
    return Image.fromarray(arr, "RGBA"), len(small)
