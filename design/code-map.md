# Code map

Status: record

One row per system, naming its live files. This is the checked inventory
of DepthDriver's own code: `gameright doc code-map check` diffs this table
against the live code files (`.py` and `.gd`) under the code roots
declared in design/routes.yaml (`depthdriver` and `tools`) — a file no
row covers is UNMAPPED, a listed file that does not exist is MISSING, a
file in two rows is a DUPLICATE.

Upkeep is one command per change, never a hand edit of this table's rows:
`gameright doc code-map patch --system <System> --add <path>` (or
`--remove`, `--rename old=new`). A new system gets a new row by hand;
everything else goes through patch.

Two recorded calls (issue #590):

- **Tests are not in this map.** The prescribed diff covers the declared
  code roots only, and DD declares `depthdriver` and `tools`. The test
  modules under tests/ are the package's proof, not one of its systems;
  if tests ever need mapping, the declaration changes first and the map
  follows.
- **Overlap with the hand-kept inventories.** docs/ARCHITECTURE.md and
  the system accounts in docs/FEATURES.md and docs/CLI.md keep their
  prose — how the systems fit, why they are shaped as they are. Where
  they enumerate systems and files, this map is now the checked source:
  if a file list there and a row here disagree, the row is right and the
  prose gets fixed.

| System | Live files |
| --- | --- |
| Package shell | `depthdriver/__init__.py` + `__main__.py`, `glyphs.py`, `ingest.py`, `telemetry.py`, `video_ingest.py`, `video_batch.py`, `video_text.py`, `video_transcribe.py`, `yamlio.py`, `audio_ingest.py`, `audio_measures.py`, `audio_transcribe.py` — the package root: version and entry point, plus the loose shared modules (glyph art, sheet ingest, video ingest as citable source material, telemetry client, YAML in/out) |
| Core store & flow | `depthdriver/core/__init__.py` + `backends.py`, `buildlist.py`, `catalog.py`, `chain.py`, `check.py`, `flow.py`, `jobs.py`, `notproven.py`, `profiles.py`, `status.py`, `store.py`, `subjectschema.py`, `roadmap.py` — subjects, links, flags and export in the store; each record swept against the published subject schema; step gates; the job registry; the action/workflow catalog; Working/Broken marks; the Build list; hardware profiles |
| Config & host | `depthdriver/config/__init__.py` + `find.py`, `host.py`, `load.py`, `schema.py` — which game, this machine, the loaded Game, the config validator |
| Catalog | `depthdriver/catalog/__init__.py` + `bricks.py`, `scenarios.py` — the catalog data files' Python side: bricks naming and scenario routing |
| CLI | `depthdriver/cli/__init__.py` + `main.py`, `runner.py`, `scenarios.py` — the dd command surface and its shared runner plumbing |
| ComfyUI client | `depthdriver/comfy/__init__.py` + `client.py`, `variants.py`, `workflows.py`, `pairs.py` — ComfyUI over HTTP, and filling saved workflows by their DD titles |
| Drivers | `depthdriver/drivers/__init__.py` + `animate.py`, `cutout.py`, `finish.py`, `keyset.py`, `mesh.py`, `preview_run.py`, `pose_variant.py`, `proportion.py`, `ref_fill.py`, `review.py`, `rig.py`, `run.py`, `stage.py`, `tune.py`, `turnaround.py`, `views.py` — the pipeline steps that make or finish an asset: run, review, tune, views, animate, finish; `ref_fill.py` grows a subject's planned ref tree from its sample source (#768); `pose_variant.py` makes pose variants of an established subject under her face reference — the face drawn fresh per pose, each key gated by the face-hold check (#1106); `keyset.py` generates a pose-key set against one master skeleton, measuring every drawing inside the loop (#1104) |
| Imaging | `depthdriver/imaging/__init__.py` + `_band.py`, `_mask.py`, `animqa.py`, `census.py`, `clean.py`, `cli.py`, `color.py`, `compare.py`, `crop.py`, `cv.py`, `filters.py`, `flatfinish.py`, `gridfix.py`, `guidecheck.py`, `imgio.py`, `key.py`, `look.py`, `marching.py`, `material.py`, `normal.py`, `ocr.py`, `palette.py`, `pixelgrid.py`, `recolour.py`, `resize.py`, `rewrite.py`, `seamproof.py`, `sequence.py`, `stack.py`, `tile.py`, `wang.py`, `wfc.py`, `stripgrid.py`, `keyreg.py`, `keycal.py`, `facereg.py`, `markergate.py`, `anchors.py`, `posevar.py`, `colourgate.py`, `propset.py`, `figurekey.py`, `stylegate.py`, `stageqa.py` — the built-in non-generative image tools behind dd img |
| Ops | `depthdriver/ops/__init__.py` + `builtin.py`, `chains.py`, `cli.py`, `core.py`, `plugins.py` — the tools as named ops: the registry, chains and third-party plugins |
| Style | `depthdriver/style/__init__.py` + `compose.py`, `packs.py` — prompt composition for one run, and style packs |
| Studio | `depthdriver/studio/__init__.py` + `api.py`, `backend.py`, `fakes.py`, `server.py`, `fastapi_server.py`, `sim.py` — the phone page's server: HTTP, routes, real-mode backend, practice mode; `fastapi_server.py` is the FastAPI + uvicorn shell (migration #712, slices 1–4: static + file/media routes, then the JSON API surfaces as routes of their own, then the /api/studio/live websocket push channel, then the #756 cutover that retired the stdlib handler) that `dd studio` starts, `server.py` the shared plumbing it builds on (the web/app dirs, the PIN cookie, make_api, simulate_on); `run_refs.py` computes the pre-flight card's reference assembly (#766; workflow/brick associations ride the same assembly since #769); `ref_rules.py` is the References door's Situations payload, save and preview (#767); `hardware.py` is the Hardware page's payload family — this PC's profiles, setups and model downloads — as module functions the backend delegates to (#847); `ref_fills.py` is the References door's gap fills — the payload, the background-thread fill run and the approve/reject words (#768); `ref_families.py` is the References door's Families editor and facet lift — the families payload with origins, the save/remove routes and the lift report (#770); `substrate.py` is the studio process's own stamp — checkout, interpreter, version, captured at build, printed at startup, carried on /info with the divergence named when the checkout moves under the running studio (#843); `liveness.py` is the studio's liveness record — the start/exit record `dd studio` keeps beside the host file (identity, exit kind and cause, last log lines); `liveness_read.py` is its read — the answering-plus-stamp probe `dd studio --status` reports (#1241); `benchmarks.py` is the Benchmarks page's backend family — the latest batch's payload, the run/cancel state and kept-picture resolution — as a mixin the backend composes, the first surface split out of `backend.py` along its section banners (#680); `feedback.py` is the Feedback page's backend family — the gap/bug/feedback and checker-miss reports: listing, counting, filing and marking seen — as a mixin the backend composes, the second surface split out of `backend.py` along its section banners (#680); `recipes.py` is the Build page's recipe door backend family — one step's recipe for the viewer/editor sheet and saving it back, with the style-lock LoRA and pack methods that sat inside its banner span — as a mixin the backend composes, the third surface split out of `backend.py` along its section banners (#680); `scenarios.py` is the scenario door's backend family — the scenario catalog the studio lists and searches, one scenario's resolve report and Apply preview, and applying a scenario through the backend's store, with the style-lock LoRA setter and its practice stub that sat inside its banner span — as a mixin the backend composes, the fourth surface split out of `backend.py` along its section banners (#680) |
| Smoke | `depthdriver/smoke/__init__.py` + `artifacts.py`, `cases.py`, `cli.py`, `coverage.py`, `fixtures.py`, `judgeid.py`, `ledger.py`, `media.py`, `notes.py`, `review.py`, `runner.py`, `schedule.py`, `verdicts.py`, `vram.py`, `watch.py`, `why.py`, `genacct.py`, `arbitrate.py` — live smoke runs against a real ComfyUI, their cases, ledger, coverage and review; `arbitrate.py` settles a failed VL review's measurable claims against the case's own deterministic measurements, at the judges' own lines (#1236) <!-- release-check: allow --> |
| Bench | `depthdriver/bench/__init__.py` + `artifacts.py`, `cli.py`, `measure.py`, `report.py`, `runner.py`, `store.py`, `suite.py` — dd bench: the smoke cases repeated with fixed seeds and scored per model setup |
| Golden live runs | `depthdriver/golden/__init__.py` + `cli.py`, `report.py`, `runner.py`, `store.py`, `suite.py` — the curated archive of real runs CI checks practice mode against |
| Sizes | `depthdriver/sizes/__init__.py` + `cli.py`, `measure.py`, `report.py`, `runner.py`, `store.py`, `suite.py` — dd sizes: the size-configuration evidence suite |
| Game data | `depthdriver/data/__init__.py` + `changelog.py`, `cli.py`, `dataset.py`, `progression.py`, `suggest.py`, `refs.py`, `travel.py` — facets, tags and typed links on subject records; the game-data store layer |
| MCP server | `depthdriver/mcp/__init__.py` + `cli.py`, `evals.py`, `server.py` — dd mcp: the agent tooling surface and its evals |
| Setup | `depthdriver/setup/__init__.py` + `cli.py`, `core.py` — dd setup: first-run machine setup — hardware poll, profile pick, model downloads |
| Mesh | `depthdriver/mesh/__init__.py` + `cli.py`, `glb.py`, `preview.py`, `corroborate.py` — the .glb reader, the one-body check behind dd mesh, the preview-grade copy maker the studio viewer reads, and the corroboration measurements that settle a mesh review's defect claims against the mesh itself |
| Clip | `depthdriver/clip/__init__.py` + `cli.py`, `edit.py` — ffmpeg clip tools behind dd clip |
| Blender scripts | `depthdriver/blender/__init__.py` + `capture.py`, `pose.py`, `stand_in.py`, `rig_math.py`, `rig_mesh.py` — scripts that run inside Blender (capture, pose, stand-in, rig); never imported, except rig_math.py, the rig script's pure maths, which the unit tests import |
| Godot delivery | `depthdriver/godot/__init__.py` + `cli.py`, `deliver.py`, `sample_art.py`, `trial.py`, `trial_art.py`; `depthdriver/godot/testbed/dd_export_loader.gd` + `dd_paperdoll.gd`, `dd_preview_stage.gd`, `dd_self_check.gd`, `dd_subject_stage.gd`, `dd_testbed.gd`; `depthdriver/godot/trial/dd_trial.gd` + `dd_trial_check.gd` — delivering art into a Godot project, and the GDScript testbed and trial scenes that prove it |
| Export | `depthdriver/export/__init__.py`; `depthdriver/export/godot/__init__.py` + `tileset.py` — engine export: the Godot tileset writer |
| Repo tooling | `tools/affected_tests.py` + `build_pages_demo.py`, `check_pr.py`, `claims.py`, `cli_doc.py`, `docs_check.py`, `env_check.py`, `field_notes.py`, `find_flagged.py`, `mcp_doc.py`, `merge_driver_generated.py`, `readme_shots.py`, `release_check.py`, `resolve_generated.py`, `setup_merge_drivers.py`, `trigger_evals.py`, `vram_check.py`, `roadmap_check.py`, `build_showcase.py`, `build_app.py`, `meshset_check.py`, `index_doc.py`, `verb_registration.py` — the repo's own tools: PR checks, claims, doc generators, release check (not shipped in the package); `tools/meshset/__init__.py` + `setlib.py`, `construct.py`, `harvest.py`, `run.py` |
