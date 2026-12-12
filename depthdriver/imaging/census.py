"""Object state and station census: what a tracked object is made of, frame by
frame, and what sits at each station of a staged frame.

Two reads, both plain data, ported from production measuring tools that were
first built by hand for a video's finale (the port candidate filed as issue
#1085; the original reads are quoted in that production's FINALE-RECORD and
MORPH-RECORD).

``classify`` / ``track``: every pixel of the object (alpha at or above
``alpha_min``, inside ``box`` when one is given) is classified by material
class under colour rules, and the read returns counts and fractions per
class. Over a frame sequence that is the object's state as a timeline: a
morph's progression stops being an eyeball claim and becomes fractions.
The classes are the production rules, kept as named parameters:

- gold: a saturated warm pixel — channel spread (max - min) over ``sat``,
  red >= green > blue. (The production rule verbatim.)
- steel: an achromatic cool pixel — spread at or under ``steel_spread`` and
  blue >= green >= red. Steel in the production was gold greyed to a clipped
  luminance with a slight blue tilt, which is exactly this ordering; a warm
  grey (wood, red >= green >= blue) is not steel and lands in other.
- plum: a magenta-leaning pixel — red over green by more than ``sat``, blue
  between them (blue > green, red >= blue). The production cap colour,
  (v, v/4, 0.85v), reads here and not under gold, whose rule needs
  green > blue.
- other: everything else on the object.

The three rules are disjoint by construction (gold and plum split on
green vs blue; steel's spread cap sits under both saturation floors), so
the fractions and other sum to 1.

``census``: on one staged frame, each named station window reports the mean
colour of its bright pixels — luminance (0.299/0.587/0.114) over ``bright``
— and the read says whether the stations' colours differ. The comparison
is on chromaticity (each mean normalised by its channel sum), never raw
RGB distance: a piece that fills less of its window reads darker without
being a different colour, and the production's own counterexample — three
pieces of one gold family at different brightnesses — must read as one
family. Two stations differ when their chromatic distance reaches
``differ_tol``; the census differs when every pair does. A station with no
bright pixels is named with a null mean, and no pair touching it differs.
The defaults reproduce the production censuses on their own frames: the
split pieces (174,115,40) / (118,123,133) / (71,60,55) differ on every
pair (closest pair 0.089), and the one-family settle (172.8,119.1,46.8) /
(181.4,141.4,60.2) / (127.7,81.2,43.7) does not (closest pair 0.044);
``differ_tol`` 0.065 sits between those two measured cases.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from .imgio import hex_of

SAT = 40             # gold/plum: channel spread a classified pixel must clear
STEEL_SPREAD = 20    # steel: channel spread at or under this, cool-ordered
CLASSES = ("gold", "steel", "plum", "other")

BRIGHT = 40.0        # census: luminance a pixel must clear to count as the piece, not the stage
DIFFER_TOL = 0.065   # census: chromatic distance at which two station colours read as different


def _class_masks(arr: np.ndarray, sat: int, steel_spread: int, alpha_min: int) -> dict[str, np.ndarray]:
    obj = arr[..., 3] >= alpha_min
    r, g, b = (arr[..., i].astype(int) for i in range(3))
    spread = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    gold = obj & (spread > sat) & (r >= g) & (g > b)
    plum = obj & ((r - g) > sat) & (b > g) & (r >= b)
    steel = obj & (spread <= steel_spread) & (b >= g) & (g >= r)
    return {"gold": gold, "steel": steel, "plum": plum, "other": obj & ~(gold | plum | steel)}


def classify(im: Image.Image, sat: int = SAT, steel_spread: int = STEEL_SPREAD,
             alpha_min: int = 1, box=None) -> dict:
    """One frame's material classes: counts and fractions over the object pixels
    (alpha >= `alpha_min`, inside `box` (left, top, right, bottom) when given)."""
    arr = np.asarray(im.convert("RGBA"))
    if box is not None:
        l, t, r, b = box
        arr = arr[t:b, l:r]
    masks = _class_masks(arr, sat, steel_spread, alpha_min)
    counts = {name: int(masks[name].sum()) for name in CLASSES}
    total = sum(counts.values())
    fractions = {name: round(counts[name] / total, 4) if total else 0.0 for name in CLASSES}
    return {"pixels": total, "counts": counts, "fractions": fractions}


def track(frames, names=None, sat: int = SAT, steel_spread: int = STEEL_SPREAD,
          alpha_min: int = 1, box=None) -> dict:
    """The classes read over a frame sequence: one row per frame (its name from
    `names`, else its position), plus each class's min/max fraction across the run."""
    rows = []
    for i, fr in enumerate(frames):
        row = classify(fr, sat=sat, steel_spread=steel_spread, alpha_min=alpha_min, box=box)
        rows.append({"frame": names[i] if names else i, **row})
    summary = {}
    for name in CLASSES:
        vals = [row["fractions"][name] for row in rows]
        summary[name] = {"min": min(vals) if vals else 0.0, "max": max(vals) if vals else 0.0}
    return {"frames": rows, "summary": summary}


def _chromaticity(mean) -> np.ndarray | None:
    total = float(sum(mean))
    if total <= 0:
        return None
    return np.array(mean, dtype=float) / total


def census(im: Image.Image, stations, bright: float = BRIGHT, differ_tol: float = DIFFER_TOL) -> dict:
    """Station census of a staged frame. `stations` is a list of (name, box) with
    box (left, top, right, bottom). Each station reports the mean colour of its
    bright pixels; pairs report their chromatic distance and whether they differ;
    `differ` is true only when every pair of stations differs."""
    arr = np.asarray(im.convert("RGB")).astype(float)
    out = []
    chroma = {}
    for name, (l, t, r, b) in stations:
        win = arr[t:b, l:r]
        lum = 0.299 * win[..., 0] + 0.587 * win[..., 1] + 0.114 * win[..., 2]
        m = lum > bright
        n = int(m.sum())
        if n:
            mean = [round(float(win[..., i][m].mean()), 1) for i in range(3)]
            hexv = hex_of(tuple(round(v) for v in mean))
            chroma[name] = _chromaticity(mean)
        else:
            mean, hexv, chroma[name] = None, None, None
        out.append({"name": name, "window": [l, t, r, b], "bright_px": n, "mean": mean, "hex": hexv})
    pairs = []
    for i, (name_a, _) in enumerate(stations):
        for name_b, _ in stations[i + 1:]:
            ca, cb = chroma[name_a], chroma[name_b]
            if ca is None or cb is None:
                pairs.append({"a": name_a, "b": name_b, "distance": None, "differ": False})
            else:
                d = round(float(np.linalg.norm(ca - cb)), 4)
                pairs.append({"a": name_a, "b": name_b, "distance": d, "differ": d >= differ_tol})
    differ = bool(pairs) and all(p["differ"] for p in pairs)
    return {"stations": out, "pairs": pairs, "differ": differ}
