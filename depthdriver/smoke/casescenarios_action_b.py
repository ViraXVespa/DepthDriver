"""Split out of smoke/cases.py (issue #961): entries 'overlay' to 'rig' of the _ACTION_SCENARIO table (split by entries for the file cap; the aggregator in casescenarios_action.py merges the parts)."""
from __future__ import annotations

from depthdriver.smoke.casescenarios import _CLAY_VIEWS_NOTE

_ACTION_SCENARIO_B = {
    "overlay": ("A worn-picture test: the overlay action fitted a subject's "
                "approved picture to the game canvas and placed it for the four "
                "facings. The attached results are the four placed pictures. A "
                "successful result is the same one object in each — the red "
                "glass potion bottle the subject's Look names — whole, centred "
                "low on the canvas the way a worn item sits, with nothing else "
                "in the picture."),
    "ingest": ("An outside-art test: the ingest action brought in a sheet made "
               "elsewhere — the flat test card, a red square, a blue circle, a "
               "yellow triangle and a purple rectangle on a green background — "
               "sliced it into frames and registered the packed sheet. A "
               "successful result is that same card, whole: the four shapes in "
               "their colours on the green background, in their places, with "
               "nothing redrawn, moved or recoloured."),
    "edit": ("A studio mesh-edit test: the edit action drew the change the prompt "
             "below names on a subject's whole-body picture, then refined a copy "
             "of its three-dimensional body to match. The attached results are "
             "that refined body drawn in plain grey clay from the front "
             "three-quarter and from five sides — "
             "front, left, right, back and above — with no colour or texture, because "
             "what is being judged is the body's shape. "
             + _CLAY_VIEWS_NOTE +
             " A successful result is "
             "one coherent solid body, the same figure the picture showed, "
             "carrying the change the prompt names — what the change adds "
             "is meant to be there, not an extra part — with everything "
             "the change does not name unchanged, complete, with no "
             "missing parts, no extra bodies, and no "
             "collapsed or melted geometry."),
    "guide-redraw": ("A studio guide-redraw test: the guide-redraw action redrew "
                     "a guide render — a flat silhouette of a standing figure, "
                     "one arm raised and one arm lowered — as a finished drawing "
                     "and kept the drawing that held the guide best. A successful "
                     "result is a finished drawing of that figure in that pose, "
                     "facing the camera, full body, keeping the guide's outline "
                     "and proportions."),
    "cutout": ("A 2D-rig cutout test: the cutout action cut a character's approved "
               "picture into the named parts as full-canvas layers and wrote the "
               "parts data a 2D skeleton needs. The attached results are the part "
               "layers and the stack they make. A successful result is every named "
               "part present as its own complete layer — including what other parts "
               "hid — with the layers together making the whole character again, "
               "nothing extra and nothing missing."),
    "turnaround": ("A turnaround-sheet test: the turnaround action asked for one "
                   "square picture of the subject split into four cells — the same "
                   "figure from the front, the back, the left and the right — and "
                   "cut the sheet into the four views, registering each as the "
                   "subject's picture for that view. A successful result is that "
                   "sheet: one figure, the same in every cell, whole in each, the "
                   "four views telling the four sides apart, with no cell empty, "
                   "doubled or cut off."),
    # The declared-but-deferred case: it never runs (its declaration
    # carries the skip and its reason), so this scenario is the
    # standard its live proof will be judged against when it lands.
    "preview-run": ("A preview-run test: the preview-run action packs what changed "
                    "into a copy of the game, runs the copy, and films the changed "
                    "thing on stage; the person's own game is never touched. A "
                    "successful result is that film: the changed subject on the "
                    "game's stage, the change visible in play, and nothing "
                    "outside the copy altered."),
    "review": ("A checklist-check test: the review action was given the attached "
               "picture — a flat silhouette of a standing figure — and the "
               "isolated checklist: one subject, alone, on a plain ground, with "
               "nothing else in the picture. The result is the model's own "
               "verdict. A successful result is a verdict that passes this "
               "picture: the silhouette is drawn to satisfy the isolated "
               "checklist, so a verdict that fails it — or that faults the "
               "picture for things it does not show — is the check misreading "
               "its subject."),
    "reference": ("A reference-reading test: the reference action was given the "
                  "attached picture — a flat silhouette of a standing figure — "
                  "and asked to write down what it shows; the description is "
                  "kept on the subject's record. A successful result is a "
                  "description of what is actually in the picture — one standing "
                  "figure, its pose and its plain ground — with nothing invented "
                  "that the picture does not show, and the description stored "
                  "where the subject's record keeps it."),
    "export": ("A send-to-the-game test: the export action wrote the subject's "
               "document for the game, and the result is judged on the file it "
               "wrote. A successful result is that document, complete: it "
               "carries the subject's approved work and its record, written "
               "where the game reads it — nothing approved left out, and "
               "nothing unapproved written in."),
    "tune": ("An auto-tune test: the tune action reviewed the attached picture — "
             "a flat silhouette of a standing figure — against the isolated "
             "checklist and was to edit it until the checklist passed, within "
             "two turns. The silhouette is drawn to pass that checklist, so a "
             "successful result is the loop settling on a pass for this picture "
             "— on the first review, or after an edit that answers a named "
             "miss — with the picture still the same subject at the end, not "
             "a different one tuned into compliance."),
    "mesh": ("A model-check test: the mesh action was given one built body — the "
             "strip fixture, a mesh built to pass the mesh checks — on a step "
             "that lists no proportion measures. The result is the checker's "
             "own report. A successful result is a report that finds the body "
             "sound — one clean piece, of the right height — and raises no "
             "proportion verdict, because this step declares no measures to "
             "judge proportions against."),
    "rig": ("A rig-report test: the rig action reported on this machine and this "
            "subject. The subject here has no kept body, so a successful result "
            "is a report that says so plainly — there is nothing to rig — and "
            "states whether an external auto-rigger could run on this machine. "
            "A report that claims a rig was built, or that fails to answer "
            "either question, is a wrong result."),
}
