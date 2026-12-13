"""The colour gate: a generated sprite checked against its subject's
locked colours, and the correction that used to be a production
hand-edit, as an operation.

A subject's colours are locked the way its markers are: a robe is a
particular dark plum, an orb is a particular deep red. Generation
does not land them as locked (issue #1112). One subject's orbs and
eyes arrived magenta-pink against canon deep red and were rotated
to ~352 degrees by hand, twice, on two production passes; another
family's coat magenta shipped ~2.2x brighter than its reference's
dark plum, the value gap measured and named in the record and never
gated. This module is the missing instrument and the missing
operation, in the marker gate's tradition: pure image work, no
model, no GPU, verdicts in the Verify shape with the numbers
published.

* **Assignments are data** — an assignment names a feature, the
  colour window that selects its pixels (a colour class name or a
  caller's own hue/saturation/value window, the marker gate's colour
  idiom), an optional region of the figure, and the canon colour:
  any of hue (degrees), saturation and value (shares) — the legs the
  canon declares are the legs the gate judges. Each leg has a stated
  band; a delta outside its band fails the assignment in plain words
  with both numbers. The list rides on the subject record
  (`colours_from_subject` reads a `colours` list, a `colours` facet,
  or a colours section's data) or in a spec file.
* **The measured colour is a median, not a mean** — the median hue,
  saturation and value of the selected pixels, the hue read as a
  circular median around the canon hue, so a colour sitting across
  the 0/360 seam (a deep red at 352 against pixels at 5) measures
  degrees away, not the long way around. A locked colour that is
  not present to measure — fewer pixels than the assignment's floor
  wear the selection — fails as absent: the extreme miss is a
  missing colour, and a gate that passed it by silence would be the
  failure this module exists to kill.
* **The correction is the measured delta, applied to the selection**
  — `correct_colours` rotates the selected pixels by the hue delta
  that centres their median on canon, shifts saturation by its
  delta, and scales value by its ratio (brightness is a ratio: the
  shipped family's gap was stated as ~2.2x), each leg only where the
  canon declares it and only where the assignment actually fails.
  The corrected picture is then re-gated, so a correction carries
  its post-correction verdicts with it; an assignment whose colour
  is absent is reported uncorrected, with the reason — the
  operation never invents pixels to satisfy a canon.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import COLOURGATE_NOT_PROVEN, not_proven

from .guidecheck import _bbox, _mask
from .markergate import _colour_mask, _colour_name, _region_box

# The bands an assignment gets when it does not state its own: a hue
# must land within 12 degrees of canon, saturation within 0.10,
# value within 0.08 — loose beside what a careful production pass
# achieved by hand (one corrected sprite measures 0.9 degrees out),
# tight enough that the recorded misses (34 degrees of hue, +0.196
# of value) fail by a wide margin.
DEFAULT_BAND = {"hue": 12.0, "sat": 0.10, "val": 0.08}
# A locked colour wearing fewer pixels than this share of the figure
# is not present to measure. The number is the face register's
# feature floor (facereg.FEATURE_MIN_SHARE): a locked colour is a
# feature of the figure the way an eye is a feature of a face, and
# under this share a cluster is texture, not a feature — its median
# is the median of strays, and a gate that passed it would certify a
# colour that effectively never arrived (issue #1717: the old floor
# of 0.0002 let ~2 px on a staged sprite read as present).
DEFAULT_MIN_SHARE = 0.0015
# And however small the figure, a colour under this many pixels is
# not present to measure at all — the pose gate's component floor
# (posevar counts nothing under 8 px as a component). A median taken
# over fewer pixels is not a measurement.
MIN_PRESENT_PX = 8

_LEGS = ("hue", "sat", "val")


def _hue_delta(hues: np.ndarray, ref: float) -> np.ndarray:
    """Signed circular deltas from a reference hue, in [-180, 180)."""
    return (hues - ref + 180.0) % 360.0 - 180.0


def _circular_centre(hues: np.ndarray) -> float:
    """The circular mean direction of a set of hues, in degrees."""
    rad = np.radians(hues)
    return float(np.degrees(np.arctan2(np.sin(rad).mean(),
                                       np.cos(rad).mean())) % 360.0)


def validate_colours(colours) -> list[dict]:
    """A colour assignment list checked as data: each assignment a
    name, a `select` colour (the marker gate's colour idiom), a
    `canon` naming at least one of hue/sat/val, and optionally a
    region, a per-leg `band`, and a `min_share` presence floor.
    Raises ValueError in plain words on anything else."""
    if not isinstance(colours, (list, tuple)) or not colours:
        raise ValueError("a colour gate needs a non-empty colour list")
    out = []
    for i, c in enumerate(colours):
        if not isinstance(c, dict) or not c.get("name"):
            raise ValueError(f"colour assignment {i + 1} has no name")
        name = str(c["name"])
        if c.get("select") is None:
            raise ValueError(f"colour assignment {name!r} names no select "
                             "colour — the window that finds its pixels")
        canon_in = c.get("canon")
        if not isinstance(canon_in, dict) or not canon_in:
            raise ValueError(f"colour assignment {name!r} declares no canon "
                             "colour — at least one of hue, sat, val")
        canon = {}
        for leg in _LEGS:
            if leg in canon_in and canon_in[leg] is not None:
                val = float(canon_in[leg])
                if leg == "hue" and not 0.0 <= val < 360.0:
                    raise ValueError(f"colour assignment {name!r}: canon hue "
                                     f"{val} is not a hue (0 to under 360)")
                if leg != "hue" and not 0.0 <= val <= 1.0:
                    raise ValueError(f"colour assignment {name!r}: canon "
                                     f"{leg} {val} is not a share (0 to 1)")
                canon[leg] = val
        if not canon:
            raise ValueError(f"colour assignment {name!r}: the canon names "
                             "none of hue, sat, val")
        band_in = c.get("band") or {}
        if not isinstance(band_in, dict):
            raise ValueError(f"colour assignment {name!r}: band is not an object")
        band = {}
        for leg in _LEGS:
            val = float(band_in.get(leg, DEFAULT_BAND[leg]))
            if val <= 0:
                raise ValueError(f"colour assignment {name!r}: the {leg} band "
                                 "must be positive")
            band[leg] = val
        min_share = float(c.get("min_share", DEFAULT_MIN_SHARE))
        if min_share < 0:
            raise ValueError(f"colour assignment {name!r}: min_share is negative")
        out.append({"name": name, "select": c["select"],
                    "region": c.get("region"), "canon": canon, "band": band,
                    "min_share": min_share})
    return out


def colours_from_subject(doc) -> list[dict] | None:
    """The locked colour list a subject record carries, or None: a
    top-level `colours` list, a `colours` facet (the list itself, or
    an object holding it), or a colours section's data — the store's
    own shapes, read in that order (the marker list's homes)."""
    if not isinstance(doc, dict):
        return None
    candidates = [doc.get("colours")]
    facets = doc.get("facets")
    if isinstance(facets, dict):
        candidates.append(facets.get("colours"))
    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("colours")
        if isinstance(section, dict):
            data = section.get("data")
            if isinstance(data, dict):
                candidates.append(data.get("colours"))
    for cand in candidates:
        if isinstance(cand, dict):
            cand = cand.get("colours")
        if isinstance(cand, (list, tuple)) and cand:
            return validate_colours(list(cand))
    return None


def load_spec(data) -> list[dict]:
    """A colour assignment list out of a spec document: a bare list,
    a {colours: [...]} object, or a whole subject record."""
    if isinstance(data, (list, tuple)):
        return validate_colours(list(data))
    if isinstance(data, dict):
        found = colours_from_subject(data)
        if found is not None:
            return found
        if "colours" in data:
            return validate_colours(data["colours"])
    raise ValueError("the spec holds no colour list — a {colours: [...]} "
                     "object, a bare list, or a subject record carrying one")


def _hsv(im: Image.Image):
    """The picture as float HSV planes (hue in degrees, saturation
    and value as shares) plus its figure mask and box — the one read
    the gate and the correction share, so a correction is always
    judged by the instrument that measured the miss."""
    frame = im.convert("RGBA")
    hsv = np.asarray(frame.convert("RGB").convert("HSV")).astype(np.float32)
    h = hsv[:, :, 0] * (360.0 / 255.0)
    s = hsv[:, :, 1] / 255.0
    v = hsv[:, :, 2] / 255.0
    mask = _mask(frame)
    return h, s, v, mask, _bbox(mask)


def _measure(assign: dict, h, s, v, mask, bbox, size) -> dict:
    """One assignment measured: the median colour of its selected
    pixels, its deltas against canon, and the per-leg verdicts."""
    name = assign["name"]
    canon, band = assign["canon"], assign["band"]
    base = {"name": name, "select": _colour_name(assign["select"]),
            "canon": canon, "band": band}
    if bbox is None:
        return {**base, "ok": False, "measured": {}, "deltas": {},
                "problem": "the picture holds no figure to measure colours on"}
    rx0, ry0, rx1, ry1 = _region_box(assign["region"], bbox, size)
    region = np.zeros(mask.shape, dtype=bool)
    region[ry0:ry1, rx0:rx1] = True
    figure = mask & region
    total = int(figure.sum())
    if total == 0:
        return {**base, "ok": False, "measured": {}, "deltas": {},
                "problem": "the assignment's region holds no figure pixels "
                           "to measure"}
    sel = _colour_mask(assign["select"], h, s, v) & figure
    n = int(sel.sum())
    share = n / total
    # The presence floor: the assignment's share of the figure, and
    # the absolute pixel leg — under MIN_PRESENT_PX px there is no
    # colour to take a median of, whatever the share says.
    floor = max(assign["min_share"], MIN_PRESENT_PX / total)
    measured = {"pixels": n, "share": round(share, 4),
                "figure_px": total, "region": [rx0, ry0, rx1, ry1],
                "floor_share": round(floor, 4)}
    if n == 0 or share < floor:
        return {**base, "ok": False, "measured": measured, "deltas": {},
                "problem": f"the locked colour is not present to measure: "
                           f"{n} px wear the selection ({share * 100:.3f}% of "
                           f"the region's figure), the floor is "
                           f"{floor * 100:.3f}%"}
    hues, sats, vals = h[sel], s[sel], v[sel]
    ref = canon.get("hue")
    if ref is None:
        ref = _circular_centre(hues)
    med_delta = float(np.median(_hue_delta(hues, ref)))
    med_hue = (ref + med_delta) % 360.0
    med_sat = float(np.median(sats))
    med_val = float(np.median(vals))
    measured.update({"hue": round(med_hue, 1), "sat": round(med_sat, 4),
                     "val": round(med_val, 4)})
    deltas = {}
    legs = {}
    problems = []
    if "hue" in canon:
        deltas["hue"] = round(med_delta, 1)
        legs["hue"] = abs(med_delta) <= band["hue"]
        if not legs["hue"]:
            problems.append(f"hue measures {med_hue:.1f} degrees, canon is "
                            f"{canon['hue']:g} — a delta of {med_delta:+.1f} "
                            f"degrees against a band of {band['hue']:g}")
    if "sat" in canon:
        d = med_sat - canon["sat"]
        deltas["sat"] = round(d, 4)
        legs["sat"] = abs(d) <= band["sat"]
        if not legs["sat"]:
            problems.append(f"saturation measures {med_sat:.3f}, canon is "
                            f"{canon['sat']:g} — a delta of {d:+.3f} against "
                            f"a band of {band['sat']:g}")
    if "val" in canon:
        d = med_val - canon["val"]
        deltas["val"] = round(d, 4)
        legs["val"] = abs(d) <= band["val"]
        if not legs["val"]:
            text = (f"value measures {med_val:.3f}, canon is "
                    f"{canon['val']:g} — a delta of {d:+.3f} against "
                    f"a band of {band['val']:g}")
            if canon["val"] > 0:
                text += (f" (the colour measures "
                         f"{med_val / canon['val']:.2f}x the canon's "
                         f"brightness)")
            problems.append(text)
    return {**base, "ok": all(legs.values()), "measured": measured,
            "deltas": deltas, "legs": legs,
            "problem": "; ".join(problems) if problems else None}


def check_colours(im: Image.Image, colours) -> dict:
    """The colour gate over one sprite: every assignment measured in
    declared order. Returns the per-check Verify piece
    {ok, measurements, problems, note}."""
    assigns = validate_colours(colours)
    h, s, v, mask, bbox = _hsv(im)
    rows = [_measure(a, h, s, v, mask, bbox, im.size) for a in assigns]
    problems = [f"the {r['name']} colour does not land as locked: "
                f"{r['problem']}" for r in rows if not r["ok"]]
    ok = not problems
    first = next((r["name"] for r in rows if not r["ok"]), None)
    note = ("every locked colour lands inside its band" if ok else
            f"first failing assignment: {first}")
    return {"ok": ok,
            "measurements": {"figure_px": int(mask.sum()),
                             "assignments": rows},
            "problems": problems, "note": note}


def colours_report(im: Image.Image, colours) -> dict:
    """The colour gate as a standalone Verify result: {ok, fail,
    checked, message, assignments, figure_px, notProven}."""
    check = check_colours(im, colours)
    m = check["measurements"]
    n = len(m["assignments"])
    if check["ok"]:
        message = (f"All {n} locked colour(s) land inside their bands: "
                   + ", ".join(r["name"] for r in m["assignments"]) + ".")
    else:
        message = ("The sprite's locked colours do not all land as locked: "
                   + "; ".join(check["problems"]) + ".")
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["each locked colour assignment's selected pixels, "
                        "their median hue (circular, around canon), "
                        "saturation and value against the canon colour, "
                        "in the declared order"],
            "message": message, "assignments": m["assignments"],
            "figure_px": m["figure_px"],
            "notProven": not_proven(COLOURGATE_NOT_PROVEN)}


def correct_colours(im: Image.Image, colours) -> tuple[Image.Image, dict]:
    """The correction: each failing assignment's selected pixels are
    moved by their measured delta — hue rotated so the selection's
    median lands on canon, saturation shifted by its delta, value
    scaled by its ratio — and the corrected picture is re-gated.
    Returns (the corrected picture, the report): the report carries
    the before and after gate verdicts and, per assignment, the
    shifts actually applied (or why none were). Assignments are
    applied in declared order, each measured against the picture the
    ones before it left."""
    assigns = validate_colours(colours)
    before = check_colours(im, assigns)
    frame = im.convert("RGBA")
    h, s, v, mask, bbox = _hsv(frame)
    h = h.copy()
    s = s.copy()
    v = v.copy()
    applied = []
    for assign in assigns:
        row = _measure(assign, h, s, v, mask, bbox, frame.size)
        entry = {"name": assign["name"], "applied": False,
                 "shifts": {}, "before": row["measured"]}
        if row["ok"]:
            entry["reason"] = "already inside its band — untouched"
            applied.append(entry)
            continue
        if "hue" not in row["measured"] or "pixels" not in row["measured"]:
            entry["reason"] = row["problem"]
            applied.append(entry)
            continue
        rx0, ry0, rx1, ry1 = _region_box(assign["region"], bbox, frame.size)
        region = np.zeros(mask.shape, dtype=bool)
        region[ry0:ry1, rx0:rx1] = True
        sel = _colour_mask(assign["select"], h, s, v) & mask & region
        if not sel.any():
            entry["reason"] = row["problem"]
            applied.append(entry)
            continue
        canon = assign["canon"]
        shifts = {}
        if "hue" in canon and not row["legs"].get("hue", True):
            delta = -float(np.median(_hue_delta(h[sel], canon["hue"])))
            h[sel] = (h[sel] + delta) % 360.0
            shifts["hue_degrees"] = round(delta, 1)
        if "sat" in canon and not row["legs"].get("sat", True):
            delta = canon["sat"] - float(np.median(s[sel]))
            s[sel] = np.clip(s[sel] + delta, 0.0, 1.0)
            shifts["sat"] = round(delta, 4)
        if "val" in canon and not row["legs"].get("val", True):
            med = float(np.median(v[sel]))
            if med > 0:
                ratio = canon["val"] / med
                v[sel] = np.clip(v[sel] * ratio, 0.0, 1.0)
                shifts["val_ratio"] = round(ratio, 4)
        entry["applied"] = bool(shifts)
        entry["shifts"] = shifts
        if not shifts:
            entry["reason"] = row["problem"]
        applied.append(entry)
    hsv8 = np.stack([h * (255.0 / 360.0), s * 255.0, v * 255.0],
                    axis=2).round().astype(np.uint8)
    rgb = np.asarray(Image.fromarray(hsv8, "HSV").convert("RGB"))
    alpha = np.asarray(frame)[:, :, 3]
    out = Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")
    after = check_colours(out, assigns)
    bm, am = before["measurements"], after["measurements"]
    fixed = [b["name"] for b, a in zip(bm["assignments"], am["assignments"])
             if not b["ok"] and a["ok"]]
    standing = [r["name"] for r in am["assignments"] if not r["ok"]]
    if after["ok"]:
        message = ("Every locked colour now lands inside its band"
                   + (f"; corrected: {', '.join(fixed)}" if fixed else "")
                   + ".")
    else:
        message = ("Corrected: " + (", ".join(fixed) if fixed else "none")
                   + ". Still outside its band: "
                   + "; ".join(after["problems"]) + ".")
    report = {"ok": after["ok"], "fail": not after["ok"],
              "checked": ["each failing assignment's selected pixels, "
                          "moved by their measured delta against canon, "
                          "then the whole gate re-run on the result"],
              "message": message, "corrections": applied,
              "before": bm["assignments"], "after": am["assignments"],
              "figure_px": am["figure_px"],
              "notProven": not_proven(COLOURGATE_NOT_PROVEN)}
    return out, report
