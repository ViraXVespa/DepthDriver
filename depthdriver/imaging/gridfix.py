"""Grid recovery ("unfake"): rebuild true pixel art from a fake one.

Pictures that claim to be pixel art often are not: a model, a bad upscale or
JPEG damage leaves the implied pixels off-grid, non-integer or non-square in
size, drifting, and anti-aliased. This module finds the picture's real cell
grid and rebuilds it at its true native size — one true pixel per cell.

Detection is a consensus-first ensemble of three cheap, phase-invariant
detectors per axis (banded autocorrelation of the boundary profile,
boundary-distance run-length combs, and shift self-similarity). When at
least two agree on an axis, that answer is taken at once. On disagreement,
an arbitration pass scores every candidate by "distillability" — how well a
box-downscale to that grid, upscaled back with nearest neighbour, rebuilds
the picture — plus within-cell variance contrast and an agreement bonus,
with the hygiene rules the reference converged on: among candidates scoring
at least 0.78 of the best, the smallest step wins (this kills the 2x/0.5x
octave trap), a step larger than eight times the finest detail scale is
penalised, JPEG's own 8x8 lattice is detected differentially and notched
out, and cell counts under drift come from up to 8 windows with locally
re-estimated steps (gated, so clean pictures keep the plain count). Square
cells are never assumed: each axis is measured on its own, so a real
6.38 x 8.00 cell is found as-is.

Reconstruction is two-stage, so structure and colour stay separate:
(a) the picture is quantized by an adaptive k-means (K clamped to
[16, 48]) for structure only; (b) each cell votes, centre-weighted, over
the quantized labels; (c) each cell is coloured by the centre-weighted
mean of the ORIGINAL un-quantized pixels carrying the winning label — so
boundaries stay crisp, colours stay true, and rare one-pixel accents
survive. The result says, in plain words, how the grid was decided and
how confident that decision is.

Adapted from pixel-art-fixer (https://github.com/Retro-Diffusion/pixel-art-fixer),
MIT License, Copyright (c) 2026 Astropulse, LLC — see the notice in
`_NOTICE`. The reference's fused-spectral fourth voter and per-band cut
warping are not ported; the consensus path plus distillability arbitration
above is the whole detector here.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

_NOTICE = ("Portions adapted from pixel-art-fixer, MIT License, "
           "Copyright (c) 2026 Astropulse, LLC. Permission is hereby granted, free of charge, "
           "to any person obtaining a copy of this software and associated documentation files "
           "(the \"Software\"), to deal in the Software without restriction, subject to the "
           "conditions of the MIT License.")

MIN_STEP = 2.0
MAX_STEP = 32.0
SMALLEST_QUALIFIED = 0.78
AGREE_TOL = 0.03          # two steps agree when within 3% of each other
AGREE_BONUS = 0.25
VC_WEIGHT = 0.20
DETAIL_CAP_FACTOR = 8.0
MIN_SIDE = 16

NO_GRID = ("no pixel grid could be found in this picture — it does not look like "
           "pixel art drawn on a regular grid")


# ------------------------------------------------------------------ profiles

def _gray(rgba: np.ndarray) -> np.ndarray:
    """Luminance weighted by alpha, as float32 (clear pixels count as black)."""
    g = (0.299 * rgba[..., 0] + 0.587 * rgba[..., 1] + 0.114 * rgba[..., 2])
    if rgba.shape[2] == 4:
        g = g * (rgba[..., 3].astype(np.float32) / 255.0)
    return g.astype(np.float32)


def _profile(gray: np.ndarray, axis: int) -> np.ndarray:
    """Boundary energy per cut position along one axis.

    axis 1 measures vertical cuts (the x grid): profile[c] is the summed
    brightness step across the cut just before column c; profile[0] is 0."""
    d = np.abs(np.diff(gray, axis=axis))
    p = d.sum(axis=1 - axis)
    return np.concatenate([[0.0], p]).astype(np.float64)


def _acf(profile: np.ndarray) -> np.ndarray | None:
    """Normalised autocorrelation of the boundary profile (None when flat)."""
    p = profile - profile.mean()
    energy = float(p @ p)
    if energy <= 1e-9:
        return None
    n = len(p)
    f = np.fft.rfft(p, 2 * n)
    ac = np.fft.irfft(f * np.conj(f))[:n]
    return ac / ac[0]


def _interp(arr: np.ndarray, pos: float) -> float:
    if pos <= 0:
        return float(arr[0])
    if pos >= len(arr) - 1:
        return float(arr[-1])
    i = int(pos)
    return float(arr[i] * (1 - (pos - i)) + arr[i + 1] * (pos - i))


def _comb_curve(ac: np.ndarray, extent: int, max_step: float) -> tuple[np.ndarray, np.ndarray]:
    """Comb score of every candidate step: the mean autocorrelation at the
    step's multiples, with later multiples weighing less (a true period
    repeats; a divisor of it repeats too, so the curve alone is not the
    verdict — the hygiene rules in arbitration handle the octave trap)."""
    steps = np.arange(MIN_STEP, max_step + 1e-9, 0.05)
    scores = np.zeros(len(steps))
    for i, s in enumerate(steps):
        k_max = min(24, int(extent / s))
        if k_max < 1:
            continue
        w = 0.85 ** np.arange(k_max)
        vals = np.array([_interp(ac, k * s) for k in range(1, k_max + 1)])
        scores[i] = float((w * vals).sum() / w.sum())
    return steps, scores


def _parabolic(steps: np.ndarray, scores: np.ndarray, i: int) -> float:
    if 0 < i < len(scores) - 1:
        denom = scores[i - 1] - 2 * scores[i] + scores[i + 1]
        if abs(denom) > 1e-12:
            d = 0.5 * (scores[i - 1] - scores[i + 1]) / denom
            return float(steps[i] + np.clip(d, -1, 1) * (steps[1] - steps[0]))
    return float(steps[i])


# ------------------------------------------------------------------ detectors

def _detect_autocorr(profile: np.ndarray, extent: int, max_step: float):
    """Banded autocorrelation: the step whose comb best matches the boundary
    profile's autocorrelation. Returns (step, ranked candidate steps)."""
    ac = _acf(profile)
    if ac is None:
        return None, []
    steps, scores = _comb_curve(ac, extent, max_step)
    if scores.max() <= 0.02:
        return None, []
    order = np.argsort(-scores)
    ranked: list[float] = []
    for i in order:
        s = _parabolic(steps, scores, int(i))
        if all(abs(np.log(s / r)) > 0.05 for r in ranked):
            ranked.append(s)
        if len(ranked) >= 5:
            break
    return ranked[0], ranked


def _posterize(gray: np.ndarray) -> np.ndarray:
    """Snap brightness to coarse levels: anti-aliased and JPEG ramps become
    hard steps at the true boundaries, which is what the run-length and
    self-similarity checks read (the reference detectors quantize first
    for the same reason)."""
    return np.round(gray / 16.0) * 16.0


def _detect_runlength(profile: np.ndarray, max_step: float):
    """Boundary-distance combs: the distances between strong boundary peaks
    vote for the step; the winner is refined to the weighted mean of the
    distances that support it."""
    inner = profile[1:]
    if len(inner) < 4 or inner.max() <= 0:
        return None
    thr = 0.25 * float(np.percentile(inner, 95))
    peaks = [i for i in range(1, len(profile) - 1)
             if profile[i] > thr and profile[i] >= profile[i - 1] and profile[i] > profile[i + 1]]
    if len(peaks) < 3:
        return None
    diffs = np.diff(peaks).astype(np.float64)
    weights = np.array([min(profile[a], profile[b]) for a, b in zip(peaks, peaks[1:])])
    keep = (diffs >= MIN_STEP * 0.9) & (diffs <= max_step)
    if keep.sum() < 2:
        return None
    diffs, weights = diffs[keep], weights[keep]
    best_s, best_score = None, -1.0
    for s in np.unique(diffs):
        near = np.abs(diffs - s) <= 0.06 * s
        score = float(weights[near].sum())
        if score > best_score or (score == best_score and (best_s is None or s < best_s)):
            best_s, best_score = float(s), score
    near = np.abs(diffs - best_s) <= 0.06 * best_s
    return float((diffs[near] * weights[near]).sum() / weights[near].sum())


def _detect_selfsim(gray: np.ndarray, axis: int, extent: int, max_step: float):
    """Shift self-similarity: the picture's boundary map (where the colour
    steps are) repeats every cell, so shifting that map by one true cell
    lines it up with itself — the mean shift difference of the boundary map
    dips at the step and its multiples, and the comb over those dips picks
    the step. (The raw picture cannot be used: a one-cell shift maps each
    cell onto a different-coloured neighbour.)"""
    top = int(min(max_step, extent // 3))
    if top < 3:
        return None
    feat = np.abs(np.diff(gray, axis=axis))
    if feat.max() <= 1e-9:
        return None
    if axis == 1:
        d = np.array([np.abs(feat[:, s:] - feat[:, :-s]).mean() for s in range(1, top + 1)])
    else:
        d = np.array([np.abs(feat[s:, :] - feat[:-s, :]).mean() for s in range(1, top + 1)])
    steps = np.arange(MIN_STEP, top + 1e-9, 0.05)
    scores = np.zeros(len(steps))
    for i, s in enumerate(steps):
        k_max = min(16, int(top / s))
        if k_max < 1:
            continue
        w = 0.85 ** np.arange(k_max)
        vals = np.array([_interp(d, k * s - 1) for k in range(1, k_max + 1)])
        scores[i] = -float((w * vals).sum() / w.sum())
    i = int(np.argmax(scores))
    # multiples of the step dip just as deep; among near-best combs the
    # smallest step is the fundamental (the same hygiene as arbitration)
    qualified = [j for j in range(len(steps)) if scores[j] >= scores[i] - 0.05 * abs(scores[i])]
    step = _parabolic(steps, scores, min(qualified))
    if _interp(d, step - 1) > 0.7 * float(np.median(d)):  # no real dip at the step
        return None
    return step


# ------------------------------------------------------------------ arbitration helpers

def _comb_phase(profile: np.ndarray, step: float) -> tuple[float, float]:
    """(phase, strength): the grid offset whose cut positions carry the most
    boundary energy, by a sub-pixel comb sweep of the profile."""
    n = len(profile)
    if step < 1.5 or n < 3 * step:
        return 0.0, 0.0
    n_ph = max(8, int(round(step * 4)))
    phases = np.arange(n_ph) * (step / n_ph)
    ks = np.arange(0, int((n - 2) / step) + 1)
    pos = phases[:, None] + ks[None, :] * step
    valid = pos <= n - 2
    i0 = np.clip(pos.astype(int), 0, n - 2)
    f = pos - i0
    vals = profile[i0] * (1 - f) + profile[np.minimum(i0 + 1, n - 1)] * f
    resp = (vals * valid).sum(1) / np.maximum(valid.sum(1), 1)
    b = int(np.argmax(resp))
    strength = float(resp[b] / (resp.mean() + 1e-9))
    lo, hi = resp[(b - 1) % n_ph], resp[(b + 1) % n_ph]
    denom = lo - 2 * resp[b] + hi
    d = 0.5 * (lo - hi) / denom if abs(denom) > 1e-12 else 0.0
    ph = (phases[b] + np.clip(d, -1, 1) * (step / n_ph)) % step
    return float(ph), strength


class _Distill:
    """Distillability of one axis, from cumulative sums (adapted from
    pixel-art-fixer's reconsearch; MIT, see _NOTICE).

    The round trip box-downscale -> nearest-upscale rebuilds a picture
    exactly when the grid is right, and its L2 error is the total
    within-cell variance under that (step, phase) grid — computable from
    cumulative sums of I and I^2 without ever resizing. Cells here are one
    line tall along the perpendicular axis, so the score measures only
    this axis. Two numbers per step: the aligned error at the best phase,
    and the anti-phase error half a cell away. Their contrast is ~0 below
    the true step (any phase subdivides a cell) and peaks at it, while the
    aligned error itself jumps above the true step — together they kill
    both the half-step and double-step traps."""

    def __init__(self, gray: np.ndarray, axis: int):
        a = (gray if axis == 1 else gray.T).astype(np.float64)
        self.extent = a.shape[1]
        self.S = np.zeros((a.shape[0], self.extent + 1))
        np.cumsum(a, axis=1, out=self.S[:, 1:])
        self.Q = np.zeros((a.shape[0], self.extent + 1))
        np.cumsum(a * a, axis=1, out=self.Q[:, 1:])
        self.total2 = float(self.Q[:, -1].sum())
        self.t_sum = max(self.total2 - float((self.S[:, -1] ** 2).sum()) / self.extent, 1e-9)

    def _error(self, step: float, phases: np.ndarray) -> np.ndarray:
        """Within-cell variance (normalised) for each phase in `phases`."""
        extent = self.extent
        k = np.arange(-1, int(np.ceil(extent / step)) + 2)
        B = np.clip(phases[:, None] + step * k[None, :], 0.0, float(extent))
        widths = np.maximum(np.diff(B, axis=1), 1e-3)
        i0 = np.clip(np.floor(B), 0, extent - 1).astype(np.int64)
        f = (B - i0).astype(np.float64)
        g = self.S[:, i0.reshape(-1)] + (self.S[:, i0.reshape(-1) + 1] - self.S[:, i0.reshape(-1)]) * f.ravel()[None, :]
        g = g.reshape(self.S.shape[0], B.shape[0], B.shape[1])
        bs = np.diff(g, axis=2)
        en = (bs * bs / widths[None]).sum(axis=(0, 2))
        return np.maximum(self.total2 - en, 0.0) / self.t_sum

    def eval(self, step: float) -> tuple[float, float]:
        """(aligned error, anti-phase error) at `step`, each in [0, 1]."""
        n = int(np.clip(2.0 * step, 8, 32)) & ~1
        phases = np.arange(n) * (step / n)
        errs = self._error(step, phases)
        best = int(np.argmin(errs))
        anti = self._error(step, np.array([(phases[best] + step / 2.0) % step]))
        return float(errs[best]), float(anti[0])

    def trend(self, steps: np.ndarray) -> np.ndarray:
        """Running median of the aligned error over a coarse step grid: the
        misaligned-baseline error a candidate must beat."""
        eb = np.array([self.eval(float(s))[0] for s in steps])
        ls = np.log(steps)
        out = np.empty_like(eb)
        for i in range(len(steps)):
            out[i] = float(np.median(eb[np.abs(ls - ls[i]) <= 0.14]))
        return np.maximum(out, 1e-6)

    def score(self, eb: float, er: float, trend_e: float) -> float:
        """Anti-phase penalty x alignment advantage (the reference's _score):
        multiples of the true step have eb ~ trend and die on the second
        factor; subdivisions have er ~ eb and die on the first."""
        return max(er - eb, 0.0) * max(1.0 - eb / max(trend_e, 1e-9), 0.0)


def _jpeg_lattice(profile: np.ndarray, extent: int) -> bool:
    """JPEG's own 8x8 lattice, detected differentially: block boundaries put
    energy at multiples of 8, while real 4px art also puts energy at
    8k+4. Energy at 8k with (almost) none at 8k+4 means the 8s are JPEG's,
    not the art's."""
    if extent < 32:
        return False
    e0 = float(profile[8::8].mean()) if len(profile[8::8]) else 0.0
    e4 = float(profile[4::8].mean()) if len(profile[4::8]) else 0.0
    return e0 > 1.5 * float(profile.mean()) and e4 < 0.25 * e0


def _detail_cap(profile: np.ndarray) -> float:
    """A cell is flat inside, so the finest feature scale (the boundary
    profile autocorrelation's central-peak half width) caps the plausible
    step at eight times that scale."""
    ac = _acf(profile)
    if ac is None:
        return float("inf")
    for lag in range(1, min(len(ac), 64)):
        if ac[lag] < 0.30:
            return DETAIL_CAP_FACTOR * lag
    return DETAIL_CAP_FACTOR * 64.0


def _local_count(profile: np.ndarray, extent: int, s0: float) -> float:
    """Drift-aware cell count: split the axis into up to 8 windows, let each
    re-estimate its own step near `s0` from its own autocorrelation comb,
    and integrate width / local step. Gated: adopted only when it clearly
    disagrees with the uniform count, so clean pictures keep the plain
    count (ungated, window jitter cost the reference clean images)."""
    uniform = extent / s0
    nw = int(np.clip(extent / (14.0 * s0), 1, 8))
    if nw < 2 or uniform < 96:
        return uniform
    edges = np.linspace(0, extent, nw + 1).astype(int)
    total = 0.0
    for a, b in zip(edges[:-1], edges[1:]):
        seg = profile[a:b]
        ac = _acf(seg)
        if ac is None:
            total += (b - a) / s0
            continue
        scan = s0 * np.arange(0.85, 1.181, 0.01)
        scan = scan[(scan >= MIN_STEP) & (scan <= MAX_STEP)]
        if not len(scan):
            total += (b - a) / s0
            continue
        sc = np.array([np.mean([_interp(ac, k * s) for k in range(1, min(12, int((b - a) / s)) + 1)])
                       if int((b - a) / s) >= 1 else -1.0 for s in scan])
        s_glob = np.mean([_interp(ac, k * s0) for k in range(1, min(12, int((b - a) / s0)) + 1)])
        s_i = float(scan[int(np.argmax(sc))]) if sc.max() > max(1.6 * max(s_glob, 0.0), 0.02) else s0
        total += (b - a) / float(np.clip(s_i, 0.82 * s0, 1.2 * s0))
    return total if abs(total - uniform) >= 2.5 else uniform


def _agree_group(proposals: dict[str, float]) -> list[str]:
    """The largest set of detectors whose steps agree within AGREE_TOL."""
    names = list(proposals)
    best: list[str] = []
    for n1 in names:
        grp = [n2 for n2 in names if abs(np.log(proposals[n2] / proposals[n1])) <= np.log(1 + AGREE_TOL)]
        if len(grp) > len(best):
            best = grp
    return best


def _pick_axis(gray: np.ndarray, profile: np.ndarray, axis: int, extent: int):
    """One axis: (step, count, decided_by) where decided_by is "consensus"
    (two or more detectors agreed), "single" (only one detector found a
    step, so that check carried the axis through arbitration), or
    "arbitration" (detectors disagreed and the winner was scored).
    Raises ValueError when no detector finds a step."""
    max_step = float(min(MAX_STEP, extent / 4.0))
    if max_step < MIN_STEP:
        raise ValueError(NO_GRID)
    sharp = _posterize(gray)
    proposals: dict[str, float] = {}
    ac_step, ac_ranked = _detect_autocorr(profile, extent, max_step)
    if ac_step:
        proposals["autocorrelation"] = ac_step
    rl_step = _detect_runlength(_profile(sharp, axis), max_step)
    if rl_step:
        proposals["run-length combs"] = rl_step
    ss_step = _detect_selfsim(sharp, axis, extent, max_step)
    if ss_step:
        proposals["self-similarity"] = ss_step
    if not proposals:
        raise ValueError(NO_GRID)

    group = _agree_group(proposals)
    if len(group) >= 2:
        step = float(np.median([proposals[n] for n in group]))
        count = int(max(1, round(extent / step)))
        return extent / count, count, "consensus"

    # ---- arbitration: score every candidate, smallest qualified peak wins
    pool: list[float] = []
    for s in list(proposals.values()) + ac_ranked:
        if MIN_STEP <= s <= max_step and all(abs(np.log(s / p)) > 0.01 for p in pool):
            pool.append(float(s))
    if not pool:
        raise ValueError(NO_GRID)
    cap = _detail_cap(profile)
    jpeg = _jpeg_lattice(profile, extent)
    dist = _Distill(gray, axis)
    grid = np.exp(np.arange(np.log(1.6), np.log(max_step) + 1e-9, np.log(1.15)))
    trend = dist.trend(grid)
    # the distillability curve's own peaks join the pool: a candidate no
    # detector proposed can still win arbitration on its rebuild score
    gscore = np.array([dist.score(*dist.eval(float(s)), float(t)) for s, t in zip(grid, trend)])
    for i in range(len(grid)):
        if gscore[i] > 0 and gscore[i] >= gscore[max(0, i - 1)] and gscore[i] >= gscore[min(len(grid) - 1, i + 1)]:
            s = float(grid[i])
            if all(abs(np.log(s / p)) > 0.01 for p in pool):
                pool.append(s)
    raw = {}
    for s in pool:
        eb, er = dist.eval(s)
        trend_e = float(np.interp(np.log(s), np.log(grid), trend))
        agree = sum(1 for v in proposals.values() if abs(np.log(v / s)) <= np.log(1 + AGREE_TOL))
        raw[s] = (dist.score(eb, er, trend_e), max(er - eb, 0.0), agree)
    d_max = max(v[0] for v in raw.values()) + 1e-12
    vc_max = max(v[1] for v in raw.values()) + 1e-12
    scored = []
    for s in pool:
        dscore, contrast, agree = raw[s]
        sc = 0.6 * (dscore / d_max) + VC_WEIGHT * (contrast / vc_max) + AGREE_BONUS * max(0, agree - 1)
        if s > cap:
            sc *= 0.35                           # step incompatible with the finest detail
        if jpeg and abs(np.log(s / 8.0)) <= np.log(1 + AGREE_TOL):
            sc *= 0.35                           # the 8s are JPEG's blocks, not the art's cells
        scored.append((s, sc))
    best = max(sc for _s, sc in scored)
    step = min(s for s, sc in scored if sc >= SMALLEST_QUALIFIED * best)
    count_f = _local_count(profile, extent, step)
    count = int(max(1, round(count_f)))
    return extent / count, count, "single" if len(proposals) == 1 else "arbitration"


# ------------------------------------------------------------------ detect

def detect(im: Image.Image) -> dict:
    """The picture's real cell grid: {cols, rows, step_x, step_y, phase_x,
    phase_y, decided, confidence}.

    `decided` says in plain words how the grid was found ("the grid checks
    agreed" on the consensus path, or that the checks disagreed and the
    winner was scored by how well it rebuilds the picture); `confidence`
    is "high" when both axes were settled by consensus, "medium" when
    arbitration settled an axis, "low" when a single check carried an axis.
    Raises ValueError, in plain words, when no grid can be found."""
    rgba = np.asarray(im.convert("RGBA"))
    h, w = rgba.shape[:2]
    if min(h, w) < MIN_SIDE:
        raise ValueError(f"this picture is too small to recover a grid from (under {MIN_SIDE}px on a side)")
    gray = _gray(rgba)
    out: dict = {}
    decided_by = []
    for axis, extent, key in ((1, w, "x"), (0, h, "y")):
        profile = _profile(gray, axis)
        step, count, how = _pick_axis(gray, profile, axis, extent)
        phase, _strength = _comb_phase(profile, step)
        out[f"step_{key}"] = round(float(step), 3)
        out["cols" if key == "x" else "rows"] = int(count)
        out[f"phase_{key}"] = round(float(phase), 3)
        decided_by.append(how)
    if all(how == "consensus" for how in decided_by):
        out["decided"] = "the grid checks agreed"
        out["confidence"] = "high"
    elif any(how == "single" for how in decided_by):
        out["decided"] = ("only one grid check found a grid" if not any(how == "arbitration" for how in decided_by)
                          else "only one grid check found a grid on one axis; the other axis was settled "
                               "by scoring candidate grids by how well they rebuild the picture")
        out["confidence"] = "low"
    else:
        out["decided"] = ("the grid checks disagreed, so each candidate grid was scored "
                          "by how well it rebuilds the picture")
        out["confidence"] = "medium"
    return out


# ------------------------------------------------------------------ reconstruct

def _adaptive_k(rgba: np.ndarray, lo: int = 16, hi: int = 48, share: float = 0.003) -> int:
    """Structure-only colour count from the picture's complexity: count the
    coarse (4-bit) colour bins holding at least `share` of the opaque
    pixels — roughly how many meaningful regions the art has — clamped to
    [lo, hi]. (Adapted from pixel-art-fixer's adaptive_k; MIT, see _NOTICE.)"""
    rgb = rgba[:, :, :3].reshape(-1, 3).astype(np.int64)
    if rgba.shape[2] == 4:
        rgb = rgb[rgba[:, :, 3].reshape(-1) > 0]
    if len(rgb) == 0:
        return lo
    key = ((rgb[:, 0] >> 4) << 8) | ((rgb[:, 1] >> 4) << 4) | (rgb[:, 2] >> 4)
    cnt = np.bincount(key)
    k = int((cnt / cnt.sum() >= share).sum())
    return int(np.clip(k, lo, hi))


def _kmeans_labels(rgba: np.ndarray, k: int, seed: int = 42) -> np.ndarray:
    """k-means labels over the picture's RGB pixels (numpy Lloyd iterations
    with k-means++ seeding on a bounded sample; every pixel is then labelled
    by its nearest centre). Deterministic for a given picture."""
    h, w = rgba.shape[:2]
    rgb = rgba[:, :, :3].reshape(-1, 3).astype(np.float32)
    rng = np.random.default_rng(seed)
    sample = rgb if len(rgb) <= 60_000 else rgb[rng.choice(len(rgb), 60_000, replace=False)]
    uniq = np.unique(sample, axis=0)
    k = int(min(k, len(uniq)))
    if k <= 1:
        return np.zeros((h, w), np.int64)
    centers = [uniq[int(rng.integers(len(uniq)))]]
    while len(centers) < k:  # k-means++ seeding
        d2 = np.min(((sample[:, None, :] - np.array(centers)[None]) ** 2).sum(-1), axis=1)
        total = float(d2.sum())
        pick = int(rng.choice(len(sample))) if total <= 0 else int(rng.choice(len(sample), p=d2 / total))
        centers.append(sample[pick])
    centers = np.array(centers, dtype=np.float32)
    for _ in range(15):
        d = ((sample[:, None, :] - centers[None]) ** 2).sum(-1)
        lab = np.argmin(d, axis=1)
        new = centers.copy()
        for j in range(k):
            if (lab == j).any():
                new[j] = sample[lab == j].mean(axis=0)
        if np.allclose(new, centers):
            centers = new
            break
        centers = new
    labels = np.empty(len(rgb), np.int64)
    for s in range(0, len(rgb), 1 << 20):
        block = rgb[s:s + (1 << 20)]
        labels[s:s + len(block)] = np.argmin(((block[:, None, :] - centers[None]) ** 2).sum(-1), axis=1)
    return labels.reshape(h, w)


def two_stage_pack(rgba: np.ndarray, cols: int, rows: int, k_colors: int = 0) -> np.ndarray:
    """Two-stage reconstruction on a regular even grid of cols x rows.

    Stage 1 (structure): quantize adaptively and let each cell vote among
    the quantized labels, centre-weighted — a crisp placement decision.
    Stage 2 (colour): colour each cell from the ORIGINAL pixels carrying
    the winning label (centre-weighted mean of just those), so lines stay
    crisp AND colours stay true, with no palette clamping.
    (Adapted from pixel-art-fixer's two_stage_pack; MIT, see _NOTICE.)"""
    h, w = rgba.shape[:2]
    k = k_colors if k_colors > 0 else _adaptive_k(rgba)
    labels = _kmeans_labels(rgba, k)
    lab = labels.reshape(-1).astype(np.int64)
    k = int(lab.max()) + 1
    n = cols * rows
    rgb = rgba[:, :, :3].reshape(-1, 3).astype(np.float64) / 255.0
    ix = np.clip((np.arange(w) * cols) // w, 0, cols - 1)
    iy = np.clip((np.arange(h) * rows) // h, 0, rows - 1)
    cell = (iy[:, None] * cols + ix[None, :]).ravel()
    fx = (np.arange(w) + 0.5 - ix * (w / cols)) / (w / cols)
    fy = (np.arange(h) + 0.5 - iy * (h / rows)) / (h / rows)
    wx = 1.0 - 2.0 * np.abs(fx - 0.5)
    wy = 1.0 - 2.0 * np.abs(fy - 0.5)
    wgt = (wy[:, None] * wx[None, :]).ravel() + 1e-4
    comp = cell * k + lab
    wsum = np.bincount(comp, weights=wgt, minlength=n * k).reshape(n, k)
    win_label = np.argmax(wsum, axis=1)
    sel = lab == win_label[cell]
    wsel = wgt * sel
    denom = np.maximum(np.bincount(cell, weights=wsel, minlength=n), 1e-9)
    out = np.stack([np.bincount(cell, weights=rgb[:, c] * wsel, minlength=n)
                    for c in range(3)], 1) / denom[:, None]
    bad = np.bincount(cell, weights=sel.astype(float), minlength=n) < 0.5
    if bad.any():
        cnt = np.maximum(np.bincount(cell, minlength=n), 1)
        mean = np.stack([np.bincount(cell, weights=rgb[:, c], minlength=n)
                         for c in range(3)], 1) / cnt[:, None]
        out[bad] = mean[bad]
    low = np.clip(np.rint(out * 255), 0, 255).astype(np.uint8).reshape(rows, cols, 3)
    a = (rgba[:, :, 3].reshape(-1) > 127).astype(np.float64)
    cnt = np.maximum(np.bincount(cell, minlength=n), 1)
    mask = (np.bincount(cell, weights=a, minlength=n) / cnt > 0.5).reshape(rows, cols)
    return np.dstack([low, (mask * 255).astype(np.uint8)])


def recover(im: Image.Image, colors: int = 0) -> tuple[Image.Image, dict]:
    """Rebuild the picture at its true native size: (picture, grid report).

    The report is `detect`'s dict: cols, rows, step_x, step_y, how the grid
    was decided, and the confidence. `colors` overrides the adaptive
    structure-only colour count (clamped to [16, 48] when the picture has
    that many colours to separate)."""
    rgba = np.asarray(im.convert("RGBA"))
    info = detect(im)
    low = two_stage_pack(rgba, info["cols"], info["rows"], k_colors=colors)
    return Image.fromarray(low, "RGBA"), info
