"""Deterministic animation QA: motion and consistency checks over frames.

DepthDriver's animation verdicts otherwise lean on the strip's shape (a
figure in every frame) plus the VL review layer — nothing deterministic
measured whether the frames agree with *each other*. This module is that
measurement half, in the guide checker's tradition: pure image work, no
model, no GPU, and a result in the Verify shape ({ok, fail, checked,
message, ...}) whose `notProven` says what a pass did not establish.

The checks, over an ordered set of same-size frames:

* **Foot-slide** — the ground-contact patch (the silhouette's lowest rows)
  is tracked between neighbouring frames; a planted foot whose patch jumps
  sideways in one step is sliding or teleporting. A steady slide at the
  wrong speed cannot be told from a right one without the intended ground
  speed, so jumps are what is gated — the drift series is reported either
  way.
* **Loop seam** — for a clip declared a loop, the wrap step (last frame
  back to first) is compared with the clip's own ordinary steps; a wrap
  that changes the silhouette far more than any step inside the clip is a
  pop at the loop point.
* **Drift** — every frame is read against the clip's reference frame (the
  first, unless one is given): the share of the figure wearing colours the
  reference never used (palette drift), whether the reference's accent
  colour survives (accent retention), and how much silhouette neighbours
  share (a frame that shares almost nothing with its neighbour is a
  different drawing wearing the clip's name).
* **Stray islands** — silhouette components besides the main body, counted
  and sized per frame. A detached blob can be a legitimate thrown item, so
  the gate is on their total share of the body, and the counts are always
  reported for a person to judge.
* **Collage / grid** — a frame that is itself a grid of pictures (the
  contact-sheet failure shape) is detected by its separator lines:
  straight, near-uniform lines spanning the frame at regular fractions,
  with silhouette in every cell the lines make.
* **Gameplay-scale readability** — each frame is downscaled to the sizes
  it will actually be played at (64 and 128 px) and re-measured there:
  silhouette survival and contrast retention. Mushy art that looks fine at
  full size collapses at game size, silently — this is where it is caught.

The drift and island gates are calibrated for a lone figure on a plain
ground. A composited scene breaks their premises, not their measurements:
the anvil, the workpiece and the sparks beside the smith are islands by
shape but set by role, and an accent's share of the whole picture falls
when a transformation covers it or the framing widens. ``scene=True`` on
`check_animation` (or the per-check gates on `check_drift` /
`check_islands`) keeps every measurement and stops gating the two checks
whose premises a scene violates; the defaults — and every other check —
are exactly as strict as for a lone figure.

The figure-masked mode answers the same finding from the other side:
``figure_masks`` (one mask per frame, the caller's own read of where
the figure is) or ``figure_protect`` (the figure's protected colours,
in the figure keyer's spec shapes — each frame's mask derived by
``figurekey.protect_mask``) narrows every check to the figure itself:
islands are the figure's own detached pieces, drift reads the figure's
pixels, the contact patch is the figure's feet. And where no mask is
available, no scene is declared, and the frames are scene-shaped — the
largest silhouette mass not even half of everything drawn — the
aggregate refuses a whole-frame verdict outright, naming the measured
masses and the remedies, rather than grading the set as if it were
the figure. A lone figure is untouched by all of this: no mask, no
refusal, the same verdicts as before.

Techniques adapted from GameAssetStudio's `asset_qa` (MIT License,
Copyright (c) 2026 JaySpiffy, https://github.com/JaySpiffy/GameAssetStudio)
— the check list and the gameplay-scale idea are its; the implementations
here are DepthDriver's own, in DepthDriver's idiom, reusing its mask and
colour machinery. The MIT notice: permission is granted, free of charge,
to any person obtaining a copy of this software, to deal in the Software
without restriction, subject to including this copyright notice; the
Software is provided "as is", without warranty of any kind.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import ANIM_QA_NOT_PROVEN, KEYREG_NOT_PROVEN, not_proven

from .color import rgb_to_oklab
from .guidecheck import _mask

# Foot-slide: a matched contact patch may move this share of the frame's
# width in one step before the step reads as a jump. Steady motion under
# the line is reported, not gated (see the module docstring for why).
MAX_SLIDE_SHARE = 0.06
MIN_SLIDE_PX = 3.0
# Loop seam: the wrap step's silhouette change may not exceed this, nor
# this multiple of the clip's median inside step, whichever is larger.
LOOP_WRAP_MAX = 0.35
LOOP_WRAP_RATIO = 2.5
# Drift: a pixel further than this (OKLab) from every reference palette
# colour is off-palette; a frame wearing more than the cap in off-palette
# colours has drifted from the reference's design.
DRIFT_DE = 0.12
OFF_PALETTE_MAX = 0.30
# Accent retention: the accent's share of the figure may fall to this
# share of its reference-frame share before the accent reads as lost.
ACCENT_MIN_RETENTION = 0.4
# Neighbouring frames of one clip share at least this much silhouette; a
# pair under it is two different drawings, not one subject moving.
MIN_STEP_IOU = 0.25
# Islands: components at least this many px count at all (smaller is
# antialiasing dust); the gate is their total area as a share of the body.
ISLAND_MIN_PX = 6
ISLAND_MAX_SHARE = 0.03
# Collage: a separator line is at least this uniform (share of its pixels
# at the line's own modal colour), and every cell the grid makes holds at
# least this share of silhouette, before the frame reads as a grid.
GRID_MIN_UNIFORMITY = 0.92
GRID_MIN_CELL_SHARE = 0.01
# The grid shapes the collage check tries, strongest first (fewest
# cells). The largest runs to 4 by 4, so a frame under 4 px in either
# dimension cannot be read for the full set: a seam of the larger grids
# would land on the frame's own edge, where a seam cannot be told from
# the edge itself.
GRID_CANDIDATES = ((2, 2), (2, 1), (1, 2), (3, 3), (3, 1), (1, 3), (4, 4))
# Readability at game size: the downscaled silhouette share stays within
# this multiple of the native share, and the contrast (luma spread inside
# the silhouette's box) keeps at least this share of its native value.
READ_SHARE_BAND = (0.35, 2.6)
READ_MIN_CONTRAST = 0.30
GAME_SIZES = (64, 128)
# Scene-shaped: the pieces beside the largest silhouette mass total at
# least this share of that mass — equivalently, the largest mass is not
# even half of everything drawn. Whatever the largest component is at
# that point, a lone-figure verdict over the whole frame would grade
# the set, not the figure, so the aggregate refuses it (the canary
# strip's counts ran 186–353% of the figure; ordinary strays beside a
# lone figure sit far under this line and fail the island gate as
# they always have).
SCENE_SHAPE_ISLAND_SHARE = 1.0


def _frames(frames) -> list[np.ndarray]:
    out = [np.asarray(f.convert("RGBA")) if isinstance(f, Image.Image) else np.asarray(f)
           for f in frames]
    if not out:
        raise ValueError("an animation check needs at least one frame")
    if any(f.shape != out[0].shape for f in out):
        raise ValueError("all frames of an animation must have the same size")
    return out


def _mask_of(arr: np.ndarray) -> np.ndarray:
    return _mask(Image.fromarray(arr, "RGBA"))


def _figure_mask_of(m) -> np.ndarray:
    """A caller-supplied figure mask as a boolean array: a PIL image,
    read by the silhouette idiom (alpha where it has any, else
    luminance differing from its corner — a white figure on a black
    ground reads as itself), or an array, where any nonzero pixel is
    figure."""
    if isinstance(m, Image.Image):
        return _mask(m)
    arr = np.asarray(m)
    if arr.ndim == 3:
        arr = arr[..., 0]
    return arr > 0


def _silhouettes(arrs, masks) -> list[np.ndarray]:
    """The silhouette each check reads: the frame's own silhouette,
    narrowed to the figure mask where one is in play; the frame's own
    silhouette exactly as before when not."""
    if masks is None:
        return [_mask_of(a) for a in arrs]
    return [_mask_of(a) & m for a, m in zip(arrs, masks)]


def _resolve_figure_masks(arrs, figure_masks, figure_protect):
    """check_animation's figure masks as boolean arrays, or None when
    no masked mode was asked for. Supplied masks are read by
    `_figure_mask_of`; protected colours are derived per frame by the
    figure keyer's palette read (`figurekey.protect_mask`) — the mask
    is every pixel wearing the figure's declared colours. A mask that
    does not fit the frames, or that leaves a frame with no figure at
    all, is refused in plain words: a masked read over nothing would
    publish empty measurements wearing a verdict's shape."""
    if figure_masks is not None and figure_protect is not None:
        raise ValueError("give figure masks or the figure's protected "
                         "colours, not both")
    if figure_protect is not None:
        from . import figurekey
        out = [figurekey.protect_mask(Image.fromarray(a, "RGBA"), figure_protect)
               for a in arrs]
    elif figure_masks is not None:
        if len(figure_masks) != len(arrs):
            raise ValueError(f"{len(figure_masks)} figure mask(s) for "
                             f"{len(arrs)} frame(s) — one mask per frame, "
                             f"in order")
        out = [_figure_mask_of(m) for m in figure_masks]
    else:
        return None
    shape = arrs[0].shape[:2]
    for i, m in enumerate(out):
        if m.shape != shape:
            raise ValueError(f"figure mask {i + 1} is {m.shape[1]}x{m.shape[0]} "
                             f"against the frames' {shape[1]}x{shape[0]}")
        if not m.any():
            raise ValueError(f"the figure mask for frame {i + 1} is empty — "
                             f"there is no figure to read in it (a supplied "
                             f"mask with no figure pixels, or protected "
                             f"colours no pixel wears)")
    return out


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    union = int(np.logical_or(a, b).sum())
    return int(np.logical_and(a, b).sum()) / union if union else 0.0


def split_strip(im: Image.Image, frames: int) -> list[Image.Image]:
    """Slice a horizontal strip picture into its frames, the way the
    flatanim handler slices the strips it makes."""
    strip = im.convert("RGBA")
    if frames < 1 or strip.width % frames:
        raise ValueError(f"the strip is {strip.width}px wide, which does not slice "
                         f"into {frames} whole frames")
    cell = strip.width // frames
    return [strip.crop((i * cell, 0, (i + 1) * cell, strip.height)) for i in range(frames)]


# ---------------------------------------------------------------- components

def _components(mask: np.ndarray) -> list[int]:
    """The sizes of a mask's connected components (8-connectivity), largest
    first. Run-length labelling: rows become runs, runs in neighbouring
    rows that touch are unioned — sprite art has few runs, so this stays
    fast without a compiled labeller."""
    parent: list[int] = []

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    sizes: list[int] = []
    prev: list[tuple[int, int, int]] = []  # (start, end, run id) of the row above
    for row in mask:
        runs: list[tuple[int, int, int]] = []
        xs = np.flatnonzero(row)
        if len(xs):
            breaks = np.flatnonzero(np.diff(xs) > 1)
            starts = np.concatenate(([0], breaks + 1))
            ends = np.concatenate((breaks, [len(xs) - 1]))
            for s, e in zip(starts, ends):
                rid = len(parent)
                parent.append(rid)
                sizes.append(int(xs[e] - xs[s] + 1))
                runs.append((int(xs[s]), int(xs[e]) + 1, rid))
        for s, e, rid in runs:
            for ps, pe, pid in prev:
                if s - 1 < pe and ps - 1 < e:  # spans touch or overlap (8-connectivity)
                    union(rid, pid)
        prev = runs
    totals: dict[int, int] = {}
    for rid, size in enumerate(sizes):
        root = find(rid)
        totals[root] = totals.get(root, 0) + size
    return sorted(totals.values(), reverse=True)


# ---------------------------------------------------------------- foot-slide

def _contact_intervals(mask: np.ndarray) -> list[tuple[float, float]]:
    """The ground-contact patch of one frame: (centroid x, span) per
    interval of columns where the silhouette reaches its lowest rows."""
    if not mask.any():
        return []
    ground = int(np.flatnonzero(mask.any(axis=1))[-1])
    band = mask[max(0, ground - 2):ground + 1]
    cols = band.any(axis=0)
    xs = np.flatnonzero(cols)
    if not len(xs):
        return []
    out = []
    breaks = np.flatnonzero(np.diff(xs) > 1)
    starts = np.concatenate(([0], breaks + 1))
    ends = np.concatenate((breaks, [len(xs) - 1]))
    weights = band.sum(axis=0).astype(np.float64)
    for s, e in zip(starts, ends):
        span = xs[s:e + 1]
        out.append((float((span * weights[span]).sum() / weights[span].sum()),
                    float(span[-1] - span[0] + 1)))
    return out


def check_foot_slide(frames, *, max_slide: float | None = None, masks=None) -> dict:
    """Track the contact patch between neighbouring frames. A matched
    interval (one whose span overlaps the next frame's) that moves further
    than the cap in one step is a jump: the planted foot slid or teleported.
    Frames with no ground contact (an airborne pose, an effect) leave their
    pairs unmeasured rather than failed. `masks` (per-frame figure masks,
    as resolved by `check_animation`) narrows the read to the figure's own
    contact patch."""
    arrs = _frames(frames)
    width = arrs[0].shape[1]
    cap = max(MIN_SLIDE_PX, MAX_SLIDE_SHARE * width) if max_slide is None else float(max_slide)
    sils = _silhouettes(arrs, masks)
    contacts = [_contact_intervals(m) for m in sils]
    drifts: list[float] = []
    problems: list[str] = []
    for i in range(len(arrs) - 1):
        for cx, span in contacts[i]:
            matched = [nx for nx, nspan in contacts[i + 1]
                       if cx - span / 2 - 1 < nx + nspan / 2 and nx - nspan / 2 < cx + span / 2 + 1]
            if not matched:
                continue
            drift = min(matched, key=lambda nx: abs(nx - cx)) - cx
            drifts.append(round(float(drift), 2))
            if abs(drift) > cap:
                problems.append(f"the ground contact jumps {abs(drift):.0f}px sideways between "
                                f"frames {i + 1} and {i + 2} — a planted foot does not move "
                                f"like that; it slid or teleported")
    measured = len(drifts)
    measurements = {"contact_steps": measured,
                    "max_contact_drift_px": max((abs(d) for d in drifts), default=0.0),
                    "contact_drifts_px": drifts,
                    "slide_cap_px": round(cap, 1)}
    if masks is not None:
        measurements["figure_masked"] = True
    return {"ok": not problems,
            "measurements": measurements,
            "problems": problems,
            "note": None if measured else "no frame pair shares a ground contact to track"}


# ---------------------------------------------------------------- loop seam

def check_loop_seam(frames, *, loop: bool = True, masks=None) -> dict:
    """The wrap step against the clip's own steps. Silhouette change is
    1 - IoU between neighbours; the wrap is gated only for a declared loop
    — an undeclared clip still gets the measurement. `masks` (per-frame
    figure masks) narrows the silhouettes to the figure."""
    arrs = _frames(frames)
    sils = _silhouettes(arrs, masks)
    steps = [round(1.0 - _iou(sils[i], sils[i + 1]), 4) for i in range(len(sils) - 1)]
    wrap = round(1.0 - _iou(sils[-1], sils[0]), 4) if len(sils) > 1 else 0.0
    problems: list[str] = []
    if loop and steps:
        median = float(np.median(steps))
        limit = max(LOOP_WRAP_MAX, LOOP_WRAP_RATIO * median)
        if wrap > limit:
            problems.append(f"the loop pops: the last frame differs from the first by "
                            f"{wrap:.0%} of the silhouette, against a typical step of "
                            f"{median:.0%} inside the clip")
    measurements = {"step_changes": steps, "wrap_change": wrap,
                    "median_step_change": round(float(np.median(steps)), 4) if steps else 0.0}
    if masks is not None:
        measurements["figure_masked"] = True
    return {"ok": not problems,
            "measurements": measurements,
            "problems": problems,
            "note": None if loop else "the clip is not declared a loop; the wrap is measured, not gated"}


# ---------------------------------------------------------------- drift

def _palette(arr: np.ndarray, mask: np.ndarray, bins: int = 16, max_colours: int = 24):
    """A frame's design colours: the masked pixels binned coarsely, every
    bin holding at least half a percent of the figure kept as a centre
    (its pixels' mean colour), strongest first. Returns (centres RGB,
    shares) as arrays."""
    px = arr[..., :3][mask]
    if not len(px):
        return np.zeros((0, 3)), np.zeros(0)
    keys = (px.astype(np.int64) >> 4)
    code = (keys[:, 0] << 8) | (keys[:, 1] << 4) | keys[:, 2]
    uniq, inverse, counts = np.unique(code, return_inverse=True, return_counts=True)
    order = np.argsort(-counts)
    centres, shares = [], []
    for idx in order:
        share = counts[idx] / len(px)
        if share < 0.005 or len(centres) >= max_colours:
            continue
        centres.append(px[inverse == idx].mean(axis=0))
        shares.append(share)
    if not centres:
        centres = [px.mean(axis=0)]
        shares = [1.0]
    return np.array(centres), np.array(shares)


def _accent(centres: np.ndarray, shares: np.ndarray):
    """The palette's accent: its most saturated colour holding a small but
    real share of the figure — the cloak, the gem, the eye colour. Returns
    (centre RGB, share) or None when no colour qualifies."""
    if not len(centres):
        return None
    rgb = centres.astype(np.float64) / 255.0
    sat = (rgb.max(axis=1) - rgb.min(axis=1)) / np.maximum(rgb.max(axis=1), 1e-9)
    best = None
    for i, share in enumerate(shares):
        if 0.005 <= share <= 0.30 and (best is None or sat[i] > sat[best]):
            best = i
    if best is None or sat[best] < 0.25:
        return None
    return centres[best], float(shares[best])


def check_drift(frames, *, reference=None, gate_accent: bool = True,
                gate_off_palette: bool = True, masks=None) -> dict:
    """Every frame against the reference frame's design: palette drift
    (off-palette share), accent retention, and neighbour silhouette
    agreement. Colour words in problems come from imaging.color, the same
    bands the card judge reads.

    The accent and off-palette gates read a frame against the reference's
    design, which a composited scene under transformation legitimately
    departs from (the accent is covered, new stage colours arrive); either
    gate can be switched off — the measurement is reported either way.
    Neighbour agreement is always gated: frames that share almost no
    silhouette are different drawings in any kind of clip.

    `masks` (per-frame figure masks) narrows every read to the figure:
    the palette is the figure's colours, the shares are shares of the
    figure, and neighbour agreement compares the figure's silhouettes.
    The reference is the first frame (masked with it) unless one is
    given separately, in which case the given frame is read by its own
    silhouette."""
    from .color import colour_name

    arrs = _frames(frames)
    ref = arrs[0] if reference is None else _frames([reference])[0]
    sils = _silhouettes(arrs, masks)
    ref_mask = sils[0] if reference is None else _mask_of(ref)
    centres, shares = _palette(ref, ref_mask)
    centres_lab = rgb_to_oklab(centres.astype(np.uint8)).astype(np.float64) if len(centres) else None
    accent = _accent(centres, shares)
    accent_lab = (rgb_to_oklab(np.array([accent[0]], dtype=np.uint8)).astype(np.float64)[0]
                  if accent else None)
    off_shares: list[float] = []
    accent_shares: list[float] = []
    step_ious: list[float] = []
    problems: list[str] = []
    for i, (arr, mask) in enumerate(zip(arrs, sils)):
        px = arr[..., :3][mask]
        if not len(px) or centres_lab is None:
            off_shares.append(0.0)
            accent_shares.append(0.0)
            continue
        lab = rgb_to_oklab(px).astype(np.float64)
        d = np.sqrt(((lab[:, None, :] - centres_lab[None]) ** 2).sum(-1)).min(axis=1)
        off = float((d > DRIFT_DE).mean())
        off_shares.append(round(off, 4))
        if gate_off_palette and off > OFF_PALETTE_MAX:
            problems.append(f"frame {i + 1} wears {off:.0%} of its figure in colours the "
                            f"reference frame never used — the design drifted")
        if accent_lab is not None:
            da = np.sqrt(((lab - accent_lab) ** 2).sum(-1))
            share = float((da <= DRIFT_DE).mean())
            accent_shares.append(round(share, 4))
    if accent is not None and accent_shares:
        worst = int(np.argmin(accent_shares))
        retention = accent_shares[worst] / accent[1] if accent[1] else 1.0
        if gate_accent and retention < ACCENT_MIN_RETENTION:
            problems.append(f"the accent colour ({colour_name(accent[0])}) all but vanishes: "
                            f"it covers {accent[1]:.0%} of the reference frame's figure but "
                            f"{accent_shares[worst]:.0%} of frame {worst + 1}'s")
    else:
        retention = None
    for i in range(len(sils) - 1):
        step_ious.append(round(_iou(sils[i], sils[i + 1]), 4))
    if step_ious and min(step_ious) < MIN_STEP_IOU:
        worst = int(np.argmin(step_ious))
        problems.append(f"frames {worst + 1} and {worst + 2} share only "
                        f"{step_ious[worst]:.0%} of their silhouettes — the subject "
                        f"teleports or is replaced between them")
    notes: list[str] = []
    if accent is None:
        notes.append("the reference frame has no accent colour to track")
    elif not gate_accent:
        notes.append("accent retention is measured, not gated — on a composited scene "
                     "the accent's share of the whole picture moves with framing and "
                     "occlusion, not only with the design")
    if not gate_off_palette:
        notes.append("off-palette share is measured, not gated — a scene under "
                     "transformation wears colours the reference frame did not")
    measurements = {"palette_colours": int(len(centres)),
                    "off_palette_shares": off_shares,
                    "accent_colour": colour_name(accent[0]) if accent else None,
                    "accent_retention": None if retention is None else round(retention, 4),
                    "accent_shares": accent_shares,
                    "step_ious": step_ious,
                    "accent_gated": gate_accent,
                    "off_palette_gated": gate_off_palette}
    if masks is not None:
        measurements["figure_masked"] = True
    return {"ok": not problems,
            "measurements": measurements,
            "problems": problems,
            "note": "; ".join(notes) if notes else None}


# ---------------------------------------------------------------- islands

def check_islands(frames, *, max_share: float | None = None, gate: bool = True,
                  masks=None) -> dict:
    """Per frame: silhouette components besides the main body. The gate is
    their total share of the body (ISLAND_MAX_SHARE, or `max_share` when
    given); the counts ride along either way. With `gate=False` the shares
    are measured, not gated — on a composited scene the pieces beside the
    figure (the anvil, the workpiece, the sparks) are set, not strays, and
    their share is a fact to report rather than a defect to name. With
    `masks` (per-frame figure masks) the components are the figure's own:
    set pieces outside the mask are not counted at all, and an island is
    a piece of the figure that came detached."""
    cap = ISLAND_MAX_SHARE if max_share is None else float(max_share)
    arrs = _frames(frames)
    sils = _silhouettes(arrs, masks)
    problems: list[str] = []
    per_frame: list[dict] = []
    for i, sil in enumerate(sils):
        sizes = _components(sil)
        body = sizes[0] if sizes else 0
        islands = [s for s in sizes[1:] if s >= ISLAND_MIN_PX]
        share = float(sum(islands) / body) if body else 0.0
        per_frame.append({"islands": len(islands), "island_share": round(share, 4)})
        if gate and share > cap:
            problems.append(f"frame {i + 1} has {len(islands)} stray piece(s) beside the "
                            f"figure, together {share:.0%} of its size — specks, a detached "
                            f"limb chunk, or a second figure the frame did not ask for")
    measurements = {"frames": per_frame,
                    "max_island_share": max((f["island_share"] for f in per_frame), default=0.0),
                    "island_cap_share": cap,
                    "gated": gate}
    if masks is not None:
        measurements["figure_masked"] = True
    return {"ok": not problems,
            "measurements": measurements,
            "problems": problems,
            "note": None if gate else "island share is measured, not gated — the pieces "
                                      "beside the figure are read as part of the scene"}


# ---------------------------------------------------------------- collage

def _line_stats(line: np.ndarray) -> tuple[float, float]:
    """(uniformity, modal colour) of one line of pixels: the share of its
    pixels at its own most common colour."""
    px = line.reshape(-1, line.shape[-1])
    _uniq, inverse, counts = np.unique(px, axis=0, return_inverse=True, return_counts=True)
    top = int(counts.argmax())
    return float(counts[top] / len(px)), _uniq[top]


def _grid_of(arr: np.ndarray) -> tuple[int, int] | None:
    """The (cols, rows) grid a frame is divided into, if it is one: every
    internal seam at the grid's regular fractions must be a straight,
    near-uniform line (a separator or a background gap), and every cell
    must hold silhouette — a lone centred figure fails the second test
    wherever a seam line happens to cross only background, and fails the
    first wherever a seam would have to cross the figure. Candidates are
    tried strongest first (fewest cells), so a 2x2 sheet is named 2x2,
    not also 4x4. A candidate the frame is too small to divide into is
    skipped, never judged: its seams would land on the frame's own edge
    (or outside it) and its cells would be empty."""
    rgb = arr[..., :3]
    h, w = rgb.shape[:2]
    mask = _mask_of(arr)
    for cols, rows in GRID_CANDIDATES:
        if cols > w or rows > h:
            continue
        seams_ok = True
        for k in range(1, cols):
            x = round(k * w / cols)
            if _line_stats(rgb[:, x])[0] < GRID_MIN_UNIFORMITY:
                seams_ok = False
                break
        if not seams_ok:
            continue
        for k in range(1, rows):
            y = round(k * h / rows)
            if _line_stats(rgb[y, :])[0] < GRID_MIN_UNIFORMITY:
                seams_ok = False
                break
        if not seams_ok:
            continue
        cells_ok = all(
            float(mask[r * h // rows:(r + 1) * h // rows,
                       c * w // cols:(c + 1) * w // cols].mean()) >= GRID_MIN_CELL_SHARE
            for r in range(rows) for c in range(cols))
        if cells_ok:
            return cols, rows
    return None


def check_collage(frames) -> dict:
    """A frame that is a grid of pictures instead of one sprite: the
    contact-sheet failure shape, named rather than vaguely failed. A
    frame too narrow to read for a collage grid — under the largest
    grid in either dimension — is named as its own problem, with its
    shape: no grid verdict is read from a frame whose larger grids'
    seams would land on the frame's own edge."""
    arrs = _frames(frames)
    problems: list[str] = []
    grids: list[str | None] = []
    max_cols = max(cols for cols, _rows in GRID_CANDIDATES)
    max_rows = max(rows for _cols, rows in GRID_CANDIDATES)
    for i, arr in enumerate(arrs):
        h, w = arr.shape[:2]
        if w < max_cols or h < max_rows:
            grids.append(None)
            problems.append(f"frame {i + 1} is {w} by {h} pixels — too narrow "
                            f"to read for a collage grid: the grid runs to "
                            f"{max_cols} by {max_rows}, and a seam of the "
                            f"larger grids would land on the frame's own "
                            f"edge, so no grid verdict is read from it")
            continue
        grid = _grid_of(arr)
        grids.append(f"{grid[0]}x{grid[1]}" if grid else None)
        if grid:
            problems.append(f"frame {i + 1} is a {grid[0]} by {grid[1]} grid of pictures, "
                            f"not one sprite — the model returned a contact sheet")
    return {"ok": not problems, "measurements": {"grids": grids},
            "problems": problems, "note": None}


# ---------------------------------------------------------------- readability

def _interior(mask: np.ndarray) -> np.ndarray:
    """A mask eroded by one pixel (4-neighbour): the figure's interior,
    without the boundary ring where a downscale blends figure into
    background. Falls back to the mask itself when erosion empties it
    (a figure only a pixel or two wide has no interior to speak of)."""
    eroded = mask.copy()
    eroded[1:] &= mask[:-1]
    eroded[:-1] &= mask[1:]
    eroded[:, 1:] &= mask[:, :-1]
    eroded[:, :-1] &= mask[:, 1:]
    return eroded if eroded.any() else mask


def _contrast(arr: np.ndarray, mask: np.ndarray) -> float:
    """The luma spread (std, 0-255) across the figure's interior pixels —
    its internal contrast, kept apart from the figure/background step,
    which survives any downscale and would hide the mush this check
    looks for."""
    inside = _interior(mask)
    if not inside.any():
        return 0.0
    luma = arr[..., :3].astype(np.float64) @ np.array([0.30, 0.59, 0.11])
    return float(luma[inside].std())


def _shrink_mask(mask: np.ndarray, width: int, height: int) -> np.ndarray:
    """A figure mask at a downscaled frame's size (nearest neighbour —
    the mask is a region, not a picture, so no averaging)."""
    im = Image.fromarray((mask * 255).astype(np.uint8))
    return np.asarray(im.resize((width, height), Image.NEAREST)) > 0


def check_readability(frames, *, sizes=GAME_SIZES, masks=None) -> dict:
    """Each frame downscaled to the sizes it will be played at: does the
    silhouette survive, and does the figure keep its contrast? Mush that
    reads fine at full size collapses here. `masks` (per-frame figure
    masks) narrows both reads to the figure: the share is the figure's
    share, and the downscaled mask is the figure's, shrunk with it."""
    arrs = _frames(frames)
    problems: list[str] = []
    per_size: dict[str, dict] = {}
    for size in sizes:
        share_ratios: list[float] = []
        contrast_ratios: list[float] = []
        for i, arr in enumerate(arrs):
            im = Image.fromarray(arr, "RGBA")
            mask = _mask_of(arr) if masks is None else _mask_of(arr) & masks[i]
            native_share = float(mask.mean())
            scale = size / max(arr.shape[:2])
            # BOX is the exact area average — what a pixel at game size
            # actually shows — so detail finer than the output grid is
            # measured by what it averages to, not by aliasing luck.
            small = im.resize((max(1, round(arr.shape[1] * scale)),
                               max(1, round(arr.shape[0] * scale))), Image.BOX)
            small_arr = np.asarray(small)
            small_mask = _mask_of(small_arr)
            if masks is not None:
                small_mask &= _shrink_mask(masks[i], small_arr.shape[1], small_arr.shape[0])
            small_share = float(small_mask.mean())
            share_ratios.append(round(small_share / native_share, 4) if native_share else 0.0)
            native_contrast = _contrast(arr, mask)
            small_contrast = _contrast(small_arr, small_mask)
            contrast_ratios.append(round(small_contrast / native_contrast, 4)
                                   if native_contrast > 0 else 0.0)
            if native_share and not (READ_SHARE_BAND[0] <= share_ratios[-1] <= READ_SHARE_BAND[1]):
                problems.append(f"at {size}px, frame {i + 1}'s figure covers "
                                f"{small_share:.0%} of the picture against {native_share:.0%} "
                                f"at full size — it bleeds or vanishes at game size")
            if native_contrast > 0 and contrast_ratios[-1] < READ_MIN_CONTRAST:
                problems.append(f"at {size}px, frame {i + 1}'s contrast falls to "
                                f"{contrast_ratios[-1]:.0%} of its full-size value — "
                                f"the figure turns to mush at game size")
        per_size[str(size)] = {"share_ratios": share_ratios, "contrast_ratios": contrast_ratios}
    measurements = {"sizes": per_size}
    if masks is not None:
        measurements["figure_masked"] = True
    return {"ok": not problems, "measurements": measurements,
            "problems": problems, "note": None}



# ---------------------------------------------------------------- the whole check

CHECKED = ["foot-slide", "loop seam", "palette and accent drift", "neighbour agreement",
           "stray islands", "collage grids", "gameplay-scale readability"]


def check_animation(frames, *, loop: bool = False, reference=None,
                    sizes=GAME_SIZES, max_slide: float | None = None,
                    scene: bool = False, proportions: bool = False,
                    figure_masks=None, figure_protect=None) -> dict:
    """Run every deterministic animation check over an ordered set of
    frames (PIL images or RGBA arrays). `loop` declares the clip loops —
    the wrap step is gated only then. `reference` is the frame the design
    is read against; the first frame when not given. `scene` declares the
    frames composited scenes rather than a lone figure: the island and
    drift gates whose premises a scene breaks are measured, not gated,
    and every other check gates exactly as strictly as for a lone figure.
    `proportions` declares the frames pose keys of one character: the
    proportion-stability check (imaging/keyreg — landmark spread as
    generated, and post-registration residuals against the first frame's
    skeleton) joins the set and gates. It is opt-in so existing callers'
    verdicts are unchanged.

    `figure_masks` (one mask per frame — a PIL mask image or a boolean
    array) or `figure_protect` (the figure's protected colours, in the
    figure keyer's spec shapes, derived per frame by
    `figurekey.protect_mask`) puts the aggregate in the figure-masked
    mode: every check computes over the figure only, so a composited
    scene's set pieces are never counted as the figure's strays, colours
    or contact. The collage check and the opt-in proportions check read
    the frames as given — a grid is a property of the frame, and keyreg
    reads its own silhouettes. With no mask in play and no scene
    declared, frames that are scene-shaped (a frame's largest
    silhouette mass not even half of everything drawn in it) get no
    whole-frame verdict at all: the result is a refusal (`refused`
    true, `ok` false) naming the measured masses and the remedies, with
    the per-check measurements published as measured. Returns the
    Verify shape: {ok, fail, checked, message, checks, notProven}."""
    arrs = _frames(frames)
    fig = _resolve_figure_masks(arrs, figure_masks, figure_protect)
    checks = {"foot_slide": check_foot_slide(arrs, max_slide=max_slide, masks=fig),
              "loop_seam": check_loop_seam(arrs, loop=loop, masks=fig),
              "drift": check_drift(arrs, reference=reference,
                                   gate_accent=not scene, gate_off_palette=not scene,
                                   masks=fig),
              "islands": check_islands(arrs, gate=not scene, masks=fig),
              "collage": check_collage(arrs),
              "readability": check_readability(arrs, sizes=sizes, masks=fig)}
    checked = list(CHECKED)
    declared = list(ANIM_QA_NOT_PROVEN)
    if proportions:
        from . import keyreg
        checks["proportions"] = keyreg.check_proportions(arrs)
        checked.append("proportion stability (landmark spread and "
                       "post-registration residuals)")
        declared += KEYREG_NOT_PROVEN
    n = len(arrs)
    if fig is None and not scene:
        worst = max((f["island_share"] for f in
                     checks["islands"]["measurements"]["frames"]), default=0.0)
        if worst >= SCENE_SHAPE_ISLAND_SHARE:
            message = (f"The aggregate refuses a lone-figure verdict on these "
                       f"frames: in the worst frame the pieces beside the "
                       f"largest silhouette mass total {worst:.0%} of that "
                       f"mass, so the largest mass is not even half of "
                       f"everything drawn — a whole-frame verdict would grade "
                       f"the set, not the figure. The per-check measurements "
                       f"are published as measured. For a verdict, supply the "
                       f"figure's masks (figure_masks), name its protected "
                       f"colours (figure_protect), or declare the frames "
                       f"scenes (scene=True) to have them measured as scenes.")
            return {"ok": False, "fail": True, "refused": True,
                    "checked": checked, "message": message, "frames": n,
                    "checks": checks, "notProven": not_proven(declared)}
    problems = [p for c in checks.values() for p in c["problems"]]
    ok = not problems
    if ok:
        drift = checks["drift"]["measurements"]
        if fig is not None:
            message = (f"The {n} frame(s) hold together, read over the figure only "
                       f"(figure masks in play): no contact jumps, palette drift "
                       f"within bounds (worst off-palette share "
                       f"{max(drift['off_palette_shares'], default=0):.0%}), no stray "
                       f"islands beside the figure, no grid frames, and the figure "
                       f"survives at game size.")
        elif scene:
            islands = checks["islands"]["measurements"]
            message = (f"The {n} frame(s) hold together as a scene: no contact jumps, "
                       f"neighbour agreement holds, no grid frames, and the scene "
                       f"survives at game size. Island share (worst "
                       f"{islands['max_island_share']:.0%} of the main body) and palette "
                       f"drift (worst off-palette share "
                       f"{max(drift['off_palette_shares'], default=0):.0%}) were measured, "
                       f"not gated — set pieces and transformations are part of a scene.")
        else:
            message = (f"The {n} frame(s) hold together: no contact jumps, palette drift within "
                       f"bounds (worst off-palette share "
                       f"{max(drift['off_palette_shares'], default=0):.0%}), no stray islands, "
                       f"no grid frames, and the figure survives at game size.")
            if proportions:
                message += (" The keys' proportions hold: every landmark spread and "
                            "post-registration residual sits inside the band.")
    else:
        message = "The animation does not hold together: " + "; ".join(problems) + "."
    result = {"ok": ok, "fail": not ok, "checked": checked, "message": message,
              "frames": n, "checks": checks,
              "notProven": not_proven(declared)}
    if fig is not None:
        result["figure_masked"] = True
    return result
