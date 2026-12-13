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
  the shoulder, the drop from torso width to leg width or the waist
  pinch for the hip. A caller may also supply **features** — named
  colours (a subject's skin tones, say) whose band edge inside a
  search zone *is* a landmark: the chin is the lowest skin row in
  the head zone. A feature's colours may be exact tones, matched
  within a tolerance, or a colour class / hue window from the
  marker gate's table, matched in HSV — a generated drawing's tones
  drift from the master's measured ones by more than any honest
  tolerance, and the class window is what still catches them (issue
  #1149). A tone declared without a class or window of its own now
  derives that window itself, centred on the tone with published
  spreads, so one definition reads the picture it was measured
  from and the drawings made from it on a single basis (issue
  #1194); an explicitly declared class or window still wins — no
  window is derived beside one. And a band edge is read from a
  mass, not a scatter: a row counts toward the edge only when its
  neighbourhood carries a stated density of the feature's colour,
  so a trailing strip of stray pixels cannot mint an edge the
  garment never had. Where neither a supplied feature nor
  the profile reads a line (a robe, a merged torso) the landmark
  falls back to a fixed share of the figure's height; the crown and
  sole never do. Every shoulder and hip line carries its
  **provenance** (`shoulder_src` / `hip_src`): `feature:<name>`,
  `profile`, `profile-pinch` or `fallback` — a fallback-grade table
  never reads as a measured one, and the proportions report names
  the fallback landmarks in plain words. `landmarks` returns the
  rows, the figure's share of the frame, and the three segment
  shares (crown-to-shoulder, shoulder-to-hip, hip-to-sole) of the
  figure's height.
* **The leg segment, stated once** — the leg segment is the
  figure's legs: the rows from the hip row to the sole row, the
  sole counted in (sole − hip + 1 rows; `leg_share` is that count
  over the figure's height, and the residual gate's leg measure is
  the same count). The hip row is the *leg-top*: the row where the
  legs begin — where they split from the trunk on a figure whose
  legs show, and where the leg anatomy begins in the figure's plan
  on a figure whose dress hides them. It is a row of the figure,
  not of any reading of it. Every route that produces a hip — a
  feature's band edge, the profile's drop, the waist pinch, the
  fallback share — is an estimator of that one row, and the
  estimators disagree by more than the band they are gated
  against; the provenance rule below exists because of it. How far
  each estimator lands from the leg-top on figures built to known
  plans is measured, per route, by the calibration in
  `imaging/keycal.py` (issue #1229); `route_reads` publishes each
  route's own reading of a figure before any reconciliation.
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
  Both measurements gate under one provenance rule: a measure is
  computed only from landmark lines the whole comparison read the
  same measured way. Where any reading of a line is a fallback
  estimate, or the measured readings came by different routes, the
  measures that hang on that line are not computed at all — the
  gate reports the line *unmeasured*, with the routes it saw and
  the remedy, and the set does not pass on it. A fixed share
  subtracted from a measurement is not a deviation; it is a
  property of the routes, and on the key-set loop's first live run
  it exhausted every pose against a master no drawing could match
  (issue #1134).
* **Registration** — `register_keys` warps every key onto the master
  key's skeleton: each key is scaled horizontally by the master's
  height ratio (aspect kept), centred on the master's sole centre,
  then warped vertically segment by segment — the band between each
  pair of landmarks is resized onto the band between the master's
  matching landmarks, so crown, shoulder, hip and sole land on the
  master's rows exactly. The warp's canvas starts from the picture's
  own background, so a registered key is read on the same silhouette
  basis as the key that went in — a warp that started from a
  transparent blank used to hand edge-touching keys an alpha channel
  they never had, and the re-measurement read the warp's own pasted
  rectangle as the figure (issue #1147). The result carries the
  per-key landmark table, before and after, and the check's verdicts
  on both: the measures are the deliverable, not an adjective about
  them.

Registration normalises proportions; it does not redraw. A key drawn
in the wrong pose keeps its pose at the master's proportions — the
`notProven` on every result says so.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import KEYREG_NOT_PROVEN, not_proven

from . import markergate
from .guidecheck import _mask, silhouette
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
# A feature reading's search zone: rows from the crown to this share
# of the figure's height (the head zone a chin line lives in), with
# the zone's columns taken from the silhouette's span over its top
# rows, widened by a margin — a face is narrower than the hat above
# it, and the hands share the skin tones but stand outside the zone.
FEATURE_ZONE_BOTTOM_SHARE = 0.42
FEATURE_HEAD_SPAN_SHARE = 0.15
FEATURE_ZONE_MARGIN = 35
FEATURE_MIN_PIXELS = 25
# The drift tolerance a bare tone derives for itself (issue #1194):
# a generated drawing's tones wander from the plate tones they were
# prompted from, and the measured wander — on the key set that
# motivated this — ran to about a quarter-turn of hue at most for a
# colour whose family survived, three tenths of saturation, and a
# third of value. The derived window is centred on the declared
# tone with these spreads. A drift past them is not a wider window's
# business: the proof set's coat moved families entirely (plum to
# magenta-red, hue +40–90°, saturation 0.22 → 0.85), and a window
# wide enough to chase that would match colours that are not the
# garment at all — the line stays unmeasured there, honestly.
FEATURE_DERIVED_HUE_SPREAD = 25.0   # degrees of hue, each side
FEATURE_DERIVED_SAT_SPREAD = 0.30   # saturation share, each side
FEATURE_DERIVED_VAL_SPREAD = 0.35   # value share, each side
# A tone at or under this saturation carries its character in its
# brightness, not its hue — below it, hue is arithmetically
# unstable (a few steps of channel noise swing it across the wheel;
# the marker gate's pale classes are hue-free for the same reason).
# Its derived window therefore binds saturation and value only.
FEATURE_DERIVED_PALE_SAT = 0.20
# A feature's band edge is the extreme row of a mass (issue #1194):
# a row counts toward the edge only when the row itself carries
# this share of the figure's height in pixels of the feature's
# colour (never under the floor). The record's own waist-cloth
# edge was a 9-pixel trailing strip some 40 rows below the coat's
# mass; a generated drawing's drift scatter runs at a few pixels
# per row where a real garment edge's rows carry tens to hundreds.
FEATURE_EDGE_ROW_SHARE = 0.02
FEATURE_EDGE_MIN_ROW_PX = 3
# The waist pinch: the narrowest row of the torso band inside this
# window of the shoulder-to-sole span. The band's columns are taken
# at the shoulder line, so an extended arm cannot hold the width up.
PINCH_WINDOW_LO_SHARE = 0.45
PINCH_WINDOW_HI_SHARE = 0.78

_MEASURES = (("height_share", "the figure's share of the frame"),
             ("head_share", "the crown-to-shoulder share of the figure's height"),
             ("torso_share", "the shoulder-to-hip share of the figure's height"),
             ("leg_share", "the hip-to-sole share of the figure's height"))

# Which fallible lines each gated measure hangs on. The crown and the
# sole are read exactly off the silhouette, so the height measures
# hang on no fallible line; the head measures hang on the shoulder
# line, the leg measures on the hip line, and the torso measures —
# the span between the two — on both. A measure is only ever computed
# from lines the whole comparison read the same measured way (see
# `line_state`): a fixed-share estimate subtracted from a measurement
# is a deviation no drawing can close.
MEASURE_LINES = {"height_share": (), "head_share": ("shoulder",),
                  "torso_share": ("shoulder", "hip"), "leg_share": ("hip",)}
_RESIDUAL_LINES = {"head": ("shoulder",), "torso": ("shoulder", "hip"),
                   "leg": ("hip",), "hip": ("hip",), "height": ()}

# The remedy each fallible line's unmeasured verdict names, in plain
# words: the two ways a line becomes a measurement — a supplied
# feature's band edge, or a silhouette the width profile can read.
_LINE_REMEDY = {
    "shoulder": ("supply the figure's feature colours for the shoulder line "
                 "(a chin line read from skin tones), or keys whose silhouettes "
                 "let the width profile read the shoulder — a neck pinch below "
                 "the head, then the first row back at torso width"),
    "hip": ("supply the figure's feature colours for the hip line, or keys "
            "whose silhouettes let the width profile read the hip — a waist "
            "pinch, or the width drop where the torso gives way to the legs")}


def _route_family(src) -> str | None:
    """The family one line's provenance belongs to: `fallback` is an
    estimate, not a reading; `profile` and `profile-pinch` are the
    silhouette's width-profile readings; `feature:<name>` is a
    colour-band reading. A row that states no provenance (a
    hand-built landmark table) makes no claim — None — and so never
    by itself makes two readings inconsistent."""
    if src is None:
        return None
    if src == "fallback":
        return "fallback"
    if src.startswith("feature:"):
        return "feature"
    return "profile"


def line_state(srcs) -> tuple[str, str | None]:
    """Whether one landmark line may be compared across a set of
    readings — the provenance-consistency rule the set gates and the
    key-set loop both gate through. Returns ("measured", None) when
    every reading that states a provenance *measured* the line and
    all measured readings share one route family; ("unmeasured",
    why) otherwise, where `why` is "fallback" when any reading is
    only a fallback estimate — a fixed share of a figure's height,
    not a measurement of it — and "routes" when measured readings
    disagree about how the line was read. Readings from different
    routes are never subtracted from each other: the difference
    between a waist pinch and a fixed share is a property of the
    routes, not of the drawings."""
    fams = {_route_family(s) for s in srcs}
    if "fallback" in fams:
        return "unmeasured", "fallback"
    if len(fams - {None}) > 1:
        return "unmeasured", "routes"
    return "measured", None


def _route_listing(parts) -> str:
    """A set of (label, provenance) readings as one phrase — "the
    master read it by profile-pinch; keys 2, 3 read it as fallback
    estimates" — grouped by route, in the order first seen."""
    groups: dict = {}
    for label, src in parts:
        groups.setdefault(src, []).append(label)
    out = []
    for src, labels in groups.items():
        who = ", ".join(labels)
        if src == "fallback":
            out.append(f"{who} read it as "
                       f"{'a fallback estimate' if len(labels) == 1 else 'fallback estimates'}")
        elif src is None:
            out.append(f"{who} read it by an unstated route")
        else:
            out.append(f"{who} read it by {src}")
    return "; ".join(out)


def _unmeasured_entry(gate: str, line: str, why: str, parts, measures,
                      kind: str = "routes") -> dict:
    """One unmeasured line's record in a gate's measurements: the
    line, why it could not be compared, the readings it saw, and the
    measures that hang on it and so were not computed. The readings
    are recorded under the cause's own name (`kind`): the routes the
    line was read by, for a route or fallback cause — or the
    silhouette bases it was read on, for a basis cause, whose record
    must not wear the routes' name (issue #1721: a basis entry
    recorded as `routes` told the record's consumers the routes
    disagreed when every route agreed)."""
    return {"gate": gate, "line": line, "why": why,
            kind: {label: src for label, src in parts},
            "measures": list(measures)}


def _unmeasured_problem(gate_words: str, line: str, why: str, parts,
                        measure_words: list[str]) -> str:
    """One unmeasured line as a gate problem, in plain words: the
    line named, the routes named, no deviation computed, the remedy
    stated. An unmeasured line is a problem — a set does not pass on
    a line nobody measured — but it is a distinct outcome from a
    measured miss, and the text keeps it one."""
    listing = _route_listing(parts)
    measures = (", ".join(measure_words[:-1]) + " and " + measure_words[-1]
                if len(measure_words) > 1 else measure_words[0])
    if why == "fallback":
        return (f"the {line} line is unmeasured {gate_words}: {listing} — "
                f"a fallback estimate is a fixed share of a figure's height, not a "
                f"measurement of it, so no deviation is computed for {measures}, "
                f"the measures that hang on that line. To measure it, "
                f"{_LINE_REMEDY[line]}, and the line will be read the same way on "
                f"every key")
    return (f"the {line} line is unmeasured {gate_words}: {listing} — "
            f"readings from different routes are not subtracted from each other, "
            f"so no deviation is computed for {measures}, the measures that hang "
            f"on that line. To measure it, {_LINE_REMEDY[line]} — whichever "
            f"route is used, the whole set must read the line by that one route")


def _basis_family(basis) -> str | None:
    """The family one silhouette basis belongs to: `alpha` is its
    own — the silhouette is the picture's transparency. `plate` and
    `plate-ring` are one family: both read the silhouette as colour
    standing off the plate's background, the ring being the same
    measurement with the background referenced to the border ring
    instead of the corner pixel (the guide checker's #1141 read). A
    row that states no basis makes no claim — None."""
    if basis is None:
        return None
    return "alpha" if basis == "alpha" else "plate"


def _basis_problem(line: str, parts, measure_words: list[str]) -> str:
    """One residual line read on two silhouette bases, as a gate
    problem: the bases named, no deviation computed, the remedy
    stated. A residual subtracts a re-measurement from the master's
    measurement, and a line read on a plate silhouette and a line
    read on an alpha silhouette are two different measurements of
    the figure even when both carry the same route label — the
    subtraction would mint a deviation out of the bases, not the
    drawings (issue #1147, where the warp itself manufactured the
    second basis)."""
    listing = "; ".join(f"{label} read it on "
                        f"{'an' if basis[0] in 'aeiou' else 'a'} {basis} silhouette"
                        for label, basis in parts if basis is not None)
    measures = (", ".join(measure_words[:-1]) + " and " + measure_words[-1]
                if len(measure_words) > 1 else measure_words[0])
    return (f"the {line} line is unmeasured after registration: {listing} — "
            f"a residual subtracts a re-measurement from the master's measurement, "
            f"and readings of one line taken on different silhouette bases — one "
            f"on the picture's transparency, the other on colour standing off a "
            f"plate — are different measurements of the figure, so no deviation "
            f"is computed for {measures}, the measures that hang on that line. "
            f"To measure it, read the whole comparison on one basis — the master "
            f"and the keys all on their plates, or all keyed to transparency")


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
    # The leg share is the leg segment as defined once in the module
    # head: hip to sole, the sole counted in, over the figure's height.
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


def _tone(c) -> tuple:
    """One exact feature colour, validated: an RGB triple (a tuple or
    list of three channel values, or an "R,G,B" string)."""
    try:
        if isinstance(c, str):
            c = tuple(int(p) for p in c.split(","))
        else:
            c = tuple(int(v) for v in c)
    except (TypeError, ValueError):
        raise ValueError(f"a feature colour is an RGB triple, got {c!r}") from None
    if len(c) != 3 or any(v < 0 or v > 255 for v in c):
        raise ValueError(f"a feature colour is an RGB triple, got {c!r}")
    return c


def _class(name) -> str:
    """One colour class name, validated against the marker gate's
    table — the classes are one idiom across the gates, so a feature
    names the same `bone` / `grey` / `magenta` the marker gate and
    the figure keyer match by."""
    if not isinstance(name, str) or name not in markergate.COLOUR_CLASSES:
        raise ValueError(f"unknown colour class {name!r} — a class name "
                         f"({', '.join(sorted(markergate.COLOUR_CLASSES))}), "
                         "an RGB triple, or a hue/sat/val window")
    return name


def _window(spec, what="a colour window") -> dict:
    """One caller HSV window, validated and normalised — the marker
    gate's shape {hue, sat, val}: hue is a [lo, hi] pair or a list of
    pairs in degrees (or None for any hue), sat and val are [lo, hi]
    shares. The stored dict carries only the given keys, the shape
    `markergate._colour_mask` reads."""
    if not isinstance(spec, dict):
        raise ValueError(f"{what} is a dict of hue/sat/val ranges, got {spec!r}")
    unknown = set(spec) - {"hue", "sat", "val"}
    if unknown:
        raise ValueError(f"{what} names {', '.join(sorted(unknown))} — a window "
                         "carries hue, sat and val ranges only")
    out: dict = {}
    if "hue" in spec:
        hue = spec["hue"]
        if hue is None:
            out["hue"] = None
        else:
            pairs = hue if hue and isinstance(hue[0], (list, tuple)) else [hue]
            norm = []
            for pair in pairs:
                if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                        or not all(isinstance(x, (int, float)) for x in pair)):
                    raise ValueError(f"{what} hue is a [lo, hi] pair or a list "
                                     f"of pairs in degrees, got {pair!r}")
                lo, hi = float(pair[0]), float(pair[1])
                if not 0.0 <= lo <= hi <= 360.0:
                    raise ValueError(f"{what} hue range {pair!r} is outside "
                                     "0–360 degrees")
                norm.append([lo, hi])
            out["hue"] = norm
    for key in ("sat", "val"):
        if key in spec:
            rng = spec[key]
            if (not isinstance(rng, (list, tuple)) or len(rng) != 2
                    or not all(isinstance(x, (int, float)) for x in rng)):
                raise ValueError(f"{what} {key} is a [lo, hi] pair of shares, "
                                 f"got {rng!r}")
            lo, hi = float(rng[0]), float(rng[1])
            if not 0.0 <= lo <= hi <= 1.0:
                raise ValueError(f"{what} {key} range {rng!r} is outside 0–1")
            out[key] = [lo, hi]
    if not out:
        raise ValueError(f"{what} carries no hue, sat or val range")
    return out


def _expand_entry(entry) -> list:
    """One declared feature colour as the primitive specs it matches
    by: an RGB tone (a tuple), a colour class name, or an HSV window
    dict. A dict carrying a tone beside a class or window —
    {"rgb": tone, "class": name} / {"rgb": tone, "window": {...}} —
    expands to both: the colour matches *either*, the measured tone
    where a drawing kept it and the class window where its tones
    drifted past the tolerance. That union is the feature list's own
    rule — several tones already match as any-of — extended to the
    class a tone belongs to."""
    if isinstance(entry, dict):
        unknown = set(entry) - {"rgb", "class", "window", "hue", "sat", "val"}
        if unknown:
            raise ValueError(f"a feature colour dict names "
                             f"{', '.join(sorted(unknown))} — it carries an rgb "
                             "tone, a class, a window, or hue/sat/val ranges")
        out = []
        if "rgb" in entry:
            out.append(_tone(entry["rgb"]))
        if "class" in entry:
            out.append(_class(entry["class"]))
        if "window" in entry:
            out.append(_window(entry["window"]))
        if not out:
            out.append(_window(entry))
        return out
    if isinstance(entry, str) and "," not in entry:
        return [_class(entry)]
    return [_tone(entry)]


def _hsv(im: Image.Image) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(hue degrees, saturation share, value share) of an RGB image —
    the marker gate's read, the space colour classes are described
    in."""
    hsv = np.asarray(im.convert("RGB").convert("HSV")).astype(np.float32)
    return hsv[:, :, 0] * (360.0 / 255.0), hsv[:, :, 1] / 255.0, hsv[:, :, 2] / 255.0


def _derived_window(tone: tuple) -> dict:
    """The HSV window one measured tone derives for itself (issue
    #1194): centred on the tone's own hue, saturation and value,
    read in the matcher gate's space through the same `_hsv` read
    the matcher uses, widened by the published FEATURE_DERIVED_*
    spreads. A pale tone (saturation at or under
    FEATURE_DERIVED_PALE_SAT) derives no hue range at all — its
    character is its brightness — the shape the marker gate's pale
    classes (bone, white) already take."""
    h, s, v = _hsv(Image.new("RGB", (1, 1), tone))
    hue, sat, val = float(h[0, 0]), float(s[0, 0]), float(v[0, 0])
    win = {"sat": [max(0.0, sat - FEATURE_DERIVED_SAT_SPREAD),
                   min(1.0, sat + FEATURE_DERIVED_SAT_SPREAD)],
           "val": [max(0.0, val - FEATURE_DERIVED_VAL_SPREAD),
                   min(1.0, val + FEATURE_DERIVED_VAL_SPREAD)]}
    if sat > FEATURE_DERIVED_PALE_SAT:
        lo = hue - FEATURE_DERIVED_HUE_SPREAD
        hi = hue + FEATURE_DERIVED_HUE_SPREAD
        if lo < 0.0:
            win["hue"] = [[lo + 360.0, 360.0], [0.0, hi]]
        elif hi > 360.0:
            win["hue"] = [[lo, 360.0], [0.0, hi - 360.0]]
        else:
            win["hue"] = [[lo, hi]]
    return win


def _describe_window(win: dict) -> str:
    """One window in plain words, for a definition's derived
    statements and the proportions report: its hue ranges (or its
    hue-freedom), saturation and value ranges."""
    if "hue" in win:
        hue = "hue " + " or ".join(f"{lo:.0f}–{hi:.0f}" for lo, hi in win["hue"])
    else:
        hue = "any hue (the tone is pale; hue is not its character)"
    return (f"{hue}, sat {win['sat'][0]:.2f}–{win['sat'][1]:.2f}, "
            f"val {win['val'][0]:.2f}–{win['val'][1]:.2f}")


def feature(name, colors, *, landmark="shoulder", tolerance=0, edge="bottom",
            zone=(0.0, FEATURE_ZONE_BOTTOM_SHARE), zone_cols="head",
            zone_margin=FEATURE_ZONE_MARGIN, min_pixels=FEATURE_MIN_PIXELS) -> dict:
    """One feature definition for `landmarks`: a named set of colours
    whose band edge inside a search zone is a landmark. Each colour
    is an exact tone (an RGB triple or "R,G,B" string, matched within
    `tolerance` per channel), a colour class name from the marker
    gate's table ("bone", "grey", "magenta", ...), a caller's own
    HSV window {hue, sat, val}, or a tone carrying a class or window
    ({"rgb": tone, "class": name}) that matches either — the tone
    where a drawing kept it, the class window where its tones
    drifted. A tone declared WITHOUT a class or window of its own
    derives one (issue #1194): it also matches the HSV window
    centred on itself with the published FEATURE_DERIVED_* spreads,
    so a definition measured from one picture reads that picture
    and its generated drawings on a single basis — the derivation
    is stated in the definition's `derived` list and in the
    proportions report. An explicitly declared class or window
    wins: no window is derived beside one. A single colour may be
    given bare instead of in a list.
    `landmark` is the line it anchors ("shoulder" or "hip"); `edge`
    is which edge of the band — "bottom" (the lowest row of the
    band's mass in the zone: a chin line from skin tones) or "top".
    The zone is a row window as shares of the figure's height from
    the crown; its columns are the silhouette's span over its top
    rows widened by `zone_margin` px ("head", the default — a face
    is narrower than the hat above it, and the hands share the skin
    tones but stand outside the zone), the silhouette's whole span
    ("figure"), or every column ("all"). A zone holding fewer than
    `min_pixels` matches is not a reading."""
    if isinstance(colors, (str, dict)):
        colors = [colors]
    cols: list = []
    derived: list = []
    for c in colors:
        expanded = _expand_entry(c)
        cols.extend(expanded)
        # A class or window declared beside the tone wins over the
        # derived form; only a tone standing alone derives one.
        explicit = (isinstance(c, str) and "," not in c) or (
            isinstance(c, dict) and ("class" in c or "window" in c
                                     or "rgb" not in c))
        if explicit:
            continue
        for spec in expanded:
            if isinstance(spec, tuple):
                win = _derived_window(spec)
                cols.append(win)
                derived.append(
                    f"tone {spec} also matches its derived window: "
                    f"{_describe_window(win)}")
    if not cols:
        raise ValueError("a feature needs at least one colour")
    if landmark not in ("shoulder", "hip"):
        raise ValueError(f"a feature anchors the shoulder or the hip, not {landmark!r}")
    if edge not in ("bottom", "top"):
        raise ValueError(f"a feature's edge is \"bottom\" or \"top\", not {edge!r}")
    return {"name": str(name), "colors": cols, "landmark": landmark,
            "tolerance": int(tolerance), "edge": edge,
            "zone": (float(zone[0]), float(zone[1])), "zone_cols": zone_cols,
            "zone_margin": int(zone_margin), "min_pixels": int(min_pixels),
            "derived": derived}


def _feature_hit(rgba: Image.Image, feat: dict) -> np.ndarray:
    """Every pixel wearing one of a feature's colours: its exact
    tones within the feature's tolerance, read in RGB, and its
    colour classes and HSV windows, read in HSV by the marker gate's
    own mask — the two reads are unioned, so a feature declared with
    a class catches the drawings whose tones drifted past any exact
    tolerance."""
    rgb = np.asarray(rgba.convert("RGB")).astype(int)
    hit = np.zeros(rgb.shape[:2], bool)
    tol = int(feat.get("tolerance", 0))
    hsv = None
    for entry in feat["colors"]:
        for spec in _expand_entry(entry):
            if isinstance(spec, tuple):
                hit |= (np.abs(rgb - np.array(spec)).max(axis=2) <= tol)
            else:
                if hsv is None:
                    hsv = _hsv(rgba)
                hit |= markergate._colour_mask(spec, *hsv)
    return hit


def _feature_row(rgba: Image.Image, mask: np.ndarray, feat: dict,
                 crown: int, height: int) -> int | None:
    """The absolute row one feature's band edge sits on, or None when
    its search zone holds too few of its colours to read. The edge
    is the extreme row of a MASS of the feature's colour: a row
    counts toward the edge only when the row itself carries the
    FEATURE_EDGE_ROW_SHARE density — a scatter of stray matches
    trailing below a garment (the record's waist-cloth edge was
    nine pixels of coat colour some forty rows under the coat)
    is not an edge, and neither is the drift scatter a derived
    window picks up across a zone (issue #1194)."""
    hit = _feature_hit(rgba, feat)
    hit &= mask
    z0, z1 = feat.get("zone", (0.0, FEATURE_ZONE_BOTTOM_SHARE))
    top = crown + int(z0 * height)
    bottom = crown + int(z1 * height)
    cols = feat.get("zone_cols", "head")
    if cols == "head":
        span = mask[crown:crown + max(1, int(FEATURE_HEAD_SPAN_SHARE * height))]
        xs = np.flatnonzero(span.any(axis=0))
        if not len(xs):
            return None
        margin = int(feat.get("zone_margin", FEATURE_ZONE_MARGIN))
        lo = max(0, int(xs.min()) - margin)
        hi = min(mask.shape[1], int(xs.max()) + margin + 1)
    elif cols == "figure":
        xs = np.flatnonzero(mask.any(axis=0))
        lo, hi = int(xs.min()), int(xs.max()) + 1
    else:
        lo, hi = 0, mask.shape[1]
    zone = hit[top:bottom + 1, lo:hi]
    if int(zone.sum()) < int(feat.get("min_pixels", FEATURE_MIN_PIXELS)):
        return None
    counts = zone.sum(axis=1)
    floor = max(FEATURE_EDGE_MIN_ROW_PX,
                round(FEATURE_EDGE_ROW_SHARE * height))
    dense = np.flatnonzero(counts >= floor)
    if not len(dense):
        return None
    return top + (int(dense.max()) if feat.get("edge", "bottom") == "bottom"
                  else int(dense.min()))


def _pinch_hip(mask: np.ndarray, crown: int, shoulder: int, sole: int,
               height: int) -> int | None:
    """The waist pinch, as a row relative to the crown: within the
    torso's column band (the silhouette's left edge to its right edge
    at the shoulder line, so an extended arm cannot hold the width
    up), the narrowest smoothed row in the lower-torso window. None
    when the band does not genuinely narrow there — a pinch no
    narrower than the torso above it is not a reading."""
    span = sole - (crown + shoulder)
    if span < 8:
        return None
    win_rows = max(2, round(0.04 * height))
    at_shoulder = mask[max(0, crown + shoulder - win_rows):
                       crown + shoulder + win_rows + 1]
    xs = np.flatnonzero(at_shoulder.any(axis=0))
    if not len(xs):
        return None
    # Both edges of the band come from the shoulder rows (issue
    # #1707): the left edge used to be the silhouette's global
    # leftmost pixel, so a left-extended arm set the band's edge
    # and its pixels were summed into the pinch widths — the
    # protection the docstring claims held only for right-side
    # arms, because the right edge already came from the shoulder.
    x0 = int(xs.min())
    x1 = int(xs.max())
    widths = mask[:, x0:x1 + 1].sum(axis=1).astype(np.float64)
    sm = _smooth(widths, max(1, round(0.01 * height)))
    lo = crown + shoulder + int(PINCH_WINDOW_LO_SHARE * span)
    hi = crown + shoulder + int(PINCH_WINDOW_HI_SHARE * span)
    hip = lo + int(np.argmin(sm[lo:hi + 1]))
    # The pinch must be a waist: genuinely narrower than the torso at
    # its own top (the band's width around the shoulder line). A
    # uniform column's narrowest row is noise at the window's edge
    # and fails this; a coat that tapers to a waist passes it.
    top = sm[crown + shoulder:crown + shoulder + max(1, int(0.10 * span))]
    ref = float(np.median(top)) if len(top) else 0.0
    if not ref or sm[hip] >= HIP_WIDTH_SHARE * ref:
        return None
    return hip - crown


def _width_profile(mask: np.ndarray):
    """The silhouette's smoothed row-width profile and its torso
    reference width — the shared basis every profile route reads:
    the crown and sole rows, the figure's height, the smoothed
    counts and the median width across the torso band."""
    rows = np.flatnonzero(mask.any(axis=1))
    crown, sole = int(rows[0]), int(rows[-1])
    height = sole - crown + 1
    counts = mask[crown:sole + 1].sum(axis=1).astype(np.float64)
    sm = _smooth(counts, max(1, round(0.02 * height)))
    mid = sm[int(0.35 * height):max(int(0.35 * height) + 1, int(0.60 * height))]
    torso_ref = float(np.median(mid)) or float(sm.max())
    return crown, sole, height, sm, torso_ref


def _profile_shoulder(sm, height: int, torso_ref: float) -> int | None:
    """The profile's shoulder, relative to the crown: the head's
    widest row, then the neck pinch below it, then the first row
    back at torso width. None when the profile never returns to
    torso width."""
    head_peak = int(np.argmax(sm[:max(1, int(0.30 * height))]))
    neck_hi = max(head_peak + 1, int(0.45 * height))
    neck = head_peak + int(np.argmin(sm[head_peak:neck_hi]))
    for y in range(neck, height):
        if sm[y] >= SHOULDER_WIDTH_SHARE * torso_ref:
            return y
    return None


def _drop_hip(sm, shoulder: int, height: int, torso_ref: float) -> int | None:
    """The profile's hip, relative to the crown: the first row where
    the width falls under the leg line and *stays* under — a drop
    the figure widens out of again inside a quarter of the span is
    a notch, an arm gap or a coat slit, not the hip. None when the
    width never drops for good."""
    win = max(2, round(0.05 * height))
    span = (height - 1) - shoulder
    hold = max(win, int(0.25 * span))
    for y in range(shoulder + max(1, round(0.10 * height)), height - win + 1):
        if sm[y] < HIP_WIDTH_SHARE * torso_ref and \
                sm[y:y + win].mean() < HIP_WIDTH_SHARE * torso_ref:
            rest = sm[y + win:min(height, y + hold)]
            if not len(rest) or float(np.median(rest)) < HIP_WIDTH_SHARE * torso_ref:
                return y
    return None


def landmarks(im: Image.Image, features=None) -> dict | None:
    """One key's skeleton, read from its silhouette and from any
    features the caller supplies (see `feature`). Returns the
    landmark rows (crown, shoulder, hip, sole — sole is the bottom
    row itself), the figure's height in px and as a share of the
    frame, the three segment shares of that height, the sole's
    centre x, each fallible line's provenance (`shoulder_src`,
    `hip_src`: `feature:<name>`, `profile`, `profile-pinch` or
    `fallback`), and the silhouette basis the rows were read on
    (`basis`: `alpha`, `plate` or `plate-ring`, the guide checker's
    own names) — two readings of one line taken on different bases
    are two different measurements of the figure, and the residual
    gate treats them that way. None when the picture holds no
    silhouette at all."""
    rgba = im.convert("RGBA")
    mask, basis = silhouette(rgba)
    if not mask.any():
        return None
    frame_h = mask.shape[0]
    crown, sole, height, sm, torso_ref = _width_profile(mask)
    anchored: dict[str, tuple[int, str]] = {}
    for feat in features or ():
        found = _feature_row(rgba, mask, feat, crown, height)
        if found is not None:
            anchored[feat.get("landmark", "shoulder")] = (
                found, f"feature:{feat.get('name', 'feature')}")
    # The shoulder: a supplied feature's band edge when one anchors
    # it; else the head's widest row, then the neck pinch below it,
    # then the first row back at torso width.
    if "shoulder" in anchored:
        shoulder, shoulder_src = anchored["shoulder"][0] - crown, anchored["shoulder"][1]
    else:
        profile_shoulder = _profile_shoulder(sm, height, torso_ref)
        if profile_shoulder is None:
            shoulder, shoulder_src = round(SHOULDER_FALLBACK_SHARE * height), "fallback"
        else:
            shoulder, shoulder_src = profile_shoulder, "profile"
    # The hip: a supplied feature's band edge when one anchors it;
    # else the silhouette's two readings, reconciled — the drop
    # (_drop_hip) and the waist pinch (_pinch_hip). A drop above
    # the pinch window is the leg transition itself; at or below
    # it, the pinch is the line a viewer reads, because a coat
    # crosses the drop threshold on its taper, rows before its
    # waist.
    if "hip" in anchored:
        hip, hip_src = anchored["hip"][0] - crown, anchored["hip"][1]
    else:
        drop = _drop_hip(sm, shoulder, height, torso_ref)
        span = sole - (crown + shoulder)
        pinch = _pinch_hip(mask, crown, shoulder, sole, height)
        pinch_lo = shoulder + int(PINCH_WINDOW_LO_SHARE * span)
        if drop is not None and (pinch is None or drop < pinch_lo):
            # The width transition is the line — either the pinch
            # never narrows, or it sits above the pinch window
            # entirely (long legs: the window would clamp it late).
            hip, hip_src = drop, "profile"
        elif pinch is not None:
            # At or below the drop, the narrowest row of the torso
            # band is the line a viewer reads as the leg top: a coat
            # crosses the drop threshold on its taper, rows before
            # its waist.
            hip, hip_src = pinch, "profile-pinch"
        else:
            hip, hip_src = round(HIP_FALLBACK_SHARE * height), "fallback"
    shoulder = min(max(shoulder, 1), height - 2)
    hip = min(max(hip, shoulder + 1), height - 1)
    band = mask[max(crown, sole - 2):sole + 1].sum(axis=0).astype(np.float64)
    sole_cx = float((band * np.arange(len(band))).sum() / band.sum()) if band.sum() else 0.0
    return {"crown": crown, "shoulder": crown + shoulder, "hip": crown + hip, "sole": sole,
            **_share_fields(crown, crown + shoulder, crown + hip, sole, frame_h),
            "sole_cx": round(sole_cx, 1),
            "shoulder_src": shoulder_src, "hip_src": hip_src,
            "basis": basis["kind"]}


def route_reads(im: Image.Image, features=None) -> dict | None:
    """Every route's own reading of the two fallible lines, side by
    side — the calibration's raw material (issue #1229). `landmarks`
    reconciles the routes into one reading per line and labels it
    with the route that won; this publishes what each route said
    before any reconciliation: for the shoulder and the hip, the
    absolute row each route read, or None where the route reads
    nothing on this figure. The profile's hip readings (the drop
    and the pinch) are taken from the profile's own shoulder — the
    fallback share when the profile reads no shoulder — so no
    route's number borrows another route's line. The crown and sole
    are exact and shared by every route. None when the picture
    holds no silhouette at all."""
    rgba = im.convert("RGBA")
    mask, basis = silhouette(rgba)
    if not mask.any():
        return None
    frame_h = mask.shape[0]
    crown, sole, height, sm, torso_ref = _width_profile(mask)
    shoulder_routes: dict[str, int | None] = {}
    hip_routes: dict[str, int | None] = {}
    for feat in features or ():
        found = _feature_row(rgba, mask, feat, crown, height)
        if found is not None:
            routes = shoulder_routes if feat.get("landmark", "shoulder") == "shoulder" \
                else hip_routes
            routes[f"feature:{feat.get('name', 'feature')}"] = found
    profile_shoulder = _profile_shoulder(sm, height, torso_ref)
    shoulder_routes["profile"] = (None if profile_shoulder is None
                                  else crown + profile_shoulder)
    shoulder_routes["fallback"] = crown + round(SHOULDER_FALLBACK_SHARE * height)
    drop_base = profile_shoulder if profile_shoulder is not None \
        else round(SHOULDER_FALLBACK_SHARE * height)
    drop = _drop_hip(sm, drop_base, height, torso_ref)
    hip_routes["profile"] = None if drop is None else crown + drop
    pinch = _pinch_hip(mask, crown, drop_base, sole, height)
    hip_routes["profile-pinch"] = None if pinch is None else crown + pinch
    hip_routes["fallback"] = crown + round(HIP_FALLBACK_SHARE * height)
    return {"crown": crown, "sole": sole, "height_px": height,
            "height_share": round(height / frame_h, 4), "basis": basis["kind"],
            "shoulder": shoulder_routes, "hip": hip_routes}


def measure(frames, features=None) -> list[dict]:
    """The per-key landmark table: one row per key, in order. A key
    with no silhouette gets an `empty` row instead of landmarks."""
    out = []
    for i, im in enumerate(_frames(frames)):
        row = landmarks(im, features)
        out.append({"index": i, "empty": True} if row is None else {"index": i, **row})
    return out


def _master(frames: list[Image.Image], master, features=None) -> tuple[dict, int | None]:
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
        for line in ("shoulder", "hip"):
            if master.get(f"{line}_src") is not None:
                row[f"{line}_src"] = master[f"{line}_src"]
        if master.get("basis") is not None:
            row["basis"] = master["basis"]
        return row, None
    if isinstance(master, Image.Image):
        row = landmarks(master, features)
        if row is None:
            raise ValueError("the master picture shows no figure to register against")
        return row, None
    idx = int(master)
    row = landmarks(frames[idx], features)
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

    Both measurements gate under the provenance rule (`line_state`):
    a measure is computed only from lines the whole comparison read
    the same measured way. Where any reading of a line is a fallback
    estimate, or the measured readings of it came by different
    routes, the measures that hang on that line are not computed —
    the line is reported in `measurements["unmeasured"]` and as a
    problem that names the line, the routes and the remedy, with no
    deviation attached. An unmeasured line keeps the set from
    passing: it is a named blocker, distinct from a measured miss —
    a fixed share subtracted from a measurement would mint a
    deviation no drawing could close (issue #1134). The residual
    gate adds one more consistency to the same rule: the master's
    reading and the registered keys' re-readings must stand on one
    silhouette basis family (`basis` on every landmark row) — a line
    read on the picture's transparency and on colour standing off a
    plate is two different measurements of the figure even at the
    same route, and their difference is a property of the bases, not
    of the drawings (issue #1147).

    Returns the per-check Verify piece {ok, measurements, problems,
    note}; a problem names its measure, its numbers, and every
    offending key."""
    band = PROPORTION_MAX_SPREAD if max_spread is None else float(max_spread)
    problems: list[str] = []
    unmeasured: list[dict] = []
    live = [r for r in before if not r.get("empty")]
    for r in before:
        if r.get("empty"):
            problems.append(f"key {r['index'] + 1} shows no figure to measure")
    spread_state: dict[str, str] = {}
    if len(live) >= 2:
        for line in ("shoulder", "hip"):
            state, why = line_state([r.get(f"{line}_src") for r in live])
            spread_state[line] = state
            if state == "unmeasured":
                parts = [(f"key {r['index'] + 1}", r.get(f"{line}_src")) for r in live]
                names = [k for k, _w in _MEASURES if line in MEASURE_LINES[k]]
                unmeasured.append(_unmeasured_entry("spread", line, why, parts, names))
                problems.append(_unmeasured_problem(
                    "across the keys as generated", line, why, parts,
                    [w for k, w in _MEASURES if line in MEASURE_LINES[k]]))
    spreads: dict[str, float | None] = {}
    for key, words in _MEASURES:
        if len(live) < 2:
            spreads[key] = 0.0
            continue
        if any(spread_state.get(line) == "unmeasured" for line in MEASURE_LINES[key]):
            spreads[key] = None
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
        live_after = [r for r in after if not r.get("empty")]
        residual_state: dict[str, str] = {}
        if live_after:
            for line in ("shoulder", "hip"):
                state, why = line_state([master_row.get(f"{line}_src")]
                                        + [r.get(f"{line}_src") for r in live_after])
                residual_state[line] = state
                if state == "unmeasured":
                    parts = ([("the master", master_row.get(f"{line}_src"))]
                             + [(f"key {r['index'] + 1}", r.get(f"{line}_src"))
                                for r in live_after])
                    names = [s[0] for s in _RESIDUALS if line in _RESIDUAL_LINES[s[0]]]
                    unmeasured.append(_unmeasured_entry("residual", line, why,
                                                        parts, names))
                    problems.append(_unmeasured_problem(
                        "after registration", line, why, parts,
                        [s[1] for s in _RESIDUALS if line in _RESIDUAL_LINES[s[0]]]))
                else:
                    # The residual subtracts re-measurements from the
                    # master's measurement, so the readings must stand
                    # on one silhouette basis family as well as one
                    # route: a line read on the picture's transparency
                    # and the same line read as colour standing off a
                    # plate are two different measurements of the
                    # figure, and their difference is a property of
                    # the bases, not of the drawings. (The plate reads
                    # — corner- and ring-referenced — are one family:
                    # the same measurement with two references for the
                    # background.) A row that states no basis makes no
                    # claim and never by itself makes two readings
                    # inconsistent.
                    bases = ({_basis_family(master_row.get("basis"))}
                             | {_basis_family(r.get("basis")) for r in live_after}) - {None}
                    if len(bases) > 1:
                        residual_state[line] = "unmeasured"
                        bparts = ([("the master", master_row.get("basis"))]
                                  + [(f"key {r['index'] + 1}", r.get("basis"))
                                     for r in live_after])
                        names = [s[0] for s in _RESIDUALS
                                 if line in _RESIDUAL_LINES[s[0]]]
                        unmeasured.append(_unmeasured_entry("residual", line,
                                                            "basis", bparts, names,
                                                            kind="bases"))
                        problems.append(_basis_problem(
                            line, bparts,
                            [s[1] for s in _RESIDUALS if line in _RESIDUAL_LINES[s[0]]]))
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
            if any(residual_state.get(line) == "unmeasured"
                   for line in _RESIDUAL_LINES[name]):
                continue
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
                             "master": master_row, "unmeasured": unmeasured},
            "problems": problems,
            "note": None if after is not None else
                    "no residual could be measured — a key with no figure cannot be registered"}


def check_proportions(frames, *, master=None, max_spread: float | None = None,
                      features=None) -> dict:
    """The proportion-stability check over a set of key pictures:
    measure the raw set, register it onto its master (the first key
    unless `master` says otherwise — an index, a picture, or a
    landmark dict), measure the registered set again, and gate both
    the spread and the residual (see `check_tables`). Returns the
    per-check Verify piece {ok, measurements, problems, note}."""
    ims = _frames(frames)
    mrow, midx = _master(ims, 0 if master is None else master, features)
    before = measure(ims, features)
    after = None
    if not any(r.get("empty") for r in before):
        after = measure(_register(ims, mrow, features), features)
    res = check_tables(before, after, mrow, max_spread=max_spread)
    res["measurements"]["master_index"] = midx
    return res


def _fallbacks(rows: list[dict]) -> list[str]:
    """The landmarks in a table that are fallback estimates — fixed
    shares of the figure's height, not measurements — named in plain
    words ("key 2's shoulder line")."""
    out = []
    for r in rows:
        if r.get("empty"):
            continue
        for line in ("shoulder", "hip"):
            if r.get(f"{line}_src") == "fallback":
                out.append(f"key {r['index'] + 1}'s {line} line")
    return out


def proportions_report(frames, *, master=None, max_spread: float | None = None,
                       features=None) -> dict:
    """The proportion-stability check as a standalone Verify result:
    {ok, fail, checked, message, keys, spreads, residuals, notProven}.
    The keys carry each line's provenance, and any landmark that is
    only a fallback estimate is named in the message and under
    `fallbacks` — a fallback-grade table never reads as measured."""
    check = check_proportions(frames, master=master, max_spread=max_spread,
                              features=features)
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
    fallbacks = _fallbacks(m["keys"])
    if fallbacks:
        listing = ", ".join(fallbacks)
        if len(fallbacks) > 1:
            message += (f" {listing} are fallback estimates — fixed shares of the "
                        f"figure's height, not measurements; supply the figure's "
                        f"feature colours to measure them.")
        else:
            message += (f" {listing} is a fallback estimate — a fixed share of the "
                        f"figure's height, not a measurement; supply the figure's "
                        f"feature colours to measure it.")
    report = {"ok": check["ok"], "fail": not check["ok"],
              "checked": ["per-key landmarks (crown, shoulder, hip, sole) and each "
                          "fallible line's provenance",
                          "the spread of the figure's share of the frame and of the "
                          "segment shares, across the keys as generated",
                          "the post-registration residuals: every key's re-measured "
                          "landmarks against the master's"],
              "message": message, "keys": m["keys"], "after": m["after"],
              "spreads": m["spreads"], "residuals": m["residuals"],
              "band": m["band"], "master_index": m["master_index"],
              "fallbacks": fallbacks,
              "notProven": not_proven(KEYREG_NOT_PROVEN)}
    if features:
        # The definitions the reads ran under, with every window a
        # bare tone derived for itself stated in plain words — the
        # provenance of the feature routes in the key table (issue
        # #1194: one definition reads master and drawings on a
        # single basis, and the report says what that basis is).
        report["features"] = [
            {"name": f.get("name"), "landmark": f.get("landmark"),
             "derived": list(f.get("derived", []))} for f in features]
    return report


# ---------------------------------------------------------------- registration

def _warp_vertical(im: Image.Image, src_pts: list[int], dst_pts: list[int]) -> Image.Image:
    """Piecewise-linear vertical warp: the band between each pair of
    source anchor rows is resized onto the band between the matching
    destination anchors. The anchors include the frame's own edges, so
    the whole frame warps coherently — the ground a figure stands on
    moves with its sole.

    The canvas starts from the picture's own background — the
    `_place_horizontal` convention: its corner colour, or clear only
    where the picture itself carries transparency. A destination band
    whose source band is empty (a figure standing on the frame's edge,
    so there is no margin above its crown or below its sole to warp)
    is never pasted; on a transparent blank those rows would stay
    transparent, and an opaque plate picture would come out of
    registration carrying an alpha channel it never had. Every read
    standing on the result would then change its silhouette basis —
    the alpha "silhouette" of such a key is the warp's own pasted
    rectangle, full width at every row, and the shoulder reader
    returns its floor on a constant profile: the residual gate
    measured a constant phantom offset on every edge-touching key,
    whatever the drawing (issue #1147)."""
    rgba = im.convert("RGBA")
    if np.asarray(rgba)[..., 3].min() < 255:
        out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    else:
        out = Image.new("RGBA", im.size, rgba.getpixel((0, 0)))
    for (s0, s1), (d0, d1) in zip(zip(src_pts, src_pts[1:]), zip(dst_pts, dst_pts[1:])):
        if s1 <= s0 or d1 <= d0:
            continue
        band = rgba.crop((0, s0, im.width, s1))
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


def _register(ims: list[Image.Image], mrow: dict, features=None) -> list[Image.Image]:
    """The warp itself, onto an already-resolved master row. Raises in
    plain words on a key with no figure."""
    dst = [0, mrow["crown"], mrow["shoulder"], mrow["hip"], mrow["sole"] + 1, ims[0].height]
    out: list[Image.Image] = []
    for i, im in enumerate(ims):
        row = landmarks(im, features)
        if row is None:
            raise ValueError(f"key {i + 1} shows no figure to register")
        src = [0, row["crown"], row["shoulder"], row["hip"], row["sole"] + 1, im.height]
        scale = mrow["height_px"] / row["height_px"]
        dst_cx = mrow["sole_cx"] if mrow.get("sole_cx") is not None else row["sole_cx"] * scale
        placed = _place_horizontal(im, scale, row["sole_cx"], dst_cx)
        out.append(_warp_vertical(placed, src, dst))
    return out


def register_keys(frames, *, master=None, features=None) -> tuple[list[Image.Image], dict]:
    """Warp every key onto the master key's skeleton. Returns the
    registered keys (same size, same order) and a report carrying the
    master landmarks, the per-key landmark table before and after,
    and the proportion check's verdict on both sets — the raw set
    gated on its spread and its post-registration residuals, the
    registered set gated the same way over its own re-measured rows.
    Nothing is assumed from the warp's anchors: every number in the
    report was measured on the pictures."""
    ims = _frames(frames)
    mrow, midx = _master(ims, 0 if master is None else master, features)
    before = measure(ims, features)
    out = _register(ims, mrow, features)
    after = measure(out, features)
    report = {"master_index": midx, "master": mrow,
              "keys": [{"index": i, "before": before[i], "after": after[i]}
                       for i in range(len(ims))],
              "proportions_before": check_tables(before, after, mrow),
              "proportions_after": check_tables(after, after, mrow),
              "notProven": not_proven(KEYREG_NOT_PROVEN)}
    return out, report
