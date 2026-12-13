"""Figure keying: cut a figure off a ground by the figure's own palette.

The flat keyers (`key.key_simple`, and a distance-from-ground seed of
any kind) key by distance to ONE colour. A figure whose own colours
sit inside that distance of the ground is eaten by its own key: the
black coat on a near-black ground whose pixels are identical to the
background's (findings log #15), and the strike key whose coat,
trousers and boots sat within the plum ground's fixed threshold and
came back as a fragment — obvious on sight, invisible to every
numeric check that ran before the view (#42c). Production survived
by hand-rolling a different extractor per key. This module is the
one DD step those extractors were standing in for, built on `key`'s
own helpers and the colour idiom the marker gate and anchors use:

* **Protection is a declaration.** The caller names the figure's
  colours (`protect`): a colour class name, a list of names, an HSV
  window, or an exact RGB colour with a tolerance — the marker
  gate's spec shapes, plus exact colours. A protected pixel is
  figure by declaration, even where it matches the ground exactly.
* **The silhouette is closed, then the exterior is flooded.** The
  seed of everything not-ground-or-protected is morphologically
  closed (the figure's outline, carried by its non-ground colours,
  becomes one contour), the canvas is padded with the ground colour
  first so a silhouette touching the edge cannot wall off the
  exterior (the #15 lesson), and whatever the border flood cannot
  reach is figure — holes inside the figure fill, the figure's own
  dark interior survives.
* **Or the figure is enclosed, not discriminated (the enclosure
  route, `enclose=True`).** A figure standing in scenery that wears
  the figure's own colours defeats every palette discriminator: the
  protected colour covers the ground too, or the not-ground seed
  keys the whole scenery band with the figure inside it (#1140).
  The enclosure route never asks a colour to separate figure from
  ground. The declared colours are LOCATORS — masses that occur
  only in the figure. Interior dark masses join the figure only
  where the locators vouch for them; the gathered masses close into
  the figure's outline-bounded region, and dark pixels enclosed in
  that region are figure while the same colours outside it stay
  scenery. Where no enclosure can be established, the route refuses
  by name rather than keying the scenery and calling it the figure.
  And because the completeness read grades an enclosure against
  the locators the gathering itself collected, the route audits
  the result against a locator-independent trace before reporting:
  each declared colour read as the hue family it belongs to, whose
  substantial masses in the extraction's own columns must not run
  far past the extraction's crown or sole — a narrow locator spec
  can gather inside one part of a figure (a dithered rendering
  spreads the trim across shades an exact-colour ball misses), and
  a fragment that holds all of its locators is otherwise
  indistinguishable from a whole figure (#1175).
* **Every extraction reports itself, and is checked.** The report
  carries the masses kept and dropped per component, and a
  completeness read against the source: how much of the protected
  palette the extraction kept, whether its crown and sole cover
  the protected colours' own extent, and whether the extracted
  silhouette's landmarks (the proportion gate's read) are
  plausible. The same read reports the other direction: the
  protected-colour share of the kept mass, and how much of that
  colour touches the frame border (ground-like) rather than sitting
  enclosed in the figure (#1226). Those numbers name a key that
  kept a backdrop; they do not themselves refuse it. A fragment
  fails the coverage, extent and landmark read in plain words, with
  the numbers — the check #42c's fragment never faced.

Beside the keyer, the two scene operations production hand-built
around it: `paint_out` (remove set dressing by colour class and
size, under a keep list — a held prop is never painted, and a prop
resting on the removed piece is restored above its tabletop row
instead of being swallowed with it, #42a/#46) and `composite_back`
(the inpaint seam remedy: inside a repainted box keep only the
intended silhouette from the edit, restore every other pixel from
the source, #45).

Pure Pillow + numpy, like the simple keyer: no OpenCV, no model.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import FIGURE_KEY_NOT_PROVEN, not_proven

from . import keyreg, markergate
from ._mask import components, dilate, erode, flood_border
from .imgio import hex_of

DEFAULT_TOL = 55.0          # Manhattan distance from the ground: not-ground above it (the plum keyer's seed)
DEFAULT_PROTECT_TOL = 30.0  # RGB distance for an exact-colour protection spec
MIN_COVERAGE = 0.98         # the completeness floor: share of the protected palette an extraction must keep
MIN_SEGMENT = 0.03          # each landmark segment's floor share of the figure's height
ENCLOSE_DARK_CEILING = 46   # enclosure route: a pixel is "dark" when its brightest channel is at most this (0-255) — the staged frames' figure darks sit under it, the lit scenery band above it
TRACE_HUE_HALF_SPAN = 22.5  # plausibility audit: an exact colour's hue family spans this many degrees either side of the colour's own hue
TRACE_REACH_MIN = 24        # plausibility audit: a family mass may reach this many px past the crown/sole freely…
TRACE_REACH_SHARE = 0.08    # …or this share of the frame height, whichever is larger, before the extraction reads as a fragment


# ------------------------------------------------------------------ colours

def _hsv(im: Image.Image) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(hue degrees, saturation share, value share) of an RGB image,
    the marker gate's read."""
    hsv = np.asarray(im.convert("RGB").convert("HSV")).astype(np.float32)
    return hsv[:, :, 0] * (360.0 / 255.0), hsv[:, :, 1] / 255.0, hsv[:, :, 2] / 255.0


def colour_mask(spec, rgb: np.ndarray, h: np.ndarray, s: np.ndarray,
                v: np.ndarray) -> np.ndarray:
    """The boolean mask of one colour spec: a class name or list of
    names, an HSV window {hue, sat, val} (the marker gate's shapes),
    or an exact colour {"rgb": [r, g, b], "tol": t} measured in RGB
    distance."""
    if isinstance(spec, dict) and "rgb" in spec:
        target = np.array(spec["rgb"], dtype=np.float32)
        tol = float(spec.get("tol", DEFAULT_PROTECT_TOL))
        d = np.sqrt(((rgb.astype(np.float32) - target) ** 2).sum(-1))
        return d <= tol
    return markergate._colour_mask(spec, h, s, v)


def _specs(protect) -> list:
    """A protect/keep argument as a list of specs. A bare string or
    dict is one spec; a list of strings is ONE spec (the marker
    gate's union of classes); any other list is a list of specs."""
    if protect is None:
        return []
    if isinstance(protect, (str, dict)):
        return [protect]
    items = list(protect)
    if items and all(isinstance(x, str) for x in items):
        return [items]
    return items


def protect_mask(im: Image.Image, protect) -> np.ndarray:
    """Every pixel wearing a protected colour, over the whole list."""
    specs = _specs(protect)
    out = np.zeros(im.size[::-1], dtype=bool)
    if not specs:
        return out
    rgb = np.asarray(im.convert("RGB"))
    h, s, v = _hsv(im)
    for spec in specs:
        out |= colour_mask(spec, rgb, h, s, v)
    return out


def detect_ground(rgb: np.ndarray) -> tuple[int, int, int]:
    """The ground colour: the median of the four corners (the
    production keyers' read)."""
    a = rgb.astype(int)
    corners = np.concatenate([a[:20, :20].reshape(-1, 3), a[:20, -20:].reshape(-1, 3),
                              a[-20:, :20].reshape(-1, 3), a[-20:, -20:].reshape(-1, 3)])
    return tuple(int(round(x)) for x in np.median(corners, axis=0))


def _close(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask
    return erode(dilate(mask, radius), radius)


def _box(lab: np.ndarray, i: int) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero(lab == i)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)


def _label(mask: np.ndarray):
    """8-connected labels of a bool mask by run-length union-find:
    (count, labels int32 H x W, areas, boxes) with areas and boxes
    (x0, y0, x1, y1) exclusive-ended, indexed by label, slot 0 the
    background. `_mask.components` falls back to a per-pixel Python
    flood when OpenCV is absent; the enclosure route labels full
    frames repeatedly, so it carries this vectorised labeller
    instead of paying that flood per call."""
    mask = mask.astype(bool)
    h, w = mask.shape
    left = np.zeros_like(mask)
    left[:, 1:] = mask[:, :-1]
    right = np.zeros_like(mask)
    right[:, :-1] = mask[:, 1:]
    starts = np.argwhere(mask & ~left)
    ends = np.argwhere(mask & ~right)
    n_runs = len(starts)
    labels = np.zeros((h, w), dtype=np.int32)
    if n_runs == 0:
        return 0, labels, [0], [None]
    run_y = starts[:, 0]
    run_x0 = starts[:, 1]
    run_x1 = ends[:, 1]
    parent = list(range(n_runs))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    # union runs on adjacent rows whose spans meet or overlap (8-way)
    row_first = {}
    for idx, y in enumerate(run_y):
        row_first.setdefault(int(y), idx)
    for idx in range(n_runs):
        y = int(run_y[idx])
        if y == 0 or (y - 1) not in row_first:
            continue
        lo = int(run_x0[idx]) - 1
        hi = int(run_x1[idx]) + 1
        j = row_first[y - 1]
        while j < n_runs and int(run_y[j]) == y - 1 and int(run_x0[j]) <= hi:
            if int(run_x1[j]) >= lo:
                pi, pj = find(idx), find(j)
                if pi != pj:
                    parent[pi] = pj
            j += 1
    roots = np.array([find(i) for i in range(n_runs)], dtype=np.int64)
    uniq, remap = np.unique(roots, return_inverse=True)
    run_lab = remap + 1
    count = int(len(uniq))
    for idx in range(n_runs):
        labels[int(run_y[idx]), int(run_x0[idx]):int(run_x1[idx]) + 1] = run_lab[idx]
    lengths = (run_x1 - run_x0 + 1).astype(np.int64)
    areas = [0] + [int(v) for v in np.bincount(run_lab, weights=lengths, minlength=count + 1)[1:]]
    boxes: list = [None] * (count + 1)
    x0a = np.full(count + 1, w, dtype=np.int64)
    y0a = np.full(count + 1, h, dtype=np.int64)
    x1a = np.zeros(count + 1, dtype=np.int64)
    y1a = np.zeros(count + 1, dtype=np.int64)
    np.minimum.at(x0a, run_lab, run_x0)
    np.minimum.at(y0a, run_lab, run_y)
    np.maximum.at(x1a, run_lab, run_x1 + 1)
    np.maximum.at(y1a, run_lab, run_y + 1)
    for i in range(1, count + 1):
        boxes[i] = (int(x0a[i]), int(y0a[i]), int(x1a[i]), int(y1a[i]))
    return count, labels, areas, boxes


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """The mask plus every pocket of its complement that cannot
    reach the border (the classic route's flood, on `_label`)."""
    if not mask.any():
        return mask
    n, lab, _areas, _boxes = _label(~mask)
    if n == 0:
        return mask
    edge = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    exterior = {int(v) for v in np.unique(edge) if v}
    holes = ~mask & ~np.isin(lab, list(exterior)) if exterior else ~mask
    return mask | holes


def _dilate_sq(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square (Chebyshev) dilation by shift-and-OR: PIL's rank filter
    (what `_mask.dilate` rides on) costs seconds at the enclosure
    route's radii on a full frame; the separable shift form is the
    same square, at numpy speed."""
    if radius <= 0:
        return mask.astype(bool)
    out = mask.astype(bool)
    for axis in (1, 0):
        src = out
        acc = src.copy()
        for shift in range(1, radius + 1):
            lo = [slice(None), slice(None)]
            hi = [slice(None), slice(None)]
            lo[axis] = slice(shift, None)
            hi[axis] = slice(None, -shift)
            acc[tuple(lo)] |= src[tuple(hi)]
            acc[tuple(hi)] |= src[tuple(lo)]
        out = acc
    return out


def _erode_sq(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square erosion, outside the picture counting as empty (the
    `_mask.erode` contract), by shift-and-AND."""
    if radius <= 0:
        return mask.astype(bool)
    out = mask.astype(bool)
    for axis in (1, 0):
        acc = out
        for shift in range(1, radius + 1):
            lo = [slice(None), slice(None)]
            hi = [slice(None), slice(None)]
            lo[axis] = slice(shift, None)
            hi[axis] = slice(None, -shift)
            nxt = acc.copy()
            nxt[tuple(lo)] &= out[tuple(hi)]
            nxt[tuple(hi)] &= out[tuple(lo)]
            edge = [slice(None), slice(None)]
            edge[axis] = slice(None, shift)
            nxt[tuple(edge)] = False
            edge[axis] = slice(-shift, None)
            nxt[tuple(edge)] = False
            acc = nxt
        out = acc
    return out


def _close_sq(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask.astype(bool)
    return _erode_sq(_dilate_sq(mask, radius), radius)


# ------------------------------------------------------------------ the completeness read

def protect_record(protect) -> dict:
    """The protect spec a verdict can carry (issue #1225).

    An empty spec is named unprotected, with nothing declared. A
    declared spec is carried as the caller gave it, so a later read
    can tell an unprotected keying from a protected one.
    """
    if not _specs(protect):
        return {"declared": [], "unprotected": True}
    if isinstance(protect, (str, dict)):
        declared = protect
    else:
        declared = list(protect)
    return {"declared": declared, "unprotected": False}


def kept_composition(figure: np.ndarray, prot: np.ndarray) -> dict:
    """The kept mass's protected-colour composition (issue #1226).

    Coverage says how much of the protected palette was kept. This
    says the other way: how much of the kept mass is a protected
    colour, and how much of that colour touches the frame border
    through other protected kept pixels (ground-like) rather than
    sitting enclosed inside the figure. Shares are None when there
    is nothing to divide. The numbers are a report; they do not
    themselves refuse a key.
    """
    figure = np.asarray(figure, dtype=bool)
    prot = np.asarray(prot, dtype=bool)
    kept_prot = figure & prot
    figure_px = int(figure.sum())
    kept_px = int(kept_prot.sum())
    out = {
        "protected_kept_px": kept_px,
        "protected_kept_share": round(kept_px / figure_px, 4) if figure_px else None,
        "protected_border_px": None,
        "protected_enclosed_px": None,
        "protected_border_share": None,
        "protected_enclosed_share": None,
    }
    if not kept_px:
        return out
    border = flood_border(kept_prot)
    border_px = int((kept_prot & border).sum())
    enclosed_px = kept_px - border_px
    out["protected_border_px"] = border_px
    out["protected_enclosed_px"] = enclosed_px
    out["protected_border_share"] = round(border_px / kept_px, 4)
    out["protected_enclosed_share"] = round(enclosed_px / kept_px, 4)
    return out


_UNMEASURED_COMPOSITION = {
    "protected_kept_px": None,
    "protected_kept_share": None,
    "protected_border_px": None,
    "protected_enclosed_px": None,
    "protected_border_share": None,
    "protected_enclosed_share": None,
}


def check_extraction(source: Image.Image, sprite: Image.Image, protect=(), *,
                     min_coverage: float = MIN_COVERAGE,
                     min_segment: float = MIN_SEGMENT,
                     protect_px: np.ndarray | None = None) -> dict:
    """The completeness read: an extraction (same frame as the
    source) measured against the source it came from. Returns
    {ok, problems, measurements}: how much of the protected palette
    the extraction kept, whether its crown and sole cover the
    protected colours' extent, and whether its landmarks are
    plausible. This is the check a fragment fails. The measurements
    also name the kept mass's composition: the protected-colour
    share of the pixels kept, and how much of that colour touches
    the frame border rather than sitting enclosed in the figure
    (issue #1226). Those numbers report a backdrop kept with the
    figure; they do not themselves fail it.

    `protect_px` grades against a caller-supplied protected-pixel
    mask instead of the `protect` specs' mask — the enclosure route
    grades against the locator pixels its winning cluster gathered,
    since the declared colours may also occur in the scenery (a pale
    brick wearing the skin spec is not figure, and an extraction
    that rightly leaves it out must not fail for dropping it)."""
    src = source.convert("RGB")
    spr = sprite.convert("RGBA")
    alpha = np.asarray(spr)[:, :, 3]
    figure = alpha >= 128
    h_frame = figure.shape[0]
    problems: list[str] = []
    record = protect_record(protect)
    meas: dict = {"figure_px": int(figure.sum()), "protect": record}
    prot = (np.asarray(protect_px, dtype=bool) if protect_px is not None
            else protect_mask(src, protect))
    meas["protected_px"] = int(prot.sum())
    if record["unprotected"] and protect_px is None:
        # No spec and no gathered mask: coverage was not measured.
        # Name that, instead of leaving the field off a plain pass.
        meas["protected_coverage"] = None
        meas.update(_UNMEASURED_COMPOSITION)
    elif prot.any():
        kept = int((figure & prot).sum())
        coverage = kept / int(prot.sum())
        meas["protected_coverage"] = round(coverage, 4)
        if coverage < min_coverage:
            problems.append(
                f"the extraction keeps {coverage * 100:.1f}% of the protected colours, "
                f"the floor is {min_coverage * 100:.0f}% — protected figure pixels were keyed away")
        # the protected colours' own extent, from their substantial masses
        n, lab, areas, _touch = components(prot)
        big = [i for i in range(1, n + 1) if areas[i] >= max(16, 0.01 * int(prot.sum()))]
        if big:
            rows = np.nonzero(np.isin(lab, big).any(axis=1))[0]
            p_top, p_bot = int(rows.min()), int(rows.max())
            meas["protected_rows"] = [p_top, p_bot]
            if figure.any():
                frows = np.nonzero(figure.any(axis=1))[0]
                f_top, f_bot = int(frows.min()), int(frows.max())
                meas["figure_rows"] = [f_top, f_bot]
                slack = max(2, round(0.01 * h_frame))
                if f_top > p_top + slack:
                    problems.append(
                        f"the extraction starts at row {f_top}, {f_top - p_top} px below the "
                        f"protected colours' top row {p_top} — the figure's top is missing")
                if f_bot < p_bot - slack:
                    problems.append(
                        f"the extraction ends at row {f_bot}, {p_bot - f_bot} px above the "
                        f"protected colours' bottom row {p_bot} — the figure's lower part is missing")
        meas.update(kept_composition(figure, prot))
    else:
        # A declared spec that matches nothing is still measured:
        # the kept mass holds none of it.
        meas.update(kept_composition(figure, prot))
    lm = keyreg.landmarks(spr)
    meas["landmarks"] = lm
    if lm is None:
        problems.append("the extraction holds no silhouette to read landmarks from")
    else:
        for name in ("head_share", "torso_share", "leg_share"):
            if lm[name] < min_segment:
                problems.append(
                    f"the extracted silhouette's {name.split('_')[0]} segment is "
                    f"{lm[name] * 100:.1f}% of its height, under the {min_segment * 100:.0f}% "
                    "floor — the silhouette does not read as a whole figure")
    return {"ok": not problems, "problems": problems, "measurements": meas}


# ------------------------------------------------------------------ the enclosure route

def _rgb_hsv(r: int, g: int, b: int) -> tuple[float, float, float]:
    """(hue degrees, saturation share, value share) of one RGB
    colour, the marker gate's HSV read of a single pixel."""
    mx, mn = max(r, g, b), min(r, g, b)
    v = mx / 255.0
    s = 0.0 if mx == 0 else (mx - mn) / mx
    if mx == mn:
        return 0.0, s, v
    d = float(mx - mn)
    if mx == r:
        hue = (60.0 * ((g - b) / d)) % 360.0
    elif mx == g:
        hue = 60.0 * ((b - r) / d) + 120.0
    else:
        hue = 60.0 * ((r - g) / d) + 240.0
    return hue, s, v


def _trace_mask(src: Image.Image, protect) -> np.ndarray:
    """The declared colours read as the families they belong to,
    independent of what the enclosure gathered: a colour class or
    an HSV window already is a family and reads as declared; an
    exact colour widens to the window around its own hue (hue ±
    TRACE_HUE_HALF_SPAN, saturation at least max(0.30, half the
    colour's own), value at least max(0.15, 0.35× its own)),
    unioned with the exact mask itself. A dithered rendering
    spreads a figure's trim across the shades of one hue family
    while an exact-colour ball covers a few of them; the family is
    the trace the whole figure leaves."""
    rgb = np.asarray(src.convert("RGB"))
    h, s, v = _hsv(src)
    out = np.zeros(rgb.shape[:2], dtype=bool)
    for spec in _specs(protect):
        if isinstance(spec, dict) and "rgb" in spec:
            r, g, b = (int(c) for c in spec["rgb"])
            hue, sat, val = _rgb_hsv(r, g, b)
            lo, hi = hue - TRACE_HUE_HALF_SPAN, hue + TRACE_HUE_HALF_SPAN
            if lo < 0.0:
                spans = [[lo + 360.0, 360.0], [0.0, hi]]
            elif hi >= 360.0:
                spans = [[lo, 360.0], [0.0, hi - 360.0]]
            else:
                spans = [[lo, hi]]
            window = {"hue": spans,
                      "sat": [max(0.30, 0.5 * sat), 1.0],
                      "val": [max(0.15, 0.35 * val), 1.0]}
            out |= markergate._colour_mask(window, h, s, v)
            out |= colour_mask(spec, rgb, h, s, v)
        else:
            out |= colour_mask(spec, rgb, h, s, v)
    return out


def _plausibility_audit(src: Image.Image, figure: np.ndarray, protect) -> tuple[list, dict]:
    """The enclosure's locator-independent audit (#1175): the
    declared colours' hue-family trace, read in the extraction's
    own columns, against the extraction's crown and sole. Returns
    (problems, measurements). The completeness read grades an
    enclosure against the locators the gathering collected; where
    a narrow spec gathered inside one part of the figure, that
    read passes a fragment by construction. The trace is not the
    gathering's to shape: if the family's substantial masses (at
    least max(16 px, 1% of the trace in the columns)) run far past
    the extraction's crown or sole — more than max(TRACE_REACH_MIN,
    TRACE_REACH_SHARE of the frame height) — the enclosure stopped
    at a part of the figure the colours trace, or gathered a
    different mass than that figure, and the extraction is named a
    fragment with both extents. A trace that never enters the
    columns, or reaches no further than the extraction, says
    nothing and passes silently."""
    problems: list[str] = []
    meas: dict = {}
    if not figure.any():
        return problems, meas
    h_frame = figure.shape[0]
    ys, xs = np.nonzero(figure)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crown, sole = int(ys.min()), int(ys.max())
    trace = _trace_mask(src, protect)
    band = np.zeros_like(trace)
    band[:, x0:x1] = trace[:, x0:x1]
    total = int(band.sum())
    meas["trace_px"] = total
    limit = max(TRACE_REACH_MIN, round(TRACE_REACH_SHARE * h_frame))
    meas["trace_limit_px"] = int(limit)
    reach_above = reach_below = 0
    reach_above_row = reach_below_row = None
    if total:
        floor = max(16, round(0.01 * total))
        _n, lab, areas, boxes = _label(band)
        for i in range(1, len(areas)):
            if areas[i] < floor:
                continue
            b = boxes[i]
            if b[1] < crown and crown - b[1] > reach_above:
                reach_above, reach_above_row = crown - b[1], b[1]
            if b[3] - 1 > sole and (b[3] - 1) - sole > reach_below:
                reach_below, reach_below_row = (b[3] - 1) - sole, b[3] - 1
    meas["trace_reach_above_px"] = int(reach_above)
    meas["trace_reach_below_px"] = int(reach_below)
    if reach_above > limit:
        problems.append(
            f"the declared colours' hue family continues {reach_above} px above the "
            f"extraction's crown (row {reach_above_row} against the crown's {crown}; the "
            f"allowance is {limit} px) in the extraction's own columns — the enclosure "
            "stopped below the top of the figure the colours trace, or gathered a "
            "different mass than that figure")
    if reach_below > limit:
        problems.append(
            f"the declared colours' hue family continues {reach_below} px below the "
            f"extraction's sole (row {reach_below_row} against the sole's {sole}; the "
            f"allowance is {limit} px) in the extraction's own columns — the enclosure "
            "stopped above the bottom of the figure the colours trace, or gathered a "
            "different mass than that figure")
    return problems, meas


def _box_gap(a: tuple, b: tuple) -> int:
    """The clear space between two exclusive-ended boxes (0 when
    they touch or overlap), Chebyshev over the two axes."""
    return max(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3]))


def _enclosure_attempt(rgb: np.ndarray, loc: np.ndarray, *, dark_ceiling: int,
                       bridge: int, close_r: int, with_dark: bool):
    """One enclosure attempt over a frame. Returns (figure, cluster_loc,
    kept, dropped, info): the carved figure mask, the winning cluster's
    locator pixels (the completeness read grades against these), the
    final figure's component rows and the carved-away rows, and the
    enclosure diagnostics. Raises ValueError, naming the reason, where
    no enclosure can be established.

    The node set: locator masses (components of the declared colours),
    interior masses of the dark-or-locator mask (a hat whose exact
    colours run out to the border network still stands as one mass
    here), and — on the full tier — interior masses of single dark
    colours (a coat told from the scenery that shares its colour
    class, because this colour's mass here is bounded). A non-locator
    mass joins only where the locators vouch for it: locator pixels
    inside it, or at least two locator masses gathered around it. An
    unvouched dark mass is scenery, however close it sits."""
    h, w = rgb.shape[:2]
    frame_px = h * w
    locator_min = max(8, round(0.000013 * frame_px))
    mass_min = max(48, round(0.00033 * frame_px))
    comp_min = max(24, round(0.00013 * frame_px))
    locator_floor = max(24, round(0.0001 * frame_px))
    dark = rgb.max(axis=2) <= dark_ceiling
    body = dark | loc

    nodes: list[dict] = []

    def add_nodes(lab: np.ndarray, areas: list, boxes: list, kind: str, floor: int):
        edge = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        touching = {int(v) for v in np.unique(edge) if v}
        for i in range(1, len(areas)):
            if areas[i] < floor or i in touching:
                continue
            box = boxes[i]
            if (kind == "locator" and box[2] - box[0] > 0.62 * w
                    and box[3] - box[1] < 0.05 * h):
                continue  # a ruled line wearing a locator colour, not a mass
            if kind == "locator":
                loc_px = int(areas[i])
            else:
                crop = lab[box[1]:box[3], box[0]:box[2]] == i
                loc_px = int((crop & loc[box[1]:box[3], box[0]:box[2]]).sum())
            nodes.append({"lab": lab, "id": i, "box": box, "kind": kind,
                          "px": int(areas[i]), "loc_px": loc_px})

    _n, lab_loc, areas_loc, boxes_loc = _label(loc)
    add_nodes(lab_loc, areas_loc, boxes_loc, "locator", locator_min)
    locator_boxes = [boxes_loc[i] for i in range(1, len(areas_loc))
                     if areas_loc[i] >= locator_min]
    _n, lab_body, areas_body, boxes_body = _label(body)
    add_nodes(lab_body, areas_body, boxes_body, "mass", mass_min)
    if with_dark:
        packed = (rgb[:, :, 0].astype(np.int64) << 16) | (rgb[:, :, 1].astype(np.int64) << 8) \
            | rgb[:, :, 2].astype(np.int64)
        ids, counts = np.unique(packed[dark], return_counts=True)
        for colour in ids[counts >= comp_min]:
            cmask = (packed == colour) & dark
            ys, xs = np.nonzero(cmask)
            y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
            # a colour the locators nowhere vouch for cannot join the
            # figure (the support rule below would drop its masses
            # anyway) — skip its labelling entirely; a dithered scene
            # carries hundreds of dark colours, few of them the figure's
            cbox = (x0, y0, x1 + 1, y1 + 1)
            if not (cmask & loc).any() and sum(
                    1 for lb in locator_boxes if _box_gap(cbox, lb) <= bridge) < 2:
                continue
            _cn, clab, careas, cboxes = _label(cmask[y0:y1 + 1, x0:x1 + 1])
            if _cn == 0:
                continue
            full = np.zeros((h, w), dtype=np.int32)
            full[y0:y1 + 1, x0:x1 + 1] = clab
            boxes_full = [None] + [(b[0] + x0, b[1] + y0, b[2] + x0, b[3] + y0)
                                   for b in cboxes[1:]]
            add_nodes(full, careas, boxes_full, "dark", comp_min)

    locator_nodes = [nd for nd in nodes if nd["kind"] == "locator"]
    if not locator_nodes:
        raise ValueError(
            "enclosure refused: the declared colours form no locator mass of "
            f"{locator_min} px or more — nothing on the frame is declared-only-in-the-figure "
            "at a size the route can anchor to; declare the figure's distinctive colours "
            "(a colour class, an HSV window, or exact colours it alone wears)")

    def vouched(nd: dict) -> bool:
        if nd["kind"] == "locator" or nd["loc_px"] >= 1:
            return True
        near = sum(1 for ln in locator_nodes if _box_gap(nd["box"], ln["box"]) <= bridge)
        return near >= 2

    nodes = [nd for nd in nodes if vouched(nd)]

    parent = list(range(len(nodes)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            if _box_gap(nodes[i]["box"], nodes[j]["box"]) <= bridge:
                pi, pj = find(i), find(j)
                if pi != pj:
                    parent[pi] = pj
    clusters: dict[int, list[int]] = {}
    for i in range(len(nodes)):
        clusters.setdefault(find(i), []).append(i)

    def cluster_loc_px(idxs: list[int]) -> int:
        return sum(nodes[i]["px"] for i in idxs if nodes[i]["kind"] == "locator")

    best = max(clusters.values(), key=cluster_loc_px)
    best_loc = cluster_loc_px(best)
    if best_loc < locator_floor:
        raise ValueError(
            f"enclosure refused: the declared colours gather at most {best_loc} px into one "
            f"place, under the {locator_floor} px an enclosure needs to anchor to — the "
            "locators do not trace one figure on this frame (they may be scattered scenery "
            "wearing the declared colours, or the figure's distinctive colours are other "
            "than declared)")

    region = np.zeros((h, w), dtype=bool)
    cluster_loc = np.zeros((h, w), dtype=bool)
    vouched_top = None
    for i in best:
        nd = nodes[i]
        m = nd["lab"] == nd["id"]
        region |= m
        if nd["kind"] == "locator":
            cluster_loc |= m
        if nd["loc_px"] >= 1 or nd["kind"] == "locator":
            vouched_top = nd["box"][1] if vouched_top is None else min(vouched_top, nd["box"][1])
    blob = _fill_holes(_close_sq(region, close_r))
    carved = _fill_holes(blob & body)
    _n, flab, fareas, fboxes = _label(carved)
    keep_ids = {int(v) for v in np.unique(flab[cluster_loc]) if v}
    kept, dropped = [], []
    figure = np.zeros((h, w), dtype=bool)
    for i in range(1, len(fareas)):
        row = {"px": int(fareas[i]), "box": list(fboxes[i])}
        if i in keep_ids:
            kept.append(row)
            figure |= flab == i
        else:
            dropped.append(row)
    info = {"nodes": len(nodes), "cluster_nodes": len(best),
            "cluster_locator_px": int(best_loc),
            "vouched_top": vouched_top, "tier": "full" if with_dark else "plain"}
    return figure, cluster_loc, kept, dropped, info


def _key_figure_enclosed(src: Image.Image, rgb: np.ndarray, protect, *,
                         dark_ceiling: int, bridge: int | None,
                         enclose_close: int | None) -> tuple[Image.Image, dict]:
    """The enclosure route of `key_figure`: see its docstring."""
    h, w = rgb.shape[:2]
    if not _specs(protect):
        raise ValueError(
            "enclosure refused: no locator colours declared — the enclosure route keys by "
            "the figure's distinctive colours used as locators; declare them in the "
            "protect spec (a colour class, an HSV window, or exact colours the figure "
            "alone wears)")
    loc = protect_mask(src, protect)
    if not loc.any():
        raise ValueError(
            "enclosure refused: the declared locator colours match no pixel of the frame — "
            "they cannot locate a figure that is not wearing them")
    if int(loc.sum()) > 0.5 * h * w:
        raise ValueError(
            f"enclosure refused: the declared locator colours cover "
            f"{int(loc.sum()) / (h * w) * 100:.0f}% of the frame — a colour that is "
            "everywhere locates nothing; declare colours the figure alone wears")
    if bridge is None:
        bridge = max(24, round(0.055 * min(h, w)))
    if enclose_close is None:
        enclose_close = max(2, round(0.022 * min(h, w)))
    crown_limit = max(24, round(0.12 * h))

    figure, cluster_loc, kept, dropped, info = _enclosure_attempt(
        rgb, loc, dark_ceiling=dark_ceiling, bridge=bridge,
        close_r=enclose_close, with_dark=True)
    ys = np.nonzero(figure.any(axis=1))[0]
    fig_top = int(ys.min()) if len(ys) else None
    overshoot = (info["vouched_top"] - fig_top) if fig_top is not None \
        and info["vouched_top"] is not None else 0
    info["crown_overshoot_px"] = int(overshoot)
    if overshoot > crown_limit:
        # The full tier's dark masses reached far above the highest
        # vouched mass: the closure has taken in scenery above the
        # figure (a cave slab over the crown is the staged frames'
        # case). Retry on the plain tier — locators and bounded
        # masses only — and refuse if it reaches the same way.
        try:
            figure2, cluster_loc2, kept2, dropped2, info2 = _enclosure_attempt(
                rgb, loc, dark_ceiling=dark_ceiling, bridge=bridge,
                close_r=enclose_close, with_dark=False)
        except ValueError:
            figure2 = None
        if figure2 is not None:
            ys2 = np.nonzero(figure2.any(axis=1))[0]
            top2 = int(ys2.min()) if len(ys2) else None
            over2 = (info2["vouched_top"] - top2) if top2 is not None \
                and info2["vouched_top"] is not None else 0
            info2["crown_overshoot_px"] = int(over2)
            if over2 <= crown_limit:
                figure, cluster_loc, kept, dropped, info = figure2, cluster_loc2, kept2, dropped2, info2
                overshoot = over2
        if overshoot > crown_limit:
            raise ValueError(
                f"enclosure refused: the closure reaches {overshoot} px above the highest "
                f"mass the locators vouch for (the allowance is {crown_limit} px) — it has "
                "taken in scenery above the figure, and the plainer enclosure reaches the "
                "same way; the route will not key scenery and call it the figure's crown")
    if figure.any():
        ys, xs = np.nonzero(figure)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        if box[2] - box[0] > 0.85 * w or int(figure.sum()) > 0.5 * h * w:
            raise ValueError(
                f"enclosure refused: the closed region spans {box[2] - box[0]} of {w} px "
                f"and {int(figure.sum())} px of the frame — the enclosure closed over the "
                "scenery, not around a figure standing in it")
    else:
        box = None
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[:, :, :3] = rgb
    arr[:, :, 3] = np.where(figure, 255, 0).astype(np.uint8)
    arr[~figure] = 0
    full = Image.fromarray(arr, "RGBA")
    check = check_extraction(src, full, protect, protect_px=cluster_loc)
    audit_problems, audit_meas = _plausibility_audit(src, figure, protect)
    if audit_problems:
        check["problems"].extend(audit_problems)
        check["ok"] = False
    check["measurements"].update(audit_meas)
    sprite = full.crop(box) if box else full
    ok = check["ok"]
    stats = {"method": "figure-enclosed", "ground": None,
             "protect": protect_record(protect),
             "protected_px": int(cluster_loc.sum()), "locator_px": int(loc.sum()),
             "figure_px": int(figure.sum()), "box": list(box) if box else None,
             "kept_components": kept, "dropped_components": dropped,
             "completeness": check, "ok": ok, "fail": not ok,
             "enclosure": {"tier": info["tier"], "nodes": info["nodes"],
                           "cluster_nodes": info["cluster_nodes"],
                           "cluster_locator_px": info["cluster_locator_px"],
                           "vouched_top": info["vouched_top"],
                           "crown_overshoot_px": info["crown_overshoot_px"],
                           "dark_ceiling": dark_ceiling, "bridge": bridge,
                           "close": enclose_close,
                           "plausibility": {
                               "trace_px": audit_meas.get("trace_px"),
                               "limit_px": audit_meas.get("trace_limit_px"),
                               "reach_above_px": audit_meas.get("trace_reach_above_px"),
                               "reach_below_px": audit_meas.get("trace_reach_below_px")}},
             "checked": ["the gathered locators kept, against the source",
                         "the extraction's crown and sole against the gathered locators' extent",
                         "the extraction's crown and sole against the declared colours' hue-family trace in its own columns",
                         "the kept mass's protected-colour share, and how much of that colour touches the frame border",
                         "the extracted silhouette's landmarks (crown, shoulder, hip, sole)"],
             "message": ("The figure keys whole by enclosure: " + check_message(check, int(figure.sum()))
                         if ok else
                         "The enclosure reads as a fragment: " + "; ".join(check["problems"]) + "."),
             "notProven": not_proven(FIGURE_KEY_NOT_PROVEN)}
    return sprite, stats


# ------------------------------------------------------------------ the keyer

def key_figure(im: Image.Image, ground=None, protect=(), *, tol: float = DEFAULT_TOL,
               pad: int | None = None, close: int | None = None,
               keep_share: float = 0.02, keep_min: int = 16,
               enclose: bool = False, dark_ceiling: int = ENCLOSE_DARK_CEILING,
               bridge: int | None = None,
               enclose_close: int | None = None) -> tuple[Image.Image, dict]:
    """Key a figure off its ground by the figure's protected palette.

    ground: the ground colour (RGB); left out, the corners' median.
    protect: the figure's colours (class names, HSV windows, exact
    RGB specs — see `colour_mask`). tol: Manhattan distance from the
    ground above which a pixel seeds as not-ground. Returns the
    sprite cropped to the figure's box, and the extraction report:
    masses kept and dropped per component, and the completeness
    read's verdict — the report's `ok` is the completeness verdict,
    not the mere fact the keyer ran.

    With `enclose=True`, the enclosure route runs instead (the
    ground and tol go unused): the declared colours are locators,
    not discriminators — for a figure standing in scenery that wears
    the figure's own colours, where no palette split exists. Dark
    pixels (brightest channel at most `dark_ceiling`) enclosed
    within the outline-bounded region the gathered locators trace
    are figure; the same colours outside it stay ground. Where no
    enclosure can be established the route raises ValueError naming
    the reason — it never keys the scenery and calls it the figure.
    The report's completeness verdict also carries a plausibility
    audit independent of the gathered locators: the declared
    colours' hue-family trace in the extraction's own columns must
    not run far past its crown or sole, or the extraction is
    reported a fragment with both extents named (#1175).
    `bridge` is the gap, in px, across which masses still gather
    into one figure (default ~5.5% of the frame's smaller side);
    `enclose_close` is the closing radius that knits the gathered
    masses into the outline (default ~2.2%)."""
    src = im.convert("RGB")
    rgb = np.asarray(src)
    if enclose:
        return _key_figure_enclosed(src, rgb, protect, dark_ceiling=dark_ceiling,
                                    bridge=bridge, enclose_close=enclose_close)
    if ground is None:
        ground = detect_ground(rgb)
    ground = tuple(int(x) for x in ground)
    h0, w0 = rgb.shape[:2]
    if pad is None:
        pad = max(8, min(h0, w0) // 16)
    if close is None:
        close = max(2, round(0.01 * min(h0, w0)))
    padded = np.stack([np.pad(rgb[:, :, ch], pad, mode="constant",
                              constant_values=ground[ch]) for ch in range(3)], axis=2)
    d = np.abs(padded.astype(int) - np.array(ground, dtype=int)).sum(axis=2)
    prot = protect_mask(Image.fromarray(padded), protect)
    # A spec that matches the ground colour itself protects the
    # ground everywhere (a pure-black ground has saturation 0, so a
    # low-saturation dark window covers it): the declaration cannot
    # separate figure from ground, and the extraction must fail
    # loudly rather than return the whole frame wearing a pass.
    ground_protected = bool(protect_mask(
        Image.new("RGB", (1, 1), ground), protect).any())
    seed = (d > tol) | prot
    closed = _close(seed, close)
    figure = ~flood_border(~closed)
    figure |= prot
    n, lab, areas, _touch = components(figure)
    largest = max(areas[1:], default=0)
    floor = max(keep_min, keep_share * largest)
    kept, dropped = [], []
    keep_mask = np.zeros(figure.shape, dtype=bool)
    for i in range(1, n + 1):
        box = _box(lab, i)
        row = {"px": int(areas[i]), "box": [box[0] - pad, box[1] - pad, box[2] - pad, box[3] - pad]}
        if areas[i] >= floor:
            kept.append(row)
            keep_mask |= lab == i
        else:
            dropped.append(row)
    alpha = keep_mask[pad:pad + h0, pad:pad + w0]
    arr = np.zeros((h0, w0, 4), dtype=np.uint8)
    arr[:, :, :3] = rgb
    arr[:, :, 3] = np.where(alpha, 255, 0).astype(np.uint8)
    arr[~alpha] = 0
    full = Image.fromarray(arr, "RGBA")
    check = check_extraction(src, full, protect)
    if ground_protected:
        check["problems"].insert(0,
            f"the ground colour {hex_of(ground)} itself matches the protected spec — "
            "protection cannot separate the figure from a ground wearing a protected "
            "colour; narrow the spec (an exact colour, or a value floor above the ground's)")
        check["ok"] = False
    if alpha.any():
        ys, xs = np.nonzero(alpha)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        sprite = full.crop(box)
    else:
        box, sprite = None, full
    ok = check["ok"]
    record = protect_record(protect)
    if record["unprotected"]:
        checked = ["no protect spec was declared, so protected-colour coverage was not measured",
                   "the extracted silhouette's landmarks (crown, shoulder, hip, sole)"]
    else:
        checked = ["the protected colours kept, against the source",
                   "the extraction's crown and sole against the protected colours' extent",
                   "the kept mass's protected-colour share, and how much of that colour touches the frame border",
                   "the extracted silhouette's landmarks (crown, shoulder, hip, sole)"]
    stats = {"method": "figure", "ground": hex_of(ground), "tol": tol,
             "protect": record,
             "ground_protected": ground_protected,
             "protected_px": int(prot[pad:pad + h0, pad:pad + w0].sum()),
             "figure_px": int(alpha.sum()), "box": list(box) if box else None,
             "kept_components": kept, "dropped_components": dropped,
             "completeness": check, "ok": ok, "fail": not ok,
             "checked": checked,
             "message": ("The figure keys whole: " + check_message(check, int(alpha.sum()))
                         if ok else
                         "The extraction reads as a fragment: " + "; ".join(check["problems"]) + "."),
             "notProven": not_proven(FIGURE_KEY_NOT_PROVEN)}
    return sprite, stats


# ------------------------------------------------------------------ scene operations

def paint_out(im: Image.Image, remove, keep=(), ground=None, *, min_w: int = 0,
              min_h: int = 0, grounded: float = 0.0, keep_share: float = 0.5,
              keep_above_surface: bool = False, surface_min: int | None = None,
              close: int | None = None) -> tuple[Image.Image, dict]:
    """Paint set dressing out of a raw frame, under a keep list.

    remove: the dressing's colour spec(s) (the colour idiom of
    `colour_mask`). Every substantial mass of it that passes the
    size gates (`min_w`, `min_h` in px) and sits on the ground
    (its bottom at or below `grounded` as a share of the frame
    height) is repainted with the ground colour. Two keeps, checked
    per component:

    * **the keep colours** — a component the `keep` colours cover
      (at least `keep_share` of its pixels) is never painted: it is
      the held prop, not dressing, whatever class it also matches.
    * **the tabletop rule** (`keep_above_surface`) — a prop resting
      ON the dressing is the same colour touching the same colour:
      one component, and painting the component swallows the prop
      (#46). With the rule on, the component's widest rows are
      found (a run at least `surface_min` px, default half the
      component's width); the highest is the tabletop, and the
      component's pixels above the tabletop row are restored from
      the original — the prop survives, and the tabletop row and
      the row below it, the 2 contact rows, stay painted (the
      production remedy's exact shape).

    Returns the painted picture and the per-component report:
    every mass found, its box and size, and what was done with it
    and why."""
    src = im.convert("RGB")
    rgb = np.asarray(src)
    if ground is None:
        ground = detect_ground(rgb)
    ground = tuple(int(x) for x in ground)
    h_frame, w_frame = rgb.shape[:2]
    if close is None:
        close = max(1, round(0.004 * min(h_frame, w_frame)))
    h, s, v = _hsv(src)
    mask = np.zeros((h_frame, w_frame), dtype=bool)
    for spec in _specs(remove):
        mask |= colour_mask(spec, rgb, h, s, v)
    mask = _close(mask, close)
    keep_masked = protect_mask(src, keep)
    n, lab, areas, _touch = components(mask)
    out = rgb.copy()
    rows = []
    painted_px = restored_px = 0
    for i in range(1, n + 1):
        comp = lab == i
        x0, y0, x1, y1 = _box(lab, i)
        w, hh = x1 - x0, y1 - y0
        row = {"px": int(areas[i]), "box": [x0, y0, x1, y1], "restored_px": 0}
        if w < min_w or hh < min_h:
            row.update(action="kept", reason=f"under the size gates ({w}x{hh} against {min_w}x{min_h})")
        elif y1 < grounded * h_frame:
            row.update(action="kept", reason=f"not grounded (bottom row {y1} above "
                                             f"{grounded:.2f} of the frame height)")
        else:
            cover = int((comp & keep_masked).sum()) / max(int(areas[i]), 1)
            if keep and cover >= keep_share:
                row.update(action="kept",
                           reason=f"the keep colours cover {cover * 100:.0f}% of it — held, not dressing")
            else:
                out[comp] = np.array(ground, dtype=np.uint8)
                painted_px += int(areas[i])
                row.update(action="painted", reason="dressing by colour, size and ground")
                if keep_above_surface:
                    widths = comp.sum(axis=1)
                    need = surface_min if surface_min is not None else max(8, w // 2)
                    wide = np.nonzero(widths >= need)[0]
                    if len(wide):
                        surface = int(wide.min())
                        # Strictly above the surface row: the
                        # surface row and the one below it are the
                        # 2 contact rows and stay painted (issue
                        # #1708 — `< surface + 2` restored exactly
                        # those rows, and a 2-row strip of removed
                        # dressing survived every tabletop
                        # paint-out under the prop).
                        restore = comp & (np.arange(h_frame)[:, None] < surface)
                        out[restore] = rgb[restore]
                        row["restored_px"] = int(restore.sum())
                        restored_px += int(restore.sum())
                        row["surface_row"] = surface
                        row["reason"] += (f"; the tabletop rule restored {int(restore.sum())} px "
                                          f"above row {surface} (a prop resting on it)")
        rows.append(row)
    stats = {"method": "paint-out", "ground": hex_of(ground),
             "painted_px": painted_px, "restored_px": restored_px,
             "components": rows,
             "message": (f"{sum(1 for r in rows if r['action'] == 'painted')} component(s) painted "
                         f"out ({painted_px} px), {sum(1 for r in rows if r['action'] == 'kept')} kept, "
                         f"{restored_px} px restored above tabletops.")}
    return Image.fromarray(out, "RGB"), stats


def composite_back(source: Image.Image, edited: Image.Image, box, keep, *,
                   close: int = 0) -> tuple[Image.Image, dict]:
    """The inpaint seam remedy (#45): inside the repainted `box`,
    keep only the intended silhouette from `edited` — the masses of
    the `keep` colours that touch the box's bottom edge — and
    restore every other pixel inside the box from `source`. The
    repainted background inside a mask rectangle is never quite the
    source's colour and its seam shows; this keeps the edit's
    subject and the source's everything else, byte-exact outside
    the silhouette.

    Returns the composited picture and the report {box, kept_px,
    restored_px}."""
    src = source.convert("RGB")
    ed = edited.convert("RGB")
    if src.size != ed.size:
        raise ValueError("source and edited must be the same size")
    rgb_s, rgb_e = np.asarray(src), np.asarray(ed)
    h_frame, w_frame = rgb_s.shape[:2]
    x0, y0, x1, y1 = (max(0, int(box[0])), max(0, int(box[1])),
                      min(w_frame, int(box[2])), min(h_frame, int(box[3])))
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the box is empty")
    h, s, v = _hsv(ed)
    kmask = np.zeros((h_frame, w_frame), dtype=bool)
    for spec in _specs(keep):
        kmask |= colour_mask(spec, rgb_e, h, s, v)
    kmask[:y0] = kmask[y1:] = False
    kmask[:, :x0] = kmask[:, x1:] = False
    kmask = _close(kmask, close) if close else kmask
    n, lab, areas, _touch = components(kmask)
    bottom = {int(x) for x in np.unique(lab[y1 - 1]) if x}
    kept = np.isin(lab, list(bottom)) if bottom else np.zeros_like(kmask)
    out = rgb_s.copy()
    out[kept] = rgb_e[kept]
    box_area = (x1 - x0) * (y1 - y0)
    stats = {"method": "composite-back", "box": [x0, y0, x1, y1],
             "kept_px": int(kept.sum()), "restored_px": int(box_area - kept.sum()),
             "message": (f"Inside the box, {int(kept.sum())} px of the edit's silhouette "
                         f"are kept and {int(box_area - kept.sum())} px are restored "
                         "from the source.")}
    return Image.fromarray(out, "RGB"), stats


def check_message(check: dict, figure_px: int) -> str:
    m = check["measurements"]
    parts = [f"{figure_px} px kept"]
    if m.get("protect", {}).get("unprotected"):
        parts.append("no protect spec declared")
    if m.get("protected_px"):
        parts.append(f"covers {m['protected_coverage'] * 100:.1f}% of the "
                     f"{m['protected_px']} protected px")
    share = m.get("protected_kept_share")
    border = m.get("protected_border_share")
    if share is not None and border is not None:
        parts.append(f"protected colours are {share * 100:.1f}% of the kept mass, "
                     f"{border * 100:.1f}% of that border-connected")
    elif share is not None:
        parts.append(f"protected colours are {share * 100:.1f}% of the kept mass")
    lm = m.get("landmarks")
    if lm:
        parts.append(f"landmarks crown {lm['crown']}, shoulder {lm['shoulder']}, "
                     f"hip {lm['hip']}, sole {lm['sole']}")
    return ", ".join(parts) + "."
