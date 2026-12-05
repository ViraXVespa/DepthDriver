"""Stack layers, pack and unpack sheets, line frames up."""
from __future__ import annotations

import numpy as np
from PIL import Image

from .crop import bbox


def restack(layers: list[Image.Image], offsets: list[tuple[int, int]] | None = None, size: tuple[int, int] | None = None) -> Image.Image:
    """Composite layers bottom to top: later layers cover earlier ones where they are opaque.

    Without `size` every layer must be the same size and they stack at 0,0 (pieces shot from one shared camera).
    With `size`, layers may differ and `offsets` gives each one's (x, y).
    """
    if not layers:
        raise ValueError("restack needs at least one layer")
    if size is None:
        size = layers[0].size
        for i, layer in enumerate(layers):
            if layer.size != size:
                raise ValueError(f"layer {i} is {layer.width}x{layer.height}, expected {size[0]}x{size[1]} (pass size and offsets to stack different sizes)")
    canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    for i, layer in enumerate(layers):
        x, y = offsets[i] if offsets else (0, 0)
        piece = Image.new("RGBA", size, (0, 0, 0, 0))
        piece.paste(layer.convert("RGBA"), (x, y))
        canvas.alpha_composite(piece)
    return canvas


def pack_sheet(frames: list[Image.Image], cols: int | None = None, cell: tuple[int, int] | None = None, gap: int = 0,
               bg=(0, 0, 0, 0)) -> tuple[Image.Image, dict]:
    """Lay frames out row by row on one sheet. Cells share one size (the biggest frame, or `cell`); a smaller frame sits
    at the top left of its cell. Returns (sheet, meta) where meta can unpack it again."""
    if not frames:
        raise ValueError("a sheet needs at least one frame")
    n = len(frames)
    cols = cols or n
    rows = -(-n // cols)
    cw = cell[0] if cell else max(f.width for f in frames)
    ch = cell[1] if cell else max(f.height for f in frames)
    col = tuple(bg) + (255,) * (4 - len(bg))
    sheet = Image.new("RGBA", (cols * cw + (cols - 1) * gap, rows * ch + (rows - 1) * gap), col)
    for i, f in enumerate(frames):
        rgba = f.convert("RGBA")
        if rgba.width > cw or rgba.height > ch:
            raise ValueError(f"frame {i} is {rgba.width}x{rgba.height}, bigger than the {cw}x{ch} cell")
        sheet.paste(rgba, ((i % cols) * (cw + gap), (i // cols) * (ch + gap)))
    return sheet, {"cols": cols, "rows": rows, "cell": [cw, ch], "gap": gap, "frames": n}


def unpack_sheet(sheet: Image.Image, cols: int, rows: int | None = None, cell: tuple[int, int] | None = None, gap: int = 0,
                 count: int | None = None) -> list[Image.Image]:
    """Cut a sheet into frames, row by row. Without `cell` the cell size is worked out from the sheet and gap."""
    rows = rows or 1
    cw = cell[0] if cell else (sheet.width - (cols - 1) * gap) // cols
    ch = cell[1] if cell else (sheet.height - (rows - 1) * gap) // rows
    out = []
    for r in range(rows):
        for c in range(cols):
            x, y = c * (cw + gap), r * (ch + gap)
            if x + cw > sheet.width or y + ch > sheet.height:
                raise ValueError(f"the {cols}x{rows} grid of {cw}x{ch} cells does not fit a {sheet.width}x{sheet.height} sheet")
            out.append(sheet.crop((x, y, x + cw, y + ch)))
    return out[:count] if count else out


MODES = ("baseline", "top", "center-x", "mass-x")


def _anchor(im: Image.Image, mode: str, alpha_min: int) -> float | None:
    arr = np.asarray(im.convert("RGBA"))
    solid = arr[..., 3] >= alpha_min
    if not solid.any():
        return None
    if mode == "baseline":
        return float(np.flatnonzero(solid.any(axis=1))[-1] + 1)
    if mode == "top":
        return float(np.flatnonzero(solid.any(axis=1))[0])
    if mode == "center-x":
        cols = np.flatnonzero(solid.any(axis=0))
        return (cols[0] + cols[-1] + 1) / 2.0
    if mode == "mass-x":  # centre of mass of the upper half: the torso, not a swinging arm or a trailing foot
        top = solid[: max(1, solid.shape[0] // 2)]
        ys, xs = np.nonzero(top if top.any() else solid)
        return float(xs.mean())
    raise ValueError(f"mode {mode!r} is not one of {MODES}")


def align(frames: list[Image.Image], mode: str = "baseline", ref: Image.Image | None = None, alpha_min: int = 8) -> tuple[list[Image.Image], list[int]]:
    """Shift frames (same canvas size kept, nothing scaled) so they share an anchor, so a loop does not wobble.

    baseline: bottom edge of the opaque pixels. top: top edge. center-x: centre of the opaque box. mass-x: centre of
    mass of the upper half. Every frame lines up with `ref` when given, otherwise with the lowest / right-most
    frame for baseline and with the first frame for the others. Returns (frames, shift per frame in px along the axis).
    """
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} is not one of {MODES}")
    anchors = [_anchor(f, mode, alpha_min) for f in frames]
    if ref is not None:
        target = _anchor(ref, mode, alpha_min)
    else:
        known = [a for a in anchors if a is not None]
        target = (max(known) if mode == "baseline" else known[0]) if known else None
    out, shifts = [], []
    for f, a in zip(frames, anchors):
        if a is None or target is None:
            out.append(f)
            shifts.append(0)
            continue
        d = int(round(target - a))
        shifts.append(d)
        if d == 0:
            out.append(f)
            continue
        canvas = Image.new("RGBA", f.size, (0, 0, 0, 0))
        canvas.paste(f.convert("RGBA"), (d, 0) if mode in ("center-x", "mass-x") else (0, d))
        out.append(canvas)
    return out, shifts


def content_box(frames: list[Image.Image], alpha_min: int = 1) -> tuple[int, int, int, int] | None:
    """The box that holds the opaque pixels of every frame (to trim a whole animation by one common box)."""
    boxes = [b for b in (bbox(f, alpha_min) for f in frames) if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
