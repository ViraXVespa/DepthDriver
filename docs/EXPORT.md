# Export: the contract a consuming project reads

A consuming project reads DepthDriver's **export folder** as its single source of truth
for content: which subjects exist, what their sections hold, and the record
data (facets, links and pair records) the reader needs at runtime. This document is the
contract for that folder — what is written, what the writing means, what a
reader may rely on, and what it must not. The machine-checkable half lives
in `schemas/` (`export.schema.json`, `export-index.schema.json`,
`data-export.schema.json`); the export writers validate every document
against those schemas as they write it, so a shape that drifts from this
contract fails in DepthDriver, where it is produced, instead of in the consuming project.

Everything here is about the tree *inside* the export folder. Where the
folder sits is the project's own setting (`[paths] export` in
`depthdriver.toml`, default `depthdriver/export`).

## The tree

```
<export>/
  index.json          every subject whose subject export has run
  data.json           every subject in the store: facets, dialog lines, links and pair records,
                      plus the decision-name index
  <type>/<id>.json    one subject document per exported subject
```

- Nothing else is written to the export folder. (Engine resources made by
  other actions — a Godot TileSet `.tres` and its sheet, for example — are
  written beside the subject's art, not here, and are not part of this
  contract.)
- Every file is UTF-8 JSON, written atomically (a temporary file renamed
  over the old one), so a reader never sees a half-written *document*. The
  tree as a whole is **not** written in one transaction — see
  "How the documents relate".
- Formatting is not contractual: indentation, key order and the trailing
  newline are the writer's business. Parse the JSON; never match bytes —
  with one exception, `data.json` below.

Producers: a subject document and the index are written by a send
(`Store.send`) — driven by the studio's "Send to the game" step, by
`dd data export-send`, or by the MCP `export_send` tool; the send
writes every delivery target the project's `[export] targets` list
names. `data.json` is written by `dd data export` (the MCP
`export_data` tool is the same call).

## The index (`index.json`, schema `dd.export.index/1`)

```json
{"schema": "dd.export.index/1",
 "subjects": [{"id": "gold", "type": "coin", "name": "Gold",
               "exported_at": "2026-12-07T16:23:10+00:00"}]}
```

- `subjects` is sorted by `id`, one row per subject whose subject export
  has run. Re-exporting a subject replaces its row; nothing else removes
  rows.
- A row promises the file `<type>/<id>.json` exists and holds a subject
  document with the same `id` and `type` (the document is written first,
  the index second, in the same export call).
- `exported_at` is when that subject was last exported: ISO 8601, UTC,
  whole seconds. It is the producer's clock — fit for display and for
  comparing rows inside one tree, not a freshness proof (see below).
- A subject with no row has no subject document. It may still appear in
  `data.json`.

## The subject document (`<type>/<id>.json`, schema `dd.export/1`)

| key | what it is |
|---|---|
| `schema` | `dd.export/1` |
| `id`, `type`, `name` | the subject's identity; `id` and `type` match the file's path |
| `canvas` | the project's export canvas size in pixels (`canvas_px`), as it stood at export time |
| `draw_scale` | from the subject's record; 1 unless the record says otherwise. An integer fixes the subject's staged size; the word `"exempt"` instead declares the scale exemption — the subject's form is fixed but its scale is exempt by ruling, staged at whatever size reads right per scene, and a reader must not treat it as scale-fixed |
| `areas` | the section names this document carries |
| `sections` | the sections themselves, below |
| `frames`, `sheets`, `paperdoll`, `rules`, `dialog`, `audio`, `stats` | the lifted keys, below — always present, empty when nothing qualifies |
| `fps`, `loop`, `blend` | **optional** — the timing the subject's frames play by, present only when a carried section states them; see the lifted keys, below |
| `art` | **optional** — the subject's approved files and their steps; see the lifted keys, below |
| `views` | **optional** — present only when the subject declares a linked view set (a building's exterior/interior pictures and its doors); see the lifted keys, below |
| `panels` | **optional** — present only when the subject declares a panel set (a story scene's panels, with each panel's picture and any character slot's placement and layers); see the lifted keys, below |
| `exported_at` | when this document was written (same stamp as its index row) |
| `bypassed` | **optional** — present only when the export ran past "needs a redo" flags at the exporter's explicit request; a list of the plain-words reasons that were bypassed |

Subject ids and type names are lowercase slugs (`a-z`, `0-9`, `-`, `_`),
safe to use as file and folder names — that is a rule of the record layer,
not something to re-check.

### Sections

`sections` holds exactly the sections named in `areas` — no more, no
fewer. An export may carry a subset of a subject's sections (the exporter
chooses); a reader must read `areas` instead of assuming every section is
present.

Each value is the subject record's section object, carried **verbatim**.
Sections the tools write are objects whose `data` key holds the section's
authored data as an object; read `section.data`, and treat a section
without one as empty. Which sections a subject has is decided by its
**type** (a type's steps are its sections), and what lives inside a
section's `data` is that type's own fields — both are defined by the
project's own type files, so this contract does not enumerate them. Anything
inside `sections` that this document doesn't name is the type's business;
it is carried faithfully and may grow new keys without a version bump.

### The lifted keys

So a reader doesn't need to know each type's layout, export also copies
well-known data to the top level. The copying is picky in one direction
only: a value of the wrong shape is left out of the lifted key (it stays
in `sections`, untouched).

- **`stats`** — the `stats` section's scalar entries (strings, numbers,
  booleans). Non-scalar entries are not lifted.
- **`dialog`** — the `dialog` section's `lines` list: strings and/or
  objects, as authored.
- **`audio`** — every carried section's `sounds` list, concatenated. Each
  entry is the authored sound object, with a `section` key naming the
  section it came from (an entry that already carries `section` keeps
  its own). Each entry also states its sound class (issue #2702): the
  `class` the author named, or the class table's default class when the
  entry names none, so no delivered cue stands classless — and, for a
  class DepthDriver ships, a `class_fields` object stating the class's
  fields (its length range, its loudness target, its variation
  standing). A class DepthDriver does not ship rides as the author
  stated it, with no `class_fields`. Beyond those keys, what a sound
  object holds is the author's — this contract guarantees the array,
  the `section` key, and the class statement, nothing more.
- **`rules`** — every carried section's `rules` list, concatenated,
  verbatim.
- **`paperdoll`** — the `equipment` section's `paperdoll` list plus the
  `offsets` section's `offsets` list, verbatim.
- **`frames` / `sheets`** — the `animation` section's `frames` (an
  object) and `sheets` (a list of strings and/or objects); if the
  animation section provides neither, the first carried section that
  provides each is used.
  When no section states them, they come from the sheets the `sheet`
  action packed: `frames` maps each clip to `{count, columns, w, h,
  origin}` and `sheets` lists `{clip, picture}`, where `picture` is the
  sheet's file name in the subject's art folder.
- **`art`** — optional. One row per approved file on a carried step,
  oldest first: `{file, step, kind}` with `view`, `clip`, `cue` and `cmd`
  when known. `file` is the name inside the subject's art folder
  (`subjects/<type>/<id>/`); `kind` is `picture`, `clip`, `sheet`, `mesh`,
  `sound` or `video`.
- **`fps` / `loop` / `blend`** — the timing the subject's frames play
  by: the frame rate, whether the clip loops, and how its frames
  blend with what is behind them (`normal`, or `add` — additive
  blending, where the effect's colours are added to whatever is
  behind it). They are stated by the type that states the frames —
  the VFX type states all three as fields of its art step — and lift
  the same way as `frames`/`sheets`, each key on its own: the
  `animation` section first, then the first carried section that
  states it in the right shape (a number, a boolean, a word). Each
  key is present only when a carried section states it; the whole
  set is absent when none does. The sections' own statements stand
  untouched — the lift copies the keys up, it does not move them.
- **`views`** — the linked view set the first carried section declares
  in its `views` table (a building's exterior and interior pictures),
  with the same section's `entries` table (its doors). An object with
  two lists: `views` — one row per declared view, `{id, role, picture}`
  where `role` is the declared role (`exterior`, `interior`) when one
  was given, and `picture` is the file name of the view's newest
  approved picture inside the subject's own art folder
  (`subjects/<type>/<id>/`), present only when such a picture exists —
  a view without one is declared but not yet made; and `entries` — one
  row per door, `{name, at, view}`, where `view` is the id of the view
  the door leads to and `at` is where the door stands, in the author's
  words, when given. A reader routes a door by matching its `view`
  against the `views` rows' ids. The whole key is absent when no
  carried section declares a view set.
- **`panels`** — the panel set the first carried section declares in
  its `panels` table (a story scene's panels). A list with one row per
  declared panel, `{id, picture}`: `picture` is the file name of the
  panel's newest approved picture inside the subject's own art folder
  (`subjects/<type>/<id>/`), present only when such a picture exists —
  a panel without one is declared but not yet made. A panel the record
  frames as a character slot carries a `slot` object instead of a
  picture: `{name, x, y, scale, behind, front, mask}`. `name` is the
  slot's name (the panel row's own, or `player` when the row leaves it
  blank); `x`, `y` and `scale` are the placement the game draws the
  player's character render at, in the panel frame's own pixels, each
  present when the row fills it in; and `behind`, `front` and `mask`
  are the file names of the slot's approved full-canvas layers, each
  present when that layer is approved. The game plays a slot panel by
  stacking the behind layer, the character render at the placement,
  and the front layer, clipped by the mask. The whole key is absent
  when no carried section declares a panel set.

## The data document (`data.json`, schema `dd.data-export/1`)

```json
{"schema": "dd.data-export/1",
 "generated": "Generated by dd data export — do not edit.",
 "subjects": [{"id": "gold", "type": "coin", "name": "Gold",
               "facets": {"lore": {"description": "…"}},
               "links": [{"rel": "drops", "id": "silver"}],
               "pair_records": [{"with": "coin/silver", "claim": "co-present",
                                 "scope": "the market scene",
                                 "source": "corpus audit"}]}],
 "decisions": {"npc/mara": {"join": ["yes", "no", "later"]}},
 "flags": [{"id": "main-quest", "stages": ["started", "guild-joined"]}],
 "conditions": [{"id": "cellar-door-opens",
                 "all": [{"flag": "main-quest", "stage": "guild-joined"}]}],
 "relations": [{"id": "drops", "from": ["slime"], "to": ["coin"],
                "inverse": "dropped_by", "props": {"chance": "number"}}]}
```

- `subjects` holds **every subject in the store** — exported or not —
  sorted by `id`, each with `id`, `type`, `name`, `facets`, `links` and
  `pair_records`, all carried from the subject's record verbatim, plus
  the lifted `dialog` lines below.
- `facets` is keyed by facet id. Which facets a subject has is its type's
  declaration; a facet's value is an object, or a list of words for a
  list facet. Every declared facet is present, empty (`{}` or `[]`) when
  nothing has been written into it.
- `dialog` is the subject's dialog lines, lifted from its Dialog step
  (the `dialog` section's `lines` list, strings and/or objects as
  authored) — the same lines, in the same shape, as the per-subject
  export's `dialog`, so both documents carry the same lines for the
  same subject. It is present when the subject's dialog section holds
  a lines list. The step is the lines' one home: a record still
  holding dialog in a `dialog` facet its type does not declare (a
  retired home) does not have that copy carried here — `dd check`
  names the record so the lines can be moved, never silently dropped.
- `links` is a list of `{rel, id}` objects, plus any extra keys the
  relation between the two subjects declares (a drop chance, say). A link
  is stored on the record that made it; the record at the other end holds
  no copy. (A store written by a very old DepthDriver may still hold a
  copy on the other record; `dd migrate` removes those copies.)
- `pair_records` is a list of the subject's checked-pair records, beside
  `links` and never inside it. Each record is carried verbatim in its
  stored shape — `{with, claim}` plus any of `about_rel`, `scope`,
  `note` and `source` it holds — and stands on the record that holds the
  check; the subject at the other end holds no copy. A pair record is
  not a link and asserts no relation: it records that the pair was
  checked and what the check found (`absent`, `unattested`, `distinct`
  or `co-present`). A reader counting a store's relation claims from
  this document must read `pair_records` as its own list, not fold it
  into `links`.
- `decisions` is the decision-name index: every subject that authors
  decisions, named as a `picked` leaf names it (`type/id`), with each
  decision's option ids in authored order. It carries names only —
  enough for a condition checker to confirm a `picked` target exists
  without opening subject files. The decision and option tables
  themselves (option text, beats, lines, scene scripts) are section
  data and ride only the per-subject documents. The key is always
  present, as an empty object when no subject authors decisions.
  Because the index is part of this document, adding, removing or
  renaming a decision or an option makes `data.json` stale until
  re-export, and `dd check` says so; editing a table's text alone
  changes nothing here — that text lives in the subject document,
  which the subject export refreshes.
- `flags`, `conditions` and `relations` are the project's authored story-state
  definitions, carried as declared (in `depthdriver/progression.yaml` and
  `depthdriver/relations.yaml`): the progression flags (plain marks, and
  stage flags with their stages in order), the named compound conditions
  (check trees the game evaluates — see
  `docs/design/interaction-history.md`), and the relation catalog,
  including each relation's recordable `interactions`. They are
  definitions only: which flags a playthrough has set and which
  interactions its log holds are the game's save state, never in this
  document. All three keys are always present, as empty lists when the
  project declares none.
- `generated` is a note for humans. Its wording is **not** contractual —
  never parse it, never match on it.
- The document carries no timestamps, deliberately: an unchanged store
  regenerates the identical document, byte for byte. That is how
  `dd check` tells a stale `data.json` from a current one — by rebuilding
  it and comparing.

## How the documents relate

The two producers run at different moments, and neither refreshes the
other's files:

- Exporting a subject updates its document and the index. It does **not**
  touch `data.json` — a subject created or edited since the last
  `dd data export` is missing from it, or stale in it.
- `dd data export` rewrites `data.json` from the store. It does not
  export any subject's document.

So the index and `data.json` legitimately name different subject sets in
between those moments. They agree in a **complete export**, which is
defined as both of these holding:

1. `data.json` is current — regenerated after the last record change.
   Only the producer can know this; `dd check` verifies it (by the
   byte-comparison above) and reports staleness in plain words.
2. Every subject in `data.json` also appears in the index — every
   subject's document was exported. A reader *can* check this one, and
   it is exactly the check that catches a tree copied or committed
   mid-work.

The producer-side routine that lands a complete export is: export each
subject whose content changed (or all of them), run `dd data export`,
run `dd check`, then copy or commit the tree. A subject document's own
currency — whether it was re-exported after its record last changed —
likewise rests with that routine; nothing in the tree proves it, and a
reader must not pretend `exported_at` does.

## Version rules

Each document names its own schema — `dd.export/1`,
`dd.export.index/1`, `dd.data-export/1` — and the three version
independently. The number is the version of that document's contract.

**Compatible changes stay within the version.** DepthDriver may ship
these without a bump, so readers must tolerate them:

- a new optional key, at any level of any document;
- a new lifted key on the subject document;
- new kinds of content inside the carried-verbatim areas (a section's
  `data`, `facets`, a link's extra keys) — those areas are opaque to
  this contract by design;
- a **new content type** — see below.

The reader-side rule that makes this work: **ignore keys you don't
know**, everywhere.

**Breaking changes bump the number**: removing or renaming a guaranteed
key, changing a guaranteed key's type or meaning, changing a file's name
or place in the tree, dropping a sorting promise, or turning a key this
contract calls optional into one a reader must handle. A bump ships as a
new schema string (`dd.export/2`); a published version's meaning never
changes underneath its readers.

### New content types

Types are the project's own vocabulary, not this contract's — the contract
fixes the *documents*, and a new type arrives entirely inside them: new
`type` values, with that type's own sections and facets, in documents of
exactly the shapes above. So a new content type is a **compatible**
addition and needs no version bump. (A cinematic story-scene type —
panels of purpose-made art plus dialogue — is the known example on its
way; when it lands, its subjects ride the same three documents, its
dialogue through the existing `dialog` lift. Support for *authoring* it
is a separate piece of work; the contract is ready for it either way.)

A reader meeting a subject whose `type` it doesn't know follows one
rule: **validate it like everything else, skip consuming it, and report
it.** Concretely:

- Structural validation (schema strings, id/type/path agreement, unique
  ids, the completeness check) covers unknown-type subjects exactly
  like known ones — an unknown type is never a reason to refuse the
  export, and never an excuse to skip validation.
- Consumption skips those subjects, and the reader's report names them
  in plain words (which subjects, which type), so the skip is a visible
  fact about the build, not a silent hole in the content.
- If a future type ever needs more than the carried-verbatim areas and
  the existing lifted keys — a new guaranteed key, say — that arrives
  by the compatible-addition rules above, or it is a breaking change
  and bumps the version like anything else.

## What a reader does

Validate the whole export before consuming any of it, and fail loud in
plain words — a refused export is a producer-side problem to fix at the
source, never something to paper over with placeholder content:

1. `index.json` and `data.json` exist and parse as JSON objects.
2. Each document's `schema` string equals a version you support —
   exactly, per document. On a mismatch, refuse the whole export,
   naming the file, what was found, and what was expected. (An export
   whose documents disagree about their versions is not partially
   readable; it is an export from a different contract.)
3. Every index row's subject document exists at `<type>/<id>.json`,
   parses, and its `id`/`type` agree with the row.
4. Ids are unique within the index and within `data.json`.
5. If you require a complete export, the subject sets of the index and
   `data.json` are equal (see "How the documents relate" for what that
   does and doesn't prove).
6. Consume the subjects whose types you know. A subject of a type you
   don't know is skipped and named in your report — validated like
   everything else, never silently swallowed, and never by itself a
   reason to refuse the export (see "New content types").

## Sound, briefly

Sound *data* rides in the subject document's `audio` array, as above. No
audio files are written to the export tree, and this contract does not
say when a project's sounds get made or in what order — that sequencing is
the producing pipeline's business (and is not settled by this contract).
If audio files ever join the export, they arrive as an addition readers
may ignore; the `audio` array's shape is the guaranteed part.

## The short version

A reader may rely on: the file names and places; the three schema
strings; the guaranteed keys and their types (the schema files state
them mechanically); the sorting of `subjects` in the index and in
`data.json`; a subject document carrying exactly the sections its
`areas` names; the lifted keys always being present; links living on
the record that made them; `data.json` regenerating identically for
an unchanged store; and new content types arriving without a version
bump, to be skipped-and-reported rather than choked on.

A reader must not rely on: key order or formatting; the wording of
`generated`; `exported_at` as proof of freshness; the internals of
`sections`, `facets` or link extras beyond what is written above; or
any fixed set of types, sections or facets — those are the project's own,
read from the documents, never hardcoded.

## Exercising an export in Godot: the testbed

DepthDriver ships a portable Godot testbed — scenes and scripts for
exercising how exported content is implemented in-game (subjects
rendering, paperdoll layering, variant swapping, tunable
application, the record round-trip) — and a setup step that places
it in a Godot project:

```
dd godot testbed --into <the Godot project>
```

The testbed's own README (in `depthdriver/godot/testbed/`, and in
the copy the step places) documents what it exercises and how it
reads an export. It is a testbed, not a game's reader: a game still
reads its export through its own single reader, as the contract
above describes.

## Bringing an export into Godot

`dd godot import --project <project> --into <Godot project>` copies the
export to `dd_content/export/` and each subject's approved files to
`dd_content/art/<type>/<id>/`, with a `front.png` stage picture for the
testbed. FLAC sounds land as WAV. Re-running refreshes the files it wrote.
The testbed's `DDExportLoader` reads the result: `step_texture`,
`sprite_frames` and `sound`.
