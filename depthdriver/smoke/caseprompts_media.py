"""Split out of smoke/cases.py (issue #961): the media, control and reference asks — the prompts the audio, video, control-net and reference-steered cases put to their workflows."""
from __future__ import annotations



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
