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
    if alpha.any():
        ys, xs = np.nonzero(alpha)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
        sprite = full.crop(box)
    else:
        box, sprite = None, full
    ok = check["ok"]
    stats = {"method": "figure", "ground": hex_of(ground), "tol": tol,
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
