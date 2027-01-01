# The DepthDriver museum

Status: current plan
Read when: the museum and showcase settlement: the navigable interactive museum of DepthDriver exhibits, its staging and phasing, the scope ruling, the measure-before-cutting rule, and the exhibits as the Studio display layer's standing source

The design record for the museum settlement — the Author's, in three
acts on issue #3035's face (2026-12-29), carried into this corpus by
issue #3146 with the settlements that grew on it. The direction, in
her words:

> "I'm picturing a kind of navigable showcase that shows the
> different subject types in a little testbed. Like a living,
> interactive museum. As the macOS works through each subject and
> creation method it creates a new museum exhibit that can be reused
> in a non-game form in the DepthDriver Studio pages."

This design states the museum's form: what it is, what an exhibit
is, what stands inside its scope and what does not, how its build is
staged and phased, and how its exhibits stand in the Studio. It
builds nothing and charges no course: the museum's direction remains
the Author's to Build directly, and the build sequence's working
form stands on the hand-off card on #3146's record.

## What the museum is

A navigable, interactive museum of DepthDriver's own work. Each
exhibit is one subject carried through one of DepthDriver's creation
methods, generated through DepthDriver itself, and displayed with
its making visible. The museum is the showcase the settlement
names, in its three acts as one form:

- **Built from the courses' actual work.** The showcase is built
  from the macOS courses' actual assets and implementations as they
  progress. There is no parallel showcase build: what a course
  proves is what the museum shows, and the museum grows exactly as
  fast as the courses prove things. Nothing is exhibited that has
  not been generated, and no externally generated or hand-made
  stand-in is an exhibit.
- **The Studio extension.** The same implementations improve
  Studio's preview and display layer — the exhibit as one artifact
  in two homes, stated whole under *The Studio-reuse leg* below.
- **The museum itself.** A testbed walked through, not a gallery of
  pictures: one exhibit per subject type and creation method,
  accruing with the courses' progression.

The project's goal, stated once because everything in this design
serves it: **every subject type proved and generated through
DepthDriver itself, completed before work starts on the actual
WhatDwellsBelow game.** The museum is the acceptance instrument for
that goal — its completion condition stands at the end of this
record.

## The form: Three.js, and the division from the Godot proof

The museum's engine is **Three.js**. The museum is a static web
project, hosted on GitHub Pages and served directly — no engine
install, no export step, no build pipeline between the project and
the page — so anyone can open it, on a phone, with nothing
installed. DepthDriver's outputs take their web forms: meshes as
GLB, sprites and frames as textures, audio alongside.

The division of forms is deliberate. The **Godot proof** already
stands from the first macOS course: subjects generated, animated
and sounded through DepthDriver, imported into a Godot 4.8 project.
The Three.js museum does not replace that proof; it makes
DepthDriver's outputs *visible to anyone*. And because an exhibit's
display is a web component, it doubles as a display method for the
DepthDriver Studio pages — each exhibit's display component is
written to be lifted into the Studio pages unchanged, which makes
the settlement's two-homes form literal: the same code in both
homes, not two renderings of one artifact.

The museum is playable at every stage of its growth. From the shell
onward it carries **mobile controls as a first-class requirement**
— a virtual stick to move, drag to look, tap to interact, verified
at phone geometry (360×800 CSS, 720×1600) — and every landed step
of the build republishes the Pages build in the act it lands, so
the game the Author can open on her phone is always the current
state of the course. The course is not expected to finish inside
one week of quota; the museum is built to grow step by step across
weeks, and a step that breaks the phone-playable game outranks the
next step.

## The exhibit unit

Every exhibit carries the same anatomy, so a viewer learns the
museum's grammar once:

1. **The specimen** — the subject itself, in its best presentable
   form (sprite, sheet, mesh, clip, sound, text).
2. **The interaction** — the thing the viewer *does*. An exhibit
   you can only look at is a plaque; the museum's exhibits are
   handled, turned, compared, triggered, and played.
3. **The making rail** — the recipe, in order: the prompt and style
   lock, the reference pictures, the model, the pipeline stages it
   passed through. Plain words, no jargon wall.
4. **The provenance badge** — generated through DepthDriver, on
   which hardware, at what measured peak, in which course. The
   small-phase specimens wear their 6 GB badge openly; the
   power-up phase adds the 16 GB badge beside it rather than
   replacing it.

The grammar that keeps exhibits interesting is part of the design,
not decoration:

- **The comparison is the centrepiece.** The museum's best room is
  the one only this project can build: the same subject generated
  small and generated at full weight, side by side, both recipes
  showing. The difference between a 6 GB setup and a 16 GB card
  stops being a spec sheet and becomes something a viewer can see.
- **Before/after is a verb.** Denoise, upscale, cutout, and refine
  exhibits are sliders and stages, not pairs of pictures: the
  viewer drags the restoration across the specimen.
- **Motion and sound are triggered, not looped.** The VFX pad fires
  when stepped on; the listening post plays when pressed. A museum
  that performs on approach feels alive; one that loops feels like
  a screensaver.
- **The pipeline is walked, not described.** The character wing is
  laid out in the pipeline's own order — refs, still, angles, pose
  frames, sprite, motion — so walking the wing *is* the explanation
  of how DepthDriver makes a character.
- **Scale does the drama.** The boss gets the grand hall and a
  specimen at grand scale; the projectile gets a firing range.
  Room size follows the subject's nature, not a grid.

Exhibits land as data through the shell's exhibit contract
(specimen + interaction + making rail + provenance badge). If an
exhibit needs the shell changed, that change is a find against the
contract, filed — not a one-off hack in the room.

## The matrix

Subject types are the starter catalogue's eighteen: **character,
customization, npc, enemy, sub-boss, boss, equipment, item,
projectile, decoration, resource, area, biome, building, ui, vfx,
lore, story-scene**.

Creation methods are the catalog's workflow kinds: **still, edit,
multi-ref still, inpaint, denoise, review, mesh, refine, tile,
wang-tile, frames, pose, audio, video, segment, depth**.

## The scope ruling

The showcase is the catalog **minus the storyboarding workflows
and the Isekai course's film-route video** — except **image-to-video
where the 2D sprite route needs it, which stands inside**. Where a
video row serves both, the sprite route's dependence governs: the
tie-breaker is the dependence, not the row's name.

So video enters the museum exactly once, as the sprite route's
motion leg. The story-scene type's exhibit is homed from the Isekai
line's proved work rather than the macOS course. Lore, a text
subject, is exhibited as the written artifact itself on its
lectern.

## Staging: limited-first, and the measure-before-cutting rule

Staging is limited-first, per the settlement: the tiny macOS setup
(the `macos-6gb` profile — a 6 GB ComfyUI budget on a 10 GB
unified-memory machine) builds and proves the base systems; the
16 GB card (the gpu-host) powers up what stands proved — a re-run
at full weight, not a second design. When a proved system re-runs,
its exhibit upgrades in place: same room, better specimen.

What fits the small setup is **measured, not guessed** — the
profile's measured peaks stand on #3035's face, and the figures
themselves live where this corpus keeps product data: the catalog
and the hardware profiles, never as tables in this design.

**The measure-before-cutting rule** is the staging's standing
discipline, the first course's audit lesson: *a kind is cut only
when no measured form fits the budget, and what is measured goes
back into the catalog's figures.* A profile built subtractively —
the catalog as listed for the larger setup, with every route ruled
out whose listed models did not fit — does not settle what the
small hardware can do: a listed model not fitting is not a route
being impossible on that hardware. The rule's discharges stand as
its proof: issue #3137 carried depth's measured figure back into
the catalog (MoGe-2, left out unmeasured, fitting once measured),
and issue #3250's positive fit census fitted **all eight** routes
the subtractive profile had left out — mesh, refine, tile,
wang-tile, inpaint, multi-ref still, review, video — each on a
named fitting option with its evidence class, stated on that
card's record.

Admission keeps the profile's own rule: installing any named
option requires a recorded real run on the machine with its
measured peak — the course's proving act for that step. With no
route left not-yet-fitted, no pedestal carries an exclusion
verdict: a room whose option has not yet proved on the machine
names the option and the pending run — *this room opens when its
model's run is recorded* — which is a schedule, not a ruling-out.

## Phase A — the tiny macOS setup

In dependency order; each step lands its exhibits in the museum as
it proves. The course's working sequence orders these steps by
DepthDriver-project gain — foundational and unproven systems first,
so each step's gains land where the most later work stands on them
— as the hand-off card on #3146's record states it.

- **A0 — The shell.** The Three.js museum itself: navigation, the
  room-and-pedestal system, the exhibit data contract, the
  making-rail and badge displays — and the game's public home from
  the start: GitHub Pages serving the project at a standing URL,
  with the mobile controls above. Delivered empty and loading
  exhibits from data, so every later step is content, not
  construction.
- **A1 — Depth.** MoGe-2, already proved in the limited
  environment; its exhibit opens the museum: a relief wall — a
  picture, its depth read, and the relief a viewer can orbit.
  (Issue #3137 carries the measured figure into the catalog and
  profile; the exhibit names it.)
- **A2 — Stills.** SSD-1B. The character first — the anchor
  exhibit, a full angle carousel the viewer turns. Then npc and
  enemy at hall scale, sub-boss and boss in the grand hall, and
  the handling-table types: equipment, item, projectile,
  decoration, resource, each inspectable with its icon form beside
  its world form. Area and biome enter as key-art backdrops (their
  walk-in forms arrive at A11). UI enters as a working panel — the
  exhibit is usable, its buttons press — with the glyph wall
  beside it. Lore's lectern stands with its first written subject.
- **A3 — Reference and edit.** SD 1.5 with a reference picture;
  SSD-1B edit. The mirror room: one character, its customization
  variants cycled by the viewer — the customization type's proof.
  Beside it, the consistency exhibit: the same character in a new
  pose and outfit, from its reference.
- **A4 — Cutout and segment.** BiRefNet v2 and SAM 3.1. The cutout
  stage: a subject lifted clean from its background on a
  before/after slider — the sprite route's groundwork, shown as a
  stage the viewer operates.
- **A5 — Pose and frames.** SDPose and the SD 1.5 pose frames. The
  animation corridor: pose frames laid out as a walk-through strip
  that resolves into the sprite sheet at its end.
- **A6 — The sprite route, whole.** A5's frames carried through
  image-to-video — provisioned from LTX-Video 2B distilled fp8,
  the census's fit, native to the shape (the one video leg in
  scope). The corridor's end plays the character in motion. This
  exhibit is the 2D route proved end to end, and it is the small
  phase's climax room. The vfx type's first exhibit stands here
  too — the trigger pad, an animated effect the viewer fires.
- **A7 — Audio.** Stable Audio 3 small. Listening posts for the
  sound subjects: press, hear, see the waveform and the recipe.
- **A8 — The finishers.** SCUNet denoise and Real-ESRGAN upscale.
  The restoration bench: one bench, two sliders, specimens from
  the earlier rooms brought back and finished in front of the
  viewer.
- **A9 — Mesh.** Pixal3D multiview int8 (Hunyuan3D-2mini 0.6B
  beside it): the sculpture hall opens in the small phase —
  subjects as orbitable 3D, the angles → 3D leg of the pipeline
  made walkable.
- **A10 — Refine.** Hi3D v1.0 int8, single pass: the retouch
  bench, joining A8's slider-and-stage grammar at small weight.
  Its input is a coarse mesh and its picture, so it follows A9.
- **A11 — Tile and wang-tile.** The house's seamless-tile pack
  over SSD-1B, and the wang composite-edit graph re-based on
  SD 1.5 (its standing graph is core nodes plus one
  model-specific encode): the floor that tiles as the viewer
  walks it — and area, biome, and building exhibits become
  walk-in dioramas in Phase A, upgrading their A2 key-art
  backdrops in place.
- **A12 — Inpaint.** SD v1-5 Inpainting: the repair bench — a
  masked change, prompted, made in front of the viewer.
- **A13 — Multi-ref stills.** SD 1.5 + IP-Adapter Plus holding
  several references at once: the mirror room's harder trick.
- **A14 — Review.** Qwen3-VL-4B int8: the judging exhibit —
  DepthDriver's reviewer shown at work on the museum's own
  specimens, its verdicts on the rail. The tool judging its own
  output, in public, is the most DepthDriver exhibit in the
  building. Which reviewer stands adopted in the room remains the
  judging bar's verdict (issues #718/#802's terrain); this design
  settles the exhibit, not the adoption.

Phase A completes when every subject type stands exhibited and
proved on the macOS environment, each route's named option having
passed the admission rule above.

## Phase B — the 16 GB card

The power-up alone, since the census fitted every route small:
proved systems re-run at full weight; specimens upgrade in place;
no exhibit is redesigned. The full-weight forms of the fitted
routes stand as the power-up's content — the mesh and refine
routes at full settings, the Qwen retouch family, the multi-ref
route's full-weight form, the 8B reviewer form, and video at full
weight where the scope boundary admits it.

- **The comparison wall.** Every Phase A exhibit re-run at full
  weight; the comparison room opens with the pairs side by side,
  both badges showing. This room is the project's proof made
  visible, and the natural end of the course.

## The Studio-reuse leg

Each exhibit is **one artifact in two homes**: the room a viewer
walks up to in the museum, and the same exhibit standing in the
DepthDriver Studio pages in non-game form. With the Three.js form
the leg is literal — the exhibit's display component is the same
code in both homes.

The flow is one-way, in the settlement's form: the museum's
implementations — proved small, on real subjects — are the standing
source for Studio's preview and display terrain, as
`design/studio-capability-layer.md`'s account of that terrain now
names them. A proved implementation is a *candidate* for Studio's
terrain, adopted through the DepthDriver desk's ordinary course and
priced against Studio's standing terrain as it lands; nothing
crosses automatically, and nothing in the museum waits on Studio.

## Boundaries and completion

- **DD #1744's layout gate (G-7) is untouched.** Nothing in this
  design starts the Studio rework; that remains the Author's act,
  as gated. The reuse leg names a source for the terrain the
  rework will one day shape — it is not the rework's start.
- **This design records the form; it does not charge the course.**
  The museum's direction remains the Author's to Build directly.
  Finds the course makes against DepthDriver are filed as issues
  in the act they are found, under the course's own standing
  rules; they are the course's product beside the exhibits.
- **Completion.** The goal completes when all eighteen subject
  types stand exhibited, every specimen generated through
  DepthDriver itself — the small phase's types from the macOS
  course, the rest from the power-up, story-scene homed from the
  Isekai line — and the comparison wall stands open. On that
  completion, and not before, work starts on the actual
  WhatDwellsBelow game.
