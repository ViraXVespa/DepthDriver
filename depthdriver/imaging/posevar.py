"""Pose variants: a master key, a pose ask, and the gates a variant
must pass before it counts as the same character in a new pose.

The edit route redraws a picture from references and words. It
carries identity — the face, the costume — but it does not inherit
prop scale across a pose change: measured on a production family
built that way, one pose edit drew the held hammer's head at 1.76x
the master's width ratio and another drew the whole tool at
1.35–1.47x the master's length ratio, under explicit "the same
sledgehammer" wording (issue #1108, findings log #44). Sameness
instructions bind who the character is, not how big the prop is.
Production's answer was to stop generating poses at all and
manufacture them by layer transplant — one master body plus an
arm-and-prop layer cut from a different generated pose, composited
at hand-chosen offsets — so the junctions were artisanal and the
missing capability stayed invisible.

This module is the capability, in the key registration module's
tradition: pure measurement, the numbers published, and a loop
whose generation step is the caller's.

* **The prop measure** — a held prop is named by its colours: the
  head's colour class, and the handle's where it has one. The head
  is the head-colour component the handle holds (the one nearest
  the handle's pixels; the largest when no handle is named), and
  the prop's length is the diagonal of the box around head and
  handle together. Every measure is a ratio against the figure's
  own height, read by the key registration module's landmarks, in
  the production screen's shape: the head's sides over figure
  height (read as long and short, because a pose can turn the
  head and swap which side is horizontal) and the prop's length
  over figure height.
* **The check** — `check_variant` gates one candidate against its
  master on both axes. Proportions: the key registration gate over
  the pair (spread as generated, and the post-registration
  residual where the keys share a canvas; per-key rows alone where
  they do not, because an edit redraws at its own canvas size).
  Prop scale: each prop ratio's deviation from the master's,
  gated against a band — 20% by default, the production screen's
  length band. A failure names the measure, both ratios, and the
  multiple. A prop that cannot be found on either picture fails
  too: a variant that lost the prop is not a pass by silence.
* **The loop** — `pose_variant` generates, measures, and retries.
  The generation step is a callable the caller supplies (the edit
  route's adapter below, a test double in tests); a failed
  attempt's measured deviations are written into the next
  attempt's ask in plain words — the correction the record shows
  wording alone never achieved, now carrying the numbers. The
  first candidate that passes both gates is the result; when none
  does, the loop returns the attempt that came closest, marked
  failed, with every attempt's measurements in the report.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import POSEVAR_NOT_PROVEN, not_proven

from . import keyreg
from ._mask import components, foreground_mask

# The prop band: a prop ratio on the variant may deviate from the
# master's by at most this share of the master's ratio. 20% is the
# production screen's tool-length band (its head band was 25%); a
# 1.76x head or a 1.35x tool fails it by construction, a redraw that
# kept the prop passes it.
PROP_MAX_DEV = 0.20
# The colour tolerance for a prop's colour classes: the largest
# per-channel distance a pixel may sit from a named colour and
# still count as the prop's. Palette pictures sit close to their
# class colours; shaded redraws wander further, which is what the
# parameter is for.
PROP_COLOUR_TOL = 48
# Components smaller than this share of the picture are specks, not
# a prop head — antialiasing dust in the prop's colours.
_PROP_MIN_SHARE = 0.0002
# How far (px) the handle's pixels may sit from a head component
# for the component to count as the head the handle holds.
HEAD_REACH = 24

_PROP_MEASURES = (("head_long", "head's long side"), ("head_short", "head's short side"),
                  ("length", "length"))
# Head-colour components whose boxes come within this gap of the
# growing head group are part of the same head — a drawn head is
# stacked blocks, and a pose can turn it so its sides swap, which
# is why the gate reads the head's long and short sides rather
# than its drawn width and height.
_HEAD_JOIN_GAP = 6
# When no handle class is named, the prop's own colour class is
# followed this far from the head to span the prop for the length
# measure — a shaft drawn in the head's colours chains segment by
# segment; another object of the same colours across the picture
# does not.
_PROP_CHAIN_GAP = 12


def _grow(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square (Chebyshev) dilation by `radius` px, by shifted
    maximums — the shared helper's PIL rank filter costs seconds
    per call at the radii this module grows by."""
    if radius <= 0:
        return mask.astype(bool)
    h, w = mask.shape
    padded = np.pad(mask, ((0, 0), (radius, radius)))
    wide = np.zeros_like(mask)
    for i in range(2 * radius + 1):
        wide |= padded[:, i:i + w]
    padded = np.pad(wide, ((radius, radius), (0, 0)))
    out = np.zeros_like(mask)
    for i in range(2 * radius + 1):
        out |= padded[i:i + h, :]
    return out


def _colour_mask(im: Image.Image, colours, tol: int) -> np.ndarray:
    """The pixels of any of the named colour classes: opaque, and
    within `tol` (largest per-channel distance) of one of them."""
    arr = np.asarray(im.convert("RGBA"))
    mask = np.zeros(arr.shape[:2], dtype=bool)
    for colour in colours or []:
        mask |= foreground_mask(arr, tol, fg=tuple(colour))
    return mask


def _boxes(labels: np.ndarray, count: int, areas: list) -> list[dict]:
    out = []
    for i in range(1, count + 1):
        if not areas[i]:
            continue
        ys, xs = np.nonzero(labels == i)
        out.append({"label": i, "area": int(areas[i]),
                    "box": (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1),
                    "cx": float(xs.mean()), "cy": float(ys.mean())})
    return out


def measure_prop(im: Image.Image, *, head, handle=None, tol: int = PROP_COLOUR_TOL) -> dict | None:
    """One picture's held-prop measures: the head's box and the
    prop's length, each as pixels and as a ratio of the figure's
    height (the key registration landmarks). `head` and `handle`
    name the prop by colour classes — lists of (r, g, b) tuples.
    Returns None when the picture holds no figure to measure
    against; a dict with `found` False when it holds a figure but
    no head component of the named colours.

    The head is the largest head-colour component, unless a handle
    is named: then it is the group of head components the handle
    reaches, because a scene can hold other objects of the head's
    colours (an anvil of the same steel) and the held one is the
    one the handle reaches — and because a drawn head is often
    stacked blocks the colour class fragments, whose union is the
    head. The length spans the box around the head group and every
    handle component that touches it or nearly — the handle's far
    pieces are not the prop."""
    row = keyreg.landmarks(im)
    if row is None:
        return None
    height = row["height_px"]
    arr = np.asarray(im.convert("RGBA"))
    total = arr.shape[0] * arr.shape[1]
    min_area = max(8, _PROP_MIN_SHARE * total)
    head_mask = _colour_mask(im, head, tol)
    count, labels, areas, _touch = components(head_mask)
    all_comps = [b for b in _boxes(labels, count, areas) if b["area"] >= 8]
    cands = [b for b in all_comps if b["area"] >= min_area]
    if not cands:
        return {"found": False, "height_px": height}
    handle_mask = _colour_mask(im, handle, tol) if handle else None
    handle_boxes: list = []
    if handle_mask is not None and handle_mask.any():
        # The held handle: the handle-colour components that touch
        # the figure — a handle starts at the hand. A scene can
        # hold the handle's colours elsewhere (a pale anvil top is
        # cream at a loose tolerance), and those pieces hold
        # nothing. The held head is then the group of head
        # components the held handle reaches: a drawn head is
        # often stacked blocks the colour class fragments, and the
        # group's box is the head's box.
        from .guidecheck import _mask as _silhouette

        hcount, hlabels, hareas, _t = components(handle_mask)
        hboxes = [b for b in _boxes(hlabels, hcount, hareas) if b["area"] >= min_area]
        # The figure a piece must touch is the silhouette's main
        # component — the body, with whatever it holds joined to
        # it — read at HEAD_REACH: a handle starts at the hand, and
        # a drawn hand leaves a gap of that order between the
        # handle's pixels and the body's, so contact is judged at
        # the reach the head is judged at, not at a pixel's
        # adjacency. The silhouette whole is every foreground
        # object in the scene, so a test against it is satisfied by
        # a piece's own pixels and would hold everything in the
        # scene; against the body component, a piece elsewhere (the
        # anvil top) touches nothing, as the rule above says.
        scount, slabels, sareas, _st = components(_silhouette(im))
        if scount:
            body = max(range(1, scount + 1), key=lambda i: sareas[i])
            figure = _grow(slabels == body, HEAD_REACH)
        else:
            figure = np.zeros(handle_mask.shape, dtype=bool)
        held = [b for b in hboxes if (hlabels[figure] == b["label"]).any()]
        # A handle can fragment where the hand crosses it: grow the
        # held set through handle pieces that nearly touch a held
        # one, so the far fragment still counts as the same handle.
        grew = True
        while grew:
            grew = False
            for b in hboxes:
                if b in held:
                    continue
                x0, y0, x1, y1 = b["box"]
                for h in held:
                    hx0, hy0, hx1, hy1 = h["box"]
                    if max(x0 - hx1, hx0 - x1, y0 - hy1, hy0 - y1, 0) <= HEAD_REACH:
                        held.append(b)
                        grew = True
                        break
        # The held handle's mask — empty when no piece touches the
        # figure. Pieces that hold nothing contribute no pixels:
        # the head group and the length are read from the held
        # pieces alone, never from the whole handle-colour mask.
        held_mask = np.isin(hlabels, [b["label"] for b in held])
        near = _grow(held_mask, HEAD_REACH)
        group = [b for b in cands if (labels[near] == b["label"]).any()]
        if not group:
            group = [max(cands, key=lambda b: b["area"])]
        # The prop's handle pieces for the length: the held ones,
        # plus any piece the head group itself reaches.
        head_labels = np.isin(labels, [b["label"] for b in group])
        reach_mask = _grow(held_mask | head_labels, HEAD_REACH)
        handle_boxes = [b["box"] for b in hboxes
                        if (hlabels[reach_mask] == b["label"]).any()]
    else:
        group = [max(cands, key=lambda b: b["area"])]
    # Grow the head group through the head-colour components that
    # nearly touch it: the stacked blocks of one drawn head.
    grew = True
    while grew:
        grew = False
        gx0 = min(b["box"][0] for b in group)
        gy0 = min(b["box"][1] for b in group)
        gx1 = max(b["box"][2] for b in group)
        gy1 = max(b["box"][3] for b in group)
        for b in cands:
            if b in group:
                continue
            x0, y0, x1, y1 = b["box"]
            if max(x0 - gx1, gx0 - x1, y0 - gy1, gy0 - y1, 0) <= _HEAD_JOIN_GAP:
                group.append(b)
                grew = True
    head_box = (gx0, gy0, gx1, gy1)
    x0, y0, x1, y1 = head_box
    head_w, head_h = x1 - x0, y1 - y0
    # The length's region: the head group and its handle pieces;
    # with no handle named, the head's own colour class chains
    # outward instead (a shaft drawn in the head's colours).
    boxes = [head_box, *handle_boxes]
    if not handle_boxes:
        region = list(group)
        grew = True
        while grew:
            grew = False
            rx0 = min(b["box"][0] for b in region)
            ry0 = min(b["box"][1] for b in region)
            rx1 = max(b["box"][2] for b in region)
            ry1 = max(b["box"][3] for b in region)
            for b in all_comps:
                if b in region:
                    continue
                bx0, by0, bx1, by1 = b["box"]
                if max(bx0 - rx1, rx0 - bx1, by0 - ry1, ry0 - by1, 0) <= _PROP_CHAIN_GAP:
                    region.append(b)
                    grew = True
        boxes = [b["box"] for b in region]
    ux0 = min(b[0] for b in boxes)
    uy0 = min(b[1] for b in boxes)
    ux1 = max(b[2] for b in boxes)
    uy1 = max(b[3] for b in boxes)
    length = ((ux1 - ux0) ** 2 + (uy1 - uy0) ** 2) ** 0.5
    return {"found": True, "height_px": height,
            "head_box": head_box, "head_w": head_w, "head_h": head_h,
            "head_long_ratio": round(max(head_w, head_h) / height, 4),
            "head_short_ratio": round(min(head_w, head_h) / height, 4),
            "length_ratio": round(length / height, 4)}


def _prop_spec(prop) -> dict | None:
    """A prop naming, normalised: {name, head, handle, tol} or None
    when no prop was named (the check then gates proportions only,
    and says so in its note)."""
    if not prop:
        return None
    return {"name": str(prop.get("name") or "prop"),
            "head": [tuple(c) for c in prop.get("head") or []],
            "handle": [tuple(c) for c in prop.get("handle") or []] or None,
            "tol": int(prop.get("tol") or PROP_COLOUR_TOL)}


def check_variant(master: Image.Image, variant: Image.Image, *, prop=None,
                  band: float | None = None, prop_band: float | None = None) -> dict:
    """The pose-variant gate over one candidate: {ok, measurements,
    problems, note}. Proportions come from the key registration
    gate; prop scale from `measure_prop` on both pictures, each
    ratio's deviation from the master's gated against `prop_band`
    (a share of the master's ratio, 20% by default). The note names
    what the check did not gate: a prop unnamed, or — where the
    keys share no canvas and so cannot be registered — the
    post-registration residual it could not measure."""
    problems: list[str] = []
    notes: list[str] = []
    # -- proportions
    if master.size == variant.size:
        proportions = keyreg.check_proportions([master, variant])
        problems.extend(proportions["problems"])
        prop_measurements = {"proportions": proportions["measurements"]}
    else:
        rows = []
        for i, im in enumerate((master, variant)):
            row = keyreg.landmarks(im)
            if row is None:
                rows.append({"index": i, "empty": True})
            else:
                rows.append(keyreg.row(i, row["crown"], row["shoulder"], row["hip"],
                                       row["sole"], im.height))
        live = [r for r in rows if not r.get("empty")]
        if len(live) < 2:
            problems.append("a key shows no figure to measure")
            prop_measurements = {"proportions": {"keys": rows, "after": None}}
        else:
            mrow = rows[0]
            gate = keyreg.check_tables(rows, None, mrow,
                                       max_spread=band)
            problems.extend(gate["problems"])
            prop_measurements = {"proportions": gate["measurements"]}
            # check_tables was handed no registered set, so its
            # decisive gate — the post-registration residual — never
            # ran; its note to that effect is this result's note too,
            # in this branch's own words (the keys share no canvas,
            # so there is nothing to register the variant onto). A
            # pass here must say what it did not measure.
            notes.append("no residual could be measured — the keys do not "
                         "share a canvas, so the variant cannot be registered "
                         "onto the master; the proportions were gated on the "
                         "spread across the keys alone")
    # -- prop scale
    spec = _prop_spec(prop)
    if spec is None:
        prop_measurements["prop"] = None
        notes.append("no prop was named, so only the figure's proportions were gated")
    else:
        m = measure_prop(master, head=spec["head"], handle=spec["handle"], tol=spec["tol"])
        v = measure_prop(variant, head=spec["head"], handle=spec["handle"], tol=spec["tol"])
        pband = PROP_MAX_DEV if prop_band is None else float(prop_band)
        devs: dict[str, float | None] = {}
        if m is None or v is None:
            problems.append("a key shows no figure to measure the prop against")
        elif not m.get("found"):
            problems.append(f"no {spec['name']} could be measured on the master key: "
                            f"no component of its colours was found there")
        elif not v.get("found"):
            problems.append(f"no {spec['name']} could be measured on the variant: "
                            f"no component of its colours was found there — "
                            f"the pose lost the prop, or redrew it off its colours")
        else:
            for key, words in _PROP_MEASURES:
                mk, vk = f"{key}_ratio", f"{key}_ratio"
                dev = (v[mk] / m[mk] - 1.0) if m[mk] else None
                devs[key] = None if dev is None else round(dev, 4)
                if dev is not None and abs(dev) > pband:
                    problems.append(
                        f"the {spec['name']}'s {words} is not the master's: "
                        f"{v[mk]:.3f} of the figure's height against the master's "
                        f"{m[mk]:.3f} — {v[mk] / m[mk]:.2f}x the master's ratio, "
                        f"outside a ±{pband:.0%} band; the edit redrew the prop at "
                        f"its own scale instead of inheriting the master's")
        prop_measurements["prop"] = {"master": m, "variant": v, "deviations": devs,
                                     "band": pband, "name": spec["name"]}
    return {"ok": not problems, "measurements": prop_measurements,
            "problems": problems,
            "note": "; ".join(notes) if notes else None}


def variant_report(master: Image.Image, variant: Image.Image, *, prop=None,
                   band: float | None = None, prop_band: float | None = None) -> dict:
    """The pose-variant check as a standalone Verify result:
    {ok, fail, checked, message, proportions, prop, notProven}."""
    check = check_variant(master, variant, prop=prop, band=band, prop_band=prop_band)
    m = check["measurements"]
    if check["ok"]:
        message = ("The variant holds the master: the figure's proportions pass the "
                   "registration gate against the master key"
                   + (" and the prop's measures sit inside the band of the master's"
                      if m.get("prop") else "") + ".")
    else:
        message = "The variant does not hold the master: " + "; ".join(check["problems"]) + "."
    return {"ok": check["ok"], "fail": not check["ok"],
            "checked": ["the figure's proportions against the master key "
                        "(the key registration gate: spread as generated, "
                        "post-registration residuals on a shared canvas)",
                        "the held prop's head (its long and short sides) and its length, each "
                        "as a ratio of the figure's height, against the master's"],
            "message": message,
            "proportions": m["proportions"], "prop": m.get("prop"),
            "note": check["note"],
            "notProven": not_proven(POSEVAR_NOT_PROVEN)}


def _deviation_score(check: dict) -> float:
    """How far an attempt sits from passing: 0 when it passes, else
    the count of its problems plus the prop deviations' excess over
    the band. Orders a failed loop's attempts so the closest is the
    one returned."""
    if check["ok"]:
        return 0.0
    score = float(len(check["problems"]))
    prop = (check["measurements"] or {}).get("prop") or {}
    band = prop.get("band") or PROP_MAX_DEV
    for dev in (prop.get("deviations") or {}).values():
        if dev is not None:
            score += max(0.0, abs(dev) - band)
    return score


def _feedback(check: dict, spec: dict | None) -> str:
    """One failed attempt's corrections, in plain words with the
    measured numbers — what the next attempt's ask carries."""
    parts: list[str] = []
    prop = (check["measurements"] or {}).get("prop") or {}
    if spec and prop.get("master") and prop.get("variant"):
        m, v = prop["master"], prop["variant"]
        if m.get("found") and v.get("found"):
            for key, words in _PROP_MEASURES:
                mk = f"{key}_ratio"
                if m[mk] and abs(v[mk] / m[mk] - 1.0) > (prop.get("band") or PROP_MAX_DEV):
                    parts.append(
                        f"the {spec['name']}'s {words} measured {v[mk]:.3f} of the "
                        f"figure's height; the master's is {m[mk]:.3f} — draw the "
                        f"same {spec['name']} at the same size relative to the figure "
                        f"as in the reference picture")
        elif m.get("found") and not v.get("found"):
            parts.append(f"the {spec['name']} could not be found in the last drawing "
                         f"— keep it in the figure's hands, in its own colours")
    for problem in check["problems"]:
        if "figure's share" in problem or "not stable" in problem or "still does not sit" in problem:
            parts.append("the figure's proportions drifted from the reference: " + problem)
    return "; ".join(parts)


def pose_variant(master: Image.Image, ask: str, generate, *, tries: int = 3,
                 prop=None, band: float | None = None,
                 prop_band: float | None = None) -> dict:
    """The generate–measure–retry loop. `generate(prompt, attempt)`
    returns one candidate picture for the ask (attempt counts from
    0); the loop gates each candidate with `check_variant`, feeds a
    failed attempt's measured deviations into the next attempt's
    ask, and stops at the first candidate that passes. Returns
    {ok, image, chosen, attempts, notProven}: on success the
    passing candidate; on exhaustion the closest attempt, with
    `ok` False and its problems named in the last attempt's check.
    Every attempt's prompt and check are in the report — the loop's
    measurements are the deliverable, not an adjective about them."""
    spec = _prop_spec(prop)
    attempts: list[dict] = []
    prompt = ask
    best: tuple[float, int, Image.Image] | None = None
    for i in range(max(1, int(tries))):
        cand = generate(prompt, i)
        check = check_variant(master, cand, prop=prop, band=band, prop_band=prop_band)
        attempts.append({"attempt": i + 1, "prompt": prompt, "check": check,
                         "image": cand})
        score = _deviation_score(check)
        if best is None or score < best[0]:
            best = (score, i, cand)
        if check["ok"]:
            return {"ok": True, "image": cand, "chosen": i + 1,
                    "attempts": [{k: a[k] for k in ("attempt", "prompt", "check")}
                                 for a in attempts],
                    "notProven": not_proven(POSEVAR_NOT_PROVEN)}
        note = _feedback(check, spec)
        if note:
            prompt = f"{ask} Correction from the last attempt: {note}."
    _score, idx, image = best  # type: ignore[misc]
    return {"ok": False, "image": image, "chosen": idx + 1,
            "attempts": [{k: a[k] for k in ("attempt", "prompt", "check")}
                         for a in attempts],
            "notProven": not_proven(POSEVAR_NOT_PROVEN)}


# ---------------------------------------------------------------- the edit route

def edit_generator(game, master_path, *, workflow: str | None = None,
                   seed: int | None = None, client=None, dest=None):
    """The loop's generation step over the existing edit route: a
    `generate(prompt, attempt)` that runs the catalog edit workflow
    with the master key as its picture and the ask as the whole
    prompt (solo — the ask is a complete instruction about the
    given picture, the caller's sameness wording included), one
    seed per attempt, and returns the run's saved picture. The
    workflow is a saved ComfyUI workflow, as every generation in
    this repo is; this adapter only fills its inputs."""
    from pathlib import Path

    from depthdriver.drivers import run as runner
    from . import imgio

    master_path = Path(master_path)

    def generate(prompt: str, attempt: int) -> Image.Image:
        plan = runner.run(game, "edit", workflow=workflow, type_id="item", step="art",
                          images=[master_path], prompt=prompt, solo=True,
                          seed=None if seed is None else seed + attempt,
                          client=client,
                          dest=None if dest is None else Path(dest) / f"attempt-{attempt + 1}")
        return imgio.load(plan.dest)

    return generate


def edit_plan(game, master_path, ask: str, *, workflow: str | None = None,
              seed: int | None = None) -> dict:
    """The pose-variant ask composed through the edit route without
    running it: the plan a live attempt would queue — workflow id,
    the prompt as it would be sent, and the pictures it would be
    fed. The workflow boundary the loop is proven against when no
    GPU is in reach."""
    from pathlib import Path

    from depthdriver.drivers import run as runner

    plan = runner.run(game, "edit", workflow=workflow, type_id="item", step="art",
                      images=[Path(master_path)], prompt=ask, solo=True,
                      seed=seed, dry=True)
    return {"workflow": plan.workflow.get("id"),
            "prompt": plan.sent.get("prompt", plan.composed.get("prompt")),
            "uploads": [str(p) for p in plan.uploads],
            "warnings": plan.warnings}
