"""Growth moments for sprite animation (issue #864, Gap 3).

The Video B production hand-rolled this for its stage-ups: instead of
cut-swapping to the next stage sprite, the new structure visibly grew
over ~0.4 s under a glow — the workpiece swelling out of the ingot,
the haft revealed by a front sweeping left from the ball seam, the cap
popping in at the haft's end. This module is that painter, generalised:
the structure is any sprite, the seam is the point of it that stays
registered while it grows, in the production's two growth shapes —
`scale` (the structure swells in uniformly from the seam) and `reveal`
(a front sweeps out from the seam and uncovers the structure as it
passes). The glow rides the growth front — the structure's tip in
scale mode, the front itself in reveal mode — in the structure's own
dominant colour, peaking mid-growth and settling as the growth
completes, so a growth never invents a colour the structure did not
already use.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

from .imgio import hex_of
from .smear import dominant_colour

# The production's proven values: growth ran 0.4 s (12 frames at 30 fps)
# on a smoothstep curve; the swell started at scale 0.18; the glow's
# alpha multiplier ran 0.35 at the ends to 0.8
# mid-growth (0.35 + 0.45 * sin(pi * g)); the glow disc is a Gaussian
# falloff whose centre alpha is 200.
FROM_SCALE = 0.18
GLOW_PEAK, GLOW_FLOOR, GLOW_ALPHA = 0.8, 0.35, 200
MODES = ("scale", "reveal")
DIRECTIONS = ("left", "right", "up", "down")
EASINGS = ("linear", "smooth", "in", "out")


def _rgba(im: Image.Image) -> np.ndarray:
    arr = np.array(im.convert("RGBA"))
    arr[arr[..., 3] == 0] = 0  # clear pixels carry no colour
    return arr


def ease(name: str, t: float) -> float:
    """Progress `t` through a named curve (`smooth` = smoothstep)."""
    if name == "linear":
        return t
    if name == "smooth":
        return t * t * (3 - 2 * t)
    if name == "in":
        return t ** 3
    if name == "out":
        return 1 - (1 - t) ** 3
    raise ValueError(f"easing must be one of {', '.join(EASINGS)} (got {name!r})")


def _opaque_box(sprite: Image.Image) -> tuple[int, int, int, int]:
    """The box of the sprite's opaque pixels (right/bottom exclusive)."""
    ys, xs = _rgba(sprite)[..., 3].nonzero()
    if len(ys) == 0:
        raise ValueError("the structure has no opaque pixels — there is nothing to grow")
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _default_seam(mode: str, direction: str,
                  box: tuple[int, int, int, int]) -> tuple[float, float]:
    """Where the growth anchors when the caller names no seam: scale
    grows from the base centre of the structure; reveal grows from the
    join edge — the side opposite the way it extends."""
    left, top, right, bottom = box
    mid_x, mid_y = (left + right) / 2, (top + bottom) / 2
    if mode == "scale":
        return (mid_x, float(bottom))
    return {"left": (float(right), mid_y), "right": (float(left), mid_y),
            "up": (mid_x, float(bottom)), "down": (mid_x, float(top))}[direction]


def _tip(sprite: Image.Image, seam: tuple[float, float]) -> tuple[float, float]:
    """The opaque point farthest from the seam — the growth's tip."""
    ys, xs = _rgba(sprite)[..., 3].nonzero()
    i = int(((xs - seam[0]) ** 2 + (ys - seam[1]) ** 2).argmax())
    return float(xs[i]), float(ys[i])


def glow_disc(size: int, colour: tuple[int, int, int], peak: int = GLOW_ALPHA) -> Image.Image:
    """A soft round glow of one flat colour (a Gaussian falloff)."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float64)
    g = np.exp(-(((x - size / 2) / (size * 0.32)) ** 2 + ((y - size / 2) / (size * 0.32)) ** 2))
    arr = np.zeros((size, size, 4), dtype=np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2] = colour
    arr[..., 3] = (g * peak).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def _paste_at(canvas: Image.Image, im: Image.Image, x: float, y: float) -> Image.Image:
    layer = Image.new("RGBA", canvas.size)
    layer.paste(im, (int(round(x)), int(round(y))))
    return Image.alpha_composite(canvas, layer)


def grow_frame(base: Image.Image, structure: Image.Image, at=(0.0, 0.0), seam=None,
               t: float = 1.0, *, mode: str = "scale", from_scale: float = FROM_SCALE,
               direction: str = "left", easing: str = "smooth",
               glow_peak: float = GLOW_PEAK, glow_floor: float = GLOW_FLOOR,
               glow_size: int | None = None, glow_colour: tuple[int, int, int] | None = None,
               glow_at=None):
    """One frame of `structure` growing over `base`. The structure's
    full-size top-left lands at `at` on the base; `seam` is the point
    of the structure (in structure pixels) that stays registered at the
    same canvas point at every stage. `t` is the growth's progress, 0
    to 1, mapped through the named easing. Scale mode swells the
    structure from `from_scale` to its true size about the seam; reveal
    mode sweeps a front from the seam toward `direction`, uncovering
    the structure as it passes — the part behind the seam stands from
    the first frame. The glow rides the
    growth front in the structure's own dominant colour (unless one is
    named), from `glow_floor` up to `glow_peak` mid-growth and back as
    growth completes; both 0 means no glow. Returns (picture, report)."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)} (got {mode!r})")
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(DIRECTIONS)} (got {direction!r})")
    if easing not in EASINGS:
        raise ValueError(f"easing must be one of {', '.join(EASINGS)} (got {easing!r})")
    if not 0.0 <= t <= 1.0:
        raise ValueError(f"progress t must be inside 0..1 (got {t})")
    if not 0.0 <= from_scale < 1.0:
        raise ValueError("the starting scale must be at least 0 and under 1 "
                         "(at 1 there is nothing to grow)")
    if not 0.0 <= glow_floor <= glow_peak <= 1.0:
        raise ValueError("glow strength must run from a floor to a peak inside 0..1")
    if glow_size is not None and glow_size < 1:
        raise ValueError("the glow size must be at least 1 pixel")
    structure = structure.convert("RGBA")
    box = _opaque_box(structure)
    if seam is None:
        seam = _default_seam(mode, direction, box)
    for point, name in ((seam, "seam"), (glow_at, "glow point")):
        if point is not None and not (0 <= point[0] <= structure.width
                                      and 0 <= point[1] <= structure.height):
            raise ValueError(f"the {name} {point} is outside the structure "
                             f"({structure.width}x{structure.height})")
    canvas = base.convert("RGBA")
    g = ease(easing, t)
    seam_canvas = (at[0] + seam[0], at[1] + seam[1])
    scale = front = None

    if mode == "scale":
        scale = from_scale + (1.0 - from_scale) * g
        if scale > 0.001:
            size = (max(1, int(round(structure.width * scale))),
                    max(1, int(round(structure.height * scale))))
            grown = structure.resize(size, Image.Resampling.NEAREST)
            canvas = _paste_at(canvas, grown, seam_canvas[0] - seam[0] * scale,
                               seam_canvas[1] - seam[1] * scale)
        tip = glow_at if glow_at is not None else _tip(structure, seam)
        glow_centre = (seam_canvas[0] + (tip[0] - seam[0]) * scale,
                       seam_canvas[1] + (tip[1] - seam[1]) * scale)
    else:
        left, top, right, bottom = box
        arr = _rgba(structure)
        ys, xs = np.mgrid[0:structure.height, 0:structure.width]
        # The front starts at the seam and sweeps to the far edge in the
        # growth direction; what it has passed stands.
        if direction in ("left", "up"):
            seam_c, edge = (seam[0], left) if direction == "left" else (seam[1], top)
            front = seam_c - g * (seam_c - edge)
            keep = (xs >= front) if direction == "left" else (ys >= front)
        else:
            seam_c, edge = (seam[0], right) if direction == "right" else (seam[1], bottom)
            front = seam_c + g * (edge - seam_c)
            keep = (xs < front) if direction == "right" else (ys < front)
        glow_centre = (at[0] + front, seam_canvas[1]) if direction in ("left", "right") \
            else (seam_canvas[0], at[1] + front)
        arr[..., 3] = np.where(keep, arr[..., 3], 0)
        canvas = _paste_at(canvas, Image.fromarray(arr, "RGBA"), at[0], at[1])

    glow_report = None
    strength = glow_floor + (glow_peak - glow_floor) * math.sin(math.pi * g)
    if glow_peak > 0 and strength > 0:
        colour = glow_colour if glow_colour is not None else dominant_colour(structure)
        size = int(glow_size) if glow_size is not None else max(
            4, int(round(0.75 * max(structure.size))))
        faded = np.array(glow_disc(size, colour)).astype(np.float64)
        faded[..., 3] = np.round(faded[..., 3] * strength)
        disc = Image.fromarray(faded.astype(np.uint8), "RGBA")
        canvas = _paste_at(canvas, disc, glow_centre[0] - size / 2, glow_centre[1] - size / 2)
        glow_report = {"colour": hex_of(colour), "strength": round(strength, 3),
                       "at": [round(glow_centre[0], 1), round(glow_centre[1], 1)],
                       "size": size}
    report = {"mode": mode, "t": t, "eased": round(g, 4),
              "scale": round(scale, 4) if scale is not None else None,
              "front": round(front, 1) if front is not None else None,
              "direction": direction if mode == "reveal" else None,
              "seam": [float(seam[0]), float(seam[1])],
              "at": [float(at[0]), float(at[1])],
              "glow": glow_report, "size": list(canvas.size)}
    return canvas, report
