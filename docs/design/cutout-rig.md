# 2D cutout rigs

The recipe for turning one finished character picture into a 2D cutout
rig: named parts as full-canvas aligned layers, plus the parts data an
engine needs to pose them. This is a future M7 pass, carried by the spec
item `cutout-rig` (open, needs a GPU). Nothing here is built: no action,
no workflow, no scaffolding — this doc and the spec item are the record,
so the recipe survives as more than an audit-report paragraph.

The recipe is recorded from the SpriteKiln audit (2026-12-06, its
workflow 27). SpriteKiln is GPL v3.0 — ideas, approaches and model
choices may be taken; its code, workflow JSON and node implementations
may never be copied into this Apache-2.0 repo. Everything below is the
recipe in DepthDriver's own terms, to be reimplemented from scratch if
it is ever built.

## The recipe

1. **Name the parts.** The parts are listed by name, in back-to-front
   draw order (for example: back arm, torso, head, front arm, weapon).
   The list is the recipe's input — a person (or a subject's data) names
   what the character is made of; nothing guesses the list itself.
2. **Segmentation finds each part.** A segmentation model run locates
   each named part in the character picture and yields its mask.
3. **An edit model redraws each part complete.** Each part is redrawn
   alone and *complete*, including the areas hidden behind other parts
   in the original picture, so the part can swing or rotate without a
   hole appearing where it was covered. The visible pixels stay as in
   the original; only the hidden areas are invented. Pixels no named
   part claims go to a `rest` layer at the back, so nothing from the
   original picture is lost.
4. **Aligned layers + parts data out.** The output is one full-canvas
   PNG per part (every layer the same canvas size, aligned by
   construction, so the layers stack back into the original picture),
   plus parts data per part: its box, its draw order, and a pivot guess
   (the joint the part turns around). The set is importable into an
   engine 2D skeleton (Godot Skeleton2D is the export target named in
   the recipe's own terms), where the layers become the skeleton's
   pieces and the pivots become its joints.

## What it needs, and what it is not

- **Needs (a real PC with a GPU):** a segmentation model run and an
  edit-model run per part, in ComfyUI, on a real card — both are
  generative/model steps, so under the workflow-first rule they would
  be saved ComfyUI workflows when built, with the layer/parts-data
  assembly as non-generative Python around them.
- **Not the 3D auto-rigger.** The existing `rig` action is a probe for
  the 3D route ("says what the auto-rigger still needs; it does not rig
  yet"). A cutout rig is the 2D counterpart: flat layers posed by a 2D
  skeleton, serving the same animation milestone (M7) as `flatanim`,
  not the mesh route.
- **Relationship to the paper-doll work.** The paper-doll brick
  (docs/design/bricks.md) layers *worn and held pictures* over a base
  character — the `overlay` action's diff-only layer extraction, where
  the base stays whole and the layers are the extras. A cutout rig cuts
  the *base itself* into its moving parts. The two compose: a rigged
  base can still wear paper-doll layers, and both produce full-canvas
  aligned layers with draw order, so a future builder should keep their
  layer/parts data shapes alike rather than inventing a second one.

## Confirmation still needed (a real PC with a GPU)

- The whole recipe, end to end on a real character: segmentation naming
  every part cleanly, the edit model completing hidden areas without
  changing the visible ones, and the exported layers + parts data
  posing correctly once imported into the engine skeleton.
