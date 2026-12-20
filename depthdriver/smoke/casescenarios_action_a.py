"""Split out of smoke/cases.py (issue #961): entries 'generate' to 'sheet' of the _ACTION_SCENARIO table (split by entries for the file cap; the aggregator in casescenarios_action.py merges the parts)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import _CLAY_VIEWS_NOTE

_ACTION_SCENARIO_A = {
    "generate": ("A studio generation test: the generate action was asked, through a "
                 "subject's recipe, for the picture the prompt below describes. A "
                 "successful result is one clear picture showing exactly that — the "
                 "named object with its stated shape and material, on a plain "
                 "background, with nothing extra in the picture."),
    "icon": ("An inventory-icon test: the icon action made a small icon of the subject "
             "the prompt below describes. A successful result is that one object, "
             "centred and readable at small size, on a plain ground, with nothing "
             "else in the picture."),
    "tile": ("A seamless-tile test through the studio's tile action: it generated the "
             "material named in the prompt below and made it seamless. A successful "
             "result is that material filling the whole picture, even and clean, "
             "with no visible seam, streak or defect, and no object or border."),
    "wang": ("A Wang-tileset test through the studio's wang action: it made two "
             "materials and built a corner tileset joining them. The attached results "
             "are the tileset sheet and its preview. A successful result shows two "
             "clearly different materials with clean, coherent transitions where "
             "they meet — no blur, no mixed-up patches, no broken tiles."),
    "variant": ("A variant test through the studio's variant action: it was given a "
                "flat test card — a red square, a blue circle, a yellow triangle and "
                "a purple rectangle on a green background — and asked for the colour "
                "change the prompt below names. A successful result is that same "
                "card with exactly that change made and nothing else altered."),
    "flatanim": ("A flat-animation test: the flatanim action made a strip of frames of "
                 "the effect the prompt below names, from an approved picture of it. "
                 "A successful result is one horizontal strip of frames of that same "
                 "effect, consistent from frame to frame, on a plain background."),
    "film": ("A panel-film test: the setup made the arrival panel's "
             "picture — a stone gatehouse at dawn, the road empty, mist "
             "lying on the fields — and approved it, and the film action "
             "made that panel's clip from the approved picture. A "
             "successful result is a short clip of that same scene, the "
             "gatehouse at dawn with the mist on the fields, in motion — "
             "the scene the panel's words describe, and nothing the "
             "panel does not name."),
    "i2v": ("A video-seed test: the i2v action prepared the first frame for a clip "
            "from an approved picture of the subject. A successful result is a clear "
            "picture of that subject, framed for the clip, with the subject's "
            "identity and pose unchanged."),
    "preview": ("A before-and-after preview test: the preview action paired two "
                "approved pictures of one subject into a single sheet — the older "
                "one captioned Before on the left, the newer one captioned After "
                "on the right. A successful result is exactly that: both pictures "
                "side by side in one sheet under their captions, each clear and "
                "complete, with nothing else in the picture."),
    "body": ("A studio body-building test: the body action built a three-dimensional "
             "body for a subject from its approved picture, the attached reference. "
             "The attached results are that body drawn in plain grey clay from the "
             "front three-quarter and from five "
             "sides — front, left, right, back and above — with no colour or texture, "
             "because what is being judged is the body's shape. "
             + _CLAY_VIEWS_NOTE +
             " A successful result "
             "is one coherent solid body matching the reference subject's form and "
             "proportions, complete, with no missing parts, no extra bodies, and no "
             "collapsed or melted geometry."),
    "smooth": ("A studio mesh-smoothing test: the smooth action made the "
               "subject's view pictures from its recipe — the front picture "
               "is the attached reference — tuned them against the subject's "
               "declared proportion gates, and built a three-dimensional "
               "body from the front picture. The attached "
               "results are that body drawn in plain grey clay from the "
               "front three-quarter and from five "
               "sides — front, left, right, back and above — with no colour or texture, "
               "because what is being judged is the body's shape. "
               + _CLAY_VIEWS_NOTE +
               " A successful "
               "result is one coherent solid body of the figure the front "
               "picture shows — its form and proportions kept from that "
               "picture, its surface clean and even — complete, with no "
               "missing parts, no extra bodies, and nothing melted away, "
               "pinched or collapsed."),
    "sound": ("A studio sound test: the sound action was asked, through a subject's "
              "recipe, for the sound the prompt below names. The result cannot be "
              "listened to here, so the attached picture draws it: the top half is "
              "the sound's waveform — how loud it is over time, drawn on a "
              "decibel scale so even a quiet sound shows its full shape; judge "
              "how much of its length is filled, not how tall the waveform "
              "stands — and the bottom "
              "half its spectrogram, its pitch content over time with low pitches "
              "at the bottom. A successful result is a sound that is really there "
              "— not silence, not a flat clipped block of noise, not a stub — with "
              "a shape plausible for the named sound. Whether it truly sounds like "
              "the named thing cannot be judged from this picture."),
    "animate": ("A studio animation test: the animate action rendered a walk clip of "
                "the block mannequin — the plain clay figure a subject without a "
                "posed model of its own is animated with — and the attached results "
                "are the clip's per-facing sheets, each a strip of the clip's frames "
                "in order. A successful result is that figure, whole and the same "
                "in every frame, mid-stride in the walking frames, on a plain "
                "background. The figure is untextured clay, so flat pale colour is "
                "correct here, not a defect."),
    "keyframes": ("A keyframe-picking test: the keyframes action picked three "
                  "reference frames of a walk clip — the first, a middle one and "
                  "the one most different from the first. The attached results are "
                  "the picked frames. A successful result shows the block "
                  "mannequin — the plain clay figure a subject without a posed "
                  "model is animated with — whole in each frame, in clearly "
                  "different walk poses across the three. The figure is "
                  "untextured clay, so flat pale colour is correct here."),
    "sheet": ("A sprite-sheet packing test: the sheet action packed an approved "
              "walk clip's frames into one sheet for the game. The attached result "
              "is that sheet: a grid of frames of the block mannequin — the plain "
              "clay figure a subject without a posed model is animated with — "
              "walking in place, in order. A successful result is that grid, "
              "every cell holding the whole figure at the same size, no cell "
              "empty, doubled or cut off. The figure is untextured clay, so "
              "flat pale colour is correct here."),
}
