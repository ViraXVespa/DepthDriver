"""Split out of smoke/cases.py (issue #961): entries 'outline' to 'preview-run' of the _ACTION_PURPOSE table (split by entries for the file cap; the aggregator in casepurposes_action.py merges the parts)."""
from __future__ import annotations



_ACTION_PURPOSE_B = {
    "outline": ("This case proves the outline operation draws its derived "
                "outline ring — the picture's dominant saturated hue, made "
                "very dark — around the guide fixture's figure. It is "
                "wrong when the ring's colour is not the derived one, or "
                "the ring is missing or broken."),
    "shade-steps": ("This case proves shade-steps emits one darker and one "
                    "lighter step per colour the picture uses, and makes "
                    "the lighter-step picture: it feeds the tones fixture. "
                    "It is wrong when a colour's step is missing, or a "
                    "step is not a step of its colour."),
    "normal-map": ("This case proves normal-map derives a normal map from "
                   "the picture itself — the guide fixture — so 2D lights "
                   "can shade it. It is wrong when the map does not follow "
                   "the picture's own shapes, or is not a normal map of "
                   "this picture at all."),
    "material-maps": ("This case proves material-maps derives the normal "
                      "map's companions from the picture itself — a height "
                      "map, a roughness map and an emissive map — plus a "
                      "lit preview of the sprite, from the guide fixture. "
                      "It is wrong when a companion does not follow the "
                      "picture, or the preview does not light it."),
    "correct": ("This case proves correct turns what a check missed into "
                "prompt changes: the seeded review names the starter "
                "checks' magenta miss on the isolated role, and the case "
                "holds the patched copy of the saved workflow to the "
                "gains — the flat magenta background in the prompt, the "
                "scenery words in the negative. It is wrong when either "
                "gain is missing from the patched copy."),
    "proportion": ("This case proves proportion measures a picture against "
                   "the gates the case itself declares — the silhouette "
                   "fixture against the head and aspect ranges in its "
                   "data — and reports the measures faithfully. It is "
                   "wrong when the reported measures are not the "
                   "silhouette's, or a gate is applied that the case did "
                   "not declare."),
    "animate": ("This case proves animate renders the walk clip of the "
                "block mannequin — the plain clay figure a subject without "
                "a posed model is animated with — for every facing. It is "
                "wrong when a facing's figure breaks, changes between "
                "frames, or a facing is missing."),
    "keyframes": ("This case proves keyframes picks the three reference "
                  "frames it promises from a walk clip — the first, a "
                  "middle one, and the one most different from the first — "
                  "reading the clip the setup's animate run of the same "
                  "name left on disk. It is wrong when a picked frame is "
                  "not from that clip, or the three are not the spread "
                  "named."),
    "sheet": ("This case proves sheet packs an approved walk clip's frames "
              "into one sheet for the game: every cell holding the whole "
              "figure at the same size, in order. It is wrong when a cell "
              "is empty, doubled or cut off, or a frame is missing."),
    "rig": ("This case proves the rig action's report path: the report "
            "comes back, and answers both of its questions — whether an "
            "external auto-rigger can run on this machine, and, this "
            "subject having no kept body, that there is nothing to rig. A "
            "blocked rigger is a report, not an error; the case is wrong "
            "when the report claims a build, or fails to answer."),
    "overlay": ("This case proves overlay fits a subject's approved "
                "picture to the game canvas and places it for the four "
                "facings, the way a worn item sits. It is wrong when a "
                "facing's placement is off the canvas, or the four "
                "facings do not show the same one object."),
    "mesh": ("This case proves the mesh checker judges a known-good body "
             "sound: the strip fixture — a mesh built to pass the mesh "
             "checks — fed on a step that lists no measures, so the "
             "verdict is the checker's own: one clean piece, the right "
             "height, no proportion verdict. It is wrong when the checker "
             "faults the sound mesh, or invents a proportion reading."),
    "edit": ("This case proves edit carries a named change from a "
             "whole-body picture into a refined copy of a real kept mesh "
             "— the suite's real-mesh refine, judged by the body case's "
             "gates: the figure gains the long red cloak the ask names. "
             "It is wrong when the refine mangles the real geometry, or "
             "the refined body falls outside the gates."),
    "guide-redraw": ("This case proves the guide-redraw action redraws "
                     "the guide fixture — the same guide the workflow "
                     "case is judged against — and keeps the drawing that "
                     "holds the guide best. It is wrong when the kept "
                     "drawing's pose or proportions leave the guide."),
    "tune": ("This case proves the tune loop's wiring end to end: it "
             "reviews the silhouette against the isolated role and edits "
             "until the checklist passes or the two turns run out. The "
             "silhouette is drawn to pass, so the case proves the job "
             "runs and settles on the verdict the picture earns — whether "
             "the loop can fix a failing picture is the benchmarks' "
             "measure, not this case's."),
    "review": ("This case proves the review check job runs and is "
               "answered: the silhouette against the isolated role, a "
               "picture drawn to pass it. It is wrong when the job "
               "returns no verdict, or a verdict on a picture it was not "
               "given."),
    "reference": ("This case proves reference reads the subject's "
                  "reference picture with the vision model and keeps what "
                  "it shows on the subject's record: the case uploads the "
                  "silhouette as the reference, the way a person adds one. "
                  "It is wrong when no description comes back, or nothing "
                  "is stored."),
    "ingest": ("This case proves ingest brings outside art in without "
               "redrawing it: the test card, sliced 2 by 2 and brought "
               "in as a clip, its frames landing in the clip layout "
               "behind the one registered sheet. It is wrong when the "
               "brought-in card is redrawn, moved or recoloured, or the "
               "sheet is not registered."),
    "export": ("This case proves export writes the subject's document "
               "for the game: the walk to the export step finishes every "
               "earlier step, which is the export's own gate, so the "
               "case runs the real send. It is wrong when the written "
               "file is missing, or does not carry the subject's "
               "approved work."),
    "preview-run": ("This declaration names a hole on purpose: "
                    "preview-run's live proof — filming a change inside a "
                    "copy of the game — is deferred until after the "
                    "game's content checklist, by Vira's decision, and a "
                    "smoke case would run exactly that proof on every "
                    "sweep. The declaration exists so coverage shows the "
                    "deferral and its reason, instead of the action "
                    "reading uncovered forever."),
}
