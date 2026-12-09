# Roadmap archive: the 0.2.0 line (M1–M10)

Frozen 2026-12-08. This is DepthDriver's completed initial roadmap, generated from the catalogs (`depthdriver/catalog/spec.yaml`, `actions.yaml`, `workflows/catalog.yaml`) by the `dd build-list --roadmap` machinery, as they stood when the line was cleaned out of the active roadmap (issue #513), on Vira's direction: "since we're on a new version and roadmap, all the old roadmap work needs to be cleaned out." The active roadmap is [ROADMAP.md](ROADMAP.md), which now carries the 0.3.0 line (M11–M14) only. This file is a frozen snapshot: it is not regenerated, and `dd build-list --check` does not cover it.

## Progress at the close

**129 of 129 pieces of work done (100%).**

- Spec items: 55 of 55 done.
- Workflows: 36 of 36 saved.
- Actions: 38 of 38 wired.

One milestone was not done when the line closed: M9, "Switch-over for existing users", stood planned with no pieces. It is preserved in the table below as it stood; if that work is ever picked up, it comes back as a new item on the active roadmap.

| Milestone | Brings | State | Progress |
|---|---|---|---|
| M1 | Skeleton: package, config, host file, `dd init/check/doctor`, schemas, starter types, practice-mode studio, release check, CI | Done | ██████████ 1 of 1 done |
| M2 | Subject store in the game repo, step gates, Working/Broken marks and notes, `status.json`, `dd build-list` | Done | — |
| M3 | ComfyUI client, titled-input workflows, pictures, style lock, model picker. The model picker also adds a "Mark the model too" checkbox on "Did that work?" (default on), so one answer can mark the action alone or the action and the workflow. | Done | ██████████ 33 of 33 done |
| M4 | Picture checks, auto-tune, and benchmark scoring | Done | ██████████ 9 of 9 done |
| M5 | 3D: mesh from pictures, refine, proportion checks, viewer | Done | ██████████ 14 of 14 done |
| M6 | Seamless tiles and Wang tilesets | Done | ██████████ 5 of 5 done |
| M7 | Animation, rigging, 2D frames, image-to-video | Done | ██████████ 13 of 13 done |
| M8 | Sound, Godot export, Preview v1 | Done | ██████████ 9 of 9 done |
| M9 | Switch-over for existing users | Planned | — |
| M10 | Current work that does not need a GPU: the game-data store slices, the signal chain, style packs, scenario routing, and tag work | Done | ██████████ 28 of 28 done |

## Initial Work Completed

Completed 2026-12-08. The initial body of work is done: the whole tool, end to end — the package and the game-data store it is built on; the phone studio for marking work and steering it; the ComfyUI workflows and model setups for pictures, 3D, animation, sound and video; the actions that turn those into game art; the checks that keep it honest (the smoke tests, the benchmarks and Verify); the MCP server agents work through; and the Godot export and in-game preview that close the loop. The next version's roadmap (0.3.0, milestones M11-M14 below) was drawn up ahead of the current game's content checklist, scoped to the 48-hour deadline that checklist ships against.

## What's done (129)

Finished work, checked off, grouped by milestone: spec items done, workflows saved, actions wired.

### M1 (1)

- [x] **Send to the game** (`export`, action)

### M10 (28)

- [x] **Sprite normal maps** (`normal-maps`, roadmap only)
- [x] **Grid recovery for fake pixel art** (`grid-recovery`, roadmap only)
- [x] **WFC tile-layout generation for the TileSet export** (`wfc-tile-layout`, roadmap only)
- [x] **Temporal palette hysteresis + colour lock** (`palette-hysteresis`, roadmap only)
- [x] **Trigger evals for MCP tool descriptions** (`trigger-evals`, roadmap only)
- [x] **Exhaustive seam proof tile checker** (`seam-proof`, roadmap only)
- [x] **Verify additions: notProven list + QA checklist taxonomy rows** (`verify-notproven`, roadmap only)
- [x] **Hibit-style flat finish as a style pack** (`hibit-finish`, roadmap only)
- [x] **Rewrite-rule cleanup bricks + marching-squares map step** (`rewrite-rule-bricks`, roadmap only)
- [x] **Studio forms derived from the catalog's DD: inputs** (`studio-catalog-forms`, roadmap only)
- [x] **Generated API-format workflow variants + DD: input builder test** (`workflow-variants`, roadmap only)
- [x] **One source of truth for the whole game** (`game-data`, roadmap only)
- [x] **Art style packs** (`style-packs`, roadmap only)
- [x] **Scenario routing** (`scenario-routing`, roadmap only)
- [x] **Signal chain, stages and steps** (`signal-chain`, roadmap only)
- [x] **Name a tag pool in a prompt recipe** (`tags-recipe-syntax`, roadmap only)
- [x] **How tags are picked** (`tag-picking`, roadmap only)
- [x] **Flag linked subjects when lore or a description changes** (`linked-subject-review-flags`, roadmap only)
- [x] **Game BUILD.md shows the hardware split** (`game-build-split`, roadmap only)
- [x] **New games start with [models] commented out** (`starter-models-comment`, roadmap only)
- [x] **Clean lone pixels** (`lone-cleanup`, action)
- [x] **Downscale by majority vote** (`majority-vote`, action)
- [x] **Make material maps** (`material-maps`, action)
- [x] **Make a normal map** (`normal-map`, action)
- [x] **Add a derived outline** (`outline`, action)
- [x] **Snap to a palette** (`palette-snap`, action)
- [x] **Shade steps** (`shade-steps`, action)
- [x] **Recover the real pixel grid** (`unfake`, action)

### M3 (33)

- [x] **Commercially usable starter model** (`starter-model`, roadmap only)
- [x] **Mark the model too** (`mark-the-model`, roadmap only)
- [x] **Neural denoise (SCUNet)** (`scunet-denoise`, roadmap only)
- [x] **Studio actions on the drivers** (`studio-drivers`, roadmap only)
- [x] **Reference-image tools (IPAdapter and similar)** (`reference-tools`, roadmap only)
- [x] **Stable Diffusion available as a picture model** (`stable-diffusion`, roadmap only)
- [x] **Model picker shows what fits** (`picker-fit`, roadmap only)
- [x] **Measure the estimated peaks** (`measure-estimates`, roadmap only)
- [x] **Picture from a description (Qwen Image)** (`qwen-int8`, workflow, still)
- [x] **Change a picture (Qwen Image)** (`qwen-int8-edit`, workflow, edit)
- [x] **Picture from a description (Qwen Image, full size)** (`qwen-bf16`, workflow, still)
- [x] **Change a picture (Qwen Image, full size)** (`qwen-bf16-edit`, workflow, edit)
- [x] **Picture from a description (Flux 2 Klein)** (`klein-base-4b`, workflow, multi-ref-still)
- [x] **Change a picture (Flux 2 Klein)** (`klein-base-4b-edit`, workflow, edit)
- [x] **Picture from a description (Flux 3 Klein)** (`flux3-klein`, workflow, still)
- [x] **Change a picture (Flux 3 Klein)** (`flux3-klein-edit`, workflow, edit)
- [x] **Picture from a description (Z-Image Turbo)** (`zimage-turbo`, workflow, still)
- [x] **Change a picture (Z-Image Turbo)** (`zimage-turbo-edit`, workflow, edit)
- [x] **Picture from a description (Krea 2 Turbo)** (`krea2-turbo`, workflow, multi-ref-still)
- [x] **Change a picture (Krea 2 Turbo)** (`krea2-turbo-edit`, workflow, edit)
- [x] **Picture from a description (Stable Diffusion XL)** (`sdxl`, workflow, still)
- [x] **Change a picture (Stable Diffusion XL)** (`sdxl-edit`, workflow, edit)
- [x] **Picture from a description (Stable Diffusion XL Turbo)** (`sdxl-turbo`, workflow, still)
- [x] **Picture from a description (Stable Diffusion 1.5)** (`sd15`, workflow, still)
- [x] **Change a picture (Stable Diffusion 1.5)** (`sd15-edit`, workflow, edit)
- [x] **Picture from a description (Stable Diffusion 3.5)** (`sd3`, workflow, still)
- [x] **Change a picture (Stable Diffusion 3.5)** (`sd3-edit`, workflow, edit)
- [x] **Clean noise and grain from a picture (SCUNet)** (`scunet-denoise`, workflow, denoise)
- [x] **Center and trim a picture** (`frame`, action)
- [x] **Make pictures** (`generate`, action)
- [x] **Make the inventory icon** (`icon`, action)
- [x] **Turn into pixel art** (`pixel`, action)
- [x] **Make a variant** (`variant`, action)

### M4 (9)

- [x] **Auto-tune matches a source picture** (`tune-source-match`, roadmap only)
- [x] **Seed tracking on generations** (`seed-tracking`, roadmap only)
- [x] **Benchmarks for model setups** (`benchmarks`, roadmap only)
- [x] **Opt-in anonymous telemetry (far future, after benchmarks)** (`telemetry`, roadmap only)
- [x] **Check a picture (Qwen3-VL)** (`qwen3-vl-int8`, workflow, review)
- [x] **Correct** (`correct`, action)
- [x] **Read the reference picture** (`reference`, action)
- [x] **Check a picture** (`review`, action)
- [x] **Auto-tune a picture** (`tune`, action)

### M5 (14)

- [x] **Multi-angle views in one generation** (`multi-angle-gen`, roadmap only)
- [x] **Guide-render → redraw → verify-against-guide** (`guide-redraw`, roadmap only)
- [x] **Fix proportions with a masked change** (`proportion-fix`, workflow, inpaint)
- [x] **3D model from a front picture (Hunyuan3D 2.1)** (`hunyuan-2.1`, workflow, mesh)
- [x] **3D model from four pictures (Hunyuan3D 2.0)** (`hunyuan-2.0-mv`, workflow, mesh)
- [x] **Faster 3D model from four pictures (Hunyuan3D 2.0 turbo)** (`hunyuan-2.0-mv-turbo`, workflow, mesh)
- [x] **3D model from four pictures (Pixal3D)** (`pixal3d-mv`, workflow, mesh)
- [x] **Refine a 3D model from a picture (Hi3D)** (`hi3d-int8`, workflow, refine)
- [x] **Refine a 3D model from a picture (Direct3D-V3)** (`direct3d-v3-1536`, workflow, refine)
- [x] **Build the 3D body** (`body`, action)
- [x] **Change something** (`edit`, action)
- [x] **Check the 3D model** (`mesh`, action)
- [x] **Measure proportions** (`proportion`, action)
- [x] **Make the four body pictures** (`smooth`, action)

### M6 (5)

- [x] **Tile workflow wrap/seam pass** (`tile-seam-pass`, roadmap only)
- [x] **Seamless tile** (`tile-seamless`, workflow, tile)
- [x] **One Wang tile from two seamless materials and a mask** (`wang-masked-edit`, workflow, wang-tile)
- [x] **Make a seamless tile** (`tile`, action)
- [x] **Make Wang tileset** (`wang`, action)

### M7 (13)

- [x] **2D cutout rig from one character picture** (`cutout-rig`, roadmap only)
- [x] **Frames for a flat effect or object** (`frames-2d`, workflow, frames)
- [x] **Redraw a frame over its guide render** (`guide-redraw`, workflow, frames)
- [x] **Short video from a picture (Wan 2.2 5B)** (`wan2.2-ti2v-5b`, workflow, video)
- [x] **Find a named part (SAM 3)** (`sam3-segment`, workflow, segment)
- [x] **Make the animation** (`animate`, action)
- [x] **Cut into a 2D rig** (`cutout`, action)
- [x] **Make flat frames** (`flatanim`, action)
- [x] **Redraw over a guide render** (`guide-redraw`, action)
- [x] **Prepare a video seed** (`i2v`, action)
- [x] **Make reference frames** (`keyframes`, action)
- [x] **Make the worn pictures** (`overlay`, action)
- [x] **Probe the rigger** (`rig`, action)

### M8 (9)

- [x] **Preview, first version** (`preview-v1`)
- [x] **Studio audio review (audition + approve/mark)** (`studio-audio-review`)
- [x] **Sound effect (Stable Audio)** (`stable-audio-3`, workflow, audio)
- [x] **Music and ambience (ACE-Step 1.5 Turbo)** (`ace-step-1.5-turbo`, workflow, audio)
- [x] **Bring in outside art** (`ingest`, action)
- [x] **Preview in the game** (`preview`, action)
- [x] **Preview run in the game** (`preview-run`, action)
- [x] **Pack the frames for the game** (`sheet`, action)
- [x] **Make a sound** (`sound`, action)

### Not scheduled (17)

- [x] **Hold to edit** (`hold-to-edit`)
- [x] **LoRA connections for game style locks** (`lora-style-locks`, roadmap only)
- [x] **MCP server for agents** (`mcp-server`, roadmap only)
- [x] **Upload lore from the studio** (`studio-lore-upload`, roadmap only)
- [x] **Flag when the checker misses a problem** (`checker-miss-flags`, roadmap only)
- [x] **Rename subflows to bricks in code** (`bricks-rename`, roadmap only)
- [x] **Interaction history and progression conditions (later consideration)** (`interaction-history`, roadmap only)
- [x] **Story scene as a subject type (script and panel record)** (`story-scene-type`, roadmap only)
- [x] **Panel art step for story scenes (cinematic size, distinct style lock)** (`scene-panel-art`, roadmap only)
- [x] **Fixed-cast consistency for scene panels (reference-driven)** (`scene-cast-consistency`, roadmap only)
- [x] **Layered panels with a character slot (the player's own character in a scene)** (`scene-character-slot`, roadmap only)
- [x] **Authored dialogue decisions (decisions and options tables on the dialog step)** (`dialogue-choice-points`, roadmap only)
- [x] **What was picked as a first-class condition leaf ({picked: …})** (`choice-pick-conditions`, roadmap only)
- [x] **Scene-native decision points (decisions in a story scene's script)** (`scene-decisions`, roadmap only)
- [x] **List bricks from the MCP server** (`mcp-brick-list`, roadmap only)
- [x] **Structured check tool on the MCP server** (`mcp-check-tool`, roadmap only)
- [x] **Job control on the MCP server** (`mcp-job-control`, roadmap only)
