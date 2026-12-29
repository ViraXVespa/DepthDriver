"""Split out of smoke/cases.py (issue #961): the division of proof (issue #1069) — which axes a case's deterministic judge certifies, which rest on the VL review, and which rest on nothing."""
from __future__ import annotations

from depthdriver.smoke import judgeid
from depthdriver.smoke.casecore import Case

# ---- the division of proof (issue #1069) -----------------------------------
#
# A case's standing pass was readable as certifying whatever its
# scenario names — but for most still cases the deterministic judge is
# judge_picture, an output-sanity tripwire (exists, decodes, right
# size, not blank/flat/grey) that cannot fail a wrong object, a wrong
# colour, a wrong count or a picture that ignores its reference: every
# content axis rests on the VL review layer, and no surface said so.
# The division makes the split explicit per case, DERIVED — from the
# judge's declared certified axes (judgeid.certifies, written from the
# checks the judge runs) and from whether the case is VL-reviewable —
# never hand-written per case, so it cannot drift the way prose did.
# Like the purpose, the division is reader material: no judge reads
# it, so it is no part of any fingerprint.

# The content axes a generation scenario names, in the issue's own
# enumeration: what the prompt names, and nothing extra.
_CONTENT_AXES = ["the object the prompt names", "its colour and material",
                 "the count", "the setting"]
_REFERENCE_AXIS = "fidelity to the reference it was fed"

# The judges whose kept result is a picture (or a strip of pictures) a
# scenario makes content claims about. The deterministic img-op judges
# (pixel, palette, majority, unfake, lone, outline, shades, normal,
# material, frame) are NOT here: their machine checks measure the
# transform rule itself, so no content axis is claimed for them — what
# they leave open is their residue below. The report-family and data
# judges likewise carry no content axes.
_CONTENT_JUDGES = {"picture", "wang", "card", "figure", "tile", "guide",
                   "anim", "sheet", "downsheet", "preview", "denoise",
                   "mask", "matte", "inpaint", "wangmask", "review", "contents"}

# What rests on nothing even where a review layer exists — each line
# drawn from the judge's own *_NOT_PROVEN declaration in verdicts.py /
# result_verdicts.py, in axis form. The picture family's residue is
# the declaration's second line: the smoke proves the rigging runs and
# the output is sane, never that the model made it well.
_QUALITY_RESIDUE = "whether the model made it well — quality, not sanity"
_RESIDUE = {
    "picture": [_QUALITY_RESIDUE],
    "wang": [_QUALITY_RESIDUE],
    "tile": [_QUALITY_RESIDUE,
             "whether the tile's colours and shading match the rest of the game"],
    "guide": [_QUALITY_RESIDUE,
              "whether the drawing's details are right beyond where its "
              "silhouette sits"],
    "card": ["whether the repaint kept the card's edges, shading and fine detail"],
    "figure": ["whether the cloak is well made — the check reads its colour "
               "share, not its shape or fall"],
    "mask": ["whether the mask's edges are tight enough to cut a layer from"],
    "contents": ["whether the picture is drawn in the reference's flat, "
                 "bold manner — the contents read counts the shapes, pairs "
                 "their colours and measures their fill, not the manner",
                 "whether a shape stands where the card puts it — the "
                 "contents read finds each shape anywhere in the picture"],
    "matte": ["whether the mask's edges are tight enough to cut a sprite from"],
    "depth": ["whether the map's values are right in absolute terms — "
              "calibrated distances and fine depth detail",
              "whether the map is detailed enough to composite with"],
    "cutout": ["whether the cut follows each part's true boundary inside "
               "the silhouette — the read accounts for the source's "
               "coverage, not the borders between parts"],
    "overlay": ["whether the seat suits the character the item will be "
                "worn on — the read holds the facings to the seat the "
                "case declares for the default body"],
    "inpaint": ["whether the fill is a seamless texture",
                "whether a keeper the mask crosses survived"],
    "wangmask": ["whether the blend across the mask edge is seamless"],
    "anim": [_QUALITY_RESIDUE, "whether each frame keeps the guide's pose — "
             "that is the guide-redraw case's proof"],
    "sheet": [_QUALITY_RESIDUE, "whether each frame keeps the guide's pose — "
              "that is the guide-redraw case's proof"],
    "downsheet": ["whether the strip drew the subject well — that is the "
                  "frames workflow case's proof; this case proves the "
                  "handler's slicing, aligning and packing"],
    "preview": ["whether the two panels are the right pictures — the pairing "
                "is the studio's own tests' business"],
    "denoise": ["whether the denoised picture kept its fine detail"],
    "mesh": ["the texture, colour and fine surface detail — the review "
             "sees untextured clay",
             "whether the mesh is fit to rig and use"],
    "review": ["whether the answer pairs each colour with the right shape",
               "whether the model sees this well in a real picture"],
    "audio": ["what the sound actually is — its content, tuning and quality"],
    "pixel": ["whether the pixel art reads well at game size"],
    "majority": ["whether the downscale kept the picture's look"],
    "palette": ["whether the palette suits the game, and the nearest-colour "
                "choices look right"],
    "unfake": ["whether the recovered picture is pixel-perfect"],
    "lone": ["whether the cleanup spares the right detail in real art — the "
             "case proves it on planted pixels"],
    "outline": ["whether the outline colour suits the picture"],
    "shades": ["whether the steps look right in the game's lighting"],
    "normal": ["whether the relief reads well under the game's lights"],
    "material": ["whether the materials feel right — the roughness, the glow"],
    "frame": ["whether the framed picture sits well in the game's layout"],
    "correct": ["whether the patched prompt makes the next generation pass"],
    "grid": ["whether the resulting layout is good art"],
    "dataset": ["whether the pictures would train a LoRA well"],
    "check": ["whether the subject actually looks right"],
    "mesh-check": ["whether the model looks like the subject it belongs to"],
    "report": ["whether a rigger is actually installed and ready on this "
               "machine, and whether a rig the build produced is any good"],
    "tune": ["whether the loop can fix a picture that fails — this case "
             "tunes one drawn to pass"],
    "reviewed": ["whether the model's answers are right"],
    "describe": ["whether the description is accurate"],
    "export": ["whether the game loads and plays the exported document"],
    "video": ["what happens between the sampled frames",
              "the clip's sound, if it has any"],
}

# What the VL review can read for the non-picture kept kinds, from the
# review's own declarations: a drawn waveform shows gross faults only,
# the sampled frames are the clip as the review sees it, and a mesh is
# reviewed as untextured clay renders.
_SOUND_REVIEW_AXES = ["gross faults a drawn waveform shows — silence, "
                      "clipping, a stub where sound should be"]
_VIDEO_REVIEW_AXES = ["what the sampled frames show — the clip's content "
                      "as the frames present it"]
_MESH_REVIEW_AXES = ["the body's shape and form, as the clay renders show it"]


def _feeds_reference(case: Case) -> bool:
    """Whether the case feeds its run a picture to answer to: a workflow
    case's run names the pictures it is fed, an action case's run names
    its inputs — an image (or a source picture) among them means the
    result has a reference it can be faithful or unfaithful to."""
    run = case.run or {}
    if run.get("pictures"):
        return True
    inputs = run.get("inputs") or {}
    return any(key in inputs for key in ("image", "source"))


def proof_division(case: Case) -> dict:
    """The case's division of proof (issue #1069): which axes the
    deterministic judge certifies ("machine", from judgeid.certifies —
    the checks the judge actually runs), which rest on the VL review
    ("review"), and which rest on nothing ("unproven"). Derived from
    the case's judge and its reviewability, never written per case.

    The content axes a generation scenario names — the object, its
    colour and material, the count, the setting, and fidelity to a fed
    reference where the case feeds one — rest on the review when the
    judge is reviewable, and on nothing when it is not: a case whose
    judge no review reads states plainly that its content axes are
    unproven, not quietly passes as if a layer stood behind them. For
    the picture-family judges the colour-presence axis is dropped from
    the machine side when the case itself declares no colour (the
    runner runs those judges with the case's own colour flag)."""
    from depthdriver.smoke import review as review_mod

    machine = judgeid.certifies(case.judge)
    if case.judge in ("picture", "wang", "guide") and not case.color:
        machine = [axis for axis in machine if axis != judgeid.COLOUR_AXIS]
    reviewable = case.judge in review_mod.REVIEWABLE_JUDGES
    review: list[str] = []
    unproven: list[str] = []
    if case.judge in _CONTENT_JUDGES:
        axes = list(_CONTENT_AXES)
        if _feeds_reference(case):
            axes.append(_REFERENCE_AXIS)
        (review if reviewable else unproven).extend(axes)
    kind = review_mod.kept_kind(case)
    if kind == "sound":
        (review if reviewable else unproven).extend(_SOUND_REVIEW_AXES)
    elif kind == "video":
        (review if reviewable else unproven).extend(_VIDEO_REVIEW_AXES)
    elif kind == "mesh":
        (review if reviewable else unproven).extend(_MESH_REVIEW_AXES)
    unproven.extend(_RESIDUE.get(case.judge, []))
    return {"machine": machine, "review": review, "unproven": unproven}
