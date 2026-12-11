"""Skeleton registration and proportion stability for pose keys.

A character's pose keys are generated one at a time, and nothing in the
generation chain used to ask whether the keys still describe *one*
character: the Video B smith's keys stood between 51% and 55% of the
frame from key to key, the record filed that as a pass, and in motion
the character changed size and proportions every frame (issue #1092).
This module is the missing measurement and the missing step, in the
guide checker's tradition: pure image work, no model, no GPU, results
in the Verify shape with the numbers published.

* **Landmarks** — each key's skeleton is read from its silhouette:
  the crown is the silhouette's top row and the sole its bottom row
  (both exact); the shoulder and hip lines are read from the
  silhouette's row-width profile — the neck pinch below the head for
  the shoulder, the drop from torso width to leg width for the hip.
  Where a profile has no such feature (a robe, a merged torso) the
  landmark falls back to a fixed share of the figure's height; the
  crown and sole never do. `landmarks` returns the rows, the figure's
  share of the frame, and the three segment shares (crown-to-shoulder,
  shoulder-to-hip, hip-to-sole) of the figure's height.
* **The check** — `check_proportions` takes two measurements of a
  key set. The first is the *spread*: every key's landmarks are read
  and each measure's range across the set is gated against a band
  (3 points by default) — a set whose figure runs 51–55% of the frame
  spreads 4 points and fails, in plain words, with every key's
  numbers in the failure text. The second measurement is the
  *residual*, and it is the decisive one: the set is registered onto
  its master (below), the registered keys are measured *again*, and
  each key's landmarks are compared with the master's. A warp aligns
  the band boundaries it is given, not the shapes inside them — on
  the production key set that motivated this module, an interim warp
  took the height spread to zero while the re-measured hip line
  still spread 27 px across the warped set, because the shapes'
  own narrowest rows do not sit at the boundaries they were warped
  by. A gate that trusted the warp's anchors would certify that
  set; this one re-measures, and a residual past the band fails
  with the residual numbers in the text. Proportion stability, the
  evidence concludes, has to exist at generation — the check's job
  is to say so with numbers when it does not.
* **Registration** — `register_keys` warps every key onto the master
  key's skeleton: each key is scaled horizontally by the master's
  height ratio (aspect kept), centred on the master's sole centre,
  then warped vertically segment by segment — the band between each
  pair of landmarks is resized onto the band between the master's
  matching landmarks, so crown, shoulder, hip and sole land on the
  master's rows exactly. The result carries the per-key landmark
  table, before and after, and the check's verdicts on both: the
  measures are the deliverable, not an adjective about them.

Registration normalises proportions; it does not redraw. A key drawn
in the wrong pose keeps its pose at the master's proportions — the
`notProven` on every result says so.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import KEYREG_NOT_PROVEN, not_proven

from .guidecheck import _mask
from .resize import resize_rgba

# The proportion band: no measure (the figure's share of the frame, or
# any segment's share of the figure's height) may spread more than this
# across one character's keys. 3 points fails the Video B record (a
# 51–55% frame share spreads 4) and passes a set drawn consistently.
PROPORTION_MAX_SPREAD = 0.03
# The shoulder line: below the neck pinch, the first row whose width
# reaches this share of the torso's width is where the body begins.
SHOULDER_WIDTH_SHARE = 0.85
# The hip line: the first row where the width falls under this share of
# the torso's width and stays under — the torso's block has ended and
# the legs have begun.
HIP_WIDTH_SHARE = 0.78
# Fallbacks when the width profile carries no feature to read: the
# shoulder and hip lines sit at these shares of the figure's height.
SHOULDER_FALLBACK_SHARE = 0.22
HIP_FALLBACK_SHARE = 0.55

_MEASURES = (("height_share", "the figure's share of the frame"),
             ("head_share", "the crown-to-shoulder share of the figure's height"),
             ("torso_share", "the shoulder-to-hip share of the figure's height"),
             ("leg_share", "the hip-to-sole share of the figure's height"))


def _frames(frames) -> list[Image.Image]:
    out = [f.convert("RGBA") if isinstance(f, Image.Image)
           else Image.fromarray(np.asarray(f), "RGBA") for f in frames]
    if not out:
        raise ValueError("a key set needs at least one key")
    if any(f.size != out[0].size for f in out):
        raise ValueError("all keys of a set must have the same size")
    return out


def _smooth(values: np.ndarray, radius: int) -> np.ndarray:
    if radius < 1 or len(values) < 3:
        return values
    kernel = np.ones(2 * radius + 1) / (2 * radius + 1)
    padded = np.pad(values, radius, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


def _share_fields(crown: int, shoulder: int, hip: int, sole: int, frame_h: int) -> dict:
    height = sole - crown + 1
    return {"height_px": height, "height_share": round(height / frame_h, 4),
            "head_share": round((shoulder - crown) / height, 4),
            "torso_share": round((hip - shoulder) / height, 4),
            "leg_share": round((sole + 1 - hip) / height, 4)}


def row(index: int, crown: int, shoulder: int, hip: int, sole: int, frame_height: int) -> dict:
    """One landmark-table row from raw landmark rows — the shape
    `measure` returns, built by hand for a set whose landmarks were
    measured elsewhere (an evidence table, a generation log)."""
    return {"index": index, "crown": crown, "shoulder": shoulder, "hip": hip, "sole": sole,
            **_share_fields(crown, shoulder, hip, sole, frame_height), "sole_cx": 0.0}


def landmarks(im: Image.Image) -> dict | None:
    """One key's skeleton, read from its silhouette. Returns the
    landmark rows (crown, shoulder, hip, sole — sole is the bottom
    row itself), the figure's height in px and as a share of the
    frame, the three segment shares of that height, and the sole's
    centre x. None when the picture holds no silhouette at all."""
    rgba = im.convert("RGBA")
    mask = _mask(rgba)
    if not mask.any():
        return None
    frame_h = mask.shape[0]
    rows = np.flatnonzero(mask.any(axis=1))
    crown, sole = int(rows[0]), int(rows[-1])
    height = sole - crown + 1
    counts = mask[crown:sole + 1].sum(axis=1).astype(np.float64)
    sm = _smooth(counts, max(1, round(0.02 * height)))
    mid = sm[int(0.35 * height):max(int(0.35 * height) + 1, int(0.60 * height))]
    torso_ref = float(np.median(mid)) or float(sm.max())
    # The shoulder: the head's widest row, then the neck pinch below
    # it, then the first row back at torso width.
    head_peak = int(np.argmax(sm[:max(1, int(0.30 * height))]))
    neck_hi = max(head_peak + 1, int(0.45 * height))
    neck = head_peak + int(np.argmin(sm[head_peak:neck_hi]))
    shoulder = None
    for y in range(neck, height):
        if sm[y] >= SHOULDER_WIDTH_SHARE * torso_ref:
            shoulder = y
            break
    if shoulder is None:
        shoulder = round(SHOULDER_FALLBACK_SHARE * height)
    # The hip: below the shoulder, the first row where the width drops
    # under the leg line and stays under for a short window.
    hip = None
    win = max(2, round(0.05 * height))
    for y in range(shoulder + max(1, round(0.10 * height)), height - win + 1):
        if sm[y] < HIP_WIDTH_SHARE * torso_ref and sm[y:y + win].mean() < HIP_WIDTH_SHARE * torso_ref:
            hip = y
            break
    if hip is None:
        hip = round(HIP_FALLBACK_SHARE * height)
    shoulder = min(max(shoulder, 1), height - 2)
    hip = min(max(hip, shoulder + 1), height - 1)
    band = mask[max(crown, sole - 2):sole + 1].sum(axis=0).astype(np.float64)
    sole_cx = float((band * np.arange(len(band))).sum() / band.sum()) if band.sum() else 0.0
    return {"crown": crown, "shoulder": crown + shoulder, "hip": crown + hip, "sole": sole,
            **_share_fields(crown, crown + shoulder, crown + hip, sole, frame_h),
            "sole_cx": round(sole_cx, 1)}


def measure(frames) -> list[dict]:
    """The per-key landmark table: one row per key, in order. A key
    with no silhouette gets an `empty` row instead of landmarks."""
    out = []
    for i, im in enumerate(_frames(frames)):
        row = landmarks(im)
        out.append({"index": i, "empty": True} if row is None else {"index": i, **row})
    return out


def _master(frames: list[Image.Image], master) -> tuple[dict, int | None]:
    """Resolve the master: None or an index picks that key (the first
    by default), a picture is measured, a landmark dict is taken as
    given (its rows are in the keys' frame coordinates)."""
    if master is None:
        master = 0
    if isinstance(master, dict):
        row = {k: master[k] for k in ("crown", "shoulder", "hip", "sole")}
        row.update(_share_fields(row["crown"], row["shoulder"], row["hip"], row["sole"],
                                 frames[0].height))
        row["sole_cx"] = master.get("sole_cx")
        return row, None
    if isinstance(master, Image.Image):
        row = landmarks(master)
        if row is None:
            raise ValueError("the master picture shows no figure to register against")
        return row, None
    idx = int(master)
    row = landmarks(frames[idx])
    if row is None:
        raise ValueError(f"key {idx + 1} shows no figure — it cannot be the master")
    return row, idx


# ---------------------------------------------------------------- the check

# ---------------------------------------------------------------- the check

# The residual measures, gated after registration: each key's
# re-measured segments against the master's, in px. The hip line is
# gated as its own measure because it is the line a viewer reads —
# two segment residuals inside the band can still sum past it.
# The gated post-registration measures, as data: (name, words, top row,
# bottom row, count the bottom row itself). Each measure is the row
# difference bottom - top (+1 when counted inclusively) of one key's
# landmark row, compared against the master's. Data only, no callables:
# this table is read by the smoke judges' identity closure, which
# records constants by their text — a stored lambda would carry its
# memory address into the identity and move it every process.
_RESIDUALS = (("head", "shoulder line", "crown", "shoulder", 0),
              ("torso", "torso segment", "shoulder", "hip", 0),
              ("leg", "leg segment", "hip", "sole", 1),
              ("hip", "hip line", "crown", "hip", 0),
              ("height", "figure height", "crown", "sole", 1))


def _measure(row: dict, spec: tuple) -> int:
    _name, _words, top, bottom, inclusive = spec
    return row[bottom] - row[top] + inclusive


def check_tables(before: list[dict], after: list[dict] | None, master_row: dict, *,
                 max_spread: float | None = None) -> dict:
    """The proportion gate over landmark tables: `before` is the raw
    set's per-key rows, `after` the same keys re-measured after
    registration onto `master_row` (None when a key could not be
    registered at all). Two measurements, both gated:

    * **Spread** (before): each measure's range across the raw set —
      what generation handed over, and what registration had to fix.
    * **Residual** (after): each key's re-measured segments against
      the master's, in px and as a share of the master's height —
      what registration could *not* fix. This is the decisive gate:
      a warp aligns the band boundaries it is given, not the shapes
      inside them, so a set can register to a perfect anchor table
      while its shapes still wander.

    Returns the per-check Verify piece {ok, measurements, problems,
    note}; a problem names its measure, its numbers, and every
    offending key."""
    band = PROPORTION_MAX_SPREAD if max_spread is None else float(max_spread)
    problems: list[str] = []
    live = [r for r in before if not r.get("empty")]
    for r in before:
        if r.get("empty"):
            problems.append(f"key {r['index'] + 1} shows no figure to measure")
    spreads: dict[str, float] = {}
    for key, words in _MEASURES:
        if len(live) < 2:
            spreads[key] = 0.0
            continue
        values = [r[key] for r in live]
        spreads[key] = round(max(values) - min(values), 4)
        if spreads[key] > band:
            listing = ", ".join(f"key {r['index'] + 1} {r[key]:.1%}" for r in live)
            problems.append(f"{words} is not stable across the keys as generated: {listing} "
                            f"— a spread of {spreads[key] * 100:.1f} points against a band of "
                            f"{band * 100:.1f} points; the keys do not share one skeleton, "
                            f"so the character changes proportions in motion")
    residuals: dict = {"per_key": [], "max_share": 0.0}
    if after is not None:
        m_height = master_row["height_px"]
        for r in after:
            if r.get("empty"):
                continue
            entry = {"index": r["index"]}
            for spec in _RESIDUALS:
                entry[spec[0]] = _measure(r, spec) - _measure(master_row, spec)
            residuals["per_key"].append(entry)
        for spec in _RESIDUALS:
            name, words = spec[0], spec[1]
            offenders = [(e["index"], e[name]) for e in residuals["per_key"]
                         if abs(e[name]) / m_height > band]
            if not offenders:
                continue
            residuals["max_share"] = max(residuals["max_share"],
                                         max(abs(d) for _i, d in offenders) / m_height)
            listing = ", ".join(f"key {i + 1} {d:+d}px" for i, d in offenders)
            problems.append(f"after registration, the {words} still does not sit on the "
                            f"master's: {listing} (the master's figure is {m_height}px tall; "
                            f"the band is {band:.1%} of it) — the warp aligns the band "
                            f"boundaries it is given, not the shapes inside them, so this "
                            f"disagreement has to be fixed at generation, not after it")
    return {"ok": not problems,
            "measurements": {"keys": before, "after": after, "spreads": spreads,
                             "residuals": residuals, "band": band,
                             "master": master_row},
            "problems": problems,
            "note": None if after is not None else
                    "no residual could be measured — a key with no figure cannot be registered"}


def check_proportions(frames, *, master=None, max_spread: float | None = None) -> dict:
    """The proportion-stability check over a set of key pictures:
    measure the raw set, register it onto its master (the first key
    unless `master` says otherwise — an index, a picture, or a
    landmark dict), measure the registered set again, and gate both
    the spread and the residual (see `check_tables`). Returns the
    per-check Verify piece {ok, measurements, problems, note}."""
    ims = _frames(frames)
    mrow, midx = _master(ims, 0 if master is None else master)
    before = measure(ims)
    after = None
    if not any(r.get("empty") for r in before):
        after = measure(_register(ims, mrow))
    res = check_tables(before, after, mrow, max_spread=max_spread)
    res["measurements"]["master_index"] = midx
    return res


def proportions_report(frames, *, master=None, max_spread: float | None = None) -> dict:
    """The proportion-stability check as a standalone Verify result:
    {ok, fail, checked, message, keys, spreads, residuals, notProven}."""
    check = check_proportions(frames, master=master, max_spread=max_spread)
    m = check["measurements"]
    n = len(m["keys"])
    if check["ok"]:
        message = (f"The {n} key(s) share one set of proportions: the figure's share of the "
                   f"frame spreads {m['spreads']['height_share'] * 100:.1f} points as "
                   f"generated, and after registration every landmark sits within the "
                   f"{m['band'] * 100:.1f}-point band of the master's.")
    else:
        message = ("The keys do not share one set of proportions: "
                   + "; ".join(check["problems"]) + ".")
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["per-key landmarks (crown, shoulder, hip, sole)",
                        "the spread of the figure's share of the frame and of the "
                        "segment shares, across the keys as generated",
                        "the post-registration residuals: every key's re-measured "
                        "landmarks against the master's"],
            "message": message, "keys": m["keys"], "after": m["after"],
            "spreads": m["spreads"], "residuals": m["residuals"],
            "band": m["band"], "master_index": m["master_index"],
            "notProven": not_proven(KEYREG_NOT_PROVEN)}


# ---------------------------------------------------------------- registration

def _warp_vertical(im: Image.Image, src_pts: list[int], dst_pts: list[int]) -> Image.Image:
    """Piecewise-linear vertical warp: the band between each pair of
    source anchor rows is resized onto the band between the matching
    destination anchors. The anchors include the frame's own edges, so
    the whole frame warps coherently — the ground a figure stands on
    moves with its sole."""
    out = Image.new(im.mode, im.size)
    for (s0, s1), (d0, d1) in zip(zip(src_pts, src_pts[1:]), zip(dst_pts, dst_pts[1:])):
        if s1 <= s0 or d1 <= d0:
            continue
        band = im.crop((0, s0, im.width, s1))
        if d1 - d0 != s1 - s0:
            band = resize_rgba(band, (im.width, d1 - d0))
        out.paste(band, (0, d0))
    return out


def _place_horizontal(im: Image.Image, scale: float, src_cx: float, dst_cx: float) -> Image.Image:
    """Scale the picture's width by `scale` (the master's height ratio,
    so the figure's aspect survives) and shift it so the sole's centre
    lands on the master's. The canvas keeps the frame's size; new
    margin is clear where the picture has real transparency, else the
    picture's own corner colour."""
    width = im.width
    if abs(scale - 1.0) > 1e-9:
        im = resize_rgba(im, (max(1, round(width * scale)), im.height))
    offset = round(dst_cx - src_cx * scale)
    if offset == 0 and im.width == width:
        return im
    has_alpha = im.mode == "RGBA" and np.asarray(im)[..., 3].min() < 255
    fill = (0, 0, 0, 0) if has_alpha else im.convert("RGBA").getpixel((0, 0))
    pad = abs(offset) + abs(width - im.width) + 2
    wide = Image.new("RGBA", (im.width + 2 * pad, im.height), fill)
    wide.paste(im.convert("RGBA"), (pad + offset, 0))
    return wide.crop((pad, 0, pad + width, im.height))


def _register(ims: list[Image.Image], mrow: dict) -> list[Image.Image]:
    """The warp itself, onto an already-resolved master row. Raises in
    plain words on a key with no figure."""
    dst = [0, mrow["crown"], mrow["shoulder"], mrow["hip"], mrow["sole"] + 1, ims[0].height]
    out: list[Image.Image] = []
    for i, im in enumerate(ims):
        row = landmarks(im)
        if row is None:
            raise ValueError(f"key {i + 1} shows no figure to register")
        src = [0, row["crown"], row["shoulder"], row["hip"], row["sole"] + 1, im.height]
        scale = mrow["height_px"] / row["height_px"]
        dst_cx = mrow["sole_cx"] if mrow.get("sole_cx") is not None else row["sole_cx"] * scale
        placed = _place_horizontal(im, scale, row["sole_cx"], dst_cx)
        out.append(_warp_vertical(placed, src, dst))
    return out


def register_keys(frames, *, master=None) -> tuple[list[Image.Image], dict]:
    """Warp every key onto the master key's skeleton. Returns the
    registered keys (same size, same order) and a report carrying the
    master landmarks, the per-key landmark table before and after,
    and the proportion check's verdict on both sets — the raw set
    gated on its spread and its post-registration residuals, the
    registered set gated the same way over its own re-measured rows.
    Nothing is assumed from the warp's anchors: every number in the
    report was measured on the pictures."""
    ims = _frames(frames)
    mrow, midx = _master(ims, 0 if master is None else master)
    before = measure(ims)
    out = _register(ims, mrow)
    after = measure(out)
    report = {"master_index": midx, "master": mrow,
              "keys": [{"index": i, "before": before[i], "after": after[i]}
                       for i in range(len(ims))],
              "proportions_before": check_tables(before, after, mrow),
              "proportions_after": check_tables(after, after, mrow),
              "notProven": not_proven(KEYREG_NOT_PROVEN)}
    return out, report
