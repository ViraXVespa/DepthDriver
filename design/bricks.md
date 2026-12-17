# Bricks

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

**Name decided (2026-12-05): Bricks.** The reusable step pieces (earlier drafts said "subflows", "blocks",
"routers", then a "unit" placeholder) are called **bricks**: building blocks that are combined and rearranged to add
and remove steps in a subject's final ComfyUI workflow. Prose in this draft says "brick". The file and key names
in code samples use the new spelling (`bricks:`, `dd.bricks/1`, `bricks/`); they were renamed from the old
working spelling in the bricks-rename change (roadmap item `bricks-rename`, done). A brick file written under
the old spelling still loads: `depthdriver/catalog/bricks.py` accepts `dd.subflow/1` and `blocks:` as an alias.

## 1.1 What a brick is

A brick is a **named, versioned group of steps** that any subject type can include, with parameters. It
bundles what a type file says today for those steps (fields, actions, needs, gates), plus what the brick needs
(workflow kinds, custom nodes, pipeline ops), where the style lock applies, what it produces for the next brick,
and how its marks are keyed. Examples: a layered paper-doll, turnaround to 3D model, 8-direction animation,
tileset plus Wang tiles, VFX attach points.

It is **not** code. A brick is a YAML file (plus optional recipes and checks). Code a brick needs comes from
the action catalog or a pipeline op plug-in (nodes-and-ops.md §2.2). This keeps bricks safe to share and easy to review.

## 1.2 The brick file (`dd.bricks/1`)

```yaml
# bricks/paperdoll/brick.yaml
schema: dd.bricks/1
id: paperdoll
version: 1.2.0                     # semver; a type pins a major (see 1.4)
label: Layered paper-doll          # plain words for the studio
about: Pieces drawn on one shared pose, stacked in a fixed order, placed per body and facing.
params:                            # what an including type may set
  slots:      {kind: list, default: [weapon, tool, head, body, legs]}
  facings:    {kind: list, default: [down, down_left, left, up_left, up, up_right, right, down_right]}
  bodies:     {kind: list, from_list: body_types}       # resolves from the game's lists.yaml
  capture_order: {kind: list, required: true}
inputs:                            # what must exist before the first step opens
  - {name: body_mesh, kind: mesh, from: "step:model"}   # an approved mesh on the including type's step
  - {name: clips, kind: clips, optional: true}
outputs:                           # what later steps or bricks can read
  - {name: layers, kind: sheet_set}     # one sheet per piece per clip
  - {name: offsets, kind: table}        # the paper-doll numbers the game reads
requires:
  workflow_kinds: []                    # this block generates nothing itself
  ops: [restack, overlay-offsets]       # pipeline op plug-ins (nodes-and-ops.md §2.2), by id and major version
  nodes: []                             # ComfyUI node packs (nodes-and-ops.md §2.1)
  actions: [overlay, review]            # from actions.yaml; an unknown id fails dd check
style_lock: inherit                     # inherit | extend | none (1.5)
steps:
- id: pieces
  label: Pieces
  fields:
  - key: pieces
    label: Pieces and where they attach
    kind: table
    columns:
    - {key: piece, label: Piece, kind: text}
    - {key: subject, label: Made from, kind: subject, of: [customization, equipment]}
    - {key: parent, label: Attaches to, kind: text}
  needs: []
- id: offsets
  label: Where worn things sit
  fields:
  - key: offsets
    kind: table
    label: Placement per body and facing
    columns:
    - {key: body, label: Body, kind: choice, options: {param: bodies}}
    - {key: facing, label: Facing, kind: choice, options: {param: facings}}
    - {key: slot, label: Slot, kind: choice, options: {param: slots}}
    - {key: x, label: X, kind: number}
    - {key: y, label: Y, kind: number}
    - {key: layer, label: Layer, kind: number, step: 1}
    - {key: scale, label: Scale, kind: number, step: 0.05}
    required: true
  actions: [overlay, review]
  needs: [pictures]
gates:                              # in addition to the normal "previous step approved"
  - {step: offsets, needs_input: body_mesh, says: "Approve the 3D model first."}
checks: checks.yaml                 # optional picture-check roles (M4)
```

Rules:

- A brick step uses the same field, action and `needs` vocabulary as a type step. `dd check` validates it with
  the same schema plus `params`, `inputs`, `outputs`, `requires`.
- `{param: name}` can stand anywhere an option list or default goes. Params resolve at load time, so the studio,
  the Build list and the store see plain, expanded steps. Nothing new happens at run time.
- `inputs.from` names a step of the including type (`step:model`), an output of an earlier included brick
  (`brick:turnaround.mesh`), or a linked subject (`link:wears`).
- `requires` is what `dd doctor` and the Build list check: missing ops or node packs show as "Not set up yet"
  with the brick name, exactly as a missing workflow does now.

*As shipped (2026-12-16):* the brick file is validated against `schemas/brick.schema.json` when it loads
(`load_brick` in `depthdriver/catalog/bricks.py`); an including type's load judges the brick's `requires`,
`inputs` and `gates` for that type (`brick_problems`, same file), so an unknown action, op, workflow kind or
node pack named in `requires` is a `dd check` problem naming the brick and the name. `dd doctor` and the
Build list's "Bricks not set up" section share one read (`setup_rows`) of what an included brick still needs
on this machine.

Note (signal chain: see signal-chain.md): in the chain model each brick step also says which **stage** it belongs to and where
it may sit (`stage: finish`, `after: model`), so a brick is a ready-made, removable segment of a subject's chain.
The sample above shows the shape before that addition.

## 1.3 How a type includes one

```yaml
# a game's depthdriver/types/character.yaml
schema: dd.type/1
id: character
steps:
- id: details
  fields: [{use: summary}, {key: body_type, kind: choice, options: {list: body_types}}]
- id: body
  ...
- id: model
  ...
- include: paperdoll@1              # major version pin
  as: doll                          # step ids become doll.pieces, doll.offsets
  after: model                      # optional; default: where the include line sits
  with:
    capture_order: [body, pants, boots, coat, neckband, eyes, brows, nose, mouth, ears, hair]
    slots: [weapon, tool, head, body, legs]
  override:                         # optional, narrow: labels, help, required, extra fields
    doll.offsets:
      label: Where worn things sit
- include: motion-8dir@1
  as: anim
  with: {clips_list: player_clips, minimum: [walk]}
```

- Expansion is deterministic: `flow.plan(game, type)` returns the expanded steps, each tagged
  `{brick: "paperdoll@1.2.0", as: "doll"}`. The studio shows the brick's label as a small heading over its steps.
- Step ids are prefixed (`doll.offsets`) so two bricks never collide and marks stay unique
  (`character/doll.offsets/overlay`). The `as` name is the stable key: renaming it is a migration (like a step
  rename today, `dd check` notes stale marks).
- A type can include the same brick twice under different `as` names (for example two tile sets).
- `override` cannot remove required fields, change kinds, or drop actions; it only relabels, adds help, adds
  fields, or tightens `required`. Anything bigger is a fork (copy the brick into the game).

*As shipped (2026-12-06):* expansion runs at load, in `depthdriver/config/load.py` — an include line is
replaced by the brick's steps (or placed after the step its `after` names), `{param:}` placeholders resolve
from the include's `with:` over the brick's defaults (a `from_list` param reads the game's list), and each
expanded step is tagged with its brick and version. The game's own `depthdriver/bricks/` are found before
the shipped ones, and the newest version matching the major pin wins. Not yet shipped from §1.4 below: the
subject record's per-brick version pins and the `migrate.yaml` upgrade path.

## 1.4 Versioning

- Semver per brick. A type pins a **major** (`paperdoll@1`); DepthDriver uses the newest 1.x it has.
- A minor may add optional fields, params with defaults, outputs. A major may rename steps or fields.
- The subject record keeps `bricks: {doll: "paperdoll@1.2.0"}` from when each brick's first step started, so an
  upgrade can tell which subjects need a look ("Might need a look" uses the existing dirty-flag path).
- A major bump ships a small `migrate.yaml` (field renames and moves only, no code). `dd check` lists subjects
  that still need it; the studio shows them under the brick's heading.

## 1.5 Style-lock hooks

`style_lock: inherit` (default) means every generating action in the brick gets the game style lock plus the
type's `[style.types.<id>]`, exactly as a native step. `extend` lets the brick add a recipe-level prompt per
step (`recipes/<step>.yaml` inside the brick folder, which the game can override in its own
`depthdriver/recipes/<type>/<as>.<step>.yaml`). `none` is for bricks that generate nothing. A brick can never
replace the game's style lock.

## 1.6 Status marks and the Build list

- Actions inside a brick are marked `type/as.step/action` (no new scope). Workflows stay per workflow id. How
  marks work once a step can sit at several positions is open: see signal-chain.md §7.4.
- New Build list rows: "Bricks not set up" (a brick whose `requires` are missing: ops, nodes, workflow kinds),
  listed once per brick with the types that include it, the same way "Actions not wired" groups today.
- `docs/ROADMAP.md` gains "Bricks" (shipped bricks and their `requires` state). A game's `BUILD.md` lists only
  bricks it includes.
- A brick can carry roadmap-only spec items like the spec catalog does.

## 1.7 Where community bricks live

Three tiers, same file format:

1. **In-repo `bricks/`** in DepthDriver: generic, reviewed, tested by CI (the e2e walks a fixture type that
   includes each one). Starter types may include these.
2. **In the game repo** `depthdriver/bricks/<id>/`: game-specific bricks, or a fork. Found first.
3. **Packages** (later): a git URL or a pip package exposing `depthdriver.bricks` data. Pinned in
   `depthdriver.toml` `[bricks] paperdoll = {git = "...", rev = "..."}`. Only YAML, recipes and checks are
   loaded from a package; any code it needs must come as a separate, explicitly trusted op plug-in (nodes-and-ops.md §2.2).

## 1.8 Worked example: the paper-doll, from the w15/w14 code

What the reference game's paper-doll actually does today (`tools/lib/media/pipeline/layers.py`, the `character`
and `equipment` types in `depthdriver/types/`, `scripts/data/content_pack/character.gd`,
`design/content-pipeline-subjects.md`):

- **Pieces on one shared animation.** A stand-in draws body, eyes and coat parented together, then each piece
  alone on the same poses and origin (`piece_frame`). Pieces come from separate subjects: face pieces are
  `customization` subjects (`hero-eyes`, `hero-brows`, `hero-nose`, `hero-mouth`, `hero-ears`) and
  clothes are `equipment` subjects (`hero-hair`, `-neckband`, `-coat`, `-pants`, `-boots`), each linked
  `has` to the character (`bind_hero_pieces`).
- **Placement per piece:** `place {mesh, parent socket, facing axis, scale}` on the piece's own record; a missing
  parent is an error (`parent_field: place.parent`).
- **Restack:** sheets pasted at 0,0 in a fixed `CAPTURE_ORDER` (body, pants, boots, coat, neckband, eyes, brows,
  nose, mouth, ears, hair); later sheets cover earlier ones (`restack`). Plan pick 5 kept this in Python
  (`ops/restack.py`); `restack.json` was dropped.
- **Traits** (what the player can change): category rows with control (picker, colour, slider), options,
  on/off, the subject that supplies it, an anchor (`traits.categories`); bulk and skin tone are body sheets or a
  recolor, not subjects.
- **Defaults:** starting presets as `category:option` lists, the default outfit text.
- **Offsets the game reads:** the character's `equipment.paperdoll` table (slot, x, y, layer, scale, rotation)
  and the equipment type's `offsets` table per body and facing. `character.gd` exports `overlays` from
  `paperdoll`.
- Game-specific constants (`_HERO_TRAITS`, `_HERO_OUTFIT`, `bind_hero_pieces`) were planned to move to the reference game
  data, not DepthDriver (plan row for `layers.py`).

Split into a generic brick plus game data:

| Today (the reference game) | Brick `paperdoll@1` | Stays in the reference game |
|---|---|---|
| `CAPTURE_ORDER` constant | param `capture_order` (required) | the order list, in `character.yaml` `with:` |
| `piece_frame` + `restack` | op `restack` (nodes-and-ops.md §2.2), action `overlay` | nothing |
| `traits.categories` table | step `traits` (optional via param `traits: true`) | the category rows and options |
| `defaults.presets` | step `defaults` | the hero preset and outfit text |
| `equipment.paperdoll` + equipment `offsets` | step `offsets`, output `offsets` | the numbers |
| `bind_hero_pieces` (makes face subjects, links them) | action `make-pieces` driven by the `pieces` table: creates missing piece subjects of the named type and links them | which pieces exist |
| `customization` type | stays a type (it is a subject kind, not a brick) | yes |

Decision status: Vira has not asked to change the recommended split (question 6, option b): `paperdoll` (pieces,
restack, offsets) and `customization` (traits, presets) become two bricks, so a game that only does equipment uses
the first. The table above shows the single-brick form for comparison; the split moves the `traits` and `defaults`
rows to a second brick.

The protect list still applies: a protected subject keeps `edit`, `body`, `smooth` refused. A brick's actions are checked
against `[[protect]]` like any other action.

**AI-generated equipment layers** (SpriteKiln audit, 2026-12-06): to make a worn layer from a picture, re-dress
every frame with klein from a reference picture of the item at the same seed, snap back to the base's exact grid,
and keep only the pixels that differ from the base as a transparent layer — the layer sheet then matches the base
sheet frame-for-frame. DepthDriver already has the pieces (`dd img diff`, `stack`, `fit-like`); the klein re-dress
step and the layer-diff op are the missing pieces. Carry the documented limits over: AI re-dressing can wobble
between frames, and parts hidden behind the body only appear where visible. Reimplement from scratch;
SpriteKiln is GPLv3, so do not copy its code.

## 1.9 Worked example: the reference game's character type with bricks

Today its `character.yaml` has details, body, model, portrait, traits, defaults, equipment, animation steps
written inline. With bricks:

```yaml
schema: dd.type/1
id: character
steps:
- id: details       # unchanged, the game's own fields (body_type, voice)
- id: body          # unchanged: measures, shape, bands, digits, optional checks, body sheets
- include: turnaround-3d@1
  as: model
  with: {views: [front, side, back], mesh_kind: mesh, refine: true, pieces_field: true}
- id: portrait      # unchanged
- include: paperdoll@1
  as: doll
  with:
    capture_order: [body, pants, boots, coat, neckband, eyes, brows, nose, mouth, ears, hair]
    slots: [weapon, tool, head, body, legs]
    traits: true
    piece_types: [customization, equipment]
- include: motion-8dir@1
  as: animation
  with: {clips_list: player_clips, minimum: [walk]}
```

The exported record keeps the same keys `character.gd` reads (`sheets`, `paperdoll` -> `overlays`) through an
export map on the brick (`outputs.offsets.export_as: paperdoll`), so the game code does not change.

**PENDING (question 7): when the reference game's character type moves to bricks.** The earlier recommendation was to wait for the
milestone that wires the brick's actions. Vira wants all pre-DepthDriver pipeline code and the old partial unified
pipeline ported into DepthDriver and deleted from the reference game as soon as possible, so its old pipeline
branch can close without carrying code that would be deleted again soon. That asks for a different approach (port
and delete first, behavior-neutral, rather than wait). Which approach is being worked out with her; this draft
only records the wish. Nothing in the reference game is touched by this document.

**Superseded (2026-12-06):** question 7 is decided and done — the old pipeline was ported into
DepthDriver and deleted from the reference game, and new art goes through DepthDriver; see
design-questions.md, question 7.

## 1.10 Other bricks worth shipping first (generic)

| Brick | Steps | Needs |
|---|---|---|
| `turnaround-3d` | views (front/side/back pictures), mesh, refine, proportion check | kinds edit, mesh, refine; op `proportion` |
| `motion-8dir` | clips, rig probe, animate, sheet | Blender ops, op `sheet-pack` |
| `tileset-wang` | seamless materials, mask table, Wang tiles, TileSet | kinds tile, wang-tile; ops `wang-mask`, `godot-tileset` |
| `vfx-attach` | frames, attach points table, preview | kind frames; op `attach-points` |
