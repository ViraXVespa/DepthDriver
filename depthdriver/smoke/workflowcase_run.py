"""Split out of smoke/cases.py (issue #961): the workflow run's shaping — which fixture pictures a case feeds, and the per-workflow adjustments to the run dict. Lifted verbatim out of _workflow_case."""
from __future__ import annotations

from depthdriver.smoke import fixtures
from depthdriver.smoke.caseasks import FRAMES_COUNT, _card_fixture
from depthdriver.smoke.caseprompts_media import SD_REFERENCE_STILLS
from depthdriver.smoke.caseprompts import CARD_SIZED_EDITS, REPAINT_EDITS

def _run_pictures(w: dict, kind: str, inputs: set) -> list[str]:
    # Which fixture pictures the run feeds, by kind: a still is text-only (its
    # base rigging); a multi-ref still gets the three references its ask
    # names; an edit works on the card; a multi-view mesh gets a
    # genuinely different view per slot it declares (front, left, back,
    # right — the same figure drawn four ways, never one view four times);
    # a refine also gets a mesh of the same figure its picture shows; a
    # video gets the silhouette as its first frame, the way production's
    # video path feeds a subject's picture.
    pictures: list[str] = []
    if kind in ("edit", "review"):
        pictures = ["card"]
    elif kind == "multi-ref-still":
        # Three references, in slot order: the silhouette (DD:image),
        # the card (DD:image2) and the guide (DD:image3) — the ask above
        # enumerates all three. Production panel generation feeds cast
        # subject pictures into every slot the graph wires; the case
        # now exercises the third slot too, instead of leaving it empty
        # the way it did when the graph first took the wiring.
        pictures = ["silhouette", "card", "guide"]
    elif kind == "denoise":
        # The noised card, never the clean one: denoising a clean picture
        # proves almost nothing. The judge compares the flat areas' noise
        # before and after (see the `denoise` judge in runner.py).
        pictures = ["noised_card"]
    elif kind == "inpaint":
        pictures = ["card"]
    elif kind == "frames":
        pictures = ["guide"]
    elif kind == "wang-tile":
        pictures = ["grass", "stone"]
    elif kind == "mesh":
        pictures = (["view_front", "view_left", "view_back", "view_right"]
                    if "image4" in inputs else ["silhouette"])
    elif kind == "refine":
        pictures = ["silhouette"]
    elif kind == "video":
        pictures = ["silhouette"]
    elif kind == "segment":
        pictures = ["silhouette"]
    elif kind == "pose":
        pictures = ["silhouette"] if "image" in inputs else []
    elif kind == "depth":
        # The silhouette: one solid figure on a flat ground, whose
        # depth reading is known before the model runs — the figure
        # nearer than its ground. That known reading is the case's
        # whole ground (see the `depth` judge in verdicts.py).
        pictures = ["silhouette"]
    return pictures

def _adjust_run(w: dict, kind: str, run: dict, inputs: set) -> None:
    if w["id"] in REPAINT_EDITS:
        # A repaint case feeds the card at the model's working size and
        # carries the card judge's expectation: the card's own region
        # colours, from the fixture the case feeds — so a card change
        # re-proves the case, the way the review case's words do.
        run["pictures"] = [_card_fixture(w)]
        run["expect"] = {"regions": dict(fixtures.CARD_REGION_COLOURS)}
        if "image2" in inputs:
            # The row's second slot is its IPAdapter steering picture —
            # the catalog note's promise ("a second picture can steer
            # the repaint through IPAdapter, the way the still takes a
            # reference"). The stills steer by the card, so the edit
            # case feeds the card there too: the adapter chain runs
            # instead of being spliced out of the graph for want of a
            # picture. Until issue #1077 the slot went unfed on every
            # run, so the advertised steering had no case. A repaint
            # row declaring no second slot (sd3-edit) feeds none.
            run["pictures"] = [_card_fixture(w), _card_fixture(w)]
    if w["id"] in CARD_SIZED_EDITS:
        # A straight edit must come back at the size it was fed (issue
        # #694): the card goes in at the family's working size — the
        # repaint family's arrangement, for the same reason. Input and
        # output dimensions are then the same fact, and the picture
        # judge compares a change, not a resample. The pooled rows draw
        # the card at their recorded pool; the Qwen rows record none
        # (their size is their reference's, not a latent's), and their
        # encoder's working size is the same 1024.
        run["pictures"] = [_card_fixture(w) if w.get("native_px") else "card1024"]
        # The card judge's expectation, from the ask itself: the card
        # with the circle yellow and every other region the card's own
        # colour — the unchanged card fails it, which is the point
        # (issue #1068).
        run["expect"] = {"regions": {**fixtures.CARD_REGION_COLOURS,
                                     "circle": "yellow"},
                         "changed": "circle"}
    if w["id"] == "flux3-klein-edit":
        # The extra reference slots the catalog row declares (DD:image2
        # to DD:image4) are fed one distinct fixture each — the
        # multi-ref vocabulary: the figure's silhouette, its guide
        # render and its profile — so the ReferenceMultiLatent slots
        # the row advertises are exercised instead of being dropped at
        # run time for want of a picture (issue #1077). A slot the row
        # does not declare is not fed.
        extras = {"image2": "silhouette", "image3": "guide", "image4": "view_left"}
        run["pictures"] = run["pictures"] + [name for slot, name in extras.items()
                                             if slot in inputs]
    if w["id"] == "krea2-turbo-edit":
        # A reference generation: its reference is a subject picture —
        # the silhouette — the input its production work starts from,
        # not the flat card its mechanism cannot hold.
        run["pictures"] = ["silhouette"]
    if w["id"] == "zimage-turbo":
        # A composition control: its reference is the silhouette — the
        # pose and placement the Fun ControlNet holds the generation
        # to — so the case feeds it even though the kind is still.
        run["pictures"] = ["silhouette"]
    if w["id"] in SD_REFERENCE_STILLS:
        # A reference-steered still: its reference is the test card —
        # the flat shapes and colours the IPAdapter chain steers the
        # generation toward — so the case feeds it even though the
        # kind is still.
        run["pictures"] = ["card"]
    if kind == "review":
        # The review judge's expectation: the words a correct answer to
        # REVIEW_ASK names, from the card fixture the case feeds. Part of
        # the definition, so a card change re-proves the case.
        run["expect"] = {"shapes": list(fixtures.CARD_SHAPES),
                         "colours": list(fixtures.CARD_COLOURS)}
    if kind == "denoise":
        # The noise level the case feeds, from the fixture: part of the
        # definition, so retuning the noise re-proves the case.
        run["expect"] = {"noise_sigma": fixtures.NOISE_SIGMA}
    if w["id"] == "frames-2d":
        # The strip-shaped guide: the workflow's one control image spans
        # the whole strip, so the case feeds the guide laid out once per
        # frame cell (the guide_strip fixture) — a single square guide
        # fed whole stands stretched across the strip and no frame cell
        # is conditioned on the pose the frames judge reads it against
        # (issue #3235). The judge's material stays the guide fixture
        # itself, which the case derivation adds beside the fed strip.
        run["pictures"] = ["guide_strip"]
        run["frames"] = FRAMES_COUNT
    if w["id"] == "sd15-pose-frames":
        # The reference and the OpenPose map, in slot order.
        run["pictures"] = ["silhouette", "guide"]
