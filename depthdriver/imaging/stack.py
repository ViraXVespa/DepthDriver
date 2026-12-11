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


def _anchor_of(solid: np.ndarray, mode: str) -> float:
    """The anchor a silhouette (a boolean mask of the pixels at or above the alpha threshold) reads at."""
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


def _measure(im: Image.Image, mode: str, alpha_min: int) -> tuple[float | None, int, str | None]:
    """(anchor, silhouette pixels, problem): what one frame's alpha silhouette measures.

    The anchor is read from the silhouette — the pixels at or above `alpha_min`. A frame whose
    silhouette is the whole canvas is opaque: its alpha channel holds no outline, so any anchor
    would only read the frame's own edges; and a frame with no silhouette at all has nothing to
    read. Both come back unmeasured with the plain-words reason, never as an anchor.
    """
    arr = np.asarray(im.convert("RGBA"))
    solid = arr[..., 3] >= alpha_min
    n = int(solid.sum())
    if n == 0:
        return None, 0, (f"it has no silhouette — no pixel is at or above alpha {alpha_min}, "
                         "so there is no outline to read an anchor from")
    if n == solid.size:
        return None, n, (f"it is opaque — every pixel is at or above alpha {alpha_min}, "
                         "so its alpha channel holds no silhouette and an anchor would only read the frame's own edges")
    return _anchor_of(solid, mode), n, None


def align(frames: list[Image.Image], mode: str = "baseline", ref: Image.Image | None = None, alpha_min: int = 8) -> tuple[list[Image.Image], dict]:
    """Shift frames (same canvas size kept, nothing scaled) so they share an anchor, so a loop does not wobble.

    baseline: bottom edge of the opaque pixels. top: top edge. center-x: centre of the opaque box. mass-x: centre of
    mass of the upper half. Every frame lines up with `ref` when given, otherwise with the lowest / right-most
    frame for baseline and with the first frame for the others.

    Returns (frames, report). The report carries the measurement's basis, so a shift of 0 that was
    measured never reads like a shift of 0 that was not: `shifts` per frame; `frames`, one entry per
    frame with `measured`, the `anchor` it was read at, the `solid_px` the anchor was read from, the
    sub-pixel `residual` left after the whole-pixel shift, and the plain-words `problem` when the
    frame could not be measured; `target`, the anchor everything lined up with and its own basis;
    `problems`, every unmeasured frame (or the reference) named with its reason; `message`, the
    summary in plain words; `ok`, true only when every frame was measured against a measured target.
    A frame that cannot be measured is left where it was.
    """
    if mode not in MODES:
        raise ValueError(f"mode {mode!r} is not one of {MODES}")
    measured = [_measure(f, mode, alpha_min) for f in frames]
    problems: list[str] = []
    target: tuple[float, int] | None = None
    if ref is not None:
        t_anchor, t_solid, t_problem = _measure(ref, mode, alpha_min)
        if t_problem is not None:
            problems.append(f"the reference picture could not be measured — {t_problem}; nothing was lined up with it")
        else:
            target = (t_anchor, t_solid)
    else:
        known = [(a, n) for a, n, p in measured if p is None]
        if known:
            target = (max(known, key=lambda kn: kn[0]) if mode == "baseline" else known[0])
    out, basis = [], []
    for i, (f, (a, n, problem)) in enumerate(zip(frames, measured)):
        if problem is not None:
            problems.append(f"frame {i} was left where it was — {problem}")
            out.append(f)
            basis.append({"measured": False, "shift": 0, "anchor": None, "solid_px": n, "residual": None, "problem": problem})
            continue
        if target is None:
            why = ("the reference picture could not be measured, so there is no anchor to line up with" if ref is not None
                   else "no frame in the set could be measured, so there is no anchor to line up with")
            problems.append(f"frame {i} was left where it was — {why}")
            out.append(f)
            basis.append({"measured": False, "shift": 0, "anchor": a, "solid_px": n, "residual": None, "problem": why})
            continue
        d = int(round(target[0] - a))
        basis.append({"measured": True, "shift": d, "anchor": a, "solid_px": n,
                      "residual": round(target[0] - a - d, 3), "problem": None})
        if d == 0:
            out.append(f)
            continue
        canvas = Image.new("RGBA", f.size, (0, 0, 0, 0))
        canvas.paste(f.convert("RGBA"), (d, 0) if mode in ("center-x", "mass-x") else (0, d))
        out.append(canvas)
    shifts = [b["shift"] for b in basis]
    n_measured = sum(1 for b in basis if b["measured"])
    ok = bool(frames) and n_measured == len(frames)
    if not frames:
        message = "no frames were given, so nothing was lined up"
    elif ok:
        message = f"every frame was measured and lined up on the {mode} anchor"
    elif n_measured:
        message = (f"{n_measured} of {len(frames)} frames were measured and lined up on the {mode} anchor; "
                   f"{len(frames) - n_measured} could not be measured and were left where they were")
    else:
        message = "no frame could be measured, so nothing was lined up"
    report = {"mode": mode, "ok": ok, "shifts": shifts, "frames": basis,
              "target": {"anchor": target[0], "solid_px": target[1]} if target else None,
              "problems": problems, "message": message}
    return out, report


def content_box(frames: list[Image.Image], alpha_min: int = 1) -> tuple[int, int, int, int] | None:
    """The box that holds the opaque pixels of every frame (to trim a whole animation by one common box)."""
    boxes = [b for b in (bbox(f, alpha_min) for f in frames) if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
