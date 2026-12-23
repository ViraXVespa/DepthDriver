"""The rig seat: a judge for rigged output, in the judging line (DD #2709).

This seat judges the finished artefact: a skinned .blend, measured directly
(its weights per vertex and region, its surface's travel on the
evaluated mesh under the animate stage's authored walk rows, the
bones' own travel as the demand read), settled claim by claim in the
judging line's verdict form — corroborated, refuted, or indeterminate,
the measurements riding in every determination. No build-time proof
verdict is read or computed anywhere in this path: the pure helpers
here state their own lines over raw reads, and
rig_judge_measure.py's arithmetic is this seat's own.

Scope, on the seat's face — the claim classes are the rig set's
vocabulary (tools/rigset names them the seat's), in three groups:

  the weight-defect family
    frozen                  every vertex carries no influence, and
                            the surface's travel is exactly still —
                            DD #1005's frozen walk, as a judged claim
    unweighted_region       one named region's vertices carry no
                            influence, the defect that region's alone
    under_weighted_region   one named region's influence stands
                            diminished, the rest standing
    wrong_region_weights    each leg's assignment carried
                            predominantly by the opposite leg's bones
  the motion-follow family
    motion_shortfall        coverage standing, while the surface's
                            travel falls short of what the pose
                            demands (the bones' own travel) and of
                            the standing travel floor
  the rig fit's own states
    proportion              the head band's width share against the
                            rig's named base, beyond the margin —
                            the band read in the base's frame (the
                            top 22% of the base's height, anchored
                            at the artefact's top): what hangs below
                            a body is the grounding claim's ground,
                            not a proportion
    grounding               the body standing displaced against its
                            named base's floor — hanging over a lower
                            floor (float), or lowered whole (sunk)

The locomotion classes are not carried: foot drift, stance-foot
slide (skating), and ground penetration name travelling locomotion,
and DD's material is short authored cycles posed in place, shipped
as rendered facings — those classes have no referent in it. Grounding
here is the fit state at rest, not penetration under travel.

A claim whose expectation does not stand reads indeterminate, never
a flag: proportion, grounding, and the base-relative leg of
wrong_region_weights read against the rig's named base where one
stands (a corpus enrolment, a subject's declared reference), and are
indeterminate on a lone rig without one. A region with no vertices
carries no determination. Where frozen is corroborated, the region
claims stand aside — every region's unweighted read is the frozen
rig's substance, carried by the frozen claim alone.

Every verdict states its scope in its headline. This module is pure:
no Blender imports, so the unit tests pin the lines outside Blender
and the bar over the rig corpus (DD #2708) re-judges from standing
measurements under swept lines without re-measuring.
"""
from __future__ import annotations

# The skeleton the rig stage fits, as the pose specs name it: the
# walk bones plus the jaw (the corpus tooling's BONES, one vocabulary).
BONES = ("thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R",
         "upper_arm.L", "upper_arm.R", "jaw")

# A region is the set of vertices whose nearest bone segment is one of
# the region's bones, distances measured on the rest artefact.
REGION_BONES = {
    "head": ("jaw",),
    "arm_l": ("upper_arm.L",),
    "arm_r": ("upper_arm.R",),
    "leg_l": ("thigh.L", "shin.L", "foot.L"),
    "leg_r": ("thigh.R", "shin.R", "foot.R"),
}
REGIONS = tuple(REGION_BONES)
OPPOSITE_LEG = {"leg_l": REGION_BONES["leg_r"], "leg_r": REGION_BONES["leg_l"]}

CLAIMS = ("frozen", "unweighted_region", "under_weighted_region",
          "wrong_region_weights", "motion_shortfall", "proportion", "grounding")

CORROBORATED = "corroborated"
REFUTED = "refuted"
INDETERMINATE = "indeterminate"
STOOD_ASIDE = "stood_aside"

# A vertex group weight at or below this is not a weight — the
# standing definition (rig_math.WEIGHT_EPS; dust must not read as
# coverage). Stated here so the seat's reads name their own line.
WEIGHT_EPS = 1e-4

# The seat's judged lines at their standing values. The bar over
# DD #2708's corpus is earned at these values; the bar's isolation
# sweeps vary each over a grid and reads the counted sets again.
LINES = {
    # A region reads unweighted when at least this share of its
    # vertices carry no influence...
    "unweighted_region_share": 0.95,
    # ...and no other region reads more than this share unweighted.
    "other_region_unweighted_share": 0.02,
    # A region reads under-weighted at or below this mean total
    # weight, while every other region stands at or above the floor.
    "underweighted_region_max": 0.35,
    "other_region_mean_floor": 0.85,
    # A leg reads crossed when at least this share of its assignment
    # sits on the opposite leg's bones, and — where a base stands —
    # beyond the base's own crossed share by at least this margin.
    "crossed_predominance": 0.5,
    "crossed_base_margin": 0.2,
    # The surface falls short when its furthest travel is under this
    # share of the figure's height, or under this share of the
    # bones' own furthest travel under the same rows.
    "motion_travel_floor": 0.05,
    "motion_demand_ratio": 0.5,
    # A proportion reads when the head band's width share stands at
    # or beyond this multiple of the base's.
    "proportion_margin": 1.1,
    # A float reads when the lowest point stands at least this share
    # of height below the base's while the top stands within the
    # tolerance; a sunk body when lowest point and top both stand at
    # least the sunk drop below the base's.
    "grounding_float_drop": 0.05,
    "grounding_sunk_drop": 0.03,
    "grounding_top_tolerance": 0.03,
}

SCOPE = ("the weight-defect family (frozen, unweighted_region, "
         "under_weighted_region, wrong_region_weights), the "
         "motion-follow family (motion_shortfall), and the rig fit's "
         "own states (proportion, grounding); the locomotion classes "
         "are not carried — no referent in in-place authored cycles")


def _determination(claim, outcome, measurements, reason, region=None, form=None):
    out = {"claim": claim, "outcome": outcome,
           "measurements": measurements, "reason": reason}
    if region is not None:
        out["region"] = region
    if form is not None:
        out["form"] = form
    return out


def _region_reads(measure):
    """Per-region reads over the regions that carry vertices."""
    reads = {}
    for region, read in (measure.get("regions") or {}).items():
        verts = int(read.get("verts", 0))
        if verts <= 0:
            continue
        unweighted = int(read.get("unweighted", 0))
        bone_weight = read.get("bone_weight") or {}
        reads[region] = {
            "verts": verts,
            "unweighted": unweighted,
            "unweighted_share": unweighted / verts,
            "mean_total": float(read.get("mean_total", 0.0)),
            "bone_weight": bone_weight,
            "total_weight": sum(float(w) for w in bone_weight.values()),
        }
    return reads


def _crossed_share(read, region):
    total = read["total_weight"]
    if total <= 0:
        return 0.0
    crossed = sum(float(w) for bone, w in read["bone_weight"].items()
                  if bone in OPPOSITE_LEG[region])
    return crossed / total


def judge_rig(measure: dict, base: dict | None = None,
              lines: dict | None = None) -> dict:
    """Settle the seat's claims over one rig's measurement record.

    `measure` is rig_judge_measure.py's record (the rig corpus's
    enrolment reads carry the same shape). `base` is the named base
    rig's record of the same shape, where one stands. `lines`
    overrides LINES per key — the bar's isolation form; a verdict
    counts only at the standing LINES.
    """
    ln = {**LINES, **(lines or {})}
    verts = int(measure.get("verts", 0))
    unweighted = int(measure.get("unweighted_verts", 0))
    height = float(measure.get("height", 0.0)) or 1.0
    travel = float(measure.get("travel_max", 0.0))
    bone_travel = float(measure.get("bone_travel_max", 0.0))
    regions = _region_reads(measure)
    determinations: list[dict] = []

    # --- frozen ------------------------------------------------------
    frozen = False
    if verts > 0 and unweighted == verts and travel <= 1e-6:
        frozen = True
        determinations.append(_determination(
            "frozen", CORROBORATED,
            {"verts": verts, "unweighted_verts": unweighted, "travel_max": travel},
            "every vertex carries no influence and the surface's "
            "travel is exactly still — DD #1005's shape"))
    elif verts > 0 and unweighted == verts:
        determinations.append(_determination(
            "frozen", INDETERMINATE,
            {"verts": verts, "unweighted_verts": unweighted, "travel_max": travel},
            "every vertex carries no influence, yet the surface "
            "travels — the two reads contradict, and the claim does "
            "not settle on them"))
    else:
        determinations.append(_determination(
            "frozen", REFUTED,
            {"verts": verts, "unweighted_verts": unweighted},
            "vertices carry influence; the rig is not frozen"))

    # --- the region claims -------------------------------------------
    for claim in ("unweighted_region", "under_weighted_region"):
        for region in REGIONS:
            read = regions.get(region)
            if read is None:
                continue
            if frozen:
                determinations.append(_determination(
                    claim, STOOD_ASIDE,
                    {"region_verts": read["verts"]},
                    "the frozen claim carries this ground — the "
                    "region's read is the frozen rig's substance",
                    region=region))
                continue
            if claim == "unweighted_region":
                share = read["unweighted_share"]
                others = [r["unweighted_share"] for name, r in regions.items()
                          if name != region]
                if share >= ln["unweighted_region_share"] \
                        and all(s <= ln["other_region_unweighted_share"] for s in others):
                    determinations.append(_determination(
                        claim, CORROBORATED,
                        {"unweighted_share": round(share, 4),
                         "other_shares": [round(s, 4) for s in others]},
                        f"region {region} reads {share:.0%} unweighted "
                        f"and no other region reads over "
                        f"{ln['other_region_unweighted_share']:.0%}",
                        region=region))
                elif share < ln["unweighted_region_share"]:
                    determinations.append(_determination(
                        claim, REFUTED,
                        {"unweighted_share": round(share, 4)},
                        f"region {region} reads {share:.0%} unweighted — "
                        f"not an unweighted region", region=region))
                else:
                    determinations.append(_determination(
                        claim, INDETERMINATE,
                        {"unweighted_share": round(share, 4),
                         "other_shares": [round(s, 4) for s in others]},
                        f"region {region} reads unweighted, and so "
                        f"does another region — the defect is not the "
                        f"named region's alone", region=region))
            else:
                mean = read["mean_total"]
                share = read["unweighted_share"]
                others = [r["mean_total"] for name, r in regions.items()
                          if name != region]
                if share >= ln["unweighted_region_share"]:
                    determinations.append(_determination(
                        claim, REFUTED,
                        {"mean_total": round(mean, 4),
                         "unweighted_share": round(share, 4)},
                        f"region {region} carries no influence at "
                        f"all — that is the unweighted claim's ground, "
                        f"not a diminished one", region=region))
                elif mean <= ln["underweighted_region_max"] \
                        and all(m >= ln["other_region_mean_floor"] for m in others):
                    determinations.append(_determination(
                        claim, CORROBORATED,
                        {"mean_total": round(mean, 4),
                         "other_mean_totals": [round(m, 4) for m in others]},
                        f"region {region} stands at mean total "
                        f"weight {mean:.3f} while every other region "
                        f"stands at or above "
                        f"{ln['other_region_mean_floor']}", region=region))
                elif mean > ln["underweighted_region_max"]:
                    determinations.append(_determination(
                        claim, REFUTED,
                        {"mean_total": round(mean, 4)},
                        f"region {region} stands at mean total "
                        f"weight {mean:.3f} — not diminished",
                        region=region))
                else:
                    determinations.append(_determination(
                        claim, INDETERMINATE,
                        {"mean_total": round(mean, 4),
                         "other_mean_totals": [round(m, 4) for m in others]},
                        f"region {region} stands diminished, and "
                        f"another region also stands below the floor "
                        f"— the lowering is not one region's alone",
                        region=region))

    # --- wrong_region_weights -----------------------------------------
    leg_reads = {}
    for region in ("leg_l", "leg_r"):
        read = regions.get(region)
        leg_reads[region] = _crossed_share(read, region) if read else None
    base_leg = {}
    if base is not None:
        base_regions = _region_reads(base)
        for region in ("leg_l", "leg_r"):
            bread = base_regions.get(region)
            base_leg[region] = _crossed_share(bread, region) if bread else None
    crossed_measurements = {
        "crossed_share": {r: (round(s, 4) if s is not None else None)
                          for r, s in leg_reads.items()},
        "base_crossed_share": {r: (round(s, 4) if s is not None else None)
                               for r, s in base_leg.items()} if base is not None else None,
    }
    if any(s is None for s in leg_reads.values()):
        determinations.append(_determination(
            "wrong_region_weights", INDETERMINATE, crossed_measurements,
            "a leg region carries no assignment to read"))
    else:
        predominant = all(s >= ln["crossed_predominance"] for s in leg_reads.values())
        if base is None:
            beyond_base = True
        elif any(s is None for s in base_leg.values()):
            beyond_base = None
        else:
            beyond_base = all(
                leg_reads[r] >= base_leg[r] + ln["crossed_base_margin"]
                for r in leg_reads)
        if predominant and beyond_base:
            determinations.append(_determination(
                "wrong_region_weights", CORROBORATED, crossed_measurements,
                "each leg's assignment is carried predominantly by "
                "the opposite leg's bones"
                + (", beyond its base's own crossed share by the "
                   "margin" if base is not None else "")))
        elif beyond_base is None:
            determinations.append(_determination(
                "wrong_region_weights", INDETERMINATE, crossed_measurements,
                "the base's leg assignment does not stand to read "
                "the margin against"))
        else:
            determinations.append(_determination(
                "wrong_region_weights", REFUTED, crossed_measurements,
                "the legs' assignments are not predominantly crossed"
                + (" beyond the base's own share" if base is not None else "")))

    # --- motion_shortfall ----------------------------------------------
    motion_measurements = {
        "travel_max": travel, "height": round(height, 4),
        "travel_of_height": round(travel / height, 4),
        "bone_travel_max": bone_travel,
        "travel_of_demand": round(travel / bone_travel, 4) if bone_travel > 0 else None,
        "unweighted_verts": unweighted,
    }
    if unweighted > 0:
        determinations.append(_determination(
            "motion_shortfall", INDETERMINATE, motion_measurements,
            "coverage does not stand — the surface's stillness "
            "ground stands in the weight family, and the follow "
            "claim does not settle over broken coverage"))
    elif bone_travel <= 0:
        determinations.append(_determination(
            "motion_shortfall", INDETERMINATE, motion_measurements,
            "the bones themselves travel nothing under the rows — "
            "no demand stands to fall short of"))
    elif travel < ln["motion_travel_floor"] * height \
            or travel < ln["motion_demand_ratio"] * bone_travel:
        determinations.append(_determination(
            "motion_shortfall", CORROBORATED, motion_measurements,
            f"the surface's furthest travel reads {travel:.4f} — "
            f"{travel / height:.1%} of the figure's height, "
            f"{travel / bone_travel:.0%} of the demand the bones "
            f"themselves travel — it moves, and falls short"))
    else:
        determinations.append(_determination(
            "motion_shortfall", REFUTED, motion_measurements,
            "the surface's travel stands against the pose's demand"))

    # --- proportion ------------------------------------------------------
    # The artefact's band stands in its record as measured in its
    # base's frame (the bridge frames it; band_frame_height names
    # the frame). The base's own band is its own-frame read of the
    # same window, so the two shares are the same quantity.
    band = measure.get("head_band_width_share")
    if base is None:
        determinations.append(_determination(
            "proportion", INDETERMINATE,
            {"head_band_width_share": band},
            "no base stands — a proportion reads only against the "
            "body the set names as its base"))
    elif band is None or base.get("head_band_width_share") is None:
        determinations.append(_determination(
            "proportion", INDETERMINATE,
            {"head_band_width_share": band},
            "the head band does not stand in the measurement record"))
    else:
        band = float(band)
        base_band = float(base["head_band_width_share"])
        ratio = band / base_band if base_band > 0 else 0.0
        outcome = CORROBORATED if band >= ln["proportion_margin"] * base_band \
            else REFUTED
        determinations.append(_determination(
            "proportion", outcome,
            {"head_band_width_share": band, "base_share": base_band,
             "band_frame_height": measure.get("band_frame_height"),
             "ratio": round(ratio, 4)},
            f"the head band's width share, read in its base's frame, "
            f"stands {band:.4f} against its base's {base_band:.4f} "
            f"({ratio:.2f}×)"
            + (" — beyond the margin" if outcome == CORROBORATED
               else " — inside the margin")))

    # --- grounding --------------------------------------------------------
    min_z = float(measure.get("min_z", 0.0))
    max_z = float(measure.get("max_z", 0.0))
    if base is None:
        determinations.append(_determination(
            "grounding", INDETERMINATE, {"min_z": min_z, "max_z": max_z},
            "no base stands — a grounding reads only against the "
            "floor of the body the set names as its base"))
    else:
        base_min = float(base.get("min_z", 0.0))
        base_max = float(base.get("max_z", 0.0))
        float_read = min_z <= base_min - ln["grounding_float_drop"] * height \
            and abs(max_z - base_max) <= ln["grounding_top_tolerance"] * height
        sunk_read = min_z <= base_min - ln["grounding_sunk_drop"] * height \
            and max_z <= base_max - ln["grounding_sunk_drop"] * height
        ground_measurements = {
            "min_z": min_z, "base_min_z": base_min, "max_z": max_z,
            "base_max_z": base_max,
            "drop": round(base_min - min_z, 4), "height": round(height, 4),
        }
        if float_read:
            determinations.append(_determination(
                "grounding", CORROBORATED, ground_measurements,
                "the artefact's lowest point hangs below its base's "
                "floor while its top stands where its base's stands "
                "— the body floats over something else's floor",
                form="float"))
        elif sunk_read:
            determinations.append(_determination(
                "grounding", CORROBORATED, ground_measurements,
                "the artefact's lowest point and its top both stand "
                "below its base's — the whole body lowered against "
                "the rig it was fit with", form="sunk"))
        else:
            determinations.append(_determination(
                "grounding", REFUTED, ground_measurements,
                "the body stands on its base's floor"))

    flagged = [{"claim": d["claim"], **({"region": d["region"]} if "region" in d else {}),
                **({"form": d["form"]} if "form" in d else {})}
               for d in determinations if d["outcome"] == CORROBORATED]
    unsettled = [d["claim"] for d in determinations if d["outcome"] == INDETERMINATE]
    clean = not flagged
    if clean:
        headline = ("PASS on the rig seat's scope — no defect claim "
                    "corroborated over " + SCOPE)
        if unsettled:
            headline += ("; stood indeterminate (no expectation "
                         "stands): " + ", ".join(sorted(set(unsettled))))
    else:
        names = ", ".join(
            f["claim"] + (f" ({f['region']})" if "region" in f else "")
            + (f" ({f['form']})" if "form" in f else "") for f in flagged)
        headline = (f"FLAG on the rig seat's scope — {names} "
                    f"corroborated over " + SCOPE)
    return {
        "headline": headline,
        "scope": SCOPE,
        "clean": clean,
        "flagged": flagged,
        "claims": determinations,
        "lines": ln,
    }


__all__ = ["BONES", "REGION_BONES", "REGIONS", "OPPOSITE_LEG", "CLAIMS",
           "CORROBORATED", "REFUTED", "INDETERMINATE", "STOOD_ASIDE",
           "WEIGHT_EPS", "LINES", "SCOPE", "judge_rig"]
