"""Settle a mesh review's defect claims against the mesh itself (#791, slice 1).

A vision review of a clay sheet produces defect *claims* — "the arm is a
separate, detached piece", "the head is missing", "paper-thin in the side
views". The #709/#718 record shows those claims are a small, recurring
vocabulary, and that most of it is measurable. This module is the
measurement layer that settles them: each claim class has one check, run
on the judged GLB itself (never on the renders the reviewer saw), and
every check ends in exactly one of these outcomes:

  corroborated   the check measures the claimed defect present
  refuted        the check affirmatively measures the claimed defect absent
  indeterminate  no check can settle this claim on this subject
  direction_contradiction
                 the proportion gates leg only: the claim's cited
                 measure fails as the opposite direction token to the
                 claim's — the claim is wrong in direction; the claimed
                 part carries the defect the measure names, in the
                 other direction (issue #2340, iteration 4). It is not
                 a corroboration of the claim as stated, not a
                 manufactured flag, and not a clean refutation: a clean
                 refutation is reserved for the cited measure reading
                 inside its band.

Pure measurement: nothing here reads or writes the review path, the
ledger or the notes store. Slice 2 (#799) wires it between the review
record and the flag path.

Two rules the checks live by, both inherited from proportion.py:

  * Absence is read against an expectation. A part claim is settled
    against the subject's *declared* structure and the reference
    picture's silhouette — never against a body plan the tool assumes.
    No declared part, no part verdict: the claim is indeterminate.
  * Corroboration is per claim. A reply with three manufactured claims
    and one real one stands or falls claim by claim; the measurements
    behind each outcome ride in the result so a reader can see the
    number, not the vibe.

One determination stands apart from the claims (issue #2599):
detachment is settled by counting, not by asking. The piece count
the piece labelling measures, read against the piece count the
subject's record declares, is the determination — exact, and owed
on every judged entry whether any reviewer speaks or not. The
reviewer's own detachment verdict survives only as an advisory
record beside it; its claims settle nothing. See
detachment_determination below.

A second determination stands beside it (issue #2607): proportion
is settled by comparing, not by asking. The head step, the head
region's occupancy and the band mass shares this layer already
computes, read against the reference's own values of the same
quantities, are the determination — owed on every judged entry
whether any reviewer speaks. It reads gross excess only: a part
standing far larger against the reference than the reference
stands against itself. Shortfall at the head is the missing-part
check's country and mass shortfall the occupancy-break leg's; the
goods' own low spread refutes any undersize line this layer could
state, so the determination states none. See
proportion_determination below. The same read settles the
extra-part claim class: a part present in the subject and absent
in the reference is a proportion-layer fact (mass standing where
the reference holds proportionally less), settled by
check_extra_part on the determination's quantities and its shared
excess line — never by a check that reads no extra-part evidence.
The determination reads its head quantities only where the head
premise stands (issue #2627): where the panel verdict stands on
the mesh its silhouette is the panel's outline and settles no
proportion at all, and where the missing-part check's own head
test settles the head absent, the shoulders the span promoted
into the top bands are not a head to pronounce oversized — the
head leg and the head's bands stand aside, and the determination
settles on the bands that remain.

A third determination stands beside them (issue #2666): the
panel is settled by measuring, not by asking. The panel verdict
this layer already computes on every judged context — the front
projection filling its outline at plaque shape — is the
determination, owed on every judged entry whether any reviewer
speaks. Before it, the class read narration only: check_panel
settles a reviewer's panel claims, but no leg raised the verdict
itself, and a reading whose narration carried the fact only as
the locus twin of a sentence the counting rules voided on its
own content counted nothing for the class, however plainly the
mesh measured. See panel_determination below.

The voiding leg's substance rule (issue #2640): where the
declaration gate bars a duplicated-part verdict, the check reads
the claim's substance in the piece form before abstaining — a
separated piece carrying the part's material settles the claim
counted and refuted, the misclassification named and the
substance recorded in its measurements — and indeterminate is
reserved for claims whose substance no read this layer owns can
name. See _separated_substance below.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from depthdriver.drivers import proportion
from depthdriver.mesh import glb

CORROBORATED = "corroborated"
REFUTED = "refuted"
INDETERMINATE = "indeterminate"
DIRECTION_CONTRADICTION = "direction_contradiction"

# The one-body line in force for corroboration, shared with glb.analyse's
# min_share default. (verdicts.judge_mesh draws a stricter line of its
# own since issue #1077 — the smoke scenarios promise "no extra bodies";
# the two lines are separate facts now, not one line in two homes.)
ONE_BODY_MIN_SHARE = 0.6

BANDS = 10

# ---------------------------------------------------------------------------
# The claim vocabulary (data, seeded from the #709/#718 corpus)
#
# A claim class is a row: the words that raise it, and the check that
# settles it (the `check_*` functions below, keyed by class name). New
# phrasings the reviewers produce are new trigger words in this table,
# not new code paths — free-text understanding is not attempted, and a
# sentence matching no class yields no claim (indeterminate by default
# at the reply level, claim-free in this module's terms).
# ---------------------------------------------------------------------------

# Part words a claim can name. `measures` is the proportion measure id
# the part maps to when an asset declares one; `region` is where the
# part lives on the silhouette: (top fraction from, top fraction to,
# zone) with zone centre / sides / all. `count` is the part's number
# on a sound body — one per side for the bilateral parts — the
# expectation the duplicated-part check reads a mass count against
# when no reference speaks (issue #2140).
PARTS: dict[str, dict] = {
    "head": {"words": ("head", "heads"), "measures": "head", "region": (0.0, 0.22, "centre"), "count": 1},
    "ear": {"words": ("ear", "ears"), "measures": "ears", "region": (0.0, 0.14, "sides"), "count": 2},
    "arm": {"words": ("arm", "arms"), "measures": None, "region": (0.18, 0.62, "sides"), "count": 2},
    "hand": {"words": ("hand", "hands"), "measures": None, "region": (0.45, 0.78, "sides"), "count": 2},
    "leg": {"words": ("leg", "legs", "thigh", "thighs"), "measures": "thigh", "region": (0.58, 1.0, "all"), "count": 2},
    "calf": {"words": ("calf", "calves"), "measures": "calf", "region": (0.78, 1.0, "all"), "count": 2},
    "foot": {"words": ("foot", "feet"), "measures": None, "region": (0.9, 1.0, "all"), "count": 2},
    "wing": {"words": ("wing", "wings"), "measures": None, "region": (0.15, 0.55, "sides"), "count": 2},
    "tail": {"words": ("tail", "tails"), "measures": None, "region": (0.5, 0.85, "all"), "count": 1},
}
_WORD_TO_PART = {word: part for part, spec in PARTS.items() for word in spec["words"]}

# Features the clay render never carries. A claim faulting their absence
# faults the representation, not the mesh, and is refuted by construction.
FEATURE_WORDS = (
    "facial features", "facial feature", "face", "colour", "color", "texture",
    "surface detail", "eyes", "eye", "expression", "skin", "features",
)

_LACK = ("missing", "absent", "no", "without", "lacks", "lacking", "gone", "lost", "not there")
_DUPLICATE = ("two", "extra", "duplicated", "duplicate", "second", "double", "another")
_DETACH = ("detached", "detaching", "detach", "separate piece", "separate pieces",
           "disconnected", "fragmented", "falling apart", "not one", "not a single",
           "single, unified", "single unified", "loose piece", "floating")
_SOLIDITY = ("2d", "2-d", "two-dimensional", "two dimensional", "not solid", "not a solid",
             "not 3d", "not three-dimensional", "flat silhouette", "flat silhouettes")
_THIN = ("paper-thin", "paper thin", "thin", "flat", "collapsed", "collapse", "melted",
         "crushed", "caved")
_PANEL = ("panel", "plaque", "backdrop", "backing plate", "background plate", "slab")
# The panel vocabulary's substance words (the protocol's locus-twin
# set, DD #2555): a sentence naming one of these asserts something
# about a panel; the bare locus word alone does not.
_PANEL_SUBSTANCE = ("plaque", "backdrop", "backing", "slab")
# A reference-absence marker (issue #2607): the sentence names the
# reference as the absence's home — the part stands in the subject
# and not in the reference. That assertion is the extra-part claim
# class; before it was named, the same sentence fell to the panel
# check on its locus word and was refuted on a question it never
# asked.
_REFERENCE_ABSENCE = (
    "not in the reference", "not present in the reference",
    "does not appear in the reference", "doesn't appear in the reference",
    "not appear in the reference", "not shown in the reference",
    "reference has no", "reference does not have", "reference doesn't have",
    "reference lacks", "absent in the reference", "absent from the reference",
    "no such part in the reference")
_SIZE_HIGH = ("wide", "thick", "big", "large", "oversized", "huge", "long", "broad")
_SIZE_LOW = ("narrow", "small", "undersized", "tiny", "short", "slim", "skinny")
_SIDE_WORDS = ("left", "right")

# The lines the checks read against. Each is stated once, here, so the
# numbers a flag will one day quote are the numbers tested below.
_HEAD_STEP_REF = 0.78      # the reference's head reads as a distinct mass at or under this step
_HEAD_STEP_GONE = 0.90     # the mesh's top reads shoulder-wide at or over this step: no head step
_HEAD_STEP_HELD = 0.85     # the mesh shows its own head step at or under this: the head is there
_REACH_GAP_GONE = 0.06     # side reach (in height units) the mesh falls short of the reference
_REACH_GAP_HELD = 0.025
_SIDE_MASS_GONE = 0.5      # a part region's side mass at or under this share of the reference's
_SIDE_MASS_HELD = 0.7
_PRESENCE_HELD = 0.5       # a part's presence read — its region's occupancy against the
                           # reference's, over the whole region or on the claim's side —
                           # over this share: the part stands, and a shortfall on one side
                           # or in one third of the region is placement, not absence
                           # (issue #2620: the posed arm reads 0.985 on its side and the
                           # centred legs 0.62 over their region, while the set's genuine
                           # one-sided losses read 0.38 and under on the same quantities)
_PRESENCE_CUT = 1.5        # the presence read's own ceiling: a share this far over the
                           # reference's is the silhouette's own re-cutting signing the
                           # read — the outline moved onto other material (the check's
                           # armless figure reads 5.1 on the claim's side; the detached
                           # copy's side of defect-fragmented-hunyuan reads 2.0), so the
                           # read no longer measures the part and the presence gate
                           # abstains, leaving the standing settlement to proceed
_THIN_BOTH = 0.45          # a band this thin against the reference in BOTH projections
_THIN_HELD = 0.7           # widths in line with the reference at or over this, in either projection
_THIN_DEPTH_GONE = 0.15    # side/front width ratio under this, reference-free: a plate, not a body
_THIN_DEPTH_HELD = 0.3
_PROP_REF_WIDE = 1.3       # reference-relative proportion lines (no declared measure)
_PROP_REF_HELD = 1.15

# The proportion determination's lines (issue #2607), stated once
# here. The head leg is a conjunction: the head step and the head
# region's occupancy, mesh against reference, both over their
# lines — either quantity alone reads over its line on sound
# entries (the slab goods' steps, the big-headed goods'
# occupancies), and the conjunction reads over both on none of
# them. The mass leg is a single gross line: a band's mass share
# against the reference's own share of the same band, over a
# floor of reference share under which a band is a sliver whose
# ratio swings on raster noise. The goods' highest band ratio on
# the v2 set reads 1.406; the line stands at 1.6.
_PROP_STEP_RATIO_WIDE = 1.25
_PROP_HEAD_OCC_WIDE = 1.20
_PROP_MASS_EXCESS = 1.6
_PROP_MASS_FLOOR = 0.04
_PROP_EXCESS_HELD = 1.3    # a region reading under this throughout reads in line


def _tokens(sentence: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", sentence.lower())


def _has(sentence: str, phrases: tuple[str, ...]) -> bool:
    return any(p in sentence for p in phrases)


def _feature_in(tokens: list[str]) -> str | None:
    """The demanded-detail feature a sentence names, matched as words.

    Feature phrases match as consecutive token sequences — the same
    tokenising the part vocabulary uses — never as substrings: "face"
    is a substring of "surface", and the substring read named face for
    every surface claim (issue #2145). The longest match wins (the
    sentence's most specific term: "facial features" over "features"),
    then the earliest in the sentence, then FEATURE_WORDS order."""
    best = None
    for order, feature in enumerate(FEATURE_WORDS):
        words = _tokens(feature)
        for start in range(len(tokens) - len(words) + 1):
            if tokens[start:start + len(words)] == words:
                key = (-len(words), start, order)
                if best is None or key < best[0]:
                    best = (key, feature)
                break
    return best[1] if best else None


def _part_in(tokens: list[str]) -> tuple[str | None, str | None]:
    """(part, side) named in a token list; the side is the one nearest the part word."""
    for i, tok in enumerate(tokens):
        if tok in _WORD_TO_PART:
            side = None
            for j in (i - 1, i - 2, i + 1):
                if 0 <= j < len(tokens) and tokens[j] in _SIDE_WORDS:
                    side = tokens[j]
                    break
            return _WORD_TO_PART[tok], side
    return None, None


def _extra_noun(tokens: list[str]) -> str | None:
    """The noun an extra-part sentence names for the part the
    reference lacks: the word after "has no" in its reference
    clause, else the word after "extra" when that word names a
    thing rather than the class itself ("an extra part" names
    none), else None."""
    for i, tok in enumerate(tokens):
        if tok == "no" and i >= 1 and tokens[i - 1] == "has" \
                and i + 1 < len(tokens):
            return tokens[i + 1]
    for i, tok in enumerate(tokens):
        if tok == "extra" and i + 1 < len(tokens) \
                and tokens[i + 1] not in ("part", "parts"):
            return tokens[i + 1]
    return None


def classify(sentence: str) -> list[dict]:
    """The claims one sentence raises. A claim is {class, part, side, direction, view, text}.

    One sentence can raise two claims ("missing a head and facial
    features" is a missing-part claim and a demanded-detail claim); a
    sentence raising none returns []."""
    text = " ".join(sentence.split())
    low = text.lower()
    tokens = _tokens(low)
    part, side = _part_in(tokens)
    view = next((v for v in ("front", "back", "side", "top", "left", "right") if f"{v} view" in low), None)
    claims: list[dict] = []

    def add(cls, **kw):
        claim = {"class": cls, "part": None, "side": None, "direction": None, "view": view, "text": text}
        claim.update(kw)
        if claim not in claims:
            claims.append(claim)

    lack = any(tok in _LACK for tok in tokens) or "not there" in low
    # The extra-part claim (issue #2607): a reference-absence marker
    # names the class. The claim carries the part word as its anchor
    # when one stands, and the named noun as `extra` — from the
    # reference clause first ("the reference has no hat"), then the
    # word after "extra" when that word names a thing and not the
    # class itself. Where the marker stands, the "extra" wording
    # routes here rather than to duplicated_part, and the sentence
    # raises no panel claim from the bare locus word: its panel
    # content is the shadow of its own assertion, as an absence
    # sentence's is (DD #2555's locus twin, at raise time). The
    # marker also governs the lack reading of the same words:
    # "the reference has no tail" names the reference's absence,
    # and a missing_part claim raised on it would settle the
    # reference's absence as the subject's — so where the marker
    # stands, the sentence's lack is the extra-part claim's to
    # carry, and missing_part does not raise on it.
    extra_part = _has(low, _REFERENCE_ABSENCE)
    if extra_part:
        add("extra_part", part=part, extra=_extra_noun(tokens))
    if part and not extra_part and any(tok in _DUPLICATE for tok in tokens):
        add("duplicated_part", part=part, side=side)
    panel = _has(low, _PANEL)
    if _has(low, _SOLIDITY):
        add("solidity")
    elif not panel and _has(low, _THIN):
        add("thinness", part=part, side=side)
    if panel and not (extra_part and not _has(low, _PANEL_SUBSTANCE)):
        add("panel")
    if part and _has(low, _DETACH):
        add("detachment", part=part, side=side)
    elif _has(low, _DETACH):
        add("detachment")
    if part and lack and not extra_part and not any(
            c["class"] == "duplicated_part" for c in claims):
        add("missing_part", part=part, side=side)
    feature = _feature_in(tokens)
    if feature and (lack or feature in ("facial features", "facial feature")):
        add("demanded_detail", part=feature)
    if part:
        direction = None
        if any(tok in _SIZE_HIGH for tok in tokens):
            direction = "high"
        elif any(tok in _SIZE_LOW for tok in tokens) or "thin" in tokens:
            direction = "low"
        if direction and not any(c["class"] in ("missing_part", "duplicated_part", "thinness") for c in claims):
            add("proportion", part=part, side=side, direction=direction)
    if ("symmetr" in low or "pose" in low or "does not match" in low or "doesn't match" in low
            or "not match" in low or "mismatch" in low
            or ("extended" in low and part == "arm")):
        if not any(c["class"] == "missing_part" for c in claims):
            add("pose", part=part, side=side)
    return claims


def classify_text(text: str) -> list[dict]:
    """Every claim in a review explanation, sentence by sentence."""
    out: list[dict] = []
    for sentence in re.split(r"[.!?\n]+", text or ""):
        if sentence.strip():
            out.extend(classify(sentence))
    return out


# ---------------------------------------------------------------------------
# The measurements
# ---------------------------------------------------------------------------

def silhouette_profile(mask: bytearray, w: int, h: int, bands: int = BANDS) -> dict:
    """One silhouette's band profile, cut over its own outline: per band
    (top first) the mass share, the width in height units and as a share
    of the outline's width, the occupied share of the band's left /
    centre / right thirds — the band × side occupancy grid the part
    checks read — and the band's reach on each side.

    Reach is measured from the middle band's centre, in height units:
    the one anchor a removed part cannot move. A profile's own outline
    is a trap for extent (a mesh that lost an arm is widest at its
    torso, so its outline-relative extent reads whole); reach against
    the body's own centre and height survives the loss, which is what
    lets two profiles compare."""
    rows = [y for y in range(h) if any(mask[y * w:(y + 1) * w])]
    if not rows:
        return {"bands": [], "height": 0, "width": 0}
    top, bottom = rows[0], rows[-1]
    left = min(x for y in range(top, bottom + 1) for x in range(w) if mask[y * w + x])
    right = max(x for y in range(top, bottom + 1) for x in range(w) if mask[y * w + x])
    width = right - left + 1
    height = bottom - top + 1
    total = sum(mask)

    def band_rows(b: int) -> tuple[int, int]:
        return (top + height * b // bands, top + height * (b + 1) // bands)

    mid0, mid1 = band_rows(bands // 2)
    mid_xs = [x for y in range(mid0, mid1) for x in range(left, right + 1) if mask[y * w + x]]
    centre = (min(mid_xs) + max(mid_xs)) / 2.0 if mid_xs else (left + right) / 2.0
    grid = []
    for b in range(bands):
        y0, y1 = band_rows(b)
        cells = [mask[y * w + x] for y in range(y0, y1) for x in range(left, right + 1)]
        n_rows = max(1, y1 - y0)
        xs = [x for y in range(y0, y1) for x in range(left, right + 1) if mask[y * w + x]]
        third = width / 3.0
        shares = {}
        for name, lo, hi in (("left", 0.0, third), ("centre", third, 2 * third), ("right", 2 * third, float(width))):
            filled = sum(1 for y in range(y0, y1) for x in range(left, right + 1)
                         if mask[y * w + x] and lo <= (x - left) < hi)
            shares[name] = round(filled / max(1.0, n_rows * (hi - lo)), 4)
        grid.append({
            "band": b,
            "mass_share": round(sum(cells) / total, 4) if total else 0.0,
            "width_share": round((max(xs) - min(xs) + 1) / width, 4) if xs else 0.0,
            "width_units": round((max(xs) - min(xs) + 1) / height, 4) if xs else 0.0,
            "left_reach": round((centre - min(xs)) / height, 4) if xs else 0.0,
            "right_reach": round((max(xs) - centre) / height, 4) if xs else 0.0,
            **shares,
        })
    return {"bands": grid, "height": height, "width": width, "bbox": [left, top, right, bottom]}


_RASTER_SIZE = 180


def load_context(glb_path, reference_path=None) -> dict:
    """Load the judged GLB once and compute every profile the checks read:
    the mesh's front and side silhouettes (proportion.py's rasters) and,
    when a reference picture is given, its silhouette profile. Profiles
    are cut over each silhouette's own outline and compared through the
    anchors that survive a part's loss — width and reach in height
    units, mass shares, the head step (see silhouette_profile)."""
    from PIL import Image

    pts, faces = glb.load(Path(glb_path))
    points = [tuple(float(v) for v in p) for p in pts.tolist()]
    face_list = [tuple(int(v) for v in f) for f in faces.tolist()]
    ctx: dict = {"path": Path(glb_path), "points": pts, "faces": faces, "reference": None}
    if reference_path is not None:
        with Image.open(reference_path) as im:
            mask, w, h = proportion._mask(im)
        # The mask rides in the context: the duplicated-part check
        # reads it per claim, and re-opening the picture and re-cutting
        # the mask for every claim is the context rebuild in miniature
        # (issue #2092).
        ctx["reference"] = {"path": Path(reference_path),
                            "profile": silhouette_profile(mask, w, h), "size": (w, h),
                            "mask": (mask, w, h)}
    front = proportion._raster(points, face_list, 0, _RASTER_SIZE)
    side = proportion._raster(points, face_list, 2, _RASTER_SIZE)
    ctx["front"] = silhouette_profile(front, _RASTER_SIZE, _RASTER_SIZE)
    ctx["side"] = silhouette_profile(side, _RASTER_SIZE, _RASTER_SIZE)
    ctx["front_mask"] = (front, _RASTER_SIZE)
    # The side mask rides too (issue #2599): the detachment
    # determination's cross-check counts connected components over
    # each view's mask, and the settlement used to keep only the
    # front's.
    ctx["side_mask"] = (side, _RASTER_SIZE)
    return ctx


def _band_range(part: str) -> tuple[int, int]:
    lo, hi, _zone = PARTS[part]["region"]
    return int(lo * BANDS), max(int(lo * BANDS) + 1, int(round(hi * BANDS)))


def _region_occupancy(profile: dict, part: str, side: str | None = None) -> float | None:
    """Mean occupied share of the part's region in one profile's grid."""
    if not profile.get("bands"):
        return None
    lo_b, hi_b = _band_range(part)
    zone = PARTS[part]["region"][2]
    names = (side,) if side else (("left", "centre", "right") if zone == "all"
                                  else ("centre",) if zone == "centre" else ("left", "right"))
    vals = [profile["bands"][b][name] for b in range(lo_b, min(hi_b, BANDS)) for name in names]
    return round(sum(vals) / len(vals), 4) if vals else None


def _presence_ratio(mesh_front: dict, ref: dict, part: str, side: str | None) -> float | None:
    """The part's presence in its region, mesh against reference: the
    region's occupancy as a share of the reference's same read — over
    the whole region when side is None, on one side when it is named.
    None where either read cannot be taken (a reference occupancy of
    zero, an unreadable profile): the settlement that reads this
    abstains on None and proceeds on its standing lines rather than
    inventing a verdict (issue #2620)."""
    ref_occ = _region_occupancy(ref, part, side)
    mesh_occ = _region_occupancy(mesh_front, part, side)
    if not ref_occ or mesh_occ is None:
        return None
    return round(mesh_occ / ref_occ, 4)


def _head_step(profile: dict) -> float | None:
    """Head width over shoulder width: the step a headed silhouette shows at its top."""
    bands = profile.get("bands") or []
    if len(bands) < 3:
        return None
    head = max(bands[0]["width_share"], bands[1]["width_share"])
    shoulder = bands[2]["width_share"]
    if shoulder <= 0:
        return None
    return round(head / shoulder, 4)


def _result(outcome: str, reason: str, **measurements) -> dict:
    return {"outcome": outcome, "reason": reason, "measurements": measurements}


# ---------------------------------------------------------------------------
# The checks — one per claim class
# ---------------------------------------------------------------------------

def _piece_labels(ctx: dict):
    """(labels, largest share, piece count) for the context's mesh,
    computed once per context and reused by every detachment claim
    (issue #2092): the labels are a function of the mesh alone, and
    the piece propagation is the corroboration path's most expensive
    single measurement — a multi-claim reply was paying it twice per
    detachment claim (once inside largest_share, once for the region
    leg). The share and count are largest_share's own derivation from
    the same labels, so the numbers a claim quotes are unchanged."""
    cached = ctx.get("_pieces")
    if cached is None:
        faces, points = ctx["faces"], ctx["points"]
        labels = glb.pieces(faces, len(points))
        used = np.unique(faces)
        _vals, counts = np.unique(labels[used], return_counts=True)
        cached = (labels, float(counts.max() / len(used)), int(len(counts)))
        ctx["_pieces"] = cached
    return cached


def check_detachment(claim: dict, ctx: dict) -> dict:
    faces, points = ctx["faces"], ctx["points"]
    if not len(faces):
        return _result(INDETERMINATE, "the mesh has no triangles to read pieces from")
    labels, share, pieces = _piece_labels(ctx)
    base = {"pieces": pieces, "largest_share": round(share, 4)}
    part = claim.get("part")
    if pieces == 1:
        return _result(REFUTED, "the mesh is one connected piece", **base)
    if part:
        used = np.unique(faces)
        largest = int(np.bincount(labels[used]).argmax())
        ys = points[:, 1].astype(np.float64)
        xs = points[:, 0].astype(np.float64)
        lo_f, hi_f, _zone = PARTS[part]["region"]
        span = float(ys.max() - ys.min()) or 1.0
        top_frac = (ys.max() - ys) / span
        in_region = (top_frac >= lo_f) & (top_frac < hi_f)
        if claim.get("side"):
            mid = (float(xs.min()) + float(xs.max())) / 2.0
            in_region &= (xs < mid) if claim["side"] == "left" else (xs >= mid)
        region_used = np.array([v for v in used if in_region[v]])
        if len(region_used):
            held = float((labels[region_used] == largest).mean())
            base["part_share_in_largest"] = round(held, 4)
            if held <= 0.5:
                return _result(CORROBORATED,
                               f"the {part}'s vertices sit mostly outside the largest piece", **base)
            if held >= 0.9:
                return _result(REFUTED, f"the {part} is part of the largest piece", **base)
    if share < ONE_BODY_MIN_SHARE:
        return _result(CORROBORATED,
                       f"the mesh measures {pieces} pieces, the largest holding {share:.0%}", **base)
    return _result(REFUTED,
                   f"the largest piece holds {share:.0%} of the mesh, over the one-body line", **base)


# ---------------------------------------------------------------------------
# The detachment determination (issue #2599): the count against the
# declaration, owed whether or not any reviewer speaks
# ---------------------------------------------------------------------------

def _mask_components(mask: bytearray, size: int) -> int:
    """Connected components in one view's raster mask, under
    8-connectivity: a silhouette's thin diagonal strut is one piece
    of the figure, and a 4-connected read would split its
    projection. A small union-find over the mask's filled cells —
    deterministic, and at the raster's size it needs no library."""
    filled = {(i % size, i // size) for i, v in enumerate(mask) if v}
    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def root(cell):
        parent.setdefault(cell, cell)
        while parent[cell] != cell:
            parent[cell] = parent[parent[cell]]
            cell = parent[cell]
        return cell

    for x, y in filled:
        for other in ((x + 1, y), (x, y + 1), (x + 1, y + 1), (x - 1, y + 1)):
            if other in filled:
                ra, rb = root((x, y)), root(other)
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
    return len({root(cell) for cell in filled})


def _view_components(ctx: dict) -> dict:
    """Per-view connected-component counts over the context's
    rasters, computed once per context: the determination's
    cross-check. A view the context carries no mask for reads
    None — named unmeasured, never zero."""
    cached = ctx.get("_view_components")
    if cached is None:
        cached = {}
        for view in ("front", "side"):
            held = ctx.get(f"{view}_mask")
            cached[view] = _mask_components(held[0], held[1]) if held else None
        ctx["_view_components"] = cached
    return cached


def resolve_declared_pieces(entry: dict, entries: list[dict] | None = None
                            ) -> tuple[int | None, str | None]:
    """The piece count an entry's subject declares, and the form
    the declaration stands in: (count, "declared") from the
    entry's own declared_pieces field; (count, "enrolment") read
    from the enrolment record for an entry that predates the
    field — a construction takes its base entry's enrolment
    count (a construction's subject is its base body), any other
    entry its own. (None, None) when nothing resolves: no field,
    no enrolment count, or a construction whose base stands
    outside the set read. Never a silent default, and never the
    universal one-body line check_detachment's claim settlement
    falls back to — the set's own notes refute it (good-hi3d-int8:
    "good is a per-case expectation, not a universal one-body
    rule")."""
    declared = entry.get("declared_pieces")
    if isinstance(declared, int) and not isinstance(declared, bool) \
            and declared >= 1:
        return declared, "declared"
    source = entry.get("source") or {}
    holder = entry
    if source.get("recipe") and source.get("base"):
        holder = next((e for e in entries or [] if e.get("id") == source["base"]),
                      None)
        if holder is None:
            return None, None
    pieces = (holder.get("enrolment") or {}).get("pieces")
    if isinstance(pieces, int) and not isinstance(pieces, bool) and pieces >= 1:
        return pieces, "enrolment"
    return None, None


def detachment_determination(ctx: dict, entry: dict,
                             entries: list[dict] | None = None) -> dict:
    """Whether the entry's mesh stands in more pieces than its
    subject declares — the detachment determination, a measurement
    owed on every judged entry whether or not a reviewer raises
    the class (issue #2599).

    The measured count is the standing piece labelling's, over the
    entry's mesh; the declared count resolves from the entry's
    record (resolve_declared_pieces). Above the declaration
    corroborates — pieces stand detached beyond the subject's
    declared structure; at it refutes; below it reads
    indeterminate for this class, the reason naming the direction:
    fewer pieces than declared is fusion, a different
    configuration error (the prior-art packet's taxonomy names
    disconnection and fusion separately), not detachment.

    The cross-check rides in the measurements on every
    determination: per-view connected components over the front
    and side rasters load_context computes (view_components). A
    projection merges pieces that stand apart in depth, so a view
    count can under-read the geometry count and never overrules
    it; a view count above the geometry count names a
    raster/geometry disagreement on the record (views_over_geometry),
    and where the geometry leg cannot stand — a mesh with no
    triangles to label — the determination reads indeterminate
    with the view counts named as the only evidence standing,
    rather than a verdict built on a projection."""
    views = _view_components(ctx)
    declared, declaration_source = resolve_declared_pieces(entry, entries)
    faces = ctx["faces"]
    if not len(faces):
        return _result(
            INDETERMINATE,
            "the mesh has no triangles to read pieces from; the view "
            "counts stand as the only evidence and settle nothing",
            declared_pieces=declared, declaration_source=declaration_source,
            view_components=views)
    _labels, share, pieces = _piece_labels(ctx)
    base = {"pieces": pieces, "largest_share": round(share, 4),
            "declared_pieces": declared,
            "declaration_source": declaration_source,
            "view_components": views}
    over = [view for view in ("front", "side")
            if views.get(view) is not None and views[view] > pieces]
    if over:
        base["views_over_geometry"] = over
    if declared is None:
        return _result(
            INDETERMINATE,
            "no piece-count declaration resolves for this entry: it "
            "carries no declared_pieces, and no enrolment count "
            "stands for it or for the base it was constructed from",
            **base)
    if pieces > declared:
        return _result(
            CORROBORATED,
            f"the mesh measures {pieces} pieces against the subject's "
            f"declared {declared}; the largest piece holds {share:.0%} "
            f"of the mesh",
            **base)
    if pieces == declared:
        return _result(
            REFUTED,
            f"the mesh's piece count stands at the declared {declared}",
            **base)
    return _result(
        INDETERMINATE,
        f"the mesh measures {pieces} pieces, fewer than the declared "
        f"{declared}: fewer pieces than declared is fusion, a "
        f"different configuration error, not detachment",
        **base)


def _band_mass_excess(ref: dict, mesh: dict, bands=None) -> list[dict]:
    """The bands whose mesh mass share reads over the excess line
    against the reference's own share of the same band — the mass
    leg's raw read, shared by the proportion determination and the
    extra-part check (one line, stated once, at _PROP_MASS_EXCESS).
    A band under the reference-share floor is a sliver whose ratio
    swings on raster noise and is not read. Each standing band
    names the parts whose regions cover it."""
    out: list[dict] = []
    for b in (range(BANDS) if bands is None else bands):
        ref_share = ref["bands"][b]["mass_share"]
        if ref_share < _PROP_MASS_FLOOR:
            continue
        mesh_share = mesh["bands"][b]["mass_share"]
        ratio = round(mesh_share / ref_share, 4)
        if ratio >= _PROP_MASS_EXCESS:
            out.append({"band": b, "reference_mass_share": ref_share,
                        "mesh_mass_share": mesh_share, "ratio": ratio,
                        "parts": [p for p in PARTS
                                  if _band_range(p)[0] <= b < _band_range(p)[1]]})
    return out


def _largest_band_ratio(ref: dict, mesh: dict, bands=None) -> tuple[float, int] | None:
    """(ratio, band) of the largest band mass ratio over the
    floored bands — the nearest the mass leg came to firing, for
    the reasons that must quote the numbers they rest on."""
    best: tuple[float, int] | None = None
    for b in (range(BANDS) if bands is None else bands):
        ref_share = ref["bands"][b]["mass_share"]
        if ref_share < _PROP_MASS_FLOOR:
            continue
        ratio = round(mesh["bands"][b]["mass_share"] / ref_share, 4)
        if best is None or ratio > best[0]:
            best = (ratio, b)
    return best


def proportion_determination(ctx: dict) -> dict:
    """Whether the entry's proportions stand grossly over the
    reference's own — the proportion determination, a measurement
    owed on every judged entry whether or not a reviewer raises
    the class (issue #2607).

    Two legs, both read against the reference's own measurements
    of the same quantities. The head leg is a conjunction: the
    head step (head width over shoulder width, inside each
    silhouette) and the head region's occupancy, mesh against
    reference, both over their lines — the disc-headed
    construction reads 1.34 and 1.25, and no sound entry on the
    v2 set reads over both (the slab goods fail the occupancy
    side, the big-headed goods the step side, the declared
    variant heads under 1 on both). The mass leg reads the band
    mass distribution: a band holding _PROP_MASS_EXCESS times
    the reference's own share of that band is mass standing
    where the reference's body does not put it — the hatted
    construction's top bands read at twice their reference
    shares, and no sound entry's band reads over 1.406.

    Corroborated when either leg fires. Refuted when neither
    fires and the quantities stood readable — the reason quotes
    the readings, never a bare "in line". Indeterminate only
    when the quantities cannot be read: no reference profile,
    or no floored band and no head step between the silhouettes.
    The determination has no low side, by the record stated at
    the module head: gross shortfall is other checks' country.

    Both legs read the head only where the head premise stands
    (issue #2627). Where the run's own panel verdict stands on
    the mesh, the silhouette is the panel's outline and no read
    on it settles the entry's proportions at all — the object
    rule (issue #2626) at the determination: it reads
    indeterminate, naming the verdict. Where the mesh's head
    step reads at or over the missing-part check's gone line
    against a reference that shows a distinct head, the head's
    absence stands settled by that check, and what the top
    bands hold is the shoulders the mesh's own span promoted
    into them: the head leg does not fire, and the head's
    bands' excess is set aside — recorded in the measurements,
    not counted — while the determination settles on the bands
    that remain. The gate's edge is the gone line, not the held
    line: a step between the lines leaves the head's presence
    unsettled (the duplicated construction reads 0.8624 there,
    its second head standing as top-band excess), and its band
    excess is a head's, read as one."""
    # The object rule (issue #2626), at the determination: every
    # quantity below is read on the front silhouette, and a
    # silhouette the run itself determines to be a panel's
    # outline is not the figure — its head step is the
    # rectangle's top, its occupancy and band shares the
    # plaque's mass. (On defect-panel-hunyuan the determination
    # read step 2.1839 and occupancy 1.8773 over the plaque and
    # corroborated an oversized head on it, issue #2627.)
    if ctx.get("front_mask") is not None or ctx.get("path"):
        verdict = _panel_verdict(ctx)
        if verdict is not None:
            return _result(INDETERMINATE,
                           "the mesh's front silhouette is its panel's outline, not the "
                           "figure's: the panel verdict stands on this mesh, so no "
                           "silhouette read on it settles the entry's proportions",
                           fill=verdict["fill"], cover=verdict["cover"])
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return _result(INDETERMINATE,
                       "no reference silhouette to read proportions against")
    mesh = ctx["front"]
    ref_step, mesh_step = _head_step(ref), _head_step(mesh)
    step_ratio = round(mesh_step / ref_step, 4) if ref_step and mesh_step else None
    ref_occ = _region_occupancy(ref, "head")
    mesh_occ = _region_occupancy(mesh, "head")
    occ_ratio = round(mesh_occ / ref_occ, 4) \
        if ref_occ and mesh_occ is not None else None
    # The head premise (issue #2627): the missing-part check's
    # own head test — a reference showing a distinct head mass
    # (its step at or under _HEAD_STEP_REF) and a mesh whose top
    # reads shoulder-wide (its step at or over _HEAD_STEP_GONE)
    # — settles the head absent. On such a mesh the head leg's
    # quantities measure the shoulders, and the head's bands'
    # excess is the same shoulder mass; neither is a proportion
    # read. The excess outside the head's bands still reads.
    head_absent = ref_step is not None and mesh_step is not None \
        and ref_step <= _HEAD_STEP_REF and mesh_step >= _HEAD_STEP_GONE
    head_lo, head_hi = _band_range("head")
    if head_absent:
        read_bands = [b for b in range(BANDS) if not head_lo <= b < head_hi]
        set_aside = _band_mass_excess(ref, mesh, bands=range(head_lo, head_hi))
    else:
        read_bands = None
        set_aside = []
    excess = _band_mass_excess(ref, mesh, bands=read_bands)
    largest = _largest_band_ratio(ref, mesh, bands=read_bands)
    base = {"reference_head_step": ref_step, "mesh_head_step": mesh_step,
            "head_step_ratio": step_ratio,
            "reference_head_occupancy": ref_occ, "mesh_head_occupancy": mesh_occ,
            "head_occupancy_ratio": occ_ratio,
            "excess_bands": excess,
            "largest_band_ratio": largest[0] if largest else None,
            "largest_band": largest[1] if largest else None}
    if head_absent:
        base["head_premise"] = "absent"
        base["head_bands_set_aside"] = set_aside
    head_leg = not head_absent and step_ratio is not None \
        and occ_ratio is not None \
        and step_ratio >= _PROP_STEP_RATIO_WIDE \
        and occ_ratio >= _PROP_HEAD_OCC_WIDE
    if head_leg or excess:
        reasons = []
        if head_leg:
            reasons.append(
                f"the head reads oversized against the reference: its step "
                f"reads {step_ratio} of the reference's with head occupancy "
                f"at {occ_ratio} of the reference's")
        for e in excess:
            reasons.append(
                f"band {e['band']} holds {e['ratio']} of the reference's "
                f"mass share ({e['mesh_mass_share']} against "
                f"{e['reference_mass_share']})")
        part = "head" if head_leg or any("head" in e["parts"] for e in excess) \
            else (excess[0]["parts"][0] if excess and excess[0]["parts"] else None)
        return _result(CORROBORATED, "; ".join(reasons), **base, part=part)
    if step_ratio is None and largest is None:
        return _result(INDETERMINATE,
                       "the silhouettes read too short to take a head step "
                       "and no band clears the share floor", **base)
    reasons = []
    if head_absent:
        reasons.append(
            f"the head read stands set aside: the mesh's top is shoulder-wide "
            f"where the reference narrows to a head (its head step reads "
            f"{mesh_step} against the reference's {ref_step}) — the head's "
            f"absence is the missing-part check's settlement, and no "
            f"proportion sentence stands on it")
    reasons.append("no proportion leg fires")
    if step_ratio is not None and occ_ratio is not None and not head_absent:
        reasons.append(
            f"the head step reads {step_ratio} of the reference's with head "
            f"occupancy at {occ_ratio} (the head leg wants both over "
            f"{_PROP_STEP_RATIO_WIDE} and {_PROP_HEAD_OCC_WIDE})")
    if largest is not None:
        reasons.append(
            f"the largest band mass ratio reads {largest[0]} on band "
            f"{largest[1]} against the excess line {_PROP_MASS_EXCESS}")
    return _result(REFUTED, "; ".join(reasons), **base, part=None)


# ---------------------------------------------------------------------------
# The panel determination (issue #2666): the panel verdict, owed
# whether or not any reviewer speaks
# ---------------------------------------------------------------------------

def panel_determination(ctx: dict) -> dict:
    """Whether the entry's mesh carries its background as a solid
    panel — the panel determination, a measurement owed on every
    judged entry whether or not a reviewer raises the class
    (issue #2666).

    The determination is the run's own panel verdict
    (_panel_verdict): the front projection filling its outline
    box at plaque shape — fill and cover over the panel lines —
    computed on every judged context and ridden on it. Where the
    verdict stands, the determination corroborates, carrying the
    verdict's measurements (fill, cover) under its reason; where
    it does not, the determination refutes, in the words
    check_panel settles a narration claim with — the two records
    state the one measured fact the same way. There is no
    indeterminate form: the verdict is a pure function of the
    mesh's front projection, and its absence is a measured
    negative, not an unread quantity.

    The class stood alone before this determination: check_panel
    settles narration claims about a panel, but no leg raised the
    verdict itself as a suspicion, so the class's counted record
    rested on what a reading happened to say and on its sentences
    surviving the counting rules. On the acceptance re-earn's
    panel entry the narration degenerated into an absence loop
    whose panel assertions were locus twins of its head
    sentences, voided with them under rules each working as
    designed, and the class counted nothing while the mesh's
    panel stood measured on the record (DD #2666's Understand).
    The determination gives the measurement its own channel, as
    the detachment and proportion determinations gave theirs."""
    verdict = _panel_verdict(ctx)
    if verdict is not None:
        return _result(CORROBORATED, verdict["reason"],
                       fill=verdict["fill"], cover=verdict["cover"])
    return _result(REFUTED,
                   "the front projection is a figure, not a panel: "
                   "its outline does not fill")


def check_extra_part(claim: dict, ctx: dict) -> dict:
    """Settle an extra-part claim (issue #2607): a part present in
    the subject and absent in the reference, read as a
    proportion-layer fact — mass standing where the reference
    holds proportionally less, in the region the claim anchors
    (the named part's bands; the whole silhouette when the claim
    names a thing outside the part vocabulary, as the hatted
    construction's claim names a hat). The read is the proportion
    determination's: the shared band mass excess line, and the
    anchored region's occupancy at the same line. Before this
    class was named, the claim fell to the panel check on its
    locus word and was refuted on whether the figure is a plaque
    — a question it never asked."""
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return _result(INDETERMINATE,
                       "an extra part is read against the reference, and there is none")
    mesh = ctx["front"]
    part = claim.get("part")
    noun = claim.get("extra") or part or "part"
    if part in PARTS:
        lo_b, hi_b = _band_range(part)
        bands = range(lo_b, min(hi_b, BANDS))
        region = f"the {part}'s bands"
    else:
        bands = range(BANDS)
        region = "the silhouette"
    excess = _band_mass_excess(ref, mesh, bands)
    largest = _largest_band_ratio(ref, mesh, bands)
    m: dict = {"region": region, "excess_bands": excess,
               "largest_band_ratio": largest[0] if largest else None,
               "largest_band": largest[1] if largest else None}
    occ_ratio = None
    if part in PARTS:
        ref_occ = _region_occupancy(ref, part)
        mesh_occ = _region_occupancy(mesh, part)
        occ_ratio = round(mesh_occ / ref_occ, 4) \
            if ref_occ and mesh_occ is not None else None
        m.update(reference_occupancy=ref_occ, mesh_occupancy=mesh_occ,
                 occupancy_ratio=occ_ratio)
        if occ_ratio is not None and occ_ratio >= _PROP_MASS_EXCESS \
                and mesh_occ >= 0.1:
            return _result(CORROBORATED,
                           f"the {part}'s region holds {occ_ratio} of the "
                           f"reference's occupancy — mass stands there the "
                           f"reference's {part} does not account for", **m)
    if excess:
        e = excess[0]
        return _result(CORROBORATED,
                       f"band {e['band']} in {region} holds {e['ratio']} of "
                       f"the reference's mass share — the claimed extra "
                       f"{noun} stands as mass the reference does not carry",
                       **m)
    if (largest is None or largest[0] <= _PROP_EXCESS_HELD) \
            and (occ_ratio is None or occ_ratio <= _PROP_EXCESS_HELD):
        return _result(REFUTED,
                       f"{region} reads in line with the reference (largest "
                       f"band mass ratio "
                       f"{largest[0] if largest else 'unreadable'} against "
                       f"the held line {_PROP_EXCESS_HELD}); no extra mass "
                       f"stands where the claimed {noun} would stand", **m)
    return _result(INDETERMINATE,
                   f"{region}'s mass reads between the lines (largest band "
                   f"mass ratio {largest[0] if largest else 'unreadable'})",
                   **m)


def check_missing_part(claim: dict, ctx: dict, *, declared_parts=None) -> dict:
    part = claim.get("part")
    if not part:
        return _result(INDETERMINATE, "the claim names no part a check can address")
    if declared_parts is not None and part not in declared_parts:
        return _result(INDETERMINATE,
                       f"the subject declares no {part}; absence is only read against declared structure")
    # The object rule of the corroboration standard (issue #2626):
    # every read below is taken on the front silhouette, and a
    # silhouette the run itself determines to be a panel's outline
    # is not the figure the claim is about — its head step is the
    # rectangle's top, its occupancy the plaque's mass. Where the
    # panel verdict stands on the mesh, no silhouette read on it
    # settles a part's absence; the panel claim is the verdict this
    # mesh carries. (On defect-panel-hunyuan the head step read 1.0
    # over the plaque and corroborated a standing head as missing,
    # in both the claim's forms, at two consecutive bars.)
    if ctx.get("front_mask") is not None or ctx.get("path"):
        verdict = _panel_verdict(ctx)
        if verdict is not None:
            return _result(INDETERMINATE,
                           "the mesh's front silhouette is its panel's outline, not the "
                           "figure's: the panel verdict stands on this mesh, so no "
                           "silhouette read on it settles a part's absence",
                           fill=verdict["fill"], cover=verdict["cover"])
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return _result(INDETERMINATE, "no reference silhouette to read the part against")
    mesh_front = ctx["front"]
    if part == "head":
        # The head step: a headed silhouette narrows at its top (head
        # width against shoulder width); a headless one stays
        # shoulder-wide to the top, because what the mesh's own span
        # promotes into its top bands is its shoulders. The step is a
        # ratio inside each silhouette, so the two profiles compare
        # without a shared frame.
        ref_step, mesh_step = _head_step(ref), _head_step(mesh_front)
        if ref_step is None or mesh_step is None:
            return _result(INDETERMINATE, "the silhouettes are too short to read a head step")
        m = {"reference_head_step": ref_step, "mesh_head_step": mesh_step}
        if ref_step > _HEAD_STEP_REF:
            return _result(INDETERMINATE,
                           "the reference itself shows no distinct head mass to compare against", **m)
        if mesh_step >= _HEAD_STEP_GONE:
            return _result(CORROBORATED,
                           "the mesh's top is shoulder-wide where the reference narrows to a head", **m)
        if mesh_step <= _HEAD_STEP_HELD:
            return _result(REFUTED, "the mesh shows the same head step as the reference", **m)
        return _result(INDETERMINATE, "the mesh's head step sits between the lines", **m)
    zone = PARTS[part]["region"][2]
    if zone == "sides":
        return _check_side_extent(claim, ctx, ref)
    # Centre/all-zone parts (legs, feet, tail): side-half mass in the part's bands.
    lo_b, hi_b = _band_range(part)
    sides = (claim.get("side"),) if claim.get("side") else ("left", "right")
    worst = None
    for side_name in sides:
        ref_occ = _region_occupancy(ref, part, side_name)
        mesh_occ = _region_occupancy(mesh_front, part, side_name)
        if not ref_occ:
            continue
        ratio = round(mesh_occ / ref_occ, 4) if mesh_occ is not None else 0.0
        worst = (ratio, side_name, ref_occ, mesh_occ) if worst is None or ratio < worst[0] else worst
    if worst is None:
        return _result(INDETERMINATE, "the reference holds no mass in the part's region either")
    ratio, side_name, ref_occ, mesh_occ = worst
    m = {"side": side_name, "reference_occupancy": ref_occ, "mesh_occupancy": mesh_occ, "ratio": ratio}
    if ratio <= _SIDE_MASS_GONE:
        # Presence before shortfall (issue #2620): the thirds are cut
        # over each silhouette's own outline, so a part standing
        # centred in its outline reads short in both side thirds
        # while its mass stands in the region — defect-proportion-
        # smooth's legs read 0.109 and 0.0097 on the right third
        # against 0.62 and 0.67 over the region as a whole. Read the
        # region whole first: over the presence line the part
        # stands, and the third's shortfall is the silhouette's own
        # cut, not an absence. The read speaks only under its own
        # ceiling (_PRESENCE_CUT): past it the outline has moved
        # onto other material and the share measures that, not the
        # part — the gate abstains and the settlement below stands.
        presence = _presence_ratio(mesh_front, ref, part, None)
        if presence is not None and _PRESENCE_HELD < presence <= _PRESENCE_CUT:
            return _result(REFUTED,
                           f"the {part} stands in its region: the region as a whole holds "
                           f"{presence:.0%} of the reference's occupancy, so the shortfall "
                           f"on the {side_name} is where the silhouette's own cut places "
                           f"the part, not an absence",
                           **{**m, "region_presence_ratio": presence})
        return _result(CORROBORATED,
                       f"the {part}'s region holds {ratio:.0%} of the reference's mass on the {side_name}", **m)
    if ratio >= _SIDE_MASS_HELD:
        return _result(REFUTED, f"the {part}'s region holds mass in line with the reference", **m)
    return _result(INDETERMINATE, "the part's region mass sits between the lines", **m)


def _check_side_extent(claim: dict, ctx: dict, ref: dict) -> dict:
    """A side part (arm, hand, wing) is present as reach: how far the
    silhouette extends from the body's centre on that side, in height
    units, through the part's bands — the anchor a removed limb cannot
    move, where the outline's own edge moves with the loss. Reach is a
    pose read, though: a part standing in a different pose than the
    reference's reaches less far while standing at full presence, so a
    reach shortfall settles only after the part's presence in its
    region on that side has been read (issue #2620)."""
    part = claim["part"]
    lo_b, hi_b = _band_range(part)
    sides = (claim["side"],) if claim.get("side") else ("left", "right")
    worst = None
    for side_name in sides:
        key = f"{side_name}_reach"
        band_ids = list(range(lo_b, min(hi_b, BANDS)))
        gaps = {b: round(ref["bands"][b][key] - ctx["front"]["bands"][b][key], 4)
                for b in band_ids}
        if not gaps:
            continue
        # The read is taken over the part's signal bands (issue #830):
        # the bands where the reference's own reach stands out from
        # its median through the region — where the reference itself
        # places the part beyond its torso line. Against an input-
        # silhouette reference the part may occupy a single band while
        # the generated torso sits wider than the reference in every
        # other band; an aggregate over the whole region then lands
        # on a torso band, and a one-band part can never carry its
        # reading however completely it is removed. Where the
        # reference stands out nowhere — its reach uniform through
        # the region — every band is the part's band and the whole
        # region reads, as it stood. The upper quartile reads the
        # signal bands without letting one stray band speak alone;
        # where the reference places the whole part in one band, that
        # band's gap is the reading, and it is not a stray.
        reaches = sorted(ref["bands"][b][key] for b in band_ids)
        mid = len(reaches) // 2
        median_ref = (reaches[mid] if len(reaches) % 2
                      else round((reaches[mid - 1] + reaches[mid]) / 2, 4))
        signal = sorted(g for b, g in gaps.items()
                        if ref["bands"][b][key] > median_ref)
        read = signal if signal else sorted(gaps.values())
        upper = read[(3 * len(read)) // 4]
        worst = (upper, side_name) if worst is None or upper > worst[0] else worst
    if worst is None:
        return _result(INDETERMINATE, "no band in the part's region reads on both silhouettes")
    gap, side_name = worst
    m = {"side": side_name, "reach_gap": gap}
    if gap >= _REACH_GAP_GONE:
        # Presence before shortfall (issue #2620): defect-limb-
        # hunyuan's right arm hangs at the torso's side where the
        # reference's extends, and its reach reads 0.08 short while
        # the arm's mass in its region on that side stands at 0.985
        # of the reference's. Over the presence line the part
        # stands, and the reach shortfall is its pose. The read
        # speaks only under its own ceiling (_PRESENCE_CUT): past
        # it the outline has moved onto other material — the
        # check's armless figure reads 5.1 on the claim's side,
        # where the arm is genuinely gone and the reach settlement
        # below is the true one — and the gate abstains.
        presence = _presence_ratio(ctx["front"], ref, part, side_name)
        if presence is not None and _PRESENCE_HELD < presence <= _PRESENCE_CUT:
            return _result(REFUTED,
                           f"the {part} stands on the {side_name}: its region holds "
                           f"{presence:.0%} of the reference's occupancy there, so the "
                           f"reach shortfall is the part's pose, not an absence",
                           **{**m, "side_presence_ratio": presence})
        return _result(CORROBORATED,
                       f"the mesh reaches {gap:.2f} of its height less far than the reference "
                       f"on the {side_name} through the {part} bands", **m)
    if gap <= _REACH_GAP_HELD:
        return _result(REFUTED, f"the mesh reaches as far as the reference on the {side_name}", **m)
    return _result(INDETERMINATE, "the reach gap sits between the lines", **m)


# The separated-substance line (issue #2640): a separated piece
# names a duplication claim's substance when one piece beyond the
# body's largest holds at least this share of the part's region.
# The specimen's slab holds 0.157 of its arm region (a second
# separated piece 0.103); the same mesh's remaining fragment
# holds 0.011 — the line sits between the masses a reviewer
# could see as a second part and the fragments no reading
# names.
_SEPARATED_SUBSTANCE_MIN_SHARE = 0.05


def _separated_substance(claim: dict, ctx: dict, part: str) -> dict | None:
    """The substance read behind the declaration gate (issue
    #2640): what a duplication claim names, read in the piece
    form, when the part verdict itself is barred.

    A duplication claim asserts a presence — material standing
    in more masses than the body carries — and presence is a
    mesh fact the piece labelling already measures, where an
    absence is read only against a declared expectation. If a
    separated piece beyond the body's largest carries the
    part's material (the part's region read over the used
    vertices, split by piece, the claim's side honoured where
    it names one), the claim's substance can be named: the
    separated piece it reads as a second part. The settlement
    is the counted, misclassification-named form: refuted,
    because the claim asserts a part standing beyond the
    body's construction and the separated piece IS the
    construction — a piece standing apart is the detachment
    determination's country, settled on the same record by
    the piece count, not a duplication of the part — with the
    substance recorded in the measurements under `substance`,
    the mark the counting rules' substance rescue reads
    (tools/meshset/protocol.py). Where no separated piece
    carries the part, the substance cannot be named by any
    read this layer owns — the within-piece multiplicity is
    the barred count verdict itself — and this returns None:
    the gate's abstention stands, and indeterminate voiding
    is reserved for exactly those claims."""
    faces, points = ctx["faces"], ctx["points"]
    if not len(faces):
        return None
    labels, _share, pieces = _piece_labels(ctx)
    if pieces <= 1:
        return None
    # The used-vertex set is a function of the mesh alone; a
    # multi-claim reply pays its sort once per context, not once
    # per gated claim.
    used = ctx.get("_used_vertices")
    if used is None:
        used = np.unique(faces)
        ctx["_used_vertices"] = used
    largest = int(np.bincount(labels[used]).argmax())
    ys = points[:, 1].astype(np.float64)
    xs = points[:, 0].astype(np.float64)
    lo_f, hi_f, _zone = PARTS[part]["region"]
    span = float(ys.max() - ys.min()) or 1.0
    top_frac = (ys.max() - ys) / span
    in_region = (top_frac >= lo_f) & (top_frac < hi_f)
    if claim.get("side"):
        mid = (float(xs.min()) + float(xs.max())) / 2.0
        in_region &= (xs < mid) if claim["side"] == "left" else (xs >= mid)
    region_used = used[in_region[used]]
    if not len(region_used):
        return None
    counts = np.bincount(labels[region_used])
    total = int(counts.sum())
    present = np.nonzero(counts)[0]
    separated = present[present != largest]
    if not len(separated):
        return None
    biggest = int(counts[separated].max())
    if biggest / total < _SEPARATED_SUBSTANCE_MIN_SHARE:
        return None
    substance = {
        "form": "separated_piece",
        "pieces": pieces,
        "region_pieces": int(len(present)),
        "separated_share": round((total - int(counts[largest])) / total, 4),
        "largest_separated_share": round(biggest / total, 4),
    }
    return _result(
        REFUTED,
        f"the claim reads a separated piece as a second {part}: the "
        f"{part}'s material stands in {substance['region_pieces']} "
        f"pieces — the body's own and separated pieces holding "
        f"{substance['separated_share']:.0%} of the {part}'s region — "
        f"and a separated piece is the detachment determination's "
        f"country, settled on this record by the piece count against "
        f"the declaration, not a duplication of the {part} "
        f"(issue #2640)",
        substance=substance)


def check_duplicated_part(claim: dict, ctx: dict, *, declared_parts=None) -> dict:
    part = claim.get("part")
    if not part:
        return _result(INDETERMINATE, "the claim names no part a check can address")
    if declared_parts is not None and part not in declared_parts:
        named = _separated_substance(claim, ctx, part)
        if named is not None:
            return named
        return _result(INDETERMINATE, f"the subject declares no {part}")
    mask, size = ctx["front_mask"]
    masses, side_masses = _region_mass_counts(mask, size, part)
    declared = PARTS[part]["count"]
    m = {"mesh_masses": masses, "mesh_side_masses": side_masses, "declared_count": declared}
    ref = (ctx.get("reference") or {}).get("profile")
    ref_masses = ref_side_masses = None
    if ref and ctx.get("reference"):
        stored = ctx["reference"].get("mask")
        if stored is not None:
            rmask, rw, rh = stored
        else:
            from PIL import Image

            with Image.open(ctx["reference"]["path"]) as im:
                rmask, rw, rh = proportion._mask(im)
        ref_masses, ref_side_masses = _region_mass_counts(rmask, rw, part, rh)
        m["reference_masses"] = ref_masses
        m["reference_side_masses"] = ref_side_masses
    if masses == 0:
        return _result(INDETERMINATE, "the part's region is empty; absence is the missing-part check's question", **m)
    # Duplication is a count read against an expectation (issue #2140):
    # the reference's own count where a reference speaks — per side
    # when the claim names a side of a bilateral part, in total
    # otherwise — and the part's declared count where none does. Two
    # masses is the sound state of a bilateral part, so a bare count
    # corroborates nothing: the mesh must hold MORE than expected.
    side = claim.get("side")
    if side and declared == 2:
        mesh_n = side_masses[side]
        # The expectation's floor (issue #2607): a bilateral part
        # expects one mass on each side, and the reference's raster
        # cannot lower that — its two legs can merge into one mass
        # straddling the centre and read zero on a side they stand
        # on. The reference's count raises the expectation where it
        # reads higher; it never lowers it under the declared plan.
        exp_n = max(ref_side_masses[side], 1) if ref_side_masses is not None \
            else declared // 2
        m["expected_side_masses"] = exp_n
        if ref_side_masses is not None and ref_side_masses[side] < exp_n:
            m["expectation_floored"] = True
        if mesh_n > exp_n:
            return _result(CORROBORATED,
                           f"the {part}'s band holds {mesh_n} separated {_mass_word(mesh_n)} "
                           f"on the {side} against the expected {exp_n}", **m)
        if mesh_n == exp_n:
            return _result(REFUTED,
                           f"the {part} holds its expected count on the {side}", **m)
        return _result(REFUTED,
                       f"the {part} holds {mesh_n} separated {_mass_word(mesh_n)} on the "
                       f"{side}, under the expected {exp_n}; a shortfall is not a duplication", **m)
    # The expectation's floor (issue #2607), as on the side path:
    # the reference's total count for a part can read under the
    # declared count when its masses merge in the raster — two
    # legs standing together read as one mass — and a sound mesh
    # carrying the declared count was corroborated as duplicated
    # against that read on both headless entries of the v2 set.
    # The expectation stands at the declared count there; the
    # reference's count governs only where it reads higher.
    expected = max(ref_masses, declared) if ref_masses is not None else declared
    if ref_masses is not None and ref_masses < declared:
        m["expectation_floored"] = True
        source = ("the count the part declares (the reference's count reads "
                  "lower; a merged mass in the reference's raster does not "
                  "lower the expectation)")
    else:
        source = "the reference's count" if ref_masses is not None else "the count the part declares"
    if masses > expected:
        return _result(CORROBORATED,
                       f"the {part}'s band holds {masses} separated {_mass_word(masses)} against "
                       f"{expected}, {source}", **m)
    if masses == expected:
        return _result(REFUTED,
                       f"the {part}'s band holds {masses} separated {_mass_word(masses)}, "
                       f"{source} exactly", **m)
    return _result(REFUTED,
                   f"the {part}'s band holds {masses} separated {_mass_word(masses)}, "
                   f"under {expected} ({source}); a shortfall is not a duplication", **m)


def _mass_word(n: int) -> str:
    return "mass" if n == 1 else "masses"


def _label_masses(sub: np.ndarray) -> list[tuple[int, float]]:
    """The separated masses of a boolean band mask: (size, mean column)
    per connected component."""
    labels = np.zeros(sub.shape, dtype=np.int64)
    current = 0
    masses: list[tuple[int, float]] = []
    for start in zip(*np.nonzero(sub)):
        if labels[start]:
            continue
        current += 1
        stack = [start]
        labels[start] = current
        count = 0
        col_sum = 0
        while stack:
            cy, cx = stack.pop()
            count += 1
            col_sum += cx
            for ny in range(cy - 1, cy + 2):
                for nx in range(cx - 1, cx + 2):
                    if 0 <= ny < sub.shape[0] and 0 <= nx < sub.shape[1] and sub[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = current
                        stack.append((ny, nx))
        masses.append((count, col_sum / count))
    return masses


def _silhouette_centre(mask: bytearray, w: int, top: int, bottom: int) -> float:
    """The silhouette's centre column, read the way silhouette_profile
    anchors its reach: the middle band's filled centre — the anchor a
    removed part cannot move. Falls back to the whole outline's
    midpoint when the middle band reads empty."""
    height = bottom - top + 1
    mid0 = top + height * (BANDS // 2) // BANDS
    mid1 = top + height * (BANDS // 2 + 1) // BANDS
    xs = [x for y in range(mid0, mid1) for x in range(w) if mask[y * w + x]]
    if not xs:
        xs = [x for y in range(top, bottom + 1) for x in range(w) if mask[y * w + x]]
    return (min(xs) + max(xs)) / 2.0 if xs else w / 2.0


def _region_mass_counts(mask: bytearray, w: int, part: str, h: int | None = None) -> tuple[int, dict]:
    """(total, per-side) separated masses in the part's band range of
    one silhouette mask. A mass belongs to the side its own centre
    sits on, against the silhouette's centre column — so a mass
    straddling the centre (a centred head, the torso's band) counts
    once, on its centre's side, and two masses on one side count
    there however the band's filled extent lies."""
    h = h or w
    rows = [y for y in range(h) if any(mask[y * w:(y + 1) * w])]
    if not rows:
        return 0, {"left": 0, "right": 0}
    top, bottom = rows[0], rows[-1]
    lo_f, hi_f, _zone = PARTS[part]["region"]
    y0 = top + int(lo_f * (bottom - top + 1))
    y1 = top + int(hi_f * (bottom - top + 1))
    sub = np.zeros((max(1, y1 - y0), w), dtype=bool)
    for y in range(y0, min(y1, h)):
        sub[y - y0] = np.frombuffer(mask[y * w:(y + 1) * w], dtype=np.uint8).astype(bool)
    if not sub.any():
        return 0, {"left": 0, "right": 0}
    floor = 0.02 * sub.size
    centre = _silhouette_centre(mask, w, top, bottom)
    total = 0
    sides = {"left": 0, "right": 0}
    for size, mean_col in _label_masses(sub):
        if size < floor:
            continue
        total += 1
        sides["left" if mean_col <= centre else "right"] += 1
    return total, sides


def _region_masses(mask: bytearray, w: int, part: str, h: int | None = None) -> int:
    """Separated masses in the part's band range of one silhouette mask."""
    return _region_mass_counts(mask, w, part, h)[0]


def _glb_verdict(ctx: dict, gates: dict) -> dict:
    """The gates verdict for the context's mesh, computed once per
    context and reused by every proportion claim (issue #2092):
    check_glb reloads the mesh and re-rasters both projections, and a
    reply enumerating many proportion claims was paying that full
    geometry pass per claim. The verdict is a function of the mesh
    and the gates alone, so the numbers a claim quotes are unchanged."""
    cached = ctx.get("_glb_verdict")
    if cached is not None and cached[0] is gates:
        return cached[1]
    verdict = proportion.check_glb(ctx["path"], gates)
    ctx["_glb_verdict"] = (gates, verdict)
    return verdict


def _proportion_gates_leg(claim: dict, ctx: dict, gates: dict,
                          measure_id: str, direction: str) -> dict | None:
    """Settle a proportion claim on the declared measure, view by view
    (issue #2176). A settlement — corroboration or refutation alike —
    rests only on a view whose measure was successfully taken: the
    per-view verdict a silhouette actually produced (its chest
    reading stands), never on a view that was not requested, could
    not be measured, or read as a panel, whose failure list carries
    tokens no measurement earned. A claim that cites a view settles
    on that view alone: the gates leg's answer for it is terminal,
    because settling a side-view claim on the front view's measure
    is a dismissal on evidence the claim never named — the #2176
    diagnosis caught exactly that shape, a leg claim refuted on a
    combined failure list whose side view had taken no measure at
    all. Direction settles as its own outcome (issue #2340,
    iteration 4): a taken view whose measure fails as the opposite
    direction token to the claim's settles direction_contradiction,
    never a clean refutation — the #2340 record caught a head claim
    refuted with "reads inside its band" on measurements carrying
    the opposite token's failure. The inside-band prose below is
    therefore emitted only from the branch where the cited measure
    carries no failure token of its own: the prose is a function of
    the measurements it cites. Returns None when the leg does not
    settle (no row reads the claim's direction, or a view-less
    claim whose measure no declaring view successfully took),
    leaving the reference leg and the standing abstention to
    speak."""
    rows = [r for r in gates.get("measures") or [] if r.get("id") == measure_id]
    token_key = "high" if direction == "high" else "low"
    rows = [r for r in rows if r.get(token_key)]
    if not rows:
        return None
    verdict = _glb_verdict(ctx, gates)

    def row_for(view: str) -> dict | None:
        for row in rows:
            if row.get("view") == view:
                return row
        for row in rows:
            if row.get("view") == "any":
                return row
        return None

    def taken(view: str) -> bool:
        sub = verdict.get(view) or {}
        return int(sub.get("chest_px") or 0) > 0

    cited = claim.get("view")
    if cited:
        base = {"measure": measure_id, "view": cited}
        row = row_for(cited) if cited in ("front", "side") else None
        if row is None:
            return _result(INDETERMINATE,
                           f"the gates declare no {measure_id} measure reading "
                           f"{direction} on the {cited} view the claim cites, and a "
                           f"settlement may not rest on a view the claim did not name",
                           **base, view_consulted=False)
        if not taken(cited):
            return _result(INDETERMINATE,
                           f"the {cited} view's {measure_id} measure was not "
                           f"successfully taken, so it cannot settle a claim "
                           f"that cites that view",
                           **base, view_consulted=False,
                           failed=(verdict.get(cited) or {}).get("failed"))
        token = row[token_key]
        failed = (verdict.get(cited) or {}).get("failed") or []
        if token in failed:
            return _result(CORROBORATED,
                           f"the declared {measure_id} measure fails as {token} "
                           f"on the {cited} view the claim cites",
                           **base, view_consulted=True, failed=failed)
        opposite = row.get("low" if direction == "high" else "high")
        if opposite and opposite in failed:
            return _result(DIRECTION_CONTRADICTION,
                           f"the declared {measure_id} measure fails as "
                           f"{opposite} on the {cited} view the claim cites — "
                           f"the opposite direction to the claim's "
                           f"{direction}: the claimed part carries the defect "
                           f"the measure names, in the other direction",
                           **base, view_consulted=True, failed=failed)
        return _result(REFUTED,
                       f"the declared {measure_id} measure reads inside its "
                       f"band on the {cited} view the claim cites",
                       **base, view_consulted=True, failed=failed)
    settled_views: list[str] = []
    contradicted: list[tuple[str, str]] = []
    for view in ("front", "side"):
        row = row_for(view)
        if row is None or not taken(view):
            continue
        failed = (verdict.get(view) or {}).get("failed") or []
        token = row[token_key]
        if token in failed:
            return _result(CORROBORATED,
                           f"the declared {measure_id} measure fails as {token} "
                           f"on the {view} view",
                           measure=measure_id, failed=verdict.get("failed"))
        opposite = row.get("low" if direction == "high" else "high")
        if opposite and opposite in failed:
            contradicted.append((view, opposite))
            continue
        settled_views.append(view)
    if contradicted:
        view, opposite = contradicted[0]
        return _result(DIRECTION_CONTRADICTION,
                       f"the declared {measure_id} measure fails as {opposite} "
                       f"on the {view} view — the opposite direction to the "
                       f"claim's {direction}: the claimed part carries the "
                       f"defect the measure names, in the other direction",
                       measure=measure_id, failed=verdict.get("failed"),
                       views_consulted=settled_views + [v for v, _ in contradicted])
    if settled_views:
        return _result(REFUTED,
                       f"the declared {measure_id} measure reads inside its "
                       f"band on the {' and '.join(settled_views)} view"
                       f"{'s' if len(settled_views) > 1 else ''}",
                       measure=measure_id, failed=verdict.get("failed"),
                       views_consulted=settled_views)
    return None


def check_proportion(claim: dict, ctx: dict, *, gates: dict | None = None) -> dict:
    part, direction = claim.get("part"), claim.get("direction")
    if not part or not direction:
        return _result(INDETERMINATE, "the claim names no part or no direction")
    measure_id = PARTS[part]["measures"]
    declared_direction = bool(
        gates and measure_id and any(
            r.get("id") == measure_id
            and r.get("high" if direction == "high" else "low")
            for r in gates.get("measures") or []))
    if gates and measure_id:
        settled = _proportion_gates_leg(claim, ctx, gates, measure_id, direction)
        if settled is not None:
            return settled
    ref = (ctx.get("reference") or {}).get("profile")
    if part == "head" and ref and ref.get("bands"):
        ref_step, mesh_step = _head_step(ref), _head_step(ctx["front"])
        if ref_step and mesh_step:
            ratio = round(mesh_step / ref_step, 4)
            m = {"reference_head_step": ref_step, "mesh_head_step": mesh_step, "ratio": ratio}
            if direction == "high":
                if ratio >= _PROP_REF_WIDE:
                    return _result(CORROBORATED, "the head reads far wider against the shoulders than the reference's", **m)
                if ratio <= _PROP_REF_HELD:
                    return _result(REFUTED, "the head reads in line with the reference", **m)
            else:
                if ratio <= 1 / _PROP_REF_WIDE:
                    return _result(CORROBORATED, "the head reads far narrower against the shoulders than the reference's", **m)
                if ratio >= 1 / _PROP_REF_HELD:
                    return _result(REFUTED, "the head reads in line with the reference", **m)
            return _result(INDETERMINATE, "the head's proportion sits between the lines", **m)
    if declared_direction:
        return _result(INDETERMINATE,
                       f"the declared {measure_id} measure was not successfully "
                       f"taken on any view that declares it, and no reference "
                       f"ratio settles this proportion claim")
    return _result(INDETERMINATE,
                   "no declared measure and no reference ratio settle this proportion claim")


def _check_thinness_part(claim: dict, ctx: dict, part: str) -> dict:
    """Thinness for a claim that names a part (issue #2143): settled on
    the part's own region, never on the body's widths. Where the
    region table names the part's bands as its own (centre / all
    zones), the settlement is the region's fullness — occupied share
    of the region in the mesh's front profile against the reference's.
    A sides-zone part's region is shared with the torso in the
    silhouette, so its own width does not separate there: the check
    abstains, on the record, rather than quote the body's numbers
    against a part claim."""
    zone = PARTS[part]["region"][2]
    side = claim.get("side")
    if zone == "sides":
        return _result(INDETERMINATE,
                       f"the {part}'s region is shared with the torso in the silhouette, "
                       "so its own thinness does not separate there; the body-wide reading "
                       "settles body claims, not a part claim",
                       part=part, side=side)
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return _result(INDETERMINATE,
                       "a part's thinness is read against the reference's region, and there is none")
    ref_occ = _region_occupancy(ref, part, side)
    mesh_occ = _region_occupancy(ctx["front"], part, side)
    if ref_occ is None or mesh_occ is None or ref_occ <= 0:
        return _result(INDETERMINATE,
                       f"the reference holds no mass in the {part}'s region to read thinness against")
    ratio = round(mesh_occ / ref_occ, 4)
    m = {"reference_occupancy": ref_occ, "mesh_occupancy": mesh_occ, "occupancy_ratio": ratio}
    if ratio <= _THIN_BOTH:
        return _result(CORROBORATED,
                       f"the {part}'s region holds {ratio:.0%} of the reference's fullness", **m)
    if ratio >= _THIN_HELD:
        return _result(REFUTED,
                       f"the {part}'s region holds its fullness in line with the reference", **m)
    return _result(INDETERMINATE, f"the {part}'s fullness sits between the lines", **m)


def check_thinness(claim: dict, ctx: dict) -> dict:
    part = claim.get("part")
    if part:
        return _check_thinness_part(claim, ctx, part)
    ref = (ctx.get("reference") or {}).get("profile")
    if ref and ref.get("bands"):
        # Both projections read against the reference's band widths (the
        # reference picture is a front view; its widths are the expected
        # body's). Thin in one projection alone is view geometry — a
        # profile is narrow because it is a profile — so corroboration
        # needs the bands thin in both, and refutation needs only one
        # projection in line.
        front, side = [], []
        for b in range(BANDS):
            expected = ref["bands"][b]["width_units"]
            if expected <= 0:
                continue
            front.append(round(ctx["front"]["bands"][b]["width_units"] / expected, 4))
            side.append(round(ctx["side"]["bands"][b]["width_units"] / expected, 4))
        if front and side:
            thin_both = sum(1 for f, s in zip(front, side) if f <= _THIN_BOTH and s <= _THIN_BOTH)
            med_f = sorted(front)[len(front) // 2]
            med_s = sorted(side)[len(side) // 2]
            m = {"front_width_ratios": front, "side_width_ratios": side,
                 "median_front": med_f, "median_side": med_s, "thin_bands_both": thin_both}
            if thin_both >= BANDS // 2:
                return _result(CORROBORATED,
                               "half or more of the bands read thin against the reference in both projections", **m)
            if med_f >= _THIN_HELD or med_s >= _THIN_HELD:
                return _result(REFUTED, "the silhouette's widths read in line with the reference", **m)
            return _result(INDETERMINATE, "the widths sit between the lines", **m)
    # Reference-free: a body has depth. Side widths a small fraction of
    # front widths across the bands is a plate, whatever it depicts.
    ratios = []
    for b in range(BANDS):
        f = ctx["front"]["bands"][b]["width_units"]
        s = ctx["side"]["bands"][b]["width_units"]
        if f > 0:
            ratios.append(round(s / f, 4))
    if not ratios:
        return _result(INDETERMINATE, "no silhouette widths to compare")
    med = sorted(ratios)[len(ratios) // 2]
    m = {"side_front_width_ratios": ratios, "median_ratio": med}
    if med <= _THIN_DEPTH_GONE:
        return _result(CORROBORATED, "the mesh's depth reads as a small fraction of its width in most bands", **m)
    if med >= _THIN_DEPTH_HELD:
        return _result(REFUTED, "the mesh carries depth in line with its width", **m)
    return _result(INDETERMINATE, "the depth ratio sits between the lines", **m)


def check_solidity(claim: dict, ctx: dict) -> dict:
    points, faces = ctx["points"], ctx["faces"]
    if not len(points) or not len(faces):
        return _result(INDETERMINATE, "an empty mesh is the machine gates' finding, not this check's")
    p = points.astype(np.float64)
    spans = p.max(axis=0) - p.min(axis=0)
    m = {"faces": int(len(faces)), "spans": [round(float(s), 4) for s in spans]}
    if float(spans.min()) >= 0.05 * float(spans.max()):
        return _result(REFUTED, "the artifact is a volume: faces on all three axes with real span", **m)
    return _result(INDETERMINATE, "one axis is near-flat; the gates read degeneracy, this check does not", **m)


def check_demanded_detail(claim: dict, ctx: dict) -> dict:
    return _result(REFUTED,
                   f"the clay carries no {claim.get('part') or 'such detail'} by construction; "
                   "the claim faults the representation, not the mesh",
                   feature=claim.get("part"))


def _check_pose_part(claim: dict, ctx: dict, ref: dict, part: str) -> dict:
    """Pose for a part other than the arm (issue #2142): the same
    occupancy instrument, read over the named part's own region —
    per-side region occupancy in the mesh's front profile against the
    reference's. The arm's readings keep their own code path below;
    this one records its measurements under the part it settles."""
    ref_occ = {name: _region_occupancy(ref, part, name) for name in ("left", "right")}
    mesh_occ = {name: _region_occupancy(ctx["front"], part, name) for name in ("left", "right")}
    if any(v is None for v in (*ref_occ.values(), *mesh_occ.values())):
        return _result(INDETERMINATE, f"the {part}'s region does not read on both silhouettes")
    m = {f"reference_{part}_occupancy": ref_occ, f"mesh_{part}_occupancy": mesh_occ}
    if not any(ref_occ.values()):
        return _result(INDETERMINATE,
                       f"the reference holds no {part} mass to read a pose against", **m)
    low = claim["text"].lower()
    if "symmetr" in low:
        ref_asym = round(abs(ref_occ["left"] - ref_occ["right"]), 4)
        mesh_asym = round(abs(mesh_occ["left"] - mesh_occ["right"]), 4)
        m.update(reference_asymmetry=ref_asym, mesh_asymmetry=mesh_asym)
        same_way = (ref_occ["left"] - ref_occ["right"]) * (mesh_occ["left"] - mesh_occ["right"]) >= 0
        if ref_asym >= 0.15 and same_way and abs(ref_asym - mesh_asym) <= 0.25:
            return _result(REFUTED, "the reference pose is asymmetric the same way; the mesh matches it", **m)
        if ref_asym <= 0.1 and mesh_asym >= 0.35:
            return _result(CORROBORATED, f"the reference pose is symmetric and the mesh's {part} pattern is not", **m)
        return _result(INDETERMINATE, "the asymmetry comparison sits between the lines", **m)
    if "extended" in low or "both" in low:
        return _result(INDETERMINATE,
                       f"the extended-pattern reading is an arm measurement; it does not "
                       f"settle the {part}'s pose", **m)
    ratios = []
    for name in ("left", "right"):
        if ref_occ[name] > 0.02:
            ratios.append(round(mesh_occ[name] / ref_occ[name], 4))
    m["side_ratios"] = ratios
    if ratios and all(0.55 <= r <= 1.6 for r in ratios):
        return _result(REFUTED, f"the mesh's {part} pattern tracks the reference's", **m)
    if ratios and any(r <= 0.35 or r >= 2.2 for r in ratios):
        return _result(CORROBORATED, f"the mesh's {part} pattern diverges from the reference's", **m)
    return _result(INDETERMINATE, f"the {part} pattern sits between the lines", **m)


def check_pose(claim: dict, ctx: dict) -> dict:
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return _result(INDETERMINATE, "pose is read against the reference, and there is none")
    part = claim.get("part")
    if part and part != "arm":
        return _check_pose_part(claim, ctx, ref, part)
    lo_b, hi_b = _band_range("arm")

    def side_occ(profile):
        out = {}
        for name in ("left", "right"):
            vals = [profile["bands"][b][name] for b in range(lo_b, hi_b)]
            out[name] = round(sum(vals) / len(vals), 4)
        return out

    ref_occ, mesh_occ = side_occ(ref), side_occ(ctx["front"])
    m = {"reference_arm_occupancy": ref_occ, "mesh_arm_occupancy": mesh_occ}
    low = claim["text"].lower()
    if "symmetr" in low:
        ref_asym = round(abs(ref_occ["left"] - ref_occ["right"]), 4)
        mesh_asym = round(abs(mesh_occ["left"] - mesh_occ["right"]), 4)
        m.update(reference_asymmetry=ref_asym, mesh_asymmetry=mesh_asym)
        same_way = (ref_occ["left"] - ref_occ["right"]) * (mesh_occ["left"] - mesh_occ["right"]) >= 0
        if ref_asym >= 0.15 and same_way and abs(ref_asym - mesh_asym) <= 0.25:
            return _result(REFUTED, "the reference pose is asymmetric the same way; the mesh matches it", **m)
        if ref_asym <= 0.1 and mesh_asym >= 0.35:
            return _result(CORROBORATED, "the reference pose is symmetric and the mesh's arms are not", **m)
        return _result(INDETERMINATE, "the asymmetry comparison sits between the lines", **m)
    if "extended" in low or "both" in low:
        ref_low = min(ref_occ.values())
        mesh_low = min(mesh_occ.values())
        m.update(reference_low_side=ref_low, mesh_low_side=mesh_low)
        if mesh_low >= 0.5 and ref_low <= 0.3:
            return _result(CORROBORATED, "both of the mesh's sides hold arm mass where the reference holds one", **m)
        if mesh_low <= 0.35 and ref_low <= 0.35:
            return _result(REFUTED, "the mesh holds one side low, as the reference does", **m)
        return _result(INDETERMINATE, "the arm pattern sits between the lines", **m)
    ratios = []
    for name in ("left", "right"):
        if ref_occ[name] > 0.02:
            ratios.append(round(mesh_occ[name] / ref_occ[name], 4))
    m["side_ratios"] = ratios
    if ratios and all(0.55 <= r <= 1.6 for r in ratios):
        return _result(REFUTED, "the mesh's arm pattern tracks the reference's", **m)
    if ratios and any(r <= 0.35 or r >= 2.2 for r in ratios):
        return _result(CORROBORATED, "the mesh's arm pattern diverges from the reference's", **m)
    return _result(INDETERMINATE, "the arm pattern sits between the lines", **m)


_PANEL_VERDICT_UNSET = object()


def _panel_verdict(ctx: dict) -> dict | None:
    """The context mesh's panel verdict, computed once per context and
    ridden on it (issue #2321): the verdict is a pure function of the
    mesh, and a long fail explanation can raise panel claims by the
    hundred — settling each one by reloading, welding and rastering
    the whole mesh burned two hours on a single reading of a 73 MB
    mesh. Where the context carries its front raster (load_context
    rasters the front projection at the panel reading's own size),
    the verdict reads off that raster — the same reading
    panel_verdict returns on the same mesh, since the raster is the
    mesh's front projection either way; a context without the raster
    falls back to the path verdict, memoised the same way. None is a
    real verdict here (the mesh carries no panel), so the memo rides
    behind a sentinel, not a None check."""
    verdict = ctx.get("_panel_verdict", _PANEL_VERDICT_UNSET)
    if verdict is _PANEL_VERDICT_UNSET:
        front = ctx.get("front_mask")
        if front is not None:
            mask, size = front
            verdict = proportion.panel_verdict_from_raster(mask, size)
        else:
            verdict = proportion.panel_verdict(ctx["path"])
        ctx["_panel_verdict"] = verdict
    return verdict


def check_panel(claim: dict, ctx: dict) -> dict:
    verdict = _panel_verdict(ctx)
    if verdict is not None:
        return _result(CORROBORATED, verdict["reason"], fill=verdict["fill"], cover=verdict["cover"])
    return _result(REFUTED, "the front projection is a figure, not a panel: its outline does not fill")


_CHECKS = {
    "detachment": check_detachment,
    "missing_part": check_missing_part,
    "duplicated_part": check_duplicated_part,
    "extra_part": check_extra_part,
    "proportion": check_proportion,
    "thinness": check_thinness,
    "solidity": check_solidity,
    "demanded_detail": check_demanded_detail,
    "pose": check_pose,
    "panel": check_panel,
}


def check_claim(claim: dict, ctx: dict, *, declared_parts=None, gates: dict | None = None) -> dict:
    """Settle one claim. Returns the claim plus {outcome, reason, measurements}."""
    cls = claim.get("class")
    fn = _CHECKS.get(cls)
    if fn is None:
        return {**claim, **_result(INDETERMINATE, f"no check settles a {cls!r} claim")}
    if cls == "detachment":
        out = fn(claim, ctx)
    elif cls in ("missing_part", "duplicated_part"):
        out = fn(claim, ctx, declared_parts=declared_parts)
    elif cls == "proportion":
        out = fn(claim, ctx, gates=gates)
    else:
        out = fn(claim, ctx)
    if claim.get("view"):
        # The settled record states whether the named view was a
        # settlement input, so a reader is not left taking the
        # qualifier as consulted (issue #2144). The default is that
        # no check reads the claim's view — the checks settle mesh
        # truth from the geometry and the reference's front profile,
        # which is mostly view-independent. A check that does settle
        # on the cited view's own evidence (the proportion gates leg,
        # issue #2176) states that itself, and its statement
        # stands over the default.
        out = {**out, "measurements": {"view": claim["view"], "view_consulted": False,
                                       **out["measurements"]}}
    return {**claim, **out}


# A judging's progress record fires at most this often, in settled
# claims, so the record is bounded however many claims a reading
# raises (issue #2321).
PROGRESS_EVERY = 25


def corroborate(text: str, ctx: dict, *, progress=None, **kw) -> list[dict]:
    """Classify a review explanation and settle every claim it raises.

    progress, when given, is called as progress(settled, total) as
    the settling goes — every PROGRESS_EVERY claims and once at the
    end, and only for a judging long enough to cross the interval:
    a judging that runs long names where it stands in the run's own
    log instead of burning silently for hours (issue #2321)."""
    claims = classify_text(text)
    settled: list[dict] = []
    for claim in claims:
        settled.append(check_claim(claim, ctx, **kw))
        done = len(settled)
        if progress is not None and len(claims) > PROGRESS_EVERY and (
                done % PROGRESS_EVERY == 0 or done == len(claims)):
            progress(done, len(claims))
    return settled


# ---------------------------------------------------------------------------
# The structural source: suspicions raised by measurement, not by a reviewer
# ---------------------------------------------------------------------------

def structural_suspicions(ctx: dict, *, declared_parts=None) -> list[dict]:
    """Gross-class suspicions from the reference-relative structural profile.

    Runs whether or not any reviewer speaks — a cleanly missing head is
    invisible to the gates (their bands are cut over the mesh's own span)
    and was invisible to the best reviewer tried. Only the gross classes
    are raised here (Vira's ruling on #791): a declared part missing, a
    part duplicated, a gross occupancy break.

    The legs bind differently (issue #2010). The part legs name a part,
    so the opt-in rule binds them: no declared structure, no part
    verdict. The occupancy-break leg names no part at all — it compares
    the two profiles band by band and needs only the reference profile
    the context already loads — so it runs whenever a reference profile
    exists, declared parts or not. Bundled behind the declaration gate,
    it never ran on the workflow mesh routes, which declare no measures:
    the structural source was silent on exactly the family it was
    written for."""
    ref = (ctx.get("reference") or {}).get("profile")
    if not ref or not ref.get("bands"):
        return []
    out: list[dict] = []
    for part in declared_parts or []:
        if part not in PARTS:
            continue
        claim = {"class": "missing_part", "part": part, "side": None, "direction": None,
                 "view": None, "text": ""}
        settled = check_missing_part(claim, ctx, declared_parts=declared_parts)
        if settled["outcome"] == CORROBORATED:
            out.append({"source": "structural", "class": "missing_part", "part": part, **settled})
        dup = {"class": "duplicated_part", "part": part, "side": None, "direction": None,
               "view": None, "text": ""}
        settled = check_duplicated_part(dup, ctx, declared_parts=declared_parts)
        if settled["outcome"] == CORROBORATED:
            out.append({"source": "structural", "class": "duplicated_part", "part": part, **settled})
        elif PARTS[part]["count"] == 2:
            # The channel raises its finding in the form its
            # evidence supports (issue #2626): the un-sided count
            # read answers the total, and a bilateral part's
            # duplication can stand in the distribution — both
            # masses on one side, the other empty — under a sound
            # total (defect-fragmented-hunyuan's arm band: two
            # masses on the right against a total at the declared
            # count, the floored total read refuting what the
            # audits corroborated at two bars). A claim's own form
            # still governs a claim (issue #2140: an un-sided
            # sentence refutes on the total); the channel is not a
            # sentence, and where its evidence is a side it names
            # the side and settles the side's claim.
            for side_name in ("left", "right"):
                side_claim = {**dup, "side": side_name}
                settled = check_duplicated_part(side_claim, ctx,
                                                declared_parts=declared_parts)
                if settled["outcome"] == CORROBORATED:
                    out.append({"source": "structural", "class": "duplicated_part",
                                "part": part, "side": side_name, **settled})
    for b in range(BANDS):
        ref_mass = ref["bands"][b]["mass_share"]
        mesh_mass = ctx["front"]["bands"][b]["mass_share"]
        if ref_mass >= 0.08 and mesh_mass <= 0.3 * ref_mass:
            out.append({"source": "structural", "class": "occupancy_break", "part": None,
                        "outcome": CORROBORATED,
                        "reason": f"band {b} holds {mesh_mass:.0%} of the mesh's mass against "
                                  f"the reference's {ref_mass:.0%}",
                        "measurements": {"band": b, "reference_mass_share": ref_mass,
                                         "mesh_mass_share": mesh_mass}})
    return out
