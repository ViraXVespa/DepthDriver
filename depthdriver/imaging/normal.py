"""Sprite normal maps from a picture itself: no model, no workflow.

The height a normal map is built from has two parts, following the reference
approach recorded in the spec (reimplemented from scratch): a rounded
"pillow" from the silhouette plus relief from the picture's own shading
(its brightness). The normals come from the height's slope: flat height
gives the flat normal (128, 128, 255). Green follows the OpenGL convention
(up in the picture is up in the map), the one Godot's 2D lights expect.

The pillow's disposition (issue #1234): the dome is deliberate — `pillow`
is a named weight, and a shape narrower than the bevel still domes whole —
but its rise is a bevel of bounded depth, not a slope that runs undiminished
across a silhouette of any size. The height climbs from the edge over
`PILLOW_BEVEL` pixels with a rounded shoulder and tops out flat, so a broad
flat region of the picture derives a flat plateau in the height and the
flat normal in the map; only the edge ring bevels. (Before #1234 the height
grew linearly with distance from the edge, normalised by the figure's own
largest radius: no flat region of any size stayed flat, and the same art at
a different scale derived different slopes. `bevel=None` still asks for
that unbounded rise.) The smoke judges census the flat interiors of the
source against the derived maps, so a flat region that mottles is named by
the numbers instead of passing on the map's overall form.

The result is pixel-exact at the picture's own size — a whole sheet gets
normals in the same layout — and the picture's alpha is kept as it was.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

FLAT = (128, 128, 255)

# How many pixels in from the silhouette's edge the pillow's rise runs
# before it tops out flat. Shapes narrower than twice this still dome
# whole; broader shapes plateau in their deep interior.
PILLOW_BEVEL = 8.0


def _distance_inside(solid: np.ndarray) -> np.ndarray:
    """Chamfer distance from each solid pixel to the nearest clear pixel (0 outside).

    Two passes (forward, then backward) with steps of 1 and sqrt(2): close
    enough to a true distance for a pillow, and exact along the axes."""
    big = float(solid.size + 1)
    dist = np.where(solid, big, 0.0)
    diag = float(np.sqrt(2.0))
    h, w = dist.shape
    for y in range(h):
        for x in range(w):
            if dist[y, x] == 0.0:
                continue
            best = dist[y, x]
            if x > 0:
                best = min(best, dist[y, x - 1] + 1.0)
            if y > 0:
                best = min(best, dist[y - 1, x] + 1.0)
                if x > 0:
                    best = min(best, dist[y - 1, x - 1] + diag)
                if x + 1 < w:
                    best = min(best, dist[y - 1, x + 1] + diag)
            dist[y, x] = best
    for y in range(h - 1, -1, -1):
        for x in range(w - 1, -1, -1):
            if dist[y, x] == 0.0:
                continue
            best = dist[y, x]
            if x + 1 < w:
                best = min(best, dist[y, x + 1] + 1.0)
            if y + 1 < h:
                best = min(best, dist[y + 1, x] + 1.0)
                if x + 1 < w:
                    best = min(best, dist[y + 1, x + 1] + diag)
                if x > 0:
                    best = min(best, dist[y + 1, x - 1] + diag)
            dist[y, x] = best
    return dist


def _pillow_rise(dist: np.ndarray, top: float, bevel: float | None) -> np.ndarray:
    """The pillow's height from the distance field, 0 at the edge to 1 at the top.

    With a bevel, the rise runs over `bevel` pixels from the edge with a
    rounded shoulder (an ease-out curve) and tops out flat past it; the
    whole rise is scaled so the deepest point of the silhouette still
    reaches 1, so a shape narrower than the bevel domes exactly as the
    unbounded rise does, only eased. With `bevel=None` the rise is the
    unbounded one: linear in distance, normalised by the deepest point."""
    if bevel is None:
        return dist / top
    reach = 1.0 - (1.0 - np.minimum(top, bevel) / bevel) ** 2
    rise = 1.0 - (1.0 - np.minimum(dist, bevel) / bevel) ** 2
    return rise / reach


def height_field(im: Image.Image, pillow: float = 1.0, relief: float = 1.0,
                 alpha_min: int = 16, bevel: float | None = PILLOW_BEVEL) -> np.ndarray:
    """The height map behind `normal_map`, as floats from 0 to 1 (0 where clear).

    `pillow` weighs the silhouette's pillow, `relief` weighs the brightness
    of the art itself; either can be 0 to use the other alone. `bevel` is
    how many pixels in from the edge the pillow's rise runs before it tops
    out flat (the module docstring states the disposition); None keeps the
    rise running across the whole silhouette."""
    if pillow < 0 or relief < 0:
        raise ValueError("pillow and relief weights cannot be under 0")
    if bevel is not None and bevel <= 0:
        raise ValueError("bevel must be over 0, or None for the unbounded rise")
    arr = np.asarray(im.convert("RGBA")).astype(np.float64)
    solid = arr[..., 3] >= alpha_min
    if not solid.any() or (pillow == 0 and relief == 0):
        return np.zeros(solid.shape, dtype=np.float64)
    height = np.zeros(solid.shape, dtype=np.float64)
    total = pillow + relief
    if pillow:
        dist = _distance_inside(solid)
        top = dist.max()
        if top > 0:
            height += (pillow / total) * _pillow_rise(dist, float(top), bevel)
    if relief:
        bright = (0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]) / 255.0
        height += (relief / total) * np.where(solid, bright, 0.0)
    return height


def normal_map(im: Image.Image, strength: float = 2.0, pillow: float = 1.0,
               relief: float = 1.0, alpha_min: int = 16,
               bevel: float | None = PILLOW_BEVEL) -> Image.Image:
    """The normal map of a picture, the same size, with the picture's alpha.

    `strength` scales how steep the slopes read (0 makes a flat map). Clear
    pixels get the flat normal and keep their (clear) alpha, so a sheet's
    layout and edges survive untouched. `bevel` is the pillow's rise depth,
    as in `height_field`."""
    if strength < 0:
        raise ValueError("strength cannot be under 0")
    rgba = im.convert("RGBA")
    height = height_field(rgba, pillow, relief, alpha_min, bevel)
    # Slope per pixel; the clear area's height is 0, so the silhouette's edge
    # slopes down like the side of the pillow it is.
    if min(height.shape) < 2:  # a 1-pixel-wide picture has no slope across the thin axis
        padded = np.pad(height, 1, mode="edge")
        dy, dx = np.gradient(padded)
        dy, dx = dy[1:-1, 1:-1], dx[1:-1, 1:-1]
    else:
        dy, dx = np.gradient(height)
    nx = -dx * strength
    ny = dy * strength  # image y runs down; the map's green runs up
    nz = np.ones_like(height)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz)
    out = np.empty(height.shape + (4,), dtype=np.uint8)
    for i, comp in enumerate((nx, ny, nz)):
        out[..., i] = np.round((comp / norm * 0.5 + 0.5) * 255.0).astype(np.uint8)
    alpha = np.asarray(rgba)[..., 3]
    clear = alpha < alpha_min
    out[..., 3] = alpha
    out[clear, :3] = FLAT
    return Image.fromarray(out, "RGBA")
