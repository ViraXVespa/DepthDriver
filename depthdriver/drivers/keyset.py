"""Generate a character's pose keys as one set, against one skeleton.

A pose key set used to be generated one key at a time: each key was
redrawn over its own guide render and checked against that guide, and
nothing in the chain asked whether the keys still described *one*
character. The Video B smith's keys stood between 51% and 55% of the
frame from key to key, the record filed that as a pass, and in motion
the character changed size and proportions every frame (issues #1092,
#1104). The proportion check (#1092) measures a finished set after the
fact and says, in its own words, that proportion stability has to
exist at generation. This driver is that existence: the set is
generated as one job, and the measurement lives *inside* the loop.

The loop, per pose:

1. **Condition the guide on the master skeleton.** The pose's guide
   render is registered onto the master key's landmarks with
   `imaging/keyreg.py`'s warp — the guide is a deterministic render,
   so warping it is legitimate. A *drawing* is still never warped,
   squeezed or stretched to fit anything; that rule is the
   guide-redraw design's, and this loop keeps it.
2. **Redraw over the conditioned guide** through the existing
   guide-redraw workflow boundary (the generator below is the only
   place a model runs; the loop itself is plain measurement).
3. **Measure the drawing inside the loop**, two ways: fitted back
   onto its conditioned guide (the guide checker — silhouette, box,
   centroid), and its landmarks read and compared with the master's
   through keyreg's landmark-table interface (`keyreg.landmarks` /
   `keyreg.row` — the same rows `check_tables` gates), so the gate
   inherits the landmark reader's accuracy as the reader improves
   (issue #1105) without this loop changing. The comparison itself
   follows the provenance rule both gates share: a measure is
   compared only where the two keys read its lines the same
   measured way — a line either key read as a fallback estimate,
   or the two read by different routes, is *unmeasured* for that
   drawing, named as its blocker with the remedy, and no deviation
   is computed from it (issue #1134: a pinch-measured master
   against fallback hips minted a phantom deviation that exhausted
   every pose of the loop's first live run). The same rule covers
   the silhouette basis: a line the two keys read on different
   basis families (the picture's transparency against colour
   standing off a plate) is unmeasured too — the basis doctrine
   #1152 enforced in the residual gate, kept in the loop as well
   (issue #1722), so the #1147 phantom mechanism is closed in
   both places a subtraction happens. The remedy the loop's
   own text prescribes — the figure's feature colours — is a
   first-class input to the loop (`features`, issue #1149): the
   same feature definitions the proportion gate takes, passed
   through every read the loop makes, so a line the silhouette
   cannot read can still be measured on both sides of the gate,
   by the feature route, inside the loop where the redraws are.
4. **Redraw on a miss** — the better drawing kept, the worse
   discarded — up to the attempt budget. A pose whose drawings all
   miss keeps its best drawing and is *named* in the result; it is
   never quietly passed. A pose blocked on an unmeasured line is
   named for that, not for a deviation its drawings never had.
   A miss is also *acted on* (issue #1195): a try's adherence
   reads — its guide overlap, and the second-figure read below —
   change the next try's conditioning up a ladder (strength first,
   the guide's silhouette form last, one change per step), each
   change recorded on the attempt that carries it with the read
   that caused it. Before this, a retry changed only the seed: the
   loop could name a collapse but its hands were tied.

A drawing can also come back carrying **a second figure** — the
generator births a whole second character beside the first (issue
#1195: two of the proof run's eleven poses, whose merged landmarks
then read as a 3.9% head share and were filed as proportion
misses). Two bodies touch and merge into one silhouette mass, so
the read stands in the crown band, where the heads stay apart:
two head-scale column clusters there name the attempt as a
two-figure drawing — under that name, never as a deviation, since
rows read across two bodies measure neither.

One failure the per-drawing reads cannot tell from an ordinary miss
is a guide the generator is not following at all: every drawing
comes back at the same low overlap and the same wrong size in the
frame, whatever the seed — the conditioning never reaches the
drawings (issue #1150: in the Video B remake's final pass the whole
hammer family redrew full-frame at 12–35% overlap on every seed
while the walk poses' drawings varied and sometimes landed). The
loop reads each pose's tries for that shape — no try keeping the
guide, the best overlap under half what the guide checker asks for,
and no try taking the guide's size in the frame — and names it in
plain words, with both runs, in the pose's record and the set's
problems. A pose whose drawings vary and sometimes land, or one
that takes the guide's size under a different silhouette (a pose
redrawn over a sibling pose's guide, whose overlap can never be
high), is not given the name. The loop still spends the full budget
on a collapsed pose: with three tries the shape is only provable in
hindsight, and a pose can land on its last try from a low overlap —
the naming is the deliverable, and the attempt record stays exactly
the attempts that were spent.

Two service realities ride on top of the loop (issue #1227). A run
is 40–50 minutes of generation across its poses, and the generation
service can interrupt a call mid-pose: ComfyUI reports an
`execution_interrupted` event, which the comfy client's wait
surfaces as a `ComfyError` carrying the run's status messages. One
interruption used to kill the whole run in seconds — the production
run that filed the issue died 13 seconds in and was resubmitted
manually from zero. So a generation call that dies of an
interruption is retried, bounded, with backoff, *before* the
attempt is scored: the interruption is a property of the service,
not of a drawing that never happened. Only when the retries are
spent is the attempt scored as failed, with the interruption named
in its record; a pose no attempt could draw at all ends the run
with that named, its kept neighbours already safe. And when the
caller names a checkpoint folder, every kept pose is persisted
there as it lands — the kept key in the run's own `<name>.png`
form, its record in a manifest — and a later run over the same
folder carries the kept poses instead of regenerating them, so a
resubmission is a continuation, not a restart. A checkpoint is
trusted only as far as it is validated: the manifest must name
this run (same master skeleton, same seed, same canvas, same pose
set, same band, same reader configuration) and each kept key must
still read back on the shared canvas; anything else is named in
the result and ignored, never silently trusted.

When every pose is drawn, the finished set faces the proportion gate
itself (`keyreg.check_proportions`: the spread of the set as
generated, and the post-registration residuals — the decisive
measurement a warp cannot fake). The set is reported as holding its
skeleton only when that gate passes. The per-pose records (the guide
check, the landmark row, every attempt's seed and numbers) and the
set's landmark table are published with the result: the measures are
the deliverable, not an adjective about them.

Before any of that, the guides themselves face an intake read
(issue #1237). The loop's first live run was handed guides that were
production frames, not figure-only extractions — a brick wall and
bench band rode across the lower third — and nothing in the loop
looked at what it had been handed: the redraw reproduced the band,
every drawing's silhouette spanned the full frame, and its landmarks
were read off a figure-plus-set-dressing mass, so the run burned
itself out naming all eleven poses exhausted over a defect that was
in the inputs, not the drawings. Set dressing betrays itself
mechanically — a silhouette spanning the frame's full height, or a
horizontal band filled across nearly the whole width for a sustained
run of rows, is mass a lone figure does not have — so each guide's
silhouette signature is measured at intake, and a guide that fails
it refuses the set in plain words before a single generation is
spent being measured against a scenery mass.

A second entry point stands beside the first (issue #1698):
`compose_keyset`, the two-pass composition. Its poses carry a
prior pass's *drawings* where `generate_keyset`'s carry guide
renders, and it enters the loop below the conditioning step: no
registration, no warp — the prior drawing is its own conditioned
guide, fed to the generator as it stands. The distinction is the
founding rule's own: a guide render may be warped onto the master
because it is a deterministic render *of* the pose; a prior pass's
output is a drawing, and a drawing is never warped. Fed through
the first entry point, a drawing used as a guide is registered
and displaced before the sampler sees it — the #1308 Phase 2
measurement fed pass 1's keys back as guides at the ladder's best
rung and watched pass 2 spend everything pass 1 had bought (0 of
24 attempts guide-true against the original guides; paired
adherence means falling from 0.978 to 0.022 on the pose that had
nearly landed). Everything below the seam is the one loop: the
same intake read, the same in-loop measurement — the guide check
now reads each new drawing against the prior drawing itself, the
landmark reads and the proportion gate still read against the
master — the same feedback ladder, interruption retries and
checkpoint discipline, with the entry named in the checkpoint's
identity so the two entries never resume each other's runs.
"""
from __future__ import annotations

import json
import os
import random
import time
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.comfy.client import ComfyCancelled, ComfyError
from depthdriver.core.notproven import (KEYSET_COMPOSE_NOT_PROVEN,
                                        KEYSET_NOT_PROVEN, not_proven)
from depthdriver.imaging import guidecheck, keyreg

# How many drawings one pose gets before the loop keeps the best and
# names the miss — the guide-redraw loop's budget, kept: three tries
# distinguish a stubborn pose from an unlucky seed without turning a
# failing set into an afternoon.
DEFAULT_ATTEMPTS = 3

# How many times one generation call is retried when the service
# interrupts it, before the attempt is scored as failed (issue
# #1227): an interruption is transient by nature — the run that
# filed the issue died 13 seconds in and its manual resubmission
# ran clean — so a small bound with doubling backoff rides out a
# service hiccup without turning a dead service into an afternoon
# either.
DEFAULT_GEN_RETRIES = 2
DEFAULT_RETRY_BACKOFF = 5.0

# The checkpoint manifest's name in a run's output folder — beside
# the keyset-report.json the CLI writes when the run ends.
CHECKPOINT_NAME = "keyset-checkpoint.json"

# The silhouette overlap under which a drawing counts as not even
# roughly on its guide: half the agreement the guide checker asks
# for. One leg of the collapse read (`_guide_collapse`) — a pose is
# named as a guide the generator is not following only when every
# leg reads wrong on every try.
GUIDE_COLLAPSE_MAX_IOU = guidecheck.MIN_IOU / 2

# The guide intake read (issue #1237): a guide is supposed to hold
# one figure and nothing else, and set dressing betrays itself
# mechanically. A horizontal band counts as scenery when rows
# filled to at least this share of the frame's width run unbroken
# for at least 1% of the frame's height (and never fewer than two
# rows): a lone figure's widest extent — an outstretched arm, a
# coat hem — is a row or two at that width, not a slab. The other
# leg needs no constant: a silhouette whose crown is the frame's
# top row and whose sole is its bottom row spans the full frame
# height, which a figure placed on a shared canvas does not.
GUIDE_BAND_WIDTH_SHARE = 0.90

# A second figure stands in the crown band (issue #1195): the top
# quarter of the figure's height, where a figure's head is. Two
# bodies side by side touch lower down and merge into one connected
# mass — a component count reads one figure on the proof set's
# two-figure drawings — but their heads stay apart, so the band's
# column clusters are where the second figure is readable. A cluster
# counts as a head at 3% of the figure's total mass (the proof set's
# true heads read 8.4% and up; no non-head cluster in any one-figure
# drawing or guide reached 1.5%), and the second head must carry at
# least 40% of the largest head's mass — two figures of one character
# stand near-equal, a held object or a hair fragment does not.
SECOND_FIGURE_BAND_SHARE = 0.25
SECOND_FIGURE_MIN_HEAD_SHARE = 0.03
SECOND_FIGURE_MIN_HEAD_RATIO = 0.4
SECOND_FIGURE_MIN_GAP_SHARE = 0.02

# The feedback ladder (issue #1195): the conditioning states a pose
# climbs, one step per guide-miss, each step changing exactly one
# thing so the attempt record can attribute any movement to the
# change that caused it. The first state is the run as shipped —
# the sprite guide at the workflow's saved strength (1.0 on the
# guide-redraw workflow), passed as no setting at all, so the
# factory's own settings and the workflow default stand until a
# read says otherwise. Then the conditioning strength climbs; the
# last state holds the top strength and changes the guide's form.
FEEDBACK_LADDER = (("sprite", None), ("sprite", 1.25),
                   ("sprite", 1.5), ("silhouette", 1.5))

_MEASURES = (("height_share", "the figure's share of the frame"),
             ("head_share", "the crown-to-shoulder share of the figure's height"),
             ("torso_share", "the shoulder-to-hip share of the figure's height"),
             ("leg_share", "the hip-to-sole share of the figure's height"))


def _master_row(master, frame_height: int, features=None) -> dict:
    """Resolve the master skeleton to a landmark row in the keys'
    frame coordinates: a master key picture (measured, with the
    loop's features — the master must be read by the same reader
    configuration as the drawings it gates), or a landmark
    dict — the four rows, as `keyreg.row` builds them or as a
    generation log recorded them (the landmark-table interface the
    proportion gate itself consumes; a table is taken as given,
    features and all, in its stated provenances)."""
    if isinstance(master, dict):
        missing = [k for k in ("crown", "shoulder", "hip", "sole") if k not in master]
        if missing:
            raise ValueError("the master landmark set is missing its "
                             + ", ".join(missing) + " row(s)")
        row = keyreg.row(0, int(master["crown"]), int(master["shoulder"]),
                         int(master["hip"]), int(master["sole"]), frame_height)
        row["sole_cx"] = master.get("sole_cx")
        for line in ("shoulder", "hip"):
            if master.get(f"{line}_src") is not None:
                row[f"{line}_src"] = master[f"{line}_src"]
        if master.get("basis") is not None:
            row["basis"] = master["basis"]
        return row
    if isinstance(master, Image.Image):
        row = keyreg.landmarks(master, features)
        if row is None:
            raise ValueError("the master picture shows no figure to take a skeleton from")
        return row
    raise ValueError("the master must be a key picture or a landmark set "
                     "(crown, shoulder, hip, sole)")


def _unmeasured_words(line: str, drawing_src, master_src, why: str) -> str:
    """One line a drawing cannot be compared on, in plain words: the
    line named as the pose's blocker, the two readings named (the
    routes they were read by, or — for a basis cause — the
    silhouette bases they were read on), no deviation computed, the
    remedy stated."""
    if why == "basis":
        return (f"the {line} line is unmeasured for this drawing: the master read "
                f"it on {'an' if master_src[0] in 'aeiou' else 'a'} {master_src} "
                f"silhouette and the drawing on "
                f"{'an' if drawing_src[0] in 'aeiou' else 'a'} {drawing_src} "
                f"silhouette, and readings of one line taken on different "
                f"silhouette bases are different measurements of the figure, so "
                f"no deviation is computed for the measures that hang on it. "
                f"Read the whole comparison on one basis — the master and the "
                f"drawings all on their plates, or all keyed to transparency — "
                f"and the line will be compared")
    if why == "fallback":
        if drawing_src == "fallback":
            return (f"the {line} line is unmeasured for this drawing: the drawing's "
                    f"{line} line is a fallback estimate — a fixed share of the "
                    f"figure's height, not a measurement — while the master's was "
                    f"measured (by {master_src}), so no deviation is computed for "
                    f"the measures that hang on it. Supply the figure's feature "
                    f"colours for the {line} line, or a drawing whose silhouette "
                    f"lets the width profile read the {line}, and the line will "
                    f"be measured on both")
        return (f"the {line} line is unmeasured for this drawing: the master's "
                f"{line} line is a fallback estimate — a fixed share of the "
                f"figure's height, not a measurement — while the drawing's was "
                f"measured (by {drawing_src}), so no deviation is computed for "
                f"the measures that hang on it. Take the master from a key whose "
                f"{line} line is measured, or supply the figure's feature "
                f"colours for the {line} line, and the line will be measured "
                f"on both")
    return (f"the {line} line is unmeasured for this drawing: the master read it "
            f"by {master_src} and the drawing by {drawing_src}, and readings "
            f"from different routes are not subtracted from each other, so no "
            f"deviation is computed for the measures that hang on it. Supply "
            f"the figure's feature colours for the {line} line so both keys "
            f"read it by that route, or neither, and the line will be compared")


def _deviations(row: dict | None, mrow: dict,
                band: float) -> tuple[float, list[str], list[str]]:
    """One drawing's landmark row against the master's: the worst
    deviation across the comparable shares, a plain-words problem
    per measure past the band, and the lines that cannot be compared
    at all. A measure is compared only where the two keys read its
    lines the same measured way (`keyreg.line_state`) — a fallback
    estimate on either side, or two different measured routes, makes
    the line unmeasured for this drawing: named as the blocker,
    never as a deviation, so a pose cannot exhaust its attempts
    chasing a difference between routes (issue #1134). Two readings
    on different silhouette basis families make the line unmeasured
    the same way: the difference is a property of the bases, not of
    the drawings (issues #1147, #1722). A drawing with no figure
    deviates fully."""
    if row is None:
        return 1.0, ["the drawing shows no figure to measure"], []
    blocked: set[str] = set()
    unmeasured: list[str] = []
    for line in ("shoulder", "hip"):
        state, why = keyreg.line_state([row.get(f"{line}_src"),
                                        mrow.get(f"{line}_src")])
        if state == "unmeasured":
            blocked.add(line)
            unmeasured.append(_unmeasured_words(line, row.get(f"{line}_src"),
                                                mrow.get(f"{line}_src"), why))
    # The basis rule the residual gate keeps (issue #1147), kept
    # here too (issue #1722): this comparison subtracts the
    # drawing's shares from the master's, and a line read on two
    # silhouette basis families is two different measurements of
    # the figure even at the same route — `check_tables` refuses
    # that subtraction for the finished set, and the loop must
    # refuse it per drawing, or the phantom-deviation mechanism
    # #1152 closed in the gate stays structurally open in the
    # loop. A row that states no basis makes no claim and never
    # by itself blocks a line.
    mfam = keyreg._basis_family(mrow.get("basis"))
    dfam = keyreg._basis_family(row.get("basis"))
    if mfam is not None and dfam is not None and mfam != dfam:
        for line in ("shoulder", "hip"):
            if line not in blocked:
                blocked.add(line)
                unmeasured.append(_unmeasured_words(line, row.get("basis"),
                                                    mrow.get("basis"), "basis"))
    worst = 0.0
    problems: list[str] = []
    for key, words in _MEASURES:
        if any(line in blocked for line in keyreg.MEASURE_LINES[key]):
            continue
        dev = abs(row[key] - mrow[key])
        worst = max(worst, dev)
        if dev > band:
            problems.append(f"{words} does not sit on the master's: the drawing reads "
                            f"{row[key]:.1%} against the master's {mrow[key]:.1%} — a "
                            f"deviation of {dev * 100:.1f} points against a band of "
                            f"{band * 100:.1f} points")
    return worst, problems, unmeasured


def _score(guide_check: dict, worst_dev: float, dev_problems: list[str],
           unmeasured: list[str], second: dict | None = None) -> tuple:
    """How drawings of one pose rank: a one-figure drawing always
    outranks a two-figure one (issue #1195 — a second figure is not
    a worse proportion, it is a different defect); then a drawing
    measured and true, then one measured and missing (its numbers
    are real), then one that could not be measured on a line at
    all; within a state, guide-true first, then the guide
    agreement, then the smaller landmark deviation. Deterministic,
    so a tie keeps the earlier drawing."""
    state = 0 if unmeasured else (1 if dev_problems else 2)
    return (0 if second is not None else 1, state,
            1 if guide_check["ok"] else 0,
            float(guide_check.get("iou") or 0.0), -worst_dev)


def _guide_intake(name: str, guide: Image.Image) -> str | None:
    """One guide's intake read (issue #1237): is this picture a
    figure-only extraction, or does it carry scenery? Measured off
    the guide's own silhouette — the read every landmark in the
    loop stands on — before the guide is conditioned or a single
    generation is spent against it. Two signatures name set
    dressing: the silhouette spanning the frame's full height
    (crown on the top row, sole on the bottom row), and a
    horizontal band filled across nearly the whole frame width for
    a sustained run of rows — a wall, a bench, a floor slab. Either
    one means the landmarks read from this guide would be read off
    figure-plus-scenery, so the guide is named in plain words, with
    its numbers and the remedy. None is a guide the loop can use.
    A guide with no silhouette at all is not this read's call —
    the loop's existing reads name that in their own words."""
    mask, _basis = guidecheck.silhouette(guide)
    if not mask.any():
        return None
    height, width = mask.shape
    rows = np.flatnonzero(mask.any(axis=1))
    crown, sole = int(rows[0]), int(rows[-1])
    findings: list[str] = []
    if crown == 0 and sole == height - 1:
        findings.append(
            f"its silhouette spans the full frame height — the crown is "
            f"the frame's top row and the sole its bottom row, a height "
            f"share of {(sole - crown + 1) / height:.1%} of the canvas")
    widths = mask.sum(axis=1)
    wide = widths >= GUIDE_BAND_WIDTH_SHARE * width
    best_start, best_len, run_start = 0, 0, None
    for y in range(height + 1):
        if y < height and wide[y]:
            run_start = y if run_start is None else run_start
        else:
            if run_start is not None and y - run_start > best_len:
                best_start, best_len = run_start, y - run_start
            run_start = None
    if best_len >= max(2, round(0.01 * height)):
        band_share = float(widths[best_start:best_start + best_len].min()) / width
        findings.append(
            f"it carries a horizontal band across rows {best_start}–"
            f"{best_start + best_len - 1}, filled to at least "
            f"{band_share:.0%} of the frame's width on every one of those "
            f"rows — a wall, bench or floor mass, not part of a lone figure")
    if not findings:
        return None
    return (f"pose {name!r}: the guide is not a figure-only extraction — "
            + " and ".join(findings)
            + ". Every landmark the loop would read from this guide would "
              "be read off figure-plus-scenery, so the set is refused at "
              "intake, before any generation is spent on it. Re-extract "
              "the guide so it holds the figure only, and the set can be "
              "generated")


def _ground_mask(drawing: Image.Image) -> np.ndarray:
    """The drawing's figure mask, read for the second-figure read.

    A transparent drawing's alpha is its figure (`guidecheck`'s own
    basis). An opaque plate is re-referenced to its border ring's
    median colour with the ring's own spread setting the threshold —
    `guidecheck.silhouette`'s plate-ring derivation, applied
    directly: the corner-referenced plate read counts a gradient
    plate's own ground as figure when the corner's shade sits
    further than the threshold from the field's far side (the proof
    run's two-figure drawing read mask_share 0.996 that way), and a
    mask that is the whole frame cannot carry a two-figure read."""
    mask, basis = guidecheck.silhouette(drawing)
    if basis["kind"] == "alpha":
        return mask
    rgb = np.asarray(drawing.convert("RGB")).astype(int)
    height, width = rgb.shape[:2]
    rw = max(1, min(8, min(height, width) // 100))
    ring = np.concatenate([rgb[:rw].reshape(-1, 3), rgb[-rw:].reshape(-1, 3),
                           rgb[:, :rw].reshape(-1, 3), rgb[:, -rw:].reshape(-1, 3)])
    background = np.median(ring, axis=0)
    spread = float(np.percentile(np.abs(ring - background).sum(axis=1), 99))
    threshold = max(guidecheck.PLATE_MIN_DIST, int(spread) + 18)
    return np.abs(rgb - background).sum(axis=2) > threshold


def _second_figure(drawing: Image.Image) -> dict | None:
    """Name a drawing that carries a second figure (issue #1195).

    The read: in the crown band — the top `SECOND_FIGURE_BAND_SHARE`
    of the figure's height — cluster the columns carrying silhouette
    mass (bridging gaps up to 1% of the frame's width: hair strands
    and the like) and count the clusters head-scale by the constants
    above. Two heads standing apart by at least
    `SECOND_FIGURE_MIN_GAP_SHARE` of the frame's width are a second
    figure. Returns the read (the heads' columns and mass shares) or
    None. On the proof set that motivated it, the two-figure
    drawings read two heads at 8.4–10.1% of the figure's mass each
    and every one-figure drawing and guide read one."""
    mask = _ground_mask(drawing)
    total = int(mask.sum())
    if not total:
        return None
    rows = np.nonzero(mask.any(axis=1))[0]
    top, bottom = int(rows[0]), int(rows[-1])
    height = bottom - top + 1
    band = mask[top:top + max(1, int(height * SECOND_FIGURE_BAND_SHARE))]
    colmass = band.sum(axis=0)
    width = mask.shape[1]
    bridge = max(2, int(round(width * 0.01)))
    clusters: list[tuple[int, int, int]] = []
    start = prev = None
    for col in np.nonzero(colmass > 0)[0]:
        col = int(col)
        if start is None or col - prev > bridge:
            if start is not None:
                clusters.append((start, prev, int(colmass[start:prev + 1].sum())))
            start = col
        prev = col
    if start is not None:
        clusters.append((start, prev, int(colmass[start:prev + 1].sum())))
    heads = [c for c in clusters
             if c[2] >= SECOND_FIGURE_MIN_HEAD_SHARE * total]
    if len(heads) < 2:
        return None
    heads.sort(key=lambda c: -c[2])
    big, small = heads[0], heads[1]
    if small[2] < SECOND_FIGURE_MIN_HEAD_RATIO * big[2]:
        return None
    first, second = sorted((big, small))
    if second[0] - first[1] - 1 < SECOND_FIGURE_MIN_GAP_SHARE * width:
        return None
    named = [{"columns": [a, b], "mass": m, "share": round(m / total, 4)}
             for a, b, m in (first, second)]
    return {"heads": named,
            "message": (f"the drawing carries a second figure: two head-scale "
                        f"masses stand in the crown band of its silhouette "
                        f"({named[0]['share']:.1%} and {named[1]['share']:.1%} of "
                        f"the figure's mass, at columns {named[0]['columns']} and "
                        f"{named[1]['columns']}), where one figure has one head — "
                        f"the landmark rows read across two bodies are not a "
                        f"measurement of either, so the attempt is named for the "
                        f"second figure, not for a proportion deviation")}


def _silhouette_form(guide: Image.Image) -> Image.Image:
    """The guide in silhouette form: its figure as one flat mass of
    the figure's own median colour, the guide's alpha shape kept —
    the loop's second guide preparation (issue #1195). The interior
    detail is what a generator can improvise a second figure out
    of; the silhouette keeps the geometry the guide exists to
    impose. Whether the generator follows this form better is the
    live re-run's measurement, not this function's claim."""
    mask = guidecheck._mask(guide)
    rgba = np.asarray(guide.convert("RGBA"))
    figure = rgba[:, :, :3][mask]
    out = np.zeros(rgba.shape, dtype=np.uint8)
    if len(figure):
        colour = np.median(figure, axis=0).astype(np.uint8)
        out[mask] = (int(colour[0]), int(colour[1]), int(colour[2]), 255)
    return Image.fromarray(out, "RGBA")


def _guide_collapse(tries: list[dict], guide_share: float,
                    band: float) -> dict | None:
    """Read one pose's tries for a guide the generator is not
    following (issue #1150). Three legs, all read from the measures
    the loop already takes, and all three must read wrong on every
    try before the name is given:

    - no try kept its guide (the guide checker's own verdict);
    - the best silhouette overlap across the tries stays under
      `GUIDE_COLLAPSE_MAX_IOU` — no drawing even roughly landed on
      the guide's silhouette;
    - no try took the guide's size in the frame: every drawing's
      figure share sits outside the proportion band around the
      conditioned guide's own share (a drawing with no figure read
      at all counts as not having taken it).

    Each leg alone names too much. A drawing can miss the guide
    check while overlapping it well (its proportions are the miss,
    not the conditioning); an overlap can stay low while the size
    lands (a pose redrawn over a sibling pose's guide — the
    silhouette can never match, but the conditioning demonstrably
    reached the drawing); and a set where the generator responds to
    its seeds shows it in at least one try landing. Only when the
    seed changes nothing — same low overlap, same wrong size, every
    time — is the honest sentence that the generator is not
    following this guide. Returns the naming record, or None."""
    # Tries the service interrupted past their retry bound produced
    # no drawing at all (issue #1227): they are not evidence about
    # the guide's conditioning — their overlap was never measured,
    # not measured at zero — so the read stands on the tries that
    # drew.
    tries = [t for t in tries if not (t.get("iou") is None
                                      and t.get("landmarks") is None
                                      and t.get("interruptions"))]
    if not tries or any(t["guide_ok"] for t in tries):
        return None
    ious = [float(t.get("iou") or 0.0) for t in tries]
    if max(ious) >= GUIDE_COLLAPSE_MAX_IOU:
        return None
    shares: list[float | None] = []
    for t in tries:
        row = t.get("landmarks")
        shares.append(None if row is None else row.get("height_share"))
    if any(s is not None and abs(s - guide_share) <= band for s in shares):
        return None
    iou_words = ", ".join(f"{v:.0%}" for v in ious)
    share_words = ", ".join("no figure read" if s is None else f"{s:.0%}"
                            for s in shares)
    message = (f"the generator is not following this pose's guide: in "
               f"{len(tries)} {'try' if len(tries) == 1 else 'tries'} the "
               f"drawings' silhouette overlap with the guide ran {iou_words} "
               f"— the best, {max(ious):.0%}, is under the "
               f"{GUIDE_COLLAPSE_MAX_IOU:.0%} that counts as ignoring a guide "
               f"(half the {guidecheck.MIN_IOU:.0%} the guide checker asks "
               f"for) — and no drawing took the guide's size in the frame: "
               f"the figure's share of the frame ran {share_words} against "
               f"the guide's {guide_share:.0%}, never within the "
               f"{band * 100:.1f}-point band. More tries on this guide would "
               f"redraw the same unfollowed drawing; the guide or its "
               f"conditioning has to change")
    return {"ious": [round(v, 4) for v in ious],
            "best_iou": round(max(ious), 4),
            "iou_floor": GUIDE_COLLAPSE_MAX_IOU,
            "guide_share": round(guide_share, 4),
            "shares": [None if s is None else round(s, 4) for s in shares],
            "message": message}


def _interrupted(exc: BaseException) -> bool:
    """Whether a generation call died of a service interruption
    (issue #1227). The shape is the codebase's own, not a taxonomy
    invented here: ComfyUI answers an interrupted run with an
    `execution_interrupted` event in its status messages, and the
    comfy client's wait raises that as a `ComfyError` carrying the
    messages ("ComfyUI run failed: ..."). A `ComfyCancelled` is a
    deliberate stop — every driver re-raises it untouched — and
    any other failure is a failure, not an interruption."""
    return (isinstance(exc, ComfyError)
            and not isinstance(exc, ComfyCancelled)
            and "execution_interrupted" in str(exc))


def _draw(generate, guide, pose, seed: int, *, retries: int, backoff: float,
          sleep) -> tuple[Image.Image | None, int, BaseException | None]:
    """One attempt's generation call, with the interruption retry
    (issue #1227). Returns the drawing and the number of
    interrupted calls it survived; when the retry bound is spent
    it returns no drawing, the count, and the last interruption, so
    the caller can score the attempt as failed with the
    interruption named. The same seed is retried — the retry is of
    the call, not of the attempt. Any other error, a cancel above
    all, propagates at once: only an interruption is the service's
    to retry."""
    interruptions = 0
    while True:
        try:
            return generate(guide, pose, seed), interruptions, None
        except Exception as exc:
            if not _interrupted(exc):
                raise
            interruptions += 1
            if interruptions > retries:
                return None, interruptions, exc
            sleep(backoff * 2 ** (interruptions - 1))


def _jsonable(value):
    """A record value made safe for the checkpoint manifest: plain
    JSON types throughout (the loop's records are built from them,
    bar the odd numpy scalar a measure can carry)."""
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _checkpoint_identity(base_seed: int, mrow: dict, size, band: float,
                         names: list[str], features, feedback: bool,
                         entry: str | None = None) -> dict:
    """What makes a checkpoint *this* run's: the seed the attempts
    are derived from, the master skeleton the poses are gated
    against, the shared canvas, the pose set in order, the band the
    verdicts were computed under, and the reader configuration
    (feature definitions, feedback) the records were produced by.
    A composition run (issue #1698) also names its entry point, so
    the two entries' checkpoints are different runs to each other
    even when every other fact matches — a kept key's record states
    the conditioning its attempts ran under, and the entries'
    conditioning differs by construction. A checkpoint that
    differs on any of these belongs to a different run, however
    similar it looks."""
    identity = {"seed": base_seed, "band": band, "canvas": [size[0], size[1]],
                "master": {"crown": mrow["crown"], "shoulder": mrow["shoulder"],
                           "hip": mrow["hip"], "sole": mrow["sole"],
                           "shoulder_src": mrow.get("shoulder_src"),
                           "hip_src": mrow.get("hip_src")},
                "poses": list(names),
                "features": (None if features is None else
                             json.dumps(features, default=str, sort_keys=True)),
                "feedback": bool(feedback)}
    if entry is not None:
        identity["entry"] = entry
    return identity


_IDENTITY_WORDS = {"seed": "the seed", "band": "the proportion band",
                   "canvas": "the canvas", "master": "the master skeleton",
                   "poses": "the pose set", "features": "the feature definitions",
                   "feedback": "the feedback setting",
                   "entry": "the entry point"}


def _load_checkpoint(folder: Path, identity: dict):
    """Read a run folder's checkpoint manifest against this run's
    identity (issue #1227). Returns the resumable poses — name →
    (record, problem lines, kept key) — and the named ignores:
    every entry the run did not carry, with its reason in plain
    words. A manifest that cannot be read, or whose identity
    differs from this run's, is ignored whole; an entry whose
    record is malformed or whose kept key no longer reads back on
    the shared canvas is ignored on its own. Nothing here is
    trusted silently — what was not carried is named, so the
    result can say exactly what the resubmission stood on."""
    ignored: list[dict] = []
    path = folder / CHECKPOINT_NAME
    if not path.is_file():
        return {}, ignored
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        ignored.append({"pose": None, "why": f"the checkpoint manifest in "
                        f"{folder} could not be read ({exc}); it was ignored "
                        f"and every pose was generated"})
        return {}, ignored
    if not isinstance(manifest, dict) or manifest.get("kind") != "keyset-checkpoint":
        ignored.append({"pose": None, "why": f"the checkpoint manifest in "
                        f"{folder} is not a keyset checkpoint; it was ignored "
                        f"and every pose was generated"})
        return {}, ignored
    stored = manifest.get("identity")
    if not isinstance(stored, dict):
        ignored.append({"pose": None, "why": f"the checkpoint manifest in "
                        f"{folder} names no run identity; it was ignored and "
                        f"every pose was generated"})
        return {}, ignored
    differs = []
    for key, words in _IDENTITY_WORDS.items():
        if stored.get(key) != identity.get(key):
            if key in ("seed", "band"):
                differs.append(f"{words} differs (the checkpoint's "
                               f"{stored.get(key)}, this run's {identity.get(key)})")
            else:
                differs.append(f"{words} differs")
    if differs:
        ignored.append({"pose": None, "why": "the checkpoint in " + str(folder)
                        + " belongs to a different run — " + "; ".join(differs)
                        + " — so it was ignored and every pose was generated"})
        return {}, ignored
    canvas = tuple(identity["canvas"])
    resumed: dict[str, tuple[dict, list, Image.Image]] = {}
    for entry in manifest.get("poses") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            ignored.append({"pose": None, "why": "a checkpoint entry names no "
                            "pose; it was ignored"})
            continue
        name = entry["name"]
        record, problems = entry.get("record"), entry.get("problems")
        if (not isinstance(record, dict) or "attempts" not in record
                or "kept_seed" not in record or not isinstance(problems, list)
                or not all(isinstance(p, str) for p in problems)):
            ignored.append({"pose": name, "why": f"the checkpoint entry for "
                            f"pose {name!r} does not carry a whole pose record; "
                            f"it was ignored and the pose was generated"})
            continue
        try:
            with Image.open(folder / str(entry.get("key") or "")) as im:
                image = im.convert("RGBA")
                image.load()
        except (OSError, ValueError) as exc:
            ignored.append({"pose": name, "why": f"the kept key for pose "
                            f"{name!r} could not be read back from the "
                            f"checkpoint ({exc}); it was ignored and the pose "
                            f"was generated"})
            continue
        if image.size != canvas:
            ignored.append({"pose": name, "why": f"the kept key for pose "
                            f"{name!r} reads back at {image.size[0]}×"
                            f"{image.size[1]}, not this run's shared canvas "
                            f"{canvas[0]}×{canvas[1]}; it was ignored and the "
                            f"pose was generated"})
            continue
        resumed[name] = (record, list(problems), image)
    return resumed, ignored


def _store_checkpoint(folder: Path, identity: dict, entries: list[dict]) -> None:
    """Persist the run's kept poses so far (issue #1227): the
    manifest rewritten whole after each pose lands, through a
    temporary file replaced in one move, so a crash leaves either
    the previous whole manifest or the new one — never half of
    either. The kept keys themselves are written by the caller
    before the manifest that indexes them."""
    manifest = {"kind": "keyset-checkpoint", "identity": identity,
                "poses": _jsonable(entries)}
    tmp = folder / (CHECKPOINT_NAME + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    os.replace(tmp, folder / CHECKPOINT_NAME)


_NAME_HOSTILE = set('/\\:*?"<>|')


def _validate_pose_names(names: list[str]) -> None:
    """Pose names become file names (issue #1879): the checkpoint's
    `<name>.png`, the generator's `guide-<name>.png`, the CLI's saved
    key. Validate once, up front, before any generation: a name with
    a path separator or a character Windows refuses in a file name
    crashes the run only after its pose is drawn, and a duplicated
    name silently overwrites the earlier pose's key — the checkpoint
    then resumes the first pose carrying the second's drawing.
    Spaces stay legal (sets in the wild use them); what is refused
    is what breaks a file name on any platform, an empty name, and
    a repeat."""
    seen: set[str] = set()
    for name in names:
        if not name.strip() or name in (".", ".."):
            raise ValueError(f"pose name {name!r} is not a usable file name — "
                             "a pose name must name its key file")
        hostile = sorted({c for c in name if c in _NAME_HOSTILE or ord(c) < 32})
        if hostile:
            raise ValueError(f"pose name {name!r} cannot be a file name — it "
                             f"carries {', '.join(repr(c) for c in hostile)}, which "
                             "file names refuse; rename the pose without them")
        if name in seen:
            raise ValueError(f"pose name {name!r} is used twice — each pose's key "
                             "is saved under its name, so a repeat overwrites the "
                             "earlier pose's key; give every pose its own name")
        seen.add(name)


def _condition_registered(guide, mrow, features):
    """The conditioning step `generate_keyset` enters at: the guide
    render registered onto the master skeleton (keyreg's warp). A
    guide render is a deterministic drawing *of* the pose, so
    warping it onto the skeleton the set must hold is legitimate —
    the warp is how a guide that disagrees with the master is
    brought onto it before a single generation is spent."""
    warped, _report = keyreg.register_keys([guide], master=mrow,
                                           features=features)
    return warped[0]


def _condition_as_drawn(guide, mrow, features):
    """The conditioning step `compose_keyset` enters below: none.
    The pose's picture is a prior pass's drawing, and a drawing is
    never warped — it is fed to the generator as it stands, as its
    own conditioned guide. The master row and the features are the
    loop's to measure against, not to move the drawing with."""
    return guide


def _run_keyset(poses, *, master, generate, attempts, max_spread, seed,
                features, feedback, gen_retries, retry_backoff, sleep,
                checkpoint, condition, composed) -> dict:
    """The one key-set loop both entries run (issues #1104, #1698):
    `condition` is the seam the entries differ at — the step a
    pose's guide passes through before the generator sees it — and
    `composed` names which entry is running, for the records that
    must say so (the checkpoint identity, the first checked line,
    the not-proven list). Everything else is shared, deliberately:
    two loops would drift apart, and the measurement that compares
    the two entries' runs stands on their being the same loop below
    the seam. `generate_keyset`'s docstring states the shared
    contract in full."""
    band = keyreg.PROPORTION_MAX_SPREAD if max_spread is None else float(max_spread)
    if attempts < 1:
        raise ValueError("a key set needs at least one attempt per pose")
    if gen_retries < 0:
        raise ValueError("the generation retry bound cannot be negative")
    _sleep = time.sleep if sleep is None else sleep
    poses = list(poses)
    if not poses:
        raise ValueError("a key set needs at least one pose")
    guides: list[Image.Image] = []
    for pose in poses:
        guide = pose.get("guide")
        if not isinstance(guide, Image.Image):
            raise ValueError(f"pose {pose.get('name')!r} carries no guide picture")
        guides.append(guide.convert("RGBA"))
    if any(g.size != guides[0].size for g in guides):
        raise ValueError("all pose guides of a set must share one canvas — the keys "
                         "are measured against each other on it")
    if isinstance(master, Image.Image) and master.size != guides[0].size:
        raise ValueError("the master key must be drawn on the guides' canvas — its "
                         "landmarks are read in that frame")
    intake = [_guide_intake(str(pose.get("name") or f"pose {i + 1}"), guide)
              for i, (pose, guide) in enumerate(zip(poses, guides))]
    refused = [problem for problem in intake if problem is not None]
    if refused:
        raise ValueError(" ".join(refused))
    mrow = _master_row(master, guides[0].height, features)
    base_seed = random.randint(1, 2 ** 31 - 1) if seed is None else int(seed)
    names = [str(pose.get("name") or f"pose {i + 1}")
             for i, pose in enumerate(poses)]
    _validate_pose_names(names)

    checkpoint_dir = Path(checkpoint) if checkpoint is not None else None
    identity = None
    resumed: dict[str, tuple[dict, list, Image.Image]] = {}
    ignored: list[dict] = []
    resumed_names: list[str] = []
    entries: list[dict] = []
    if checkpoint_dir is not None:
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        identity = _checkpoint_identity(base_seed, mrow, guides[0].size, band,
                                        names, features, feedback,
                                        entry="compose" if composed else None)
        resumed, ignored = _load_checkpoint(checkpoint_dir, identity)

    records: list[dict] = []
    keys: list[Image.Image] = []
    conditioned: list[Image.Image] = []
    problems: list[str] = []
    undrawn: list = []
    for index, (pose, guide) in enumerate(zip(poses, guides)):
        name = names[index]
        guide_c = condition(guide, mrow, features)
        conditioned.append(guide_c)
        if name in resumed:
            # A kept pose from an earlier submission of this run:
            # carried with its verdict, not regenerated. The set
            # gate below still re-measures its key.
            record, pose_problems, key_image = resumed.pop(name)
            records.append(record)
            keys.append(key_image)
            problems.extend(pose_problems)
            resumed_names.append(name)
            entries.append({"name": name, "key": f"{name}.png",
                            "record": record, "problems": pose_problems})
            continue
        pose_problem_at = len(problems)
        guide_row = keyreg.landmarks(guide_c)
        guide_share = (guide_row["height_share"] if guide_row
                       else mrow["height_share"])
        tries: list[dict] = []
        no_drawing: list[str] = []
        best: tuple[tuple, Image.Image, dict] | None = None
        conditioning = {"guide_form": "sprite", "strength": None}
        climbs = 0
        feedback_note: str | None = None
        guide_forms: dict[str, Image.Image] = {"sprite": guide_c}
        for n in range(attempts):
            attempt_seed = base_seed + index * 10000 + n
            if feedback:
                attempt_guide = guide_forms.get(conditioning["guide_form"])
                if attempt_guide is None:
                    attempt_guide = _silhouette_form(guide_c)
                    guide_forms[conditioning["guide_form"]] = attempt_guide
                attempt_pose = dict(pose)
                attempt_pose["attempt_settings"] = (
                    {} if conditioning["strength"] is None
                    else {"strength": conditioning["strength"]})
                attempt_pose["attempt_guide_form"] = conditioning["guide_form"]
            else:
                attempt_guide, attempt_pose = guide_c, pose
            drawing, interruptions, interrupt_exc = _draw(
                generate, attempt_guide, attempt_pose, attempt_seed,
                retries=gen_retries, backoff=retry_backoff, sleep=_sleep)
            if drawing is None:
                # The service interrupted this attempt past its
                # retry bound: scored as failed, with the
                # interruption named — it is not a drawing that
                # missed, and it changes no conditioning (an
                # interruption says nothing about adherence).
                words = (f"the generation service interrupted this attempt "
                         f"{interruptions} "
                         f"{'time' if interruptions == 1 else 'times'} "
                         f"(execution_interrupted) and the retry bound of "
                         f"{gen_retries} was spent, so no drawing came back "
                         f"to measure (the service's answer: {interrupt_exc})")
                tries.append({"seed": attempt_seed, "guide_ok": False,
                              "iou": None, "guide_message": words,
                              "landmarks": None, "deviation": 1.0,
                              "problems": [words], "unmeasured": [],
                              "second_figure": None,
                              "conditioning": dict(conditioning),
                              "feedback": feedback_note,
                              "interruptions": interruptions})
                no_drawing.append(words)
                continue
            if not isinstance(drawing, Image.Image):
                raise ValueError(f"the generator returned no picture for pose {name!r}")
            drawing = drawing.convert("RGBA")
            if drawing.size != guide_c.size:
                # Off the guide's canvas, the drawing is not read
                # back at all (issue #1703): the loop used to resize
                # it to the canvas here, under a comment claiming
                # the drawing's shape was not changed to fit
                # anything — a resize to a canvas of a different
                # aspect IS a shape change, and the loop's founding
                # rule is that a drawing is never warped, squeezed
                # or stretched to fit anything. The gates were then
                # measured on the distorted picture that was never
                # generated, and the distorted picture was what the
                # loop kept. An off-canvas drawing is named and not
                # measured, the same standing a kept key that reads
                # back off the shared canvas has at a checkpoint:
                # not trusted, and never resized into trust.
                words = (f"the drawing came back at {drawing.size[0]}"
                         f"×{drawing.size[1]}, off the guide's "
                         f"{guide_c.size[0]}×{guide_c.size[1]} canvas; it was "
                         f"not resized to fit — a resize would warp the "
                         f"drawing — so this attempt is not measured and "
                         f"cannot be kept")
                tries.append({"seed": attempt_seed, "guide_ok": False,
                              "iou": None, "guide_message": words,
                              "landmarks": None, "deviation": 1.0,
                              "problems": [words], "unmeasured": [],
                              "second_figure": None,
                              "conditioning": dict(conditioning),
                              "feedback": feedback_note,
                              "interruptions": interruptions})
                no_drawing.append(words)
                continue
            check = guidecheck.check_guide(guide_c, drawing)
            row = keyreg.landmarks(drawing, features)
            worst, dev_problems, unmeasured = _deviations(row, mrow, band)
            second = _second_figure(drawing)
            if second is not None:
                # A second figure is not a proportion miss: the rows
                # above read across two bodies, so neither the
                # deviations nor the unmeasured lines are this
                # attempt's name — the second figure is.
                dev_problems, unmeasured = [second["message"]], []
            tries.append({"seed": attempt_seed, "guide_ok": bool(check["ok"]),
                          "iou": check.get("iou"), "guide_message": check["message"],
                          "landmarks": row, "deviation": round(worst, 4),
                          "problems": dev_problems, "unmeasured": unmeasured,
                          "second_figure": second,
                          "conditioning": dict(conditioning),
                          "feedback": feedback_note,
                          "interruptions": interruptions})
            score = _score(check, worst, dev_problems, unmeasured, second)
            if best is None or score > best[0]:
                best = (score, drawing, tries[-1])
            if not dev_problems and not unmeasured and check["ok"]:
                break
            if feedback and n < attempts - 1 and (second is not None
                                                  or not check["ok"]):
                climbs += 1
                form, strength = FEEDBACK_LADDER[min(climbs, len(FEEDBACK_LADDER) - 1)]
                nxt = {"guide_form": form, "strength": strength}
                why = ("the drawing carries a second figure"
                       if second is not None else
                       f"the drawing kept no guide (silhouette overlap "
                       f"{(check.get('iou') or 0.0):.0%} against the "
                       f"{guidecheck.MIN_IOU:.0%} the guide checker asks for)")
                changes = []
                if nxt["strength"] != conditioning["strength"]:
                    changes.append(f"the conditioning strength rises to "
                                   f"{nxt['strength']:g}")
                if nxt["guide_form"] != conditioning["guide_form"]:
                    changes.append("the guide is redrawn in its silhouette form")
                if changes:
                    feedback_note = (f"attempt {n + 1}: {why}, so "
                                     + " and ".join(changes))
                else:
                    # Already the last rung. The next try changes only its
                    # seed; a note that stops at "so" records a change that
                    # did not happen (issue #1307).
                    feedback_note = (
                        f"attempt {n + 1}: {why}. The ladder is already at "
                        f"its top state ({nxt['guide_form']}, strength "
                        f"{nxt['strength']:g}), so only the seed changes")
                conditioning = nxt
        if best is None:
            # Every attempt of this pose produced no drawing that
            # could be kept — the service interrupted them all
            # (issue #1227), or every drawing came back off the
            # canvas (issue #1703): there is nothing to record or
            # gate for this pose. The run refuses at the end, after
            # the other poses have had their chance and the kept
            # ones are safe.
            undrawn.append((name, no_drawing))
            continue
        kept = best[2]
        pose_ok = not kept["problems"] and not kept["unmeasured"] and kept["guide_ok"]
        collapse = _guide_collapse(tries, guide_share, band)
        if collapse:
            problems.append(f"pose {name!r}: " + collapse["message"])
        if kept["unmeasured"]:
            problems.append(f"pose {name!r} could not be measured against the "
                            f"master's skeleton in {len(tries)} "
                            f"{'try' if len(tries) == 1 else 'tries'}: "
                            + "; ".join(kept["unmeasured"] + kept["problems"]))
        elif not pose_ok:
            why = kept["problems"] or [f"the drawing does not keep its guide: "
                                       f"{kept['guide_message']}"]
            problems.append(f"pose {name!r} could not be drawn on the master's "
                            f"skeleton in {len(tries)} "
                            f"{'try' if len(tries) == 1 else 'tries'}: "
                            + "; ".join(why))
        record = {"name": name, "ok": pose_ok, "attempts": tries,
                  "kept_seed": kept["seed"], "landmarks": kept["landmarks"],
                  "unmeasured": kept["unmeasured"],
                  "guide_collapse": collapse}
        records.append(record)
        keys.append(best[1])
        if checkpoint_dir is not None:
            # Persist the kept pose the moment it lands (issue
            # #1227): key first, then the manifest that indexes it,
            # so a later death — the service's or the run's own
            # refusal below — leaves a checkpoint a resubmission
            # can honestly resume from.
            best[1].save(checkpoint_dir / f"{name}.png")
            entries.append({"name": name, "key": f"{name}.png",
                            "record": record,
                            "problems": problems[pose_problem_at:]})
            _store_checkpoint(checkpoint_dir, identity, entries)

    if undrawn:
        named = ", ".join(repr(n) for n, _causes in undrawn)
        detail = "; ".join(
            f"pose {n!r}: " + "; ".join(dict.fromkeys(causes))
            for n, causes in undrawn)
        raise ValueError(
            f"no attempt produced a drawing that could be kept for "
            f"{'pose' if len(undrawn) == 1 else 'poses'} {named}: {detail} "
            f"— so no drawing exists to keep and no set can be reported"
            + (f"; the poses already kept are checkpointed in "
               f"{checkpoint_dir}, and a resubmission of the same run "
               f"resumes from them" if checkpoint_dir is not None else
               "; a resubmission starts the set over"))

    set_check = keyreg.check_proportions(keys, master=mrow, max_spread=band,
                                         features=features)
    problems.extend(set_check["problems"])
    ok = not problems
    n = len(poses)
    if ok:
        message = (f"The {n} pose key(s) were generated against one skeleton and hold "
                   f"it: every drawing kept its conditioned guide and sat within the "
                   f"{band * 100:.1f}-point band of the master's landmarks, and the "
                   f"finished set passes the proportion gate — its figure share "
                   f"spreads {set_check['measurements']['spreads']['height_share'] * 100:.1f} "
                   f"points as generated, with every post-registration residual inside "
                   f"the band.")
    else:
        message = ("The key set does not hold one skeleton: " + "; ".join(problems) + ".")
    checkpoint_info = None
    extra_checked: list[str] = []
    if checkpoint_dir is not None:
        checkpoint_info = {"folder": str(checkpoint_dir),
                           "resumed": resumed_names, "ignored": ignored}
        extra_checked = ["kept poses already checkpointed in the run's folder "
                         "were carried with their verdicts, not regenerated — "
                         "a checkpoint is carried only when its manifest names "
                         "this run (master skeleton, seed, canvas, pose set, "
                         "band, reader configuration) and the kept key still "
                         "reads back on the shared canvas; anything else is "
                         "named in the result's checkpoint record and ignored"]
    first_checked = (
        "each pose's prior drawing fed to generation as its own conditioned "
        "guide — no registration, no warp: a drawing is never warped, and "
        "the prior pass's drawing already stands where the sampler must "
        "see it" if composed else
        "each pose's guide registered onto the master skeleton")
    return {"ok": ok, "fail": not ok,
            "checked": [first_checked,
                        "every drawing fitted back onto its conditioned guide "
                        "(silhouette, bounding box, centroid)",
                        "each pose's guide adherence read across its tries — a "
                        "pose whose drawings never kept the guide, never "
                        "overlapped it beyond half the asked-for agreement, and "
                        "never took its size in the frame is named as a guide "
                        "the generator is not following",
                        "every drawing read for a second figure — two "
                        "head-scale masses in the silhouette's crown band name "
                        "the attempt as a two-figure drawing, never as a "
                        "proportion deviation",
                        "each attempt's conditioning recorded, and the "
                        "adherence read that changed the next attempt's "
                        "conditioning named on the attempt that carries it",
                        "every drawing's landmarks (crown, shoulder, hip, sole) "
                        "against the master's, measured inside the loop — a line "
                        "compared only where both keys read it the same measured "
                        "way; a line either key read as a fallback estimate, or "
                        "by a different route, or on a different silhouette "
                        "basis, is reported unmeasured, never as a deviation",
                        "the finished set through the proportion gate: the spread "
                        "as generated and the post-registration residuals"]
                       + extra_checked,
            "message": message, "problems": problems,
            "keys": keys, "guides": conditioned, "poses": records,
            "master": mrow, "band": band,
            "landmarks": set_check["measurements"]["keys"],
            "set_check": set_check,
            "checkpoint": checkpoint_info,
            "notProven": not_proven(
                KEYSET_COMPOSE_NOT_PROVEN if composed else KEYSET_NOT_PROVEN)}


def generate_keyset(poses, *, master, generate, attempts: int = DEFAULT_ATTEMPTS,
                    max_spread: float | None = None, seed: int | None = None,
                    features=None, feedback: bool = True,
                    gen_retries: int = DEFAULT_GEN_RETRIES,
                    retry_backoff: float = DEFAULT_RETRY_BACKOFF, sleep=None,
                    checkpoint=None) -> dict:
    """Generate one character's pose keys as a set that holds the
    master skeleton, or say plainly — with the numbers — where it
    could not.

    `poses` is a list of {name, guide} dicts (a pose may also carry
    `prompt` words for the generator); every guide is a picture on
    one shared canvas. Each guide faces an intake read before
    anything is conditioned or generated (issue #1237): a guide
    whose silhouette spans the frame's full height or carries a
    horizontal band mass is not a figure-only extraction, and the
    set is refused with the guide named — the loop validates what
    it is handed, not only what it makes. `master` is the master
    key picture or a landmark dict in the guides' frame coordinates. `generate` is
    the generation boundary: a callable taking the *conditioned*
    guide picture, the pose dict and a seed, and returning the
    drawing — `guide_redraw_generator` below builds one on the
    guide-redraw workflow; tests and practice runs supply their own.
    `features` is the figure's feature definitions (see
    `keyreg.feature`) — the remedy the loop's own unmeasured text
    prescribes, accepted as a first-class input and passed through
    every read the loop makes: a picture master's landmarks, each
    guide's registration, each drawing's landmarks, and the
    finished set's proportion gate, so master and drawings are read
    by the one reader configuration and a feature-anchored line is
    measured on both sides of the gate. A landmark-dict master is
    taken as given, as before.

    `feedback` (issue #1195): a try's adherence reads change the
    next try's conditioning instead of only its seed. A drawing that
    kept no guide — or that carries a second figure, named by
    `_second_figure` and never reported as a proportion miss — is
    retried one rung up `FEEDBACK_LADDER` — the conditioning
    strength first, the guide's silhouette form last, one change
    per step. The conditioning travels on a per-attempt copy
    of the pose dict (`attempt_settings`, `attempt_guide_form`);
    `guide_redraw_generator` passes it through to the workflow, and
    each attempt record carries the conditioning it ran under and
    the read that set it. A try that kept its guide but missed
    proportions changes nothing but the seed — conditioning is not
    that failure. With `feedback=False` the loop is the loop as it
    was: same guide picture, same settings, a new seed per try.

    `gen_retries` and `retry_backoff` (issue #1227): a generation
    call the service interrupts (`execution_interrupted`, surfaced
    as the comfy client's run-failure error) is retried on the same
    seed up to `gen_retries` times, with a doubling backoff from
    `retry_backoff` seconds, before the attempt is scored as
    failed; `sleep` is the backoff's clock (real time by default; a
    test passes its own so the suite never waits). An attempt whose
    retries are spent is scored with the interruption named; a pose
    no attempt could draw ends the run with a refusal naming it,
    after every other pose has had its chance — a set record
    cannot be published for a pose with no drawing in it. A drawing
    that comes back off the guide's canvas stands in the same
    place (issue #1703): it is scored as a failed attempt with the
    sizes named, never resized onto the canvas — a resize to a
    canvas of a different aspect is a warp, and this loop never
    warps a drawing — so no gate ever measures a distorted picture
    and no distorted picture is ever kept.

    Pose names are validated before anything is generated (issue
    #1879): they become file names, so a name carrying a path
    separator or a character file names refuse, an empty name, and
    a repeated name are all refused up front, with the name and the
    reason — never after a pose is drawn, and never silently, the
    way a duplicate used to overwrite the earlier pose's key.

    `checkpoint` (issue #1227): a folder the run persists its kept
    poses into as they land, and resumes from on a later call —
    the kept keys as `<name>.png`, the records in a manifest
    (`keyset-checkpoint.json`). The checkpoint is validated against
    the run's identity before anything is carried (see
    `_checkpoint_identity` / `_load_checkpoint`); what was carried
    and what was ignored, with the reasons, is published in the
    result's `checkpoint` field. The resumed poses' records enter
    the result exactly as a fresh run's would, and the finished
    set's gate re-measures every key, carried or not.

    Returns the Verify-shaped record {ok, fail, checked, message}
    plus the kept keys and conditioned guides (in pose order), the
    per-pose records, the master row, the band, the finished set's
    landmark table and its proportion-gate verdict, and a
    `notProven` list."""
    return _run_keyset(poses, master=master, generate=generate,
                       attempts=attempts, max_spread=max_spread, seed=seed,
                       features=features, feedback=feedback,
                       gen_retries=gen_retries, retry_backoff=retry_backoff,
                       sleep=sleep, checkpoint=checkpoint,
                       condition=_condition_registered, composed=False)


def compose_keyset(poses, *, master, generate, attempts: int = DEFAULT_ATTEMPTS,
                    max_spread: float | None = None, seed: int | None = None,
                    features=None, feedback: bool = True,
                    gen_retries: int = DEFAULT_GEN_RETRIES,
                    retry_backoff: float = DEFAULT_RETRY_BACKOFF, sleep=None,
                    checkpoint=None) -> dict:
    """Compose a second pass over a prior pass's drawings, as one
    set against the same master skeleton — the two-pass composition
    entry point (issue #1698).

    `poses` is a list of {name, guide} dicts as for
    `generate_keyset`, but each `guide` is a *drawing* — normally a
    kept key of an earlier `generate_keyset` run over the same
    poses — not a guide render. The entry stands below the
    conditioning step: the drawing is fed to `generate` exactly as
    it stands, as its own conditioned guide. No registration, no
    warp — the loop's founding rule is that a drawing is never
    warped, squeezed or stretched to fit anything, and a prior
    pass's drawing already stands on the master skeleton it was
    gated against; registering it onto that skeleton again (what
    `generate_keyset` does to a guide render, legitimately)
    displaces the figure before the sampler sees it, which is how
    the #1308 Phase 2 two-pass measurement spent the adherence its
    first pass had bought (0 of 24 pass-2 attempts guide-true
    against the original guides, paired means against the original
    guide falling from 0.978 to 0.022 on the pose that had nearly
    landed).

    Everything else is the one loop `generate_keyset` runs — the
    intake read, the attempt budget, the feedback ladder (its
    silhouette rung redraws the *drawing's* silhouette form), the
    interruption retries, the checkpoint discipline — with two
    differences of record. The guide check inside the loop reads
    each new drawing against the prior drawing it was fed, so a
    record's guide agreement is agreement with the prior pass, the
    structure the composition kept; a verdict against the poses'
    *original* guides is the caller's read, taken outside the loop
    with the same guide checker, exactly as the Phase 2 driver took
    it. And a checkpoint written by this entry names the entry in
    its identity, so the two entries never resume each other's
    runs: a composition resubmission resumes from a composition
    checkpoint, a generation from a generation.

    Returns the same Verify-shaped record as `generate_keyset`;
    its first `checked` line states the unwarped entry, and its
    `guides` are the prior drawings themselves."""
    return _run_keyset(poses, master=master, generate=generate,
                       attempts=attempts, max_spread=max_spread, seed=seed,
                       features=features, feedback=feedback,
                       gen_retries=gen_retries, retry_backoff=retry_backoff,
                       sleep=sleep, checkpoint=checkpoint,
                       condition=_condition_as_drawn, composed=True)


def guide_redraw_generator(game, *, folder, type_id: str, step: str,
                           subject: str | None = None, fields: dict | None = None,
                           store=None, client=None, prompt: str | None = None,
                           negative: str | None = None, adjust: str = "",
                           settings: dict | None = None,
                           workflow: str = "guide-redraw",
                           exclude_streams=None, cancelled=None):
    """The production generator for `generate_keyset`: a callable that
    redraws one conditioned guide through the saved guide-redraw
    workflow — the same `runner.run` call the studio's guide-redraw
    action makes (kind `frames`, workflow `guide-redraw`, the guide
    as the run's picture), with the attempt's seed in the run
    settings. The pose's own `prompt` words win over the factory's;
    composing a subject's words stays the caller's work, exactly as
    it is for the action. The loop's per-attempt conditioning
    (issue #1195) passes through: the pose copy's `attempt_settings`
    merge into the run settings over the factory's (the attempt's
    seed still wins), and a guide in a form other than the sprite —
    `attempt_guide_form` — is saved and sent under its own file
    name, so a silhouette-form attempt runs over the silhouette,
    not the first attempt's cached sprite. The guide file is
    rewritten on every call: the folder outlives the run (the
    caller reuses it verbatim), and a file an earlier run left
    behind — an old master, a corrected guide under the same name
    and form — must never be what the workflow draws over while
    the loop measures this run's guide (issue #1303). Each run's
    drawing is read back as a picture; the run's plan is not the
    loop's business. `workflow` names the guide-redraw workflow the
    draws run on — the shipped `guide-redraw` by default; the
    img2img sibling (issue #1308) is named by a caller measuring a
    different conditioning structure, with its denoise arriving
    through the factory or attempt `settings` like any other."""
    from depthdriver.drivers import run as runner

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def generate(guide: Image.Image, pose: dict, seed: int) -> Image.Image:
        name = str(pose.get("name") or "pose")
        form = str(pose.get("attempt_guide_form") or "sprite")
        guide_path = folder / (f"guide-{name}.png" if form == "sprite"
                               else f"guide-{name}-{form}.png")
        guide.convert("RGBA").save(guide_path)
        before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        run_settings = dict(settings or {})
        run_settings.update(pose.get("attempt_settings") or {})
        run_settings["seed"] = seed
        plan = runner.run(game, "frames", workflow=workflow, client=client,
                          dest=folder, type_id=type_id, step=step, subject=subject,
                          fields=fields or {}, images=[guide_path],
                          prompt=pose.get("prompt", prompt), negative=negative,
                          adjust=adjust, settings=run_settings, store=store,
                          exclude_streams=exclude_streams, cancelled=cancelled)
        made = plan.dest
        if made is None or not Path(made).is_file():
            new = sorted(p for p in folder.iterdir()
                         if p.is_file() and p.name not in before)
            if not new:
                raise ValueError("the guide-redraw workflow finished without "
                                 "saving a picture")
            made = new[-1]
        with Image.open(made) as im:
            return im.convert("RGBA").copy()

    return generate
