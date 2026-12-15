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
judge's share of the picture), and the picture judge's own
blank/flat/colour gates. Each claim is settled against the
measurements standing in the case's entry, at the judge's own
lines — the lines the verdict itself was drawn at; no second set is
invented here — and ends corroborated, refuted or indeterminate
(the mesh module's words), with the measurements behind the outcome.

What a claim cannot reach, arbitration does not touch: a mask's
placement is not measured (the mask judge says so in its
notProven), so a placement claim raises no claim here, and a
picture's content — what it shows, whether an element belongs — is
not a measurement either. The flag text always stands: arbitration
changes a flag's standing, never its words. The review record
carries the arbitration, and the flag note carries each settled
claim's measurement beside it (smoke/review.py wires both).
"""
from __future__ import annotations

import re

from depthdriver.imaging.guidecheck import MAX_CENTROID_SHIFT, MIN_BOX_IOU, MIN_IOU
from depthdriver.mesh.corroborate import CORROBORATED, INDETERMINATE, REFUTED

from . import verdicts as verdicts_mod

__all__ = ["CORROBORATED", "INDETERMINATE", "REFUTED", "arbitrate", "classify", "settle"]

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

_BLANK_PHRASES = ("blank", "black screen", "completely black", "all black",
                  "nothing in the picture", "nothing in the image", "no content",
                  "empty frame", "blank canvas", "blank image", "blank picture")
_COLOUR_WORDS = ("grayscale", "greyscale", "monochrome", "colourless", "colorless")
_COLOUR_PHRASES = ("black and white", "no colour", "no color")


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
    elif judge == "picture":
        if _has(tokens, _BLANK_PHRASES):
            add("blank picture")
        if _any_word(tokens, _COLOUR_WORDS) or _has(tokens, _COLOUR_PHRASES):
            add("colour")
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
    so the record says why the flag stands unarbitrated. `color` is
    the case's colour expectation, carried to the colour settlement:
    a waived floor leaves a colour claim nothing to settle against."""
    claims = [settle(claim, measurements, color=color)
              for claim in classify_text(explanation, judge)]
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
    return {"state": state, "claims": claims}
