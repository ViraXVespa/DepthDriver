# Guide-render → redraw → verify-against-guide

Status: current plan

The design for making views and frames that agree with each other: a 3D
body does the moving, an image model only redraws, and every drawing is
checked against the render it was drawn over.

This answers two open spec items whose designs were open — `multi-angle-gen`
(M5, views that match each other) and the unwired animation actions
`flatanim` / `i2v` (M7, frames that match across a clip) — and is carried by
the spec item `guide-redraw`. The architecture is borrowed from spritecast
(thank-you-repos audit 2026-12-06 §7): the architecture only, no code —
spritecast is MIT per its README and repo metadata, but the audit did not
read its LICENSE file line-by-line, and borrowing the architecture alone
sidesteps that caveat entirely.

## The loop

For each facing (multi-angle) or each frame (animation):

1. **Guide render.** A deterministic render of the subject's 3D body at the
   game's camera, in the pose the facing/frame needs. Pose, proportions,
   camera angle and the body's own shadow all come from the render — never
   from a prompt. DepthDriver's existing 3D route produces it: the mesh and
   refine workflows (the `mesh` / `refine` kinds, Direct3D among them) make
   the body, the rig/proportion machinery poses it, and the Blender capture
   route renders it. The guide is a picture with transparency: the body
   silhouette, its shadow on its own layer where the export keeps layers
   separate, and nothing else. Same body + same pose + same camera = the
   same guide, every time; the guide's seed/settings are recorded like any
   other step's.
2. **Redraw.** A saved ComfyUI workflow (catalogue id `guide-redraw`,
   declared but not yet built — see below) takes the guide as its
   `DD:image` input and restyles that one frame, conditioned on the guide's
   geometry (depth / pose / lineart conditioning derived from the guide
   render). The model changes how the frame *looks*; the guide decides
   where everything *is*. One call per facing/frame — consistency comes
   from the shared guide geometry, not from asking one generation for a
   whole sheet.
3. **Verify-against-guide.** Each generated frame is fitted back onto its
   guide and checked by `imaging/guidecheck.py` (`dd img guide-check`, the
   `guide-check` op): silhouette overlap, bounding-box agreement, centroid
   agreement, and where the disagreement is concentrated. The fit is a
   placement search only — **a failing frame is redrawn and the better
   drawing kept; it is never warped, squeezed or stretched to fit.** The
   result carries a `notProven` list (what the numbers did not establish:
   drawn details, the identity of a held item, style, and whether the guide
   itself was the right pose).
4. **Repeat or keep.** A frame that fails is redrawn (a new seed on the
   same guide); when two drawings of one guide exist, `better_of` keeps the
   one with the higher agreement. A frame that passes goes to the usual
   finish steps and human approval like any other picture.

## Readback and sizing conventions

From the same audit section, the generation-side rules this design follows:

- **Read back on the model's own grid.** Where a redraw is pixel art, the
  drawing is read back on the grid the model itself drew on (the
  grid-recovery op's problem, from the other direction) and then sized and
  placed by the guide render — the guide, not the drawing, decides final
  placement.
- **Never ask the model for the final size directly.** A model asked for a
  small size draws approximately that size. Generate larger (the guide is
  rendered at the larger size too) and derive the small set from the large
  one with the deterministic finish ops.
- **Shared geometry for props and scale.** Props are generated from
  real-size blocks at the game's camera, and sizes tie together through an
  explicit pixels-per-metre value in the subject's export, so things made
  months apart stand on one floor. Shadows are baked from the 3D body and
  exported as a separate layer with placement data, as the guide render
  already separates them.

## Loop and chain patterns for animation (M7)

Two standing patterns for the animation work this design serves
(`flatanim` / `i2v`), recorded from the SpriteKiln audit (2026-12-06;
SpriteKiln is GPL v3.0 — the patterns are ideas only, nothing is copied):

- **First=last frame pinning.** For a seamless loop, a clip's end pose IS
  its start pose: the generation is pinned at both ends to the same pose
  (the same guide render, in this design's terms), so the clip wraps with
  no jump. The same pinning serves keyframe in-betweening: two pinned
  poses (for example stand → crouch, or wind-up → slash end) are the
  clip's ends, and the model fills the motion between them. Chained moves
  hand over by the same rule — each move's end pose becomes the next
  move's start pose, so a combo or a sequence of clips joins without a
  pose pop at the joins. Any M7 animation workflow (the `frames-2d` and
  video routes included) is built to this pattern: loops and in-betweens
  declare their pinned end pose(s) up front rather than trimming a free
  run afterwards.
- **Feet-anchored stabilisation (the fuller form of `dd img align`).**
  The basic `align` op shifts frames to share a baseline so a loop does
  not wobble. The fuller form, for video-model clips whose frames drift,
  anchors on the feet: the body is stabilised by its feet line, so an
  extended arm or weapon swinging through the frame does not drag the
  body with it, and the frames are then uniformly tight-cropped keeping
  the feet line fixed across the clip. This is the form `align` grows
  into when `flatanim` is wired; it is recorded here as a note only —
  the op is unchanged today.

## What exists, and what is still a slot

- **Built (this design's PR):** the verify-against-guide checker, for real
  (`imaging/guidecheck.py`, the `guide-check` op and `dd img` tool, with
  `notProven` entries), the catalogue scaffolding below, and practice-mode
  coverage: the `guide-redraw` action's practice fake renders a guide,
  fakes a redraw, and runs the *real* checker over the pair, so the whole
  loop runs end-to-end with no GPU.
- **Declared but not built:** the `guide-redraw` ComfyUI workflow
  (`workflows/catalog.yaml`, `file: null`, following the `flatanim`/`i2v`
  and `frames-2d` precedent). Its `DD:` inputs are declared now — guide
  picture, prompt, negative, seed, steps, strength, save — so the builder
  guard covers the entry the day the file lands, and the studio's derived
  forms can already show them. No workflow JSON is faked: authoring the
  real conditioning graph (which control/depth nodes, which model) is a
  decision to make at a real ComfyUI, not on paper.
- **Built since (2026-12-07):** the workflow and the wired action. The
  conditioning decision was made at the real ComfyUI, scored by the
  checker: Z-Image Turbo with the Fun ControlNet Union patch, the guide
  picture feeding the conditioning node directly (no preprocessor in the
  graph), `DD:strength` as the conditioning strength with a saved default
  of 1.0, and the latent at the guide's own size. On a clay test guide in
  a raised-sword pose the redraw scored 90% silhouette overlap (a keep);
  Canny edges of the guide scored 81%, a MoGe depth render 70%, and no
  conditioning 17%. The studio action runs the loop for real: redraw,
  check, redraw on failure with the better drawing kept.
- **A second conditioning structure (2026-12-12, issue #1308):** the
  `guide-redraw-img2img` workflow — the shipped graph, except the sampler
  starts from the guide itself (the guide VAE-encoded into its starting
  latent) and `DD:denoise` sets how far the draw may drift from that
  start, the Fun ControlNet patch reading the same guide as before. It
  exists because the shipped structure's conditioning levers measured
  flat on the keyset proof set (issue #1195): strength and guide form
  moved nothing, and adherence moved only with the seed — the latent
  channel had never carried the guide at all. Whether the structure
  earns a place in the keyset loop is decided by #1308's measurement,
  not by its existence here.
- **Unchanged:** `multi-angle-gen` and `flatanim`/`i2v` stay open. This
  design is the route they will take; they close when the real workflow
  runs on a real card, not when the design lands.
- **The adherence gap (2026-12-07, issue #289):** the first
  real-mesh proof (issue #276) met the checker's bar on only 1 of 16
  facing-runs, and the gap was recorded against the redraw model's
  conditioning grip. Re-measured on that proof's own rig, the model was
  not the problem — the words were. The action read its prompt only from
  the step's stored panel override, so the proof driver's per-facing job
  prompts were silently dropped and every run composed the model step's
  recipe still-words ("front view, flat magenta background", for every
  facing) with no viewpoint named; the drawings came back as flat
  silhouettes in the guide's rough massing and the checker rightly
  failed them. The action now honours a job's own prompt (per-run data,
  like the guide picture), keeps the panel words as the fallback, and
  always speaks the caller's facing: as a clause on top of supplied
  words, and — when nobody supplied words — as the run's body itself, a
  redraw instruction in place of the recipe's still-words (the same
  lesson the flatanim handler recorded: the subject's words first, then
  the task words). Measured with the checker on the real mesh guides:
  the shipped Turbo route passes all four facings on the first try
  through the action, with descriptive words (IoU 0.91–0.97) and with
  no words at all (0.88–0.98); the kept drawing's finish follows the
  words and the game's style lock, as it should. Qwen-Image-Edit also
  clears the bar as a raw route (8 of 8 tries, 0.82–0.93); the FLUX
  Klein edit routes do not (0 of 8, 0.50–0.67). This bullet first
  closed `multi-angle-gen` on this record; that closure was
  invalidated on 2026-12-17 (issue #276), because the checker's
  silhouette line it rested on had never been tuned against
  known-verdict material — the done state fell, and the measured
  IoU values above stand as geometry facts. On the earned line —
  MIN_IOU 0.80, tuned and weighed under issue #2687 (2026-12-23) —
  all eight post-fix reads clear it (descriptive words 0.955 /
  0.912 / 0.963 / 0.974; no words 0.957 / 0.881 / 0.960 / 0.985),
  and `multi-angle-gen` stands done on that basis (main's weighing,
  2026-12-23, issue #276).

## Confirmation still needed (a real PC with a GPU)

- ~~The real guide-redraw workflow, built and run in ComfyUI with a real
  model: does guide conditioning hold a pose across facings and frames?~~
  Done for a single facing 2026-12-07 (see "Built since" above): the
  conditioning held the test guide's pose at 90% silhouette overlap.
  Holding it across a subject's full facing set is the multi-angle-gen
  confirmation, below.
- ~~Real guide renders from the 3D route (posed body, game camera, shadow
  layer) feeding that workflow end-to-end.~~ Done 2026-12-07 (issues
  #276/#289): a real enemy subject's own mesh guides at four yaws fed
  the action end-to-end, and every facing's redraw met the guide
  check's bar on the first try once the run's words named the facing —
  see the adherence-gap bullet above.
