"""Frame sequences: temporal palette hysteresis and colour lock.

Two model-free ops over an ordered set of same-size frames, adapted from
agent-sprite-forge (MIT License, Copyright (c) 2026 0x0funky,
https://github.com/0x0funky/agent-sprite-forge): its palette_tool
``quantize-seq`` / forge_palette ``quantize_sequence`` + ``flip_stats``, and
its ``colour_lock.py``. The MIT notice is kept in NOTICE-attribution below and
in the PR body; the code here is an adaptation in DepthDriver's shape, not a
byte copy (no orphan/alpha-speck cleanup, no palette lock files, no temporal
chroma smoothing in the lock — see the PR body).

MIT License — Copyright (c) 2026 0x0funky. Permission is hereby granted, free
of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without
restriction, including without limitation the rights to use, copy, modify,
merge, publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so, subject to
the following conditions: the above copyright notice and this permission
notice shall be included in all copies or substantial portions of the
Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

``snap_sequence`` quantizes every frame to one shared palette, but a pixel
keeps the previous frame's palette index while its colour stays within a
small OKLab margin of the best match — per-frame quantizing flickers exactly
at palette boundaries, and the hold stops that. With ``mode="loop"`` a warm-up
pass seeds the first frame from the last, so a looping clip does not pop
where it wraps; ``mode="pingpong"`` seeds the first frame from the second
(the way back replays the forward frames); ``mode="once"`` starts cold.

``colour_lock`` removes only chroma drift across frames: a reference picture
(the first frame unless one is given) is learned as OKLab colours in five
overlapping height bands, each frame pixel is matched to the nearest colour
of its own band and the neighbouring bands, the local mean chroma offset of
the pixels matched to the same colour is removed, and pixels still close to
their colour are pulled part of the way toward its chroma. Lightness (the
OKLab L channel) is never changed — it is carried through untouched.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from .color import oklab_to_rgb, rgb_to_oklab

# quantize_sequence (agent-sprite-forge): squared margin 4e-4 is dE 0.02 in
# OKLab, below one visible step. Here the margin is the dE itself.
HYSTERESIS_MARGIN = 0.02
ALPHA_BAND = (102, 153)        # alpha 0-255 in here is ambiguous: keep the previous frame's opacity
STILL_DE = 0.02                # flip counting: a source pixel that moved less than this (OKLab) is still

BANDS = 5                      # colour lock: height bands of the reference (feet to head), overlapping
BAND_OVERLAP = 0.5             # each band also learns from half a band above and below
MATCH = 0.12                   # a pixel this close (OKLab) to a reference colour is locked to it
SMOOTH_SHARE = 0.03            # local offset smoothing radius as a share of the body height
SNAP_RADIUS = 0.06             # per-pixel pull radius (OKLab)
SNAP_STRENGTH = 0.35           # chroma share pulled toward the reference colour at distance 0
CHROMA_GAIN = 0.02             # the lock may add at most max(0.02, half the pixel's own chroma) of chroma
REGION_PRIOR = 2.0             # px of zero offset mixed into every local average


def _frames(frames) -> list[np.ndarray]:
    out = [np.asarray(f.convert("RGBA")) if isinstance(f, Image.Image) else np.asarray(f) for f in frames]
    if not out:
        raise ValueError("a sequence needs at least one frame")
    if any(f.shape != out[0].shape for f in out):
        raise ValueError("all frames of a sequence must have the same size")
    return out


PALETTE_BIN_CAP = 16384        # palette learning: most colours the k-means core iterates over
_BIN_WIDTH = 0.02              # first OKLab histogram cell width tried by _binned_unique
_BIN_GROWTH = 1.5              # cell-width growth per retry until the cap is met


def _binned_unique(uniq: np.ndarray, counts: np.ndarray, cap: int):
    """Reduce unique colours to at most ``cap`` weighted points, deterministically.

    The points are grouped into OKLab histogram cells (the cell width starts
    at _BIN_WIDTH and grows by _BIN_GROWTH until the cap is met, so the loop
    always ends: at the widest cells only a handful of bins exist). Each cell
    is represented by the exact weighted centroid of its colours, weighted by
    their total count — jitter around one underlying colour, which is what
    makes generated frames carry nearly as many unique colours as pixels,
    collapses into a few cells, while the colour distribution the k-means
    sees keeps every colour's mass. No randomness anywhere: same input, same
    reduction, every run."""
    width = _BIN_WIDTH
    while True:
        cells, inverse = np.unique(np.floor(uniq / width).astype(np.int64), axis=0, return_inverse=True)
        if len(cells) <= cap or width >= 0.64:
            break
        width *= _BIN_GROWTH
    weights = np.zeros(len(cells), dtype=np.float64)
    np.add.at(weights, inverse, counts)
    sums = np.zeros((len(cells), 3), dtype=np.float64)
    np.add.at(sums, inverse, uniq * counts[:, None])
    return sums / weights[:, None], weights


def _kmeans_oklab(samples: np.ndarray, k: int, seed: int = 0, rounds: int = 24,
                  bin_above: int | None = None) -> np.ndarray:
    """Deterministic k-means++ in OKLab over (N, 3) float samples -> (k, 3) centres.

    Adapted in shape from forge_palette.build_palette (MIT, see the module
    docstring): k-means++ seeding from a seeded generator, then Lloyd rounds
    over the unique colours, weighted by how often each colour occurs.

    With ``bin_above`` set, a unique-colour count above it is first reduced
    to at most that many weighted points by _binned_unique: seeding and every
    Lloyd round form (unique x k) distance matrices, so the cost scales with
    the unique-colour count, and noisy frames carry ~1M of them (issue #990:
    244.7 s to learn 48 colours from 40 frames). Callers that need the exact
    computation leave it unset."""
    uniq, counts = np.unique(samples, axis=0, return_counts=True)
    if bin_above is not None and len(uniq) > bin_above:
        uniq, counts = _binned_unique(uniq, counts, bin_above)
    if len(uniq) <= k:
        return uniq.astype(np.float64)
    rng = np.random.default_rng(seed)
    centres = [uniq[int(rng.integers(len(uniq)))]]
    while len(centres) < k:  # k-means++ seeding, weighted by squared distance
        d = ((uniq[:, None, :] - np.array(centres)[None]) ** 2).sum(-1).min(axis=1)
        total = float((d * counts).sum())
        pick = int(rng.choice(len(uniq), p=(d * counts) / total)) if total > 0 else int(rng.integers(len(uniq)))
        centres.append(uniq[pick])
    centres = np.array(centres, dtype=np.float64)
    for _ in range(rounds):
        d = ((uniq[:, None, :] - centres[None]) ** 2).sum(-1)
        labels = d.argmin(axis=1)
        new = centres.copy()
        for i in range(k):
            sel = labels == i
            if sel.any():
                new[i] = np.average(uniq[sel], axis=0, weights=counts[sel])
        if np.allclose(new, centres):
            break
        centres = new
    return centres


def build_shared_palette(frames, colors: int, seed: int = 0, alpha_min: int = 16) -> list[tuple[int, int, int]]:
    """One palette for a whole sequence: OKLab k-means over every frame's opaque pixels."""
    if colors < 1:
        raise ValueError("colors must be at least 1")
    arrs = _frames(frames)
    px = np.concatenate([a[a[..., 3] >= alpha_min][:, :3] for a in arrs if (a[..., 3] >= alpha_min).any()])
    if len(px) == 0:
        raise ValueError("the frames have no visible pixels to learn a palette from")
    centres = _kmeans_oklab(rgb_to_oklab(px).astype(np.float64), colors, seed=seed,
                            bin_above=PALETTE_BIN_CAP)
    return [tuple(int(v) for v in c) for c in oklab_to_rgb(centres)]


def _nearest(lab: np.ndarray, pal_lab: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(index, distance) of the nearest palette colour for each (N, 3) OKLab point. Ties: lowest index.

    The squared distances are accumulated one channel at a time over (N, P)
    planes instead of one (N, P, 3) tensor: the per-element arithmetic (and
    the order the three channels are summed in) is unchanged, but the wide
    tensor's memory traffic was the measured hot spot of snap_sequence."""
    d = (lab[:, 0:1] - pal_lab[None, :, 0]) ** 2
    d += (lab[:, 1:2] - pal_lab[None, :, 1]) ** 2
    d += (lab[:, 2:3] - pal_lab[None, :, 2]) ** 2
    idx = d.argmin(axis=1)
    return idx, np.sqrt(d[np.arange(len(lab)), idx])


def _quantize_indices(arr: np.ndarray, pal_lab: np.ndarray, previous, margin: float,
                      alpha_min: int) -> tuple[np.ndarray, np.ndarray, dict]:
    """One frame's palette indices, holding the previous frame's where the margin allows.

    Returns (indices HxW int (-1 = not opaque), opaque HxW bool, stats, alpha-held mask,
    naive indices HxW int — the same frame quantized with no previous frame, captured
    before hysteresis moves anything so snap_sequence needs no separate naive pass).

    A pixel's nearest palette colour depends only on the pixel's own colour, so
    the OKLab conversion and the nearest search run once per distinct colour in
    the frame and the results are scattered back to the pixels; sprite frames
    repeat colours heavily. Every value scattered is the very value the
    per-pixel computation would have produced."""
    h, w = arr.shape[:2]
    alpha = arr[..., 3].astype(np.int32)
    opaque = alpha >= alpha_min
    rgb = arr[..., :3].reshape(-1, 3)
    packed = (rgb[:, 0].astype(np.int32) << 16) | (rgb[:, 1].astype(np.int32) << 8) | rgb[:, 2]
    uniq, inverse = np.unique(packed, return_inverse=True)
    uniq_rgb = np.stack([(uniq >> 16) & 255, (uniq >> 8) & 255, uniq & 255], axis=1).astype(np.uint8)
    lab_u = rgb_to_oklab(uniq_rgb).astype(np.float64)
    idx_u, dist_u = _nearest(lab_u, pal_lab)
    idx, dist = idx_u[inverse], dist_u[inverse]
    naive = np.where(opaque.reshape(-1), idx, -1).reshape(h, w)
    idx = idx.reshape(h, w)
    held = held_alpha = 0
    alpha_held = np.zeros((h, w), bool)
    if previous is not None:
        prev_idx, prev_opaque = previous
        cand = np.where(prev_opaque, prev_idx, idx)
        lab = lab_u[inverse]
        keep_dist = np.sqrt(((lab - pal_lab[cand.reshape(-1)]) ** 2).sum(-1)).reshape(h, w)
        keep = prev_opaque & (cand != idx) & (keep_dist <= dist.reshape(h, w) + margin)
        held = int((keep & opaque).sum())
        idx = np.where(keep, cand, idx)
        ambiguous = (alpha > ALPHA_BAND[0]) & (alpha < ALPHA_BAND[1])
        alpha_held = ambiguous & (prev_opaque != opaque)
        held_alpha = int(alpha_held.sum())
        opaque = np.where(ambiguous, prev_opaque, opaque)
    return np.where(opaque, idx, -1), opaque, {"held_px": held, "held_alpha_px": held_alpha}, alpha_held, naive


def flip_report(hyst_maps, naive_maps, sources, loop: bool) -> dict:
    """Flicker of hysteresis index maps vs naive per-frame maps, in plain counts.

    A flip is a pixel opaque in both frames of a pair whose palette index
    changed; a noise flip is a flip whose source colour barely moved (under
    STILL_DE in OKLab) — pure flicker, not a real change."""
    def count(maps):
        pairs = [(i - 1, i) for i in range(1, len(maps))]
        if loop and len(maps) > 2:
            pairs.append((len(maps) - 1, 0))
        flips = noise = 0
        for first, second in pairs:
            a, b = maps[first], maps[second]
            both = (a >= 0) & (b >= 0)
            changed = both & (a != b)
            flips += int(changed.sum())
            if not changed.any():
                continue
            # how far a changed pixel's source colour moved is only needed at
            # the changed positions — converting whole frames to OKLab here
            # cost more than the counting it fed
            pos = np.flatnonzero(changed)
            before = rgb_to_oklab(np.asarray(sources[first])[..., :3].reshape(-1, 3)[pos]).astype(np.float64)
            after = rgb_to_oklab(np.asarray(sources[second])[..., :3].reshape(-1, 3)[pos]).astype(np.float64)
            moved = np.sqrt(((after - before) ** 2).sum(-1))
            noise += int((moved < STILL_DE).sum())
        return flips, noise
    hf, hn = count(hyst_maps)
    nf, nn = count(naive_maps)
    return {"flips": hf, "flips_without_hysteresis": nf,
            "noise_flips": hn, "noise_flips_without_hysteresis": nn,
            "noise_flip_reduction": None if nn == 0 else round(1.0 - hn / nn, 4)}


def snap_sequence(frames, palette, margin: float = HYSTERESIS_MARGIN, mode: str = "loop",
                  alpha_min: int = 128) -> tuple[list[Image.Image], dict]:
    """Quantize a frame sequence to a shared palette with temporal hysteresis.

    `palette` is a list of RGB colours. `mode` is "loop" (seed frame 1 from
    the last frame), "pingpong" (seed frame 1 from frame 2) or "once" (no
    seeding). Returns (frames, stats): the stats say how many pixel-frame
    assignments were held and how the flip counts compare with plain
    per-frame quantizing of the same frames to the same palette."""
    if mode not in ("loop", "once", "pingpong"):
        raise ValueError("mode is 'loop', 'once' or 'pingpong'")
    if margin < 0:
        raise ValueError("margin must be 0 or more")
    if not palette:
        raise ValueError("a palette needs at least one colour")
    arrs = _frames(frames)
    pal_lab = rgb_to_oklab(np.array(palette, dtype=np.uint8)).astype(np.float64)

    def run(seed):
        maps, opaque_maps, held, held_alpha, alpha_masks, naive_maps = [], [], 0, 0, [], []
        previous = seed
        for arr in arrs:
            idx, opaque, st, alpha_held, naive_idx = _quantize_indices(arr, pal_lab, previous, margin, alpha_min)
            held += st["held_px"]
            held_alpha += st["held_alpha_px"]
            maps.append(idx)
            opaque_maps.append(opaque)
            alpha_masks.append(alpha_held)
            naive_maps.append(naive_idx)
            previous = (idx, opaque)
        return maps, opaque_maps, held, held_alpha, alpha_masks, naive_maps

    seed = None
    if len(arrs) > 1 and mode in ("loop", "pingpong"):
        warm_maps, warm_opaque, *_ = run(None)
        seed = (warm_maps[-1], warm_opaque[-1]) if mode == "loop" else (warm_maps[1], warm_opaque[1])
    maps, opaque_maps, held, held_alpha, alpha_masks, naive = run(seed)
    pal = np.array(palette, dtype=np.uint8)
    out = []
    for arr, idx, alpha_held in zip(arrs, maps, alpha_masks):
        res = arr.copy()
        solid = idx >= 0
        res[..., :3][solid] = pal[idx[solid]]
        # a pixel whose opacity the alpha band held takes that state fully (255 or 0);
        # every other pixel keeps its own alpha, like the per-picture snap
        res[..., 3] = np.where(alpha_held, np.where(solid, 255, 0), arr[..., 3]).astype(np.uint8)
        out.append(Image.fromarray(res, "RGBA"))
    stats = {"frames": len(arrs), "palette_size": len(palette), "margin": margin, "mode": mode,
             "held_px": held, "held_alpha_px": held_alpha,
             **flip_report(maps, naive, arrs, loop=(mode == "loop"))}
    return out, stats


# ---------------------------------------------------------------- colour lock

def body_rows(alpha: np.ndarray):
    """(top, feet) rows of the solid body (alpha >= 128; rows with at least 2 px), or None."""
    solid = np.asarray(alpha) >= 128
    counts = solid.sum(axis=1)
    rows = np.flatnonzero(counts >= 2)
    if rows.size == 0:
        rows = np.flatnonzero(counts > 0)
        if rows.size == 0:
            return None
    return float(rows[0]), float(rows[-1] + 1)


def _height_map(shape, rows) -> np.ndarray:
    """Per pixel row: 0 at the feet line, 1 at the top of the body (clipped to -0.2..1.2)."""
    top, feet = rows
    span = max(1.0, feet - top)
    y = np.arange(shape[0], dtype=np.float64) + 0.5
    return np.broadcast_to(np.clip((feet - y) / span, -0.2, 1.2)[:, None], shape)


def _band_of(height: np.ndarray) -> np.ndarray:
    return np.clip(np.floor(height * BANDS), 0, BANDS - 1).astype(np.int64)


def reference_colours(master: Image.Image, per_band: int = 12, seed: int = 0):
    """The reference's design colours per height band: (OKLab centres (K, 3), band per centre (K,)).

    Learned from the solid interior (alpha >= 250, one px in from the edge, so
    edge mixes with the backdrop do not count), each band also learning from
    half a band above and below. An opaque reference is refused: key it first.
    Adapted from colour_lock.master_colours (MIT, see the module docstring)."""
    arr = np.asarray(master.convert("RGBA"))
    alpha = arr[..., 3]
    if (alpha == 255).all():
        raise ValueError("the colour-lock reference has no transparency; pass a keyed picture (RGBA with clear pixels)")
    rows = body_rows(alpha)
    if rows is None:
        raise ValueError("the colour-lock reference is empty")
    solid = alpha >= 250
    interior = solid.copy()
    interior[1:] &= solid[:-1]
    interior[:-1] &= solid[1:]
    interior[:, 1:] &= solid[:, :-1]
    interior[:, :-1] &= solid[:, 1:]
    if interior.sum() < 64:
        interior = alpha >= 128
    heights = _height_map(alpha.shape, rows)
    labs, bands = [], []
    for band in range(BANDS):
        low, high = (band - BAND_OVERLAP) / BANDS, (band + 1 + BAND_OVERLAP) / BANDS
        if band == 0:
            low = -1.0
        if band == BANDS - 1:
            high = 2.0
        chosen = interior & (heights >= low) & (heights < high)
        samples = arr[..., :3][chosen]
        if len(samples) < 8:
            continue
        centres = _kmeans_oklab(rgb_to_oklab(samples).astype(np.float64), per_band, seed=seed)
        labs.append(centres)
        bands.append(np.full(len(centres), band, np.int64))
    if not labs:
        raise ValueError("the colour-lock reference has too few solid pixels")
    return np.concatenate(labs), np.concatenate(bands)


def _assign_banded(lab: np.ndarray, band: np.ndarray, ref_lab: np.ndarray, ref_band: np.ndarray):
    """Nearest reference colour among the pixel's band and the neighbouring bands."""
    best = np.zeros(len(lab), np.int64)
    best_d = np.full(len(lab), np.inf)
    for start in range(0, len(ref_lab), 16):
        block = ref_lab[start:start + 16]
        allowed = np.abs(ref_band[start:start + 16][None, :] - band[:, None]) <= 1
        distance = ((lab[:, None, :] - block[None]) ** 2).sum(-1)
        distance = np.where(allowed, distance, np.inf)
        index = distance.argmin(1)
        value = distance[np.arange(len(lab)), index]
        better = value < best_d
        best = np.where(better, index + start, best)
        best_d = np.where(better, value, best_d)
    return best, np.sqrt(best_d)


def _box_sum(values: np.ndarray, radius: int) -> np.ndarray:
    """Separable box sum over (2r+1)^2 windows with zero padding (numpy only).

    Adapted from colour_lock._box (MIT, see the module docstring)."""
    if radius <= 0:
        return values
    out = values
    for axis in (0, 1):
        padded = np.pad(out, [(radius + 1, radius) if a == axis else (0, 0) for a in range(out.ndim)])
        summed = np.cumsum(padded, axis=axis)
        size = out.shape[axis]
        upper = np.take(summed, np.arange(2 * radius + 1, 2 * radius + 1 + size), axis=axis)
        lower = np.take(summed, np.arange(0, size), axis=axis)
        out = upper - lower
    return out


def _region_offsets(shape, visible, index, membership, offset, radius) -> np.ndarray:
    """The local mean chroma offset of every visible pixel among the pixels matched to the same
    reference colour within `radius` px. Adapted from colour_lock._region_offsets (MIT)."""
    height, width = shape
    ys, xs = np.nonzero(visible)
    smooth = np.zeros((len(ys), 2))
    for colour in np.unique(index[membership > 0]):
        own = np.flatnonzero(index == colour)
        members = own[membership[own] > 0]
        y0, y1 = max(0, int(ys[members].min()) - radius), min(height, int(ys[members].max()) + radius + 1)
        x0, x1 = max(0, int(xs[members].min()) - radius), min(width, int(xs[members].max()) + radius + 1)
        weight = np.zeros((y1 - y0, x1 - x0))
        field = np.zeros((y1 - y0, x1 - x0, 2))
        weight[ys[members] - y0, xs[members] - x0] = membership[members]
        field[ys[members] - y0, xs[members] - x0] = offset[members] * membership[members, None]
        total, summed = _box_sum(weight, radius), _box_sum(field, radius)
        inside = own[(ys[own] >= y0) & (ys[own] < y1) & (xs[own] >= x0) & (xs[own] < x1)]
        at_y, at_x = ys[inside] - y0, xs[inside] - x0
        smooth[inside] = summed[at_y, at_x] / (total[at_y, at_x] + REGION_PRIOR)[:, None]
    return smooth


def lock_oklab(lab: np.ndarray, alpha: np.ndarray, ref_lab: np.ndarray, ref_band: np.ndarray,
               strength: float = 1.0):
    """One frame in OKLab: remove the local chroma drift; the L channel is returned untouched.

    Returns (lab, stats). This is the level at which "lightness never changes"
    is exact: lab[..., 0] out is the very array values that went in."""
    lab = lab.astype(np.float64).copy()
    visible = alpha > 0
    stats = {"matched": 0, "mean_shift": 0.0, "max_shift": 0.0}
    rows = body_rows(alpha)
    if rows is None or strength <= 0:
        return lab, stats
    heights = _height_map(alpha.shape, rows)
    points = lab[visible]
    index, distance = _assign_banded(points, _band_of(heights[visible]), ref_lab, ref_band)
    own = np.clip((MATCH - distance) / (0.4 * MATCH), 0.0, 1.0)
    membership = own * (alpha[visible] >= 128)
    offset = points[:, 1:] - ref_lab[index, 1:]
    smooth = _region_offsets(alpha.shape, visible, index, membership, offset,
                             max(1, int(round(SMOOTH_SHARE * (rows[1] - rows[0])))))
    shifted = points.copy()
    shifted[:, 1:] -= strength * own[:, None] * smooth
    after = np.sqrt(((shifted - ref_lab[index]) ** 2).sum(-1))
    pull = strength * SNAP_STRENGTH * np.clip(1.0 - after / SNAP_RADIUS, 0.0, 1.0)
    shifted[:, 1:] += pull[:, None] * (ref_lab[index, 1:] - shifted[:, 1:])
    chroma = np.sqrt((points[:, 1:] ** 2).sum(-1))
    gain = np.sqrt((shifted[:, 1:] ** 2).sum(-1)) - chroma
    allowed = np.maximum(CHROMA_GAIN, 0.5 * chroma)
    scale = np.where(gain > allowed, allowed / np.maximum(gain, 1e-12), 1.0)
    shifted[:, 1:] = points[:, 1:] + scale[:, None] * (shifted[:, 1:] - points[:, 1:])
    moved = np.sqrt(((shifted[:, 1:] - points[:, 1:]) ** 2).sum(-1))
    lab[visible] = shifted  # shifted[:, 0] is points[:, 0]: lightness carried through, never recomputed
    stats = {"matched": int((membership > 0).sum()),
             "mean_shift": float(moved.mean()) if moved.size else 0.0,
             "max_shift": float(moved.max()) if moved.size else 0.0}
    return lab, stats


def colour_lock(frames, master: Image.Image | None = None, strength: float = 1.0,
                per_band: int = 12) -> tuple[list[Image.Image], dict]:
    """Remove chroma drift from a frame sequence, banded by body height; lightness never changes.

    The reference colours come from `master`, or from the first frame when no
    master is given. Alpha is unchanged. Returns (frames, stats) with the
    mean/max chroma shift the lock applied, in OKLab units."""
    if not 0.0 <= float(strength) <= 1.0:
        raise ValueError("colour-lock strength must be 0..1")
    arrs = _frames(frames)
    ref = master if master is not None else Image.fromarray(arrs[0], "RGBA")
    ref_lab, ref_band = reference_colours(ref, per_band=per_band)
    out, per_frame = [], []
    for arr in arrs:
        lab, stats = lock_oklab(rgb_to_oklab(arr[..., :3]), arr[..., 3], ref_lab, ref_band, float(strength))
        per_frame.append(stats)
        res = arr.copy()
        visible = res[..., 3] > 0
        res[..., :3][visible] = oklab_to_rgb(lab[visible])
        out.append(Image.fromarray(res, "RGBA"))
    stats = {"frames": len(arrs), "reference_colours": int(len(ref_lab)), "strength": float(strength),
             "mean_shift": round(float(np.mean([s["mean_shift"] for s in per_frame])), 5),
             "max_shift": round(float(max(s["max_shift"] for s in per_frame)), 5),
             "matched_px": int(sum(s["matched"] for s in per_frame))}
    return out, stats
