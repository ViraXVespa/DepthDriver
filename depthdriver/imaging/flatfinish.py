"""The flat finish: deterministic, model-free steps that turn flat lineless art into
clean pixel art — majority-vote downscale, lone-pixel cleanup, a derived outline,
and per-colour shade steps.

The recipe is the "Hibit" finish of agent-sprite-forge
(https://github.com/0x0funky/agent-sprite-forge): prompt for flat lineless art
(never for pixel art), then finish deterministically — one palette for the whole
subject, each output cell taking the majority colour of its supersampled source
block (never a blend), lone pixels cleaned when they are not high-contrast
detail in a worked spot (a lone pixel interrupting a flat field is a stray at
any contrast), an outline colour derived from the picture's own dominant saturated hue,
and, for maps, a darker/lighter step per colour chosen from the colours already
in the picture, so lighting and hit-flash never invent new colours.

Adapted from agent-sprite-forge's forge_hibit.py (MIT License, Copyright
(c) 2026 0x0funky): the majority-vote downsample with its coverage rule, the
lone-pixel cleanup with its weighted-RGB keep-contrast, the OKLab outline-colour
derivation, and the in-palette shade steps follow that module's algorithms,
rewritten for DepthDriver's RGBA pictures; no code is copied verbatim.
Nothing here assumes a style: block size, contrast and coverage are parameters
(a style pack can supply them).
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

from .color import oklab_to_rgb, rgb_to_oklab
from .imgio import hex_of

# The reference finish supersamples 8x8 source pixels per output cell, calls a cell
# transparent when less than 45% of it is covered, and spares a lone pixel whose
# weighted-RGB distance to its neighbours is at least 90. DepthDriver adds one
# line of its own to that spare rule: a lone pixel whose surrounding colour
# holds flat for FLAT_FIELD_RADIUS pixels in every direction interrupts a flat
# field, and is cleaned at any distance — the field is what the finish keeps
# flat, and detail (an eye, a glint) never sits in the middle of one.
DEFAULT_BLOCK = 8
COVERAGE = 0.45
KEEP_CONTRAST = 90.0
FLAT_FIELD_RADIUS = 3
_RGB_WEIGHTS = np.sqrt(np.array([0.30, 0.59, 0.11], dtype=np.float64))
_LUMA = np.array([0.30, 0.59, 0.11], dtype=np.float64)


def _rgba(im: Image.Image) -> np.ndarray:
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0  # clear pixels carry no colour, whatever the file stored
    return arr


def majority_downscale(im: Image.Image, to: int | None = None, block: int = DEFAULT_BLOCK,
                       coverage: float = COVERAGE, alpha_min: int = 128) -> Image.Image:
    """Shrink by majority vote: every output cell takes the majority colour of the
    opaque pixels in its source block. Never a blend or an average — every output
    colour is a colour the source already used, so flat regions stay flat and no
    in-between colours appear. A cell covered by opaque pixels over less than
    `coverage` of its block is transparent. `to` is the output width in cells
    (the height follows the picture's shape); without it, `block` source pixels
    make one cell. Ties go to the colour that appears first in the block, reading
    left to right, top to bottom, so the result is the same on every run."""
    if to is not None and to < 1:
        raise ValueError("to must be at least 1 cell")
    if block < 1:
        raise ValueError("block must be at least 1 pixel")
    if not 0.0 <= coverage <= 1.0:
        raise ValueError("coverage must be between 0 and 1")
    arr = _rgba(im)
    h, w = arr.shape[:2]
    if to is not None:
        out_w = int(to)
        out_h = max(1, round(int(to) * h / w))
    else:
        out_w = max(1, -(-w // block))
        out_h = max(1, -(-h // block))
    out = np.zeros((out_h, out_w, 4), dtype=np.uint8)
    y_edges = np.linspace(0, h, out_h + 1).round().astype(int)
    x_edges = np.linspace(0, w, out_w + 1).round().astype(int)
    for oy in range(out_h):
        for ox in range(out_w):
            cell = arr[y_edges[oy]:y_edges[oy + 1], x_edges[ox]:x_edges[ox + 1]].reshape(-1, 4)
            if len(cell) == 0:
                continue
            solid = cell[cell[:, 3] >= alpha_min]
            if len(solid) / len(cell) < coverage:
                continue  # not covered enough: the cell is clear
            colours, counts = np.unique(solid[:, :3], axis=0, return_counts=True)
            best = counts.max()
            tied = colours[counts == best]
            if len(tied) == 1:
                rgb = tied[0]
            else:
                flat = [tuple(c) for c in solid[:, :3].tolist()]
                rgb = tied.tolist()[min(range(len(tied)), key=lambda i: flat.index(tuple(tied[i])))]
            out[oy, ox] = (*rgb, 255)
    return Image.fromarray(out, "RGBA")


def _lone_repaint_map(arr: np.ndarray, alpha_min: int, spare_contrast: float,
                      flat_radius: int) -> tuple[np.ndarray, np.ndarray]:
    """One cleanup pass over the whole picture at once: (hit, best), where
    hit is a bool H x W map of the pixels the pass repaints and best the
    float64 H x W x 3 colour each hit pixel takes.

    The rule is the lone-pixel rule of `clean_lone_pixels`, evaluated for
    every pixel from the same pass-start snapshot the per-pixel walk read:
    a pixel is lone when it sits inside the body (itself and all four
    neighbours opaque), no neighbour shares its colour, and at least two
    neighbours agree on one colour — the winner being the first colour in
    up/down/left/right order to reach the top count, the per-pixel rule's
    tie-break. A lone pixel is repainted when that colour holds flat for
    `flat_radius` pixels in every direction around it (a field that would
    run off the picture's edge cannot be verified, so it does not count),
    or when its weighted-RGB distance to the colour is under
    `spare_contrast`. Colour identity is decided on the exact RGB bytes,
    and the distance is the per-pixel rule's expression in float64, so
    the map is the walk's verdict pixel for pixel (issue #955; the
    equivalence is pinned by tests/unit/test_flatfinish.py)."""
    h, w = arr.shape[:2]
    hit = np.zeros((h, w), dtype=bool)
    best = np.zeros((h, w, 3), dtype=np.float64)
    if h < 3 or w < 3:
        return hit, best
    rgb = arr[..., :3]
    opaque = arr[..., 3] >= alpha_min
    key = ((rgb[..., 0].astype(np.int32) << 16)
           | (rgb[..., 1].astype(np.int32) << 8) | rgb[..., 2].astype(np.int32))
    inner = np.s_[1:-1, 1:-1]
    # The four neighbours, in the per-pixel rule's order: up, down, left, right.
    neigh_key = [key[:-2, 1:-1], key[2:, 1:-1], key[1:-1, :-2], key[1:-1, 2:]]
    inside = (opaque[inner] & opaque[:-2, 1:-1] & opaque[2:, 1:-1]
              & opaque[1:-1, :-2] & opaque[1:-1, 2:])
    shares = np.zeros(key[inner].shape, dtype=bool)
    for nk in neigh_key:
        shares |= nk == key[inner]
    counts = np.zeros(key[inner].shape + (4,), dtype=np.int64)
    for i in range(4):
        for j in range(4):
            counts[..., i] += neigh_key[j] == neigh_key[i]
    best_i = counts.argmax(axis=-1)  # first maximal candidate: the rule's tie-break
    best_n = counts.max(axis=-1)
    best_key_in = np.choose(best_i, neigh_key)
    # The winning colour as float64, unpacked from its exact bytes.
    best_in = np.stack([(best_key_in >> 16) & 255, (best_key_in >> 8) & 255,
                        best_key_in & 255], axis=-1).astype(np.float64)
    best_key = np.zeros((h, w), dtype=np.int32)
    best_key[inner] = best_key_in
    # Flat field: every pixel of the (2r+1)^2 window around the pixel —
    # the pixel itself aside — is opaque and wears the winning colour.
    # Only pixels whose whole window fits in the picture can qualify.
    flat = np.zeros((h, w), dtype=bool)
    r = flat_radius
    if h > 2 * r and w > 2 * r:
        win = np.ones((h - 2 * r, w - 2 * r), dtype=bool)
        target = best_key[r:h - r, r:w - r]
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if dy == 0 and dx == 0:
                    continue  # the pixel itself is the one being judged
                ys_ = slice(r + dy, h - r + dy)
                xs_ = slice(r + dx, w - r + dx)
                win &= opaque[ys_, xs_] & (key[ys_, xs_] == target)
        flat[r:h - r, r:w - r] = win
    own = rgb[inner].astype(np.float64)
    dist = np.sqrt((((own - best_in) * _RGB_WEIGHTS) ** 2).sum(axis=-1))
    lone = inside & ~shares & (best_n >= 2)
    hit[inner] = lone & (flat[inner] | (dist < spare_contrast))
    best[inner] = best_in
    return hit, best


def clean_lone_pixels(im: Image.Image, spare_contrast: float = KEEP_CONTRAST,
                      alpha_min: int = 128, passes: int = 2,
                      flat_radius: int = FLAT_FIELD_RADIUS) -> tuple[Image.Image, int]:
    """Repaint lone pixels with the majority colour of their four neighbours —
    and spare the high-contrast ones, unless they interrupt a flat field.
    A pixel is lone when it sits inside the body (all four neighbours
    opaque), no neighbour shares its colour, and at least two neighbours
    agree on one colour. When that colour holds flat for `flat_radius`
    pixels in every direction around the pixel, the pixel is a stray in
    a flat field — a speck on a wall, a white pixel in a red square —
    and takes the field's colour whatever its contrast. In a worked
    spot the contrast decides: when the pixel's weighted-RGB distance
    to the surrounding colour is under `spare_contrast` it reads as a
    stray speck and takes the neighbours' colour; when it stands out,
    it is detail (an eye, a glint) and stays. Returns (picture, how
    many pixels were cleaned)."""
    if spare_contrast < 0:
        raise ValueError("spare_contrast must be 0 or more")
    if flat_radius < 1:
        raise ValueError("flat_radius must be at least 1")
    arr = _rgba(im)
    cleaned = 0
    for _ in range(max(1, passes)):
        hit, best = _lone_repaint_map(arr, alpha_min, spare_contrast, flat_radius)
        changed = int(hit.sum())
        if not changed:
            break
        out = arr.copy()
        out[hit, :3] = best[hit].astype(np.uint8)
        arr = out
        cleaned += changed
    return Image.fromarray(arr, "RGBA"), cleaned


def lone_strays(im: Image.Image, spare_contrast: float = KEEP_CONTRAST,
                alpha_min: int = 128,
                flat_radius: int = FLAT_FIELD_RADIUS) -> list[tuple[int, int]]:
    """Where a picture's lone-pixel strays are: the (x, y) of every pixel
    clean_lone_pixels would repaint — a lone pixel close to its
    surroundings, or one interrupting a flat field. High-contrast detail
    in a worked spot is not a stray and is not listed. This is the
    remainder read the cleaned count cannot give: a cleanup reports how
    many pixels it repainted, never how many strays its own rule still
    finds in the result, so a judge holds an output to this count."""
    if spare_contrast < 0:
        raise ValueError("spare_contrast must be 0 or more")
    if flat_radius < 1:
        raise ValueError("flat_radius must be at least 1")
    arr = _rgba(im)
    hit, _best = _lone_repaint_map(arr, alpha_min, spare_contrast, flat_radius)
    ys, xs = np.nonzero(hit)
    return [(int(x), int(y)) for y, x in zip(ys, xs)]


def derive_outline_colour(im: Image.Image, alpha_min: int = 128) -> tuple[int, int, int]:
    """The outline colour this picture asks for: its dominant saturated hue
    (pixel count weighted by chroma, the heaviest of twelve hue sectors in
    OKLab), made very dark and moderately saturated. A picture with no
    saturated colour gets a cool near-black. The outline therefore belongs to
    the picture's own colour family instead of being a fixed black."""
    arr = _rgba(im)
    px = arr[arr[..., 3] >= alpha_min][:, :3]
    if len(px) == 0:
        raise ValueError("the picture has no visible pixels to derive an outline colour from")
    colours, counts = np.unique(px, axis=0, return_counts=True)
    lab = rgb_to_oklab(colours).astype(np.float64)
    chroma = np.hypot(lab[:, 1], lab[:, 2])
    hue = np.arctan2(lab[:, 2], lab[:, 1])
    usable = (chroma > 0.035) & (lab[:, 0] > 0.25) & (lab[:, 0] < 0.95)
    weight = np.where(usable, counts.astype(np.float64) * chroma, 0.0)
    if weight.sum() <= 0:
        hue_c, chroma_c = math.radians(270.0), 0.04
    else:
        sector = np.floor((hue + math.pi) / (2 * math.pi) * 12).astype(int) % 12
        totals = np.bincount(sector, weights=weight, minlength=12)
        member = (sector == int(totals.argmax())) & (weight > 0)
        wgt = weight[member]
        hue_c = math.atan2(float((np.sin(hue[member]) * wgt).sum()), float((np.cos(hue[member]) * wgt).sum()))
        chroma_c = float((chroma[member] * wgt).sum() / wgt.sum())
    c = float(np.clip(0.55 * chroma_c, 0.035, 0.085))
    rgb = oklab_to_rgb(np.array([[0.22, c * math.cos(hue_c), c * math.sin(hue_c)]]))[0]
    return tuple(int(v) for v in rgb)


def apply_outline(im: Image.Image, colour: tuple[int, int, int] | None = None,
                  alpha_min: int = 128) -> tuple[Image.Image, dict]:
    """Draw the outline in the derived colour: the clear pixels right next to the
    silhouette become the outline (the ring outside the body, so no body colour
    is lost). A picture with no clear pixels next to its body — a full-bleed
    map, say — has its edge pixels repainted instead. Returns
    (picture, {outline: hex, pixels: n})."""
    col = colour if colour is not None else derive_outline_colour(im, alpha_min)
    arr = _rgba(im)
    opaque = arr[..., 3] >= alpha_min
    near = np.zeros(opaque.shape, dtype=bool)
    near[1:, :] |= opaque[:-1, :]
    near[:-1, :] |= opaque[1:, :]
    near[:, 1:] |= opaque[:, :-1]
    near[:, :-1] |= opaque[:, 1:]
    ring = near & ~opaque
    if ring.any():
        hit = ring
    else:
        edge = np.zeros(opaque.shape, dtype=bool)
        edge[1:, :] |= ~opaque[:-1, :]
        edge[:-1, :] |= ~opaque[1:, :]
        edge[:, 1:] |= ~opaque[:, :-1]
        edge[:, :-1] |= ~opaque[:, 1:]
        edge[0, :] = edge[-1, :] = True
        edge[:, 0] = edge[:, -1] = True
        hit = opaque & edge
    arr[hit] = (*col, 255)
    return Image.fromarray(arr, "RGBA"), {"outline": hex_of(col), "pixels": int(hit.sum())}


def shade_steps(im: Image.Image, amount: float = 0.25, alpha_min: int = 128) -> dict:
    """One darker and one lighter step per colour the picture uses, as
    {colour: {darker: ..., lighter: ...}} (hex words). Each step is a colour
    already in the picture: the nearest in-picture colour to this colour
    darkened (or lightened) by `amount`, among colours clearly darker (or
    lighter) and close enough; a colour with no such neighbour steps to
    itself. Maps and tiles use the steps for lighting and hit-flash versions
    of the same art, so a flash never invents colours the palette did not
    plan. Deterministic, and the same on every run."""
    if not 0.0 < amount < 1.0:
        raise ValueError("amount must be between 0 and 1")
    arr = _rgba(im)
    px = arr[arr[..., 3] >= alpha_min][:, :3]
    if len(px) == 0:
        return {}
    colours = np.unique(px, axis=0).astype(np.float64)
    luma = colours @ _LUMA

    def pick(target: np.ndarray, ok: np.ndarray) -> np.ndarray:
        dist = ((colours[None, :, :] - target[:, None, :]) ** 2).sum(-1)
        dist = np.where(ok, dist, np.inf)
        return np.where(dist.min(1) <= 70.0 ** 2, dist.argmin(1), np.arange(len(colours)))

    # The reference step scales toward black to 0.68 and toward white by 0.30;
    # `amount` 0.25 is that step, and other amounts scale it proportionally.
    dark = pick(colours * max(0.0, 1.0 - 1.28 * amount), luma[None, :] < luma[:, None] - 8)
    light = pick(colours + (255.0 - colours) * (1.2 * amount), luma[None, :] > luma[:, None] + 8)
    out: dict[str, dict[str, str]] = {}
    for i, c in enumerate(colours):
        rgb = tuple(int(v) for v in c)
        out[hex_of(rgb)] = {"darker": hex_of(tuple(int(v) for v in colours[dark[i]])),
                            "lighter": hex_of(tuple(int(v) for v in colours[light[i]]))}
    return out


def shade_picture(im: Image.Image, amount: float = 0.25, which: str = "lighter",
                  alpha_min: int = 128) -> Image.Image:
    """The picture repainted colour for colour with one of its shade steps — the
    lighter step is the hit-flash version, the darker step a shadowed version.
    Every colour is replaced by its own step, never by a new colour."""
    if which not in ("darker", "lighter"):
        raise ValueError("which is 'darker' or 'lighter'")
    steps = shade_steps(im, amount, alpha_min)
    if not steps:
        return im.convert("RGBA")
    mapping = {}
    for hexcol, pair in steps.items():
        src = tuple(int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
        dst = pair[which]
        mapping[src] = tuple(int(dst[i:i + 2], 16) for i in (1, 3, 5))
    arr = _rgba(im)
    out = arr.copy()
    for src, dst in mapping.items():
        hit = (arr[..., 0] == src[0]) & (arr[..., 1] == src[1]) & (arr[..., 2] == src[2]) & (arr[..., 3] >= alpha_min)
        out[hit, :3] = dst
    return Image.fromarray(out, "RGBA")
