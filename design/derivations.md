# Per-model derivations of the direction vocabulary

Status: current plan

One authored direction, rendered per model (issue #2546). The
direction filings gave the storyboard a vocabulary in DepthDriver's
own terms — camera (#2539), the action notation (#2585), lip sync
(#2545), treatments (#2550) — authored once, model-neutral. But
generation models do not read neutrally: each has its own prompt
dialect and its own failure modes. A derivation is the layer where
that knowledge lives: data, per model, that renders the shared
vocabulary the way one named model reads it best. The Author's
direction (2026-12-19): "We may also need per-model derivations of
things like action and movement so we (and the community) can tune
things around the quirks of specific models."

## The form

A derivation is one YAML data file, schema `dd.derivation/1`,
named for the model it renders for — the way a style pack is one
file named for its style (design/style-packs.md is the form's
precedent). Files stand in two tiers, the game's first:
`depthdriver/derivations/<model>.yaml` in the game, and shipped
files in the repo's `derivations/<model>.yaml`. The first tier
that names a model answers for it, whole-file — a game's file is
never merged into a shipped one, so what a run used is exactly one
file, readable in one place.

The file carries:

- `model` — the key it answers for: a recipe's model (a workflow
  id, on the local route) or the agent route's declared tool name.
- `version` — the file's own version. A run record names it, so a
  result reads against the exact rendering that produced it.
- `phrasings` — the words this model reads best, keyed by the
  vocabulary's own terms, each standing in for the neutral words
  at the seam that speaks them:
  - `camera` / `speeds` — over #2539's move and speed terms,
    spoken by `camera_words` (style/panels.py).
  - `motion` / `motion_speeds` — the film compile's
    move-as-motion words (style/film.py).
  - `treatments` — per generative kind, the frame its words are
    spoken in, with `{look}` and `{strength}` naming the two
    moving parts (style/treatments.py's seam).
  - `lip_sync` — one direction sentence standing in for the
    neutral mouth direction (style/lipsync.py's `mouth_words`)
    when this model reads mouth movement its own way.
- `time_scale` — the notation's time compensation for this model
  (the kit's `time_scale`, standing in the notation as
  `scale_times`): the first transform a derivation performs,
  applied to the parsed notation before it is rendered.
- `strengths` — strength/weight defaults as a name-to-number
  mapping, carried onto the run's settings under the run's own
  explicit settings, which win.
- `negative` — additions to the packet's negative: the avoid-list
  this model's quirks require, joined onto the run's negative
  where the route takes one and named on the packet where it is
  served.
- `failure_modes` — the model's known failure modes, each with a
  name, what happens, and the wording that avoids it. This is
  the recorded knowledge: the phrasings and negatives above are
  where an author applies a mode's lesson, and the segment
  record names the modes its derivation carries, so a bad
  result can be read against them.

A phrasing keyed by a term the vocabulary does not hold, a
time scale that is not a positive number, a strength that is
not a number, a failure mode with no avoiding wording — each is
a problem in plain words, judged where the file loads and named
by `dd check`, the way a broken pack is named. A file that will
not load never answers for its model, and never silently: it
stands in the registry's `broken` list with its reason.

## The application

The film compile (style/film.py) is where direction becomes a
packet, and it applies the run's model's derivation as it
renders: the panel's camera sentence and treatment words spoken
through the derivation's phrasings, the move spoken its way, the
notation — a panel row's `action` value, read tolerantly the
way the compile reads camera fields, its problems `dd check`'s
to report — time-scaled first, then rendered with its camera
steps spoken from the derivation's camera phrasings; the mouth
direction replaced where the derivation declares its own. The
segment carries the derivation's negative additions and
strength defaults as data, and the plan and each segment name
the model, the derivation and its version. A take's registry
entry names the derivation it was rendered under, beside its
route and tool.

The authored scene never changes: a derivation renders data the
record already holds, and a model with no derivation gets the
vocabulary's plain rendering — every rendering without one is
exactly the rendering that stood before this layer existed.
Callers who know the run's model resolve and pass it: the
studio film job (the recipe's model on the local route, the
declared agent tool on the agent route) and the MCP art-needs
packet for a panel's clip.

## Tuning lands here

What a tuning pass learns about a model is written into the
model's derivation file by a named act (`record_finding` in
`depthdriver/style/derivations.py`): a failure mode with its
avoiding wording, a phrasing, a negative addition, a strength
default. The write lands in the game's own tier — created at
version 1.0.0 when no game file stands, copied forward from a
shipped file when one does, so nothing the shipped file knew is
lost — and raises the file's version, so the next run's record
names the new rendering. The file stays plain data a person can
read, edit and share: that is what makes the tuned knowledge
portable, and a derivation a community can contribute for a
model they run.

No shipped derivation carries tuning claims nobody measured.
The format ships; the first real derivations are written by
tuning passes, which is the point of giving them a home.

## What this design does not carry

- **Timing as authored data** (#2540) and **action as a panel
  field with its studio form** (#2541) are their own builds.
  The notation renders from its parse here; when #2541's field
  stands, it holds the same notation text this compile already
  reads tolerantly from the row.
- **Stills derivations.** The camera and treatment seams are
  shared with the stills composition, and their override points
  stand ready; this build applies derivations on the film leg,
  where direction is rendered for a named model per run. A
  stills application resolves its model the same way when a
  build takes it up.
