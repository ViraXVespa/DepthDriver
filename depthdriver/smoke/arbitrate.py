"""Arbitration: a VL flag's measurable claims, settled against the
case's own deterministic measurements (issue #1236).

The mesh path has its court (mesh/corroborate.py, issue #791): a mesh
review's No is a suspicion, settled against the judged mesh before it
may flag. The other judges had no equivalent: a failed review flagged
on its prose alone, and the flag stood in the case record
unarbitrated — even when the deterministic judge had measured the
very property the flag asserted, and measured it healthy. The
VL-miss ledger's opposite-sign class (entries 32–37) is the
evidence: guide redraws flagged for distorted proportions beside
guide_iou 0.9346/0.9598 and box IoU 0.9883 in the same records; a
denoise flagged as failed beside noise measured 17.5 → 1.88; a sound
tileset flagged broken and misaligned five times over two days,
repetition making the case look five times as suspect.

This module is the other judges' court. A failed review's
explanation is decomposed into claims, sentence by sentence, in the
mesh module's manner; a claim is arbitrable only when it asserts a
property the case's deterministic layer actually measures — guide
fidelity (the guide checker's overlap readings), residual noise
(the denoise judge's flat-area readings), seam visibility (the seam
score the wang and tile verdicts fold in), mask coverage (the mask
judge's share of the picture), the picture judge's own
blank/flat/colour gates, and subject placement on the canvas (the
seat read the overlay action's recorded placement folds in). Each claim is settled against the
measurements standing in the case's entry, at the judge's own
lines — the lines the verdict itself was drawn at; no second set is
invented here — and ends corroborated, refuted or indeterminate
(the mesh module's words), with the measurements behind the outcome.

What a claim cannot reach, arbitration does not touch: a mask's
placement beyond the part region the fixture declares is not
measured, so a placement claim beyond that region raises no claim
here, and a picture's content — what it shows, whether an element
belongs — is not a measurement either. The flag text always stands:
arbitration changes a flag's standing, never its words. The review
record carries the arbitration, and the flag note carries each
settled claim's measurement beside it (smoke/review.py wires both).

Replacement (issue #2357): the properties a settler stands for are
no longer the VL review's to judge. For each of them the measure is
the recorded verdict — `measured_verdicts` reads the entry's
measurements at the judge's own lines and records the verdict per
property, whether or not a review mentioned it — and a review's
claims about them carry no verdict weight: a claim in a replaced
class with a determinate settlement is *disposed*, and a failed
review whose claims are all disposed writes no flag, whichever way
the settlements fall. Refuted means the measure passes the property
the reviewer failed; corroborated means the measure fails it, and
the machine judge already failed the case at the same lines, so
the fail stands on the machine verdict the way a mesh case's does.
What no settler stands for is the residue, enumerated on issue
#2357's face: the content axes (the named object, its colour and
material as content, the count of named contents, the setting),
quality, detail beyond the measured reads, and a failed review
that names no claim at all. A claim whose settlement is
indeterminate — the entry carries no reading for its property —
is not disposed: the measure did not speak. As first landed,
issue #2357 left the residue and the indeterminate claims their
flag-standing — a flag could stand on either. The Author's
ruling of 2026-12-17 ("measures where they settle, no flag on
unsettleable residue"), composing issues #2356 and #2357,
reversed that sentence: the residue and the indeterminate claims
record on the review record as unsettled and stand no verdict —
a flag stands only on a claim that settles corroborated and
undisposed (smoke/review.py's flag_review carries the gate).
"""
from __future__ import annotations

import re

from depthdriver.imaging.guidecheck import MAX_CENTROID_SHIFT, MIN_BOX_IOU, MIN_IOU
from depthdriver.mesh.corroborate import CORROBORATED, INDETERMINATE, REFUTED

from . import verdicts as verdicts_mod

__all__ = ["CORROBORATED", "INDETERMINATE", "REFUTED", "arbitrate", "claim_disposed",
           "classify", "measured_verdicts", "settle"]

# The denoise judge's own pass line (verdicts.judge_denoise): the
# flat areas must come back at most half as noisy as they went in.
_NOISE_PASS_SHARE = 0.5

# The mask judge's own whole-picture line (verdicts.judge_mask): a
# mask claiming at least this share found nothing in particular.
_MASK_WHOLE_SHARE = 0.98


def _tokens(sentence: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", sentence.lower())


# A vocabulary word names its property at token grain: the word
# itself, or the word carrying one plain inflection (proportions,
# distorted, seams) — never as a fragment of a longer word
# (seamless, purpose, blanket). The limb branch below always kept
# this precision; the word and phrase lists are held to it too
# (issue #2138).
_INFLECTIONS = ("s", "es", "ed", "ing", "d")


def _word_in(tokens: list[str], word: str) -> bool:
    return any(t == word or (t.startswith(word) and t[len(word):] in _INFLECTIONS)
               for t in tokens)


def _phrase_in(tokens: list[str], phrase: str) -> bool:
    parts = _tokens(phrase)
    if len(parts) == 1:
        return _word_in(tokens, parts[0])
    n = len(parts)
    return any(tokens[i:i + n] == parts for i in range(len(tokens) - n + 1))


def _has(tokens: list[str], phrases: tuple[str, ...]) -> bool:
    return any(_phrase_in(tokens, p) for p in phrases)


def _any_word(tokens: list[str], words: tuple[str, ...]) -> bool:
    return any(_word_in(tokens, w) for w in words)


# ---- the claim vocabulary -------------------------------------------------
#
# The words are the ledger flags' own, kept narrow: a sentence raises
# a claim only when it names the measured property, so arbitration
# settles the claims the reviewer actually made about the property —
# never a defect of another kind that happens to share a sentence
# with it. The naming is at token grain throughout (see _word_in):
# a word matches as a whole token or with a plain inflection, a
# phrase as a run of whole tokens — a defect's name inside a longer
# word ("seam" in "seamless") names nothing.

_GUIDE_WORDS = ("proportion", "distort", "silhouette", "pose", "posture")
_GUIDE_PHRASES = ("does not match the guide", "doesn't match the guide",
                  "not match the guide", "off-guide", "off guide",
                  "deviates from the guide", "differs from the guide")
_LIMBS = ("arm", "leg", "hand", "head", "foot", "limb")
_LIMB_POSITIONS = ("raised", "lowered", "bent", "extended", "pointing", "stretched")

_NOISE_WORDS = ("noise", "noisy", "grain", "grainy", "speckle", "speckled")
_NOISE_PHRASES = ("denoise failed", "denoising failed", "not denoised",
                  "still noisy", "noise remains", "full of noise")

# The seam words name the defect, not the object it is measured on:
# "wrap" stood here once and fired on any sentence about the wrap at
# all — its praise included ("the wrap is seamless") — the same
# over-breadth at word grain (issue #2138).
_SEAM_WORDS = ("seam", "misalign", "join", "joins", "tiling")
_SEAM_PHRASES = ("edges do not match", "edges don't match", "does not tile",
                 "doesn't tile", "not tileable", "tiles do not line up",
                 "tiles don't line up")

_MASK_EMPTY_PHRASES = ("mask is empty", "empty mask", "mask is missing", "missing mask",
                       "no mask", "mask found nothing", "nothing was segmented",
                       "no segmentation")
_MASK_WHOLE_PHRASES = ("whole picture", "entire picture", "whole image", "entire image",
                       "covers everything", "all of the picture", "full picture")
# A placement claim names the mask and a wrong place for it. The
# settlement reaches only as far as the fixture's declared part
# region (the head read, issue #1767): a sentence about a place the
# entry carries no region read for settles indeterminate, and
# placement beyond a declared region raises no claim at all.
_MASK_PLACEMENT_PHRASES = ("on the ground", "on the background", "wrong part",
                           "not on the head", "misses the head", "off the head",
                           "not on the part", "found the ground", "covers the ground")

_BLANK_PHRASES = ("blank", "black screen", "completely black", "all black",
                  "nothing in the picture", "nothing in the image", "no content",
                  "empty frame", "blank canvas", "blank image", "blank picture")
_COLOUR_WORDS = ("grayscale", "greyscale", "monochrome", "colourless", "colorless")
_COLOUR_PHRASES = ("black and white", "no colour", "no color")

# A placement claim names the subject's seat on the canvas. The
# settlement reaches only as far as the seat read the overlay
# action's recorded placement folds into its entries (issue #2357,
# slice 3): a picture entry carrying no seat read settles the claim
# indeterminate, the measure not having spoken.
_PLACEMENT_WORDS = ("placement", "seated", "unseated", "misplaced", "misplacement")
_PLACEMENT_PHRASES = ("not seated", "off centre", "off center", "not centred",
                      "not centered", "sits too high", "does not sit on",
                      "doesn't sit on", "in the wrong place")

# The judges whose verdicts compose the picture checks: their
# entries all carry the brightness, flatness and saturation
# readings, so a blank or colour claim settles against any of them
# — the claim names a picture-sanity property, not one judge's ask.
_PICTURE_FAMILY = {"picture", "tile", "wang", "guide", "card", "figure", "anim",
                   "sheet", "downsheet", "frames", "inpaint", "wangmask", "preview",
                   "cutout", "overlay", "contents"}

# The figure judge's one named change: the cloak the ask adds. A
# sentence naming its absence raises the figure-keeping claim the
# red-share reading settles.
_CLOAK_PHRASES = ("no cloak", "cloak is missing", "missing cloak", "no red cloak",
                  "without the cloak", "cloak is absent", "cloak is gone")


def classify(sentence: str, judge: str) -> list[dict]:
    """The arbitrable claims one sentence raises, for the case's
    judge. A claim is {class, text}; the class names the measured
    property in plain words. A sentence asserting nothing the
    deterministic layer measures returns []."""
    text = " ".join(sentence.split())
    low = text.lower()
    tokens = _tokens(low)
    claims: list[dict] = []

    def add(cls: str):
        claim = {"class": cls, "text": text}
        if claim not in claims:
            claims.append(claim)

    if judge == "guide":
        if (_any_word(tokens, _GUIDE_WORDS) or _has(tokens, _GUIDE_PHRASES)
                or (any(t in _LIMBS for t in tokens)
                    and any(t in _LIMB_POSITIONS for t in tokens))):
            add("guide fidelity")
    elif judge == "denoise":
        if _any_word(tokens, _NOISE_WORDS) or _has(tokens, _NOISE_PHRASES):
            add("noise")
    elif judge in ("wang", "tile"):
        if _any_word(tokens, _SEAM_WORDS) or _has(tokens, _SEAM_PHRASES):
            add("seam")
    elif judge == "mask":
        if _has(tokens, _MASK_EMPTY_PHRASES):
            add("mask coverage")
        if _word_in(tokens, "mask") and _has(tokens, _MASK_WHOLE_PHRASES):
            add("mask coverage")
        if _word_in(tokens, "mask") and _has(tokens, _MASK_PLACEMENT_PHRASES):
            add("mask placement")
    elif judge == "figure":
        if (_any_word(tokens, _GUIDE_WORDS)
                or (any(t in _LIMBS for t in tokens)
                    and any(t in _LIMB_POSITIONS for t in tokens))
                or _has(tokens, _CLOAK_PHRASES)):
            add("figure keeping")
    if judge in _PICTURE_FAMILY:
        if _has(tokens, _BLANK_PHRASES):
            add("blank picture")
        if _any_word(tokens, _COLOUR_WORDS) or _has(tokens, _COLOUR_PHRASES):
            add("colour")
    if judge in ("picture", "overlay"):
        # The seat read the claim settles against stood in the overlay
        # case's entries under the picture judge; it stands there now
        # under the overlay judge (issue #2955), folded by judge_overlay
        # the same way — the claim follows the read, not the key's name.
        if _any_word(tokens, _PLACEMENT_WORDS) or _has(tokens, _PLACEMENT_PHRASES):
            add("placement")
    return claims


def classify_text(text: str, judge: str) -> list[dict]:
    """Every arbitrable claim in a review explanation, sentence by
    sentence, for the case's judge."""
    out: list[dict] = []
    for sentence in re.split(r"[.!?\n]+", text or ""):
        if sentence.strip():
            out.extend(classify(sentence, judge))
    return out


# ---- the settlements --------------------------------------------------------


def _result(outcome: str, reason: str, measurements: dict) -> dict:
    return {"outcome": outcome, "reason": reason, "measurements": measurements}


def _settle_guide(measurements: dict) -> dict:
    iou, box = measurements.get("guide_iou"), measurements.get("guide_box_iou")
    shift = measurements.get("guide_centroid_shift")
    carried = {k: measurements[k] for k in ("guide_iou", "guide_box_iou", "guide_centroid_shift")
               if measurements.get(k) is not None}
    if iou is None or box is None:
        return _result(INDETERMINATE,
                       "the entry carries no guide overlap measurements to settle the claim against",
                       carried)
    # The judge draws its verdict at three lines (check_guide):
    # overlap and box agreement at their floors, and the centroid
    # shift at its ceiling — the pose line. A claim is refuted only
    # when all three stand healthy, and corroborated when any one
    # of them fails, the shift included (issue #2136).
    if iou >= MIN_IOU and box >= MIN_BOX_IOU:
        if shift is None:
            return _result(INDETERMINATE,
                           "the entry carries the guide overlap measurements but no centroid "
                           "reading, so the pose line the judge also draws at cannot be "
                           "settled against",
                           carried)
        if shift <= MAX_CENTROID_SHIFT:
            return _result(REFUTED,
                           f"the guide checker measured the drawing keeping its guide — silhouette "
                           f"overlap {iou:.0%}, box agreement {box:.0%}, centre within {shift:.1%} "
                           f"of the guide's, all inside the lines the judge passes at ({MIN_IOU:.0%} "
                           f"and {MIN_BOX_IOU:.0%}, centre within {MAX_CENTROID_SHIFT:.0%})",
                           carried)
        return _result(CORROBORATED,
                       f"the guide checker measured the drawing's centre {shift:.0%} of the "
                       f"picture away from the guide's — over the {MAX_CENTROID_SHIFT:.0%} line "
                       f"the judge passes at, so the pose has shifted — though silhouette "
                       f"overlap {iou:.0%} and box agreement {box:.0%} stand over their lines",
                       carried)
    return _result(CORROBORATED,
                   f"the guide checker measured the drawing off its guide — silhouette overlap "
                   f"{iou:.0%}, box agreement {box:.0%}, under the lines the judge passes at "
                   f"({MIN_IOU:.0%} and {MIN_BOX_IOU:.0%})",
                   carried)


def _settle_noise(measurements: dict) -> dict:
    before, after = measurements.get("noise_before"), measurements.get("noise_after")
    carried = {k: measurements[k] for k in ("noise_before", "noise_after")
               if measurements.get(k) is not None}
    if before is None or after is None:
        return _result(INDETERMINATE,
                       "the entry carries no noise measurements to settle the claim against",
                       carried)
    if after <= _NOISE_PASS_SHARE * before:
        return _result(REFUTED,
                       f"the denoise judge measured the flat areas at {after} against {before} "
                       f"going in — under the half-the-noise line the judge passes at",
                       carried)
    return _result(CORROBORATED,
                   f"the denoise judge measured the flat areas at {after} against {before} "
                   f"going in — over the half-the-noise line the judge passes at",
                   carried)


def _settle_seam(measurements: dict) -> dict:
    verdict = measurements.get("action_seam_verdict") or measurements.get("seam_verdict")
    worst = measurements.get("action_seam_worst")
    if worst is None:
        worst = measurements.get("seam_worst")
    carried = {}
    if verdict is not None:
        carried["seam_verdict"] = verdict
    if worst is not None:
        carried["seam_worst"] = worst
    if verdict is None:
        return _result(INDETERMINATE,
                       "the entry carries no seam score to settle the claim against",
                       carried)
    if verdict == "seam":
        return _result(CORROBORATED,
                       f"the seam score found a visible seam (worst edge step {worst}× the "
                       f"usual step inside the picture)",
                       carried)
    return _result(REFUTED,
                   f"the seam score read the wrap as {verdict!r} (worst edge step {worst}× "
                   f"the usual step inside the picture) — no visible seam at the line the "
                   f"judge fails at",
                   carried)


def _settle_mask(claim: dict, measurements: dict) -> dict:
    coverage = measurements.get("coverage")
    carried = {k: measurements[k] for k in ("coverage", "width", "height")
               if measurements.get(k) is not None}
    if coverage is None:
        return _result(INDETERMINATE,
                       "the entry carries no mask coverage measurement to settle the claim against",
                       carried)
    tokens = _tokens(claim["text"])
    if _has(tokens, _MASK_WHOLE_PHRASES) and not _has(tokens, _MASK_EMPTY_PHRASES):
        if coverage >= _MASK_WHOLE_SHARE:
            return _result(CORROBORATED,
                           f"the mask judge measured the mask claiming {coverage:.0%} of the "
                           f"picture — at the whole-picture line the judge fails at",
                           carried)
        return _result(REFUTED,
                       f"the mask judge measured the mask claiming {coverage:.0%} of the "
                       f"picture, not the whole of it",
                       carried)
    if coverage <= 0.0:
        return _result(CORROBORATED,
                       "the mask judge measured coverage 0 — the mask is empty",
                       carried)
    return _result(REFUTED,
                   f"the mask judge measured the mask claiming {coverage:.0%} of the picture",
                   carried)


def _settle_mask_placement(measurements: dict) -> dict:
    containment = measurements.get("head_containment")
    head_coverage = measurements.get("head_coverage")
    carried = {k: measurements[k] for k in ("head_iou", "head_containment", "head_coverage")
               if measurements.get(k) is not None}
    if containment is None or head_coverage is None:
        return _result(INDETERMINATE,
                       "the entry carries no head-region read to settle the claim "
                       "against — the mask judge reads placement only against the "
                       "part region the fixture declares",
                       carried)
    line = verdicts_mod.MASK_HEAD_MIN_SHARE
    if containment >= line and head_coverage >= line:
        return _result(REFUTED,
                       f"the mask judge measured the mask on the part it was asked "
                       f"for — {containment:.0%} of the mask lies inside the head "
                       f"region and it covers {head_coverage:.0%} of the head, both "
                       f"over the majority line the judge passes at ({line:.0%})",
                       carried)
    return _result(CORROBORATED,
                   f"the mask judge measured the mask off the part it was asked "
                   f"for — {containment:.0%} of the mask lies inside the head "
                   f"region and it covers {head_coverage:.0%} of the head, one or "
                   f"both under the majority line the judge passes at ({line:.0%})",
                   carried)


def _figure_number(raw, want_reference: bool):
    """One figure reading as floats: the judge records some readings
    bare (the reaches, the red share) and some with their reference
    folded in ("0.152 (reference 0.152)"). Returns the value, plus
    the reference when the reading carries one and it is asked for;
    None when the reading is absent or unreadable."""
    if raw is None:
        return None
    found = re.findall(r"-?\d+(?:\.\d+)?", str(raw))
    if not found:
        return None
    if want_reference:
        if len(found) < 2:
            return None
        return float(found[0]), float(found[1])
    return float(found[0])


def _settle_figure(measurements: dict) -> dict:
    share = _figure_number(measurements.get("figure_share"), True)
    aspect = _figure_number(measurements.get("figure_aspect"), True)
    centre_raw = str(measurements.get("figure_centre") or "")
    centre_nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", centre_raw)]
    reach_high = _figure_number(measurements.get("reach_right_high"), False)
    reach_low = _figure_number(measurements.get("reach_left_low"), False)
    red = _figure_number(measurements.get("cloak_red_share"), False)
    carried = {k: measurements[k] for k in
               ("figure_share", "figure_aspect", "figure_centre", "reach_right_high",
                "reach_left_low", "cloak_red_share")
               if measurements.get(k) is not None}
    if (share is None or aspect is None or len(centre_nums) < 4
            or reach_high is None or reach_low is None or red is None):
        return _result(INDETERMINATE,
                       "the entry carries no complete figure read to settle the "
                       "claim against",
                       carried)
    # The judge's own gates (verdicts.judge_figure): the figure
    # keeps the reference's scale band and build, stands where the
    # reference stands, reaches as the ask names, and carries the
    # cloak's red share.
    failures = []
    if not share[1] * 0.5 <= share[0] <= share[1] * 1.9:
        failures.append(f"the figure takes {share[0]:.3f} of the frame against "
                        f"the reference's {share[1]:.3f} — outside the scale band "
                        f"the judge passes at")
    if abs(aspect[0] - aspect[1]) > 0.18:
        failures.append(f"the figure's proportions read {aspect[0]:.2f} wide-to-tall "
                        f"against the reference's {aspect[1]:.2f} — past the 0.18 "
                        f"line the judge passes at")
    if abs(centre_nums[0] - centre_nums[2]) > 0.13 or abs(centre_nums[1] - centre_nums[3]) > 0.13:
        failures.append("the figure stands somewhere else in the frame than the "
                        "reference — past the 0.13 placement line the judge passes at")
    if reach_high < 0.08:
        failures.append(f"no arm reaches out at shoulder height on the reference's "
                        f"side (reach {reach_high:.3f}, under the 0.08 line the "
                        f"judge passes at) — the raised arm did not survive")
    if not 0.02 <= reach_low <= 0.10:
        failures.append(f"the lowered arm's reach at the waist reads {reach_low:.3f} "
                        f"— outside the 0.02–0.10 band the judge passes at")
    if red < 0.10:
        failures.append(f"the figure's red share reads {red:.3f} — under the 0.10 "
                        f"line the judge passes at, so the cloak is not there")
    if failures:
        return _result(CORROBORATED, "; ".join(failures), carried)
    return _result(REFUTED,
                   "the figure judge measured the redraw keeping its figure — "
                   "scale, build and placement inside the gates it passes at, the "
                   "raised arm reaching, the lowered arm in its band, and the "
                   "cloak's red share over its line",
                   carried)


def _settle_placement(measurements: dict) -> dict:
    iou = measurements.get("placement_box_iou")
    shift = measurements.get("placement_centroid_shift")
    carried = {k: measurements[k] for k in ("placement_box_iou", "placement_centroid_shift")
               if measurements.get(k) is not None}
    if iou is None or shift is None:
        return _result(INDETERMINATE,
                       "the entry carries no seat read to settle the claim "
                       "against — the overlay action's recorded placement "
                       "stands only on its own entries",
                       carried)
    # The guide checker's own lines, the lines its box and centroid
    # reads are judged at wherever they stand: box agreement at its
    # floor, the centre's shift at its ceiling.
    if iou >= MIN_BOX_IOU and shift <= MAX_CENTROID_SHIFT:
        return _result(REFUTED,
                       f"the seat read measured the subject where the overlay "
                       f"action placed it — box agreement {iou:.0%}, centre "
                       f"within {shift:.1%} of the recorded seat, inside the "
                       f"guide checker's lines ({MIN_BOX_IOU:.0%} box agreement, "
                       f"centre within {MAX_CENTROID_SHIFT:.0%})",
                       carried)
    return _result(CORROBORATED,
                   f"the seat read measured the subject off the seat the "
                   f"overlay action recorded — box agreement {iou:.0%}, centre "
                   f"{shift:.1%} away from it, one or both outside the guide "
                   f"checker's lines ({MIN_BOX_IOU:.0%} box agreement, centre "
                   f"within {MAX_CENTROID_SHIFT:.0%})",
                   carried)


def _settle_blank(measurements: dict) -> dict:
    std, elsewhere = measurements.get("brightness_std"), measurements.get("elsewhere_share")
    carried = {k: measurements[k] for k in ("brightness_std", "elsewhere_share")
               if measurements.get(k) is not None}
    if std is None:
        return _result(INDETERMINATE,
                       "the entry carries no brightness reading to settle the claim against",
                       carried)
    # The claim names blankness, so it settles at the judge's blank
    # line alone (issue #2139). The flat line is a different defect
    # with its own problem text: when it alone fails, the reason
    # names it as such rather than letting it back a blank claim.
    if std < verdicts_mod.BLANK_STD:
        reason = (f"the picture judge measured brightness spread {std} — under the blank "
                  f"line the judge fails at ({verdicts_mod.BLANK_STD})")
        if elsewhere is not None and elsewhere < verdicts_mod.FLAT_MIN_ELSEWHERE:
            reason += (f", and {elsewhere:.1%} of pixels off the modal colour — under "
                       f"the flat line too")
        return _result(CORROBORATED, reason, carried)
    if elsewhere is not None and elsewhere < verdicts_mod.FLAT_MIN_ELSEWHERE:
        return _result(REFUTED,
                       f"the picture judge measured brightness spread {std} — over the blank "
                       f"line the judge fails at, so the picture is not blank; its "
                       f"{elsewhere:.1%} of pixels off the modal colour stands under the "
                       f"flat line, a different defect than the blankness claimed",
                       carried)
    if elsewhere is None:
        return _result(REFUTED,
                       f"the picture judge measured brightness spread {std} — over the blank "
                       f"line the judge fails at, so the picture is not blank",
                       carried)
    return _result(REFUTED,
                   f"the picture judge measured brightness spread {std} and {elsewhere:.1%} "
                   f"of pixels off the modal colour — a drawn picture, over the blank and "
                   f"flat lines the judge fails at",
                   carried)


def _settle_colour(measurements: dict, color: bool = True) -> dict:
    saturation = measurements.get("saturation")
    carried = {"saturation": saturation} if saturation is not None else {}
    if not color:
        # The case waives the colour floor (its declaration expects
        # no colour: the output is near-grayscale by design), so its
        # judge draws no grayscale line at all — there is no line
        # for a colour claim to settle against, and settling one at
        # the standing floor would invent the judge's line for a
        # case that never drew it (issue #2137).
        return _result(INDETERMINATE,
                       "the case waives the colour floor — its declaration expects no "
                       "colour, so its judge draws no grayscale line for a colour claim "
                       "to settle against",
                       carried)
    if saturation is None:
        return _result(INDETERMINATE,
                       "the entry carries no saturation measurement to settle the claim against",
                       carried)
    if saturation >= verdicts_mod.SATURATION_FLOOR:
        return _result(REFUTED,
                       f"the picture judge measured mean saturation {saturation} — colour, "
                       f"over the floor the judge fails grayscale at",
                       carried)
    return _result(CORROBORATED,
                   f"the picture judge measured mean saturation {saturation} — under the "
                   f"floor the judge fails grayscale at",
                   carried)


_SETTLERS = {"guide fidelity": _settle_guide, "noise": _settle_noise, "seam": _settle_seam,
             "blank picture": _settle_blank}


def settle(claim: dict, measurements: dict, *, color: bool = True) -> dict:
    """One claim, settled against the entry's measurements: the claim
    plus its outcome, the plain-words reason, and the measurements
    the outcome stands on. `color` is the case's own colour
    expectation — a case that waives the colour floor gives a colour
    claim no judge's line to settle against."""
    if claim["class"] == "mask coverage":
        settled = _settle_mask(claim, measurements)
    elif claim["class"] == "mask placement":
        settled = _settle_mask_placement(measurements)
    elif claim["class"] == "placement":
        settled = _settle_placement(measurements)
    elif claim["class"] == "figure keeping":
        settled = _settle_figure(measurements)
    elif claim["class"] == "colour":
        settled = _settle_colour(measurements, color)
    else:
        settled = _SETTLERS[claim["class"]](measurements)
    return {**claim, **settled}


def arbitrate(judge: str, explanation: str, measurements: dict, *, color: bool = True) -> dict:
    """Settle every arbitrable claim in a failed review's explanation
    against the case's measurements. Returns {"state", "claims"}:
    the state is "contradicted" when every settled claim was refuted,
    "corroborated" when the measurements back every settled claim,
    "mixed" when they split, and "unarbitrated" when no claim could
    be settled — the review named nothing the deterministic layer
    measures, or the entry carries no measurements to settle
    against. A review that named no arbitrable claim at all is
    recorded as one claim-free entry, indeterminate by construction,
    so the record says the review named nothing settleable. The return
    also carries "residue": the explanation's sentences that raised
    no claim — prose naming nothing the deterministic layer
    measures, in the review's own words (issue #2357). As #2357
    first landed, a flag could stand on the residue; the Author's
    ruling of 2026-12-17, composing #2356 and #2357, reversed
    that: the residue records as unsettled and stands no verdict.
    `color` is the case's colour expectation,
    carried to the colour settlement: a waived floor leaves a
    colour claim nothing to settle against."""
    claims: list[dict] = []
    residue: list[str] = []
    for sentence in re.split(r"[.!?\n]+", explanation or ""):
        if not sentence.strip():
            continue
        raised = [settle(claim, measurements, color=color)
                  for claim in classify(sentence, judge)]
        if raised:
            claims.extend(raised)
        else:
            residue.append(" ".join(sentence.split()))
    if not claims:
        claims = [{"class": None, "text": "", "outcome": INDETERMINATE,
                   "reason": "the review answered No but named no claim the case's "
                             "deterministic layer measures",
                   "measurements": {}}]
    settled = [c for c in claims if c["outcome"] != INDETERMINATE]
    if not settled:
        state = "unarbitrated"
    elif all(c["outcome"] == REFUTED for c in settled):
        state = "contradicted"
    elif all(c["outcome"] == CORROBORATED for c in settled):
        state = "corroborated"
    else:
        state = "mixed"
    return {"state": state, "claims": claims, "residue": residue}


# ---- the recorded verdicts (issue #2357) -----------------------------------
#
# Replacement: for the properties named here, the measure is the
# verdict. Each property's read is its settler run claim-free — the
# same lines, the same readings — so the recorded verdict and a
# claim's settlement can never disagree. A property whose readings
# the entry does not carry in full is not recorded: the measure did
# not speak, and the record says so by the property's absence.


def _recorded(property_name: str, settled: dict) -> dict | None:
    if settled["outcome"] == INDETERMINATE:
        return None
    return {"property": property_name,
            "verdict": "fail" if settled["outcome"] == CORROBORATED else "pass",
            "reason": settled["reason"], "measurements": settled["measurements"]}


def _mask_coverage_verdict(measurements: dict) -> dict | None:
    coverage = measurements.get("coverage")
    if coverage is None:
        return None
    carried = {"coverage": coverage}
    if coverage <= 0.0:
        return {"property": "mask coverage", "verdict": "fail",
                "reason": "the mask judge measured coverage 0 — the mask is empty",
                "measurements": carried}
    if coverage >= _MASK_WHOLE_SHARE:
        return {"property": "mask coverage", "verdict": "fail",
                "reason": f"the mask judge measured the mask claiming {coverage:.0%} "
                          f"of the picture — at the whole-picture line the judge "
                          f"fails at",
                "measurements": carried}
    return {"property": "mask coverage", "verdict": "pass",
            "reason": f"the mask judge measured the mask claiming {coverage:.0%} "
                      f"of the picture — a part, not nothing and not everything",
            "measurements": carried}


def _contents_count_verdict(measurements: dict) -> dict | None:
    count = measurements.get("contents_count")
    declared = measurements.get("contents_declared")
    if count is None or declared is None:
        return None
    carried = {"contents_count": count, "contents_declared": declared}
    if count == declared:
        return {"property": "contents count", "verdict": "pass",
                "reason": f"the contents read counted {count} contents — the "
                          f"{declared} the case declares",
                "measurements": carried}
    return {"property": "contents count", "verdict": "fail",
            "reason": f"the contents read counted {count} contents against the "
                      f"{declared} the case declares",
            "measurements": carried}


def _contents_pairing_verdict(measurements: dict) -> dict | None:
    pairs = measurements.get("contents_pairs")
    if pairs is None:
        return None
    missing = measurements.get("contents_missing") or ""
    extra = measurements.get("contents_extra") or ""
    carried = {"contents_pairs": pairs, "contents_missing": missing,
               "contents_extra": extra}
    if not missing and not extra:
        return {"property": "contents pairing", "verdict": "pass",
                "reason": f"the contents read found the declared pairs and no "
                          f"others: {pairs}",
                "measurements": carried}
    parts = []
    if missing:
        parts.append(f"missing {missing}")
    if extra:
        parts.append(f"undeclared {extra}")
    return {"property": "contents pairing", "verdict": "fail",
            "reason": f"the contents read's pairs depart from the declared "
                      f"contents — {'; '.join(parts)} (found: {pairs})",
            "measurements": carried}


def _contents_fill_verdict(measurements: dict) -> dict | None:
    fill = measurements.get("contents_fill")
    if fill is None:
        return None
    unfilled = measurements.get("contents_unfilled") or ""
    carried = {"contents_fill": fill, "contents_unfilled": unfilled}
    if not unfilled:
        return {"property": "contents fill", "verdict": "pass",
                "reason": f"the contents read measured every declared shape "
                          f"filled — the least filled at {fill:.0%} of its "
                          f"shape's filled area, over the line the read "
                          f"fails at",
                "measurements": carried}
    return {"property": "contents fill", "verdict": "fail",
            "reason": f"the contents read measured a declared shape unfilled: "
                      f"{unfilled}",
            "measurements": carried}


def measured_verdicts(judge: str, measurements: dict, *, color: bool = True) -> list[dict]:
    """The recorded verdict for every replaced property the case's
    judge measures, read off the entry's measurements at the judge's
    own lines: [{"property", "verdict", "reason", "measurements"}].
    Stands whether or not a review mentioned the property — this is
    the verdict the VL review no longer gives for these properties.
    A property the entry carries no complete reading for is absent
    from the list, never guessed at."""
    out: list[dict] = []

    def add(property_name: str, settled: dict):
        recorded = _recorded(property_name, settled)
        if recorded is not None:
            out.append(recorded)

    if judge == "guide":
        add("guide fidelity", _settle_guide(measurements))
    elif judge == "denoise":
        add("noise", _settle_noise(measurements))
    elif judge in ("wang", "tile"):
        add("seam", _settle_seam(measurements))
    elif judge == "mask":
        coverage = _mask_coverage_verdict(measurements)
        if coverage is not None:
            out.append(coverage)
        add("mask placement", _settle_mask_placement(measurements))
    elif judge == "figure":
        add("figure keeping", _settle_figure(measurements))
    if judge in _PICTURE_FAMILY:
        add("blank picture", _settle_blank(measurements))
        if color:
            add("colour", _settle_colour(measurements, color))
    if judge == "picture":
        # The seat read stands only on the overlay entries that carry
        # it; on any other picture entry the settler reads nothing and
        # the property records nothing.
        add("placement", _settle_placement(measurements))
    if judge in ("card", "picture", "contents"):
        # The contents read (issue #2340): its measurements stand only
        # on the card entries and the SD reference stills' entries the
        # runner folds them into; on any other entry the reads are
        # absent and the properties record nothing.
        for contents_verdict in (_contents_count_verdict(measurements),
                                 _contents_pairing_verdict(measurements),
                                 _contents_fill_verdict(measurements)):
            if contents_verdict is not None:
                out.append(contents_verdict)
    return out


def claim_disposed(claim: dict, entry_verdict: str | None) -> bool:
    """Whether a settled claim is disposed of by a replaced measure
    (issue #2357): its class is a measured property and the measure
    spoke. A corroborated claim disposes only against a machine-
    failed entry — at the judge's own lines that is the only shape
    it can take, since the same readings drew the entry's verdict;
    a corroborated claim standing on a machine-passed entry would
    break that, so it is treated as not disposed and keeps its
    weight, rather than being silently swallowed."""
    if claim.get("class") is None:
        return False
    if claim.get("outcome") == INDETERMINATE:
        return False
    if claim.get("outcome") == CORROBORATED and entry_verdict != "fail":
        return False
    return True
