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
   every pose of the loop's first live run). The remedy the loop's
   own text prescribes — the figure's feature colours — is a
   first-class input to the loop (`features`, issue #1149): the
   same feature definitions the proportion gate takes, passed
   through every read the loop makes, so a line the silhouette
   cannot read can still be measured on both sides of the gate,
   by the feature route, inside the loop where the redraws are.
4. **Redraw on a miss** — a new seed on the same conditioned guide,
   the better drawing kept, the worse discarded — up to the attempt
   budget. A pose whose drawings all miss keeps its best drawing and
   is *named* in the result; it is never quietly passed. A pose
   blocked on an unmeasured line is named for that, not for a
   deviation its drawings never had.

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

When every pose is drawn, the finished set faces the proportion gate
itself (`keyreg.check_proportions`: the spread of the set as
generated, and the post-registration residuals — the decisive
measurement a warp cannot fake). The set is reported as holding its
skeleton only when that gate passes. The per-pose records (the guide
check, the landmark row, every attempt's seed and numbers) and the
set's landmark table are published with the result: the measures are
the deliverable, not an adjective about them.
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image

from depthdriver.core.notproven import KEYSET_NOT_PROVEN, not_proven
from depthdriver.imaging import guidecheck, keyreg

# How many drawings one pose gets before the loop keeps the best and
# names the miss — the guide-redraw loop's budget, kept: three tries
# distinguish a stubborn pose from an unlucky seed without turning a
# failing set into an afternoon.
DEFAULT_ATTEMPTS = 3

# The silhouette overlap under which a drawing counts as not even
# roughly on its guide: half the agreement the guide checker asks
# for. One leg of the collapse read (`_guide_collapse`) — a pose is
# named as a guide the generator is not following only when every
# leg reads wrong on every try.
GUIDE_COLLAPSE_MAX_IOU = guidecheck.MIN_IOU / 2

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
    line named as the pose's blocker, the two routes named, no
    deviation computed, the remedy stated."""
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
    chasing a difference between routes (issue #1134). A drawing
    with no figure deviates fully."""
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
           unmeasured: list[str]) -> tuple:
    """How drawings of one pose rank: a drawing measured and true
    first, then one measured and missing (its numbers are real),
    then one that could not be measured on a line at all; within a
    state, guide-true first, then the guide agreement, then the
    smaller landmark deviation. Deterministic, so a tie keeps the
    earlier drawing."""
    state = 0 if unmeasured else (1 if dev_problems else 2)
    return (state, 1 if guide_check["ok"] else 0,
            float(guide_check.get("iou") or 0.0), -worst_dev)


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


def generate_keyset(poses, *, master, generate, attempts: int = DEFAULT_ATTEMPTS,
                    max_spread: float | None = None, seed: int | None = None,
                    features=None) -> dict:
    """Generate one character's pose keys as a set that holds the
    master skeleton, or say plainly — with the numbers — where it
    could not.

    `poses` is a list of {name, guide} dicts (a pose may also carry
    `prompt` words for the generator); every guide is a picture on
    one shared canvas. `master` is the master key picture or a
    landmark dict in the guides' frame coordinates. `generate` is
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

    Returns the Verify-shaped record {ok, fail, checked, message}
    plus the kept keys and conditioned guides (in pose order), the
    per-pose records, the master row, the band, the finished set's
    landmark table and its proportion-gate verdict, and a
    `notProven` list."""
    band = keyreg.PROPORTION_MAX_SPREAD if max_spread is None else float(max_spread)
    if attempts < 1:
        raise ValueError("a key set needs at least one attempt per pose")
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
    mrow = _master_row(master, guides[0].height, features)
    base_seed = random.randint(1, 2 ** 31 - 1) if seed is None else int(seed)

    records: list[dict] = []
    keys: list[Image.Image] = []
    conditioned: list[Image.Image] = []
    problems: list[str] = []
    for index, (pose, guide) in enumerate(zip(poses, guides)):
        name = str(pose.get("name") or f"pose {index + 1}")
        warped, _report = keyreg.register_keys([guide], master=mrow,
                                               features=features)
        guide_c = warped[0]
        conditioned.append(guide_c)
        guide_row = keyreg.landmarks(guide_c)
        guide_share = (guide_row["height_share"] if guide_row
                       else mrow["height_share"])
        tries: list[dict] = []
        best: tuple[tuple, Image.Image, dict] | None = None
        for n in range(attempts):
            attempt_seed = base_seed + index * 10000 + n
            drawing = generate(guide_c, pose, attempt_seed)
            if not isinstance(drawing, Image.Image):
                raise ValueError(f"the generator returned no picture for pose {name!r}")
            drawing = drawing.convert("RGBA")
            if drawing.size != guide_c.size:
                # Read back on the guide's canvas, the guide-redraw
                # sizing rule: the guide decides the frame, never the
                # drawing's own say-so. A resize to the canvas — the
                # drawing's shape is not changed to fit anything.
                drawing = drawing.resize(guide_c.size, Image.LANCZOS)
            check = guidecheck.check_guide(guide_c, drawing)
            row = keyreg.landmarks(drawing, features)
            worst, dev_problems, unmeasured = _deviations(row, mrow, band)
            tries.append({"seed": attempt_seed, "guide_ok": bool(check["ok"]),
                          "iou": check.get("iou"), "guide_message": check["message"],
                          "landmarks": row, "deviation": round(worst, 4),
                          "problems": dev_problems, "unmeasured": unmeasured})
            score = _score(check, worst, dev_problems, unmeasured)
            if best is None or score > best[0]:
                best = (score, drawing, tries[-1])
            if not dev_problems and not unmeasured and check["ok"]:
                break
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
        records.append({"name": name, "ok": pose_ok, "attempts": tries,
                        "kept_seed": kept["seed"], "landmarks": kept["landmarks"],
                        "unmeasured": kept["unmeasured"],
                        "guide_collapse": collapse})
        keys.append(best[1])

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
    return {"ok": ok, "fail": not ok,
            "checked": ["each pose's guide registered onto the master skeleton",
                        "every drawing fitted back onto its conditioned guide "
                        "(silhouette, bounding box, centroid)",
                        "each pose's guide adherence read across its tries — a "
                        "pose whose drawings never kept the guide, never "
                        "overlapped it beyond half the asked-for agreement, and "
                        "never took its size in the frame is named as a guide "
                        "the generator is not following",
                        "every drawing's landmarks (crown, shoulder, hip, sole) "
                        "against the master's, measured inside the loop — a line "
                        "compared only where both keys read it the same measured "
                        "way; a line either key read as a fallback estimate, or "
                        "by a different route, is reported unmeasured, never as "
                        "a deviation",
                        "the finished set through the proportion gate: the spread "
                        "as generated and the post-registration residuals"],
            "message": message, "problems": problems,
            "keys": keys, "guides": conditioned, "poses": records,
            "master": mrow, "band": band,
            "landmarks": set_check["measurements"]["keys"],
            "set_check": set_check,
            "notProven": not_proven(KEYSET_NOT_PROVEN)}


def guide_redraw_generator(game, *, folder, type_id: str, step: str,
                           subject: str | None = None, fields: dict | None = None,
                           store=None, client=None, prompt: str | None = None,
                           negative: str | None = None, adjust: str = "",
                           settings: dict | None = None,
                           exclude_streams=None, cancelled=None):
    """The production generator for `generate_keyset`: a callable that
    redraws one conditioned guide through the saved guide-redraw
    workflow — the same `runner.run` call the studio's guide-redraw
    action makes (kind `frames`, workflow `guide-redraw`, the guide
    as the run's picture), with the attempt's seed in the run
    settings. The pose's own `prompt` words win over the factory's;
    composing a subject's words stays the caller's work, exactly as
    it is for the action. Each run's drawing is read back as a
    picture; the run's plan is not the loop's business."""
    from depthdriver.drivers import run as runner

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)

    def generate(guide: Image.Image, pose: dict, seed: int) -> Image.Image:
        name = str(pose.get("name") or "pose")
        guide_path = folder / f"guide-{name}.png"
        if not guide_path.is_file():
            guide.convert("RGBA").save(guide_path)
        before = {p.name for p in folder.iterdir()} if folder.is_dir() else set()
        run_settings = dict(settings or {})
        run_settings["seed"] = seed
        plan = runner.run(game, "frames", workflow="guide-redraw", client=client,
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
