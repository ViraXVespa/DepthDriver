"""The effects rendering hand's per-kind tools (issue #3213):
the performers for the kinds effects_render's first hand
named but did not render.

Until this module, the hand performed four kinds procedurally
(flash, whiteout, static, glow) and every other declared effect
stood named unperformed in the account — #2897's standing
boundary, carried through #3073's account and Attempt 7's legs,
where the film declares sixteen effects no tool performed. The
performers stand here as their own tools, in two families:

- drawn layers — the effect's own picture, rendered from the
  declaration alone: the vocabulary kinds lightning and rain,
  and the custom rows whose names are drawn forms — scratches,
  light-block, wipe-blocks, face-overlay, end-fade.
- transforms — a working of the picture the effect stands on:
  the custom rows datamosh, thermal, posterise-cycle, smear,
  slice-glitch, warp, in effects_transforms.py beside this.

A custom row is performed by the tool its key names, where
one stands in the tables: the custom kind carries the open set
in the row's words, and the key is the name the scene gives
the effect. A custom key with no tool stands named
unperformed, exactly as before — the open set stays open.
Snow and fog, kinds this film does not declare, stand
unperformed still.

Every render is deterministic: seeded from the declaration
itself (the panel, the key, the kind), the way static's noise
is — the same declaration renders the same layer, byte for
byte. Declared fields parameterize the tools where the
declaration carries them: placement anchors the bolt's column
and the light block, the words name the wipe blocks' colour;
scale and strength stay the laying's business in
effects_render.lay, as they stand for every kind.
"""

from __future__ import annotations

import hashlib
import random

from PIL import Image, ImageDraw


def declaration_rng(panel: str, effect: dict) -> random.Random:
    """The declaration's own randomness: seeded from the panel,
    the key and the kind, as static's noise is — never a clock."""
    seed = hashlib.sha256(
        f"{panel}|{effect['key']}|{effect['kind']}".encode()).digest()
    return random.Random(seed)


def _column(words: str, w: int) -> int:
    """The frame column the placement words anchor at, in the
    standing shares (a fifth in from the named edge, the centre
    between) — the reading effects_render.anchor states."""
    if "left" in words:
        return w // 5
    if "right" in words:
        return 4 * w // 5
    return w // 2


# -- the drawn vocabulary kinds --


def _lightning(effect: dict, size: tuple[int, int],
               panel: str) -> Image.Image:
    """A lightning bolt: a seeded jagged walk down from the top
    of the frame at the placement's column, with seeded
    branches, drawn as halo, mid and core passes."""
    w, h = size
    rng = declaration_rng(panel, effect)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    words = str(effect.get("placement") or "").lower()
    x = _column(words, w) + rng.randint(-w // 16, w // 16)
    points = [(x, -2)]
    y = 0.0
    while y < h * 0.72:
        y += h / rng.randint(9, 15)
        x += rng.randint(-w // 22, w // 22)
        points.append((x, min(int(y), h)))
    paths = [points]
    for i in range(2, len(points) - 2):
        if rng.random() < 0.4:
            bx, by = points[i]
            branch = [(bx, by)]
            for _ in range(3):
                bx += rng.choice((-1, 1)) * rng.randint(w // 30, w // 12)
                by += h / rng.randint(14, 22)
                branch.append((bx, by))
            paths.append(branch)
    halo = max(3, w // 180)
    mid = max(2, w // 360)
    for pts in paths:
        draw.line(pts, fill=(170, 195, 255, 80), width=halo + 2,
                  joint="curve")
        draw.line(pts, fill=(215, 230, 255, 160), width=mid,
                  joint="curve")
        draw.line(pts, fill=(255, 255, 255, 255), width=max(1, mid - 1),
                  joint="curve")
    return layer


def _rain(effect: dict, size: tuple[int, int],
          panel: str) -> Image.Image:
    """Rain: seeded slanted streaks across the whole frame,
    each a short pale line leaning as it falls."""
    w, h = size
    rng = declaration_rng(panel, effect)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for _ in range(max(40, (w * h) // 6500)):
        x = rng.randint(0, w - 1)
        y = rng.randint(0, h - 1)
        fall = rng.randint(max(6, h // 40), max(10, h // 12))
        draw.line([(x, y), (x - fall // 4, y + fall)],
                  fill=(198, 214, 235, rng.randint(80, 165)), width=1)
    return layer


# -- the drawn custom forms --

# A wipe's block colour, by the colour word its declaration
# names; the standing magenta stands when none is named.
WIPE_COLOURS = {"magenta": (238, 44, 168), "pink": (246, 120, 190),
                "red": (230, 50, 60), "blue": (70, 110, 240),
                "white": (245, 245, 245), "black": (12, 12, 12)}
WIPE_DEFAULT = (238, 44, 168)


def _scratches(effect: dict, size: tuple[int, int],
               panel: str) -> Image.Image:
    """Scratches: seeded hairline verticals wandering a pixel
    either way down the frame, light and dark, with dust."""
    w, h = size
    rng = declaration_rng(panel, effect)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for _ in range(rng.randint(5, 9)):
        cx = rng.randint(0, w - 1)
        colour = (255, 255, 255, 64) if rng.random() < 0.5 \
            else (0, 0, 0, 64)
        pts = []
        for y in range(0, h, max(8, h // 24)):
            pts.append((cx, y))
            cx += rng.randint(-1, 1)
        pts.append((cx, h))
        draw.line(pts, fill=colour, width=1)
    for _ in range((w * h) // 45000):
        draw.point((rng.randint(0, w - 1), rng.randint(0, h - 1)),
                   fill=(255, 255, 255, 80))
    return layer


def _light_block(effect: dict, size: tuple[int, int],
                 panel: str) -> Image.Image:
    """A light block: a soft-edged vertical band of warm light
    at the placement's column — the wipe's standing frame of
    it; its travel is its timing's, carried in the account."""
    w, h = size
    words = str(effect.get("placement") or "").lower()
    cx = _column(words, w)
    band_w = max(8, int(w * 0.26))
    profile = Image.new("L", (band_w, 1), 0)
    px = profile.load()
    for x in range(band_w):
        t = x / max(1, band_w - 1)
        px[x, 0] = int(235 * (min(1.0, min(t, 1 - t) * 4) ** 1.5))
    band = Image.new("RGBA", (band_w, h), (255, 246, 230, 255))
    band.putalpha(profile.resize((band_w, h)))
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    layer.alpha_composite(
        band, (min(max(cx - band_w // 2, 0), max(w - band_w, 0)), 0))
    return layer


def _wipe_blocks(effect: dict, size: tuple[int, int],
                 panel: str) -> Image.Image:
    """Wipe blocks: seeded rows of rectangles in the colour
    the words name — the wipe's standing frame of blocks; its
    travel is the timing's."""
    w, h = size
    rng = declaration_rng(panel, effect)
    words = str(effect.get("words") or "").lower()
    colour = WIPE_DEFAULT
    for name, rgb in WIPE_COLOURS.items():
        if name in words:
            colour = rgb
            break
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    rows = 6
    for r in range(rows):
        y0 = int(r * h / rows)
        y1 = int((r + 1) * h / rows)
        x = -rng.randint(0, w // 6)
        while x < w:
            bw = rng.randint(w // 7, w // 3)
            if rng.random() < 0.82:
                draw.rectangle([x, y0 + 1, x + bw - 2, y1 - 2],
                               fill=colour + (255,))
            x += bw + rng.randint(0, w // 24)
    return layer


def _face_overlay(effect: dict, size: tuple[int, int],
                  panel: str) -> Image.Image:
    """A face overlay: a giant pale grinning face drawn whole
    — the oval, two eyes, a grin arc — full-frame, its pallor
    in its alpha."""
    w, h = size
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    d = int(min(w, h) * 0.94)
    x0, y0 = (w - d) // 2, (h - d) // 2
    draw.ellipse([x0, y0, x0 + d, y0 + d], fill=(238, 232, 222, 168))
    ink = (40, 36, 34, 200)
    eye_y = y0 + int(d * 0.38)
    ew = max(3, int(d * 0.055))
    for s in (-1, 1):
        cx = w // 2 + s * int(d * 0.19)
        draw.ellipse([cx - ew, eye_y - ew, cx + ew, eye_y + ew],
                     fill=ink)
    draw.arc([w // 2 - int(d * 0.26), y0 + int(d * 0.42),
              w // 2 + int(d * 0.26), y0 + int(d * 0.86)],
             start=15, end=165, fill=ink, width=max(3, d // 60))
    return layer


def _end_fade(effect: dict, size: tuple[int, int],
              panel: str) -> Image.Image:
    """An end fade: the fade's end state as a layer — pure
    black whole, the whiteout's mirror; its travel is its
    timing's."""
    return Image.new("RGBA", size, (0, 0, 0, 255))


# -- the dispatch --

_DRAWN_CUSTOM = {"scratches": _scratches, "light-block": _light_block,
                 "wipe-blocks": _wipe_blocks,
                 "face-overlay": _face_overlay, "end-fade": _end_fade}


def drawn_layer(effect: dict, size: tuple[int, int],
                panel: str) -> Image.Image | None:
    """One effect's own picture, drawn from its declaration:
    lightning, rain, and the custom rows whose keys name a
    drawn form above. None where no drawn tool stands."""
    kind = effect["kind"]
    if kind == "lightning":
        return _lightning(effect, size, panel)
    if kind == "rain":
        return _rain(effect, size, panel)
    if kind == "custom":
        tool = _DRAWN_CUSTOM.get(str(effect.get("key") or ""))
        if tool is not None:
            return tool(effect, size, panel)
    return None
