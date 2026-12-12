"""Ground-truth calibration of the landmark reader (issue #1229).

Every proportion verdict DepthDriver issues leans on keyreg's
landmark reader, and until this module the reader itself had never
been measured against ground truth: #1105 fixed its absolute error
on column silhouettes against one family's production instrument,
and #1134 made cross-route comparisons refuse instead of minting
phantom deviations — but no set of figures with placed landmarks
scored the reader's routes. The post-fix record showed why one was
needed: the same master read a leg share of 16.0% in one pass and
12.4% in another, and the hip was three quantities (857 by
profile-pinch, ≈563 by fallback, 938 by the waist-cloth feature)
because the leg segment's bounds were a function of which route
fired.

This module is the calibration layer under all three:

* **Fixtures** — four figures spanning the families the reader
  actually reads (limb-visible, robed, sprite, and the bare column
  that gives a silhouette route nothing), each drawn to a known
  plan: the crown, shoulder, hip and sole rows are placed by the
  drawing code, so the correct read of every row is known by
  construction. The placed hip is the leg-top as keyreg's
  definition states it — where the legs split from the trunk, or,
  under the robe and the bare column, where the leg anatomy begins
  in the figure's plan (the column is drawn over a stated plan:
  legs beginning at 60% of the height, hidden by the cloth).
* **The run** — `calibrate()` reads every fixture through
  `keyreg.route_reads` (each route's own reading, before any
  reconciliation) and through `keyreg.landmarks` itself, and
  scores every route against the placed rows: the error in px and
  in share points of the figure's height, the leg share each
  route's hip implies, and the spread of leg shares one figure
  reads across routes — the "same master, two leg shares" number,
  published instead of discovered.
* **The published table** — `PUBLISHED` is the run's per-route
  summary, kept as data. A test re-runs the calibration and
  requires the table to match exactly, so the published errors can
  never silently drift from the reader's behaviour: a route whose
  read changes must re-publish its calibration in the open.

What the calibration says (the run below, pinned):

* A **feature** route reads the placed row exactly wherever it
  fires (worst error 1 px, a sash's bottom edge) — a declared band
  edge is a measurement of the plan.
* The **drop** reads the leg-top within 7 px on the tall
  limb-visible figure (early, by roughly its smoothing window)
  and 1 px on the sprite.
* The **pinch** reads late by roughly its smoothing radius
  (+4 px tall) — and on the sprite the same +3 px is 4.7 share
  points, the largest error of any measured route there: at small
  heights a few px are several points.
* The profile **shoulder** reads where the width profile finishes
  rising to torso width — a plateau read, not a neck read: +23 px
  on the blocky figure, +49 px on the flaring robe, which has no
  plateau until deep in its flare.
* The **fallback** hip is a share, not a reading: against plans
  that put the leg-top at 60–62% of the height it lands 19–29 px
  early, +4.7 to +7.2 leg-share points — more than the proportion
  gate's 3-point band. That is the calibration's headline: a
  fallback hip inside a gated comparison would mint exactly the
  phantom deviations the provenance rule (issue #1134) refuses to
  compute, and the refusal now has its numbers.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from . import keyreg

BG = (24, 18, 32)
SKIN = (200, 160, 120)
HAIR = (60, 40, 25)
COAT = (90, 40, 110)
DARK = (50, 50, 60)
BELT = (200, 60, 40)


def limb_visible():
    """A standing figure whose legs show: skin head set straight on
    a coat torso, arms at its sides, two legs split by a gap. The
    plan: crown 260, shoulder (the skin band's bottom) 330, hip
    (the row the legs split at) 510, sole 660 — a 401 px figure
    whose legs are 37.7% of it."""
    im = Image.new("RGB", (720, 720), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([330, 260, 390, 274], fill=HAIR)
    d.rectangle([332, 260, 388, 330], fill=SKIN)
    d.rectangle([285, 331, 435, 509], fill=COAT)
    d.rectangle([267, 345, 283, 470], fill=COAT)
    d.rectangle([437, 345, 453, 470], fill=COAT)
    d.rectangle([267, 471, 283, 486], fill=SKIN)
    d.rectangle([437, 471, 453, 486], fill=SKIN)
    d.rectangle([285, 500, 435, 509], fill=BELT)
    d.rectangle([300, 510, 340, 660], fill=DARK)
    d.rectangle([380, 510, 420, 660], fill=DARK)
    feats = [keyreg.feature("skin", [SKIN]),
             keyreg.feature("legs", [DARK], landmark="hip", edge="top",
                            zone=(0.35, 0.95), zone_cols="figure")]
    return im, {"crown": 260, "shoulder": 330, "hip": 510, "sole": 660}, feats


def robed():
    """A robe over the same plan: a trapezoid flaring to the
    ground, a sash above the waist, and a genuine waist pinch whose
    top row is the placed hip (510) — the leg-top under the cloth
    sits at the waist the pinch marks. Crown 260, shoulder 330,
    sole 660."""
    im = Image.new("RGB", (720, 720), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([330, 260, 390, 274], fill=HAIR)
    d.rectangle([332, 260, 388, 330], fill=SKIN)
    d.polygon([(275, 331), (445, 331), (470, 660), (250, 660)], fill=COAT)
    d.rectangle([285, 502, 435, 509], fill=BELT)
    d.rectangle([250, 510, 318, 518], fill=BG)
    d.rectangle([402, 510, 470, 518], fill=BG)
    feats = [keyreg.feature("skin", [SKIN]),
             keyreg.feature("sash", [BELT], landmark="hip", edge="bottom",
                            zone=(0.35, 0.95), zone_cols="figure")]
    return im, {"crown": 260, "shoulder": 330, "hip": 510, "sole": 660}, feats


def sprite():
    """A chunky sprite at 96 px: block head, block torso, two block
    legs. The plan: crown 16, shoulder (the skin block's bottom)
    27, hip (the legs' top) 48, sole 79 — a 64 px figure whose
    legs are half of it."""
    im = Image.new("RGB", (96, 96), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([38, 16, 59, 19], fill=HAIR)
    d.rectangle([39, 16, 58, 27], fill=SKIN)
    d.rectangle([33, 28, 62, 47], fill=COAT)
    d.rectangle([33, 44, 62, 47], fill=BELT)
    d.rectangle([34, 48, 44, 79], fill=DARK)
    d.rectangle([51, 48, 61, 79], fill=DARK)
    feats = [keyreg.feature("skin", [SKIN]),
             keyreg.feature("legs", [DARK], landmark="hip", edge="top",
                            zone=(0.35, 0.95), zone_cols="figure")]
    return im, {"crown": 16, "shoulder": 27, "hip": 48, "sole": 79}, feats


def bare_column():
    """A uniform column on the same frame as the limb-visible
    figure, drawn over a stated plan — legs beginning at row 500
    (60% of the height) under cloth that shows nothing: no split,
    no pinch, no band. No silhouette route can read its hip; the
    calibration publishes what the fallback does with it. Crown
    260, shoulder 330, sole 660."""
    im = Image.new("RGB", (720, 720), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([330, 260, 390, 330], fill=SKIN)
    d.rectangle([285, 331, 435, 660], fill=COAT)
    return im, {"crown": 260, "shoulder": 330, "hip": 500, "sole": 660}, []


FIXTURES = {
    "limb-visible": limb_visible,
    "robed": robed,
    "sprite": sprite,
    "bare column": bare_column,
}


def _pts(err_px: int, height: int) -> float:
    """An error in share points of the figure's height."""
    return round(100.0 * err_px / height, 2)


def calibrate() -> dict:
    """The calibration run: every fixture read by every route, each
    route scored against the placed rows. Deterministic — the
    fixtures are drawn, not generated — so a run today and a run
    next year differ only if the reader changed."""
    fixtures: dict = {}
    route_summary: dict = {"shoulder": {}, "hip": {}}
    for name, build in FIXTURES.items():
        im, placed, feats = build()
        height = placed["sole"] - placed["crown"] + 1
        reads = keyreg.route_reads(im, feats)
        errors: dict = {"shoulder": {}, "hip": {}}
        for line in ("shoulder", "hip"):
            for route, read in reads[line].items():
                if read is None:
                    errors[line][route] = None
                    continue
                err = read - placed[line]
                errors[line][route] = {"px": err, "pts": _pts(err, height)}
                slot = route_summary[line].setdefault(
                    route, {"fixtures": 0, "worst_pts": 0.0})
                slot["fixtures"] += 1
                slot["worst_pts"] = max(slot["worst_pts"], abs(errors[line][route]["pts"]))
        leg_by_route = {route: round((placed["sole"] + 1 - read) / height, 4)
                        for route, read in reads["hip"].items() if read is not None}
        legs = list(leg_by_route.values())
        measured = [share for route, share in leg_by_route.items()
                    if route != "fallback"]
        fixtures[name] = {
            "height_px": height,
            "placed": dict(placed),
            "placed_leg_share": round((placed["sole"] + 1 - placed["hip"]) / height, 4),
            "reads": {line: dict(reads[line]) for line in ("shoulder", "hip")},
            "errors": errors,
            "leg_share_by_route": leg_by_route,
            "leg_spread_pts": round(100.0 * (max(legs) - min(legs)), 2) if legs else 0.0,
            "leg_spread_measured_pts": (round(100.0 * (max(measured) - min(measured)), 2)
                                        if measured else 0.0),
        }
    return {"fixtures": fixtures, "routes": route_summary}


# The published calibration: calibrate()'s per-route summary and
# per-fixture leg spreads, as data (issue #1229). The test suite
# re-runs the calibration and requires this table to match it
# exactly — a route whose read changes re-publishes its numbers
# here, in the open, or the suite fails.
PUBLISHED = {
    "routes": {
        "shoulder": {
            "feature:skin": {"fixtures": 3, "worst_pts": 0.0},
            "profile": {"fixtures": 4, "worst_pts": 12.22},
            "fallback": {"fixtures": 4, "worst_pts": 4.69},
        },
        "hip": {
            "feature:legs": {"fixtures": 2, "worst_pts": 0.0},
            "feature:sash": {"fixtures": 1, "worst_pts": 0.25},
            "profile": {"fixtures": 2, "worst_pts": 1.75},
            "profile-pinch": {"fixtures": 3, "worst_pts": 4.69},
            "fallback": {"fixtures": 4, "worst_pts": 7.23},
        },
    },
    "leg_spreads": {
        "limb-visible": {"all": 8.23, "measured": 2.74},
        "robed": {"all": 8.23, "measured": 1.25},
        "sprite": {"all": 4.69, "measured": 4.69},
        "bare column": {"all": 0.0, "measured": 0.0},
    },
}
