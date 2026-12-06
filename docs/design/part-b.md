# DepthDriver extension points, game data and benchmarks: design draft (Part B)

Status: **DRAFT. Design only: nothing here is built.** First written 2026-12-05; revised the same day with
Vira's answers to the 40 design questions (see "Decisions (2026-12-05)" at the top of the questions section at the
end). Items still waiting on her are marked **PENDING**. Nothing marked PENDING is decided.

**Name decided (2026-12-05): Bricks.** The reusable step pieces (earlier drafts said "subflows", "blocks",
"routers", then a "unit" placeholder) are called **bricks**: building blocks that are combined and rearranged to add
and remove steps in a subject's final ComfyUI workflow. Prose in this draft says "brick". The file and key names
in code samples use the new spelling (`bricks:`, `dd.bricks/1`, `bricks/`); they were renamed from the old
working spelling in the bricks-rename change (roadmap item `bricks-rename`, done). A brick file written under
the old spelling still loads: `depthdriver/catalog/bricks.py` accepts `dd.subflow/1` and `blocks:` as an alias.

Scope: seven parts. (1) Bricks: reusable step pieces a subject type includes. (2) Nodes: ComfyUI custom nodes
DepthDriver needs, and DepthDriver pipeline step plug-ins. (3) The game data store (one source of truth), with
subjects as outlines that link to each other. (4) The benchmark system. (5) Routing a request to a combination of
contributed features (the scenario catalog). (6) Art style packs, and where generic code still assumes pixel art.
(7) The signal chain: how a subject's steps are ordered into stages, which replaces the earlier "finish action"
proposal. Every open choice is in the numbered list at the end.

Ground rules this design keeps:

- **Workflow-first.** Anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow (UI format,
  `DD:*` titled inputs). Python plug-ins only do non-generative work: downscale, palette, packing, restack paste,
  TileSet writing, export adapters, OpenCV checks, Blender driving.
- **Generic DepthDriver, game data in the game.** Nothing game-specific ships in DepthDriver.
- **Non-technical users first.** Anything a plug-in or brick adds must render in plain words in the studio.
- **16 GB is the official baseline.** Other sizes are community recommendations.
- Existing pieces this builds on: type files (`dd.type/1`: steps with fields, actions, needs, group), the action
  catalog (`depthdriver/catalog/actions.yaml`), the workflow catalog (`workflows/catalog.yaml`), the subject store
  (one JSON record per subject under `depthdriver/subjects/<type>/<id>/`, symmetric `links: [{rel, id}]`),
  marks (`status.json`: workflows, actions `type/step/action`, steps), the Build list, and hardware profiles.

---

## Part 1. Bricks (Vira's "routers")

### 1.1 What a brick is

A brick is a **named, versioned group of steps** that any subject type can include, with parameters. It
bundles what a type file says today for those steps (fields, actions, needs, gates), plus what the brick needs
(workflow kinds, custom nodes, pipeline ops), where the style lock applies, what it produces for the next brick,
and how its marks are keyed. Examples: a layered paper-doll, turnaround to 3D model, 8-direction animation,
tileset plus Wang tiles, VFX attach points.

It is **not** code. A brick is a YAML file (plus optional recipes and checks). Code a brick needs comes from
the action catalog or a pipeline op plug-in (Part 2.2). This keeps bricks safe to share and easy to review.

### 1.2 The brick file (`dd.bricks/1`)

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
  ops: [restack, overlay-offsets]       # pipeline op plug-ins (Part 2.2), by id and major version
  nodes: []                             # ComfyUI node packs (Part 2.1)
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

Note (signal chain, Part 7): in the chain model each brick step also says which **stage** it belongs to and where
it may sit (`stage: finish`, `after: model`), so a brick is a ready-made, removable segment of a subject's chain.
The sample above shows the shape before that addition.

### 1.3 How a type includes one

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

### 1.4 Versioning

- Semver per brick. A type pins a **major** (`paperdoll@1`); DepthDriver uses the newest 1.x it has.
- A minor may add optional fields, params with defaults, outputs. A major may rename steps or fields.
- The subject record keeps `bricks: {doll: "paperdoll@1.2.0"}` from when each brick's first step started, so an
  upgrade can tell which subjects need a look ("Might need a look" uses the existing dirty-flag path).
- A major bump ships a small `migrate.yaml` (field renames and moves only, no code). `dd check` lists subjects
  that still need it; the studio shows them under the brick's heading.

### 1.5 Style-lock hooks

`style_lock: inherit` (default) means every generating action in the brick gets the game style lock plus the
type's `[style.types.<id>]`, exactly as a native step. `extend` lets the brick add a recipe-level prompt per
step (`recipes/<step>.yaml` inside the brick folder, which the game can override in its own
`depthdriver/recipes/<type>/<as>.<step>.yaml`). `none` is for bricks that generate nothing. A brick can never
replace the game's style lock.

### 1.6 Status marks and the Build list

- Actions inside a brick are marked `type/as.step/action` (no new scope). Workflows stay per workflow id. How
  marks work once a step can sit at several positions is open: see 7.4.
- New Build list rows: "Bricks not set up" (a brick whose `requires` are missing: ops, nodes, workflow kinds),
  listed once per brick with the types that include it, the same way "Actions not wired" groups today.
- `docs/ROADMAP.md` gains "Bricks" (shipped bricks and their `requires` state). A game's `BUILD.md` lists only
  bricks it includes.
- A brick can carry roadmap-only spec items like the spec catalog does.

### 1.7 Where community bricks live

Three tiers, same file format:

1. **In-repo `bricks/`** in DepthDriver: generic, reviewed, tested by CI (the e2e walks a fixture type that
   includes each one). Starter types may include these.
2. **In the game repo** `depthdriver/bricks/<id>/`: game-specific bricks, or a fork. Found first.
3. **Packages** (later): a git URL or a pip package exposing `depthdriver.bricks` data. Pinned in
   `depthdriver.toml` `[bricks] paperdoll = {git = "...", rev = "..."}`. Only YAML, recipes and checks are
   loaded from a package; any code it needs must come as a separate, explicitly trusted op plug-in (Part 2.2).

### 1.8 Worked example: the paper-doll, from the w15/w14 code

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
| `piece_frame` + `restack` | op `restack` (Part 2.2), action `overlay` | nothing |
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

### 1.9 Worked example: the reference game's character type with bricks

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

### 1.10 Other bricks worth shipping first (generic)

| Brick | Steps | Needs |
|---|---|---|
| `turnaround-3d` | views (front/side/back pictures), mesh, refine, proportion check | kinds edit, mesh, refine; op `proportion` |
| `motion-8dir` | clips, rig probe, animate, sheet | Blender ops, op `sheet-pack` |
| `tileset-wang` | seamless materials, mask table, Wang tiles, TileSet | kinds tile, wang-tile; ops `wang-mask`, `godot-tileset` |
| `vfx-attach` | frames, attach points table, preview | kind frames; op `attach-points` |

---

## Part 2. Nodes

Two different things share the word "node". The design keeps them apart.

### 2.1 ComfyUI custom nodes

**What:** node packs a saved workflow needs (for example a 3D wrapper or an int8 loader). DepthDriver does not
write or fork them by default; it declares, checks and (optionally) installs them.

**Declaring:** each workflow's catalog entry already has `nodes: []`. It becomes a list of pinned packs:

```yaml
nodes:
- {pack: comfyui-hunyuan3d-wrapper, repo: https://github.com/..., rev: 3f2a1c9, license: Apache-2.0, classes: [Hy3DModelLoader, Hy3DGenerate]}
```

`classes` are the node class names the workflow file uses; `tools/release_check.py` can verify every
non-core class in a saved workflow is covered by a declared pack.

**A shared registry** `nodes/packs.yaml` lists each pack once (repo, license, pinned rev, which workflows use it,
known VRAM notes), so two workflows cannot pin the same pack differently without a visible decision.

**Checking:** `dd doctor` reads `custom_nodes/` under the host's ComfyUI root (git rev of each pack) and, when
ComfyUI is up, `/object_info` for class names. It reports per workflow: present, wrong rev, missing.

**Installing:** `dd nodes install [--workflow id|--all]` clones the pinned rev into `custom_nodes/` and runs the
pack's `requirements.txt` in ComfyUI's Python, only after printing what it will do and asking (no silent
installs; Comfy Desktop users may prefer its manager). `dd nodes status` is the read-only view.

**Nodes DepthDriver itself ships** (only if needed): `comfy_nodes/` in the repo, one folder per pack, Apache-2.0,
installed by the same command. Candidates are glue only (for example a `DD:save` node that writes a sidecar with
seed and settings). Anything generative stays a model in a workflow.

**Licenses:** each pack's license is shown in `dd doctor` and the README model table gets a "custom nodes"
companion table. Packs with unclear or non-commercial licenses are flagged like the Qwen note.

### 2.2 DepthDriver pipeline step plug-ins ("ops")

**What:** Python functions for non-generative work between and after workflows: post-processing (downscale,
palette snap, trim, frame), packing (sheets, restack), export adapters (Godot TileSet, engine-specific records),
and checks (OpenCV proportions, seam checks). **Never** generation: an op that would make pixels from nothing,
call a model, or hit the network is refused by review and by the interface (no ComfyUI client is passed in).

**Interface:**

```python
# depthdriver/ops/api.py
@dataclass
class OpSpec:
    id: str                 # "restack"
    version: str            # semver
    label: str              # plain words, shown on the Build list
    takes: dict[str, str]   # {"sheets": "sheet_set", "order": "list"}
    gives: dict[str, str]   # {"sheet": "still"}
    params_schema: dict     # JSON schema for params
    gpu: bool = False       # true only for Blender-driving ops (they take the GPU lock)

class Op(Protocol):
    spec: OpSpec
    def run(self, ctx: OpContext, inputs: dict, params: dict) -> OpResult: ...

@dataclass
class OpContext:            # what an op may touch, nothing else
    scratch: Path           # the job's own scratch folder; outputs go here
    read: Callable[[str], Path]   # resolves an input file the job was given
    log: Callable[[str], None]
    canvas_px: int; source_px: int; palette: list[str] | None
```

`OpResult` lists output files by name and kind, plus plain-language problems (for a check op: pass/fail rows
that feed the "Did that work?" note).

**Registration:**

- Built-in ops: `depthdriver/ops/<id>.py`, registered in `depthdriver/catalog/ops.yaml` (id, module, version).
- Game-local ops: `depthdriver/ops/<id>.py` in the game repo, listed in the game's `[ops]` table. Code in the
  game repo is trusted the way the game's own code is.
- Third-party: Python entry points group `depthdriver.ops`, **off by default**; enabled per op in the host file
  (`[ops] allow = ["pkg:op"]`), because trust is a machine decision, not a repo decision.

**Sandboxing and trust:** ops run in-process (simple, fast) but only get `OpContext`. Real isolation is not
promised: the docs say plainly that an op is code you trust. Optional later: run third-party ops in a
subprocess with a scratch-only working directory and no network (Linux namespaces / Windows job objects).

**Testing:** each op ships `tests/` with fixture inputs and golden outputs (small PNGs under the release
check's size cap), run by `python -m unittest`. `dd ops test <id>` runs one op's fixtures. Ops show in the Build
list as rows like actions ("Ops not set up" when an included brick needs one that is missing), and they get
Working / Broken marks under a new `ops` scope only if Vira wants them marked separately (question below).

---

## Part 3. The game data store: one source of truth

### 3.1 Goal

Everything about a game's things in one place: descriptions, lore, dialog, tags, typed relationships, and the
assets, so people (in the phone studio, in plain words) and agents (through `dd` and a JSON API) can go from an
idea to an implemented thing without hunting through code constants, `.po` files and design notes.

### 3.2 Where the reference game keeps this today (checked on its pipeline branch)

| Data | Where today | Form |
|---|---|---|
| Enemy ids and base stats | `scripts/data/balance/enemies.gd` (`IDS`, `defaults()`) | GDScript constants |
| Enemy drop chances | `scripts/data/balance/vars_combat.gd` (`enemy_gold_chance`, `enemy_orb_chance`, chest chances) | GDScript vars, global not per enemy |
| Enemy roles, variety rules | `design/enemies-roster.md`, `design/enemies-loot.md` | prose |
| Artifact sets and items | `scripts/data/catalog.gd` (`SETS`, `ARTS` with id and set) | GDScript constants |
| Item display names and descriptions | `scripts/data/locale/en.po` (`item.<id>.name`, `item.<id>.desc`, 48 `item.` keys) | gettext |
| Gear names | `scripts/data/item_names.gd` (name keys per slot and type) | GDScript |
| NPC dialog | a dialog data script (`LINES`, `ONCE` per NPC) pointing at `talk.<npc>.<nn>` keys in `en.po` (19 `talk.` keys) | GDScript + gettext |
| Option lists (roster, props, clips, weapons, affixes, skills, body types) | `depthdriver/lists.yaml` | DD YAML |
| Subject types and art steps | `depthdriver/types/*.yaml`, recipes, style | DD YAML |
| Subjects (records, links, approved pictures) | `depthdriver/subjects/` (empty on w15 so far) | DD JSON |
| Art contract the game reads | `data/pipeline/export/`, `scripts/data/content_pack*.gd` | export JSON + GDScript readers |

So its facts are spread over GDScript constants, `.po` keys, design prose and DD config. Lore as such is
mostly prose in `design/`.

### 3.3 Model: entities, facets, typed links

- **A subject is an outline.** A subject is the outline of the features and assets one thing in the game
  requires: features are its facets and fields (what it is, stats, behaviour notes, lore, dialog); assets are
  what its steps produce (pictures, a model, clips, sounds). The type is the template for that outline; the
  steps are how each asset gets made. Every thing is a subject record (`type`, `id`, `name`, steps, facets).
  No second store.
- **Subjects interact through associations.** Typed links (below) say how one thing relates to another: an enemy
  drops an item, an outfit is worn by a character, an NPC lives in an area, an item uses an icon. The same links
  drive the studio ("Drops: Wolf pelt"), consistency ("Might need a look" when a linked thing changes), routing
  (Part 5: "an enemy that drops a key" needs an enemy outline, an item outline and a `drops` link) and export.
- **Facets** are new record sections that are not art steps: `text` (description, lore, flavor), `dialog`,
  `tags`, `stats` (already a step on several types). A type declares facets like steps:

  ```yaml
  facets:
  - id: lore
    fields: [{key: description, kind: long, localized: true}, {key: lore, kind: long, localized: true}]
  - id: dialog
    fields:
    - key: lines
      kind: table
      columns: [{key: key, kind: text}, {key: text, kind: long, localized: true}, {key: once, kind: bool}, {key: when, kind: text}]
  ```

  Facets have no approval gate by default (writers edit freely); a type may mark one `gated: true`.
- **Typed links** replace today's symmetric `{rel, id}`. A relation catalog per game
  (`depthdriver/relations.yaml`) names each relation once with both directions:

  ```yaml
  schema: dd.relations/1
  relations:
  - {id: drops,    from: [enemy, boss], to: [item, equipment], inverse: dropped_by, props: {chance: number}}
  - {id: lives_in, from: [npc],         to: [area],            inverse: home_of}
  - {id: uses_icon, from: [item, equipment], to: [ui],         inverse: icon_of, max: 1}
  - {id: has,      from: [character],   to: [customization, equipment], inverse: part_of, props: {slot: text}}
  ```

  Stored once on the `from` record (`links: [{rel: drops, id: wolf-pelt, chance: 0.25}]`); the inverse is
  computed for reading, never stored twice (fixes today's mirror-on-save writes and merge conflicts).
  Existing `{rel, id}` links read as untyped until a relation is declared.
- **Assets** stay what they are: approved files next to the record and export outputs. A facet can reference an
  asset (`icon: {subject: ui/ash-bell-icon}`) through a relation, not a path.

### 3.3a Lore, descriptions and the tag pool (decided 2026-12-05)

- **Lore that is not about one thing** (world history, factions, places in general) is a **`lore` subject type**
  in the game (question 18, option a). It gets links, the studio and export like any subject.
- **Markdown upload (shipped).** In the studio a person can also **upload markdown files** and organize them with
  associations however they like: an uploaded file becomes a `lore` subject whose text is the file (the original
  file is kept next to the record), and it can then be linked to enemies, areas, items and so on with the same
  typed links, or to other lore. No folder structure is forced on the writer; links are the organization. Uploads
  stay plain text/markdown only (no scripts, no pictures embedded by path), and images in a markdown file are not
  fetched. The upload lives on the Lore type page ("Upload a markdown file"); the name comes from the file's first
  heading, or its file name when it has none, and a name can be given instead. A file over 1 MB, or anything that
  is not markdown, is refused in plain words. The upload goes through the shared game-data layer
  (`dd data upload-lore`, `POST /data/lore/upload`, MCP `upload_lore`), not a second store, and the `lore`
  subject's single step (Text) approves once the lore text is there — the text is the step's content, so no note
  has to be written to approve it.
- **About, on the subject page (shipped).** Every subject page has an About section with editors for its facets
  (lore text and description, dialog lines, tags), saved through the same data layer. The subject page also offers
  the typed-link form when the game declares relations for the type (the relation, its targets and its values);
  games without relations keep the free-text link form. The About section sits on the overview page for now; the
  tabs reorganization (Art / About / Lines) is a later game-data slice.
- **Lore and descriptions are also a pool of tags (shipped, in part).** Short phrases in a subject's lore and description (and in its
  linked subjects') can be referenced from prompts and recipes, so an art prompt can say "use the tags of this
  subject and the thing it is worn by" instead of copying text. What shipped: a tag pool per subject — its own tags
  first, then the tags of everything it links to in either direction, each named once with the subject it came
  from (`dd data tags`, `GET /data/<type>/<id>/tags`, MCP `tag_pool`) — offered as chips where a prompt is written
  (the adjust panel), where tapping one adds it to the description. Tags are hand-written for now. Not built:
  naming a tag pool in a prompt recipe (for example `{tags}` or `{tags: worn_by}`; syntax not designed yet), and
  marking linked subjects "Might need a look" when a description or lore line changes (a type opt-in for later).
  How tags are picked (written by hand, or suggested by a local model for a person to accept) is a new open
  question (question 42).

### 3.4 File format in the game repo

- One file per entity. Today a record is JSON (`depthdriver/subjects/<type>/<id>/...`). Long hand-written text
  diffs badly in JSON, so the proposal is one YAML file per subject (`depthdriver/subjects/<type>/<id>.yaml`)
  with stable key order, block scalars for long text, sorted links, and no timestamp churn on unchanged facets.
  Alternatives are in question 15.

- **Storage backend (decided 2026-12-06).** The files are the store. All reads and writes go through the data
  layer — the `dd data` CLI and the JSON API share it — and nothing reads the files directly, so the storage
  behind the layer can change without changing any caller. A database is not the store: if finds or graph
  reads get slow, concurrent writes from the studio and agents start clobbering each other, or subject counts
  reach the hundreds, the answer is a derived index (for example SQLite) built from the files, not a
  replacement store. The files keep their git diffs and remain the source of truth.
- Localized text: the record holds the **source language** text and a stable key
  (`item.ash_bell.desc`); translations live in `.po` files that DepthDriver reads and writes
  (`depthdriver/locale/<lang>.po`, or the game's own `scripts/data/locale/` via a path in `[locale]`).
  Keys never change once shipped (the reference game's `en.po` rule).
- `dd check` validates facets, relation endpoints (types and `max`), dangling links, missing translations.

### 3.5 How agents read and write it

- `dd data get <type>/<id> [--json]`, `dd data find --type enemy --tag undead`, `dd data set <type>/<id>
  lore.description "..."`, `dd data link enemy/wolf drops item/wolf-pelt --chance 0.25`, `dd data graph
  enemy/wolf` (neighbors), `dd data upload-lore fall.md` (a markdown file becomes a lore subject),
  `dd data tags <type>/<id>` (the tags a prompt can reference for one subject). Every write goes through the same validation the studio uses.
- **Tuning has to be a few calls** (question 13). Anything an agent may need to tune, stats and drop tables above
  all, is editable with one or two commands: for example `dd data set enemy/wolf stats.hp 40`, `dd data link
  enemy/wolf drops item/wolf-pelt --chance 0.3`, and a bulk form that applies one change to everything matching a
  `find` (shape not designed yet). `dd data export` then regenerates the game's files.
- The studio's JSON API gets `/data/...` routes with the same shapes. `dd img` (the image tools) is exposed the
  same way, so one JSON layer serves the CLI, the studio and agents.
- **A thin MCP server, started early (question 17, decided).** Vira asked for whichever is more efficient long
  term. The decision: start a **thin MCP server (`dd mcp`) early, as a wrapper over that same JSON API**, not as
  a second implementation. It exposes `get`, `find`, `set`, `link`, `graph` and the `dd img` tools. Agents use it
  during Build sessions, and the mistakes agents make with it (wrong arguments, confusing tool names, missing
  calls) are collected by hand from those sessions and used to reshape the API before it hardens. Local only,
  read-only unless started with `--write` (as first drafted). Because it is only a wrapper, the CLI and the studio never depend on it. Roadmap item: `mcp-server`.
- Writes from agents record `by` (from `[me] name` or `--by agent-name`) like marks, and land as normal file
  changes for review in git.

### 3.5a The MCP server (`dd mcp`): specification

**Decided (question 17).** Start an MCP server early as the optimized agent tooling for the whole
DepthDriver system — not only game data. Agents working a Build session reach everything they need through it:
game data, image tools, catalogs, the build list and roadmap, status and Working/Broken marks, Verify checks,
feedback reports. The mistakes agents make with it (wrong arguments, confusing tool names, missing calls) are
collected by hand from those sessions and used to reshape the API before it hardens. Because it is only a
wrapper, the CLI and the studio never depend on it. Roadmap item: `mcp-server`.

**Startup.** `dd mcp [--game DIR] [--write] [--by NAME]` starts the server on standard input and output,
local only: no network socket, no HTTP listener, no login. The game folder is found the same way as `dd data`
(`--game`, else this folder or its parents). It holds one studio Backend for that game for the whole session
and runs until its input closes. Standard output carries only the protocol: anything the server wants to say to
a person (startup notes, errors about the game folder) goes to standard error, so an agent reading stdout never
sees it. `--write` turns writes on; without it the server is read-only (below). `--by NAME` signs writes;
otherwise the host file's `[me]` name, like `dd data`.

**Protocol.** JSON-RPC 2.0, one message per line on standard input/output.

- `initialize` — the client says which protocol version it speaks; the server answers with the version it
  speaks (`2024-11-05`), `capabilities: {tools: {}}`, and `serverInfo: {name: "depthdriver", version: <the
  package version>}`. Only tools are offered: no resources, no prompts.
- `notifications/initialized` — a notification, so no answer.
- `tools/list` — every tool with its name, a plain-words description, and its input shape.
- `tools/call` — `{name, arguments}`; the answer is `{content: [{type: "text", text: "<the result as
  JSON>"}]}`.
- `ping` — answers `{}`.
- Anything else the server does not know is a JSON-RPC error: no such method `-32601`, a message that is not
  JSON `-32700`, arguments that do not fit a tool `-32602`, all in plain words. A tool that cannot run (bad
  arguments, an unreadable picture, a missing optional program, a read-only refusal) is *not* a protocol
  error: it answers `isError: true` with the same plain words the CLI would print. A check that did not pass
  is not an error either: the tool's result comes back as usual, with `ok: false` in it (the `fail` flag the
  tool sets is folded into `ok`, exactly as `dd img TOOL --json` does), so the agent can read what failed.

**Wrapper-only rule.** Every tool calls the same layer as the CLI and the studio JSON API, and adds no
behaviour of its own: the data tools call the `depthdriver.data` functions on the same store; the picture
tools call the same `dd img` tool functions, with arguments built from the same argparse definitions, so the
CLI and the server can never drift apart; catalogs, the build list, status, Verify and feedback go through
the same loaders and Backend the studio uses (`catalog.actions()` / `catalog.workflows()`, `buildlist`,
`Status`, `Backend`). No new queries, no new writes, no second copy of a check. If the API cannot serve
something, the server does not offer it. Anything that would need a genuinely new backend capability is a
follow-up below, not built here.

**Token-optimized.** The tools are shaped for agents, not for a screen:

- *Compact returns.* Every tool returns only the fields its table lists. Lists return summaries (ids, labels,
  states, counts); the full text lives behind a detail tool (`roadmap_item`, `build_section`) or the record
  itself (`get`).
- *Pagination.* Every tool that lists things takes `limit` (default 50, at most 200) and `offset` (default 0)
  and returns `{..., total, limit, offset}` alongside the page, so an agent never gets a full dump it did not
  ask for.
- *Batch tools.* `get_many` reads several subjects in one call instead of one call each; `set_many` applies
  one change to everything a `find` matches in one call (below).
- *Summaries over dumps.* `roadmap` and `build` return counts and per-group sizes; the rows come from
  `roadmap_item` / `build_section`. `status` returns counts by state alongside the marks.

**Game data tools.** The same shapes as `dd data --json` and `/data/...`:

| tool | arguments | returns |
|---|---|---|
| `get` | `type`, `id` | the whole record (same as `dd data get type/id --json`). The record is the record: use `find` when a summary will do. |
| `get_many` | `subjects: [{type, id}]` | `{subjects: [{type, id, subject} or {type, id, error}]}` — one entry per subject asked for, in order. A subject that is not there reports its error in its entry instead of failing the whole call. |
| `find` | `type?`, `tag?`, `name?`, `limit?`, `offset?` | `{subjects: [{id, type, name, tags}], total, limit, offset}` — the public summary rows. |
| `set` | `type`, `id`, `path`, `value`, `by?` | the whole updated record. `path` is `facet.field`, or a list facet such as `tags`; `value` is words, a number, true/false, a list or an object — the same rule as `dd data set`. Refused in plain words when the value does not fit the field the type declares. |
| `set_many` | `type?`, `tag?`, `name?`, `path`, `value`, `by?` | `{applied: [{type, id}], refused: {type, id, reason} or null, skipped: [{type, id}]}`. This is the bulk form 3.5 left undesigned: one change applied to everything a `find` matches, through the same `set_field` validation per subject. It applies in order and stops at the first refusal, so the answer says exactly what changed, what was refused and why, and what was never attempted. No matches means nothing applied and no refusal. |
| `link` | `type`, `id`, `rel`, `target`, `props?`, `by?` | the whole updated record. `target` is `type/id`; `props` is an object of plain values. Refused in plain words when the link does not fit the relation the game declares. |
| `graph` | `type`, `id` | `{subject: {id, type, name, tags}, neighbours: [{rel, id, type, name, direction, props}]}`. Links in read under the inverse relation when the game declares one. |
| `upload_lore` | `filename`, `text`, `name?`, `by?` | the whole new record. `filename` ends `.md`; `text` is the markdown. The name comes from the file's first heading, or its file name. Refused in plain words when the file is not markdown, empty, or over 1 MB. |
| `tag_pool` | `type`, `id` | `{tags: [{tag, from, name}]}` — the subject's own tags first, then the tags of everything it links to in either direction, each named once with the subject it came from. |

**Picture tools.** One tool per `dd img` tool, named `img_<name>` (`img_info`, `img_crop`, `img_diff`, and so
on). Its arguments are exactly that tool's CLI arguments, same names and meanings; the input shape is built
from the same argparse definitions, so a new `dd img` option appears in the server without a second list to
keep. Picture paths are relative to where the server was started, same as `dd img`. The result is the tool's
result dict as JSON — the same shape as `dd img TOOL --json`, including `ok`, `tool`, and `outputs` (the
pictures it wrote) when it writes.

**Catalog tools.** Summaries from the same loaders the Build page reads; the full catalog files stay where
they are and are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `catalog_actions` | `wired_only?`, `limit?`, `offset?` | `{actions: [{id, label, about, wired, port, inputs}], total, limit, offset}`. Leaves out each action's `fields` and `makes`/`gpu`/`subject`/`recipe` flags: an agent that needs them reads the catalog file. |
| `catalog_workflows` | `kind?`, `state?`, `limit?`, `offset?` | `{workflows: [{id, label, kind, family, state, port, heavy, models, fit}], total, limit, offset}`. `state` is `missing` (no saved file yet) or `untested`; `models` is the plain-words model line; `fit` is how the workflow fits this machine's profile (`{state, words, peak_mib, source, why}`). Leaves out the workflow file contents and node details. |
| `catalog_types` | — | `{types: [{id, label, note, steps: [step ids], facets: [facet ids]}]}`. Leaves out each step's actions and each facet's fields: an agent that needs them reads the type file. |
| `brick` | `path` | `{brick: {...}}` — one brick file loaded and returned in the new spelling (the old `dd.subflow/1` and `blocks:` spellings load as `dd.bricks/1` and `bricks:`), refused in plain words on an unknown schema. |
| `bricks` | `limit?`, `offset?` | `{bricks: [{id, version, label, about, source, path, steps}], broken: [{path, problem}], total, limit, offset}` — the game's own bricks first (`depthdriver/bricks/<id>/`), then the in-repo ones (`bricks/<id>/`); a brick file that will not load is listed under `broken` with the reason, and never breaks the list. |

**Build and roadmap tools.** From the same `buildlist` generator as `dd build-list`; the generated markdown
files are never returned whole.

| tool | arguments | returns |
|---|---|---|
| `build` | — | `{counts: {working, broken, untested, missing, unwired}, sections: [{id, title, about, rows}]}` — the Build list as counts and per-section sizes. The rows themselves come from `build_section`. |
| `build_section` | `section`, `limit?`, `offset?` | `{section, title, rows: [...], total, limit, offset}`. One section of the Build list (`broken`, `untested`, `missing`, `unwired`, `seams`, `decide`, `spec`, `notes`), each row as the generator builds it. |
| `roadmap` | `milestone?`, `area?`, `status?`, `limit?`, `offset?` | `{items: [{id, title, status, milestone, area, priority, needs}], total, limit, offset, counts: {by_milestone, by_status}}`. Deliberately leaves out each item's `want` text: that is what `roadmap_item` is for. |
| `roadmap_item` | `id` | the whole spec item, all fields, as written in `spec.yaml`. |

**Check tool.** `check` (no arguments) returns the same result `dd check` prints, as structured
data: `{game, root, found_by, counts: {types, recipes, roles}, problems, notes, ok}`. The
composition lives in one shared function (`depthdriver/core/check.py`), so the CLI and the server
never hold two copies of it. It only looks.

**Status and mark tools.** The same `status.json` the studio reads and `dd status` lists.

| tool | arguments | returns |
|---|---|---|
| `status` | `scope?` | `{marks: {workflows: {...}, actions: {...}, steps: {...}}, counts: {working, broken, notes}}` — the marks file as it stands, with counts by state. `scope` narrows it to one of `workflows`, `actions`, `steps`. Untested is everything not marked, so it is not stored and not returned as a list. |
| `mark` | `scope`, `key`, `state`, `note?`, `by?` | `{scope, key, row}` — marks one workflow, action or step `working` or `broken`, with an optional note. Refused in plain words on an unknown scope or key, or a state that is not `working` or `broken`. Keeps `BUILD.md` in step, like the studio. Leaves out the full marks file: ask `status` for that. |
| `mark_note_delete` | `scope`, `key`, `index` | `{scope, key, row}` — deletes one note from a mark, by its position in the note list. |

**Job tools.** The studio's own job lifecycle: the server keeps the same registry file the
studio server keeps (`wip/_studio/jobs.json`), and starting a run goes through the same start
path the studio page uses, so the MCP never holds a second copy of it. `dd mcp --simulate`
runs practice mode, with fake jobs on the practice store, the same as `dd studio --simulate`.

| tool | arguments | returns |
|---|---|---|
| `job_start` | `cmd`, `subject?`, `step?`, `args?`, `ack_soft?` | `{job}` — the run as started (`id`, `cmd`, `subject`, `step`, `status`, `stage`, `pct`, `simulated`, `gpu`, `ask_about`). Refused in plain words on an unknown command, a step the command is not on, a step that is not open yet, or a busy GPU. Needs `--write`. |
| `job` | `id`, `since?` | `{job}` — the run's status, stage, progress, result and the events since the sequence number given. A finished run also carries its pictures. |
| `jobs` | `limit?`, `offset?` | `{jobs: [...], total, limit, offset}` — the runs, newest first. |
| `job_cancel` | `id` | `{job}` — the run after the cancel was asked for. A finished run is returned as it stands. Needs `--write`. |

**Verify tool.** `verify` (`limit?`, `offset?`) returns the same pending checks as the studio's Verify
screen: `{checked, total, pending: [{scope, key, kind, title, about, how}], pending_total, limit, offset, plan, new_reports}`. `pending`
is paged; `pending_total` is how many pending checks there are in all, so the page can be placed;
only the words); `new_reports` is the count of unseen feedback reports. The tool only lists: marking a check
Working or Broken is `mark`.

**Feedback tools.** The same reports the studio files and lists.

| tool | arguments | returns |
|---|---|---|
| `feedback` | `state?`, `kind?`, `limit?`, `offset?` | `{reports: [...], new, total, limit, offset}` — newest first. Each report is stored as filed (`id`, `kind`, `words`, `trait`, `checker_said`, `where`, `location`, `by`, `at`, `state`, `seen_by`, `seen_at`); `trait` and `checker_said` are set only on a checker miss, `null` otherwise; `new` counts the unseen ones. |
| `feedback_report` | `kind`, `words`, `trait?`, `checker_said?`, `location?`, `by?` | `{report}` — files one report. `kind` is `Gap`, `Bug`, `Feedback` or `Checker miss` (stored as the lowercase id `gap`, `bug`, `feedback` or `checker-miss`, exactly as the studio stores it); `words` is what is wrong (required, under 2000 characters); `location` names where in the studio (`route`, `view`, `subject_id`, `subject_type`, `step_id`, `action`, `job_id`, `image`). A checker miss also needs `trait` — which checklist trait the checker got wrong, in plain words, or `"not listed"` when the checklist does not list the problem — and may carry `checker_said`, what the checker said about that trait. Refused in plain words on a missing kind or empty words, a checker miss with no trait, or a location naming a subject, step or picture that is not there. |
| `feedback_seen` | `id`, `by?` | `{report}` — marks one report seen. |

**Read-only (default) vs `--write`.** Without `--write`, the server refuses before anything runs, in plain
words — for example "read-only: start `dd mcp --write` to change anything" — and nothing is written. The
writes are: `set`, `set_many`, `link`, `mark`, `mark_note_delete`, `feedback_report`, `feedback_seen`,
`job_start`, `job_cancel`, and
every picture tool that writes a file. These tools only look, so they run read-only: `check`, `bricks`, `job`,
`jobs`, `info`, `probe`,
`count`, `spans`, `contrast`, `ocr`, `palette`, `seams`, `motion`, `edges`, `sharpness`, `rim`, `find` — plus
`diff` without `--heatmap`, `regions` without `--annotate` or `--out`, `pixelgrid` without `--sample` or
`--fill`, and `filter --list`. Everything else under `img_` writes a picture and needs `--write`. With
`--write`, all tools run; data writes record `by` like the CLI.

**Not exposed.** `run` (runs a saved ComfyUI workflow directly: runs go through actions instead, via
`job_start` or the studio), `studio` (starts the phone studio itself), `init` (scaffolds a game),
`doctor` (validates the machine, and prints rather than returning structured data), `profiles`
(hardware profiles; the workflow fit in `catalog_workflows` is the part agents need). These stay CLI-only.

**Follow-ups (built here).** The three follow-ups from the MCP server PR are built: listing bricks
(`bricks`, on the minimal registry in `depthdriver/catalog/bricks.py`), a structured `check` tool
(the `dd check` composition in one shared function, `depthdriver/core/check.py`), and job control
(`job_start`, `job`, `jobs`, `job_cancel`, on the studio's own job lifecycle). Job control still
needs a real ComfyUI run to confirm: its spec item stands at pending verification, and the Verify
screen lists it.

**Slice 1 (built):** `dd data` (`get`, `find`, `set`, `link`, `graph`) and the studio JSON API (`/data/...`)
with the same shapes — facets, tags and typed links, validated as above. Links are stored once on the `from`
record; the inverse is computed when reading. Studio tabs, export and migration are later slices.

### 3.6 How the studio edits it (non-technical first)

- Each subject page gets plain tabs: **Art** (today's steps), **About** (description, lore), **Lines** (dialog
  rows, one card per line with "plays once"), **Links** ("Drops", "Lives in", chips you tap to open, a "+ Add"
  sheet that only offers valid targets). No ids on screen; names only.
- Translations: a "Languages" sheet per text field showing which languages are missing; editing a translation is
  the same text box.
- A changed description or lore line marks linked subjects "Might need a look" only when the type opts in (art
  prompts may read lore).

### 3.7 Export into the game

**Decided (question 13): DepthDriver data is authoritative,** and the per-domain migration plan is the way to get
there. Anything an agent may need to tune is made easy through a few CLI calls (3.5).

- **Authoritative, per domain.** One domain at a time moves to DepthDriver: lore, dialog and names first, then
  stats, then drop tables as each is migrated. While a domain has not moved, the game's file stays the only
  writable copy; once it has moved, DepthDriver is, and the game's file for it becomes generated. A field never
  has two editable copies.
- `dd export` generates the game's data files (GDScript constant files or JSON the game loads, `.po` source
  entries). Generated files carry a "generated, do not edit" header, and CI fails when they are stale, like
  `BUILD.md`.
- The game's readers switch over one file at a time behind the existing export index ("an id missing from the
  export index stays on today's paths").

Migration sketch for the reference game: enemies from `balance/enemies.gd` and items from `catalog.gd` become enemy and item subjects
(ids unchanged); names and descriptions move from `en.po` into the records' `lore` facet with the same keys;
the dialog data script becomes `dialog` facets on the vendor and receptionist NPC subjects.

**Drop chances are per enemy** (question 19, decided). Today they are global (`vars_combat.gd`): every enemy pulls
once from the current single loot table. So that the migration changes no balance, it **seeds every enemy with
identical per-enemy `drops` entries** copied from that table, with the same chances; only after the migration does
anyone tune one enemy differently. A check compares the seeded game's drops with the old table so a mismatch is
caught before the game's readers switch over. (The exact numbers are read from `vars_combat.gd` at migration time,
not copied from this draft.)


### 3.8 Future: interaction history and progression conditions

Noted 2026-12-05 as a later consideration (roadmap item `interaction-history`). **Not designed yet.** Nothing in
this section is decided.

The game data store (this part) already holds the static shape of a game's things: subjects, facets, and typed
links (question 14, decided: a per-game `relations.yaml`, links stored once on the `from` side). Those links say
how things *relate* (this character lives here, this enemy drops that item). They do not yet say what has
*happened* between them, or when a piece of the story is allowed to happen.

Vira asked for three related capabilities, for later:

- **An interaction history** the game can use to track what interactions different things have had. Authors would
  describe the kinds of interaction that can be recorded on a subject link (a conversation that took place, a gift
  given, a fight lost). The running game would then keep a log of which of those have happened.
- **Global progression flags**, such as main-quest stages, that many subjects can read: a town opens a new line of
  dialog only after the main quest has reached a named point.
- **Compound conditions across linked subjects' storylines**, on a smaller scale than a global flag: "play this
  scene if character A's storyline has reached these requirements *and* character B's storyline has reached these
  other requirements."

How this relates to what is already decided, without prejudging the design:

- It would live in the **game data store**. DepthDriver is the authoritative place to author possible
  interactions, flags and conditions, and `dd export` would generate what the game reads (question 13). A likely
  split, not decided: the player's actual history and which flags are set are save-game state, and would live in
  the game, so a field never has two editable copies.
- It would build on **typed links** (question 14): a history entry can hang off a link between two subjects, and a
  condition can name those links and other subjects' storyline states. New relation kinds, or properties on
  existing ones, are one possible shape; they are not chosen yet.

Open questions (none decided):

1. Where is an authored interaction stored: as properties on a typed link, as a facet on one of the subjects, or
   as its own record?
2. Who writes the runtime log: only the game in a save, or does DepthDriver also keep a playable "what has
   happened so far" state for studio preview?
3. Are global flags a special flag list, or ordinary subjects (for example a `quest` type) with their own links?
4. Who evaluates compound conditions, DepthDriver at export (baked into generated dialog or quest files) or the
   game at runtime, and how does a writer author them in plain words in the studio?
5. How do conditions and history show up for agents (`dd data`) and in export, without making the store harder
   for a non-technical person to edit?

---

## Part 4. The benchmark system

### 4.1 Goal

Reliably test and score model setups (workflow plus settings plus profile) on the same work, keep every result
picture for side-by-side comparison, and run batches from the studio. Results feed hardware profile
recommendations and Working / Broken marks.

### 4.2 Suite format (`dd.bench/1`)

```yaml
# benchmarks/suites/characters-basic.yaml   (generic suites in DepthDriver; game suites in the game repo)
schema: dd.bench/1
id: characters-basic
label: Characters, front and side
kind: still                      # which workflow kind it tests (or edit, mesh, ...)
subject_type: character          # resolves fields, recipes and checks like a real subject
seeds: [11, 22, 33, 44]          # fixed; every setup runs every seed
cases:
- id: mannequin
  fields: {summary: "A clean mannequin in a T-pose, arms out, feet apart."}
  references: [refs/mannequin-front.png]          # optional input or comparison pictures
  expect:                                         # checklist traits, scored per result
  - {trait: "arms straight out", weight: 2}
  - {trait: "feet apart, feet not blocks"}
  - {trait: "no text, no border"}
  views: [front, side]
- id: hooded-scout
  fields: {summary: "A small scout in a green hood with a short bow."}
  expect: [{trait: "green hood"}, {trait: "holds a bow"}]
setups: [qwen-int8, klein-base-4b, zimage-turbo]  # workflow ids; or "all of kind"
settings: {width: 1024, height: 1024}             # shared; per-setup overrides allowed
```

### 4.3 Metrics

| Metric | How | Note |
|---|---|---|
| Time to result | wall clock per run, plus model load time separately | first run after a family switch is reported apart |
| VRAM peak | `nvidia-smi` sampled during the run | fills `vram_mib` evidence for profiles |
| Accuracy (machine) | Qwen3-VL checklist: each `expect` trait yes/no with a short reason; score = weighted share | the M4 review workflow; same prompt template every time (versioned, so misses can be compared across versions) |
| Accuracy (human) | phone rating per result: each trait yes/no, plus 1-5 overall; plus "the checker missed this" (4.5a) | blind: setup names hidden until rated |
| Iterations to approval | in normal studio use: runs per approved picture, per setup | real-world signal, not a suite run |
| Style-lock adherence | checklist traits from the style lock (palette, outline, background) plus palette distance after the last chain step that changes colours (7.2) | |
| Image-tool signals | configurable edge-detection and similar filters (`dd img`) turned into numbers or overlays that the VL review can be shown next to the picture | feeds the checklist, never replaces a person |
| Consistency across views | Qwen3-VL "same character?" on front/side/back pairs, plus silhouette-height ratios (OpenCV) | for multi-view suites |
| Failure rate | runs that error, out of memory, or are blank | |

### 4.4 Run records and results store

- A run record per (suite, case, seed, setup): settings, profile id, card name, DepthDriver version, workflow
  file hash, times, VRAM peak, scores, the result file name. Schema `dd.bench.run/1`, one JSON lines file per
  batch.
- **Pictures stay local** by default (`<wip>/bench/<batch>/`), because they are large and may be unreleased art.
  **Summaries are committed** (`depthdriver/bench/<suite>.json`: per setup per profile, median and spread), so
  a repo shows results without the images. Generic DepthDriver suites can commit a small, downscaled contact
  sheet under `docs/media/` within the release check's caps.

### 4.5 Studio UI (phone-friendly)

- **Benchmarks** under Coverage: list of suites with last results ("Klein 4B: 8 of 10 traits, 14 s, 7.9 GB").
- **Set up a batch:** pick a suite, tick setups (each with its fit chip for this PC), seeds count; shows an
  estimate of total time from past runs; queues as one long job that respects one GPU job at a time and one
  family at a time (runs grouped by family to avoid reload churn).
- **Compare:** a swipeable grid, one row per case, one column per setup (two columns on a phone, pick which),
  tap to enlarge, the same seed lined up. Blind rating mode hides setup names.
- **Results to marks:** after a batch, the studio offers "Mark Working" for setups above a threshold and
  "Mark Broken" with the failing traits as the note (never automatic: a person confirms).

### 4.5a Checker-miss feedback (decided 2026-12-05, question 20)

The Qwen3-VL checklist will sometimes pass a picture that a person fails, or fail it for the wrong reason, or not
list the trait that actually matters. Vira wants a way to flag that, so the checklist improves.

- **"The checker missed this."** On any result a person rates or rejects (in a benchmark compare, and also in a
  normal "Did that work?" or review step) there is one extra button. It records the picture, which checklist
  trait the checker got wrong or "a problem the checklist does not list" with a few words in the person's own
  language, what the checker said, and what the person says. Plain words only; no ids on screen.
- **Where it goes.** A checker miss is filed through the shipped feedback reporting, as kind
  `checker-miss` on a `dd.feedback/1` record: the picture, which checklist trait the checker got wrong
  (or `"not listed"` when the problem is one the checklist does not list), what the checker said about
  that trait, and the person's own words. It never changes a mark by itself (question 23 still
  holds) — filing one touches no mark.
- **How it feeds improvement.** The feedback list counts misses per trait ("arms straight out: missed 5
  of 12"), and the unlisted problems people keep writing in. A person then rewords a trait, splits it,
  or adds a new one to the suite's `expect` list or the generic checklist; checklist and prompt
  template versions are recorded in run records so a before/after rate can be compared. Whether an agent may
  propose the wording changes is left for later. When benchmark batches exist, the same counts belong on
  the batch too (`dd bench misses`); until then the feedback list is where they live.
- Roadmap item: `checker-miss-flags`.

### 4.6 Feeding hardware profiles

A batch on a card records peaks and times per setup; `dd bench export --profile` writes a suggested
`profiles/<size>.toml` diff (picks plus `why` lines citing the batch), which a contributor opens as a PR or the
"Benchmark result or setup recommendation" issue template. 16 GB batches update the baseline; others update
community recommendations.

Far future (roadmap item `telemetry`, after benchmarks; not designed here): optional, off-by-default, opt-in
anonymous telemetry (hardware hash, model usage and VRAM, generation speed, tune iteration counts, pass/fail)
would feed these same community recommendations and benchmark summaries, privacy first.

### 4.7 Fairness rules

- Same prompts (recipe plus style lock plus case fields), same seeds, same resolution and steps unless the
  suite says a setup's own defaults are under test.
- One model family on the GPU at a time; on 16 GB, never two GPU jobs; text encoders on the CPU as the profile
  says. Load time measured and reported apart from generation time.
- Warm-up run discarded per family; the order of setups rotates per seed to spread thermal drift.
- The scorer (Qwen3-VL) runs after the batch, as its own family, never interleaved.
- Results carry the workflow file hash; a changed workflow is a new setup row, not a silent update.

---

## Part 5. Routing a request to contributed features (the scenario catalog)

### 5.1 The idea

Contributors add features of five kinds: **subject types**, **bricks**, **workflows**, **nodes**
(ComfyUI packs and pipeline ops) and **art style packs** (Part 6). Over time the repo holds many ways to make
things. A user (or an agent) should be able to ask for an outcome in plain words ("an 8-direction hero with
swappable outfits", "a seamless dungeon floor with Wang edges", "a talking shopkeeper in the market") and get a
**route**: the combination of those features that reaches it on their machine, in their style.

### 5.2 Scenarios: the recipe book

A **scenario** is a small, contributable YAML file that names an outcome and the features that reach it:

```yaml
# scenarios/hero-8dir-outfits.yaml
schema: dd.scenario/1
id: hero-8dir-outfits
label: A player character, 8 directions, swappable outfits
asks: ["8 direction character", "top-down hero", "paper doll", "swappable clothes", "customizable player"]
makes:                          # the subject outlines it creates and how they link
  - {type: character, as: hero}
  - {type: equipment, as: outfit, many: true, link: {rel: worn_by, to: hero}}
uses:                           # features, each by id and major version
  types: [character@1, equipment@1]
  bricks: [turnaround-3d@1, paperdoll@1, motion-8dir@1]
  kinds: [still, edit, mesh, refine]   # workflow kinds; the game's or profile's pick fills each
  ops: [restack@1, sheet-pack@1]
styles: [any]                   # or the style packs it is known to work with
fits: [16gb]                    # profiles it has evidence for (benchmarks or marks); others: unknown
```

Scenarios live where bricks do: DepthDriver's `scenarios/` (generic, expanded on the fixture game in CI), the
game repo (`depthdriver/scenarios/`), and later packages.

### 5.3 How DepthDriver picks or suggests a route

1. **Match.** The request is matched against `label` and `asks` (keywords and synonyms; an optional local model
   may rank later, never required, never a cloud call). The studio shows up to three matches.
2. **Resolve.** For each match: which types, bricks, ops and workflow kinds the game already has, which would be
   added, and how each workflow pick fits this PC's profile. Build list states decide the wording: Working,
   Untested, Broken, Not set up yet.
3. **Explain.** One plain card per route: "Makes a hero and outfits. Uses 3 bricks you have and 1 new one
   (Paper-doll). Pictures and 3D fit this PC; animation is not set up yet (arrives in M7)."
4. **Apply.** "Use this" adds what is missing to the game (types, includes, recipes), creates the subject
   outlines with their links, and opens the first step. Nothing generates until a step runs. It is a normal,
   reviewable change in the game repo.
5. **No match.** The closest scenarios plus "Start from a type" (today's flow). A missing scenario is a
   contribution prompt, not a dead end.

A route is either a contributed scenario or clearly labeled "Built from parts, untested together"; DepthDriver
never *silently* composes an untested route. **Free assembly is never blocked** (question 28, decided as option
b with Vira's condition): the "untested together" label is community-standard information, not a gate. A user who
wants to assemble their own route from any parts gets it, with the label and nothing in the way: no confirmation
wall, no refusal. Contributed scenarios are the recommended, tested routes; building your own is always
available.

### 5.4 How agents use it

- `dd scenarios find "8 direction hero"` returns matches with their resolve report as JSON.
- `dd scenarios apply hero-8dir-outfits --name "Wren"` does step 4 and prints what changed.
- The same calls on the JSON API and, later, the MCP-style interface (Part 3.5): an agent plans from the catalog,
  asks the user to pick, applies, then works the Build list.
- Agents may propose a new scenario as a PR when parts they combined got Working marks.

### 5.5 Quality signals

Scenarios carry evidence: `fits` and quality come from benchmark runs or opt-in summaries of Working marks from
games that applied them. Benchmarks (Part 4) can have a suite per scenario.

**Anecdotal notes are allowed** (question 31, Vira's change). An author may add notes from their own experience
("works well for 8-direction heroes on my 12 GB card"), and the studio always shows them under an **Anecdotal**
label, apart from measured evidence and never counted in `fits` or in any score:

```yaml
notes:
- {anecdotal: true, by: "author name", text: "Looked good with the painted pack; pixel pack needed two tries."}
```

---

## Part 6. Art style packs, and where generic code assumes pixel art

### 6.1 Not pixel-art only

Pixel art is the baseline of the game DepthDriver grew out of, not of DepthDriver. A game's look comes from its
style lock; a **style pack** is a contributable preset the style lock builds on. A pack's default processing is a
**default chain** (Part 7): stages with ordered steps, which a game, a type or one subject may then change. (The
first draft had a `finish:` list and a "finish action"; Part 7 replaces both.)

A style lock can also name LoRA connections (`[style].loras`, `{name, strength}`): the name is the LoRA file
name as installed in ComfyUI's `models/loras`, never a path and never the file itself. A workflow that takes
`DD:lora` (and `DD:lora_strength`) uses the lock's first LoRA; the rest are dropped, and a setup that takes no
LoRA keeps its own saved default. The studio shows selectors near the model picker, and the picture screen's
adjust panel shows the lock's LoRAs. Config and wiring are verifiable in practice mode; real confirmation needs
ComfyUI plus the LoRA files on the person's own PC (the Verify screen lists the LoRA-taking workflows for that).

```yaml
# styles/pixel-art/style.yaml
schema: dd.style/1
id: pixel-art
version: 1.0.0
label: Pixel art
prompt: "Pixel art, readable at {canvas_px} pixels, flat colors, dark outline."
negative: "blur, gradient shading, antialiasing, photo"
refs: []                                    # shareable reference pictures only
chain:                                      # default signal chain (Part 7): stages with default steps
  finish:                                   # the Finish stage; pixelate is a step in it, not an action
    - {step: pixelate, to: canvas_px, method: nearest}
    - {step: palette-snap, palette: from_style_or_game}
sizes: {canvas_px: 128, source_px: 256}     # defaults a game may override
preview: crisp                              # crisp (pixelated upscale) or smooth
suggests: {still: [qwen-int8], edit: [qwen-int8-edit]}   # by kind; profiles still decide fit
```

A game sets `[style] pack = "pixel-art@1"`; its own `prompt`, `negative`, `refs` and `palette` extend or replace
the pack's (the same `mode` rule as `[style.types.*]`). Other packs: `painted`, `low-poly-3d` (empty Finish stage,
export a mesh), `ink`, `hd-sprite` (Finish stage: trim and frame only).

### 6.2 Where generic code assumes pixel art (audit, 2026-12-05)

Fixed in Part A (small config defaults):

- The starter style prompt was "Game sprite, readable at 128 pixels, flat colors". It is now neutral ("Game art,
  one clear subject, clean readable silhouette, consistent lighting, no text, no border"), with pixel-art and
  painted examples as comments.
- Starter `[export]` comments said "before the pixel finish"; now "before the finish pass", noting that 128/256
  suit pixel art and should be raised for painted or HD art.
- The character template's palette help said "Colours the pixel finish keeps"; now "Colours the finish pass
  keeps (for example a pixel-art palette)".
- Hardware profiles had a `gen_px = 256` limit. Picture size is an art-style choice, not a hardware one, so it was
  removed; sizes come from the game's `source_px`.

Not fixed (bigger than a config default; questions 32 to 34):

- **The `pixel` action** ("Turn into pixel art") is in 12 of the 13 starter types. The first draft proposed
  renaming it to a generic `finish` action. **Withdrawn after Vira's answer:** finishing is a *stage* of a
  subject's chain and pixelating is a *step* that can sit at several places in it. See Part 7 (7.3) for what
  `pixel` becomes and what happens to mark keys.
- **Studio previews use `image-rendering: pixelated`** (thumbnails, the big picture, compare; `studio.css`):
  right for pixel art, blocky for painted art. Should follow the pack's `preview` (question 33, recommendation
  taken: follow the pack, smooth when no pack; it changes how the reference game's studio looks unless its config
  says `preview = crisp`).
- **Export defaults** in code (`depthdriver/config/load.py`: `canvas_px` 128, `source_px` 256,
  `pixels_per_metre` 128) and the starter config are pixel-art sized. **PENDING (question 34):** they stay as they
  are. Vira will test sizes in the reference game once the studio is running and decide then; no neutral larger
  defaults (such as 512/1024) are locked in. The pack's `sizes` still lets a game override them.
- **Field presets** (`depthdriver/catalog/fields.yaml`) describe tiles as "128 pixels per metre by default".
- **Practice mode**'s fake `pixel` job says "Shrink to N and keep the palette"; follows whatever `pixel` becomes
  in Part 7.

---

## Part 7. The signal chain: stages, steps and bricks

This part replaces the first draft's "finish action" (questions 32 and 33 in the first draft). It is Vira's model,
from her answer on 2026-12-05, written out so she can check it. **Everything here is a proposal for her review;
the open questions are listed in 7.7.**

### 7.1 Vira's model, in her words and ours

> Each subject is basically a signal chain from input to output for an instrument. That signal chain has
> different steps and orders. Instrument, pre-amp, fx loop, power amp, post process. The pixel action is kind of
> like a compression pedal. You can put it in a bunch of places in the signal chain and get different results.

What that says about how DepthDriver works today: a type is a flat, ordered list of **steps**, and each step has
**actions** ("Make a picture", "Turn into pixel art"). The first draft kept that shape and only renamed `pixel`.
That misses two real things. First, *where* in the sequence a thing happens changes the result (pixelate before a
repaint, or after it, or both). Second, "finish" is not something you do, it is a *region* of the sequence where
several things happen.

| Guitar rig | Stage (working name, plain words) | What lives there |
|---|---|---|
| Instrument | **Idea** | The text and pictures going in: summary, lore tags, reference pictures, rough sketch |
| Pre-amp | **Shape** | First pictures, edits, the 3D model: the character of the result |
| FX loop | **Extras** | Side processing that is mixed back in: variants, pieces on layers, an outline pass on one part |
| Power amp | **Make** | The full-size final result: final pictures, clips, sheets at working size |
| Post | **Finish** | Downscale, pixelate, palette, trim, pack, the game's export size |

The stage list is fixed for every type (7.7, S1, decided): the five stages in the table.

### 7.2 The model

- **A chain is an ordered list of stages.** A stage is a named region with an ordered list of steps in it. A
  subject's type says which stages it has (most use all five; a sound or a tile may skip some).
- **A step is one thing that happens** and is a *step instance*: `{id, kind, params, on: true|false}`.
  - `kind` comes from a catalog. Generative kinds are **saved ComfyUI workflows** ("make a picture", "edit",
    "turn into 3D"), exactly as today (workflow-first rule). Non-generative kinds are **ops**: pixelate,
    downscale, palette-snap, trim, key out a colour, outline, edge filter. These are the same functions as the
    `dd img` image tools, so every image tool is a candidate step kind. Checks and human steps ("write a
    summary", "approve") are kinds too.
  - `params` belong to that instance. Two pixelate steps can use different sizes. Instances may be linked so a
    change to one applies to the others it is linked with (S8, decided).
  - `on: false` is a **bypass**, like switching a pedal off: it stays in the chain and does nothing.
- **The same kind can appear many times and at many positions.** Pixelate at the end of Finish (what `pixel`
  does today), pixelate early in Shape to give an edit step a blocky starting point, both in one chain.
- **Cables.** Each kind declares what it takes and gives (`picture` to `picture`, `mesh` to `picture`,
  `sheet_set`, `table`). Neighbouring steps are checked, so "Pixelate needs a picture, but the step before it
  makes a 3D model" is shown in plain words. Decided (S4): a block — a step that cannot take what the previous one makes is refused.
- **Style packs supply the default chain** (6.1): the stages and steps a pack starts a subject with. A pixel-art
  pack puts pixelate and palette-snap in Finish; a painted pack leaves Finish nearly empty.
- **Who may change it, in order:** pack default, then the game, then the type, then one subject. A change is
  stored as a small edit list (`insert`, `remove`, `move`, `bypass` on step instance ids) relative to what it
  inherits from, so upgrading a pack's defaults does not erase a subject's own edits. Decided (S5): each layer's
  edits live with its owner, and a subject's own chain edits are committed with its record.
- **Bricks are ready-made pieces of a chain.** A brick is a named, versioned group of steps plus the places they may sit (`stage: finish, after: model`). Including a brick
  *inserts* its steps into the chain; removing it removes them; bricks can be moved and recombined. This is Vira's
  "building blocks that can be combined and re-arranged to add and remove steps". So: **stages** are the fixed
  order skeleton, **steps** are the atoms, **bricks** are the removable bundles of steps. A type is a default list
  of bricks plus its own steps. The paper-doll (Part 1.8) becomes a brick that adds its steps to Extras and Make.
- **Style lock** still applies to every generating step in the chain; a step instance may add to it per step the
  way 1.5 describes, never replace it.

### 7.3 What happens to `pixel` and to the "finish action" proposal

- **There is no `finish` action.** Finish is a **stage**.
- **Pixelate is a step kind** (a non-generative op), configured by a style pack's default chain or by hand.
- **The old `pixel` action id** (in 12 of the 13 starter types and in the reference game's types) stays as a legacy
  alias meaning "the pixelate step at the end of the Finish stage", which is exactly where it effectively sits
  now. Nothing in a game breaks. Aliases are dropped at the switch-over milestone (M9) with a one-time
  `dd migrate`; how mark keys migrate is open (S3).
- **Pack `finish:` lists become `chain:` default chains** (6.1).
- **Practice mode**'s fake pixel job becomes the fake job for the pixelate step kind.
- **On screen, nothing is harder for a non-technical person.** The default view is today's list of steps, grouped
  under stage headings (the plain stage names above, no guitar words needed). A **"Change the steps"** area
  (advanced, off by default) lets someone add a step from a menu at a valid spot, drag to reorder, or switch a
  step off. A new person never sees a chain editor unless they open it.

### 7.4 Marks and approvals

Today a mark is per action (`type/step/action`) and per workflow id. With steps at several positions, a mark can
mean three different things. Decided (S3): both (C) — kind marks drive the Build list and the "Working" state,
instance marks are optional, shown only on that step, for position-specific results.

| Option | Meaning | Good | Costly |
|---|---|---|---|
| A. Per step **kind** (plus its key params) | "Pixelate works on this machine" | simple Build list, few rows | cannot say "fine at the end, broken before an edit" |
| B. Per step **instance** (stage, position, id) | "This pixelate, at this place, in this type" | accurate | marks multiply; moving a step makes it Untested |
| C. Both | A drives the Build list and the "Working" state; B is optional, shown only on that step, for position-specific results | keeps the list readable and still records position | two kinds of mark to explain |

Marks stay human-confirmed (benchmarks only suggest, question 23). **Approvals** today gate step to step; with many
small steps (a pixelate pass) approving each would be noise. Decided (S6): per step only when marked — a step needs
approval only when it is marked; unmarked steps flow through, so small steps stay quiet.

### 7.5 How it connects to the other parts

- **Benchmarks (Part 4):** a "setup" can include a chain variant, so a suite can test *where* pixelate goes, with
  accuracy scored by the checklist (4.3) and misses flagged (4.5a).
- **Scenario routing (Part 5):** a scenario lists bricks and may carry chain edits; "Built from parts" routes can
  rearrange freely (never blocked).
- **Style packs (Part 6):** default chains, plus sizes and preview mode.
- **Game data (Part 3):** the lore/description tag pool (3.3a) feeds the Idea stage's prompts.
- **Image tools:** the `dd img` commands are the same code as step kinds, so agents and the pipeline use one
  implementation.
- **Existing games:** a type today is a flat step list, so existing types load unchanged. The default stage for
  each existing step comes from the mapping DepthDriver ships: Start is Idea and Send to the game is Finish; a
  step's own `stage:` override wins; otherwise steps before the first maker are Idea, the first maker is Shape,
  makers after it are Make, a finish-only step after the last maker is Finish, and a step that makes nothing rides
  along with the previous step; a type with no makers is all Idea. A maker is a generating step, or a step that
  takes something and makes a picture, a model or a clip and is not a finish step. The reference game can override
  any of them in its own files later. This draft does not touch the reference game.

### 7.6 Two honest limits

- **One ComfyUI graph or many?** Vira describes bricks as adding and removing steps in "the final ComfyUI workflow
  for their subjects". Today each generative step is its own saved workflow and DepthDriver passes files between
  them. Splicing several steps' nodes into one big graph is possible but harder (node pack clashes, VRAM from two
  model families at once, harder to benchmark one step). Generative steps stay saved ComfyUI workflows either
  way. Decided (S2): hybrid — steps stay separate saved workflows run in sequence, and can also compile into one
  ComfyUI workflow per subject, so bricks and full workflows are each viewable and testable separately.
- **Guardrails versus freedom.** Her principle for routing is "never block free assembly". For the chain this means
  warnings, not walls — except cable mismatches, which block (S4, decided): a step that cannot take what the
  previous one makes is refused.

### 7.7 Questions for Vira (signal chain; S1–S10 decided)

| # | Question | Options and note |
|---|---|---|
| S1 | **The stage list.** Are the five stages (Idea, Shape, Extras, Make, Finish) fixed for every type, set per type, or supplied by the style pack? Are those the names and the right split? | **Decided: fixed for every type.** The five stages (Idea, Shape, Extras, Make, Finish) are the same for every type. |
| S2 | **One graph or many.** Do the bricks' generative steps compile into one ComfyUI workflow per subject, or stay separate saved workflows run in sequence with files passed between? | **Decided: hybrid.** Generative steps stay separate saved workflows run in sequence (the default, what exists today), and can also compile into one ComfyUI workflow per subject — so bricks and full workflows are each viewable and testable separately. |
| S3 | **Marks.** Per kind (A), per instance (B), or both (C)? And do the existing `type/step/pixel` marks migrate to "pixelate, end of Finish"? | **Decided: both (C).** Kind marks drive the Build list and the "Working" state; instance marks are optional, shown only on that step, for position-specific results. Existing `type/step/pixel` marks migrate to "pixelate, end of Finish" (where pixel effectively sits today) and count as kind marks too. |
| S4 | **Cable mismatches** (a step that cannot take what the previous one makes): warn, or block? | **Decided: block.** A step that cannot take what the previous one makes is refused — it cannot run. This is the exception to "never block free assembly": free assembly covers combinations that can run, not ones that cannot. |
| S5 | **Where each layer's edits are stored** (pack, game, type, one subject) and whether a subject's own chain edits are committed with its record. | **Decided: committed with the record.** Each layer's edits live with its owner (pack in the pack, game in the game repo, type in the type), and a subject's own chain edits are committed with its record, where they are reviewable in git. |
| S6 | **Approval**: per step, per stage, or per step only when marked? | **Decided: per step only when marked.** A step needs approval only when it is marked; unmarked steps flow through without an approval gate, so small steps stay quiet. |
| S7 | **The Extras (FX loop) stage**: is it a side chain whose result is mixed back (layers, pieces, variants), or just another ordered list? | **Decided: side chain, mixed back.** Extras is a side chain whose result is mixed back in (layers, pieces, variants); chains can branch. |
| S8 | **Same step in several places**: should two instances share one set of settings (change once, applies everywhere) or each have their own? | **Decided: each has its own, with the option to link/sync.** Each instance has its own settings by default; instances may be linked so a change to one applies to the others it is linked with. |
| S9 | **Preview at any point.** Should the studio let you look at the picture as it is after any step (like a tuner), including steps that were switched off? | **Decided: yes, optional.** The studio can show the picture as it is after any step, including steps that were switched off — switched on like a debug run, not always on; each step saves its output when preview is on. |
| S10 | **Name.** | **Decided: Bricks.** File and key names move to `bricks` in code later (roadmap item `bricks-rename`). |

---

## External inspirations (SpriteKiln, 2026-12-06)

SpriteKiln (https://github.com/brunocpf/spritekiln) is a free, local 2D game-art suite for ComfyUI — a 41-node
pack, 30 workflows, pixel and HD sprites, rotations, animations, spritesheets, tilesets, rig parts and normal
maps. Audited 2026-12-06 for what DepthDriver can learn from it. Its approach notes live on the spec items they
touch (tile-seam-pass, reference-tools, starter-model, multi-angle-gen, style-packs, scenario-routing,
normal-maps, the video workflow) and in §1.8 for the paper-doll; this section holds the standing rule and the
design notes that belong to no one item.

**License: ideas only, never copy.** SpriteKiln is GPLv3 (its LICENSE file and README §9; GitHub's detector
misses it). DepthDriver is Apache-2.0. Ideas, approaches and model choices may be taken; its code, workflow JSON
and node implementations may not be copied into DepthDriver — that would bring GPLv3 copyleft and would be a
relicensing decision for Vira. Reimplement from scratch. The models and LoRAs it uses are almost all Apache-2.0,
so naming them as candidates carries no problem.

**Timings are relative only.** Every SpriteKiln timing is Apple M5 Pro / MPS / 48 GB unified memory; NVIDIA is
untested. Use them as relative costs between workflows (a tile is seconds, an 8-direction animated sheet is
~40 minutes), never as DepthDriver 8/12/16/24 GB profile numbers.

**Workflows generated from code.** SpriteKiln generates both the GUI and API JSON for all 30 workflows from
Python, reading the live ComfyUI `/object_info`, so widget orders always match the ComfyUI version — the
drift-proof alternative to hand-maintained saved workflows. Borrowable idea, not a wholesale replacement:
generate the API-format variants from the same definitions first, where drift hurts most (a generated UI-format
JSON still satisfies the workflow-first rule), plus a builder test — "every `DD:` input in the catalog reaches a
node" — as a `dd check`-style guard.

**Studio forms from the catalog.** SpriteKiln's web UI builds every form from the API graph + `/object_info` —
nothing hand-written per workflow. DepthDriver's studio adjust panel is hand-built per action; deriving its form
fields from the workflow's `DD:` inputs, which the catalog already records, would remove a whole class of hand
maintenance. Their localStorage presets, looks and history do not fit — the studio is server-backed.

---

## Design questions for Vira

Numbering below is the original 1 to 40 (Vira's markdown editor restarted the numbers at each section; they map
to these in order). Each question lists its options and recommendation, then a **Status** line.

### Decisions (2026-12-05)

Vira answered by annotating the list. Any question she did not annotate takes the recommendation (marked
"Decided: rec"). Summary:

- **Data authority (13):** DepthDriver data is authoritative; per-domain migration. Stats and drop tables must be
  tunable with a few CLI calls.
- **Agent interface (17):** a thin MCP server starts early over the same JSON API as `dd data` and `dd img`.
- **Lore (18):** a `lore` subject type; users can also upload markdown files in the studio and organize them with
  associations. **Subjects (26):** lore and descriptions are also a tag pool prompts can reference.
- **Drops (19):** per-enemy chances; the migration seeds identical per-enemy entries from today's single table.
- **Benchmarks (20):** human ratings decide; plus a "the checker missed this" flag that feeds checklist
  improvement.
- **Routing (28, 31):** community-standard "untested together" labels, but free assembly is never blocked;
  anecdotal notes allowed and labeled.
- **Name (1):** the reusable pieces are called **Bricks**.
- **Pixel and finish (32): redesigned** as the signal-chain model (Part 7): stages, steps that can sit at many
  positions, style packs supplying default chains, bricks as removable pieces. Replaces the `finish` action.
- **Signal chain (S1–S10):** stages fixed for every type; hybrid — sequence, compilable to one workflow; marks
  both; cable mismatches block; subject edits committed with its record; approval per step only when marked;
  Extras a side chain, mixed back; each instance its own settings with link/sync; preview after any step
  (optional, like a debug run).
- **Retiring the old pipeline (7):** done — the old Comfy character tool was deleted 2026-12-05 and new art goes
  through DepthDriver; the remaining old tools in the reference game are a separate cleanup there, for later.
- **Tag picking (42):** suggested by a local model by default, for a person to accept; hand-written tags stay as
  an alternate route/option.
- **SpriteKiln (2026-12-06):** ideas, approaches and model choices may be taken from SpriteKiln; its code,
  workflow JSON and node implementations may not be copied into DepthDriver — SpriteKiln is GPLv3, DepthDriver
  is Apache-2.0. See "External inspirations (SpriteKiln, 2026-12-06)" above.
- **Security contact (40):** viraxvespa@gmail.com. Private vulnerability reporting was chosen too; it was **not
  yet switched on** when this was written (the API call needs more permission than the available token has, so
  the repository owner turns it on in Settings, Code security). `SECURITY.md` offers the email now.
- **Everything else (2 to 6, 8 to 12, 14 to 16, 21 to 25, 27, 29, 30, 33, 35 to 39):** recommendation taken.

**Still open (PENDING), for Vira:**

1. **Default sizes (Q34):** unchanged (128/256) until she tests in the reference game.

### The questions

**Bricks**

1. **What to call them.** (a) The old working name in docs and code, "blocks" on screen. (b) "Routers" everywhere.
   (c) "Blocks" everywhere. **Rec: (a)**: "router" means something else to most developers; the studio already
   speaks plain words. *(Vira's answer: **Bricks**.)*
    - *Status:* **Decided (Vira): "Bricks".** Building blocks that are combined and rearranged to add and remove steps in a subject's final ComfyUI workflow. Prose uses "brick"; code keys were renamed to `bricks` in the bricks-rename change.
2. **Step ids inside a brick.** (a) Prefixed with the `as` name (`doll.offsets`). (b) Unprefixed, collisions are
   a `dd check` error. **Rec: (a)**: two bricks of one kind on a type stay possible and marks never collide.
    - *Status:* **Decided: rec (a)** (no objection).
3. **How much a type may override.** (a) Relabel, help, add fields, tighten required only. (b) Anything, merged.
   (c) Nothing; fork to change. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
4. **Version pinning.** (a) Major pin (`paperdoll@1`), newest minor used. (b) Exact pin. (c) No versions.
   **Rec: (a)**, with the per-subject `bricks` record so upgrades flag subjects.
    - *Status:* **Decided: rec (a).**
5. **Where community bricks live.** (a) In-repo `bricks/` plus game-repo `depthdriver/bricks/` now,
   packages later. (b) Packages from day one. (c) In-repo only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
6. **Paper-doll scope.** (a) One `paperdoll` brick with optional `traits` and `defaults` steps. (b) Split into
   `paperdoll` (pieces, restack, offsets) and `customization` (traits, presets). **Rec: (b)**: the reference game's character
   uses both, an equipment-only game would use only the first.
    - *Status:* **Decided: rec (b)**, split into two bricks (no objection).
7. **When to migrate the reference game's character type to bricks.** (a) With the milestone that wires the brick's actions
   (M7 for overlay and restack). (b) Now, as YAML only. **Rec: (a)**: no behavior to test before then.
    - *Status:* **Done (Vira, 2026-12-06).** The port is done: the old Comfy character tool and its page were deleted from the reference game 2026-12-05, new art goes through DepthDriver, and no ComfyUI call remains in the game code. The old tools still in use for shipped art are a separate cleanup in the reference game, to do after DepthDriver is fully up and running.

**Nodes and ops**

8. **Installing ComfyUI node packs.** (a) `dd nodes install` clones pinned revs after a confirmation.
   (b) Report only; users install through ComfyUI Manager. (c) Both, report by default. **Rec: (c)**.
    - *Status:* **Decided: rec (c).**
9. **DepthDriver's own ComfyUI nodes.** (a) None unless a workflow truly needs glue. (b) Ship a small pack
   (`DD:save` sidecar writer). **Rec: (a)** for now.
    - *Status:* **Decided: rec (a).**
10. **Third-party ops.** (a) Entry points, off by default, enabled per op in the host file. (b) Folder drop-in in
    the game repo only. (c) Both. **Rec: (c)**: game-repo ops are trusted with the game; outside packages need a
    machine-level yes.
    - *Status:* **Decided: rec (c).**
11. **Op sandboxing.** (a) In-process with a narrow context, documented as trusted code. (b) Subprocess with
    scratch-only access from the start. **Rec: (a)** now, (b) as an opt-in later.
    - *Status:* **Decided: rec (a)**, (b) later as opt-in.
12. **Marks for ops.** (a) Ops are marked through the actions that use them (no new scope). (b) A new `ops`
    scope in `status.json`. **Rec: (a)**: keeps the Build list readable for non-technical users.
    - *Status:* **Decided: rec (a)**; but see 7.4 for marks on steps at several positions (S3).

**Game data store**

13. **The key question: authoritative or mirror.** (a) DD data is authoritative; the game's data files and `.po`
    source entries are generated and CI-checked for staleness. (b) The game's files stay authoritative; DD
    imports and syncs. (c) Authoritative per domain: start with lore, dialog and names (A), leave stats and drop
    tables in the game (B) until each is migrated. **Rec: (c)**, moving each domain to (a) when it is migrated,
    so the reference game never has two writable sources for the same field.
    - *Status:* **Decided (Vira): DepthDriver data is authoritative.** Per-domain migration (rec c) approved as the implementation path. Anything an agent may need to tune (stats, drop tables) must take only a few CLI calls (3.5, 3.7).
14. **Typed links.** (a) A per-game `relations.yaml` with inverses, links stored once on the `from` side.
    (b) Keep symmetric `{rel, id}` mirrored on both records. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
15. **Record file format.** (a) One YAML file per subject (facets and step state). (b) Keep JSON for step state,
    add YAML sidecars for facets. (c) Keep JSON for everything. **Rec: (a)**, with a one-time `dd migrate`.
    It diffs and merges best for long text.
    - *Status:* **Decided: rec (a).** A database as the store was considered 2026-12-06 and not chosen; see 3.4 for the derived-index-later note.
16. **Localization.** (a) Source text in the record, translations in `.po` files DD reads and writes, the game's
    existing keys kept. (b) All languages in the record. (c) Leave localization to the game. **Rec: (a)**: it
    matches the reference game's `en.po` and the "never rename a shipped key" rule.
    - *Status:* **Decided: rec (a).**
17. **Agent interface.** (a) `dd data` CLI plus JSON API now, an MCP server later. (b) MCP from the start.
    **Rec: (a)**.
    - *Status:* **Decided.** Vira asked for an MCP server, whichever way is more efficient long term; the choice made on her behalf is to start a **thin MCP server early over the same JSON API as `dd data` and `dd img`**, so agents use it in Build sessions and its mistakes inform the design (3.5). Roadmap item `mcp-server`.
18. **Where lore that is not about one thing lives** (world history, factions). (a) A `lore` subject type in the
    game. (b) Free markdown pages in `depthdriver/lore/`. **Rec: (a)**: it gets links, the studio and export for
    free.
    - *Status:* **Decided: (a)** a `lore` subject type, plus **studio upload of markdown files** that users organize with associations as they please (3.3a). Roadmap item `studio-lore-upload`.
19. **Per-enemy drops for the reference game.** Today drop chances are global (`vars_combat.gd`). Moving them to `drops` links
    per enemy changes game design. (a) Keep global, links only say what can drop. (b) Per-enemy chances.
    **Rec: ask in reference game's design flow**; DepthDriver supports both.
    - *Status:* **Decided: (b) per-enemy chances.** All of the reference game's enemies currently pull once from the single loot table, so the migration seeds identical per-enemy entries (3.7).

**Benchmarks**

20. **Accuracy scoring.** (a) Qwen3-VL checklist only. (b) Human ratings only. (c) Both, reported side by side,
    with human ratings deciding Working / Broken suggestions. **Rec: (c)**.
    - *Status:* **Decided: rec (c)**, plus a way to flag when the checklist misses problems that make a person fail a result (checker-miss feedback, 4.5a). Roadmap item `checker-miss-flags`.
21. **Where results live.** (a) Pictures local, summaries committed. (b) Everything committed (LFS). (c) Nothing
    committed. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
22. **Who runs suites.** (a) Generic suites in DepthDriver plus game suites in the game repo. (b) Game suites
    only. **Rec: (a)**: generic suites make community results comparable across cards.
    - *Status:* **Decided: rec (a).**
23. **Do benchmark results set marks automatically?** (a) Never; the studio suggests and a person confirms.
    (b) Above a threshold, automatically. **Rec: (a)**.
    - *Status:* **Decided: rec (a)**: a person always confirms.
24. **Iterations to approval** needs studio usage logging per setup (runs before an approval). (a) Log it in the
    game's committed `status.json` counters. (b) Local only. **Rec: (b)** first; it is noisy and personal.
    - *Status:* **Decided: rec (b)**, local only first.
25. **Milestone.** (a) Benchmarks after M4 (they need the Qwen3-VL review workflow). (b) A minimal timing-and-VRAM
    benchmark at M3, scoring at M4. **Rec: (b)**.
    - *Status:* **Decided: rec (b)**.

**Subjects as outlines (game data)**

26. **Where features live on a subject.** (a) Facets (lore, dialog, tags, stats) are sections next to art steps,
    ungated by default. (b) Everything is a gated step. **Rec: (a)**: writers should not wait on art.
    - *Status:* **Decided: rec (a)**, plus: lore and descriptions also act as a **pool of tags** that prompts can reference (3.3a).
27. **Required associations.** (a) A type may declare required links ("an equipment piece needs `worn_by`"),
    checked by `dd check` and gated like fields. (b) Links are always optional. **Rec: (a)**, opt-in per type.
    - *Status:* **Decided: rec (a)**, opt-in per type.

**Scenario routing**

28. **What a route is built from.** (a) Only contributed scenarios; otherwise "Start from a type". (b) Scenarios
    first, plus routes assembled from parts, labeled "untested together". (c) Free assembly. **Rec: (b)**.
    - *Status:* **Decided: (b)** for community standards, **but free assembly is never blocked** if the user wants it (5.3).
29. **Matching a request.** (a) Keywords and synonyms on `label` and `asks`. (b) A local model ranks. (c) (a) by
    default, (b) optional when a model is available. **Rec: (c)**; never a cloud call.
    - *Status:* **Decided: rec (c)**, never a cloud call.
30. **What "Use this" may change.** (a) Adds types, includes and recipes to the game repo and creates the subject
    outlines, as a reviewable change with a preview of every file. (b) Creates subjects only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
31. **Scenario evidence.** (a) `fits` and quality only from benchmarks and opt-in mark summaries. (b) Authors may
    state them. **Rec: (a)**.
    - *Status:* **Decided: (a)** for measured evidence, **plus anecdotal notes** that authors may add, always labeled anecdotal (5.5).

**Art style packs**

32. **The `pixel` action.** (a) Rename to a generic `finish` action driven by the style pack, keep `pixel` as an
    alias until M9, migrate mark keys. (b) Keep `pixel` and add `finish`. (c) Keep `pixel` only. **Rec: (a)**.
    - *Status:* **REDESIGNED (Vira).** Not a `finish` action: Finish is a **stage** of a subject's signal chain, and pixelate is a **step** that can be placed at many points, like a compression pedal. See Part 7, which also lists the new open questions (S1 to S9). Roadmap item `signal-chain`.
33. **Preview rendering.** (a) Follow the pack's `preview` (crisp or smooth), smooth when no pack. (b) Crisp
    everywhere. **Rec: (a)**. Small change, held back because it changes how the reference game's studio looks
    unless its config says `preview = crisp`.
    - *Status:* **Decided: rec (a)** (no objection). Takes effect with the style-pack work.
34. **Default sizes without a pack.** (a) Keep 128/256. (b) Neutral larger defaults (for example 512/1024); the
    pixel-art pack sets 128/256. **Rec: (b)** together with 32; the reference game sets its sizes explicitly.
    - *Status:* **PENDING (Vira's testing).** Do not lock defaults. Keep the current 128/256 and revisit after she tests in the reference game once the studio is running.
35. **Where style packs live.** (a) The same three tiers as bricks (DepthDriver `styles/`, game repo, packages
    later). (b) Game repo only. **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
36. **References in packs.** (a) Only pictures the contributor made or CC0, under a size cap. (b) Text only.
    **Rec: (a)**.
    - *Status:* **Decided: rec (a).**

**From Part A (hardware profiles, already built; decisions to confirm)**

37. **Starter template `[models]`.** `dd init` writes all-16 GB picks into a new game's `[models]`, so a game made
    on an 8 GB machine overrides its own profile. (a) Keep (games are reproducible across machines). (b) Write
    `[models]` commented out so the profile decides. **Rec: (b)** for new games only; the reference game keeps its picks.
    - *Status:* **Decided: rec (b)** for new games only (no objection). Not built yet.
38. **Game `[gpu] profile`.** The game config has a `[gpu] profile` hint (the reference game: `16gb`). Built: the host file
    picks; `dd doctor` notes when the game's hint differs. (a) Keep as a note. (b) Remove the game key.
    **Rec: (a)**.
    - *Status:* **Decided: rec (a).**
39. **A game pick that is too big for this machine.** Built: the game pick wins and is labeled "Too big for this
    PC". (a) Keep. (b) Fall back to the profile pick with a notice. **Rec: (a)** until the M3 model picker can
    offer the swap.
    - *Status:* **Decided: rec (a).**
40. **Code of conduct contact.** CODE_OF_CONDUCT.md and SECURITY.md say to open a "contact request" issue with no
    details. (a) Keep. (b) Add a contact email. (c) Turn on GitHub private vulnerability reporting (off now) for
    security reports. **Rec: (b) and (c)**.
    - *Status:* **Decided (Vira): (b) and (c).** The contact email is viraxvespa@gmail.com. Private vulnerability reporting: see the status note under Decisions.

**New questions from this revision**

41. **The signal-chain questions S1 to S9** (stage list, one graph or many, marks, cable mismatches, where edits
    are stored, approval, the Extras stage, shared settings, preview at any step). They are listed in
    7.7. **PENDING.**
42. **How are tags picked from lore and descriptions?** (a) Written by hand as a tag list on each record. (b) A
    local model suggests phrases for a person to accept. (c) Both. No recommendation yet; it affects how much work
    writing lore is. **PENDING.**
