# Output targets

Status: current plan

The design leg of issue #1945. The build that puts this seam in code is a later change. This document is the contract that change answers to. The open questions at the end are Vira's; the build does not settle them.

## What stands today

One send exists, and it has one writer.

`Store.export` loads the subject, refuses the send while a hard dirty flag is set (unless the caller bypasses it), refuses an area the subject does not have, and writes two documents: the subject export at `<export>/<type>/<id>.json` and the updated `index.json`. Both are validated as they are written, against `schemas/export.schema.json` (`dd.export/1`) and `schemas/export-index.schema.json`. `docs/EXPORT.md` is the contract a consuming project reads. Formatting of those two documents is the writer's business; a reader parses the JSON. The byte exception in that contract is `data.json`, and this send does not write `data.json`.

The flow's last step is `export`, labeled "Send to the game". It is wired to that one writer.

`Game.export` merges a pack's sizes under the project's `[export]` table. The template default includes `target = "godot"`. Nothing reads `target`.

`canvas_px` and `source_px` are generation sizes, and they are read from that table. The readers are `depthdriver/drivers/run.py`, `depthdriver/drivers/animate.py`, `depthdriver/drivers/stage.py`, `depthdriver/style/packs.py`, the studio surfaces that size a canvas or a source from the same table, and the `canvas_px` field on an op spec.

Four other writers sit beside this send and are not it:

- `dd data export` writes `data.json` (facets, links, and pair records for every subject, plus the decision-name index).
- `depthdriver/data/dataset.py` writes a training set.
- `depthdriver/export/godot/tileset.py` writes a Godot TileSet beside the subject's art. `docs/EXPORT.md` keeps that file outside the export-folder contract.
- `depthdriver/godot/deliver.py` copies the portable testbed into a Godot project at setup. It is the setup step it already is.

## The seam

A project's delivery setting lists target names. One send writes every target in that list.

A target declares five things: its name (the id the list contains), the subject types and sections it reads, an output spec of size, aspect, and format, a writer, and a check that accepts or refuses what the writer produced. The home of the shared generation sizes is an open question below. The spec slot exists either way, so a target can name the size, aspect, and format it needs once that home is chosen.

The send keeps today's preconditions: a hard dirty flag blocks it unless bypassed, and an unknown area is refused before any target writes. It then calls each configured target with the subject and the chosen areas. A target whose writer fails is named in plain words, left out of the sent record, and does not remove a target of that same send that already wrote. The ruling is that one send writes every configured target, so the other targets still write.

The subject in the store records the send: each target that wrote, and the time it wrote. That record lives on the store subject. It does not become a field of the game export document, so `dd.export/1` stays the schema it is.

When the delivery setting is absent, the send writes the Godot subject export alone. That is the send projects have today. The unread `[export]` key `target` is removed. It is not read as a name for the delivery list, and it is not kept as an alias. The ruling forbids a compatibility shim for the old name.

`pixels_per_metre` and `tileset` stay in `[export]`. This design moves the two size keys only, and only after their home is chosen.

## The targets this seam owes

**Godot subject export.** Today's `Store.export` document and index, behind the interface. The schemas stay. The build proves the existing `docs/EXPORT.md` contract tests pass with no test edits. `data.json` stays on `dd data export`. The Godot target still sets the subject's `exported_at`, as `Store.export` does today, and the per-target record stands beside that stamp.

**Plain files.** A second target on the same send. It writes one folder for the subject holding the files the store already has for the chosen areas, plus a manifest that names those files. It does not write the game-shaped section record, and the export schema is not its check. Its own check is that the manifest names the files in the folder. The manifest is also where a delivered picture's anchors travel (issue #2323): each file row carries the picture registry entry's `anchors` object verbatim — the sidecar form, since no consumer reads metadata embedded in a PNG and the delivery's bytes are the store's own — and the manifest's `anchors_absent` list names every delivered picture whose entry holds no anchors, so an absence stands stated in the export record rather than silently empty.

**Storyboard and clip bundle.** The ruled brief (Vira, 2026-12-13, on #1945): tools for storyboards and for keeping characters consistent, plus an interactive creation page in the Studio. The contents beyond that brief, and the target's name, are open. The layout proposed on the issue the same day is a proposal, and this design does not adopt it. The target is not built until those questions are answered. When they are, it is a target of this same send.

## Consumers

The flow's `export` step calls the send once. Its label stays "Send to the game" until a rename is ruled; the step's job is the send either way.

These readers take generation sizes from `[export]` today, and they take them from the neutral home once that home is chosen: the driver, animate, and stage modules named above, style packs, the studio canvas and source readers, and an op spec's `canvas_px`.

`dd data export`, the training-set writer, the tileset writer, and the testbed placer stay outside the seam.

#1794 moves the export and the send step into `outputs/`. That relocates code. This document is the interface that relocation does not define. A build that adds a target module carries that module's code-map row in the same change. The roadmap item `delivery-targets` is added by the roadmap pass, citing #1945, and is not added here. #526, a second engine, stays unscheduled.

## What the build must prove

The build item is not this change. When it lands, it proves all of the following.

1. A target is data the send dispatches on. Adding one does not mean editing the shape of the game export document.
2. The Godot target's subject document and index still validate against the existing schemas, and the `docs/EXPORT.md` contract tests pass with no test edits.
3. A project whose delivery list names the Godot target and the plain-files target gets both from one send. The storyboard bundle joins that list once its contents and its name are ruled.
4. The store subject shows which targets that send wrote, and when.
5. After the size home is chosen, generation reads `canvas_px` and `source_px` from that home, and those keys are gone from `[export]`, with no alias.

## Open questions

1. What the storyboard and clip bundle contains, beyond the ruled brief. A detailed walkthrough is still to come, and the spec follows it.
2. Where generation sizes live: per output, per type, or per project. The move out of `[export]` is ruled. The home is not, and the keys stay until it is chosen.
3. The name of the storyboard and clip target.
