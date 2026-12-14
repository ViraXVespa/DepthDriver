"""Split out of smoke/cases.py (issue #961): the scenarios the VL review judges against — the generic scenario, the clay-views note, the repaint scenarios, and the scenario's fingerprint part (issue #935)."""
from __future__ import annotations

from depthdriver.smoke.casecore import _hash

# ---- what each case is testing, in plain words -----------------------------------
# The VL review follow-up (smoke/review.py) judges a kept result the way
# a person would, and it can only judge against a statement of what the
# test was — the case labels alone are too thin ("Change a picture (Qwen
# Image)" says nothing about what success looks like). So every case
# whose output the review step judges carries a scenario: a few plain
# sentences naming what the setup was given, what it was asked to do,
# and what a successful result shows. The words live here, as data,
# beside the asks they sit next to. They are review material, not run
# material — and because the review renders its verdict against
# them, they are part of the fingerprint of every case the review
# reads (issue #935): rewording a scenario stales the runs whose
# reviews were rendered against the old words. Until #935 they were
# deliberately excluded, and judging could change invisibly under
# identical-looking state; the exclusion is reversed, and recorded
# here where it stood. Kinds whose output is not
# a picture (mesh, refine, video, audio) are judged through pictures
# the review step makes of them — clay renders, sampled frames, the
# drawn sound — so their scenarios say what those pictures show and
# what they cannot. Only the review case's own text answer gets none:
# the review step skips it, plainly, so it needs nothing to judge
# against. A case with no words of its own falls back to the generic
# scenario — honest, if thin.

GENERIC_SCENARIO = ("A content generation test: the setup was given the prompt below "
                    "and the attached reference media, if any. A successful result "
                    "does the work the prompt asks for, looks correct for that work, "
                    "and shows no generation errors.")

# What the clay views of one body do and do not show, said once for
# every mesh-judged scenario (the mesh and refine kinds below, the
# body, smooth and edit actions further down). The live mesh reviews
# (issue #709) misread the sheets in three set ways the scenarios
# never preempted: the four panels taken for four separate results;
# one view judged as a whole picture (the view from above faulted
# for showing no face, a side view for an arm lying along the body);
# and the clay faulted for detail it never carries (faces,
# features). The note answers all three in the scenario's own place,
# beside the words that name the views.
_CLAY_VIEWS_NOTE = (
    "The result panels are drawings of ONE single body — the first shows it "
    "from the front three-quarter, and the rest show the same body from the "
    "front, the left, the right, the back and above — not separate "
    "results, so judge the one body across the panels together. Every panel "
    "is drawn centred on the same point of the body and at the same scale, "
    "so a part's size in one panel is its size in every panel. Each view "
    "shows only what its side shows: from above you see the top of the head as a "
    "round shape with the shoulders and the body's edges around it, never a "
    "face; from the side, a limb lying along the body merges into its outline; "
    "and a part that appears in several views is one part seen more than once, "
    "not a duplicate and not an inconsistency. But a part that no view shows "
    "at all — no top of the head from above, no head outline in the front, "
    "the back or either side — is not merged, foreshortened or out of frame: "
    "it is missing, and a missing part is a defect. How long a part looks changes "
    "with the view: from above, an arm held out to the side shows its full "
    "length while an arm hanging down shows only its top end, and in the front "
    "and back views a hanging arm lies against the torso and reads narrower "
    "than an arm held out. Judge the body against the reference's pose, "
    "differences included: if the reference figure holds one arm out and the "
    "other down, the body is meant to do the same, and that difference is the "
    "pose done right, not a misalignment. The clay is shape only — it has no "
    "face, no features, no colour and no surface detail, and none of those are "
    "missing: they are not part of what is being judged.")

_REPAINT_SCENARIO = ("A repaint test: the setup was given the attached test card and a "
                     "description of the card it should come back as — flat shapes on a "
                     "green background: a red square, a blue circle, a yellow triangle "
                     "and a purple rectangle. These workflows repaint toward a "
                     "description rather than following an edit instruction, so the "
                     "test asks for the described card itself. A successful result is "
                     "that card: the four named shapes in their named colours on the "
                     "green background, flat and clean, with nothing extra in the "
                     "picture.")

# The steered repaint rows (sdxl-edit, sd15-edit): the same card rides
# in the second picture slot too, steering the repaint through
# IPAdapter — the feed the catalog note promises and the case now makes
# (issue #1077). sd3-edit declares no second slot and keeps the
# unsteered text above.
_REPAINT_STEERED_SCENARIO = ("A repaint test: the setup was given the attached test card and a "
                     "description of the card it should come back as — flat shapes on a "
                     "green background: a red square, a blue circle, a yellow triangle "
                     "and a purple rectangle. The same card is attached a second time, "
                     "in the second picture slot, steering the repaint through "
                     "IPAdapter — the way the SD stills take the card as their "
                     "reference picture. These workflows repaint toward a "
                     "description rather than following an edit instruction, so the "
                     "test asks for the described card itself. A successful result is "
                     "that card: the four named shapes in their named colours on the "
                     "green background, flat and clean, with nothing extra in the "
                     "picture.")


def _scenario_part(judge: str, scenario: str) -> str | None:
    """The scenario component of a case's fingerprint (issue #935):
    the words the VL review judges the case's kept result against,
    hashed from the words themselves — the case's own scenario, or
    the generic scenario the review falls back to, exactly the text
    review.assemble_prompt fills its template with. Only a case the
    review reads carries the component, so a rewording stales
    exactly the cases whose standing reviews were rendered against
    the old words, and a case the review never reads keeps the
    fingerprint it already had."""
    from depthdriver.smoke import review

    if judge not in review.REVIEWABLE_JUDGES:
        return None
    return _hash(scenario or GENERIC_SCENARIO)
