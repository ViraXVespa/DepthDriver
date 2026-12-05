"""Load and save pictures; read colours, boxes and points written as text."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image


def load(path, mode: str = "RGBA") -> Image.Image:
    """Open a picture fully decoded and converted (the file is closed)."""
    with Image.open(path) as im:
        return im.convert(mode)


def save(im: Image.Image, path) -> Path:
    """Save a picture, creating folders. Returns the path."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    im.save(p)
    return p


def to_np(im: Image.Image, mode: str = "RGBA") -> np.ndarray:
    """A writable uint8 H x W x C copy."""
    return np.array(im.convert(mode), dtype=np.uint8, copy=True)


def from_np(arr: np.ndarray) -> Image.Image:
    channels = 1 if arr.ndim == 2 else arr.shape[2]
    mode = {1: "L", 3: "RGB", 4: "RGBA"}[channels]
    return Image.fromarray(np.asarray(arr).astype(np.uint8, copy=False), mode)


def hex_of(rgb) -> str:
    return "#%02X%02X%02X" % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def parse_color(text) -> tuple[int, int, int]:
    """'#ff00ff', 'ff00ff' or '255,0,255' (or an RGB tuple) to an RGB tuple."""
    if isinstance(text, (tuple, list)):
        vals = [int(v) for v in text[:3]]
    else:
        t = str(text).strip().lstrip("#")
        if "," in t:
            vals = [int(v) for v in t.split(",")]
        elif len(t) in (6, 8):
            vals = [int(t[i:i + 2], 16) for i in (0, 2, 4)]
        elif len(t) == 3:
            vals = [int(c * 2, 16) for c in t]
        else:
            raise ValueError(f"not a colour: {text!r} (write #rrggbb or r,g,b)")
    if len(vals) != 3 or any(not 0 <= v <= 255 for v in vals):
        raise ValueError(f"not a colour: {text!r} (write #rrggbb or r,g,b)")
    return tuple(vals)  # type: ignore[return-value]


def parse_box(text, size: tuple[int, int] | None = None) -> tuple[int, int, int, int]:
    """'x,y,w,h' (pixels) to a (left, top, right, bottom) box. With `size`, a box outside the picture is an error."""
    try:
        x, y, w, h = (int(float(v)) for v in str(text).replace("x", ",").replace(" ", "").split(","))
    except ValueError:
        raise ValueError(f"not a box: {text!r} (write x,y,w,h in pixels)") from None
    if w <= 0 or h <= 0:
        raise ValueError(f"box {text!r} needs a width and height above 0")
    box = (x, y, x + w, y + h)
    if size is not None and (x < 0 or y < 0 or box[2] > size[0] or box[3] > size[1]):
        raise ValueError(f"box {text!r} is outside the {size[0]}x{size[1]} picture")
    return box


def parse_point(text) -> tuple[float, float]:
    try:
        x, y = (float(v) for v in str(text).replace(" ", "").split(","))
    except ValueError:
        raise ValueError(f"not a point: {text!r} (write x,y)") from None
    return x, y


def parse_size(text) -> tuple[int, int]:
    """'64' (square) or '64x48' to (w, h)."""
    t = str(text).lower().replace(" ", "")
    try:
        parts = [int(v) for v in t.split("x")]
    except ValueError:
        parts = []
    if len(parts) == 1:
        parts = parts * 2
    if len(parts) != 2 or min(parts) < 1:
        raise ValueError(f"not a size: {text!r} (write 64 or 64x48)")
    return parts[0], parts[1]
