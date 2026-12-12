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


# ---------------------------------------------------------------- state ladder
# Ported from the Video B production machinery (timelapse/spine/build_morph.py):
# a sprite interpolated between two graded states — plain -> finished — through
# stepped palette states on a palette both states share, plus the hue-band
# remap from build_finale.py's Ainz prep. snap repaints TO a palette; these
# move BETWEEN states and WITHIN one hue band.

#: The ladder steps the production runs used (state 4 of 5 is the standing
#: prop itself, byte-identical — the endpoints are never repainted).
LADDER_TS = (0.0, 0.3, 0.55, 0.8, 1.0)


def shared_palette(images, extra=()) -> list[tuple[int, int, int]]:
    """The palette a set of state images share: the opaque colours of every
    image, sampled (every 7th opaque pixel — the states are graded versions
    of one sprite, so the sample carries their ramps), plus any `extra`
    colours the caller pins (hex or rgb). Sorted, so the palette is stable
    across runs."""
    cols = set()
    for im in images:
        a = np.asarray(im.convert("RGBA"))
        op = a[a[..., 3] > 0][:, :3]
        for px in op[::7]:
            cols.add(tuple(int(v) for v in px))
    for c in extra:
        cols.add(parse_color(c))
    if not cols:
        raise ValueError("the states share no opaque colours — no palette to ladder on")
    return sorted(cols)


def _snap_rgb(im: Image.Image, pal: np.ndarray) -> Image.Image:
    """The ladder's own snap: nearest palette colour in plain RGB distance,
    every pixel repainted, alpha carried through. The mix's clear pixels hold
    lerped colour the finished state's alpha (already in the mix) decides
    whether to show — the production semantics, not snap's Lab repaint."""
    a = np.asarray(im.convert("RGBA")).astype(np.float32)
    rgb, al = a[..., :3], a[..., 3]
    flat = rgb.reshape(-1, 3)
    d = ((flat[:, None, :] - pal[None, :, :]) ** 2).sum(-1)
    out = pal[d.argmin(1)].reshape(rgb.shape)
    return Image.fromarray(np.dstack([out, al]).astype(np.uint8), "RGBA")


def lerp_state(fin: Image.Image, plain: Image.Image, t: float, palette) -> Image.Image:
    """One stepped state between two graded states of one sprite: the plain
    and finished pictures mixed at `t`, the mix's alpha taken from the
    finished state, the mix snapped to the shared `palette`. t <= 0 returns
    the plain state and t >= 1 the finished state themselves (copies), so a
    ladder's ends are byte-identical to the standing sprites."""
    if t <= 0:
        return plain.copy()
    if t >= 1:
        return fin.copy()
    if fin.size != plain.size:
        raise ValueError("the two states must be the same size")
    if not palette:
        raise ValueError("a palette needs at least one colour")
    pal = np.array([tuple(int(v) for v in c) for c in palette], dtype=np.float32)
    fa = np.asarray(fin.convert("RGBA")).astype(np.float32)
    pa = np.asarray(plain.convert("RGBA")).astype(np.float32)
    mix = pa * (1 - t) + fa * t
    mix[..., 3] = fa[..., 3]
    return _snap_rgb(Image.fromarray(mix.astype(np.uint8), "RGBA"), pal)


def state_ladder(fin: Image.Image, plain: Image.Image, ts=LADDER_TS, palette=None) -> list[Image.Image]:
    """The stepped states between two graded states of one sprite, one per
    `t` in `ts` (the production steps by default). Without a `palette`, the
    shared palette is built from the two states themselves."""
    if fin.size != plain.size:
        raise ValueError("the two states must be the same size")
    if palette is None:
        palette = shared_palette([fin, plain])
    return [lerp_state(fin, plain, t, palette) for t in ts]


def rotate_hue_band(im: Image.Image, lo: float, hi: float, shift: float,
                    sat_min: float = 0.43, val_min: float = 0.33) -> Image.Image:
    """Rotate one hue band of a picture by `shift` degrees: pixels whose hue
    sits in the band — `lo` to `hi` degrees, wrapping past 360 when lo > hi —
    with saturation at least `sat_min` and value at least `val_min` take
    hue + shift, their saturation and value kept. Every other pixel, and
    every clear pixel, is byte-identical to the input.

    Ported from the Video B Ainz prep: the generator's magenta orbs and eyes
    (hue grid 205-246 of 255, saturation over 110, value over 85) were set
    onto deep red on the quantised sprite, the rest of the palette untouched.
    The port rotates by a stated amount instead of setting an absolute hue,
    so the band's own shading survives the move."""
    from .color import hsv, rgb_from_hsv

    arr = np.array(im.convert("RGBA"))
    h, s, v = hsv(arr[..., :3])
    in_band = (h >= lo) & (h <= hi) if lo <= hi else (h >= lo) | (h <= hi)
    mask = in_band & (s >= sat_min) & (v >= val_min) & (arr[..., 3] > 0)
    if mask.any():
        arr[..., :3][mask] = rgb_from_hsv((h[mask] + shift) % 360.0, s[mask], v[mask])
    return Image.fromarray(arr, "RGBA")
