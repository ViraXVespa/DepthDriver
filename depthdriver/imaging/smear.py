"""Motion smear and ghost afterimages for sprite animation (issue #864, Gap 1).

The Video B production hand-rolled this for the flail head's spin: a
continuous filled arc band over the trailing ~40% of an elliptical path,
drawn as graduated slices (alpha and thickness growing toward the moving
part), plus ghost copies of the part at earlier phases. This module is
that painter, generalised: the part is any sprite, the path any ellipse,
and the band's colour is the sprite's own dominant colour, so a smear
never invents a colour the sprite did not already use — only alpha
graduates, and the ghosts are the sprite's own pixels faded. The band is
drawn tail-first, so where slices overlap the stronger near-head value
stands. Deterministic, and the same on every run.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

from .imgio import hex_of

# The production's proven values: the wake covers the trailing 40% of the
# ellipse (144 degrees) in 36 slices, alpha 30 -> 255 on a 1.6 power curve,
# thickness 9 -> 32 px, and three ghosts at 20-degree phase steps whose
# alpha multipliers halve from 0.32.
TRAIL = 144.0
SLICES = 36
ALPHA_LO, ALPHA_HI, EXPONENT = 30, 255, 1.6
THICK_LO, THICK_HI = 9.0, 32.0
GHOSTS, GHOST_STEP, GHOST_ALPHA, GHOST_FALLOFF = 3, 20.0, 0.32, 0.5
ALPHA_MIN = 128


def _rgba(im: Image.Image) -> np.ndarray:
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0  # clear pixels carry no colour, whatever the file stored
    return arr


def dominant_colour(sprite: Image.Image, alpha_min: int = ALPHA_MIN) -> tuple[int, int, int]:
    """The colour the sprite uses most, counting only clearly opaque pixels —
    the colour a smear of this sprite is made of, unless the caller names one."""
    px = _rgba(sprite)
    px = px[px[..., 3] >= alpha_min][:, :3]
    if len(px) == 0:
        raise ValueError("the sprite has no opaque pixels — there is no colour of its own "
                         "to smear with; pass a colour instead")
    colours, counts = np.unique(px, axis=0, return_counts=True)
    return tuple(int(v) for v in colours[counts.argmax()])


def path_point(center, radii, angle_deg: float) -> tuple[float, float]:
    """The point at `angle_deg` on the ellipse (degrees, PIL's convention:
    0 at 3 o'clock, growing clockwise, as the screen's y axis points down)."""
    t = math.radians(angle_deg)
    return (center[0] + radii[0] * math.cos(t), center[1] + radii[1] * math.sin(t))


def _paste(canvas: Image.Image, im: Image.Image, cx: float, cy: float) -> Image.Image:
    layer = Image.new("RGBA", canvas.size)
    layer.paste(im, (int(round(cx - im.width / 2)), int(round(cy - im.height / 2))))
    return Image.alpha_composite(canvas, layer)


def _sector(draw: ImageDraw.ImageDraw, center, radii, a0: float, a1: float,
            half: float, fill) -> None:
    """One band slice: the filled sector of the elliptical annulus between
    the path widened and narrowed by `half`, from angle a0 to a1. (PIL's
    own thick arc strokes inward from the path, not centred on it, so the
    band is drawn as a polygon: outer arc out, inner arc back.)"""
    outer_r = (radii[0] + half, radii[1] + half)
    inner_r = (max(0.5, radii[0] - half), max(0.5, radii[1] - half))
    n = max(2, int(abs(a1 - a0) / 2) + 1)
    pts = []
    for j in range(n + 1):
        t = math.radians(a0 + (a1 - a0) * j / n)
        pts.append((center[0] + outer_r[0] * math.cos(t), center[1] + outer_r[1] * math.sin(t)))
    for j in range(n, -1, -1):
        t = math.radians(a0 + (a1 - a0) * j / n)
        pts.append((center[0] + inner_r[0] * math.cos(t), center[1] + inner_r[1] * math.sin(t)))
    draw.polygon(pts, fill=fill)


def _faded(sprite: Image.Image, mult: float) -> Image.Image:
    arr = _rgba(sprite).astype(np.float64)
    arr[..., 3] = np.round(arr[..., 3] * mult)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def smear_frame(sprite: Image.Image, center, radii, angle: float, *,
                direction: int = -1, trail: float = TRAIL, slices: int = SLICES,
                alpha_lo: int = ALPHA_LO, alpha_hi: int = ALPHA_HI, exponent: float = EXPONENT,
                thick_lo: float = THICK_LO, thick_hi: float = THICK_HI,
                colour: tuple[int, int, int] | None = None,
                ghosts: int = GHOSTS, ghost_step: float = GHOST_STEP,
                ghost_alpha: float = GHOST_ALPHA, ghost_falloff: float = GHOST_FALLOFF,
                base: Image.Image | None = None, size=None):
    """One frame of `sprite` travelling the ellipse at head angle `angle`,
    trailing its smear band and ghosts. `direction` is the sign the angle
    moves by (+1: angles grow, visually clockwise; -1: they shrink, the
    production's spin); the wake always trails opposite the travel. Returns
    (picture, report): the frame composited over `base` when one is given,
    else on a transparent canvas of `size`, else on a canvas fitted to the
    ellipse with room for the band and the sprite around it. `center` is
    the ellipse centre in canvas coordinates (None: the canvas centre)."""
    if direction not in (-1, 1):
        raise ValueError("direction must be +1 (angles grow) or -1 (angles shrink)")
    if radii[0] <= 0 or radii[1] <= 0:
        raise ValueError(f"radii must be positive (got {radii[0]},{radii[1]})")
    if not 0 < trail <= 360:
        raise ValueError("the trail must be over 0 and at most 360 degrees")
    if slices < 1:
        raise ValueError("the band needs at least 1 slice")
    if not 0 <= alpha_lo <= alpha_hi <= 255:
        raise ValueError("alpha must run from a low to a high value inside 0..255")
    if thick_lo <= 0 or thick_hi < thick_lo:
        raise ValueError("thickness must be positive and grow (or hold) toward the sprite")
    if exponent <= 0:
        raise ValueError("the alpha exponent must be positive")
    if ghosts < 0 or ghost_step <= 0 or not 0 < ghost_alpha <= 1 or not 0 < ghost_falloff <= 1:
        raise ValueError("ghosts need a count of 0 or more, a positive step, and "
                         "alpha and falloff inside (0, 1]")
    sprite = sprite.convert("RGBA")
    if colour is None:
        colour = dominant_colour(sprite)
    if base is not None:
        canvas = base.convert("RGBA")
    elif size is not None:
        canvas = Image.new("RGBA", (int(size[0]), int(size[1])))
    else:
        if center is not None:
            raise ValueError("give a size or a base with a centre, so the frame has a canvas")
        pad = thick_hi + max(sprite.size)
        size = (int(math.ceil(2 * radii[0] + 2 * pad)), int(math.ceil(2 * radii[1] + 2 * pad)))
        canvas = Image.new("RGBA", size)
    if center is None:
        center = (canvas.width / 2.0, canvas.height / 2.0)

    band = Image.new("RGBA", canvas.size)
    draw = ImageDraw.Draw(band)
    step = trail / slices
    overlap = step * 0.375  # the production's +1.5 degrees on a 4-degree step: no gaps
    for i in range(slices):
        tt = i / (slices - 1) if slices > 1 else 1.0
        a_far = angle - direction * (trail - i * step)
        a_near = angle - direction * (trail - (i + 1) * step)
        lo, hi = min(a_far, a_near), max(a_far, a_near)
        if direction < 0:
            lo -= overlap
        else:
            hi += overlap
        alpha = int(round(alpha_lo + (alpha_hi - alpha_lo) * tt ** exponent))
        width = thick_lo + (thick_hi - thick_lo) * tt
        _sector(draw, center, radii, lo, hi, width / 2, (*colour, alpha))
    canvas = Image.alpha_composite(canvas, band)

    ghost_rows = []
    for k in range(1, ghosts + 1):
        ga = angle - direction * (k * ghost_step)
        mult = ghost_alpha * ghost_falloff ** (k - 1)
        gx, gy = path_point(center, radii, ga)
        canvas = _paste(canvas, _faded(sprite, mult), gx, gy)
        ghost_rows.append({"angle": round(ga % 360, 1), "alpha": round(mult, 3)})
    hx, hy = path_point(center, radii, angle)
    canvas = _paste(canvas, sprite, hx, hy)
    report = {"colour": hex_of(colour), "slices": slices, "trail": trail,
              "head": [round(hx, 1), round(hy, 1)], "ghosts": ghost_rows,
              "size": list(canvas.size)}
    return canvas, report
