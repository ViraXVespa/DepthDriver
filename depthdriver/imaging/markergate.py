"""The marker gate: a generated subject sprite checked against its
subject's locked markers, at the size it will be staged.

A subject's identity rides on a short list of features that must read
— a skull face, a ribcage with its orb, a robe of a locked colour —
in a priority order the subject's record declares. Nothing in the
generation chain used to check them: the one production gate was an
eye-check, and it read the *generation* image, so a sprite whose
markers never survived the trip to staged size was staged on a record
claiming they read (issue #1109: the staged sprite carried no skull,
no ribcage, no orb, at 98x210, while its record said all three read
at final scale). This module is the missing instrument, in the guide
checker's tradition: pure image work, no model, no GPU, results in
the Verify shape with the numbers published.

* **Staged size first** — the sprite is rendered at the staged size
  (the size it will be shown at) before anything is measured, with
  the nearest-neighbour rendering sprite staging uses. A marker that
  only exists at generation size is a marker the audience never
  sees, and the gate says so.
* **Markers are data** — a marker names a region of the figure (as
  shares of the figure's bounding box, so the same list serves any
  size) and one or more probes. A probe measures one thing: a
  `share` (the share of the region's figure pixels wearing a
  colour), a `blob` (compact masses of a colour, sized as shares of
  the whole figure — an orb, an eye, a socket: a wash of the colour
  is not the feature, and a speck below the floor is not legible),
  or `bands` (horizontal runs of a colour across a strip — rib arcs
  read as repeated light bands over shadow). Colours are named
  classes (bone, red, purple, gold, tan, ...) or a caller's own
  hue/saturation/value window. The list rides on the subject record
  — canonically in its `markers` section
  (`sections.markers.data.markers`, the home `markers_from_subject`
  prefers; a `markers` facet or a top-level `markers` list still
  reads) — or in a spec file.
* **Verdicts carry their basis** — every probe reports what it
  measured against what the marker needs, and the report names the
  first failing marker in the declared priority order. A gate that
  passes a sprite whose declared markers do not measure is the
  failure this module exists to kill, so the numbers are the
  deliverable, not an adjective about them.
"""
from __future__ import annotations

from collections import deque

import numpy as np
from PIL import Image

from depthdriver.core.notproven import MARKERGATE_NOT_PROVEN, not_proven

from .guidecheck import _bbox, _mask

# Named colour classes: hue ranges in degrees (None = any hue), then
# saturation and value ranges, all as shares. Read in HSV, the space
# the classes are described in: bone is pale and unsaturated, an orb's
# red is saturated crimson-to-scarlet, a robe's purple is hue-locked.
COLOUR_CLASSES: dict[str, tuple] = {
    "bone": (None, (0.0, 0.38), (0.70, 1.0)),
    "white": (None, (0.0, 0.18), (0.85, 1.0)),
    "silver": (None, (0.0, 0.30), (0.50, 0.92)),
    "grey": (None, (0.0, 0.30), (0.25, 0.75)),
    "gray": (None, (0.0, 0.30), (0.25, 0.75)),
    "dark": (None, (0.0, 1.0), (0.0, 0.22)),
    "black": (None, (0.0, 1.0), (0.0, 0.10)),
    "red": (((336.0, 360.0), (0.0, 14.0)), (0.42, 1.0), (0.22, 1.0)),
    "orange": (((14.0, 40.0),), (0.45, 1.0), (0.30, 1.0)),
    "gold": (((30.0, 64.0),), (0.42, 1.0), (0.42, 1.0)),
    "tan": (((16.0, 52.0),), (0.22, 0.78), (0.32, 0.88)),
    "brown": (((10.0, 40.0),), (0.30, 1.0), (0.08, 0.45)),
    "yellow": (((45.0, 70.0),), (0.45, 1.0), (0.50, 1.0)),
    "green": (((70.0, 165.0),), (0.30, 1.0), (0.15, 1.0)),
    "teal": (((165.0, 195.0),), (0.30, 1.0), (0.15, 1.0)),
    "blue": (((195.0, 252.0),), (0.30, 1.0), (0.15, 1.0)),
    "purple": (((252.0, 322.0),), (0.28, 1.0), (0.10, 1.0)),
    "magenta": (((300.0, 345.0),), (0.35, 1.0), (0.25, 1.0)),
    "pink": (((330.0, 360.0), (0.0, 12.0)), (0.12, 0.62), (0.60, 1.0)),
}

_PROBE_KINDS = ("share", "blob", "bands")


def _colour_mask(spec, h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The boolean mask of one colour: a class name, a list of class
    names (their union), or a caller's own window
    {hue: [lo, hi] or [[lo, hi], ...], sat: [lo, hi], val: [lo, hi]}."""
    if isinstance(spec, (list, tuple)):
        out = np.zeros(h.shape, dtype=bool)
        for one in spec:
            out |= _colour_mask(one, h, s, v)
        return out
    if isinstance(spec, dict):
        hues = spec.get("hue")
        sat = spec.get("sat", (0.0, 1.0))
        val = spec.get("val", (0.0, 1.0))
    elif isinstance(spec, str) and spec in COLOUR_CLASSES:
        hues, sat, val = COLOUR_CLASSES[spec]
    else:
        raise ValueError(f"unknown colour {spec!r} — a class name "
                         f"({', '.join(sorted(COLOUR_CLASSES))}) or a "
                         "{hue, sat, val} window")
    out = (s >= sat[0]) & (s <= sat[1]) & (v >= val[0]) & (v <= val[1])
    if hues is not None:
        hue_ok = np.zeros(h.shape, dtype=bool)
        for lo, hi in hues:
            hue_ok |= (h >= lo) & (h <= hi)
        out &= hue_ok
    return out


def _colour_name(spec) -> str:
    if isinstance(spec, str):
        return spec
    if isinstance(spec, (list, tuple)):
        return "+".join(_colour_name(one) for one in spec)
    return "custom"


def _blobs(mask: np.ndarray) -> list[int]:
    """The sizes of the 4-connected masses in a boolean mask, largest
    first. Staged sprites are small; a flood fill over the mask's own
    pixels is the whole cost."""
    seen = np.zeros(mask.shape, dtype=bool)
    sizes: list[int] = []
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if seen[y0, x0]:
            continue
        queue = deque([(y0, x0)])
        seen[y0, x0] = True
        n = 0
        while queue:
            y, x = queue.popleft()
            n += 1
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if (0 <= yy < mask.shape[0] and 0 <= xx < mask.shape[1]
                        and mask[yy, xx] and not seen[yy, xx]):
                    seen[yy, xx] = True
                    queue.append((yy, xx))
        sizes.append(n)
    return sorted(sizes, reverse=True)


def _region_box(region: dict | None, bbox, whole: tuple[int, int]) -> tuple[int, int, int, int]:
    """A region {x: [lo, hi], y: [lo, hi]} as shares of the figure's
    bounding box, in pixels. No region = the whole figure."""
    x0, y0, x1, y1 = bbox
    w, h = x1 - x0, y1 - y0
    if not region:
        return x0, y0, x1, y1
    fx = region.get("x", (0.0, 1.0))
    fy = region.get("y", (0.0, 1.0))
    return (x0 + int(fx[0] * w), y0 + int(fy[0] * h),
            x0 + int(fx[1] * w), y0 + int(fy[1] * h))


def _probe(probe: dict, ctx: dict) -> dict:
    """One probe measured: {kind, colour, ok, measured, need} where
    `measured` and `need` are the numbers the verdict rests on."""
    kind = probe.get("kind")
    if kind not in _PROBE_KINDS:
        raise ValueError(f"unknown probe kind {kind!r} — one of "
                         f"{', '.join(_PROBE_KINDS)}")
    colour = probe.get("colour")
    if colour is None:
        raise ValueError(f"a {kind} probe names a colour")
    bbox = ctx["bbox"]
    rx0, ry0, rx1, ry1 = _region_box(probe.get("region") or ctx["region"], bbox, ctx["size"])
    figure = ctx["figure"][ry0:ry1, rx0:rx1]
    n = int(figure.sum())
    name = _colour_name(colour)
    base = {"kind": kind, "colour": name,
            "region": [rx0, ry0, rx1, ry1], "figure_px": n}
    if n == 0:
        return {**base, "ok": False, "measured": {}, "need": {},
                "problem": "the region holds no figure pixels to measure"}
    match = _colour_mask(colour, ctx["h"][ry0:ry1, rx0:rx1],
                         ctx["s"][ry0:ry1, rx0:rx1], ctx["v"][ry0:ry1, rx0:rx1]) & figure
    if kind == "share":
        need = float(probe.get("min", 0.0))
        got = int(match.sum()) / n
        return {**base, "ok": got >= need,
                "measured": {"share": round(got, 4)}, "need": {"min_share": need},
                "problem": None if got >= need else
                f"{name} covers {got * 100:.1f}% of the region's figure, "
                f"the marker needs {need * 100:.1f}%"}
    if kind == "blob":
        total = ctx["figure_px"]
        lo = float(probe.get("min", 0.0005))
        hi = probe.get("max")
        hi = float(hi) if hi is not None else None
        count = int(probe.get("count", 1))
        sizes = _blobs(match)
        inside = [z for z in sizes if z >= lo * total and (hi is None or z <= hi * total)]
        got = len(inside)
        need = {"min_share": lo, "count": count}
        if hi is not None:
            need["max_share"] = hi
        problem = None
        if got < count:
            biggest = round(sizes[0] / total, 4) if sizes else 0.0
            problem = (f"{got} {name} mass(es) of a legible size in the region, "
                       f"the marker needs {count} (largest mass present is "
                       f"{biggest * 100:.2f}% of the figure, the legible floor "
                       f"is {lo * 100:.2f}%)")
        return {**base, "ok": got >= count,
                "measured": {"blobs": got,
                             "blob_shares": [round(z / total, 4) for z in inside[:8]]},
                "need": need, "problem": problem}
    # bands: horizontal runs of the colour across the region's rows
    row_need = float(probe.get("row_share", 0.15))
    need = int(probe.get("min", 1))
    bands = 0
    above = False
    tallest = 0
    run = 0
    for y in range(match.shape[0]):
        row_fig = int(figure[y].sum())
        share = (int(match[y].sum()) / row_fig) if row_fig >= 3 else 0.0
        if share >= row_need:
            run += 1
            if not above:
                bands += 1
                above = True
        else:
            tallest = max(tallest, run)
            run = 0
            above = False
    tallest = max(tallest, run)
    return {**base, "ok": bands >= need,
            "measured": {"bands": bands, "tallest_band_rows": tallest},
            "need": {"min_bands": need, "row_share": row_need},
            "problem": None if bands >= need else
            f"{bands} horizontal {name} band(s) across the region, "
            f"the marker needs {need}"}


def _validate_region(region, owner: str) -> None:
    """A region checked as data: an {x: [lo, hi], y: [lo, hi]} object
    whose axes are pairs of shares of the figure, each share between
    0 and 1, low before high. Raises ValueError in plain words on
    anything else — a region outside the figure, reversed, or
    malformed is a spec error named here, never a box _region_box
    silently truncates or wraps into the box the caller did not ask
    for (issue #1716)."""
    if region is None:
        return
    if not isinstance(region, dict):
        raise ValueError(f"{owner}: a region is an "
                         "{x: [lo, hi], y: [lo, hi]} object of shares "
                         "of the figure")
    for axis, pair in region.items():
        if axis not in ("x", "y"):
            raise ValueError(f"{owner}: a region names only x and y "
                             f"axes, not {axis!r}")
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                or any(isinstance(v, bool)
                       or not isinstance(v, (int, float)) for v in pair)):
            raise ValueError(f"{owner}: region {axis} is {pair!r} — a "
                             "[lo, hi] pair of shares of the figure")
        lo, hi = pair
        if not 0.0 <= lo <= hi <= 1.0:
            raise ValueError(f"{owner}: region {axis} is "
                             f"[{lo}, {hi}] — shares of the figure run "
                             "from 0 to 1, low before high")


def validate_markers(markers) -> list[dict]:
    """A marker list checked as data, in the declared priority order:
    each marker a name, an optional region, a non-empty probes list,
    and a need of all (default) or any. Raises ValueError in plain
    words on anything else."""
    if not isinstance(markers, (list, tuple)) or not markers:
        raise ValueError("a marker gate needs a non-empty marker list")
    out = []
    for i, m in enumerate(markers):
        if not isinstance(m, dict) or not m.get("name"):
            raise ValueError(f"marker {i + 1} has no name")
        probes = m.get("probes")
        if not isinstance(probes, (list, tuple)) or not probes:
            raise ValueError(f"marker {m['name']!r} declares no probes")
        need = m.get("need", "all")
        if need not in ("all", "any"):
            raise ValueError(f"marker {m['name']!r}: need is {need!r} — all or any")
        _validate_region(m.get("region"), f"marker {m['name']!r}")
        for p in probes:
            if not isinstance(p, dict) or p.get("kind") not in _PROBE_KINDS:
                raise ValueError(f"marker {m['name']!r}: a probe's kind is one of "
                                 f"{', '.join(_PROBE_KINDS)}")
            if p.get("colour") is None:
                raise ValueError(f"marker {m['name']!r}: a probe names a colour")
            _validate_region(p.get("region"),
                             f"marker {m['name']!r} (a probe)")
        out.append({"name": str(m["name"]), "region": m.get("region"),
                    "probes": list(probes), "need": need})
    return out


def markers_from_subject(doc) -> list[dict] | None:
    """The locked marker list a subject record carries, or None. The
    list's canonical home is the record's `markers` section —
    `sections.markers.data.markers`, a built-in section beside
    `sections.pictures` (issue #1123; the subject schema and
    design/game-data.md name it there) — and that home is read
    first, so a record carrying both the section and an older home
    is gated on the section's list. The older homes still read when
    the section is absent: a `markers` facet (the list itself, or an
    object holding it), then a top-level `markers` list."""
    if not isinstance(doc, dict):
        return None
    candidates = []
    sections = doc.get("sections")
    if isinstance(sections, dict):
        section = sections.get("markers")
        if isinstance(section, dict):
            data = section.get("data")
            if isinstance(data, dict):
                candidates.append(data.get("markers"))
    facets = doc.get("facets")
    if isinstance(facets, dict):
        candidates.append(facets.get("markers"))
    candidates.append(doc.get("markers"))
    for cand in candidates:
        if isinstance(cand, dict):
            cand = cand.get("markers")
        if isinstance(cand, (list, tuple)) and cand:
            return validate_markers(list(cand))
    return None


def load_spec(data) -> list[dict]:
    """A marker list out of a spec document: a bare list, a
    {markers: [...]} object, or a whole subject record."""
    if isinstance(data, (list, tuple)):
        return validate_markers(list(data))
    if isinstance(data, dict):
        found = markers_from_subject(data)
        if found is not None:
            return found
        if "markers" in data:
            return validate_markers(data["markers"])
    raise ValueError("the spec holds no marker list — a {markers: [...]} "
                     "object, a bare list, or a subject record carrying one")


def _staged(im: Image.Image, staged) -> Image.Image:
    """The sprite rendered at the size it will be staged: nearest
    neighbour, the rendering sprite staging uses. No staged size =
    the picture as given (its own size is then the staged size)."""
    if staged is None:
        return im
    w, h = int(staged[0]), int(staged[1])
    if w <= 0 or h <= 0:
        raise ValueError("a staged size names a positive width and height")
    if im.size == (w, h):
        return im
    return im.resize((w, h), Image.NEAREST)


def check_markers(im: Image.Image, markers, *, staged=None) -> dict:
    """The marker gate over one sprite: render at the staged size,
    read the figure, measure every marker's probes in declared
    order. Returns the per-check Verify piece
    {ok, measurements, problems, note}."""
    marks = validate_markers(markers)
    frame = _staged(im.convert("RGBA"), staged)
    mask = _mask(frame)
    bbox = _bbox(mask)
    if bbox is None:
        return {"ok": False,
                "measurements": {"staged_size": list(frame.size), "markers": []},
                "problems": ["the picture holds no figure to read markers on"],
                "note": "no figure"}
    hsv = np.asarray(frame.convert("RGB").convert("HSV")).astype(np.float32)
    ctx = {"h": hsv[:, :, 0] * (360.0 / 255.0), "s": hsv[:, :, 1] / 255.0,
           "v": hsv[:, :, 2] / 255.0, "figure": mask, "bbox": bbox,
           "size": frame.size, "figure_px": int(mask.sum()), "region": None}
    rows = []
    problems = []
    for m in marks:
        ctx["region"] = m["region"]
        probes = [_probe(p, ctx) for p in m["probes"]]
        if m["need"] == "any":
            ok = any(p["ok"] for p in probes)
        else:
            ok = all(p["ok"] for p in probes)
        rows.append({"name": m["name"], "ok": ok, "need": m["need"],
                     "probes": [{k: p[k] for k in
                                 ("kind", "colour", "region", "figure_px",
                                  "measured", "need", "ok")} for p in probes]})
        if not ok:
            named = [p["problem"] for p in probes
                     if not p["ok"] and p.get("problem")]
            problems.append(f"the {m['name']} marker does not read at the "
                            f"staged size: " + "; ".join(named))
    ok = not problems
    first = next((r["name"] for r in rows if not r["ok"]), None)
    note = ("every declared marker reads at the staged size" if ok else
            f"first failing marker in priority order: {first}")
    return {"ok": ok,
            "measurements": {"staged_size": list(frame.size),
                             "figure_px": ctx["figure_px"], "markers": rows},
            "problems": problems, "note": note}


def markers_report(im: Image.Image, markers, *, staged=None) -> dict:
    """The marker gate as a standalone Verify result: {ok, fail,
    checked, message, markers, staged_size, figure_px, notProven}."""
    check = check_markers(im, markers, staged=staged)
    m = check["measurements"]
    n = len(m["markers"])
    if check["ok"]:
        message = (f"All {n} declared marker(s) read at the staged size "
                   f"{m['staged_size'][0]}x{m['staged_size'][1]}: "
                   + ", ".join(r["name"] for r in m["markers"]) + ".")
    else:
        message = ("The sprite's declared markers do not all read at the "
                   "staged size: " + "; ".join(check["problems"]) + ".")
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["the sprite rendered at the staged size, never at "
                        "generation size",
                        "each declared marker's probes, measured in its "
                        "region of the figure, in the declared priority order"],
            "message": message, "markers": m["markers"],
            "staged_size": m["staged_size"], "figure_px": m.get("figure_px"),
            "notProven": not_proven(MARKERGATE_NOT_PROVEN)}
