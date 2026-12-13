"""The prop-set gate: the pieces of one tracked object, measured as a set.

Some objects are drawn as separate sprites that a viewer has to track
as one thing — a weapon that splits into its pieces and comes back
together above all. Their design rests on a tracking constraint: the
pieces differ in **silhouette**, in **colour**, and in **station**
(where each sits in the whole, and how much of the whole it is), whole
and split. That constraint killed more than one candidate design on
paper — and then, in the Video B production, the pieces themselves
were drawn in code by the production layer and never generated
through DepthDriver at all, so the constraint held only over
hand-made drawings and no gate ever measured a generated set against
it (issue #1107). This module is the gate, in the guide checker's and
the proportion gate's tradition: pure image work, no model, no GPU,
results in the Verify shape with the numbers published.

The set is declared as a **spec**: one entry per piece, in the order
the pictures are given — a name, the piece's declared colour (an RGB
anchor: its material colour), optionally an accent colour with a
minimum share (a handle is wood, and its end-cap is magenta: the body
colour identifies the piece, the accent has to be *present*), the
piece's expected share of the set's total opaque area, and its
station — where its centre sits along the assembled object's long
axis, 0 to 1. The gate measures:

* **Per piece (split)** — the silhouette (opaque pixels, bounding
  box, fill, aspect) and the colour: the share of the piece's pixels
  within a Lab distance of its declared anchor must clear a floor,
  and must beat the share near every *other* piece's anchor — a
  piece is its colour, not a neighbour's. An accent, when declared,
  must be present above its floor.
* **Between pieces (split)** — every pair of silhouettes, warped to
  one box and compared: the shape distance (1 − IoU, so the distance
  prices outline and proportions together) must clear a minimum.
  Two pieces a viewer could confuse fail, however well each matches
  its own declaration.
* **Station (split)** — each piece's measured share of the set's
  total opaque area against its declared share, inside a band.
* **Station (whole)** — when an assembled picture is supplied, its
  opaque pixels are segmented by nearest declared colour (anchors
  and accents), each piece's region centroid is projected onto the
  silhouette's long axis, and the measured stations are gated
  against the declared ones: the declared order must hold and each
  station must land inside its band.

The generation path this gates is the existing one: each piece is
made by the still workflows through the generate action with its own
prompt, finished with `snap`, and the set answers to this gate — in a
recipe's ops chain (`prop-set`), under `tune`, or standalone
(`dd img prop-set`). What the gate does not prove is in the result's
`notProven`: it measures stills against a declaration; whether a
viewer can track the pieces in motion is a person's judgement on the
assembled, moving object.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import PROPSET_NOT_PROVEN, not_proven

from . import color as _color
from .guidecheck import _mask

# The colour floor: at least this share of a piece's opaque pixels
# must sit within ANCHOR_DELTA_E (CIE Lab) of its declared anchor.
# Measured on a hand-drawn reference set (a gold ball, a steel chain,
# a wooden handle): the shares were 0.98, 1.00 and 0.75 — the floor
# sits well under the weakest honest piece and far above the ~0.00 a
# wrong-colour piece scores against a neighbour's anchor.
ANCHOR_MIN_SHARE = 0.50
ANCHOR_DELTA_E = 25.0
# An accent colour (a handle's end-cap) must be at least this present
# when the spec declares one. The reference handle's cap measured
# 0.21 of its pixels.
ACCENT_MIN_SHARE = 0.05
# The silhouette distance floor: two pieces' masks, warped to one
# box, must differ by at least this much (1 - IoU). The reference
# set's pairs measured 0.46-0.62; a duplicated silhouette is ~0.
SHAPE_MIN_DISTANCE = 0.25
SHAPE_BOX = 48
# The station bands: a piece's share of the set's area, and its
# station along the assembled object's axis, may sit this far from
# the declared value (share points / axis share).
AREA_SHARE_BAND = 0.10
STATION_BAND = 0.12


def _frames(frames) -> list[Image.Image]:
    out = [f.convert("RGBA") if isinstance(f, Image.Image)
           else Image.fromarray(np.asarray(f), "RGBA") for f in frames]
    if not out:
        raise ValueError("a prop set needs at least one piece")
    return out


def _spec(spec, n: int) -> list[dict]:
    """Validate the declared spec against the pictures: one entry per
    piece, each a mapping with a name, a colour anchor, an expected
    area share and a station. Returns the entries with defaults
    filled (accent share floor). Raises in plain words."""
    entries = list(spec.get("pieces", spec) if isinstance(spec, dict) else spec)
    if len(entries) != n:
        raise ValueError(f"the spec declares {len(entries)} piece(s) for {n} picture(s) "
                         f"— one entry per piece, in the pictures' order")
    seen: set[str] = set()
    out = []
    for i, e in enumerate(entries):
        if not isinstance(e, dict) or "name" not in e or "colour" not in e:
            raise ValueError(f"spec entry {i + 1} needs a name and a colour anchor")
        name = str(e["name"])
        if name in seen:
            raise ValueError(f"the spec names two pieces {name!r} — names must differ")
        seen.add(name)
        colour = tuple(int(v) for v in e["colour"])
        if len(colour) != 3:
            raise ValueError(f"piece {name!r}: the colour anchor is an RGB triple")
        row = {"name": name, "colour": colour,
               "area_share": float(e.get("area_share", 0.0)),
               "station": float(e.get("station", 0.0))}
        if e.get("accent") is not None:
            row["accent"] = tuple(int(v) for v in e["accent"])
            row["accent_min"] = float(e.get("accent_min", ACCENT_MIN_SHARE))
        out.append(row)
    total = sum(r["area_share"] for r in out)
    if abs(total - 1.0) > 0.05:
        raise ValueError(f"the declared area shares add to {total:.2f}, not 1.00 "
                         f"— they are shares of one set")
    return out


def _share_near(rgb: np.ndarray, mask: np.ndarray, anchor) -> float:
    """The share of the masked pixels within ANCHOR_DELTA_E of `anchor`."""
    if not mask.any():
        return 0.0
    return float((_color.delta_e(rgb, [anchor])[mask] <= ANCHOR_DELTA_E).mean())


def measure_piece(im: Image.Image) -> dict | None:
    """One piece's silhouette and colour, measured: opaque pixels,
    bounding box, fill, aspect, the median colour of the opaque
    pixels. None when the picture holds no silhouette at all."""
    rgba = im.convert("RGBA")
    mask = _mask(rgba)
    if not mask.any():
        return None
    ys, xs = np.nonzero(mask)
    w = int(xs.max() - xs.min() + 1)
    h = int(ys.max() - ys.min() + 1)
    px = np.asarray(rgba.convert("RGB"))[mask]
    return {"opaque_px": int(mask.sum()), "bbox": [int(xs.min()), int(ys.min()), w, h],
            "fill": round(float(mask.sum()) / (w * h), 4),
            "aspect": round(w / h, 4),
            "median_colour": [int(v) for v in np.median(px, axis=0)],
            "_mask": mask}


def _shape(mask: np.ndarray) -> np.ndarray:
    """A silhouette warped to the common box: the comparison prices
    outline and proportions together, so a round piece and a tall
    piece of one outline still differ."""
    ys, xs = np.nonzero(mask)
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    im = Image.fromarray((crop * 255).astype(np.uint8))
    return np.asarray(im.resize((SHAPE_BOX, SHAPE_BOX), Image.BILINEAR)) > 127


def shape_distance(mask_a: np.ndarray, mask_b: np.ndarray) -> float:
    """1 − IoU of the two silhouettes in the common box."""
    a, b = _shape(mask_a), _shape(mask_b)
    union = int((a | b).sum())
    return round(1.0 - int((a & b).sum()) / union, 4) if union else 0.0


def _stations(assembled: Image.Image, spec: list[dict]) -> tuple[dict, list[str]]:
    """The whole view: segment the assembled picture's opaque pixels
    by nearest declared colour, project each piece's centroid onto
    the silhouette's long axis. Returns ({name: station}, problems) —
    a piece no pixel claims is a problem, named."""
    rgba = assembled.convert("RGBA")
    mask = _mask(rgba)
    problems: list[str] = []
    if not mask.any():
        return {}, ["the assembled picture shows no silhouette to measure"]
    rgb = np.asarray(rgba.convert("RGB"))
    anchors: list[tuple[int, tuple]] = []
    for i, e in enumerate(spec):
        anchors.append((i, e["colour"]))
        if "accent" in e:
            anchors.append((i, e["accent"]))
    dists = np.stack([_color.delta_e(rgb, [a]) for _i, a in anchors])
    owner = np.argmin(dists, axis=0)
    nearest = np.min(dists, axis=0)
    claimed = mask & (nearest <= ANCHOR_DELTA_E)
    ys, xs = np.nonzero(mask)
    along_x = (xs.max() - xs.min()) >= (ys.max() - ys.min())
    lo = float(xs.min() if along_x else ys.min())
    span = float((xs.max() - xs.min()) if along_x else (ys.max() - ys.min())) or 1.0
    stations: dict[str, float] = {}
    for i, e in enumerate(spec):
        mine = [k for k, (pi, _a) in enumerate(anchors) if pi == i]
        sel = np.isin(owner, mine) & claimed
        if not sel.any():
            problems.append(f"no pixel of the assembled picture reads as {e['name']!r} "
                            f"(its declared colour claims nothing) — the piece is missing "
                            f"from the whole, or drawn in another colour")
            continue
        cys, cxs = np.nonzero(sel)
        centre = float(cxs.mean() if along_x else cys.mean())
        stations[e["name"]] = round((centre - lo) / span, 4)
    return stations, problems


def check_prop_set(frames, spec, *, assembled=None,
                   anchor_min: float | None = None, shape_min: float | None = None,
                   area_band: float | None = None, station_band: float | None = None) -> dict:
    """The prop-set gate over a set of piece pictures and their
    declared spec (see the module docstring). `assembled`, when
    given, is a picture of the whole object the pieces compose.
    Returns the per-check Verify piece {ok, measurements, problems,
    note}; a problem names its piece, its measure and its numbers."""
    ims = _frames(frames)
    spec = _spec(spec, len(ims))
    anchor_min = ANCHOR_MIN_SHARE if anchor_min is None else float(anchor_min)
    shape_min = SHAPE_MIN_DISTANCE if shape_min is None else float(shape_min)
    area_band = AREA_SHARE_BAND if area_band is None else float(area_band)
    station_band = STATION_BAND if station_band is None else float(station_band)
    problems: list[str] = []
    measured = [measure_piece(im) for im in ims]
    total = sum(m["opaque_px"] for m in measured if m)
    pieces: list[dict] = []
    for e, m, im in zip(spec, measured, ims):
        if m is None:
            problems.append(f"piece {e['name']!r} shows no silhouette to measure")
            pieces.append({"name": e["name"], "empty": True})
            continue
        rgb = np.asarray(im.convert("RGB"))
        mask = m["_mask"]
        row = {k: v for k, v in m.items() if k != "_mask"}
        row["name"] = e["name"]
        row["anchor_share"] = round(_share_near(rgb, mask, e["colour"]), 4)
        row["area_share"] = round(m["opaque_px"] / total, 4) if total else 0.0
        others = [(o["name"], round(_share_near(rgb, mask, o["colour"]), 4))
                  for o in spec if o["name"] != e["name"]]
        row["nearest_other"] = max(others, key=lambda t: t[1]) if others else None
        if row["anchor_share"] < anchor_min:
            problems.append(f"piece {e['name']!r} is not its declared colour: "
                            f"{row['anchor_share']:.0%} of its pixels sit near the declared "
                            f"anchor {e['colour']}, under the {anchor_min:.0%} floor "
                            f"(its median colour measures {row['median_colour']})")
        if row["nearest_other"] and row["nearest_other"][1] >= row["anchor_share"]:
            problems.append(f"piece {e['name']!r} reads as {row['nearest_other'][0]!r} "
                            f"at least as much as itself: {row['nearest_other'][1]:.0%} of "
                            f"its pixels sit near that piece's colour against "
                            f"{row['anchor_share']:.0%} near its own — the two pieces "
                            f"cannot be told apart by colour")
        if "accent" in e:
            row["accent_share"] = round(_share_near(rgb, mask, e["accent"]), 4)
            if row["accent_share"] < e["accent_min"]:
                problems.append(f"piece {e['name']!r} is missing its declared accent: "
                                f"{row['accent_share']:.0%} of its pixels sit near the "
                                f"accent {e['accent']}, under the {e['accent_min']:.0%} floor")
        if abs(row["area_share"] - e["area_share"]) > area_band:
            problems.append(f"piece {e['name']!r} takes {row['area_share']:.0%} of the "
                            f"set's area against a declared {e['area_share']:.0%} — "
                            f"outside the {area_band:.0%} band, so its station in the "
                            f"set's proportions is not the declared one")
        pieces.append(row)
    pairs: list[dict] = []
    live = [(e, m) for e, m in zip(spec, measured) if m]
    for i in range(len(live)):
        for j in range(i + 1, len(live)):
            d = shape_distance(live[i][1]["_mask"], live[j][1]["_mask"])
            pairs.append({"a": live[i][0]["name"], "b": live[j][0]["name"], "distance": d})
            if d < shape_min:
                problems.append(f"pieces {live[i][0]['name']!r} and {live[j][0]['name']!r} "
                                f"are too alike in silhouette: a shape distance of {d:.2f} "
                                f"against a floor of {shape_min:.2f} — a viewer tracking "
                                f"the set cannot tell them apart by outline")
    stations = None
    if assembled is not None:
        stations, st_problems = _stations(assembled.convert("RGBA")
                                          if isinstance(assembled, Image.Image)
                                          else Image.fromarray(np.asarray(assembled), "RGBA"), spec)
        problems += st_problems
        declared = sorted(spec, key=lambda e: e["station"])
        order = [e["name"] for e in declared if e["name"] in stations]
        measured_order = sorted(order, key=lambda nm: stations[nm])
        if order != measured_order:
            problems.append(f"the assembled whole's stations run {measured_order}, not "
                            f"the declared order {order} — the pieces sit in the wrong "
                            f"places along the object")
        for e in declared:
            if e["name"] in stations and abs(stations[e["name"]] - e["station"]) > station_band:
                problems.append(f"piece {e['name']!r} sits at station "
                                f"{stations[e['name']]:.2f} of the assembled whole against "
                                f"a declared {e['station']:.2f} — outside the "
                                f"{station_band:.2f} band")
    return {"ok": not problems,
            "measurements": {"pieces": pieces, "pairs": pairs, "stations": stations,
                             "bands": {"anchor_min": anchor_min, "shape_min": shape_min,
                                       "area_band": area_band, "station_band": station_band}},
            "problems": problems,
            "note": None if assembled is not None else
                    "no assembled picture was given — the stations were gated on the "
                    "split pieces' area shares only, not on the whole"}


def prop_set_report(frames, spec, *, assembled=None, **bands) -> dict:
    """The prop-set gate as a standalone Verify result: {ok, fail,
    checked, message, pieces, pairs, stations, notProven}."""
    check = check_prop_set(frames, spec, assembled=assembled, **bands)
    m = check["measurements"]
    n = len(m["pieces"])
    if check["ok"]:
        message = (f"The {n} piece(s) hold the set's tracking constraint: each is its "
                   f"declared colour, every pair of silhouettes sits at least "
                   f"{m['bands']['shape_min']:.2f} apart, and the stations — split "
                   f"shares" + (" and the assembled whole's order" if m["stations"] else "")
                   + " — match the declaration.")
    else:
        message = ("The set does not hold its tracking constraint: "
                   + "; ".join(check["problems"]) + ".")
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["each piece's silhouette (opaque pixels, bounding box, fill, aspect)",
                        "each piece's colour against its declared anchor, and against "
                        "every other piece's anchor",
                        "each declared accent's presence",
                        "every pair of silhouettes' shape distance",
                        "each piece's share of the set's area against its declared share",
                        "the assembled whole's stations, when a whole picture is given"],
            "message": message, "pieces": m["pieces"], "pairs": m["pairs"],
            "stations": m["stations"], "bands": m["bands"], "note": check["note"],
            "notProven": not_proven(PROPSET_NOT_PROVEN)}
