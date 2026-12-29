"""Split out of smoke/cases.py (issue #961): what each workflow kind's case is testing, in plain words — the per-kind scenarios the VL review judges against."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import _CLAY_VIEWS_NOTE

_KIND_SCENARIO = {
    "still": ("A text-to-picture generation test: the setup was given only the prompt "
              "below and had to produce the picture it describes. A successful result "
              "is one clear picture showing exactly what the prompt names — the object, "
              "its colour and material, the count, and the setting — with nothing extra "
              "in the picture."),
    "multi-ref-still": ("A multi-reference generation test: the setup was given the prompt "
                        "below and three reference pictures — the silhouette (a solid "
                        "standing figure on a magenta ground), the card (four flat "
                        "shapes), and the guide (the same figure drawn dark on a clear "
                        "ground) — and had to produce the picture the prompt describes from "
                        "them. A successful result is one clear picture showing the figure "
                        "with the four named shapes arranged around it, the figure keeping "
                        "the third reference's — the guide's — outline and pose, with "
                        "nothing extra in the picture."),
    "edit": ("A picture-editing test: the setup was given the attached test card — a red "
             "square, a blue circle, a yellow triangle and a purple rectangle on a green "
             "background — and the instruction below. A successful result is the same "
             "card with exactly the one named change made and everything else unchanged: "
             "same shapes, same colours, same places."),
    "inpaint": ("A masked-fill test: the setup was given the attached test card with a "
                "disc masked over its centre — the disc overlaps the shapes around the "
                "centre — and the instruction below. A successful result is the masked "
                "area filled with the plain green background, everything the mask "
                "covered gone, everything outside the mask unchanged, and nothing new "
                "added."),
    "denoise": ("A denoising test: the setup was given the attached test card and had to "
                "clean it; the workflow takes no text prompt. A successful result is the "
                "same card — the same shapes in the same places with the same colours — "
                "clean and sharp, with nothing redrawn, moved or recoloured."),
    "tile": ("A seamless-texture test: the setup was asked for the texture named in the "
             "prompt below, filling the whole frame. A successful result is that "
             "material, edge to edge, even and clean — no object, no border, and no "
             "visible seam, streak or defect."),
    "wang-tile": ("A tile-blend test: the setup was given two material pictures (a grass "
                  "picture and a stone picture) and a mask, and asked to blend them into "
                  "one seamless transition, as the prompt below says. A successful result "
                  "is one picture where the two surfaces meet in a soft, gradual join — "
                  "no hard edge, no objects, and no leftover mask shape."),
    "frames": ("A guide-based drawing test: the setup was given the attached guide — a "
               "flat silhouette of a standing figure — and the description below. A "
               "successful result is a finished drawing of that figure in that pose, "
               "keeping the guide's outline and proportions."),
    "mesh": ("A 3D mesh generation test: the setup was given the attached reference "
             "media and asked to build a three-dimensional body of the subject it "
             "shows. The attached results are that body drawn in plain grey clay "
             "from the front three-quarter and from five sides — front, left, right, back and above — with no colour or "
             "texture, because what is being judged is the body's shape. "
             + _CLAY_VIEWS_NOTE +
             " A successful result is one coherent solid body whose shape matches the "
             "subject in the reference — the same overall form and proportions — "
             "complete, with no missing parts, no extra bodies, and no collapsed, "
             "melted or paper-thin geometry."),
    "refine": ("A 3D mesh refinement test: the setup was given the attached reference "
               "media and an existing three-dimensional body of its subject, and "
               "asked to refine that body. The attached results are the refined "
               "body drawn in plain grey clay from the front three-quarter and "
               "from five sides — front, left, right, back "
               "and above — with no colour or texture, because what is being "
               "judged is the body's shape. "
               + _CLAY_VIEWS_NOTE +
               " A successful result is one coherent "
               "solid body whose shape matches the subject in the reference — "
               "the same overall form and proportions — with a clean, even "
               "surface, no dents, lumps or ragged patches on the body shown, "
               "complete, with no missing "
               "parts, no extra bodies, and no collapsed, melted or paper-thin "
               "geometry."),
    "video": ("A video generation test: the setup was given the attached first frame "
              "and the prompt below, and asked to make a short clip of that subject "
              "in motion. The attached results are frames sampled from across the "
              "finished clip, picked to span its movement rather than cluster on a "
              "still stretch. A successful result shows the first frame's subject "
              "performing the motion the prompt names, staying centred and whole "
              "in every sampled frame — no morphing into a different subject, no "
              "melted or broken frames, no blank frames."),
    "pose": ("A pose-map test: the setup was given the attached picture, or an "
             "OpenPose frame, and had to save the skeleton on black. A successful "
             "result is a colored OpenPose skeleton on a black ground, at the "
             "asked size — not a blank field, not a photograph, and not a "
             "skeleton drawn in some other limb order."),
    "audio": ("A sound generation test: the setup was given the prompt below and asked "
              "to make the sound it names. The result cannot be listened to here, "
              "so the attached picture draws it: the top half is the sound's "
              "waveform — how loud it is over time, drawn on a decibel scale so "
              "even a quiet sound shows its full shape; judge how much of its "
              "length is filled, not how tall the waveform stands — and the "
              "bottom half its "
              "spectrogram, its pitch content over time with low pitches at the "
              "bottom. A successful result is a sound that is really there — not "
              "silence, not a flat clipped block of noise, not a stub — with a "
              "shape plausible for the named sound: it begins, sounds, and ends "
              "within its length. Whether it truly sounds like the named thing "
              "cannot be judged from this picture."),
}
