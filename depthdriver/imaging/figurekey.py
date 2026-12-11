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
* **Every extraction reports itself, and is checked.** The report
  carries the masses kept and dropped per component, and a
  completeness read against the source: how much of the protected
  palette the extraction kept, whether its crown and sole cover
  the protected colours' own extent, and whether the extracted
  silhouette's landmarks (the proportion gate's read) are
  plausible. A fragment fails that read in plain words, with the
  numbers — the check #42c's fragment never faced.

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


# ------------------------------------------------------------------ the completeness read

def check_extraction(source: Image.Image, sprite: Image.Image, protect=(), *,
                     tol: float = DEFAULT_TOL, min_coverage: float = MIN_COVERAGE,
                     min_segment: float = MIN_SEGMENT) -> dict:
    """The completeness read: an extraction (same frame as the
    source) measured against the source it came from. Returns
    {ok, problems, measurements}: how much of the protected palette
    the extraction kept, whether its crown and sole cover the
    protected colours' extent, and whether its landmarks are
    plausible. This is the check a fragment fails."""
    src = source.convert("RGB")
    spr = sprite.convert("RGBA")
    alpha = np.asarray(spr)[:, :, 3]
    figure = alpha >= 128
    h_frame = figure.shape[0]
    problems: list[str] = []
    meas: dict = {"figure_px": int(figure.sum())}
    prot = protect_mask(src, protect)
    meas["protected_px"] = int(prot.sum())
    if prot.any():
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


# ------------------------------------------------------------------ the keyer

def key_figure(im: Image.Image, ground=None, protect=(), *, tol: float = DEFAULT_TOL,
               pad: int | None = None, close: int | None = None,
               keep_share: float = 0.02, keep_min: int = 16) -> tuple[Image.Image, dict]:
    """Key a figure off its ground by the figure's protected palette.

    ground: the ground colour (RGB); left out, the corners' median.
    protect: the figure's colours (class names, HSV windows, exact
    RGB specs — see `colour_mask`). tol: Manhattan distance from the
    ground above which a pixel seeds as not-ground. Returns the
    sprite cropped to the figure's box, and the extraction report:
    masses kept and dropped per component, and the completeness
    read's verdict — the report's `ok` is the completeness verdict,
    not the mere fact the keyer ran."""
    src = im.convert("RGB")
    rgb = np.asarray(src)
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
    check = check_extraction(src, full, protect, tol=tol)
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
    stats = {"method": "figure", "ground": hex_of(ground), "tol": tol,
             "ground_protected": ground_protected,
             "protected_px": int(prot[pad:pad + h0, pad:pad + w0].sum()),
             "figure_px": int(alpha.sum()), "box": list(box) if box else None,
             "kept_components": kept, "dropped_components": dropped,
             "completeness": check, "ok": ok, "fail": not ok,
             "checked": ["the protected colours kept, against the source",
                         "the extraction's crown and sole against the protected colours' extent",
                         "the extracted silhouette's landmarks (crown, shoulder, hip, sole)"],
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
      component's pixels above surface+2 are restored from the
      original — the prop survives, the 2 contact rows stay
      painted (the production remedy's exact shape).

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
                        restore = comp & (np.arange(h_frame)[:, None] < surface + 2)
                        out[restore] = rgb[restore]
                        row["restored_px"] = int(restore.sum())
                        restored_px += int(restore.sum())
                        row["surface_row"] = surface
                        row["reason"] += (f"; the tabletop rule restored {int(restore.sum())} px "
                                          f"above row {surface + 2} (a prop resting on it)")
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
    if m.get("protected_px"):
        parts.append(f"covers {m['protected_coverage'] * 100:.1f}% of the "
                     f"{m['protected_px']} protected px")
    lm = m.get("landmarks")
    if lm:
        parts.append(f"landmarks crown {lm['crown']}, shoulder {lm['shoulder']}, "
                     f"hip {lm['hip']}, sole {lm['sole']}")
    return ", ".join(parts) + "."
