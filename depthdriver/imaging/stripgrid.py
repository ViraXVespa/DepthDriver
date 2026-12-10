"""The strip grid check: do a frames strip's figures sit on its grid?

The frames-2d workflow is asked for a strip of N frames and the flatanim
handler slices it into N even cells (``width // count`` from x=0). The
model only approximately honours that grid — issue #1014 measured two
live strips (1536x256, 6 frames asked) whose figures sat ~170px off the
grid origin with irregular spacing and one spurious extra figure, and
five bursts drawn for six frames at ~295px spacing. Equal-cell slicing
cut those figures apart and reported success anyway: the #1005 failure
family, a stage passing output it never measured.

This module is the measurement that now stands before the slicing. It
segments the strip's drawn content into groups by column (column-energy
segmentation: content columns, small gaps bridged, dust dropped), then
checks the one thing slicing needs to be true — exactly as many groups
as frames asked, each group inside its own cell. A strip that passes is
sliced exactly as before; a strip that fails is refused in plain words
with the measured numbers, never sliced silently.

Content is read the way the guide checker reads a silhouette: the alpha
channel when the strip carries one, else difference from the strip's
own background — the modal colour of its border pixels. Pure image
work, no model, no GPU, and a result in the Verify shape ({ok, fail,
checked, message, ...}) whose `notProven` says what a pass did not
establish.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import STRIP_GRID_NOT_PROVEN, not_proven

# Opaque strips: a pixel is content when its colour differs from the
# strip's background by more than this (summed per-channel distance).
# The guide checker's plainer 24 reads single figures on plain grounds;
# a strip's ground carries texture (foliage, shading), so the line sits
# higher — the #1014 evidence strips segment cleanly at it.
BG_DIFF = 60
# A column is a content column when at least this share of its pixels
# are content (and never fewer than 2 px, so thin strips still read).
MIN_COLUMN_SHARE = 0.02
# Gaps between content columns narrower than this share of the strip's
# width are bridged: they are inside one figure (a hat brim over a dark
# band, a held branch), not between two.
GAP_SHARE = 0.01
# A group smaller than this share of the largest group's area is dust —
# a satellite fleck, a stray mark — not a frame's figure. In a frames
# strip every frame draws the same subject at the same scale.
DUST_SHARE = 0.02
# A group may lean past its cell's edge by this share of the cell width
# before it reads as off-grid: the model's hand wobbles, and the line
# only has to separate that wobble from a figure drawn in the wrong
# place (the #1014 strips were off by 40-170px on 256px cells).
EDGE_TOLERANCE_SHARE = 0.05


def _content_mask(rgba: Image.Image) -> np.ndarray:
    """The strip's drawn content: alpha where the strip has any, else
    colour differing from the background (the border's modal colour)."""
    alpha = np.asarray(rgba)[:, :, 3]
    if int(alpha.min()) < 250:
        return alpha > 127
    rgb = np.asarray(rgba.convert("RGB")).astype(int)
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    values, counts = np.unique(border, axis=0, return_counts=True)
    background = values[counts.argmax()]
    return np.abs(rgb - background).sum(axis=2) > BG_DIFF


def content_groups(im: Image.Image) -> list[dict]:
    """Segment a strip's content into column groups, left to right.

    Each group is {x0, x1, area, centroid}: the span of columns it
    covers, how many content pixels it holds, and its content centroid.
    Dust groups (see DUST_SHARE) are dropped."""
    rgba = im.convert("RGBA")
    mask = _content_mask(rgba)
    height, width = mask.shape
    if not mask.any():
        return []
    column_floor = max(2, int(np.ceil(MIN_COLUMN_SHARE * height)))
    present = mask.sum(axis=0) >= column_floor
    gap_px = max(4, round(width * GAP_SHARE))
    runs: list[tuple[int, int]] = []
    x = 0
    while x < width:
        if not present[x]:
            x += 1
            continue
        x0, last, gap = x, x, 0
        while x < width and (present[x] or gap < gap_px):
            if present[x]:
                last, gap = x, 0
            else:
                gap += 1
            x += 1
        runs.append((x0, last + 1))
    groups = []
    for x0, x1 in runs:
        segment = mask[:, x0:x1]
        area = int(segment.sum())
        if not area:
            continue
        centroid = x0 + float((np.arange(x1 - x0) * segment.sum(axis=0)).sum() / area)
        groups.append({"x0": x0, "x1": x1, "area": area, "centroid": round(centroid, 1)})
    if groups:
        biggest = max(g["area"] for g in groups)
        groups = [g for g in groups if g["area"] >= DUST_SHARE * biggest]
    return groups


def _span(group: dict) -> str:
    return f"x {group['x0']}-{group['x1']}"


def check_strip_grid(im: Image.Image, count: int) -> dict:
    """Measure a frames strip against the even grid of `count` frames.

    Returns the Verify-shaped result: {ok, fail, checked, message,
    cell, groups, problems, notProven}. The grid holds when the strip
    divides into `count` whole cells and the segmentation finds exactly
    one content group inside each cell (EDGE_TOLERANCE_SHARE of wobble
    allowed). Every other shape — a width that does not divide, no
    content, the wrong number of groups, a group straddling its cell's
    edge — fails, with the measured numbers in the message."""
    if count < 1:
        raise ValueError("a strip grid check needs at least one frame")
    strip = im.convert("RGBA")
    width = strip.width
    checked = ["the strip divides into whole cells", "one figure group per frame asked",
               "each group inside its own cell"]
    cell = width // count
    base = {"checked": checked, "cell": cell, "notProven": not_proven(STRIP_GRID_NOT_PROVEN)}
    if width % count or not cell:
        return {**base, "ok": False, "fail": True, "groups": [],
                "problems": ["width"],
                "message": f"The strip is {width}px wide, which does not divide into "
                           f"{count} whole frames — there is no even grid to slice it by, "
                           f"so nothing was sliced."}
    groups = content_groups(strip)
    if not groups:
        return {**base, "ok": False, "fail": True, "groups": [],
                "problems": ["empty"],
                "message": "The strip holds no drawn content the grid check can measure — "
                           "it reads as empty, so there are no frames to slice."}
    problems: list[str] = []
    notes: list[str] = []
    if len(groups) != count:
        problems.append("count")
        notes.append(f"it drew {len(groups)} figure group(s) "
                     f"({', '.join(_span(g) for g in groups)}) for the {count} frames asked")
    else:
        tolerance = max(4, round(cell * EDGE_TOLERANCE_SHARE))
        for i, group in enumerate(groups):
            low, high = i * cell - tolerance, (i + 1) * cell + tolerance
            if group["x0"] < low or group["x1"] > high:
                problems.append("placement")
                notes.append(f"figure {i + 1} spans {_span(group)}, outside its cell "
                             f"x {i * cell}-{(i + 1) * cell}")
    if problems:
        return {**base, "ok": False, "fail": True, "groups": groups, "problems": problems,
                "message": f"The strip does not sit on the {count}-frame grid of {cell}px "
                           f"cells: {'; '.join(notes)}. Slicing it on that grid would cut "
                           f"figures apart or invent frames that were not drawn, so nothing "
                           f"was sliced."}
    return {**base, "ok": True, "fail": False, "groups": groups, "problems": [],
            "message": f"the strip's {count} figures sit one inside each of its "
                       f"{count} cells of {cell}px, so the even grid holds"}
