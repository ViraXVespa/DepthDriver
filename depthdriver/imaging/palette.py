"""Dominant colours, quantize, and snap a picture to a palette (from parameters or a style pack)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .color import rgb_to_lab
from .imgio import hex_of, parse_color


def dominant(im: Image.Image, n: int = 6, alpha_min: int = 16) -> list[tuple[tuple[int, int, int], float]]:
    """Dominant colours as [(rgb, percent of opaque pixels)]. Colours are grouped to 4 bits per channel, then averaged."""
    a = np.asarray(im.convert("RGBA"))
    px = a[a[..., 3] >= alpha_min][:, :3]
    if len(px) == 0:
        return []
    q = (px >> 4).astype(np.int32)
    key = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    vals, cnt = np.unique(key, return_counts=True)
    out = []
    for i in np.argsort(-cnt)[:n]:
        sel = px[key == vals[i]]
        out.append((tuple(int(v) for v in sel.mean(axis=0).round()), round(100.0 * cnt[i] / len(px), 1)))
    return out


def colour_shares(im: Image.Image, alpha_min: int = 16) -> dict[str, float]:
    """The picture's palette as colour words: each word in imaging.color's
    bands with its share (0-1) of the opaque pixels. Near-clear pixels do
    not vote — a sprite's transparent surround is not black paint. A
    picture with no opaque pixels has no palette ({})."""
    from .color import pixel_colour_names

    a = np.asarray(im.convert("RGBA"))
    px = a[a[..., 3] >= alpha_min][:, :3]
    if len(px) == 0:
        return {}
    names, counts = np.unique(pixel_colour_names(px.reshape(-1, 1, 3)).reshape(-1),
                              return_counts=True)
    return {str(name): round(float(count) / len(px), 4)
            for name, count in zip(names, counts) if count}


def share_delta(a: dict[str, float], b: dict[str, float]) -> float:
    """How far two colour-word palettes (colour_shares) sit apart: the
    largest single word's share change, 0-1. A repaint that changed
    nothing material scores near 0; one that recoloured a region moves
    that region's words by its share of the picture."""
    words = set(a) | set(b)
    return max((abs(a.get(w, 0.0) - b.get(w, 0.0)) for w in words), default=0.0)


def count_colors(im: Image.Image, alpha_min: int = 16) -> int:
    """How many different colours the opaque pixels use."""
    a = np.asarray(im.convert("RGBA"))
    px = a[a[..., 3] >= alpha_min][:, :3]
    return int(len(np.unique(px, axis=0))) if len(px) else 0


def quantize(im: Image.Image, colors: int = 24) -> Image.Image:
    """Reduce to a median-cut palette of `colors`; alpha is kept and near-clear pixels are cleared."""
    rgba = im.convert("RGBA")
    alpha = rgba.getchannel("A")
    pal = rgba.convert("RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    out = pal.convert("RGB").convert("RGBA")
    arr = np.array(out)
    a = np.asarray(alpha)
    arr[..., 3] = a
    arr[a < 16] = 0
    return Image.fromarray(arr, "RGBA")


def load_palette(spec) -> list[tuple[int, int, int]]:
    """A palette from a list of colours, a string of hex colours ('#1a1c2c,#5d275d ...'), or a text file with one
    hex colour per line (.hex, .txt or .pal; blank lines and lines starting with ; or // are ignored)."""
    if isinstance(spec, (list, tuple)):
        cols = [parse_color(c) for c in spec]
    else:
        p = Path(str(spec))
        if p.suffix.lower() in (".hex", ".txt", ".pal") and p.is_file():
            lines = [l.strip() for l in p.read_text(encoding="utf-8").splitlines()]
            tokens = [l.split()[0] for l in lines if l and not l.startswith((";", "//"))]
        else:
            tokens = [t for t in str(spec).replace(";", ",").replace(" ", ",").split(",") if t]
        cols = []
        for t in tokens:
            h = t.lstrip("#")
            if len(h) != 6 or any(c not in "0123456789abcdefABCDEF" for c in h):
                raise ValueError(f"not a hex colour in the palette: {t!r} (write #rrggbb)")
            cols.append(parse_color(h))
    if not cols:
        raise ValueError("a palette needs at least one colour")
    return cols


def snap(im: Image.Image, palette: list[tuple[int, int, int]], space: str = "lab", alpha_min: int = 16) -> Image.Image:
    """Repaint every opaque pixel with the nearest palette colour (Lab distance by default, or 'rgb').
    Alpha is unchanged. This is the palette step of a style pack."""
    if not palette:
        raise ValueError("a palette needs at least one colour")
    arr = np.array(im.convert("RGBA"))
    pal = np.array(palette, dtype=np.uint8)
    flat = arr[..., :3].reshape(-1, 3)
    uniq, inverse = np.unique(flat, axis=0, return_inverse=True)
    if space == "lab":
        u, p = rgb_to_lab(uniq), rgb_to_lab(pal)
    elif space == "rgb":
        u, p = uniq.astype(np.float32), pal.astype(np.float32)
    else:
        raise ValueError("space is 'lab' or 'rgb'")
    d = ((u[:, None, :] - p[None, :, :]) ** 2).sum(-1)
    chosen = pal[d.argmin(axis=1)][inverse.reshape(-1)].reshape(arr.shape[:2] + (3,))
    keep = arr[..., 3] >= alpha_min
    arr[..., :3] = np.where(keep[..., None], chosen, arr[..., :3])
    return Image.fromarray(arr, "RGBA")


def hexes(colors) -> list[str]:
    return [hex_of(c) for c in colors]
