"""The effects rendering hand's transform tools (issue
#3213): the per-kind performers whose render is a working of
the picture the effect stands on, split from effects_kinds.py
under the file cap.

A transform's layer is the worked picture whole; laid at the
declared strength under the declared blend, the strength
cross-fades the working against what stands under it, as any
layer's does. The custom rows performed here are the ones
whose names are workings — datamosh, thermal, posterise-cycle,
smear, slice-glitch, warp — each its own tool, parameterized
by the declaration's own fields and words, deterministic:
seeded from the declaration itself through effects_kinds'
declaration_rng, the way static's noise is seeded. A custom
key with no tool in the table stands named unperformed in the
account — the open set stays open.
"""

from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageOps

from depthdriver.style.effects_kinds import declaration_rng as _rng





def _datamosh(effect: dict, size: tuple[int, int], panel: str,
              base: Image.Image) -> Image.Image:
    """Datamosh: the picture in blocks, a seeded share of them
    displaced — copied from a neighbouring stand of the picture
    — and a further share smeared, one strip of the block
    stretched across it."""
    w, h = size
    rng = _rng(panel, effect)
    img = base.convert("RGB")
    out = img.copy()
    block = max(8, w // 26)
    for by in range(0, h, block):
        for bx in range(0, w, block):
            bw = min(block, w - bx)
            bh = min(block, h - by)
            roll = rng.random()
            if roll < 0.42:
                sx = min(max(bx + rng.choice((-2, -1, 1, 2)) * block, 0),
                         w - bw)
                sy = min(max(by + rng.choice((-1, 0, 1)) * block, 0),
                         h - bh)
                out.paste(img.crop((sx, sy, sx + bw, sy + bh)), (bx, by))
            elif roll < 0.55:
                strip = img.crop((bx, by, bx + bw,
                                  by + max(2, bh // 4)))
                out.paste(strip.resize((bw, bh)), (bx, by))
    return out.convert("RGBA")


def _thermal(effect: dict, size: tuple[int, int], panel: str,
             base: Image.Image) -> Image.Image:
    """Thermal, in its row's own words: a greyscale posterised
    smear, a halftone dot band at the lower left (dots standing
    where the picture stands dark), a checker band along the
    bottom."""
    w, h = size
    grey = ImageOps.grayscale(base.convert("RGB"))
    img = grey.point(lambda v: (v // 52) * 52 + 26).convert("RGB")
    stretched = img.resize((max(1, w // 24), h), Image.BILINEAR) \
        .resize((w, h), Image.BILINEAR)
    img = Image.blend(img, stretched, 0.35)
    draw = ImageDraw.Draw(img)
    step = max(6, w // 90)
    for yy in range(h - h // 4, h, step):
        for xx in range(0, w // 3, step):
            lum = grey.getpixel((min(xx + step // 2, w - 1),
                                 min(yy + step // 2, h - 1)))
            r = (255 - lum) / 255 * (step / 2 - 1)
            if r > 0.6:
                draw.ellipse([xx + step / 2 - r, yy + step / 2 - r,
                              xx + step / 2 + r, yy + step / 2 + r],
                             fill=(20, 20, 20))
    sq = max(8, h // 18)
    for i, xx in enumerate(range(0, w, sq)):
        draw.rectangle([xx, h - sq, xx + sq - 1, h - 1],
                       fill=(15, 15, 15) if i % 2 == 0
                       else (235, 235, 235))
    return img.convert("RGBA")


def _posterise_cycle(effect: dict, size: tuple[int, int],
                     panel: str,
                     base: Image.Image) -> Image.Image:
    """The posterise cycle's standing frame: the picture
    posterised in colour with its edges RGB-split — the split
    stands throughout the cycle, in the row's words; the
    cycle's states are its timing's."""
    img = base.convert("RGB").point(lambda v: (v // 85) * 85 + 42)
    shift = max(1, size[0] // 320)
    r, g, b = img.split()
    return Image.merge("RGB", (ImageChops.offset(r, shift, 0), g,
                               ImageChops.offset(b, -shift, 0))) \
        .convert("RGBA")


def _wavy(effect: dict, size: tuple[int, int], panel: str,
          img: Image.Image, amp_share: float,
          freq: float) -> Image.Image:
    """A picture displaced by a seeded sine down its rows —
    the liquid working smear and warp share, at their own
    amplitudes."""
    w, h = size
    rng = _rng(panel, effect)
    phase = rng.uniform(0, 2 * math.pi)
    amp = max(2, int(w * amp_share))
    out = Image.new("RGB", size)
    for y in range(h):
        dx = int(math.sin(y * freq + phase) * amp)
        out.paste(ImageChops.offset(img.crop((0, y, w, y + 1)), dx, 0),
                  (0, y))
    return out


def _smear(effect: dict, size: tuple[int, int], panel: str,
           base: Image.Image) -> Image.Image:
    """A smear: the picture dragged sideways into a stretched
    copy of itself, then waved — a full wavy datamosh smear."""
    w, h = size
    img = base.convert("RGB")
    stretched = img.resize((max(1, w // 40), h), Image.BILINEAR) \
        .resize((w, h), Image.BILINEAR)
    img = Image.blend(img, stretched, 0.45)
    return _wavy(effect, size, panel, img, 0.017, 0.045).convert("RGBA")


def _slice_glitch(effect: dict, size: tuple[int, int], panel: str,
                  base: Image.Image) -> Image.Image:
    """A slice glitch: the picture in black and white, cut into
    horizontal slices, a seeded share of them slid sideways
    against their neighbours."""
    w, h = size
    rng = _rng(panel, effect)
    grey = ImageOps.grayscale(base.convert("RGB")).convert("RGB")
    out = Image.new("RGB", size)
    slices = 16
    for i in range(slices):
        y0 = int(i * h / slices)
        y1 = int((i + 1) * h / slices) if i < slices - 1 else h
        strip = grey.crop((0, y0, w, y1))
        dx = rng.randint(-w // 14, w // 14) if rng.random() < 0.75 else 0
        out.paste(ImageChops.offset(strip, dx, 0), (0, y0))
    return out.convert("RGBA")


def _warp(effect: dict, size: tuple[int, int], panel: str,
          base: Image.Image) -> Image.Image:
    """A warp: a liquid-refraction working — the picture
    displaced by a slow sine down both axes (the second through
    a transpose), under a cyan-teal cast, in its row's words."""
    w, h = size
    img = _wavy(effect, size, panel, base.convert("RGB"), 0.011, 0.021)
    img = img.transpose(Image.TRANSPOSE)
    img = _wavy(effect, img.size, panel, img, 0.011, 0.017)
    img = img.transpose(Image.TRANSPOSE)
    tint = Image.new("RGB", size, (24, 130, 138))
    return Image.blend(img, tint, 0.16).convert("RGBA")

_TRANSFORM_CUSTOM = {"datamosh": _datamosh, "thermal": _thermal,
                     "posterise-cycle": _posterise_cycle,
                     "smear": _smear, "slice-glitch": _slice_glitch,
                     "warp": _warp}


def transform_layer(effect: dict, size: tuple[int, int], panel: str,
                    base: Image.Image) -> Image.Image | None:
    """One effect's working of the picture it stands on, for
    the custom rows whose keys name a transform in the table
    below; None where no transform tool stands for the
    declaration."""
    if effect["kind"] == "custom":
        tool = _TRANSFORM_CUSTOM.get(str(effect.get("key") or ""))
        if tool is not None:
            return tool(effect, size, panel, base)
    return None
