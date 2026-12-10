"""Crop, trim, pad, fit onto a canvas, flip, rotate, split into cells. Nothing here depends on an art style."""
from __future__ import annotations

import numpy as np
from PIL import Image

from .resize import resize_rgba, scale_to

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


_RESAMPLES = {"nearest": Image.Resampling.NEAREST, "bilinear": Image.Resampling.BILINEAR,
              "bicubic": Image.Resampling.BICUBIC}
# Pillow's names count the turn counter-clockwise: its ROTATE_270 is a 90-degree clockwise turn.
_EXACT_TURNS = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                270: Image.Transpose.ROTATE_90}


def rotate(im: Image.Image, angle: float, method: str = "nearest", canvas: str = "expand", bg=None) -> Image.Image:
    """Turn a picture by `angle` degrees clockwise (the screen convention, y down — the way
    Godot's rotation_degrees turns). Right angles are exact transposes: no pixel is blended,
    dropped or invented, and 90/270 swap the width and height. Any other angle resamples with
    `method`: "nearest" keeps exact pixels (the pixel-art choice), "bilinear" and "bicubic"
    blend. `canvas` says what happens to the frame: "expand" grows it so the whole turned
    picture fits, "keep" holds the original size and what turns outside it is lost. Corners
    the turn exposes stay transparent unless `bg` (an RGB colour) paints them with it, opaque.
    Alpha turns with the picture; the work is done in RGBA."""
    rgba = im.convert("RGBA")
    turned = angle % 360.0
    if turned % 90 == 0:
        return rgba.copy() if turned == 0 else rgba.transpose(_EXACT_TURNS[int(turned)])
    fill = (0, 0, 0, 0) if bg is None else (bg[0], bg[1], bg[2], 255)
    return rgba.rotate(-turned, resample=_RESAMPLES[method], expand=canvas == "expand", fillcolor=fill)


def split_grid(im: Image.Image, cols: int, rows: int) -> list[Image.Image]:
    """Equal cells, row by row. Leftover pixels on the right and bottom edge are dropped."""
    cw, ch = im.width // cols, im.height // rows
    return [im.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)) for r in range(rows) for c in range(cols)]


GRID_TOL = 0.015  # a detected grid sets the scale only when its pitch is this close to the fit scale


def geometry(ref, alpha_min: int = 128) -> tuple[tuple[int, int], Box | None]:
    """((canvas width, height), solid body box) of a reference picture. Save this to fit against later without keeping
    the picture (a re-run then does not fit against its own output)."""
    if isinstance(ref, Image.Image):
        return ref.size, core_box(ref, alpha_min)
    (w, h), box = ref
    return (int(w), int(h)), (tuple(int(v) for v in box) if box else None)  # type: ignore[return-value]


def fit_like(im: Image.Image, ref, alpha_min: int = 128, method: str = "area", grid: tuple[float, float, float] | None = None,
             v_align: str = "bottom", h_align: str = "center") -> Image.Image:
    """Place a cut-out on a canvas exactly like `ref` (the picture it replaces): the canvas has ref's size, the solid body is
    scaled to the size of ref's body and lined up with it, by default on ref's bottom edge and horizontal centre. No
    recentring and no padding of its own beyond that.

    `ref` is a picture or a recorded ``geometry(ref)``. `method` is how it is scaled (see resize.scale_to). `grid` is
    (pitch, phase x, phase y) of art built on a coarse grid (pixelgrid): when the pitch is within GRID_TOL of the fit
    scale, that pitch becomes the scale and the crop starts on a grid line, so each output cell stays one cell.
    v_align is top, center or bottom; h_align is left, center or right."""
    if v_align not in ("top", "center", "bottom") or h_align not in ("left", "center", "right"):
        raise ValueError("v_align is top, center or bottom; h_align is left, center or right")
    im = im.convert("RGBA")
    (W, H), rb = geometry(ref, alpha_min)
    sb = core_box(im, alpha_min)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not rb or not sb:
        return out
    rw, rh = rb[2] - rb[0], rb[3] - rb[1]
    sw, sh = sb[2] - sb[0], sb[3] - sb[1]
    scale = float(np.sqrt((rw / max(1, sw)) * (rh / max(1, sh))))
    full = im.getbbox()
    if grid and abs(grid[0] * scale - 1.0) <= GRID_TOL:
        pitch, gx, gy = grid
        scale = 1.0 / pitch
        x0 = gx + np.floor((full[0] - gx) / pitch) * pitch
        y0 = gy + np.floor((full[1] - gy) / pitch) * pitch
        nw = int(np.ceil((full[2] - x0) / pitch))
        nh = int(np.ceil((full[3] - y0) / pitch))
        cut = im.transform((max(1, round(nw * pitch)), max(1, round(nh * pitch))), Image.Transform.AFFINE,
                           (1, 0, x0, 0, 1, y0), Image.Resampling.NEAREST)
        full = (x0, y0, x0 + nw * pitch, y0 + nh * pitch)
    else:
        cut = im.crop(full)
        nw, nh = max(1, round(cut.width * scale)), max(1, round(cut.height * scale))
    small = scale_to(cut, (nw, nh), method)
    bx0, bx1 = (sb[0] - full[0]) * scale, (sb[2] - full[0]) * scale
    by0, by1 = (sb[1] - full[1]) * scale, (sb[3] - full[1]) * scale
    ox = {"left": rb[0] - bx0, "right": rb[2] - bx1}.get(h_align, (rb[0] + rb[2]) / 2.0 - (bx0 + bx1) / 2.0)
    oy = {"top": rb[1] - by0, "center": (rb[1] + rb[3]) / 2.0 - (by0 + by1) / 2.0}.get(v_align, rb[3] - by1)
    out.paste(small, (round(ox), round(oy)))  # no mask: pasting with alpha as its own mask would square partial alpha
    return out
