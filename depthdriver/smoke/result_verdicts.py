"""Verdicts on a handler's result — the smoke judges that read a
report rather than a picture or a file.

Split out of verdicts.py along the family's own seam (the file-cap
ratchet, issue #913): these six judges take the result dict an action
handler returned and say whether it answers. Every judge returns the
same shape as the picture judges': {verdict, measurements, problems,
notProven}. verdicts.py re-exports them, so the runner and the judge
registry keep the one address they already use.
"""
from __future__ import annotations

from pathlib import Path

from depthdriver.core.notproven import not_proven


def _out(verdict: str, measurements: dict, problems: list[str], declared) -> dict:
    return {"verdict": verdict, "measurements": measurements, "problems": problems,
            "notProven": not_proven(declared)}


CHECK_NOT_PROVEN = [
    "Whether the subject actually looks right — the check measures the silhouette's ratios against the gates the case declared, and nothing else.",
]
MESH_CHECK_NOT_PROVEN = [
    "Whether the model looks like the subject it belongs to — the check proves the file is one clean piece of the right height and, when the subject lists measures, inside them, and nothing else.",
]
REPORT_NOT_PROVEN = [
    "Whether a rigger is actually installed and ready on this machine, and whether a rig the build produced is any good — the report says what it measured itself, and a blocked report is the action working as designed; the case proves the action runs and reports, not what it reports.",
]
TUNE_NOT_PROVEN = [
    "Whether the loop can fix a picture that fails — the case tunes a picture drawn to pass, so a healthy loop passes it on the first review; the fixing is the benchmarks' tune task's measure, not this case's.",
]
REVIEWED_NOT_PROVEN = [
    "Whether the model's answers are right — the case proves the check job runs through the studio and the model answers the checklist for a real picture; the answers' correctness is the review workflow case's and a person's business, not this case's.",
]
DESCRIBE_NOT_PROVEN = [
    "Whether the description is accurate — the case proves the describe job runs and stores what the model said about the picture; no machine check grades the words against the picture.",
]


def judge_check(result: dict, *, image: Path, data: dict) -> dict:
    """A check action's verdict (proportion): the judge measures the
    picture the case fed itself — with the proportion measure code,
    against the gates the case declares in its data — and holds the
    handler's report to its own reading. The reported ratios must be
    the picture's ratios, and the picture must pass the case's gates
    on the judge's reading, not only on the handler's say-so: the old
    judge recorded whatever the handler reported and passed
    unconditionally, so a check that measured a different picture, or
    none, certified itself (issue #1073). The handler's own ok stays a
    gate in _action_verdict; this is the second, independent one."""
    from depthdriver.drivers import proportion

    try:
        mine = proportion.measure_image(image, proportion.gates_for(data))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the picture the case fed cannot be measured "
                                 f"by the judge ({exc})"], CHECK_NOT_PROVEN)
    measurements = {k: mine[k] for k in ("head_ratio", "thigh_ratio", "calf_ratio", "aspect_ratio")
                    if isinstance(mine.get(k), (int, float))}
    problems = []
    for key, value in measurements.items():
        reported = result.get(key)
        if not isinstance(reported, (int, float)):
            problems.append(f"the check reports no {key} — the picture measures {value}")
        elif abs(float(reported) - float(value)) > 0.002:
            problems.append(f"the check reports {key} {reported} but the picture "
                            f"measures {value}")
    if not mine.get("ok"):
        problems.append(f"the picture fails the case's own gates on the judge's "
                        f"reading: {mine.get('reason') or 'no reason recorded'}")
    return _out("fail" if problems else "pass", measurements, problems, CHECK_NOT_PROVEN)


def judge_mesh_check(result: dict) -> dict:
    """The mesh check action's verdict: the handler's own ok is the
    first gate (a model that is not one clean piece, or is out of its
    measures, reports not-ok and _action_verdict fails it before this
    is called) — but a pass here must still read the numbers the check
    recorded (issue #1072: the old judge passed every completed
    report, so a checker that approved everything — an ok carrying no
    numbers at all, or numbers that contradict the check they rode in
    on — passed its own case). The numbers must be there, and they
    must agree with the ok:

    - verts, share and pieces are all recorded as numbers — a report
      carrying none of them has not answered the check's question.
    - The piece count is at least one and the largest piece's share
      sits in (0, 1]: a count of zero is a file with no triangles,
      which the analysis itself refuses as no body at all, and a
      share outside that range is not a share.
    - One piece holds every vertex the triangles use, so a report of
      one piece whose share falls short of the whole contradicts
      itself.

    How far above the floor a multi-piece model's largest share must
    sit is the checker's own bar (its minimum share), not this
    judge's; the verdict records the numbers, the way it always has."""
    measurements = {k: result[k] for k in ("verts", "share", "pieces")
                    if isinstance(result.get(k), (int, float))}
    problems = []
    for key in ("verts", "share", "pieces"):
        if key not in measurements:
            problems.append(f"the check reports no {key} — a passed check "
                            "records the numbers it read")
    if not problems:
        verts, share, pieces = (measurements[k] for k in ("verts", "share", "pieces"))
        if verts < 1:
            problems.append(f"the check reports {verts} vertices — no body "
                            "stands on none")
        if pieces < 1:
            problems.append(f"the check reports {pieces} pieces — a file with "
                            "no triangles is no body at all")
        if not 0 < share <= 1:
            problems.append(f"the check reports a largest-piece share of "
                            f"{share} — a share sits above none and at most "
                            "the whole")
        elif pieces == 1 and share != 1:
            problems.append(f"the check reports one piece holding a {share} "
                            "share of the vertices — one piece holds them all")
    return _out("fail" if problems else "pass", measurements, problems,
                MESH_CHECK_NOT_PROVEN)


def judge_report(result: dict) -> dict:
    """The rig action's verdict: the action reports — the external-rigger
    probe, and the built-in build when a body was there to rig — and a
    completed report passes, a blocked rigger included: both legs are
    findings delivered the same way, never errors. But a report must
    ANSWER, and answer consistently (issue #1073 — the old judge passed
    every completed report unconditionally, a bare stub included):

    - The probe's status must agree with its own rigger facts, by the
      probe's own rule — ready exactly when a rigger can run (Make-It-
      Animatable with its bones file, or SkinTokens) — and the facts
      must be there to agree with: a report with no status has not
      answered the probe's question at all.
    - The build leg must name a state the action can be in. A claimed
      build (status "pass") must carry the measurements a build cannot
      lack — the weights method, a vertex coverage with nothing left
      unweighted (the rig bridge refuses a build whose weights do not
      cover, so a pass with uncovered vertices contradicts it), and
      the motion proof — and the blend it registered. "No body" and
      "no subject" are honest states and pass as what they are.

    The verdict records what each leg said, the way it always has."""
    measurements = {"status": str(result.get("status") or "")}
    for k in ("mia", "skin", "bones"):
        if isinstance(result.get(k), bool):
            measurements[k] = result[k]
    problems = []
    status = measurements["status"]
    if status not in ("ready", "blocked"):
        problems.append(f"the report does not answer whether an external rigger can "
                        f"run — its status reads {status!r}, not the probe's 'ready' "
                        "or 'blocked'")
    else:
        facts = {k: result.get(k) for k in ("mia", "skin", "bones")}
        if not all(isinstance(v, bool) for v in facts.values()):
            problems.append("the report names a probe status but not the rigger facts "
                            "it rests on (mia, skin, bones)")
        else:
            can_run = (facts["mia"] and facts["bones"]) or facts["skin"]
            if (status == "ready") != can_run:
                problems.append(f"the probe calls this machine {status!r} but its own "
                                f"facts say otherwise (mia {facts['mia']}, skin "
                                f"{facts['skin']}, bones {facts['bones']})")
    build = result.get("build")
    if not isinstance(build, dict) or not build.get("status"):
        problems.append("the report does not answer the build question — it carries "
                        "no build state (a built rig, or the honest 'no body' / "
                        "'no subject')")
    else:
        measurements["build"] = str(build["status"])
        if build.get("weights"):
            measurements["weights"] = str(build["weights"])
        coverage = build.get("coverage") or {}
        if isinstance(coverage.get("unweighted"), int):
            measurements["unweighted"] = coverage["unweighted"]
        motion = build.get("motion") or {}
        if isinstance(motion.get("max"), (int, float)):
            measurements["motion_max"] = motion["max"]
        if build["status"] == "pass":
            if not build.get("weights"):
                problems.append("the report claims a build but names no weights method")
            verts = coverage.get("verts")
            unweighted = coverage.get("unweighted")
            if not isinstance(verts, int) or verts <= 0:
                problems.append("the report claims a build but its coverage counts "
                                "no vertices")
            elif not isinstance(unweighted, int):
                problems.append("the report claims a build but its coverage does not "
                                "say how many vertices were left unweighted")
            elif unweighted != 0:
                problems.append(f"the report claims a build but {unweighted} of {verts} "
                                "vertices were left unweighted — the rig bridge refuses "
                                "a build whose weights do not cover")
            if not isinstance(motion.get("max"), (int, float)):
                problems.append("the report claims a build but carries no motion proof")
            if not build.get("blend"):
                problems.append("the report claims a build but registered no blend")
        elif build["status"] not in ("no body", "no subject"):
            problems.append(f"the build leg names a state the rig action never "
                            f"reports: {build['status']!r}")
    return _out("fail" if problems else "pass", measurements, problems, REPORT_NOT_PROVEN)


def judge_tune(result: dict) -> dict:
    """The tune action's verdict: the handler's ok is the first gate —
    it is true only when the loop's own reading ended in a pass — and
    this judge holds the report to that ending (issue #1072: the old
    judge passed every completed report, so a loop whose own status
    read limit or hold passed its case on the strength of the ok
    alone). The status the loop ended in must be the pass the ok
    claims, and the turns it took must be on record; a report naming
    any other ending, or none, contradicts the gate it rode in on.
    The verdict records how the loop ended and how many edits it
    took, the way it always has."""
    measurements = {"status": str(result.get("status") or ""),
                    "turns": int(result.get("turns") or 0)}
    problems = []
    if not measurements["status"]:
        problems.append("the report does not say how the loop ended — "
                        "no status stands against its ok")
    elif measurements["status"] != "pass":
        problems.append(f"the loop ended {measurements['status']!r}, not in "
                        "the pass its ok claims — a tune that did not pass "
                        "does not pass its case")
    if not isinstance(result.get("turns"), int):
        problems.append("the report does not record how many turns the "
                        "loop took")
    return _out("fail" if problems else "pass", measurements, problems,
                TUNE_NOT_PROVEN)


def judge_reviewed(result: dict) -> dict:
    """The picture check action's verdict: the handler's ok is the
    first gate — it is true only when the checklist review itself
    passed — and this judge holds the report to that verdict (issue
    #1072: the old judge passed every completed report, so a review
    whose own verdict read fail, or whose failed list still named
    checks, passed its case on the strength of the ok alone). The
    review's own verdict must be the pass the ok claims, with no
    failed check standing against it — the review driver itself
    reads pass only when nothing failed. The verdict records that
    the review ran and was answered, the way it always has."""
    measurements = {"verdict": str(result.get("verdict") or ""),
                    "failed": len(result.get("failed") or [])}
    problems = []
    if not measurements["verdict"]:
        problems.append("the report carries no verdict — the review did "
                        "not answer")
    elif measurements["verdict"] != "pass":
        problems.append(f"the review's own verdict reads "
                        f"{measurements['verdict']!r}, not the pass its "
                        "ok claims")
    elif measurements["failed"]:
        n = measurements["failed"]
        problems.append(f"the review claims a pass with {n} failed "
                        f"{'check' if n == 1 else 'checks'} standing against "
                        "it — a pass the review's own record contradicts")
    return _out("fail" if problems else "pass", measurements, problems,
                REVIEWED_NOT_PROVEN)


def judge_describe(result: dict) -> dict:
    """The reference action's verdict: a description came back from the
    model and was stored on the subject's record. The handler raises
    when no description can be read, so an ok result always carries
    one; an empty one here would mean the record was written wrong."""
    description = str(result.get("description") or "").strip()
    if not description:
        return _out("fail", {}, ["the run stored no description"], DESCRIBE_NOT_PROVEN)
    measurements = {"description_chars": len(description),
                    "body_notes": len(result.get("base") or []),
                    "traits": len(result.get("traits") or [])}
    return _out("pass", measurements, [], DESCRIBE_NOT_PROVEN)


CUTOUT_NOT_PROVEN = [
    "Whether the picture looks right, reads at game size, or matches the subject it was meant to be.",
    "Whether the cut follows each part's true boundary inside the silhouette — the read accounts for the source silhouette's coverage and each declared part's presence, not the borders between parts inside it.",
    "Whether the completed areas are drawn right — the read proves a part's layer is present and non-trivial, not that the completion's invention looks like the part; that reading is the VL review's.",
]
OVERLAY_NOT_PROVEN = [
    "Whether the picture looks right, reads at game size, or matches the subject it was meant to be.",
    "Whether the seat suits the character the item will be worn on — the read holds the facings to the seat the case declares for the default body, not to any wearer's proportions.",
    "Whether the four facings' shared object is the one the setup asked for — the read proves the facings agree with each other and sit at the declared seat; the object's identity is the VL review's reading.",
]

# The cutout driver's own line for a part the finder all but missed
# (build_rig in drivers/cutout.py): under this many visible pixels the
# layer is mostly the edit model's invention. The judge holds a part
# to the same line the driver names in its own report.
CUTOUT_MIN_PART_PX = 64
# A correct rig covers the source whole by construction — every source
# pixel is claimed by a part or rests — so the coverage line sits a
# hair under whole, absorbing the alpha threshold's edge pixels; a
# named part's absence costs far more than the hair.
CUTOUT_MIN_SOURCE_COVERAGE = 0.99

_FACINGS = ("down", "left", "up", "right")


def judge_cutout(result: dict, kept: list, *, root: Path, declared: list,
                 color: bool = True) -> dict:
    """The cutout action's verdict (issue #2954): the stack judged as a
    picture, and the rig the handler recorded held to the parts the
    case declared. The old verdict was judge_picture on the stack
    alone — it named no part, measured no part, and never compared
    the stack against the source, so a rig missing a part whole
    passed whenever the stack was a sane picture; the VL review
    answered No on the back arm on every run it reviewed while the
    machine verdict stood pass. The reads, each standing silent where
    its material is absent (a result carrying no parts record — the
    practice backend's — keeps the picture verdict alone):

    - every declared part stands in the rig's record by name; a part
      the record lacks fails the run outright;
    - a part's recorded visible area, and its layer's own silhouette
      read off the kept file, clear the driver's all-but-missed line;
    - the stack's silhouette covers the source picture the rig cut —
      the keyed original the driver saved beside the parts data — at
      the coverage line; what the stack adds outside the source is
      measured and recorded, not failed (the rig setup's extension
      allowance is the setup's, not this case's)."""
    from PIL import Image

    from depthdriver.imaging.guidecheck import silhouette
    from depthdriver.smoke import verdicts

    if not kept:
        return _out("fail", {}, ["the action saved no pictures"], CUTOUT_NOT_PROVEN)
    judged = verdicts.judge_picture(kept[0], color=color, declared=CUTOUT_NOT_PROVEN)
    problems = judged["problems"]
    measurements = judged["measurements"]
    by_name = {}
    for entry in result.get("parts") or []:
        if isinstance(entry, dict) and entry.get("name"):
            by_name[str(entry["name"])] = entry
    kept_by_name = {Path(p).name: Path(p) for p in kept}
    part_reads: dict = {}
    for name in declared:
        entry = by_name.get(name)
        if entry is None:
            problems.append(f"the rig recorded no layer for the declared part {name!r}")
            continue
        read: dict = {}
        visible = entry.get("visible_px")
        if isinstance(visible, int):
            read["visible_px"] = visible
            if visible < CUTOUT_MIN_PART_PX:
                problems.append(
                    f"the {name} layer is a sliver — {visible} visible pixels in "
                    f"the source, under the {CUTOUT_MIN_PART_PX} the driver itself "
                    "calls all but missed")
        layer = kept_by_name.get(str(entry.get("file") or ""))
        if layer is not None and layer.is_file():
            try:
                with Image.open(layer) as im:
                    mask, _basis = silhouette(im.convert("RGBA"))
                layer_px = int(mask.sum())
                read["layer_px"] = layer_px
                if layer_px < CUTOUT_MIN_PART_PX:
                    problems.append(
                        f"the {name} layer holds {layer_px} pixels of silhouette, "
                        f"under the {CUTOUT_MIN_PART_PX} a real layer clears — the "
                        "part is effectively missing")
            except (OSError, ValueError):
                pass
        part_reads[name] = read
    if part_reads:
        measurements["parts"] = part_reads
    data = result.get("data")
    source = (root / data).parent / "source.png" if data else None
    if source is not None and source.is_file() and Path(kept[0]).is_file():
        try:
            with Image.open(source) as im:
                source_mask, _b = silhouette(im.convert("RGBA"))
            with Image.open(kept[0]) as im:
                stack_mask, _b = silhouette(im.convert("RGBA"))
            if source_mask.shape == stack_mask.shape:
                source_px = int(source_mask.sum())
                if source_px:
                    coverage = int((source_mask & stack_mask).sum()) / source_px
                    measurements["stack_source_coverage"] = round(coverage, 4)
                    measurements["stack_extension_px"] = int(
                        (stack_mask & ~source_mask).sum())
                    if coverage < CUTOUT_MIN_SOURCE_COVERAGE:
                        problems.append(
                            f"the stack covers {coverage:.1%} of the source picture "
                            f"it cut, under the {CUTOUT_MIN_SOURCE_COVERAGE:.0%} the "
                            "rig owes — part of the character the source showed is "
                            "missing from the layers")
        except (OSError, ValueError):
            pass
    judged["verdict"] = "fail" if problems else "pass"
    return judged


def judge_overlay(first, kept: list, *, placements: list, expect: dict,
                  color: bool = True) -> dict:
    """The overlay action's verdict (issue #2955): the first facing
    judged as a picture, the seat read folded as it always has been
    (the placement settlement in arbitrate stands on it), and — where
    the run recorded placements, the plain path — every facing held
    to the seat the case declared for it, and the four facings to
    each other. The old verdict read the first facing alone and took
    its seat expectation from the placement record the action itself
    wrote, so it agreed with the run by construction and read nothing
    of the other three facings; the VL review failed runs on
    placement grounds under machine passes throughout. The declared
    read: each facing's silhouette box centre and bottom against the
    seat expects.py declares for the case, at the guide checker's
    centroid line. The same-object read: each facing against the
    first through the guide checker at its own lines, standing only
    where every placement records the same seat — where the seats
    differ by the run's own record, the read stands silent rather
    than speaking wrong. A run that recorded no placements (the
    restacked sheets, the practice backend) keeps the picture verdict
    and the seat read alone."""
    import math

    from PIL import Image

    from depthdriver.imaging import guidecheck
    from depthdriver.imaging.guidecheck import _bbox, silhouette
    from depthdriver.smoke import verdicts

    judged = verdicts.judge_picture(first, color=color, declared=OVERLAY_NOT_PROVEN)
    problems = judged["problems"]
    measurements = judged["measurements"]
    if placements:
        measurements.update(verdicts.seat_read(first, placements[0]))
    seats = (expect or {}).get("seats") or {}
    if (placements and seats and len(kept) >= len(_FACINGS)
            and len(placements) >= len(_FACINGS)):
        for index, facing in enumerate(_FACINGS):
            declared = seats.get(facing)
            if not declared:
                continue
            try:
                with Image.open(kept[index]) as im:
                    mask, _basis = silhouette(im.convert("RGBA"))
            except (OSError, ValueError):
                continue
            height, width = mask.shape
            diag = math.hypot(width, height) or 1.0
            box = _bbox(mask)
            if box is None:
                problems.append(
                    f"the {facing} facing's picture holds no subject to seat")
                continue
            centre_shift = abs((box[0] + box[2]) / 2
                               - declared["centre_x"] * width) / diag
            bottom_gap = abs(box[3] - declared["bottom"] * height) / diag
            measurements[f"{facing}_centre_shift"] = round(centre_shift, 4)
            measurements[f"{facing}_bottom_gap"] = round(bottom_gap, 4)
            if centre_shift > guidecheck.MAX_CENTROID_SHIFT:
                problems.append(
                    f"the {facing} facing sits off the seat the case declares: "
                    f"its box centre is {centre_shift:.1%} of the diagonal from "
                    f"the declared centre (the line is "
                    f"{guidecheck.MAX_CENTROID_SHIFT:.0%})")
            if bottom_gap > guidecheck.MAX_CENTROID_SHIFT:
                problems.append(
                    f"the {facing} facing floats off the seat the case declares: "
                    f"its box bottom is {bottom_gap:.1%} of the diagonal from "
                    f"the declared foot (the line is "
                    f"{guidecheck.MAX_CENTROID_SHIFT:.0%})")
        seats_seen = {(p.get("x"), p.get("y"), p.get("scale"), str(p.get("layer")))
                      for p in placements[:len(_FACINGS)] if isinstance(p, dict)}
        if len(seats_seen) == 1:
            try:
                with Image.open(kept[0]) as im:
                    first_im = im.convert("RGBA").copy()
                for index, facing in enumerate(_FACINGS[1:], start=1):
                    with Image.open(kept[index]) as im:
                        check = guidecheck.check_guide(
                            first_im, im.convert("RGBA"))
                    measurements[f"{facing}_iou"] = check.get("iou")
                    measurements[f"{facing}_box_iou"] = check.get("box_iou")
                    measurements[f"{facing}_centroid_shift"] = check.get(
                        "centroid_shift")
                    if not check.get("ok"):
                        problems.append(
                            f"the {facing} facing does not read as the same "
                            f"object seated the same way as the down facing: "
                            f"{check.get('message')}")
            except (OSError, ValueError):
                pass
    judged["verdict"] = "fail" if problems else "pass"
    return judged


CONTENTS_NOT_PROVEN = [
    "Whether the picture looks right, reads at game size, or matches the subject it was meant to be.",
    "Whether the picture is drawn in the reference's flat, bold manner — the contents read counts the shapes, pairs their colours and measures their fill, not the manner they are drawn in; that reading is the VL review's.",
    "Whether a shape stands where the card puts it — the contents read finds each shape anywhere in the picture, so a correct set of shapes in another arrangement passes it.",
]
VARIANT_CONTENTS_NOT_PROVEN = [
    "Whether the repaint kept the card's edges, shading and fine detail — the card read checks the colour at each shape's centre, not the drawing's quality.",
    "Whether the model repaints a real subject this faithfully — the smoke proves it on the test card, whose layout is fixed and known.",
]


def contents_problems(measured: dict) -> list[str]:
    """The contents read's failures, in plain words (issue #2958): the
    count against the declared count, the colour-and-shape pairs
    against the declared pairs, and each declared shape's fill. The
    same three readings arbitration records at review time
    (arbitrate._contents_count_verdict and its siblings), now spoken
    as verdict problems. A reading the measure did not make — a
    picture that did not decode, which the picture checks already
    fail — adds nothing."""
    problems: list[str] = []
    count = measured.get("contents_count")
    declared = measured.get("contents_declared")
    if count is not None and declared is not None and count != declared:
        problems.append(f"the picture carries {count} contents, not the "
                        f"{declared} the case declares")
    pairs = measured.get("contents_pairs")
    if pairs is not None:
        missing = measured.get("contents_missing") or ""
        extra = measured.get("contents_extra") or ""
        if missing or extra:
            parts = []
            if missing:
                parts.append(f"missing {missing}")
            if extra:
                parts.append(f"undeclared {extra}")
            problems.append("the picture's contents depart from the declared "
                            f"ones — {'; '.join(parts)} (found: {pairs or 'none'})")
    unfilled = measured.get("contents_unfilled") or ""
    if unfilled:
        problems.append(f"a declared shape is not filled: {unfilled}")
    return problems


def judge_declared_contents(path: Path, *, expect: dict | None = None,
                            expect_size: tuple[int, int] | None = None,
                            color: bool = True, card: bool = False) -> dict:
    """The declared-contents verdict (issue #2958): the picture checks,
    and the contents read deciding. The four cases that declare their
    contents — the SD reference stills (workflow:sdxl, workflow:sd15,
    workflow:sdxl-turbo: the card's four shapes in their colours) and
    the variant action (the named change) — had the contents read
    folded into their entries as measurements only, so a result
    missing a declared content, or carrying it wrong, passed while
    the measurement sat on the record. Here the read's count, pairing
    and fill decide the verdict at the lines arbitration already
    records them by.

    `card`: the variant action's card is a repaint of the card it was
    fed, so it is judged by the card judge first — each region's
    centre held to the expected colours, the changed region to the
    named change — the deciding form the variant action's workflow
    siblings already carry. The reference stills draw the card from
    a text ask and are not held to its layout."""
    from depthdriver.smoke import verdicts

    if card:
        judged = verdicts.judge_card(path, expect=expect)
        declared_limits = VARIANT_CONTENTS_NOT_PROVEN
    else:
        judged = verdicts.judge_picture(path, expect_size=expect_size,
                                        color=color,
                                        declared=CONTENTS_NOT_PROVEN)
        declared_limits = CONTENTS_NOT_PROVEN
    measured = verdicts.judge_contents(path, expect=expect)
    judged["measurements"].update(measured)
    judged["problems"].extend(contents_problems(measured))
    judged["notProven"] = not_proven(declared_limits)
    judged["verdict"] = "fail" if judged["problems"] else "pass"
    return judged
