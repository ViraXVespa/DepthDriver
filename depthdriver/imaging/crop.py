"""Crop, trim, pad, fit onto a canvas, flip, split into cells. Nothing here depends on an art style."""
from __future__ import annotations

import numpy as np
from PIL import Image

from .resize import resize_rgba

Box = tuple[int, int, int, int]


def bbox(im: Image.Image, alpha_min: int = 1) -> Box | None:
    """(left, top, right, bottom) of pixels with alpha >= alpha_min, or None when there are none."""
    a = im.convert("RGBA").getchannel("A")
    if alpha_min > 1:
        a = a.point(lambda v: 255 if v >= alpha_min else 0)
    return a.getbbox()


def core_box(im: Image.Image, alpha_min: int = 128) -> Box | None:
    """Box of the solid body (alpha >= alpha_min), falling back to any alpha."""
    return bbox(im, alpha_min) or im.convert("RGBA").getbbox()


def crop(im: Image.Image, box: Box, pad: int = 0) -> Image.Image:
    """Crop to a (left, top, right, bottom) box, grown by `pad` px and kept inside the picture."""
    l, t, r, b = box
    return im.crop((max(0, l - pad), max(0, t - pad), min(im.width, r + pad), min(im.height, b + pad)))


def trim(im: Image.Image, pad: int = 0, alpha_min: int = 1, bg=None, tol: int = 0) -> Image.Image:
    """Crop away empty margins. Empty means transparent (alpha < alpha_min) or, with `bg`, within `tol` of that colour.
    A picture with nothing in it is returned as is."""
    rgba = im.convert("RGBA")
    if bg is None:
        box = bbox(rgba, alpha_min)
    else:
        arr = np.asarray(rgba)
        near = np.abs(arr[..., :3].astype(int) - np.array(bg[:3])).max(axis=2) <= tol
        solid = (~near) & (arr[..., 3] >= alpha_min)
        ys, xs = np.nonzero(solid)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(xs) else None
    if box is None:
        return rgba
    return crop(rgba, box, pad)


def pad(im: Image.Image, left: int = 0, top: int = 0, right: int = 0, bottom: int = 0, color=(0, 0, 0, 0)) -> Image.Image:
    """Add margins in `color` (default transparent)."""
    rgba = im.convert("RGBA")
    col = tuple(color) + (255,) * (4 - len(color))
    out = Image.new("RGBA", (rgba.width + left + right, rgba.height + top + bottom), col)
    out.paste(rgba, (left, top))
    return out


def pad_to(im: Image.Image, size: tuple[int, int], anchor: str = "center", color=(0, 0, 0, 0)) -> Image.Image:
    """Place the picture, unscaled, on a canvas of `size` (it must fit). anchor: center, bottom, top."""
    rgba = im.convert("RGBA")
    w, h = size
    if rgba.width > w or rgba.height > h:
        raise ValueError(f"{rgba.width}x{rgba.height} does not fit a {w}x{h} canvas")
    col = tuple(color) + (255,) * (4 - len(color))
    out = Image.new("RGBA", (w, h), col)
    x = (w - rgba.width) // 2
    y = {"center": (h - rgba.height) // 2, "top": 0, "bottom": h - rgba.height}[anchor]
    out.paste(rgba, (x, y))
    return out


def fit(im: Image.Image, size: tuple[int, int], margin: int = 0, anchor: str = "center", alpha_min: int = 24,
        resample=None, trim_first: bool = True) -> Image.Image:
    """Scale the subject to fit a canvas of `size`, centred (or on the bottom edge), leaving `margin` px around it.

    The subject is the opaque box (pixels under `alpha_min` do not count, so a faint glow does not shrink the
    subject). `resample` is a Pillow filter; by default resize_rgba (nearest when growing, area average when shrinking).
    """
    rgba = im.convert("RGBA")
    box = (bbox(rgba, alpha_min) or rgba.getbbox()) if trim_first else (0, 0, rgba.width, rgba.height)
    w, h = size
    if not box:
        return Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cut = rgba.crop(box)
    avail_w, avail_h = max(1, w - 2 * margin), max(1, h - 2 * margin)
    scale = min(avail_w / cut.width, avail_h / cut.height)
    nw, nh = max(1, round(cut.width * scale)), max(1, round(cut.height * scale))
    scaled = resize_rgba(cut, (nw, nh)) if resample is None else cut.resize((nw, nh), resample)
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = {"center": (h - nh) // 2, "top": margin, "bottom": h - margin - nh}[anchor]
    out.paste(scaled, ((w - nw) // 2, y))
    return out


def fit_axis(im: Image.Image, width: int | None = None, height: int | None = None) -> Image.Image | None:
    """Crop to the opaque box and scale so its width (or height) equals the given size; the other side follows."""
    box = im.convert("RGBA").getbbox()
    if box is None:
        return None
    cut = im.convert("RGBA").crop(box)
    if width is not None:
        size = (width, max(1, round(cut.height * width / cut.width)))
    elif height is not None:
        size = (max(1, round(cut.width * height / cut.height)), height)
    else:
        raise ValueError("give a width or a height")
    return resize_rgba(cut, size)


def flip(im: Image.Image, horizontal: bool = True) -> Image.Image:
    return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT if horizontal else Image.Transpose.FLIP_TOP_BOTTOM)


def split_grid(im: Image.Image, cols: int, rows: int) -> list[Image.Image]:
    """Equal cells, row by row. Leftover pixels on the right and bottom edge are dropped."""
    cw, ch = im.width // cols, im.height // rows
    return [im.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)) for r in range(rows) for c in range(cols)]
