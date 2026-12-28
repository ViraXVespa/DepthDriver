"""Split out of smoke/cases.py (issue #961): the per-workflow scenarios — the plain-words statements for the workflows whose kind's scenario would misjudge them."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import (_REPAINT_SCENARIO,
                                             _REPAINT_STEERED_SCENARIO)
from depthdriver.smoke.casescenarios_workflow_pose import _WORKFLOW_SCENARIO_POSE

_WORKFLOW_SCENARIO = {
    # The FLUX 3 Klein workflows expand the ask with the model's own
    # prompt upsampler before the encoder sees it (the upsampler is saved
    # in the graph, as BFL's templates ship it), so the result answers
    # the expansion of the words below, not their exact wording — the
    # scenarios say so, so the review does not mark added detail the
    # upsampler was asked to invent as a failure of the ask.
    "flux3-klein": ("A text-to-picture generation test: the setup was given the prompt "
                    "below, and its built-in prompt upsampler expanded that prompt into a "
                    "fuller scene description before the picture was generated. A successful "
                    "result is one clear picture showing what the prompt names — the object, "
                    "its colour and material, the count, and the setting — with the "
                    "upsampler's added detail filling the scene out, and nothing in the "
                    "picture contradicting what the prompt names."),
    "flux3-klein-edit": ("A picture-editing test: the setup was given the attached test card "
                         "— a red square, a blue circle, a yellow triangle and a purple "
                         "rectangle on a green background — and the instruction below. Three "
                         "more pictures ride in the setup's extra reference slots: the "
                         "figure's silhouette, its guide render and its profile, "
                         "conditioning the redraw through its reference latents. This "
                         "setup redraws from the card as a reference rather than editing its "
                         "pixels, and its prompt upsampler first expands the instruction into "
                         "a description of the target card. A successful result is the same "
                         "card with exactly the one named change made and everything else "
                         "recognisably unchanged — same shapes, same colours, same places — "
                         "allowing for a redrawn hand."),
    # The repaint-shaped edit workflows (PR #213) describe their target
    # instead of instructing, so the editing scenario would misjudge them.
    "sdxl-edit": _REPAINT_STEERED_SCENARIO,
    "sd15-edit": _REPAINT_STEERED_SCENARIO,
    "sd3-edit": _REPAINT_SCENARIO,
    "ssd-1b-edit": _REPAINT_SCENARIO,
    # The SD stills' reference cases: the card rides along as an
    # IPAdapter reference, so the generic still scenario ("given only
    # the prompt") would misjudge them.
    "sdxl": ("A reference-steered generation test: the setup was given the prompt "
             "below and the attached test card — a red square, a blue circle, a "
             "yellow triangle and a purple rectangle on a green background — as a "
             "reference picture, fed through IPAdapter so the result follows the "
             "reference. A successful result is a flat picture of those shapes in "
             "those colours on the green background, visibly in the reference's "
             "flat, bold manner, with nothing extra in the picture."),
    "sd15": ("A reference-steered generation test: the setup was given the prompt "
             "below and the attached test card — a red square, a blue circle, a "
             "yellow triangle and a purple rectangle on a green background — as a "
             "reference picture, fed through IPAdapter so the result follows the "
             "reference. A successful result is a flat picture of those shapes in "
             "those colours on the green background, visibly in the reference's "
             "flat, bold manner, with nothing extra in the picture."),
    "sdxl-turbo": ("A reference-steered generation test: the setup was given the prompt "
             "below and the attached test card — a red square, a blue circle, a "
             "yellow triangle and a purple rectangle on a green background — as a "
             "reference picture, fed through IPAdapter so the result follows the "
             "reference. A successful result is a flat picture of those shapes in "
             "those colours on the green background, visibly in the reference's "
             "flat, bold manner, with nothing extra in the picture."),
    # Krea's edit is a reference generation, not an instruction edit:
    # the edit kind's scenario (the test card, one named change, the
    # rest unchanged) describes neither its input nor its ask, so it
    # carries its own — the same preservation its prompt demands.
    "krea2-turbo-edit": ("A reference-generation test: the setup was given the attached "
                         "silhouette — a solid standing figure on a plain magenta "
                         "background, one arm raised and the other lowered — and the "
                         "prompt below. This setup generates a fresh picture from the "
                         "reference rather than editing its pixels. A successful result "
                         "is that same figure, unchanged in pose, proportions and "
                         "placement, wearing a long red cloak — full body, facing the "
                         "camera, on a plain magenta background, in flat colours with "
                         "a clean silhouette, and nothing extra in the picture."),
    "guide-redraw": ("A guide-redraw test: the setup was given the attached guide — a flat "
                     "silhouette of a standing figure, one arm raised and one arm lowered — "
                     "and the description below. A successful result is a finished drawing "
                     "of that figure in that pose, facing the camera, full body, keeping "
                     "the guide's outline and proportions."),
    "zimage-turbo": ("A composition-control test: the setup was given the attached "
                     "silhouette — a flat figure, one arm raised and one arm lowered — "
                     "as a control picture, and the description below. The control "
                     "holds the generation to the silhouette's pose and placement. A "
                     "successful result is a finished drawing of that figure in that "
                     "pose, facing the camera, full body, on a plain background."),
    "frames-2d": ("An animation-strip test: the setup was given the attached guide — a flat "
                  "silhouette of a standing figure — and asked for one horizontal strip of "
                  "4 frames of the same figure, as the prompt below says. A successful result "
                  "is that strip: the same figure at the same size and in the same position "
                  "in every frame, evenly spaced, on a plain background."),
    # The review workflow's own case (issue #1076): its judge reads the
    # model's text answer, so the standard the answer is held to is
    # stated here, case-facing — the sweep found it stated nowhere.
    "qwen3-vl-int8": ("A picture-reading test: the setup was given the attached test "
                      "card — a red square, a blue circle, a yellow triangle and a "
                      "purple rectangle on a green background — and asked, in the "
                      "prompt below, which shapes and colours it shows. The result "
                      "is the model's one-sentence answer. A successful result is "
                      "an answer that names the four shapes each with its own "
                      "colour — the red square, the blue circle, the yellow "
                      "triangle, the purple rectangle — pairing every shape with "
                      "the colour it actually has; an answer that names shapes "
                      "and colours without pairing them, or pairs any shape with "
                      "another shape's colour, has not read the card."),
    # The segmentation foundation case (issue #1076): the sweep found
    # it reviewed against the generic scenario instead of a written
    # standard of its own.
    "birefnet-v2": ("A background-removal test: the setup was given the attached silhouette "
                    "— a solid standing figure on a plain magenta background. A successful "
                    "result is a mask whose white region covers that whole figure, in the "
                    "same place and shape, and whose ground is black."),
    "sam3-segment": ("A segmentation test: the setup was given the attached silhouette "
                     "— a solid standing figure on a plain magenta background — and "
                     "the words below, naming the part to cut out: the head. A "
                     "successful result is a mask covering exactly that part of "
                     "the figure — its head, the topmost part — and nothing else: "
                     "not the whole figure, not the ground, and not a different "
                     "part."),
    # The depth case (issue #1062): its judge is deterministic and
    # reads the map against the fed picture itself; the scenario
    # stands written for the record, in the segmentation case's form.
    "moge-depth": ("A depth test: the setup was given the attached silhouette "
                   "— a solid standing figure on a plain magenta background. "
                   "A successful result is a depth map of that picture, at "
                   "the picture's own size, reading the figure nearer than "
                   "its ground — near bright, far dark — not a flat field, "
                   "not the depth inverted, and not some other picture's "
                   "depth."),
}
_WORKFLOW_SCENARIO.update(_WORKFLOW_SCENARIO_POSE)
