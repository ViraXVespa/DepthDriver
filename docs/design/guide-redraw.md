# Guide-render → redraw → verify-against-guide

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
- **Unchanged:** `multi-angle-gen` and `flatanim`/`i2v` stay open. This
  design is the route they will take; they close when the real workflow
  runs on a real card, not when the design lands.

## Confirmation still needed (a real PC with a GPU)

- The real guide-redraw workflow, built and run in ComfyUI with a real
  model: does guide conditioning hold a pose across facings and frames?
- Real guide renders from the 3D route (posed body, game camera, shadow
  layer) feeding that workflow end-to-end.
