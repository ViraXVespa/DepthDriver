"""The effects leg's rendering hand (issue #2897): the pure
picture work of style/effects.py, split out under the file cap.

Given a frame size and one effect as panel_effects reads it,
procedural_layer returns the effect's own picture for the kinds
the hand performs — a flash and a whiteout as solid white, static
as seeded noise, a glow as a tinted radial disc — and, since
issue #3213, the per-kind tools beside it (style/effects_kinds.py
draws lightning, rain and the named drawn custom forms;
style/effects_transforms.py works the picture for the named
transform custom forms, and takes the picture as its input) —
or None for a kind no tool performs. fit_layer makes a frame-sized layer of
a source picture (standing art, a keyed plate): a picture that
covers the frame is cover-fit and cropped at the declaration's
anchor; a smaller piece is placed at the anchor at its declared
scale, refit once against the frame when it overflows. lay
blends a layer over a picture under the declared blend at the
declared strength. All of it is pure: the same declarations over
the same picture render the same picture, byte for byte — the
static's noise is seeded from the declaration itself (the panel,
the key, the kind), never from a clock, and no system resource
is consulted.

The direction is prose, read by the standing tables stated here
once: placement words give an anchor on two axes (the typesetter's
own reading — top / low / centred vertically, left / right /
centred across, full-frame covering), and a glow's colour words
name its tint from the table below, warm white standing when no
colour is named.
"""

from __future__ import annotations

import hashlib
import random

from PIL import Image, ImageChops

# A glow's tint, by the colour word its declaration names.
GLOW_COLOURS = {"yellow": (255, 214, 64), "blue": (120, 170, 255),
                "orange": (255, 150, 60), "red": (255, 80, 60),
                "green": (120, 255, 150), "white": (255, 255, 255)}
GLOW_DEFAULT = (255, 240, 214)  # warm white
GLOW_TILE = 256  # the radial disc is built small and resized up


def anchor(words: str) -> tuple[str, str, bool]:
    """Placement words read as an anchor on two axes, the
    typesetter's reading: (vertical, horizontal, full-frame)."""
    v = h = "centre"
    if "top" in words or "upper" in words:
        v = "top"
    if "low" in words or "bottom" in words or "lower" in words:
        v = "low"
    if "left" in words:
        h = "left"
    if "right" in words:
        h = "right"
    return v, h, ("full-frame" in words or "full frame" in words)


def _anchor_point(words: str, size: tuple[int, int]) -> tuple[int, int]:
    """The frame point the placement words anchor at: the axis
    shares the standing tables name (a fifth in from the named
    edge, the centre between)."""
    v, h, _full = anchor(words)
    w, hh = size
    x = {"left": w // 5, "centre": w // 2, "right": 4 * w // 5}[h]
    y = {"top": hh // 5, "centre": hh // 2, "low": 4 * hh // 5}[v]
    return x, y


def glow_colour(words: str) -> tuple[int, int, int]:
    for name, rgb in GLOW_COLOURS.items():
        if name in words:
            return rgb
    return GLOW_DEFAULT


def procedural_layer(effect: dict, size: tuple[int, int],
                     panel: str,
                     base: Image.Image | None = None
                     ) -> Image.Image | None:
    """One effect's own picture, rendered procedurally at the
    frame's size, or None where no tool performs a render of
    the effect's kind — the declaration then names standing art
    or a plate as its source, or stands named unperformed. The
    kinds this hand renders inline stand first; the per-kind
    tools beside it (issue #3213) take the rest — the drawn
    forms from the declaration alone, the transform forms from
    `base`, the picture the effect stands on, without which a
    transform renders nothing. The layer's alpha stands full;
    the declared strength is lay's to apply, so the same layer
    serves every strength."""
    kind = effect["kind"]
    w, h = size
    if kind in ("flash", "whiteout"):
        return Image.new("RGBA", size, (255, 255, 255, 255))
    if kind == "static":
        seed = hashlib.sha256(
            f"{panel}|{effect['key']}|{kind}".encode()).digest()
        noise = random.Random(seed).randbytes(w * h)
        layer = Image.frombytes("L", size, noise).convert("RGBA")
        return layer
    if kind == "glow":
        tint = glow_colour(str(effect.get("words") or "").lower())
        tile = Image.new("L", (GLOW_TILE, GLOW_TILE), 0)
        px = tile.load()
        centre = (GLOW_TILE - 1) / 2
        for y in range(GLOW_TILE):
            for x in range(GLOW_TILE):
                d = ((x - centre) ** 2 + (y - centre) ** 2) ** 0.5 / centre
                px[x, y] = max(0, int(255 * (1 - d) ** 2)) if d < 1 else 0
        scale = effect.get("scale")
        disc = max(2, int(h * (scale if isinstance(scale, (int, float))
                               and scale > 0 else 1.0)))
        glow = Image.new("RGBA", (disc, disc), tint + (0,))
        glow.putalpha(tile.resize((disc, disc), Image.BICUBIC))
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        cx, cy = _anchor_point(str(effect.get("placement") or "").lower(),
                               size)
        layer.paste(glow, (cx - disc // 2, cy - disc // 2), glow)
        return layer
    from depthdriver.style import effects_kinds
    layer = effects_kinds.drawn_layer(effect, size, panel)
    if layer is not None:
        return layer
    if base is not None:
        from depthdriver.style import effects_transforms
        return effects_transforms.transform_layer(effect, size, panel,
                                                  base)
    return None


def fit_layer(image: Image.Image, size: tuple[int, int],
              effect: dict) -> Image.Image:
    """A frame-sized layer made of a source picture: one that
    covers the frame at its standing size is cover-fit (scaled to
    cover, cropped at the declaration's anchor); a smaller piece
    stands at the anchor at its declared scale, refit once
    against the frame when it overflows, and clamped inside it."""
    w, h = size
    img = image.convert("RGBA")
    words = str(effect.get("placement") or "").lower()
    v, hh, full = anchor(words)
    if full or (img.width >= w and img.height >= h):
        cover = max(w / img.width, h / img.height)
        img = img.resize((max(w, int(img.width * cover + 0.5)),
                          max(h, int(img.height * cover + 0.5))),
                         Image.LANCZOS)
        x = {"left": 0, "centre": (img.width - w) // 2,
             "right": img.width - w}[hh]
        y = {"top": 0, "centre": (img.height - h) // 2,
             "low": img.height - h}[v]
        return img.crop((x, y, x + w, y + h))
    scale = effect.get("scale")
    if isinstance(scale, (int, float)) and scale > 0 and scale != 1:
        img = img.resize((max(1, int(img.width * scale + 0.5)),
                          max(1, int(img.height * scale + 0.5))),
                         Image.LANCZOS)
    if img.width > w or img.height > h:
        refit = min(w / img.width, h / img.height)
        img = img.resize((max(1, int(img.width * refit + 0.5)),
                          max(1, int(img.height * refit + 0.5))),
                         Image.LANCZOS)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    cx, cy = _anchor_point(words, size)
    x = min(max(cx - img.width // 2, 0), max(w - img.width, 0))
    y = min(max(cy - img.height // 2, 0), max(h - img.height, 0))
    layer.paste(img, (x, y), img)
    return layer


def lay(base: Image.Image, layer: Image.Image, blend: str,
        strength: float) -> Image.Image:
    """A picture with one effect's layer laid over it under the
    declared blend at the declared strength: the layer's alpha is
    scaled by the strength, then the blend is applied — normal
    composites by alpha; screen, add, multiply and overlay take
    the channel operation between the two pictures, standing
    where the layer's scaled alpha stands."""
    under = base.convert("RGB")
    work = layer.convert("RGBA")
    if strength < 1:
        alpha = work.getchannel("A").point(lambda a: int(a * strength))
        work.putalpha(alpha)
    if blend == "normal":
        return Image.alpha_composite(under.convert("RGBA"), work) \
            .convert("RGB")
    ops = {"screen": ImageChops.screen, "add": ImageChops.add,
           "multiply": ImageChops.multiply, "overlay": ImageChops.overlay}
    mixed = ops[blend](under, work.convert("RGB"))
    return Image.composite(mixed, under, work.getchannel("A"))
