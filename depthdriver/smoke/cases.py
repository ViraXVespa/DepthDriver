"""Smoke cases: derived from the catalogs, with hand declarations on top.

Derivation is the point — a workflow someone saves tomorrow gets a case
without anyone registering it, and the coverage report can name everything
that has no case. What derivation cannot know lives in
depthdriver/catalog/smoke.yaml (see that file's header): per-workflow size
overrides and skips, and the action cases.

A case's fingerprint covers the workflow file's bytes, its catalog row,
the fixture material it feeds and the case's own definition, so a case
goes stale exactly when what it tests changed — never merely because
time passed. It also covers the judge that reads the result (see
smoke/judgeid.py): a verdict is a fact about the run and the judge
alike, so a judge change stales the cases that judge reads and their
verdicts are re-proved under the judge as it now stands (issue #717). An action case's fingerprint covers more of what its run
runs through: its action's catalog row (the run-relevant subset), the
recipe and type template the scratch subject is built from, and the
bytes of any workflow file it feeds.

Case identity: a workflow case is `workflow:<id>`; an action's own case is
`action:<name>`. An action may carry further cases on other types and steps
— territory cases, declared after the action's own in smoke.yaml — and a
territory case's id names its territory: `action:<name>@<type>/<step>`.
The action's own case keeps the plain id however many territory cases
follow, so a ledger entry recorded under any existing id keeps meaning
what it meant; territory cases get entries of their own.

A third kind names a programmatic op the workflows and actions never
reach — the layout bricks behind the `layout-rules` op and their
marching-squares companion, which no saved workflow or studio action
exercises, so derivation from those catalogs could never case them. An
op case is declared in smoke.yaml's `ops:` list and its id names the op:
`op:<op-id>`. A declaration that runs the op on one named thing carries
that name as the same `@` qualifier territory cases use —
`op:layout-rules@<brick>` — since the cases under one op must not share
an id (the ledger keys entries by id, and derivation refuses a
duplicate). An op case's fingerprint covers its declaration, the op's
registry row (its settings' names, kinds, defaults and choices), the
brick's own files when it runs one, and its run record — the planted
grid, the expected grid and the recorded seed — so the case goes stale
exactly when what it tests changed, the same rule as the other kinds.

A fourth kind names a data command no workflow, action or op reaches.
`dd data export-dataset` is declared in smoke.yaml's `commands:` list
and its id is `command:export-dataset` (issue #1080). The case plants
one approved picture and one rejected picture on the scratch game; its
fingerprint covers the declaration, the resolved run (the planted
paths and the accounting the judge expects), the dataset module's
bytes and the judge that reads the manifest.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from depthdriver import PKG_DIR, shared, yamlio
from depthdriver.core import catalog
from depthdriver.smoke import expects, fixtures, judgeid

DECL_FILE = PKG_DIR / "catalog" / "smoke.yaml"
SEED = 4242

# The judge each workflow kind gets, and the run driver kind that fills it.
_KIND_JUDGE = {"still": "picture", "multi-ref-still": "picture", "edit": "picture",
               "inpaint": "inpaint", "denoise": "denoise", "tile": "tile",
               "wang-tile": "wangmask", "frames": "guide", "mesh": "mesh",
               "refine": "mesh", "review": "review", "audio": "audio", "video": "video",
               "segment": "mask"}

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
REPAINT_EDITS = ("sdxl-edit", "sd15-edit", "sd3-edit")
# The instruction editors, whose cases feed the card at the family's
# working size (1024) instead of the 256 original (issue #694): the
# latent-sized editors (the Klein pair, Z-Image) redraw at the run's
# size, so a 256 card came back at 512 — and would now come back at
# 1024 — never at the size it was fed; the Qwen editors' output follows
# their reference's size, and their encoder works at ~1MP, so the small
# card tested them far under their working size. One working size for
# the family keeps their shared ask shared (the comparison grouping
# reads the ask, pictures included).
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
INPAINT_PROMPT = ("Fill the masked centre with the plain green background, matching "
                  "the rest of the picture. Keep the red square, the blue circle, "
                  "the yellow triangle and the purple rectangle exactly as they are, "
                  "and add nothing new.")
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
# The audio case's ask names a sound, in sound words — the model makes
# noise, not a picture, and is judged on whether a sound came back.
AUDIO_PROMPT = "A short wooden door creak, then a soft thud."
# The ACE-Step case's ask is a music ask, in the tags words that model
# reads: an ambience piece, instrumental (the workflow's lyrics are
# saved empty — no lyrics is the model's instrumental ask), even
# enough to loop — the opposite end of the audio kind from the door
# creak the Stable Audio case asks for.
MUSIC_PROMPT = ("A calm ambient piece for a quiet hall: soft warm synth pads, a slow "
                "gentle piano motif, a faint rain-like texture, instrumental, no "
                "vocals, even and seamless, background music.")
# The video case's first frame is the silhouette fixture, and its ask is
# that figure in motion — production's video words ("a short video clip,
# the action, in place, locked camera") with the figure as the subject.
VIDEO_PROMPT = ("A short video clip of a standing figure walking in place, "
                "arms swinging gently, in place, locked camera, the figure "
                "stays centred, plain magenta background.")
# The guide-redraw case's ask describes the guide fixture's own figure —
# the Batch 5 pattern: the prompt that scored 0.901 against a guide
# described the guide's subject (pose class, figure type, ground), while
# the inherited still-life ask ("this object, three-quarter view, flat
# magenta background") pulled away from the guide on all three at once.
GUIDE_REDRAW_PROMPT = ("A standing figure facing the camera, full body, one arm "
                       "raised and one arm lowered, plain light grey background.")
# The Z-Image still's reference is a composition control, not content:
# the Fun ControlNet reads the silhouette fixture's pose and placement
# and holds the generation to them, so — the Batch 5 pattern again —
# the ask describes that figure, and the still-life ask (a potion
# bottle, centred) would fight the control image on every axis at once.
# The ask names a coloured, dressed character, not just a figure: with
# the bare figure words the style lock's "clean readable silhouette"
# turns the whole ask into a literal silhouette — the first live run
# came back a black glyph on grey (saturation 0.009, judge fail).
ZIMAGE_CONTROL_PROMPT = ("A cartoon man with skin tones and brown hair, wearing a navy "
                         "suit and tie, standing facing the camera, full body, one arm "
                         "raised and one arm lowered, plain light grey background.")
# The SD stills' reference ask: the test card is the reference, fed
# through IPAdapter, and the words name what to take from it — the
# card's own shapes and colours in its flat manner (the Krea lesson:
# naming is how reference models take content from a reference). The
# A/B proof (live, 2026-12-07, same seed and words) is the steering
# evidence: with the reference the output sits in the card's flat
# shapes and palette; without it the same words land as the model's
# own shaded rendition. SDXL Turbo joined the group on its own A/B
# proof (live, 2026-12-07, seed 777): without a reference it scattered
# shadowed shapes across a textured ground; with the card through the
# same adapter chain it produced flat, clean-edged shapes in the
# card's palette, echoing its layout — the distilled model's four
# unguided passes steer fine, correcting the assumption recorded when
# the SD stills were wired (issue #301).
# The ask takes the content FROM the reference, in the multi-ref
# pattern (point and enumerate): an earlier wording named the four
# shapes and the green ground as the words' own content and took only
# the manner from the reference ("in the flat, bold style of the
# reference picture") — so the reference's content contribution was
# untestable, the words alone specifying the whole picture and the
# one part left to the reference being the vaguest (Vira's flag,
# issue #873, on the sd15 case; the ask is one shared definition, so
# the fix is the group's). The wiring was never the wrong side — the
# card is fed, and the graph's IPAdapter chain is real — the ask was.
# Judging needed no change to agree: the scenario the VL review reads
# for these cases already judges the result as the reference's own
# shapes, colours and ground reproduced in its manner.
SD_REFERENCE_PROMPT = ("The four flat shapes from the reference picture — a red square, "
                       "a blue circle, a yellow triangle and a purple rectangle — on the "
                       "reference picture's plain green background, in its flat, bold "
                       "style: flat colours, simple shapes, clean edges, no text.")
# The workflows whose still case is the reference-steered one above.
SD_REFERENCE_STILLS = ("sdxl", "sd15", "sdxl-turbo")
# The SD reference stills' own negative: the still's avoid list minus
# the three entries that negate the ask itself. The ask names four
# separate shapes as the picture's content, so "extra subject" and
# "crowd" forbid what it asks for and "collage" forbids the shapes
# sitting together as one arrangement (issue #626, the smoke prompt
# audit — the #572 family). The rest of the list fights nothing the
# ask wants — a plain ground, no text, no border — so it stays, the
# way the canonical still keeps its own. (SDXL Turbo's graph takes no
# negative at all; for it this list is simply never sent.)
SD_REFERENCE_NEGATIVE = ("scenery, text, letters, watermark, border, frame, blurry")
# The frames-2d case asks the way the flatanim handler asks: the subject
# named first, then the strip words — one horizontal strip of frames of
# the same subject. The count here, the run's `frames` and the declared
# size in smoke.yaml are one fact in three places: 4 frames.
FRAMES_STRIP_PROMPT = ("A standing figure in a bright red tunic and blue trousers, "
                       "warm vivid colours, facing the camera, full body, one arm raised "
                       "and one arm lowered, drawn as one horizontal strip of 4 "
                       "animation frames of the same subject, side by side in order, "
                       "evenly spaced, the subject the same size and in the same "
                       "position in every frame, plain background.")
FRAMES_COUNT = 4

# The segment case receives the silhouette fixture (one solid figure on a
# flat ground) and asks for the one part every such figure has and the figure
# drawing names plainly: its head. A referring expression is the whole ask —
# the runner keeps every other word out of this kind.
SEGMENT_PROMPT = "the head"
# The multi-reference still's ask, in the one slot vocabulary every
# text of these cases shares — the ask, the kind scenario, the two
# cases' purposes and these comments (issue #1075): slot 1 is the
# silhouette (the solid standing figure on its magenta ground), slot 2
# is the card (the test card's four flat shapes), slot 3 is the guide
# (the same figure drawn dark on a clear ground, the drawing whose
# outline and pose the result's figure keeps). The ask names all
# three references it feeds: the figure from the first reference (the
# silhouette) with the second reference's shapes (the test card)
# arranged around it, the figure keeping the third reference's
# outline and pose (the guide's), every shape named — naming is how
# these reference models take content from a reference; the words
# point, the references supply. The A/B proof (live, 2026-12-07, same
# seed and words, the ask's two-reference form): with both references
# the output merges the two — the figure centred, the card's four
# shapes around it; with either reference dropped the picture changes
# visibly (arrangement, rotation and figure placement all move),
# though the model redraws the named shapes from the words rather
# than losing them — the case proves the references condition the
# result, not that the words alone couldn't name the content. An
# unenumerated version of this ask was tried and dropped: "the shapes
# from the second reference picture" alone pulled nothing from the
# card at all — the output was the figure by itself, references or
# not. This is the gap Vira flagged, 2026-12-07: the case was labelled
# multi-reference but fed no references at all, and the saved graph had
# no reference inputs to feed — both halves are fixed with this PR;
# the graph now wires up to three reference slots the way the Klein
# edit file does. The third slot is fed from the slot-wiring pass on;
# the ask names it from the #1075 reconciliation on — before that the
# scenario defined success on the third reference while the ask never
# mentioned it, so the texts graded against different slots.
MULTI_REF_PROMPT = ("The standing figure from the first reference picture, with the "
                    "four flat shapes from the second reference picture arranged "
                    "around it — a red square, a blue circle, a yellow triangle "
                    "and a purple rectangle — the figure keeping the outline and "
                    "pose of the third reference picture, on a plain magenta "
                    "background, flat colours, simple shapes, clean edges, no text.")

# Driver kind -> (prompt, negative). Kinds absent here have no prompt to
# give: review asks REVIEW_ASK; mesh, refine and denoise take no text
# prompt at all (their saved workflows have no prompt input).
_KIND_ASK = {"still": (STILL_PROMPT, STILL_NEGATIVE),
             "multi-ref-still": (MULTI_REF_PROMPT, None),
             "edit": (EDIT_PROMPT, None),
             "inpaint": (INPAINT_PROMPT, None),
             "wang-tile": (WANG_PROMPT, None),
             "tile": (TILE_PROMPT, None),
             "audio": (AUDIO_PROMPT, None),
             "video": (VIDEO_PROMPT, None),
             "segment": (SEGMENT_PROMPT, None)}

# Per-workflow asks, where two workflows of one kind need different words:
# both frames workflows condition on the guide, but one redraws it as a
# single drawing and the other draws a strip of frames from it. The
# repaint edits describe their target instead of instructing (above).
_WORKFLOW_ASK = {"guide-redraw": GUIDE_REDRAW_PROMPT,
                 "ace-step-1.5-turbo": MUSIC_PROMPT,
                 "frames-2d": FRAMES_STRIP_PROMPT,
                 "krea2-turbo-edit": KREA_REF_PROMPT,
                 "zimage-turbo": ZIMAGE_CONTROL_PROMPT,
                 "sdxl": SD_REFERENCE_PROMPT,
                 "sd15": SD_REFERENCE_PROMPT,
                 "sdxl-turbo": SD_REFERENCE_PROMPT,
                 **{wid: REPAINT_PROMPT for wid in REPAINT_EDITS}}

# Per-workflow lengths, where a kind's usual length does not fit what the
# workflow makes: the audio kind's 2 s is a sound effect's length, and
# ACE-Step's floor is 10 s — a 2 s run would test nothing musical. 30 s
# is a real piece, and still quick at the turbo settings.
_WORKFLOW_SECONDS = {"ace-step-1.5-turbo": 30.0}

# Per-workflow judges, where a kind's usual judge does not fit what the
# workflow makes: frames-2d's product is a strip of frames, and a single
# figure's silhouette check is a bar no correct strip can clear — the
# anim judge checks the strip as a strip, then runs the deterministic
# animation QA over its frames (foot-slide, drift, islands, collage,
# gameplay-scale readability). Guide-keeping proof stays with
# guide-redraw, whose case keeps the guide judge and its bars. A
# repaint's product is the card repainted, so the card judge checks its
# regions against the card's own colours. An instruction edit's product
# is the same card with one named change, so the card judge checks it
# too, against the changed card the ask describes (issue #1068: these
# cases were judged as plain pictures, so the card returned untouched
# passed and the claimed axis was judged by no layer). Krea's edit is a
# reference generation, so the figure judge checks its output's figure
# against the reference it was given.
_WORKFLOW_JUDGE = {"frames-2d": "anim",
                   **{wid: "card" for wid in REPAINT_EDITS},
                   **{wid: "card" for wid in CARD_SIZED_EDITS},
                   "krea2-turbo-edit": "figure"}


def _card_fixture(w: dict) -> str:
    """The test card drawn at the size a repaint works at: an img2img
    repaint comes back at the size it was fed, and a model fed far under
    its native pool mangles the card before the repaint question is even
    asked (SDXL's pool is 1024; the 256 card is a sixteenth of it). The
    model's native pool decides, capped at 1024; a workflow with no
    recorded pool gets the 512 card."""
    native = w.get("native_px")
    side = min(int(native), 1024) if native else 512
    if side >= 1024:
        return "card1024"
    if side >= 512:
        return "card512"
    return "card"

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
    "front, the left, the back and above — not separate "
    "results, so judge the one body across the panels together. Each view "
    "shows only what its side shows: from above you see the top of the head as a "
    "round shape with the shoulders and the body's edges around it, never a "
    "face; from the side, a limb lying along the body merges into its outline; "
    "and a part that appears in several views is one part seen more than once, "
    "not a duplicate and not an inconsistency. How long a part looks changes "
    "with the view: from above, an arm held out to the side shows its full "
    "length while an arm hanging down shows only its top end, and in the front "
    "and back views a hanging arm lies against the torso and reads narrower "
    "than an arm held out. Judge the body against the reference's pose, "
    "differences included: if the reference figure holds one arm out and the "
    "other down, the body is meant to do the same, and that difference is the "
    "pose done right, not a misalignment. The clay is shape only — it has no "
    "face, no features, no colour and no surface detail, and none of those are "
    "missing: they are not part of what is being judged.")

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
    "inpaint": ("A masked-fill test: the setup was given the attached test card with its "
                "centre masked out, and the instruction below. A successful result is "
                "the card whole again — the centre filled with the plain green background, "
                "the four shapes untouched, and nothing new added."),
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
             "from the front three-quarter and from four sides — front, left, back and above — with no colour or "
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
               "from four sides — front, left, back "
               "and above — with no colour or texture, because what is being "
               "judged is the body's shape. "
               + _CLAY_VIEWS_NOTE +
               " A successful result is one coherent "
               "solid body, cleaner and closer to the subject in the reference — "
               "the same overall form and proportions, complete, with no missing "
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
    "sam3-segment": ("A segmentation test: the setup was given the attached silhouette "
                     "— a solid standing figure on a plain magenta background — and "
                     "the words below, naming the part to cut out: the head. A "
                     "successful result is a mask covering exactly that part of "
                     "the figure — its head, the topmost part — and nothing else: "
                     "not the whole figure, not the ground, and not a different "
                     "part."),
}

# The action cases' scenarios, by action. The actions whose judged
# output the review step judges need one (a picture, or a mesh or sound
# it shows the model as a picture); the report-judged actions (rig,
# tune, review, reference, export, mesh) carry one too, so the report
# their judge reads is held to a stated standard (issue #1076 — the
# sweep found those cases judged against nothing stated). The rest
# are skipped by the step and judged exactly, so they need none.
# A territory case never reads from this table: it carries its own
# scenario from _TERRITORY_SCENARIO below.
_ACTION_SCENARIO = {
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
             "front three-quarter and from four "
             "sides — front, left, back and above — with no colour or texture, "
             "because what is being judged is the body's shape. "
             + _CLAY_VIEWS_NOTE +
             " A successful result "
             "is one coherent solid body matching the reference subject's form and "
             "proportions, complete, with no missing parts, no extra bodies, and no "
             "collapsed or melted geometry."),
    "smooth": ("A studio mesh-smoothing test: the smooth action took a subject's "
               "existing three-dimensional body and smoothed it. The attached "
               "results are the smoothed body drawn in plain grey clay from the "
               "front three-quarter and from four "
               "sides — front, left, back and above — with no colour or texture, "
               "because what is being judged is the body's shape. "
               + _CLAY_VIEWS_NOTE +
               " A successful "
               "result is the same body with a cleaner, more even shape — its form "
               "and proportions kept, nothing melted away, pinched or collapsed."),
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
             "three-quarter and from four sides — "
             "front, left, back and above — with no colour or texture, because "
             "what is being judged is the body's shape. "
             + _CLAY_VIEWS_NOTE +
             " A successful result is "
             "one coherent solid body, the same figure the picture showed, "
             "complete, with no missing parts, no extra bodies, and no "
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

# The territory cases' scenarios, by case id. A territory case runs
# its action on another type's recipe and step, and what it proves is
# that territory's own flow — so it carries a scenario written for its
# territory, never the action's own-case scenario above (issue #1076,
# the Cutter sweep's S9: keyed by action alone, the own-case scenario
# was inherited verbatim, and generate's contradicted two of its
# territories outright — a hall built from an approved view is not "the
# named object on a plain background", and a seamless texture is not a
# named object at all — while smooth's said only half of what its
# cases declare). Every territory case in smoke.yaml has an entry
# here; the derivation reads this table for a territory id and the
# tests pin that no territory case falls back to the own-case text.
_TERRITORY_SCENARIO = {
    "action:generate@customization/piece": (
        "A studio generation test on the customization type's piece step: the "
        "generate action was asked, through the piece recipe, for a spread of "
        "four variants of the piece the step's notes describe — a straight "
        "nose, medium bridge, drawn to sit on the face's front view — and the "
        "best variant is picked and approved. A successful result is a spread "
        "in which at least one variant clearly draws that piece as described, "
        "and the picked variant is that drawing — not a blank field or an "
        "unrelated picture carried through the pick."),
    "action:generate@building/views": (
        "A building-views test: the setup first made the building's outside "
        "view — a timber gatehouse with a steep shingled roof and a stone "
        "step, seen straight on from the lane — and approved its picture. The "
        "judged run made the hall from that approved picture, through the "
        "views table's declared link, so the case proves the link, not two "
        "separate pictures. A successful result is the hall the outside view "
        "promises: the same gatehouse's inside — timber walls, a long bench, "
        "a lantern on a hook by the door — recognisably the interior of the "
        "building the setup drew, not a different building's room."),
    "action:generate@story-scene/panels": (
        "A story-scene panels test: the setup made the plain establishing "
        "panel — a stone gatehouse at dawn, the road empty, mist on the "
        "fields — and the judged run made the threshold panel's behind layer: "
        "the gatehouse doorway from inside, lamplight spilling out onto the "
        "step. The behind layer is the scene art the game places the "
        "character into, and the panel declares the character's slot. A "
        "successful result is that behind layer as described, with the "
        "slot's place in the frame left clear — no figure drawn into the "
        "slot, and nothing in the scene the panel does not name."),
    "action:generate@decoration/art": (
        "A studio generation test on the decoration type's art step: the "
        "generate action was asked, through the decoration type's own "
        "recipe, for the picture the prompt below describes — a wooden "
        "barrel bound with two iron hoops. A successful result is one clear "
        "picture of exactly that object, on a plain background, with "
        "nothing extra in the picture."),
    "action:generate@projectile/art": (
        "A studio generation test on the projectile type's art step: the "
        "generate action was asked, through the projectile type's own "
        "recipe, for the picture the prompt below describes — a glowing "
        "blue energy bolt with a bright core and a short sparkling trail. A "
        "successful result is one clear picture of exactly that object, on "
        "a plain background, with nothing extra in the picture."),
    "action:generate@resource/art": (
        "A studio generation test on the resource type's art step: the "
        "generate action was asked, through the resource type's own "
        "recipe, for the picture the prompt below describes — a rocky "
        "outcrop veined with copper ore. A successful result is one clear "
        "picture of exactly that object, on a plain background, with "
        "nothing extra in the picture."),
    "action:generate@ui/art": (
        "A studio generation test on the ui type's art step: the generate "
        "action was asked, through the ui type's own recipe, for the "
        "picture the prompt below describes — a rectangular wooden panel "
        "with carved corners and a small brass name plate. A successful "
        "result is one clear picture of exactly that object, on a plain "
        "background, with nothing extra in the picture."),
    "action:generate@biome/art": (
        "A studio generation test on the biome type's art step: the "
        "generate action was asked, through the biome type's own recipe, "
        "for one seamless texture — the floor tile the case pins the "
        "step's tiles field to; the step carries no Look naming an object. "
        "A successful result is that material filling the whole picture, "
        "edge to edge, even and clean — no object, no border, and no "
        "visible seam, streak or defect. A picture of a named object on a "
        "plain background is the wrong result here, however well drawn."),
    "action:rig@character/animation": (
        "A rig test in the rig action's pipeline home, the character type's "
        "animation step: the walk there built the subject's body the way a "
        "person does — a still generated and approved as the front view, "
        "the body built and its mesh approved — and the rig action rigged "
        "that kept body into the posed blend the animate action renders "
        "from. The result is the rig's report. A successful result is a "
        "report of a real rigging: the walk skeleton fitted to the body and "
        "skinned, by whichever weights the report names, the mesh proven "
        "to follow the bones, and the build's measurements recorded beside "
        "the machine probe — not the bare probe the action's own case "
        "settles for."),
    "action:edit@character/model": (
        "A studio mesh-edit test on the character type's model step: the "
        "edit action drew the change the prompt below names on the "
        "subject's whole-body picture, then refined a copy of its "
        "three-dimensional body with the direct3d refiner — the refiner "
        "this case names, not the default — to match. The attached results "
        "are that refined body drawn in plain grey clay from the front "
        "three-quarter and from four sides — front, left, back and above "
        "— with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body, the same figure "
        "the picture showed, complete, with no missing parts, no extra "
        "bodies, and no collapsed or melted geometry."),
    "action:body@npc/body": (
        "A studio body-building test on the npc type's body step: the body "
        "action built a three-dimensional body for an npc subject from its "
        "approved picture, the attached reference. The attached results are "
        "that body drawn in plain grey clay from the front three-quarter "
        "and from four sides — front, left, back and above — with no colour "
        "or texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the npc type's own recipe and step wiring, "
        "which is what this case exists to prove."),
    "action:body@enemy/model": (
        "A studio body-building test on the enemy type's model step: the "
        "body action built a three-dimensional body for an enemy subject "
        "from its approved picture, the attached reference. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from four sides — front, left, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the enemy type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@sub-boss/model": (
        "A studio body-building test on the sub-boss type's model step: "
        "the body action built a three-dimensional body for a sub-boss "
        "subject from its approved picture, the attached reference. The "
        "attached results are that body drawn in plain grey clay from the "
        "front three-quarter and from four sides — front, left, back and "
        "above — with no colour or texture, because what is being judged "
        "is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the sub-boss type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@boss/model": (
        "A studio body-building test on the boss type's model step: the "
        "body action built a three-dimensional body for a boss subject "
        "from its approved picture, the attached reference. The attached "
        "results are that body drawn in plain grey clay from the front "
        "three-quarter and from four sides — front, left, back and above — "
        "with no colour or texture, because what is being judged is the "
        "body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "reference subject's form and proportions, complete, with no "
        "missing parts, no extra bodies, and no collapsed or melted "
        "geometry — carried by the boss type's own recipe and step "
        "wiring, which is what this case exists to prove."),
    "action:body@character/model": (
        "A studio body-building test on the character type's model step, "
        "on the body action's multi-view axis: the body action built a "
        "three-dimensional body from four pictures of one figure — front, "
        "left, back and right, the attached references — wired into the "
        "multi-view workflow, where every other body case builds from the "
        "single front picture. The attached results are that body drawn "
        "in plain grey clay from the front three-quarter and from four "
        "sides — front, left, back and above — with no colour or texture, "
        "because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is one coherent solid body matching the "
        "figure the four views show, the same body from every side, "
        "complete, with no missing parts, no extra bodies, and no "
        "collapsed or melted geometry."),
    "action:smooth@npc/body": (
        "A studio mesh-smoothing test on the npc type's body step: the "
        "smooth action tuned its view pictures against the subject's "
        "declared proportion gates and smoothed the subject's existing "
        "three-dimensional body. The attached results are the smoothed "
        "body drawn in plain grey clay from the front three-quarter and "
        "from four sides — front, left, back and above — with no colour or "
        "texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is the same body with a cleaner, more even "
        "shape — its form and proportions kept inside the declared bands, "
        "nothing melted away, pinched or collapsed — carried by the npc "
        "type's own recipe, whose views block this case exists to run."),
    "action:smooth@enemy/model": (
        "A studio mesh-smoothing test on the enemy type's model step: the "
        "smooth action tuned its view pictures against the subject's "
        "declared proportion gates and smoothed the subject's existing "
        "three-dimensional body. The attached results are the smoothed "
        "body drawn in plain grey clay from the front three-quarter and "
        "from four sides — front, left, back and above — with no colour or "
        "texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is the same body with a cleaner, more even "
        "shape — its form and proportions kept inside the declared bands, "
        "nothing melted away, pinched or collapsed — carried by the enemy "
        "type's own recipe, whose views block this case exists to run."),
    "action:smooth@sub-boss/model": (
        "A studio mesh-smoothing test on the sub-boss type's model step: "
        "the smooth action tuned its view pictures against the subject's "
        "declared proportion gates and smoothed the subject's existing "
        "three-dimensional body. The attached results are the smoothed "
        "body drawn in plain grey clay from the front three-quarter and "
        "from four sides — front, left, back and above — with no colour or "
        "texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is the same body with a cleaner, more even "
        "shape — its form and proportions kept inside the declared bands, "
        "nothing melted away, pinched or collapsed — carried by the "
        "sub-boss type's own recipe, whose views block this case exists "
        "to run."),
    "action:smooth@boss/model": (
        "A studio mesh-smoothing test on the boss type's model step: the "
        "smooth action tuned its view pictures against the subject's "
        "declared proportion gates and smoothed the subject's existing "
        "three-dimensional body. The attached results are the smoothed "
        "body drawn in plain grey clay from the front three-quarter and "
        "from four sides — front, left, back and above — with no colour or "
        "texture, because what is being judged is the body's shape. "
        + _CLAY_VIEWS_NOTE +
        " A successful result is the same body with a cleaner, more even "
        "shape — its form and proportions kept inside the declared bands, "
        "nothing melted away, pinched or collapsed — carried by the boss "
        "type's own recipe, whose views block this case exists to run."),
}

# ---- what a case proves, in plain words -----------------------------------------
# The scenarios above are written for the VL review: what a successful
# result looks like, so a model can judge one. The person reviewing the
# same result needs a different statement — what the case is FOR: what
# it takes in, what it proves, and what would make its result wrong —
# because a result can only be judged against an intent, and the case
# labels alone do not state one (Vira's flag, 2026-12-09, on the two
# multi-reference cases: "I'm not sure what this test is supposed to
# accomplish/check by giving a model unrelated images and no
# discernable info…"). Every case carries a purpose here, as data,
# beside the scenarios (issue #1076: the pass that began with the two
# multi-reference cases is complete — a case's purpose states what
# the case proves, never what its feature does, so the action cases
# read theirs from _ACTION_PURPOSE below, not from the catalog's
# `about`, which describes the feature and was the substitute the
# sweep caught standing in for intent). It is reader material, not
# run material — and unlike the scenario above, which the VL review
# renders its verdict against and which is fingerprinted for the
# cases the review reads (issue #935), no judge reads the purpose,
# so it is deliberately NOT part of a case's fingerprint:
# rewording a purpose does not stale a run.
# Coverage carries it on the case's row, and the Smoke page shows it
# on the case's face, so the statement stands wherever the result is
# reviewed.

_WORKFLOW_PURPOSE = {
    "klein-base-4b": ("This case proves that the Flux 2 Klein workflow's reference "
                      "pictures genuinely steer what it generates. It takes in three "
                      "reference pictures — the silhouette (a solid standing figure "
                      "on a magenta ground), the card of four flat shapes (a red "
                      "square, a blue circle, a yellow triangle and a purple "
                      "rectangle), and the guide (the same figure drawn dark on a "
                      "clear ground) — and asks for that figure with the four shapes "
                      "arranged around it, the figure keeping the guide's outline "
                      "and pose. The result is right when it is visibly built from "
                      "those references: the references' figure, keeping the guide's "
                      "outline and pose, with the named shapes around it. It is "
                      "wrong when the picture could have come from the words alone — "
                      "a figure that is not the references' figure, the shapes missing "
                      "or invented — or when a reference slot was dropped on the way "
                      "in and the run quietly became text-only. That drop is the "
                      "failure this case was rebuilt to catch: it once ran labelled "
                      "multi-reference while feeding no references at all."),
    "krea2-turbo": ("This case proves that the Krea 2 Turbo workflow's reference "
                    "pictures genuinely steer what it generates. It takes in three "
                    "reference pictures — the silhouette (a solid standing figure "
                    "on a magenta ground), the card of four flat shapes (a red "
                    "square, a blue circle, a yellow triangle and a purple "
                    "rectangle), and the guide (the same figure drawn dark on a "
                    "clear ground) — and asks for that figure with the four shapes "
                    "arranged around it, the figure keeping the guide's outline "
                    "and pose. The result is right when it is visibly built from "
                    "those references: the references' figure, keeping the guide's "
                    "outline and pose, with the named shapes around it. It is "
                    "wrong when the picture could have come from the words alone — "
                    "a figure that is not the references' figure, the shapes missing "
                    "or invented — or when a reference slot was dropped on the way "
                    "in and the run quietly became text-only. That drop is the "
                    "failure this case was rebuilt to catch: it once ran labelled "
                    "multi-reference while feeding no references at all."),
    "qwen-int8": ("This case proves the Qwen int8 still workflow draws the named "
                  "object from words alone. It takes in the bottle prompt — a single "
                  "red glass potion bottle with a round body and a cork stopper, "
                  "centred, on a plain white background — and the result is right "
                  "when the picture is that bottle and nothing else. It is wrong "
                  "when the object is a different one, is missing, or the picture "
                  "carries the extras the ask's negative names."),
    "qwen-bf16": ("This case proves the Qwen bf16 still workflow — the same "
                  "workflow at full precision — draws the named object from words "
                  "alone. It takes in the bottle prompt, and the result is right "
                  "when the picture is that bottle, centred on a plain white "
                  "background, and nothing else. It is wrong when the object is a "
                  "different one, is missing, or the picture carries extras."),
    "qwen-int8-edit": ("This case proves the Qwen int8 edit workflow makes exactly "
                       "the one named change to the test card: the blue circle "
                       "becomes yellow, and the red square, the yellow triangle, "
                       "the purple rectangle and the green background stay exactly "
                       "as they were. It is wrong when the named change is missing, "
                       "or when anything else on the card moves, changes colour or "
                       "is redrawn."),
    "qwen-bf16-edit": ("This case proves the Qwen bf16 edit workflow — the same "
                       "edit at full precision — makes exactly the one named change "
                       "to the test card: the blue circle becomes yellow, and "
                       "everything else on the card stays exactly as it was. It is "
                       "wrong when the named change is missing, or when anything "
                       "else moves, changes colour or is redrawn."),
    "klein-base-4b-edit": ("This case proves the Flux 2 Klein edit workflow makes "
                           "exactly the one named change to the test card: the blue "
                           "circle becomes yellow, and everything else on the card "
                           "stays exactly as it was. It is wrong when the named "
                           "change is missing, or when anything else moves, changes "
                           "colour or is redrawn."),
    "flux3-klein": ("This case proves the Flux 3 Klein still workflow produces the "
                    "picture its prompt names, prompt upsampler and all. It takes "
                    "in the bottle prompt, which the workflow's own upsampler "
                    "expands before generation; the result is right when the "
                    "picture shows that bottle — the upsampler's added detail "
                    "filling the scene out — and wrong when the named object is "
                    "absent or anything in the picture contradicts it."),
    "flux3-klein-edit": ("This case proves the Flux 3 Klein edit workflow makes the "
                         "one named change to the test card — the blue circle "
                         "becomes yellow — through a redraw: the setup redraws "
                         "from the card as a reference, with its upsampler "
                         "expanding the instruction first, and the figure's "
                         "silhouette, guide render and profile ride in the "
                         "extra reference slots the workflow declares, so the "
                         "slots are exercised, not dropped. The result is right "
                         "when the card comes back recognisably the same card "
                         "with exactly that change; it is wrong when the change "
                         "is missing or the rest of the card is no longer itself."),
    "zimage-turbo": ("This case proves the Z-Image Turbo workflow's composition "
                     "control holds a generation to its control picture. It takes "
                     "in the silhouette as the control and a description of the "
                     "figure it draws; the result is right when the finished "
                     "drawing keeps the control's pose and placement, and wrong "
                     "when the figure's pose drifts from the control or the "
                     "control is ignored."),
    "zimage-turbo-edit": ("This case proves the Z-Image Turbo edit workflow makes "
                          "exactly the one named change to the test card: the blue "
                          "circle becomes yellow, and everything else on the card "
                          "stays exactly as it was. It is wrong when the named "
                          "change is missing, or when anything else moves, changes "
                          "colour or is redrawn."),
    "krea2-turbo-edit": ("This case proves Krea 2 Turbo's reference generation "
                         "preserves the figure it is given while dressing it. It "
                         "takes in the silhouette — one arm raised, the other "
                         "lowered — and asks for that same figure wearing a long "
                         "red cloak. The result is right when the figure is "
                         "unchanged in pose, proportions and placement under the "
                         "cloak; it is wrong when the pose or proportions change, "
                         "or the cloak is missing."),
    "sdxl": ("This case proves the SDXL still workflow follows the reference it is "
             "steered by. It takes in the test card through IPAdapter and a prompt "
             "naming the card's four shapes; the result is right when the picture "
             "is those shapes in their colours on the green background, in the "
             "reference's flat, bold manner. It is wrong when the reference is "
             "ignored — a free invention in another manner — or the shapes or "
             "colours differ from the card's."),
    "sdxl-turbo": ("This case proves the SDXL Turbo still workflow follows the "
                   "reference it is steered by, at turbo speed. It takes in the "
                   "test card through IPAdapter and a prompt naming the card's "
                   "four shapes; the result is right when the picture is those "
                   "shapes in their colours, in the reference's flat, bold manner, "
                   "and wrong when the reference is ignored or the shapes or "
                   "colours differ from the card's."),
    "sd15": ("This case proves the SD 1.5 still workflow follows the reference it "
             "is steered by. It takes in the test card through IPAdapter and a "
             "prompt naming the card's four shapes; the result is right when the "
             "picture is those shapes in their colours on the green background, "
             "in the reference's flat, bold manner. It is wrong when the reference "
             "is ignored or the shapes or colours differ from the card's."),
    "sdxl-edit": ("This case proves the SDXL edit workflow repaints the test card "
                  "from a description of the card itself — these workflows "
                  "describe their target instead of following an edit instruction. "
                  "The card rides in both picture slots: the repaint's source, "
                  "and in the second slot its IPAdapter steering reference, so "
                  "the adapter chain the catalog advertises runs instead of "
                  "being spliced out. The result is right when the picture is "
                  "the described card: the four named shapes in their named "
                  "colours on the green background, flat and clean. It is wrong "
                  "when a shape, a colour or the background differs, or "
                  "anything extra appears."),
    "sd15-edit": ("This case proves the SD 1.5 edit workflow repaints the test "
                  "card from a description of the card itself, at the size that "
                  "model works at. The card rides in both picture slots: the "
                  "repaint's source, and in the second slot its IPAdapter "
                  "steering reference, so the adapter chain the catalog "
                  "advertises runs instead of being spliced out. The result is "
                  "right when the picture is the described card — the four named "
                  "shapes in their named colours on the green background — and "
                  "wrong when a shape, a colour or the background differs, or "
                  "anything extra appears."),
    "sd3-edit": ("This case proves the SD3 edit workflow repaints the test card "
                 "from a description of the card itself. The result is right when "
                 "the picture is the described card: the four named shapes in "
                 "their named colours on the green background, flat and clean. It "
                 "is wrong when a shape, a colour or the background differs, or "
                 "anything extra appears."),
    "sd3": ("This case proves the SD3 still workflow draws the named object from "
            "words alone. It takes in the bottle prompt, and the result is right "
            "when the picture is that bottle, centred on a plain white "
            "background, and nothing else. It is wrong when the object is a "
            "different one, is missing, or the picture carries extras."),
    "proportion-fix": ("This case proves the proportion-fix workflow fills a "
                       "masked centre with the plain background around it and "
                       "nothing else. It takes in the test card with its centre "
                       "masked out; the result is right when the card is whole "
                       "again — the centre plain green, the four shapes "
                       "untouched — and wrong when the fill invents content or "
                       "disturbs a shape."),
    "qwen3-vl-int8": ("This case proves the Qwen3 VL workflow can read a picture "
                      "it is shown. It takes in the test card and the question "
                      "below — which shapes and colours does it show — and the "
                      "result is right when its one-sentence answer names the "
                      "four shapes each with its own colour. It is wrong when it "
                      "misnames a shape or a colour, pairs a shape with another "
                      "shape's colour, or answers about a picture it was not "
                      "shown."),
    "hunyuan-2.1": ("This case proves the Hunyuan 2.1 mesh workflow builds a "
                    "coherent body from one reference picture. It takes in the "
                    "silhouette, and the result is right when the clay views show "
                    "one solid body of that figure's form and proportions. It is "
                    "wrong when the body is incomplete, doubled, or collapsed or "
                    "melted in any view."),
    "hunyuan-2.0-mv": ("This case proves the Hunyuan 2.0 multi-view mesh workflow "
                       "builds one body from four views of the same figure — "
                       "front, left, back and right. The result is right when the "
                       "clay views show one coherent body, the same body from "
                       "every side; it is wrong when the views are stitched into "
                       "a doubled, twisted or collapsed body."),
    "hunyuan-2.0-mv-turbo": ("This case proves the Hunyuan 2.0 multi-view turbo "
                             "workflow builds one body from four views of the same "
                             "figure — front, left, back and right — at its "
                             "turbo setting. The result is right when the clay "
                             "views show one coherent body, the same from every "
                             "side; it is wrong when the body comes back doubled, "
                             "twisted or collapsed."),
    "pixal3d-mv": ("This case proves the Pixal3D multi-view mesh workflow builds "
                   "one body from four views of the same figure — front, left, "
                   "back and right. The result is right when the clay views show "
                   "one coherent body, the same body from every side; it is "
                   "wrong when the views are stitched into a doubled, twisted or "
                   "collapsed body."),
    "hi3d-int8": ("This case proves the Hi3D int8 mesh workflow builds a coherent "
                  "body from one reference picture. It takes in the silhouette, "
                  "and the result is right when the clay views show one solid "
                  "body of that figure's form and proportions. It is wrong when "
                  "the body is incomplete, doubled, or collapsed or melted in "
                  "any view."),
    "direct3d-v3-1536": ("This case proves the Direct3D mesh workflow, at its "
                         "1536 size, builds a coherent body from one reference "
                         "picture. It takes in the silhouette, and the result is "
                         "right when the clay views show one solid body of that "
                         "figure's form and proportions. It is wrong when the "
                         "body is incomplete, doubled, or collapsed or melted in "
                         "any view."),
    "scunet-denoise": ("This case proves the SCUNet denoise workflow cleans a "
                       "noised picture without redrawing it. It takes in the "
                       "noised test card — the workflow takes no text prompt — "
                       "and the result is right when the same card comes back "
                       "clean and sharp, its shapes, colours and places "
                       "unchanged. It is wrong when anything is redrawn, moved "
                       "or recoloured under the cleaning."),
    "tile-seamless": ("This case proves the tile workflow makes a genuinely "
                      "seamless texture. It takes in the ask for a seamless "
                      "grass texture filling the whole frame; the result is "
                      "right when the material runs edge to edge, even and "
                      "clean, with no seam, streak or defect that would show "
                      "when the texture repeats. It is wrong when an object or "
                      "a border appears, or the join would show."),
    "wang-masked-edit": ("This case proves the wang masked-edit workflow blends "
                         "two materials into one seamless transition. It takes "
                         "in the grass and stone pictures and a mask; the "
                         "result is right when the two surfaces meet in a soft, "
                         "gradual join with no hard edge and no leftover mask "
                         "shape. It is wrong when the join is a hard line, or "
                         "one material swallows the other."),
    "frames-2d": ("This case proves the frames-2d workflow draws an animation "
                  "strip that holds together as one figure in motion. It takes "
                  "in the guide and asks for one horizontal strip of four "
                  "frames; the result is right when every frame shows the same "
                  "figure at the same size and in the same position, evenly "
                  "spaced. It is wrong when the figure changes size, drifts, "
                  "or is a different figure in any frame."),
    "guide-redraw": ("This case proves the guide-redraw workflow turns a guide "
                     "into a finished drawing that keeps the guide. It takes in "
                     "the flat silhouette guide and the description below; the "
                     "result is right when the drawing is that figure in that "
                     "pose, keeping the guide's outline and proportions. It is "
                     "wrong when the pose or proportions leave the guide."),
    "wan2.2-ti2v-5b": ("This case proves the Wan 2.2 video workflow animates the "
                       "first frame's subject without breaking it. It takes in "
                       "the silhouette as the first frame and the walk-in-place "
                       "ask; the result is right when the sampled frames show "
                       "that subject walking in place, centred and whole in "
                       "every one. It is wrong when the subject morphs into a "
                       "different one, melts, or frames come back blank."),
    "stable-audio-3": ("This case proves the Stable Audio workflow makes the "
                       "sound it is asked for. It takes in the door ask — a "
                       "short wooden door creak, then a soft thud — and the "
                       "result is judged on the drawn sound, since it cannot be "
                       "listened to here: right when a sound is really there "
                       "with a shape plausible for that cue, beginning, "
                       "sounding and ending within its length. It is wrong "
                       "when the result is silence, a flat clipped block of "
                       "noise, or a stub."),
    "ace-step-1.5-turbo": ("This case proves the ACE-Step workflow makes the "
                           "piece of music it is asked for. It takes in the "
                           "ambient ask in the tags words that model reads, "
                           "at a musical length; the result is right when the "
                           "drawn sound is a filled, even piece that begins, "
                           "sounds and ends within its length. It is wrong "
                           "when it is silence, a stub, or a flat clipped "
                           "block."),
    "sam3-segment": ("This case proves the SAM3 segmentation workflow cuts out "
                     "the part it is named. It takes in the silhouette and the "
                     "words 'the head'; the result is right when the mask "
                     "covers exactly the figure's head — the topmost part — "
                     "and wrong when the mask covers the whole figure, the "
                     "ground, or a different part. This is the cutout "
                     "pipeline's foundation case: every later cut stands on "
                     "the mask meaning what it names."),
}

# The action cases' purposes, by action: what each action's own case
# proves. (The catalog's `about` for the action is not read here any
# more: it describes what the feature does, and the sweep found it
# standing in for what the case proves — smooth's `about` describes
# the make-pictures-then-build pipeline and confesses it has never
# run live, while its cases declare proportion gates and are judged
# on a smoothed body.)
_ACTION_PURPOSE = {
    "generate": ("This case proves the generate action, driven through a "
                 "subject's recipe, produces the picture the step's description "
                 "asks for: the item's red glass potion bottle with a round body "
                 "and a cork stopper, named in the subject's Look so the "
                 "composed prompt a run records names a concrete thing. It is "
                 "wrong when the picture is a different object, or the recipe "
                 "path fails to compose the ask at all."),
    "icon": ("This case proves the icon action makes the subject's inventory "
             "icon: the red glass potion bottle, centred and readable at small "
             "size. It is wrong when the icon is unreadable at the size it "
             "will be used at, or shows a different object."),
    "variant": ("This case proves the variant action makes exactly the named "
                "change on an approved picture: the test card's blue circle "
                "becomes yellow, made exactly by the SD repaint's colour "
                "mechanism, and nothing else on the card changes. It is wrong "
                "when any other region of the card moves or changes colour."),
    "tile": ("This case proves the tile action generates a step's materials "
             "and makes them seamless: the smoke grass floor and the smoke "
             "stone path, each declared seamless. It is wrong when a seam "
             "shows in either material, or a material is not what its tile "
             "names."),
    "wang": ("This case proves the wang action builds a corner tileset "
             "joining two materials — the smoke grass and the smoke stone "
             "the setup's tile runs made and approved first. It is wrong "
             "when the transitions where the materials meet blur, mix the "
             "patches up, or break a tile."),
    "body": ("This case proves the body action builds a three-dimensional "
             "body from an approved front picture, on the character type, "
             "under the proportion gates the case itself declares. It is "
             "wrong when the build falls outside the declared bands, or the "
             "mesh keep rules drop or double the body."),
    "sound": ("This case proves the sound action makes the named cue through "
              "a subject's recipe: a short wooden door creak, then a soft "
              "thud, for the heavy wooden door in the subject's Look. The "
              "audio judge is existence and size by design, so the case "
              "proves the cue comes back as a real sound file of a plausible "
              "length — it is wrong when nothing, or a stub, comes back."),
    "preview": ("This case proves the preview action pairs a subject's two "
                "newest approved pictures into the one before-and-after sheet: "
                "the older captioned Before on the left, the newer captioned "
                "After on the right. It is wrong when the sheet is not exactly "
                "that pair under their captions."),
    "smooth": ("This case proves the smooth action takes a subject's "
               "existing three-dimensional body and returns the same body "
               "cleaner: its view pictures tuned against the proportion "
               "gates the case declares, its form and proportions kept "
               "inside those bands. It is wrong when the smoothed body "
               "drifts out of band, or smoothing melts, pinches or "
               "collapses part of it away."),
    "turnaround": ("This case proves the turnaround action makes the four "
                   "body pictures in one sheet run — the body recipe's "
                   "sheet composition — and registers each cut view as the "
                   "subject's picture for that view. It is wrong when a "
                   "view is missing, doubled, cut off, or not the same "
                   "figure as the other three."),
    "flatanim": ("This case proves the flatanim action makes a strip of "
                 "frames of the named effect — a burst of glowing blue "
                 "sparks, from the subject's approved picture of it — "
                 "consistent from frame to frame. It is wrong when the "
                 "frames disagree with each other, or the strip animates a "
                 "different effect."),
    "cutout": ("This case proves the cutout action cuts a character's "
               "approved picture into the named parts — back arm, torso, "
               "head, front arm — as full-canvas layers, completing what "
               "other parts hid, with the parts data a 2D skeleton needs. "
               "It is wrong when a named part is missing or incomplete, or "
               "the stacked layers do not make the whole character again."),
    "i2v": ("This case proves the i2v action prepares a video seed from the "
            "body step's approved front still — the picture and description "
            "for the walk clip — without changing the subject. It is wrong "
            "when the seed's subject or pose differs from the approved "
            "still it was prepared from."),
    "pixel": ("This case proves the pixel operation shrinks a picture to "
              "game size and keeps its colours clean: it feeds the "
              "silhouette fixture and is judged on the operation's own "
              "effect. It is wrong when the shrunk picture blends colours "
              "the source does not have, or loses the figure."),
    "frame": ("This case proves the frame operation centres a picture and "
              "trims its empty edges, writing the named output: it feeds "
              "the guide fixture. It is wrong when the figure is off-centre "
              "in the result, or the trim cuts into the figure or leaves "
              "the empty edges on."),
    "majority-vote": ("This case proves majority-vote downscales flat art "
                      "with no blended colours: each output cell takes the "
                      "majority colour of its supersampled source block. It "
                      "feeds the blocks fixture, and the speckle the judge "
                      "expects is derived from that fixture — it is wrong "
                      "when a cell takes a colour its block does not "
                      "majority-hold."),
    "palette-snap": ("This case proves palette-snap repaints a picture "
                     "using only the style-lock palette the case sets: it "
                     "feeds the test card against a seven-colour lock. It "
                     "is wrong when the result carries a colour outside the "
                     "lock, or the card's shapes are lost in the repaint."),
    "unfake": ("This case proves unfake recovers fake pixel art's true "
               "native grid — one real pixel per cell — from the fake "
               "fixture the case feeds. It is wrong when the rebuilt "
               "picture's grid is not the fixture's true grid, or cells "
               "blend across it."),
    "lone-cleanup": ("This case proves lone-cleanup repaints exactly the "
                     "lone pixels and spares the high-contrast detail: it "
                     "feeds the speckled fixture, whose planted strays and "
                     "spared pixels the judge counts by name. It is wrong "
                     "when a planted stray survives, or a spared detail "
                     "pixel is repainted."),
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

# The territory cases' purposes, by case id: what the case proves on
# its territory — the type's own recipe, prompt layers and step
# fields running live, which the action's own case on another type
# cannot see.
_TERRITORY_PURPOSE = {
    "action:generate@customization/piece": (
        "This case proves the generate action runs the customization "
        "type's piece step on its own recipe: a spread of four variants "
        "of the piece the step's notes name, with the best picked and "
        "approved the way a person's pick is. The item case cannot see "
        "this flow — the piece step's own field is its notes, and the "
        "spread-and-pick shape is the piece route's own."),
    "action:generate@building/views": (
        "This case proves the building type's linked view set: the hall "
        "is generated from the approved outside view of the same "
        "building, through the views step's declared link — the case "
        "proves the link, not two separate pictures. It is wrong when "
        "the hall is not the outside view's building inside."),
    "action:generate@story-scene/panels": (
        "This case proves the story-scene type's panel flow: the "
        "panels step's table drives two panels, and the judged run "
        "makes the character-slot panel's behind layer with the slot "
        "left empty for the character the game places into it. The "
        "whole type had no case before this one."),
    "action:generate@decoration/art": (
        "This case proves the generate action runs on the decoration "
        "type's own recipe and step fields, its Look naming the barrel "
        "the picture is checked against. A type with no case never "
        "runs its own recipes live; this is the decoration type's."),
    "action:generate@projectile/art": (
        "This case proves the generate action runs on the projectile "
        "type's own recipe and step fields, its Look naming the energy "
        "bolt the picture is checked against. A type with no case "
        "never runs its own recipes live; this is the projectile "
        "type's."),
    "action:generate@resource/art": (
        "This case proves the generate action runs on the resource "
        "type's own recipe and step fields, its Look naming the copper "
        "outcrop the picture is checked against. A type with no case "
        "never runs its own recipes live; this is the resource type's."),
    "action:generate@ui/art": (
        "This case proves the generate action runs on the ui type's "
        "own recipe and step fields, its Look naming the wooden panel "
        "the picture is checked against. A type with no case never "
        "runs its own recipes live; this is the ui type's."),
    "action:generate@biome/art": (
        "This case proves the generate action runs the biome type's "
        "art recipe, which asks for one seamless texture and carries "
        "no Look: the case pins the step's required tiles field to "
        "the floor tile, the material the run makes. It is wrong when "
        "the run returns an object picture instead of the seamless "
        "texture."),
    "action:body@npc/body": (
        "This case proves the body pipeline runs on the npc type: its "
        "own recipe and body step wiring, under the same declared "
        "gates as the character case. A broken npc-specific flow is "
        "exactly what it exists to catch; the character's cases "
        "cannot see it."),
    "action:body@enemy/model": (
        "This case proves the body pipeline runs on the enemy type: "
        "its own recipe and model step wiring, under the same declared "
        "gates as the character case. A broken enemy-specific flow is "
        "exactly what it exists to catch."),
    "action:body@sub-boss/model": (
        "This case proves the body pipeline runs on the sub-boss "
        "type: its own recipe and model step wiring, under the same "
        "declared gates as the character case. A broken "
        "sub-boss-specific flow is exactly what it exists to catch."),
    "action:body@boss/model": (
        "This case proves the body pipeline runs on the boss type: "
        "its own recipe and model step wiring, under the same "
        "declared gates as the character case. A broken boss-specific "
        "flow is exactly what it exists to catch."),
    "action:body@character/model": (
        "This case proves the body action's multi-view axis: four "
        "view pictures wired into the multi-view workflow — a "
        "different saved workflow from the single-front-picture "
        "builds — on the character type's model step, which no case "
        "walked before. It is wrong when the wiring drops a view, or "
        "the build falls outside the declared gates."),
    "action:smooth@npc/body": (
        "This case proves smooth runs on the npc type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the npc body step, under the body "
        "cases' gates."),
    "action:smooth@enemy/model": (
        "This case proves smooth runs on the enemy type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the enemy model step, under the "
        "body cases' gates."),
    "action:smooth@sub-boss/model": (
        "This case proves smooth runs on the sub-boss type: its "
        "recipe carries the views block smooth reads, and this case "
        "is that block's recurring run on the sub-boss model step, "
        "under the body cases' gates."),
    "action:smooth@boss/model": (
        "This case proves smooth runs on the boss type: its recipe "
        "carries the views block smooth reads, and this case is that "
        "block's recurring run on the boss model step, under the body "
        "cases' gates."),
    "action:rig@character/animation": (
        "This case proves rig in its pipeline home: the character's "
        "animation step, where the walk has built a real kept body, "
        "rigged into the posed blend animate renders from — with the "
        "build's measurements in the report beside the probe's. The "
        "action's own case proves only the report path on a subject "
        "with nothing to rig."),
    "action:edit@character/model": (
        "This case proves edit's refiner axis: the named direct3d "
        "choice routes the kept mesh through the Direct3D workflow "
        "instead of the default refiner, on the character type's "
        "model step — a second walk of that step. It is wrong when "
        "the refine runs through the default refiner, or the refined "
        "body falls outside the gates."),
}


@dataclass
class Case:
    id: str                      # workflow:<id>, action:<name>, a territory
                                 # case's action:<name>@<type>/<step>, an
                                 # op case's op:<op-id>[@<brick>], or a
                                 # command case's command:<command>
    kind: str                    # "workflow" | "action" | "op" | "command"
    label: str
    workflows: tuple[str, ...]   # catalog workflow ids the case exercises
    models: tuple[str, ...]      # weight files the case loads
    judge: str                   # a judge key judgeid knows ("video" = existence only, unjudged)
    color: bool = True           # colour expected in the output (the saturation floor applies)
    skip: str | None = None      # declared untested, with the reason coverage shows
    run: dict = field(default_factory=dict)
    base: str | None = None      # the base model/checkpoint among `models`, when one is known
                                 # (the catalog lists it first); the scheduler groups on it
    fingerprint: str = ""
    parts: dict = field(default_factory=dict)  # the fingerprint's payload, by part name:
                                 # what the fingerprint is made of, kept so a run can record
                                 # it and `dd smoke --why` can name the part that changed
    scenario: str = ""           # what the case tests, in plain words, for the VL review
                                 # (see the scenario tables above); fingerprinted for
                                 # the cases the review reads (issue #935)
    purpose: str = ""            # what the case proves, in plain words, for the person
                                 # reviewing its result (see the purpose table above);
                                 # never fingerprinted — no judge reads it


def declarations() -> dict:
    if not DECL_FILE.is_file():
        return {"workflows": {}, "actions": [], "ops": [], "commands": []}
    doc = yamlio.load(DECL_FILE) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{DECL_FILE.name}: the smoke declarations must be a mapping")
    return {"workflows": dict(doc.get("workflows") or {}),
            "actions": list(doc.get("actions") or []),
            "ops": list(doc.get("ops") or []),
            "commands": list(doc.get("commands") or [])}


def _hash(payload: object) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]


def _file_hash(path: Path | None) -> str:
    if path is None or not path.is_file():
        return "missing"
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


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


class _FixtureMaterial:
    """The drawn fixture material the cases feed, rendered on first ask
    and hashed. A fixture's *name* was always part of a case's definition,
    but its drawn content was not — redraw the test card and every case
    feeding it kept a fresh pass on a picture it never saw (issue #346).
    The drawings are deterministic (fixtures.py), so the hash is a fact
    about the drawing, not about the moment it was rendered: the same
    fixture renders to the same bytes in any process. Rendering is per
    fixture and on demand — a case that feeds nothing renders nothing,
    and one derivation renders each fixture it needs at most once."""

    def __init__(self) -> None:
        self._folder: tempfile.TemporaryDirectory | None = None
        self._hashes: dict[str, str] = {}

    def hash(self, name: str) -> str:
        if name not in self._hashes:
            if self._folder is None:
                self._folder = tempfile.TemporaryDirectory()
            path = fixtures.write_fixture(name, Path(self._folder.name))
            self._hashes[name] = _file_hash(path)
        return self._hashes[name]

    def hashes(self, names) -> dict[str, str]:
        return {name: self.hash(name) for name in dict.fromkeys(names)}

    def close(self) -> None:
        if self._folder is not None:
            self._folder.cleanup()
            self._folder = None


def _fixture_hashes(material: _FixtureMaterial | None, names) -> dict[str, str]:
    """The fixture-material component of one case's fingerprint: the
    hashes of the fixtures it feeds, by name. A derivation passes one
    shared material; a case built on its own renders just its own."""
    if material is not None:
        return material.hashes(names)
    fresh = _FixtureMaterial()
    try:
        return fresh.hashes(names)
    finally:
        fresh.close()


def _run_size(w: dict, decl: dict) -> tuple[int, int] | None:
    """The smallest sane run size that does not change what is being tested:
    a declared size wins; a model with a native pool runs at its pool (running
    SDXL at 512 would test a size it was never made for); anything else that
    takes a size runs at 512. Workflows without size inputs get None."""
    inputs = {i[3:] for i in w.get("inputs") or []}
    if not {"width", "height"} <= inputs:
        return None
    if decl.get("size"):
        return (int(decl["size"][0]), int(decl["size"][1]))
    native = w.get("native_px")
    if native:
        side = min(int(native), 1024)
        return (side, side)
    return (512, 512)


def _workflow_case(w: dict, decl: dict, material: _FixtureMaterial | None = None) -> Case:
    kind = w["kind"]
    inputs = {i[3:] for i in w.get("inputs") or []}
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
    prompt, negative = _KIND_ASK.get(kind, (None, None))
    if w["id"] in _WORKFLOW_ASK:
        prompt = _WORKFLOW_ASK[w["id"]]
    if w["id"] in REPAINT_EDITS:
        negative = REPAINT_NEGATIVE
    if w["id"] in SD_REFERENCE_STILLS:
        negative = SD_REFERENCE_NEGATIVE
    if kind == "review":
        prompt = REVIEW_ASK
    run = {"driver_kind": kind, "workflow": w["id"], "size": _run_size(w, decl),
           "pictures": pictures, "mask": "mask" if "mask" in inputs and kind in ("inpaint", "wang-tile") else None,
           "mesh": "figure_mesh" if kind == "refine" else None,
           "prompt": prompt,
           "seconds": _WORKFLOW_SECONDS.get(w["id"], 2.0 if kind == "audio" else None)}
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
        run["frames"] = FRAMES_COUNT
    # Only a case that overrides the recipe's negative carries the key: the
    # run dict is fingerprinted, and a case whose ask did not change must
    # keep the fingerprint it already had.
    if negative is not None:
        run["negative"] = negative
    if kind == "edit":
        # An edit case's ask is a complete instruction about the given
        # picture, so it travels alone (the run driver's solo, the way the
        # review and segment asks do): the scratch game's style lock is a
        # still-life lock — "one clear subject … One object, centered,
        # plain background" — and laid in front of "keep the red square,
        # the yellow triangle, the purple rectangle and the green
        # background exactly as they are" it tells the model to make the
        # one object the instruction exists to preserve four of (issue
        # #572, Vira's flag on the Klein edit case). The still cases keep
        # the lock — one clear subject is their point. Declared here, in
        # the definition, so the changed composition stales the edit
        # cases once and they re-run under it; a negative the case
        # carries (the repaints') still travels with its ask.
        run["solo"] = True
    if kind == "inpaint":
        # The inpaint case's ask is the same class as the edit ask: a
        # complete instruction about the given picture ("Fill the masked
        # centre … Keep the red square, the blue circle, the yellow
        # triangle and the purple rectangle exactly as they are"), so it
        # travels alone too. The #596 solo was keyed to the edit kind
        # only, so this case still composed under the still-life lock —
        # "one clear subject … One object, centered, plain background" in
        # front of an instruction whose whole point is the four shapes
        # already there — with the item recipe's "extra subject" negative
        # negating those protected shapes a second time: the #572
        # pattern, on the inpaint kind (issue #624). Declared here, in
        # the definition, so the changed composition fingerprints the
        # case and it stales once and re-runs under it; the case names no
        # negative of its own, so none travels. Production inpaint runs
        # keep the lock: a run passes solo only when its ask is the whole
        # composition, and a production ask is composed from the recipe,
        # not a complete instruction standing on its own.
        run["solo"] = True
    if kind in ("tile", "wang-tile"):
        # A texture case's ask is a material ask, not an item ask: the
        # tile ask demands a surface "filling the whole frame edge to
        # edge … no objects" and the Wang ask a blend that "fills the
        # whole frame, no objects" — the same still-life lock the edit
        # cases shed above ("one clear subject … One object, centered,
        # plain background") contradicts both word for word, and the
        # item recipe's negative it travels with negates "scenery" in
        # front of a ground texture (issue #623, the smoke prompt
        # audit — the #572 family #596 fixed for edits only). So these
        # asks travel alone too: the prompt stands as written, and with
        # no negative of their own the recipe's does not ride along.
        # Declared here, in the definition, so the changed composition
        # stales the two texture cases once and they re-run under it.
        run["solo"] = True
    if w["id"] == "frames-2d":
        # The frames-2d case's ask is a strip ask, not an item ask: it
        # draws the same subject four times, side by side in one
        # horizontal strip — the arrangement the item recipe's negative
        # negates twice over ("extra subject" against the subject
        # repeated in every frame, "collage" against the multi-panel
        # strip itself), under a lock whose "One object, centered"
        # contradicts a subject deliberately spread across the frame
        # (issue #627, the smoke prompt audit — the #572 family). So
        # this ask travels alone too, and with no negative of its own
        # the recipe's does not ride along. Scoped to this workflow,
        # not the frames kind: guide-redraw shares the kind, and its
        # ask — one standing figure, centred — is what the lock
        # describes, so its composition stands as it is. Declared
        # here, in the definition, so the changed composition stales
        # the frames-2d case once and it re-runs under it. Production
        # frames runs keep the lock: solo is the smoke case's
        # declaration, not the kind's.
        run["solo"] = True
    if kind == "multi-ref-still":
        # A multi-reference case's ask is an arrangement, not an item
        # ask: the standing figure from the first reference with the
        # second reference's four named shapes arranged around it, the
        # figure keeping the third reference's outline and pose —
        # five subjects by design. The still-life lock the still cases
        # keep ("one clear subject … One object, centered, plain
        # background") contradicts it word for word — its "plain
        # background" even stands in front of the ask's own specified
        # magenta ground — and the still negative the kind used to
        # carry negates "extra subject" and "collage" against the very
        # arrangement the positive asks for (issue #625, the smoke
        # prompt audit — the #572 family #596 fixed for edits, #623
        # for the texture kinds). So this ask travels alone too: the
        # prompt stands as written, and the kind carries no negative
        # of its own (see _KIND_ASK above), so the still negative —
        # which stays the still kind's alone — no longer rides along.
        # Declared here, in the definition, so the changed composition
        # stales the two multi-ref cases once and they re-run under it.
        run["solo"] = True
    if w["id"] in SD_REFERENCE_STILLS:
        # A reference-steered still's ask names its picture's whole
        # content — four separate shapes on a green ground, taken from
        # the reference — so the still-life lock contradicts it the
        # same way it contradicted the edit and texture asks above:
        # "one clear subject … One object, centered, plain background"
        # in front of "a red square, a blue circle, a yellow triangle
        # and a purple rectangle" tells the model to centre one object
        # where the ask puts four shapes on a ground that is not the
        # lock's plain one (issue #626, the smoke prompt audit — the
        # #572 family). The ask travels alone, the way the edit asks
        # do; the negative it carries is its own (SD_REFERENCE_NEGATIVE,
        # above), the still's list with the entries that negate a
        # four-shape arrangement removed. The canonical still cases
        # keep the lock — one clear subject is their point. Declared
        # here, in the definition, so the changed composition stales
        # the three cases once and they re-run under it.
        run["solo"] = True
    # The skip is not part of the fingerprint: it is scheduling state (whether
    # the case runs, and why not), not part of what the case tests — the rest
    # of the declaration (size, model steer) changes what a run does and
    # stays. A case whose skip is added, removed or merely reworded must keep
    # the fingerprint it already had, or un-skipping a case would stale the
    # very passes that earned the un-skip (issue #339).
    # The row is fingerprinted by the parts that change what a run does or
    # loads: its identity, kind, file, inputs and native size, and of its
    # models dict only the weight files — the dict's other half, `plain`,
    # is the display name the studio and the build list show, so rewording
    # it is an administrative edit and must not stale the case (the same
    # rule as the skip below; issue #344).
    row_part = {k: w.get(k) for k in ("id", "kind", "file", "inputs", "native_px")}
    row_part["models"] = list((w.get("models") or {}).get("files") or [])
    # The fixture material the run feeds, hashed from the drawings
    # themselves: a case goes stale when a fixture it consumes is
    # redrawn, exactly as it does when its workflow file changes — and
    # a fixture it does not consume costs it nothing (issue #346).
    fed = list(run["pictures"])
    if run["mask"]:
        fed.append(run["mask"])
    if run["mesh"]:
        fed.append(run["mesh"])
    judge = _WORKFLOW_JUDGE.get(w["id"], _KIND_JUDGE.get(kind, "picture"))
    # The judge is part of what the case tests — a case judged by a
    # different judge is a different test of the same run — so it rides
    # in the fingerprint like the run and the fixtures do. Adding it
    # stales every case once: the currency cost of a component that was
    # missing, the same trade the fixture hashing made (issue #346).
    # And the part is the judge's identity, not only its name (issue
    # #717): the code behind the verdict and, for reviewed cases, the
    # review's model and contract, so a judge fix stales the cases the
    # judge reads instead of leaving its old verdicts standing.
    payload = {"file": _file_hash(shared("workflows") / w["file"]) if w.get("file") else "missing",
               "row": row_part,
               "run": run, "decl": {k: v for k, v in decl.items() if k != "skip"},
               "fixtures": _fixture_hashes(material, fed), "judge": judgeid.part(judge)}
    # The scenario the review judges against rides the same way
    # (issue #935): for a case the review reads, the words are part
    # of what the case tests, so rewording one stales the runs whose
    # reviews were rendered against the old words.
    scenario = _WORKFLOW_SCENARIO.get(w["id"]) or _KIND_SCENARIO.get(kind, "")
    scenario_part = _scenario_part(judge, scenario)
    if scenario_part is not None:
        payload["scenario"] = scenario_part
    files = tuple((w.get("models") or {}).get("files") or [])
    return Case(id=f"workflow:{w['id']}", kind="workflow", label=w["label"],
                workflows=(w["id"],), models=files, base=files[0] if files else None,
                judge=judge,
                # A declared colour waiver, the action cases' rule: the
                # case's output is legitimately near-grayscale (a guide
                # redraw's silhouette drawing), so the picture judge's
                # colour floor does not apply to it.
                color=bool(decl.get("color", True)),
                skip=(decl.get("skip") or None),
                run=run, fingerprint=_hash(payload), parts=payload,
                scenario=scenario,
                purpose=_WORKFLOW_PURPOSE.get(w["id"], ""))


def _action_case(decl: dict, case_id: str | None = None,
                 material: _FixtureMaterial | None = None) -> Case:
    action = str(decl["action"])
    if case_id is None:
        # A declaration built on its own is the action's own case;
        # derive_cases passes a territory id for later declarations.
        case_id = f"action:{action}"
    spec = catalog.actions().get(action) or {}
    # The workflows the action's kind can pick: coverage by family, so the case
    # names the models its runs may load (the pick depends on the profile).
    kind = spec.get("workflow_kind")
    workflows = tuple(w["id"] for w in catalog.workflows() if kind and w["kind"] == kind and w.get("file"))
    models = tuple(sorted({f for w in catalog.workflows() if w["id"] in workflows
                           for f in (w.get("models") or {}).get("files") or []}))
    judge = {"tile": "tile", "wang": "wang", "body": "mesh", "smooth": "mesh",
             "pixel": "pixel", "frame": "frame", "majority-vote": "majority",
             "palette-snap": "palette", "unfake": "unfake", "lone-cleanup": "lone",
             "outline": "outline", "shade-steps": "shades", "normal-map": "normal",
             "material-maps": "material",
             "proportion": "check", "correct": "correct", "preview": "preview",
             "variant": "card",
             # The report actions: their results are reports, not files —
             # the mesh checker's reading, the rig action's report, the
             # tune loop's and the checklist check's own verdicts, the
             # reference description, the exported document. Each gets
             # the judge that reads its report (see verdicts.py).
             "mesh": "mesh-check", "rig": "report", "tune": "tune",
             "review": "reviewed", "reference": "describe", "export": "export",
             # Edit's kept product is the refined model copy; guide-redraw
             # is judged against the guide it was fed, like its workflow.
             "edit": "mesh", "guide-redraw": "guide",
             # Flatanim's kept product is the packed down-sheet: the
             # sheet judge reads it against the strip spec the handler
             # records, not as a plain picture (issue #460).
             "flatanim": "downsheet",
             # The sheet action's kept product is the packed sheet
             # itself, one per approved clip: the same sheet judge
             # reads each against the per-clip spec the handler
             # records, under its own judge kind — "downsheet" names
             # flatanim's strip, and the two actions' cases stay
             # distinct in every judge-keyed surface (issue #1074).
             "sheet": "sheet",
             "sound": "audio"}.get(action, "picture")
    # Declared inputs: an argument fed from a fixture, or from a saved
    # workflow file ("workflow:<id>", resolved to its file here so the
    # fingerprint names it). The runner copies the file into the scratch
    # game and passes its path as that argument.
    inputs: dict[str, str] = {}
    fed_fixtures: list[str] = []
    fed_files: dict[str, str] = {}
    for arg, source in (decl.get("inputs") or {}).items():
        source = str(source)
        if source.startswith("workflow:"):
            row = catalog.workflow(source.split(":", 1)[1]) or {}
            if not row.get("file"):
                raise ValueError(f"smoke case {action}: no saved workflow file for {source}")
            inputs[str(arg)] = f"workflow-file:{row['file']}"
            # The resolved name was always fingerprinted; the file's
            # bytes now are too — editing the graph an action case feeds
            # re-proves the case, the way it does on the workflow path
            # (issue #347).
            fed_files[str(arg)] = _file_hash(shared("workflows") / row["file"])
        else:
            inputs[str(arg)] = source
            fed_fixtures.append(source)
    run = {"action": action, "type": str(decl["type"]), "step": str(decl["step"]),
           "args": dict(decl.get("args") or {}), "data": dict(decl.get("data") or {}),
           "setup": list(decl.get("setup") or []), "inputs": inputs,
           "offer": bool(decl.get("offer")), "palette": [list(c) for c in decl.get("palette") or []],
           "model": str(decl["model"]) if decl.get("model") else None,
           "reference": str(decl["reference"]) if decl.get("reference") else None,
           "pick": str(decl["pick"]) if decl.get("pick") else None,
           "expect": expects.action_expect(action)}
    # A setup runs after the runner's walk to the case's own step, and
    # the walk finishes every earlier step — so a setup naming another
    # step posts its job to a step the walk has approved and locked,
    # and the studio refuses it (409, "… is approved. Reopen it to
    # change it."): the case conflicts with itself, the defect #464
    # fixed in i2v and #472 in cutout. Refuse it here, at derivation,
    # in plain words, rather than 200+ seconds into a live run.
    for setup in run["setup"]:
        setup_step = str(setup.get("step") or run["step"])
        if setup_step != run["step"]:
            raise ValueError(
                f"smoke case {case_id}: its setup runs {setup.get('run')} on the "
                f"{setup_step} step, but setups run after the walk to the case's "
                f"own step ({run['step']}), and the walk finishes every earlier "
                "step — a job posted to a finished step is refused by the "
                "step lock, so the case would conflict with itself; declare "
                "the setup on the case's own step, or drop it if the walk "
                "already leaves what the handler needs")
    # A pick declaration (`pick: best`) tells the runner to judge every
    # picture the run makes, keep the best, and approve it the way a
    # person's pick does (issue #487). The runner honours it on the
    # picture judge's path — the one path that holds a spread of
    # pictures to pick from — so a pick word the runner does not know,
    # or a pick on a case another judge reads, is refused here in
    # plain words rather than declared and silently never happening.
    if run["pick"] is not None and run["pick"] != "best":
        raise ValueError(
            f"smoke case {case_id}: pick {run['pick']!r} is not a pick the runner "
            "knows — the one pick is 'best' (judge every picture the run makes, "
            "keep the best, approve it)")
    if run["pick"] is not None and judge != "picture":
        raise ValueError(
            f"smoke case {case_id}: it declares a pick, but the {action} action is "
            f"read by the {judge} judge, which holds no spread of pictures to "
            "pick from — a pick belongs on a picture-judged case")
    # The base model is known only when the action's whole family shares one
    # (tile, wang); a family spanning several bases (generate, body) leaves it
    # unknown rather than guessed — the scheduler groups on what is known.
    bases = {(catalog.workflow(wid).get("models") or {}).get("files", [None])[0]
             for wid in workflows if catalog.workflow(wid)}
    if case_id == f"action:{action}":
        label = f"{spec.get('label', action)} (studio action)"
    else:
        # A territory case: the label names the territory it exercises, so
        # a coverage line never reads as the action's own case.
        label = (f"{spec.get('label', action)} (studio action, "
                 f"{decl['type']} / {decl['step']})")
    # The action's own catalog row, fingerprinted by the parts that change
    # what a run does — the workflow rows' idiom (issue #347): what the
    # action makes and takes, whether it runs through a recipe and a
    # composed prompt, the op chain an ops action executes, its prepare
    # flag and prefill source, and the functional shape of its job fields
    # (a field's name, kind, default, options and limits — not its label
    # or question prose). The row's label, about prose, milestone port,
    # family grouping, inputs prose, wired flag and GPU need are display,
    # bookkeeping or scheduling: a run is not different for them, so they
    # stay out, the way a workflow row's label and needs stay out.
    row_part = {k: spec.get(k) for k in ("makes", "takes", "subject", "recipe", "prompt",
                                         "workflow_kind", "ops", "prepare", "prefill_from")}
    row_part["fields"] = [{k: f.get(k) for k in ("name", "kind", "default", "options",
                                                 "required", "min", "max", "fill")}
                          for f in spec.get("fields") or []]
    # The scratch game is the starter template copied fresh (smoke/runner.py),
    # so the recipe and type files a case runs through are the template's:
    # hash both, the _file_hash way — a step with no recipe hashes as
    # "missing", so a recipe being written for it stales the case too
    # (coverage audit gap 6, issue #386).
    template = PKG_DIR / "templates" / "game" / "depthdriver"
    recipe_hash = _file_hash(template / "recipes" / str(decl["type"]) / f"{decl['step']}.yaml")
    type_hash = _file_hash(template / "types" / f"{decl['type']}.yaml")
    # The family is a set — the models beside it are already a
    # sorted set — so the fingerprint names it sorted: the order
    # workflows sit in the catalog file is layout, not part of
    # what the case tests, and reordering the catalog must not
    # stale every action case in the family (issue #344).
    # The skip is scheduling state, not part of what the case tests —
    # the workflow cases' rule (issue #339) applies to action
    # declarations the same way, so it stays out of the payload the
    # fingerprint is made of.
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "workflows": sorted(workflows), "models": models,
               "inputs": run["inputs"], "expect": run["expect"],
               "fixtures": _fixture_hashes(material, fed_fixtures),
               "input_files": fed_files, "action": row_part, "judge": judgeid.part(judge),
               "recipe_file": recipe_hash, "type_file": type_hash}
    # A territory case carries its territory's own scenario (issue
    # #1076); the action's own case reads the action tables.
    scenario = (_TERRITORY_SCENARIO.get(case_id, "")
                if case_id != f"action:{action}"
                else _ACTION_SCENARIO.get(action, ""))
    # The scenario the review judges against is part of the
    # fingerprint for the cases the review reads (issue #935), on
    # the workflow cases' rule above.
    scenario_part = _scenario_part(judge, scenario)
    if scenario_part is not None:
        payload["scenario"] = scenario_part
    return Case(id=case_id, kind="action",
                label=label, workflows=workflows,
                models=models, base=bases.pop() if len(bases) == 1 else None,
                judge=judge, run=run,
                # A declared colour waiver: the case's output is legitimately
                # near-grayscale (the animation family's clay mannequin), so
                # the picture judge's colour floor does not apply to it.
                color=bool(decl.get("color", True)),
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload,
                # The purpose is the territory's own or the action's
                # (issue #1076); the catalog `about` survives only as
                # the fallback for an action the tables have not
                # reached — the derived cases are pinned to the tables
                # by the tests, so the fallback never fires on them.
                scenario=scenario,
                purpose=(_TERRITORY_PURPOSE.get(case_id)
                         or _ACTION_PURPOSE.get(action)
                         or str(spec.get("about") or "")))


# What each op case tests, in plain words — the grid fixtures carry the
# detail (fixtures.GRIDS); these say what the planted grid proves.
_OP_SCENARIO = {
    "layout-connect": ("A layout grid with one-cell gaps between filled cells — vertical, "
                       "horizontal and diagonal. The gaps are bridged, and nothing else "
                       "in the grid changes."),
    "layout-grow": ("A layout grid where one empty cell has three filled neighbours and "
                    "another a filled opposite pair: those two fill. Cells with two "
                    "adjacent or one filled neighbour stay empty, and a solid block is "
                    "untouched."),
    "layout-retract": ("A layout with a solid body and one-cell-wide spurs pointing "
                       "east, north and south: the spurs retract tip-first and the body "
                       "is untouched."),
    "layout-smooth": ("A layout with a lone cell, a one-cell hole, a notch and a tip: "
                      "the lone cell and the tip are removed, the hole and the notch "
                      "are filled, and nothing else changes."),
    "layout-sprinkle": ("A layout with isolated filled cells, run from the recorded seed: "
                        "two new cells land beside a planted cell and one lands alone in "
                        "open field, exactly as the seed deals them, and the rest of "
                        "the field stays empty."),
    "layout-cleanup": ("One planted layout run through the whole cleanup recipe — "
                       "connect, sprinkle, grow, smooth, retract in sequence under one "
                       "shared seed. Every stage changes the grid: connect bridges a "
                       "gap, sprinkle's fills give grow two cells no earlier stage "
                       "could take, smooth squares the connected column and marches "
                       "its notch fills along the spur's flanks, and retract prunes "
                       "the dead ends left behind, the spur's tip among them."),
    "marching-squares": ("A point grid whose sixteen 2x2 neighbourhoods are exactly the "
                         "sixteen marching-squares masks, each once: every tile comes "
                         "back as the mask of its corners, and the wang TileSet file "
                         "is written."),
}

# What each op case proves, in plain words — by brick id, or by op id
# for the brickless case. (The op's `about` described the op for all
# its brick cases alike; each brick's case proves its own brick's
# distinctive behaviour, which is the statement its reviewer needs.)
_OP_PURPOSE = {
    "layout-connect": ("This case proves the connect brick bridges one-cell gaps — "
                       "vertical, horizontal and diagonal — in the planted layout, "
                       "and changes nothing else in the grid."),
    "layout-grow": ("This case proves the grow brick fills exactly the cells its "
                    "neighbour rules name — the cell with three filled neighbours "
                    "and the one with a filled opposite pair — and leaves every "
                    "other cell as planted."),
    "layout-retract": ("This case proves the retract brick prunes one-cell-wide "
                       "spurs tip-first — east, north and south — and leaves the "
                       "solid body they pointed from untouched."),
    "layout-smooth": ("This case proves the smooth brick removes the lone cell "
                      "and the tip, fills the one-cell hole and the notch, and "
                      "changes nothing else in the planted layout."),
    "layout-sprinkle": ("This case proves the sprinkle brick deals exactly the "
                        "cells the recorded seed deals — two beside a planted "
                        "cell, one alone in open field — and leaves the rest of "
                        "the field empty."),
    "layout-cleanup": ("This case proves the cleanup recipe's stages each do work "
                       "in sequence under one shared seed — connect, sprinkle, "
                       "grow, smooth, retract — the pass-through failure a "
                       "single-brick case cannot see, where one stage silently "
                       "hands the next an unchanged grid."),
    "marching-squares": ("This case proves the marching-squares dressing reads "
                         "every one of the sixteen 2x2 neighbourhoods in the "
                         "planted point grid back as its own mask, each once, "
                         "and writes the wang TileSet file."),
}


def _op_case(decl: dict) -> Case:
    """One declared op case: a programmatic op run on a planted grid and
    judged by exact grid equality (verdicts.judge_grid). The op is looked
    up in the registry — a declaration naming no op, or a layout-rules
    declaration naming no brick, is refused here in plain words rather
    than failing obscurely at run time."""
    from depthdriver.catalog import bricks as bricks_mod
    from depthdriver.ops.core import builtin_ops

    op_id = str(decl["op"])
    op = builtin_ops().get(op_id)
    if op is None:
        raise ValueError(f"smoke op case: no op called {op_id!r} in the registry")
    brick_id = str(decl["brick"]) if decl.get("brick") else None
    seed = int(decl.get("seed") or SEED)
    planted, expect = fixtures.grid_fixture(str(decl["grid"]))
    brick_part = None
    if op_id == "layout-rules":
        if not brick_id:
            raise ValueError("smoke op case: a layout-rules case names the brick it runs "
                             "(brick: in smoke.yaml)")
        # The in-repo brick the case tests: resolved with a root that has
        # no game bricks of its own, so the shipped brick is the one found
        # wherever derivation runs — the brick-file analog of the action
        # cases' template hashes.
        doc = bricks_mod.resolve_brick(PKG_DIR, brick_id)
        rules_name = str(doc.get("rules") or "rules.yaml")
        brick_part = {"id": brick_id, "version": doc.get("version"),
                      "brick_file": _file_hash(Path(str(doc["_path"]))),
                      "rules_file": _file_hash(Path(str(doc["_dir"])) / rules_name)}
        label = f"{doc.get('label', brick_id)} (layout brick, via the layout-rules op)"
        settings = {"brick": brick_id, "seed": seed, "cell": 16}
        case_id = f"op:{op_id}@{brick_id}"
        scenario = _OP_SCENARIO.get(brick_id, "")
    elif op_id == "marching-squares":
        label = f"{op.label} (op)"
        settings = {"second_color": "#e6e6e6", "size": 32}
        case_id = f"op:{op_id}"
        scenario = _OP_SCENARIO.get(op_id, "")
    else:
        raise ValueError(f"smoke op case: the op-case footing covers layout-rules and "
                         f"marching-squares, not {op_id!r} — a case for another op "
                         "needs its planted material and judge settled first")
    run = {"op": op_id, "brick": brick_id, "grid": str(decl["grid"]), "seed": seed,
           "settings": settings, "planted": planted, "expect": expect}
    # The op's registry row, fingerprinted by the parts that change what a
    # run does — a setting's name, kind, default and choices, the workflow
    # and action rows' idiom; the label and help prose are display and stay
    # out. The skip stays out too, the other kinds' rule (issue #339).
    op_part = {"id": op.id,
               "params": [{"name": p.name, "kind": p.kind, "default": p.default,
                           "choices": list(p.choices)} for p in op.params]}
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "op": op_part, "brick": brick_part, "run": run, "judge": judgeid.part("grid")}
    return Case(id=case_id, kind="op", label=label, workflows=(), models=(),
                judge="grid", color=False, run=run,
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload, scenario=scenario,
                purpose=_OP_PURPOSE.get(brick_id or op_id) or op.about or "")


def _game_rel(raw: object, key: str) -> str:
    """A path the command case plants inside the scratch game. Absolute
    paths and `..` are refused: the runner writes the file under the
    game root, and a path that climbs out would not be the plant the
    declaration names."""
    text = str(raw or "")
    path = Path(text)
    if not text or path.is_absolute() or ".." in path.parts:
        raise ValueError(
            f"smoke command case: {key} must name a file inside the scratch game, not {text!r}")
    return path.as_posix()


def _command_case(decl: dict) -> Case:
    """One declared command case. The footing covers export-dataset: a
    scratch game with one approved picture and one rejected picture, the
    dataset written in-process, the manifest judged for its accounting
    (issue #1080). Another command needs its plant and judge settled
    before a declaration of it is accepted — the op-case rule."""
    from depthdriver.data import dataset as dataset_mod

    command = str(decl.get("command") or "")
    if command != "export-dataset":
        raise ValueError(
            "smoke command case: the command-case footing covers export-dataset, "
            f"not {command!r} — a case for another command needs its planted "
            "material and judge settled first")
    for key in ("type", "subject", "name"):
        if not str(decl.get(key) or "").strip():
            raise ValueError(f"smoke command case: export-dataset names {key} (in smoke.yaml)")
    approved = _game_rel(decl.get("approved"), "approved")
    rejected = _game_rel(decl.get("rejected"), "rejected")
    if approved == rejected:
        raise ValueError("smoke command case: the approved and rejected pictures must be different files")
    resolution = int(decl.get("resolution") or 512)
    no_trigger = bool(decl.get("no_trigger", True))
    dataset_name = str(decl.get("dataset") or "smoke")
    expect = {"schema": dataset_mod.DATASET_SCHEMA, "entries": 1, "excluded": 1,
              "approved": approved, "rejected": rejected,
              "rejected_reason": "rejected in review", "quiet": []}
    run = {"command": command, "type": str(decl["type"]), "subject": str(decl["subject"]),
           "name": str(decl["name"]), "approved": approved, "rejected": rejected,
           "resolution": resolution, "no_trigger": no_trigger, "dataset": dataset_name,
           "expect": expect}
    # The exporter's own file, the brick-file analog: editing dataset.py
    # re-proves the case. The hash is of the file's bytes, a fact about
    # the checkout, never a machine path.
    dataset_part = {"schema": dataset_mod.DATASET_SCHEMA,
                    "file": _file_hash(Path(dataset_mod.__file__))}
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "run": run, "dataset": dataset_part, "judge": judgeid.part("dataset")}
    return Case(id=f"command:{command}", kind="command",
                label="export-dataset (data command)", workflows=(), models=(),
                judge="dataset", color=False, run=run,
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload,
                scenario=("A scratch game with one approved picture and one rejected "
                          "picture: the dataset holds the approved picture, names the "
                          "rejected one with its reason, and every left-out row has a "
                          "reason. The manifest is schema dd.dataset/1."),
                purpose=("Proves export-dataset accounts for a scratch game's pictures: "
                         "approved ones go in, and the rest are named with a reason."))


def derive_cases() -> list[Case]:
    """Every smoke case: one per saved workflow, plus the declared action cases.
    A workflow with no saved file gets no case — coverage reports it as missing.

    Action declarations derive in file order: the first declaration for an
    action is the action's own case (`action:<name>`); each later one is a
    territory case (`action:<name>@<type>/<step>`). Op declarations derive
    after them, in file order. Command declarations derive last, in file
    order. Two cases may never
    share an id — the ledger keys its entries by id, so a shared id would
    have two cases reading each other's runs as their own. A collision is
    refused here, in plain words, rather than corrupting the record."""
    decls = declarations()
    out: list[Case] = []
    # One fixture material for the whole derivation: each fixture the
    # cases feed is rendered and hashed at most once, however many
    # cases consume it.
    material = _FixtureMaterial()
    try:
        for w in catalog.workflows():
            if not w.get("file") or not (shared("workflows") / w["file"]).is_file():
                continue
            out.append(_workflow_case(w, dict(decls["workflows"].get(w["id"]) or {}), material))
        seen_actions: set[str] = set()
        for decl in decls["actions"]:
            action = str(decl["action"])
            if action in seen_actions:
                case_id = f"action:{action}@{decl['type']}/{decl['step']}"
            else:
                seen_actions.add(action)
                case_id = f"action:{action}"
            out.append(_action_case(decl, case_id, material))
        for decl in decls.get("ops") or []:
            out.append(_op_case(decl))
        for decl in decls.get("commands") or []:
            out.append(_command_case(decl))
    finally:
        material.close()
    by_id: dict[str, Case] = {}
    for case in out:
        if case.id in by_id:
            raise ValueError(
                f"smoke case {case.id} is declared twice — two cases with one id "
                "would share one ledger entry; give the second declaration a "
                "different type or step, or remove it")
        by_id[case.id] = case
    return out


def fingerprint_parts(case: Case) -> dict:
    """The case's fingerprint, part by part, in plain JSON shapes (tuples
    become lists): the values a run records in the ledger so that a later
    `dd smoke --why` can compare them against the case as it stands then
    and name the part that moved. The parts together hash to the case's
    fingerprint — they are the payload it was computed from."""
    return json.loads(json.dumps(case.parts, default=str))


def case_by_id(cases: list[Case], name: str) -> Case | None:
    """A case by its full id, or by the bare workflow id / action name."""
    for case in cases:
        if case.id == name or case.id.split(":", 1)[1] == name:
            return case
    return None


# ---- the division of proof (issue #1069) -----------------------------------
#
# A case's standing pass was readable as certifying whatever its
# scenario names — but for most still cases the deterministic judge is
# judge_picture, an output-sanity tripwire (exists, decodes, right
# size, not blank/flat/grey) that cannot fail a wrong object, a wrong
# colour, a wrong count or a picture that ignores its reference: every
# content axis rests on the VL review layer, and no surface said so.
# The division makes the split explicit per case, DERIVED — from the
# judge's declared certified axes (judgeid.certifies, written from the
# checks the judge runs) and from whether the case is VL-reviewable —
# never hand-written per case, so it cannot drift the way prose did.
# Like the purpose, the division is reader material: no judge reads
# it, so it is no part of any fingerprint.

# The content axes a generation scenario names, in the issue's own
# enumeration: what the prompt names, and nothing extra.
_CONTENT_AXES = ["the object the prompt names", "its colour and material",
                 "the count", "the setting"]
_REFERENCE_AXIS = "fidelity to the reference it was fed"

# The judges whose kept result is a picture (or a strip of pictures) a
# scenario makes content claims about. The deterministic img-op judges
# (pixel, palette, majority, unfake, lone, outline, shades, normal,
# material, frame) are NOT here: their machine checks measure the
# transform rule itself, so no content axis is claimed for them — what
# they leave open is their residue below. The report-family and data
# judges likewise carry no content axes.
_CONTENT_JUDGES = {"picture", "wang", "card", "figure", "tile", "guide",
                   "anim", "sheet", "downsheet", "preview", "denoise",
                   "mask", "inpaint", "wangmask", "review"}

# What rests on nothing even where a review layer exists — each line
# drawn from the judge's own *_NOT_PROVEN declaration in verdicts.py /
# result_verdicts.py, in axis form. The picture family's residue is
# the declaration's second line: the smoke proves the rigging runs and
# the output is sane, never that the model made it well.
_QUALITY_RESIDUE = "whether the model made it well — quality, not sanity"
_RESIDUE = {
    "picture": [_QUALITY_RESIDUE],
    "wang": [_QUALITY_RESIDUE],
    "tile": [_QUALITY_RESIDUE,
             "whether the tile's colours and shading match the rest of the game"],
    "guide": [_QUALITY_RESIDUE,
              "whether the drawing's details are right beyond where its "
              "silhouette sits"],
    "card": ["whether the repaint kept the card's edges, shading and fine detail"],
    "figure": ["whether the cloak is well made — the check reads its colour "
               "share, not its shape or fall"],
    "mask": ["whether the mask's edges are tight enough to cut a layer from"],
    "inpaint": ["whether the fill is a seamless texture",
                "whether a keeper the mask crosses survived"],
    "wangmask": ["whether the blend across the mask edge is seamless"],
    "anim": [_QUALITY_RESIDUE, "whether each frame keeps the guide's pose — "
             "that is the guide-redraw case's proof"],
    "sheet": [_QUALITY_RESIDUE, "whether each frame keeps the guide's pose — "
              "that is the guide-redraw case's proof"],
    "downsheet": ["whether the strip drew the subject well — that is the "
                  "frames workflow case's proof; this case proves the "
                  "handler's slicing, aligning and packing"],
    "preview": ["whether the two panels are the right pictures — the pairing "
                "is the studio's own tests' business"],
    "denoise": ["whether the denoised picture kept its fine detail"],
    "mesh": ["the texture, colour and fine surface detail — the review "
             "sees untextured clay",
             "whether the mesh is fit to rig and use"],
    "review": ["whether the answer pairs each colour with the right shape",
               "whether the model sees this well in a real picture"],
    "audio": ["what the sound actually is — its content, tuning and quality"],
    "pixel": ["whether the pixel art reads well at game size"],
    "majority": ["whether the downscale kept the picture's look"],
    "palette": ["whether the palette suits the game, and the nearest-colour "
                "choices look right"],
    "unfake": ["whether the recovered picture is pixel-perfect"],
    "lone": ["whether the cleanup spares the right detail in real art — the "
             "case proves it on planted pixels"],
    "outline": ["whether the outline colour suits the picture"],
    "shades": ["whether the steps look right in the game's lighting"],
    "normal": ["whether the relief reads well under the game's lights"],
    "material": ["whether the materials feel right — the roughness, the glow"],
    "frame": ["whether the framed picture sits well in the game's layout"],
    "correct": ["whether the patched prompt makes the next generation pass"],
    "grid": ["whether the resulting layout is good art"],
    "dataset": ["whether the pictures would train a LoRA well"],
    "check": ["whether the subject actually looks right"],
    "mesh-check": ["whether the model looks like the subject it belongs to"],
    "report": ["whether a rigger is actually installed and ready on this "
               "machine, and whether a rig the build produced is any good"],
    "tune": ["whether the loop can fix a picture that fails — this case "
             "tunes one drawn to pass"],
    "reviewed": ["whether the model's answers are right"],
    "describe": ["whether the description is accurate"],
    "export": ["whether the game loads and plays the exported document"],
    "video": ["what happens between the sampled frames",
              "the clip's sound, if it has any"],
}

# What the VL review can read for the non-picture kept kinds, from the
# review's own declarations: a drawn waveform shows gross faults only,
# the sampled frames are the clip as the review sees it, and a mesh is
# reviewed as untextured clay renders.
_SOUND_REVIEW_AXES = ["gross faults a drawn waveform shows — silence, "
                      "clipping, a stub where sound should be"]
_VIDEO_REVIEW_AXES = ["what the sampled frames show — the clip's content "
                      "as the frames present it"]
_MESH_REVIEW_AXES = ["the body's shape and form, as the clay renders show it"]


def _feeds_reference(case: Case) -> bool:
    """Whether the case feeds its run a picture to answer to: a workflow
    case's run names the pictures it is fed, an action case's run names
    its inputs — an image (or a source picture) among them means the
    result has a reference it can be faithful or unfaithful to."""
    run = case.run or {}
    if run.get("pictures"):
        return True
    inputs = run.get("inputs") or {}
    return any(key in inputs for key in ("image", "source"))


def proof_division(case: Case) -> dict:
    """The case's division of proof (issue #1069): which axes the
    deterministic judge certifies ("machine", from judgeid.certifies —
    the checks the judge actually runs), which rest on the VL review
    ("review"), and which rest on nothing ("unproven"). Derived from
    the case's judge and its reviewability, never written per case.

    The content axes a generation scenario names — the object, its
    colour and material, the count, the setting, and fidelity to a fed
    reference where the case feeds one — rest on the review when the
    judge is reviewable, and on nothing when it is not: a case whose
    judge no review reads states plainly that its content axes are
    unproven, not quietly passes as if a layer stood behind them. For
    the picture-family judges the colour-presence axis is dropped from
    the machine side when the case itself declares no colour (the
    runner runs those judges with the case's own colour flag)."""
    from depthdriver.smoke import review as review_mod

    machine = judgeid.certifies(case.judge)
    if case.judge in ("picture", "wang", "guide") and not case.color:
        machine = [axis for axis in machine if axis != judgeid.COLOUR_AXIS]
    reviewable = case.judge in review_mod.REVIEWABLE_JUDGES
    review: list[str] = []
    unproven: list[str] = []
    if case.judge in _CONTENT_JUDGES:
        axes = list(_CONTENT_AXES)
        if _feeds_reference(case):
            axes.append(_REFERENCE_AXIS)
        (review if reviewable else unproven).extend(axes)
    kind = review_mod.kept_kind(case)
    if kind == "sound":
        (review if reviewable else unproven).extend(_SOUND_REVIEW_AXES)
    elif kind == "video":
        (review if reviewable else unproven).extend(_VIDEO_REVIEW_AXES)
    elif kind == "mesh":
        (review if reviewable else unproven).extend(_MESH_REVIEW_AXES)
    unproven.extend(_RESIDUE.get(case.judge, []))
    return {"machine": machine, "review": review, "unproven": unproven}
