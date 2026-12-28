"""Split out of smoke/cases.py (issue #961): the picture asks — the prompts the still, edit and repaint cases put to their workflows, with the reasoning that shapes them."""
from __future__ import annotations



# The prompt a review case asks with: a question the test card answers plainly.
REVIEW_ASK = ("Look at this picture and answer in one short sentence: "
              "which shapes and colours does it show?")

# ---- what the picture cases ask -------------------------------------------------
# A result can only be judged against an ask with checkable content, so the
# picture cases name exactly what to draw — never a bare "object" the model
# is free to invent. One canonical still, the same for every model, so the
# results compare apples-to-apples; the other kinds get the closest concrete
# equivalent for the fixture picture they actually receive. These words are
# part of each case's definition, so they are part of its fingerprint:
# change one and that case's earlier results read stale and re-run.

# The canonical still: one named object, concrete attributes, a plain setting.
STILL_PROMPT = ("A single red glass potion bottle with a round body and a cork stopper, "
                "centered, on a plain white background, nothing else in the picture.")
# The still's negative: the item recipe's avoid-list minus "white background" —
# the canonical ask wants one, so the negative must not fight the prompt.
STILL_NEGATIVE = ("extra subject, crowd, collage, scenery, text, letters, "
                  "watermark, border, frame, blurry")
# The edit cases receive the test card (fixtures.card): a red square, a blue
# circle, a yellow triangle and a purple rectangle on a green ground. The
# instruction changes exactly one named thing and protects the rest, so an
# editor that redraws the whole picture has visibly not followed it.
EDIT_PROMPT = ("Change the blue circle to a yellow circle. Keep the red square, "
               "the yellow triangle, the purple rectangle and the green background "
               "exactly as they are, and change nothing else.")
# Three edit workflows are not instruction editors, and an instruction is
# the one ask they cannot follow: the SD family's edit files are img2img —
# the card's latent sampled at the edit strength, the prompt read as a
# description. (Vira flagged their outputs, 2026-12-07: smeared garbage, a
# melted card, a recomposed card — the instruction test's doing, not three
# broken models.) Their case is shaped like their production work: the
# variant action's prompt describes the picture, so these cases describe
# the card itself, and the card judge checks the output's regions against
# the card's own colours — the repaint must come back with the same
# layout and colours, redrawn.
#
# Why the target is the card itself and not a changed card — probed live
# on the laptop, 2026-12-07, seed fixed, the case's asks: at the saved
# strength (0.75) an SD repaint of the flat card is an identity redraw.
# No described change takes — not the circle's colour (with the change
# led in the prompt and "blue circle" in the negative), not the ground's
# colour, not an added star in the empty centre — and the same holds at
# 0.85 and 0.92. At 1.0 the input stops mattering and the model
# regenerates, misbinding the change (a blue rounded square for the
# yellow circle). A flat region's colour is a low-frequency signal, the
# last thing noising erases, so a flat diagram is the one input where
# img2img can neither keep-and-change nor regenerate-and-bind. On
# textured art the same workflows repaint toward descriptions readily;
# the card judge's notProven carries the limit in plain words. The
# workflows are named one by one because the split is a fact about each
# model's mechanism, not its kind: the other editors (Qwen, Klein,
# Z-Image) are instruction editors and keep the instruction above.
REPAINT_EDITS = ("sdxl-edit", "sd15-edit", "sd3-edit", "ssd-1b-edit")
# The instruction editors, whose cases feed the card at the family's
# working size (1024) instead of the 256 original (issue #694): the
# latent-sized editors (the Klein pair) redraw at the run's size, so a
# 256 card came back at 512 — and would now come back at 1024 — never
# at the size it was fed; the Qwen editors' output follows their
# reference's size, and their encoder works at ~1MP, so the small
# card tested them far under their working size. (The zimage-turbo-edit
# row stands in this list under its birth id; since issue #2763 its
# editor is Qwen-Image-Edit-2511, a reference-sized editor like the
# other Qwen rows.) One working size for the family keeps their shared
# ask shared (the comparison grouping reads the ask, pictures included).
CARD_SIZED_EDITS = ("klein-base-4b-edit", "flux3-klein-edit", "zimage-turbo-edit",
                    "qwen-int8-edit", "qwen-bf16-edit")
REPAINT_PROMPT = ("Flat vector shapes on a green background: a red square, a blue "
                  "circle, a yellow triangle and a purple rectangle, bold flat "
                  "colours, simple geometric shapes, clean edges, no shading, no text.")
# The recipe's avoid list, written out the way STILL_NEGATIVE is — the
# repaint cases carry their own so the ask's two halves stay together.
REPAINT_NEGATIVE = ("extra subject, crowd, collage, scenery, white background, text, "
                    "letters, watermark, border, frame, blurry")
# Krea's edit is a fourth mechanism again: it generates a fresh picture
# from the input as a reference, so neither the instruction nor a flat
# diagram's layout is its language (probed 2026-12-07: the card came back
# as painterly melted shapes under both asks). Its production input is a
# subject picture, so its case feeds the silhouette and describes the
# target picture the way a variant ask does — the figure from the
# reference, with the change the words name — judged as a generation.
# The preservation has to be in the words: a fresh generation can
# redraw its subject, so the earlier ask ("a standing figure wearing
# ...") was satisfied by any figure in a cloak and made the reference
# itself untestable (Vira's flag, issue #871: the cloak landed, the
# figure changed, and nothing in the prompt asked to preserve it).
# The ask therefore takes the figure FROM the reference and names what
# must survive the redraw — pose, proportions and placement, including
# the fixture's deliberately asymmetric arms — with the cloak the one
# change. Preservation here is the redrawn figure's identity, not
# pixel-exactness: the mechanism generates a new picture by
# construction. Its review scenario is likewise its own, below: the
# edit kind's scenario describes the test card this case never feeds
# and an instruction it never sends.
KREA_REF_PROMPT = ("The standing figure from the reference picture, unchanged in pose, "
                   "proportions and placement — one arm raised and one arm lowered — "
                   "wearing a long red cloak, full body, facing the camera, plain "
                   "magenta background, flat colours, clean silhouette, no text.")
# The inpaint case gets the same card, with the mask over its centre.
# The mask's disc does not sit on plain ground: it overlaps the square,
# the circle and the triangle (38.3% of its pixels sit on shapes,
# measured on the generated fixtures), and the inpaint judge requires
# the covered content be replaced by the ground colour — so the ask
# must order what the mask covers removed, not kept. The earlier ask
# ("keep the four shapes exactly as they are") ordered the opposite:
# a model that obeyed it failed the judge, and a model that passed
# had erased parts of three shapes it was told to keep (issue #1764).
# What the ask protects is everything OUTSIDE the circle.
INPAINT_PROMPT = ("Remove everything inside the masked circle and fill it with the "
                  "plain green background, matching the rest of the picture. Leave "
                  "everything outside the masked circle exactly as it is, and add "
                  "nothing new.")
# The Wang workflow case blends its two input pictures across the mask —
# two different material fixtures (grass and stone), the way production
# blends two different material pictures.
WANG_PROMPT = ("Blend the two pictured surfaces into one seamless transition, top-down, "
               "even light, the join soft and gradual, fills the whole frame, "
               "no objects, no text.")
# The tile workflow case makes a texture, so its ask is a texture ask: a
# named material, edge to edge — close to the opposite of the still-life
# ask ("one object, centred") it used to inherit.
TILE_PROMPT = ("A seamless grass texture, top-down, filling the whole frame "
               "edge to edge, even light, no objects, no text.")
