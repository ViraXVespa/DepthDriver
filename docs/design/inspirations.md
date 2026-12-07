# External inspirations (SpriteKiln, 2026-12-06)

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

SpriteKiln (https://github.com/brunocpf/spritekiln) is a free, local 2D game-art suite for ComfyUI — a 41-node
pack, 30 workflows, pixel and HD sprites, rotations, animations, spritesheets, tilesets, rig parts and normal
maps. Audited 2026-12-06 for what DepthDriver can learn from it. Its approach notes live on the spec items they
touch (tile-seam-pass, reference-tools, starter-model, multi-angle-gen, style-packs, scenario-routing,
normal-maps, the video workflow) and in bricks.md §1.8 for the paper-doll; this section holds the standing rule and the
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
**Done (2026-12-06, spec item `workflow-variants`):** `depthdriver.comfy.variants` generates each catalog
workflow's API-format variant deterministically from its saved UI-format file (the same conversion the runner
already performs at submit time, with unfilled picture slots kept), written to `workflows/api/<id>.json` as a
checked cache — no runtime path changed, the runner still converts at submit time. `dd check` now fails in
plain words naming the workflow and the input when a declared `DD:` input does not reach a node in the
generated graph (no node takes it, it is dropped in conversion, its setting is missing, or its node is left
dangling), or when a variant is missing or stale. The guard caught a real bug on its first run: tile-seamless's
saved SaveImage node pointed at the decode link instead of the scale link, so its `DD:width`/`DD:height` scale
was bypassed and never saved — the saved file's link is fixed. Idea only, as ever: no SpriteKiln code or
workflow JSON was copied.

**Studio forms from the catalog.** SpriteKiln's web UI builds every form from the API graph + `/object_info` —
nothing hand-written per workflow. DepthDriver's studio adjust panel is hand-built per action; deriving its form
fields from the workflow's `DD:` inputs, which the catalog already records, would remove a whole class of hand
maintenance. Their localStorage presets, looks and history do not fit — the studio is server-backed.
**Done (2026-12-06, spec item `studio-catalog-forms`):** every `DD:` input is declared once in
`workflows/catalog.yaml` (kind, plain-words label and help, range, and which ones the adjust panel offers); the
adjust panel is built from those declarations, and the action form is rendered by one generic builder from the
action catalog's fields — a new catalog action gets a working form with no new studio code. Where a hand-built
form did something the declarations could not express, the catalog gained minimal generic field hints (`ask`,
`widget`, `placeholder`, `advanced`, `fill: recipe`, `prefill_from`, `{wip}`/`{subject}`/`{stamp}` default
placeholders) rather than a per-action special case in studio code. Idea only, as ever: no SpriteKiln code or
workflow JSON was copied.
