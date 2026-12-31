# Code map — the authored rows

Status: index
Read when: authoring a system's placement — the rows are decisions

This file is the code map's **source**: the authored placement
table, one row per system, standing committed. The map itself
(`design/code-map.md`) is its render against the live tree,
produced by `gameright doc code-map sync` at the Pages publish
and on demand; the render stands unversioned, is never edited
by hand, and is published at
https://viraxvespa.github.io/DepthDriver/design/code-map.md.
Author rows here — `gameright doc code-map patch` writes this
file — and let the render reconcile the rest.

The check reads these rows against the live code files (`.py`
and `.gd`) under the code roots declared in design/routes.yaml
(`depthdriver` and `tools`): a file no row covers is UNMAPPED,
a listed file that does not exist is MISSING, a file in two
rows is a DUPLICATE. Upkeep is one command per change, never a
hand edit of the rows: `gameright doc code-map patch --system
<System> --add <path>` (or `--remove`, `--rename old=new`). A
new system gets a row by hand; everything else goes through
patch.

Two recorded calls (issue #590):

- **Tests are not in this map.** The prescribed diff covers the declared
  code roots only: `depthdriver` and `tools`. The test
  modules under tests/ are the package's proof, not one of its systems;
  if tests ever need mapping, the declaration changes first and the map
  follows.
- **Overlap with the hand-kept inventories.** docs/ARCHITECTURE.md and
  the system accounts in docs/FEATURES.md and docs/CLI.md keep their
  prose — how the systems fit, why they are shaped as they are. Where
  they enumerate systems and files, this map is the checked source:
  if a file list there and a row here disagree, the row is right; the
  prose gets fixed.

| System | Live files |
| --- | --- |
| Package shell | `depthdriver/__init__.py` + `__main__.py`, `glyphs.py`, `ingest.py`, `telemetry.py`, `video_ingest.py`, `video_batch.py`, `video_text.py`, `video_transcribe.py`, `yamlio.py`, `audio_ingest.py`, `audio_measures.py`, `audio_transcribe.py`, `audio_diarize.py`, `audio_batch.py`, `dialog.py`, `voice_embed.py`, `voicecal.py`, `brand.py`, `sound_classes.py`, `sound_finish.py` — the package root: version and entry point, plus the loose shared modules (glyph art, sheet ingest, video ingest as citable source material, telemetry client, YAML in/out) |
| Foundation | `depthdriver/grammar.py` — the record grammar: ids from names, the record timestamp, the moment and citation words. Pure functions, no state, no I/O; every layer may import it, and it imports no layered module; `depthdriver/filelock.py` — the machine-level file lock (issue #1947's one coordinator): the cross-process write lock the subject store and the job registry both hold their writes under |
| Core store & flow | `depthdriver/core/__init__.py` + `backends.py`, `check.py`, `store.py`, `subjectschema.py`, `roadmap.py`, `compat.py`, `migrations.py`, `pictures.py` — subjects, links, flags and export in the store; the store-owned picture registry every surface writes and the export reads; each record swept against the published subject schema |
| Core machinery packages | `depthdriver/bodyroute/__init__.py`; `depthdriver/buildlist/__init__.py`; `depthdriver/chain/__init__.py`; `depthdriver/flow/__init__.py`; `depthdriver/hwprofiles/__init__.py`; `depthdriver/jobs/__init__.py`; `depthdriver/notproven/__init__.py`; `depthdriver/shipcatalog/__init__.py`; `depthdriver/skills/__init__.py`; `depthdriver/status/__init__.py`; `depthdriver/typedrift/__init__.py` — core/'s machinery pieces in their own packages (issue #1794): the body routes' record half (the picture registry handed in by its callers; the module itself handed in on the Game at the load for the data layer's read act); the Build list; the step chain and its edits (its edit-applier handed in on the Game at the load, for the store's save and the data layer's chain-edits verb); the step flow and its gates; hardware profiles; the job registry; the not-proven vocabulary; the shipped catalog's readers (the store side's reads of them handed in on the Game at the load); the skills read; Working/Broken marks (the store handed in against the module's stated seam); the type-drift read against the demo template |
| Config & host | `depthdriver/config/__init__.py` + `find.py`, `host.py`, `load.py`, `schema.py`, `uses.py` — which game, this machine, the loaded Game, the config validator |
| Catalog | `depthdriver/catalog/__init__.py` + `bricks.py`, `scenarios.py` — the catalog data files' Python side: bricks naming and scenario routing |
| CLI | `depthdriver/cli/__init__.py` + `main.py`, `runner.py`, `scenarios.py`, `init_walk.py` — the dd command surface and its shared runner plumbing |
| ComfyUI client | `depthdriver/comfy/__init__.py` + `client.py`, `variants.py`, `workflows.py`, `pairs.py`, `pairgraph.py` — ComfyUI over HTTP, and filling saved workflows by their DD titles; `depthdriver/nodes/__init__.py` + `cli.py`, `core.py`, `registry.py`, `status.py`, `install.py` |
| Drivers | `depthdriver/drivers/__init__.py` + `agent_tune.py`, `animate.py`, `cutout.py`, `finish.py`, `keyset.py`, `mesh.py`, `preview_run.py`, `pose_variant.py`, `poseframes.py`, `proportion.py`, `ref_fill.py`, `review.py`, `rig.py`, `run.py`, `stage.py`, `tune.py`, `turnaround.py`, `views.py` — the pipeline steps that make or finish an asset: run, review, tune, views, animate, finish; `agent_tune.py` runs the one tune loop on the agent route, the agent answering its review and edit questions session by session (#2065); `ref_fill.py` grows a subject's planned ref tree from its sample source (#768); `pose_variant.py` makes pose variants of an established subject under her face reference — the face drawn fresh per pose, each key gated by the face-hold check (#1106); `keyset.py`, `backends.py`, `execute.py`, `agentrun.py`, `rig_judge.py`, `rig_probe.py`, `composite.py` generates a pose-key set against one master skeleton, measuring every drawing inside the loop (#1104); `spriteanim.py` moves an approved picture into 2D clip frames (#3044) |
| Imaging | `depthdriver/imaging/__init__.py` + `_band.py`, `_mask.py`, `animqa.py`, `assemble.py`, `census.py`, `clean.py`, `cli.py`, `color.py`, `compare.py`, `crop.py`, `cv.py`, `filters.py`, `flatfinish.py`, `gridfix.py`, `grow.py`, `guidecheck.py`, `imgio.py`, `key.py`, `look.py`, `marching.py`, `material.py`, `normal.py`, `ocr.py`, `palette.py`, `pixelgrid.py`, `recolour.py`, `regionpatch.py`, `resize.py`, `rewrite.py`, `seamproof.py`, `sequence.py`, `smear.py`, `stack.py`, `tile.py`, `tween.py`, `wang.py`, `wfc.py`, `stripgrid.py`, `keyreg.py`, `keycal.py`, `facereg.py`, `markergate.py`, `anchors.py`, `posevar.py`, `colourgate.py`, `propset.py`, `figurekey.py`, `stylegate.py`, `stageqa.py`, `treat.py`, `platekey.py` — the built-in non-generative image tools behind dd img; `platekey.py` is the plate keying pass, handed in on the Game at the load for plate registration's use (issue #3081) |
| Ops | `depthdriver/ops/__init__.py` + `builtin.py`, `chains.py`, `cli.py`, `core.py`, `plugins.py`, `post.py` — the tools as named ops: the registry, chains and third-party plugins |
| Style | `depthdriver/style/__init__.py` + `compose.py`, `packs.py`, `panels.py`, `film.py`, `treatments.py`, `notation.py`, `lipsync.py`, `derivations.py`, `locks.py`, `typeset.py`, `typeset_render.py`, `cjk_face.py`, `cli.py`, `effects.py`, `effects_render.py`, `effects_kinds.py`, `effects_transforms.py`, `elements_render.py`, `model_prompts.py` — prompt composition for one run, style packs, the storyboard film compile (#2542), the authored treatments vocabulary (#2550), the action notation (#2585), the lip-sync track: a line's viseme derivation, its fit, and the packet's mouth words (#2545), per-model derivations of the direction vocabulary (#2546), the typesetter's CJK face as an optional download beside the host file (#3197), the effects layer's per-kind performers — the drawn kinds and named drawn custom forms, and the transforms that work the picture they stand on (#3213), and the declared elements' rendering hand (#3214) |
| Studio | `depthdriver/studio/__init__.py` + `api.py`, `backend.py`, `fakes.py`, `server.py`, `fastapi_server.py`, `sim.py` — the studio's server: HTTP, routes, real-mode backend, practice mode; `fastapi_server.py` is the FastAPI + uvicorn shell (migration #712, slices 1–4: static + file/media routes, the JSON API surfaces as their own routes, the /api/studio/live websocket push channel, the #756 cutover that retired the stdlib handler) that `dd studio` starts, `server.py` the shared plumbing it builds on (the app bundle dir, the PIN cookie, make_api, simulate_on); `run_refs.py` computes the pre-flight card's reference assembly (#766; workflow/brick associations ride the same assembly since #769); `ref_rules.py` is the References door's Situations payload, save and preview (#767); `hardware.py` is the Hardware page's payload family — this PC's profiles, setups and model downloads — as functions the backend delegates to (#847); `ref_fills.py` is the References door's gap fills — the payload, the background-thread fill run and the approve/reject words (#768); `ref_families.py` is the References door's Families editor and facet lift — the families payload with origins, the save/remove routes and the lift report (#770); `substrate.py` is the studio process's own stamp — checkout, interpreter, version, captured at build, printed at startup, carried on /info with the divergence named when the checkout moves under the running studio (#843); `liveness.py` is the studio's liveness record — the start/exit record kept beside the host file (identity, exit kind and cause, last log lines); `liveness_read.py` is its read — the answering-plus-stamp probe `dd studio --status` reports (#1241); the surface mixins split from `backend.py` along its section banners (#680): `benchmarks.py` (Benchmarks page), `feedback.py` (gap/feedback reports), `recipes.py` (Build recipe door), `scenarios.py` (scenario door), `subjects.py` (Subjects page), `voice.py` (the voice surface — the voice block's reads, the seat and the profile build the media family asks through the Studio, #1794), `marks.py` (marks + Build list), `steps.py` (step chain + runs), `references.py` (reference pool), `ingest.py` (outside-art ingest), `jobs.py` (job gates + export), `stills.py` (stills + reviews), `panels.py` (story-scene panels), `tiles.py` (M6 tile jobs), `picchecks.py` (M4 picture checks), `server_status.py` (generation server status), `reference.py` (subject reference setter), `paths.py` (file paths + resolution), `info.py` (the /info payload), `recording.py` (who is recording), `coverage.py` (the Coverage page), `smoke.py`, `demo.py` (the Smoke page family), `film.py`, `verify.py` (the film job: a scene's compiled clip plan executed as takes, #2542), `sprites.py` (the 2D body route: sprite clips from the approved picture, #3044) |
| Smoke | `depthdriver/smoke/__init__.py` + `artifacts.py`, `cases.py`, `cli.py`, `coverage.py`, `docissues.py`, `driverid.py`, `ghstate.py`, `fixtures.py`, `judgeid.py`, `ledger.py`, `media.py`, `notes.py`, `review.py`, `runner.py`, `schedule.py`, `verdicts.py`, `vram.py`, `watch.py`, `why.py`, `genacct.py`, `arbitrate.py`, `casecore.py`, `caseasks.py`, `caseprompts.py`, `caseprompts_media.py`, `casescenarios.py`, `casescenarios_kind.py`, `casescenarios_workflow.py`, `casescenarios_action.py`, `casescenarios_action_a.py`, `casescenarios_action_b.py`, `casescenarios_territory.py`, `casescenarios_territory_a.py`, `casescenarios_territory_b.py`, `casepurposes_workflow.py`, `casepurposes_workflow_a.py`, `casepurposes_workflow_b.py`, `casepurposes_workflow_c.py`, `casepurposes_workflow_d.py`, `casescenarios_workflow_pose.py`, `casepurposes_action.py`, `casepurposes_action_a.py`, `casepurposes_action_b.py`, `casepurposes_territory.py`, `workflowcase.py`, `workflowcase_run.py`, `workflowcase_solo.py`, `actioncase.py`, `actioncase_parts.py`, `opcase.py`, `commandcase.py`, `proofdivision.py` — live smoke runs against a real ComfyUI, their cases, ledger, coverage and review; `cases.py` is decomposed (#961); it re-exports its surface; `arbitrate.py` settles a failed VL review's measurable claims against the case's own deterministic measurements, at the judges' own lines (#1236); `docissues.py` is the documented-issue link map beside the ledger — failure signatures (case id + standing suspicion classes) tied to the GitHub issues documenting them — and the state read the drain's documented-issue skip defers and releases by (#2043); `ghstate.py` holds that state read (the repo from the host file; an issue's live open/closed state), split out of docissues.py under the file-cap cutback (#2023) — docissues re-exports both names; `expects.py` derives the action cases' expectations from their fixtures — read off the input, never the run's own result (#1073); `result_verdicts.py` holds the judges that read a handler's result — the check and report judges and their kin — split out of verdicts.py under the file-cap ratchet (#1073); `freshderive.py`, `keptrun.py`, `keptrun_parts.py`, `keptrun_render.py`, `specimens.py`, `tuningcorpus.py`, `hoststack.py` derives the cases with the checkout's current code for a process whose own code is older (#1978); `matte.py` judges a background-removal mask against the silhouette figure (#3067) <!-- release-check: allow --> |
| Bench | `depthdriver/bench/__init__.py` + `artifacts.py`, `cli.py`, `measure.py`, `report.py`, `runner.py`, `store.py`, `suite.py` — dd bench: the smoke cases repeated with fixed seeds and scored per model setup |
| Golden live runs | `depthdriver/golden/__init__.py` + `cli.py`, `report.py`, `runner.py`, `store.py`, `suite.py` — the curated archive of real runs CI checks practice mode against |
| Sizes | `depthdriver/sizes/__init__.py` + `cli.py`, `measure.py`, `report.py`, `runner.py`, `store.py`, `suite.py`, `keep.py` — dd sizes: the size-configuration evidence suite |
| Game data | `depthdriver/data/__init__.py` + `changelog.py`, `cli.py`, `dataset.py`, `progression.py`, `refs.py`, `sheet.py`, `travel.py`, `voice.py`, `driftrow.py`, `drift.py`, `driftacc.py`, `bodyroute.py`, `lora.py`, `sheetcheck.py`, `train.py` — facets, tags, typed links; store layer |
| MCP server | `depthdriver/mcp/__init__.py` + `cli.py`, `evals.py`, `server.py`, `service.py`, `client.py` — dd mcp: the agent tooling surface and its evals |
| Setup | `depthdriver/setup/__init__.py` + `cli.py`, `core.py`, `gpu.py`, `discovery.py`, `doctor.py`, `paths.py`, `managed.py` — dd setup: first-run machine setup — hardware poll, profile pick, model downloads; `gpu.py` is the vendor-neutral GPU discovery the poll, the doctor and the Hardware page share (ComfyUI /system_stats, then nvidia-smi, rocm-smi, the macOS system report); `discovery.py` finds the machine's Blender and Godot for the doctor and the drivers; `doctor.py` is the doctor itself — the machine and project checks `dd doctor` and setup's finishing check call; `paths.py` names the shipped starter template's root; `managed.py` installs and starts the ComfyUI a profile carries |
| Mesh | `depthdriver/mesh/__init__.py` + `cli.py`, `glb.py`, `preview.py`, `corroborate.py` — the .glb reader, the one-body check behind dd mesh, the preview-grade copy maker the studio viewer reads, and the corroboration measurements that settle a mesh review's defect claims against the mesh itself |
| Clip | `depthdriver/clip/__init__.py` + `cli.py`, `edit.py` — ffmpeg clip tools behind dd clip |
| Blender scripts | `depthdriver/blender/__init__.py` + `capture.py`, `pose.py`, `stand_in.py`, `rig_math.py`, `rig_mesh.py`, `rig_judge.py`, `rig_judge_measure.py`, `rig_judge_pieces.py` — scripts that run inside Blender (capture, pose, stand-in, rig); never imported, except rig_math.py, the rig script's pure maths, which the unit tests import |
| Godot delivery | `depthdriver/godot/__init__.py` + `cli.py`, `deliver.py`, `sample_art.py`, `trial.py`, `trial_art.py`, `importer.py`; `depthdriver/godot/testbed/dd_export_loader.gd` + `dd_paperdoll.gd`, `dd_preview_stage.gd`, `dd_self_check.gd`, `dd_subject_stage.gd`, `dd_testbed.gd`; `depthdriver/godot/trial/dd_trial.gd` + `dd_trial_check.gd` — delivering art into a Godot project, and the GDScript testbed and trial scenes that prove it |
| Export | `depthdriver/export/__init__.py`; `depthdriver/export/godot/__init__.py` + `tileset.py` — engine export: the Godot tileset writer; `depthdriver/export/targets.py` — the delivery targets one send dispatches on (the Godot subject export, plain files) and their checks |
| Repo tooling | `tools/affected_tests.py` + `platform_tests.py`, `baseline_pawl.py`, `baseline_growth.py`, `baseline_gr_check.py`, `build_demo.py`, `check_pr.py`, `ci_shard_verdict.py`, `pre_pr_gate.py`, `message_scan.py`, `claims.py`, `cli_doc.py`, `docs_check.py`, `env_check.py`, `field_notes.py`, `find_flagged.py`, `fingerprint_records.py`, `floor_check.py`, `mcp_doc.py`, `mcp_prose.py`, `mcp_registry.py`, `merge_driver_generated.py`, `readme_shots.py`, `release_check.py`, `resolve_generated.py`, `setup_merge_drivers.py`, `trigger_evals.py`, `vram_check.py`, `venv_paths.py`, `roadmap_check.py`, `build_showcase.py`, `build_app.py`, `meshset_check.py`, `index_doc.py`, `verb_registration.py`, `front_door_check.py`, `build_triage_page.py`, `gpu_feeder.py`, `run_batching.py`, `route.py`, `coupling.py`, `check_pr_timing.py`, `app_bundle_check.py`, `docs_gen.py`, `probes.py`, `smoke_signals.py`, `gameright_locate.py`, `gpu_board_list.py`, `layer_check.py`, `declared_extras.py`, `declared_loads.py`, `candidateset.py` — PR checks, claims, doc generators, releases (unshipped); `tools/meshset/__init__.py` + `setlib.py`, `construct.py`, `harvest.py`, `run.py`, `recreate.py`, `protocol.py`; `tools/rigset/__init__.py` + `setlib.py`, `verify.py`, `measure_blend.py`, `manufacture.py`, `blender_common.py` — the known-verdict rig set's corpus tooling (DD #2708); `tools/coupling/` — the coupling tool's pieces behind its `tools/coupling.py` entry (GR #2022; the entry and pieces generated from the coupled GameRight tree, the tool's one home, DD #3183) |

## Layers

The layering the Author ruled on 2026-12-26 (issue #1786): the
store is just a database, no rules of its own; the Studio is the
product layer that turns the database into a usable product and
guides creation; every consumer — the Author, agents, the local
AI — is a user of the Studio and reaches the store only through
it; the machinery is what the Studio drives. The import-direction
guard (tools/layer_check.py, issue #1795) reads the assignments
below (list form, so the roadmap judge's table scan does not
take them for system rows), walks the package's imports, and
fails on an edge that faces the wrong way, against the
shrink-only baseline in design/layer-baseline.json. Repo tooling
stands outside the package's layers — it is the checkers' own
side. The foundation row (issue #1794) stands outside the four
layers' directions: it is the record grammar the store and the
machinery both speak, so any layer may import a foundation
module, and a foundation module importing a layered module is
a violation in the guard's own foundation classes.

System layers:

- System: Package shell — Layer: machinery
- System: Foundation — Layer: foundation
- System: Core store & flow — Layer: store (by named assignment)
- System: Core machinery packages — Layer: machinery
- System: Config & host — Layer: machinery
- System: Catalog — Layer: machinery
- System: CLI — Layer: consumer
- System: ComfyUI client — Layer: machinery
- System: Drivers — Layer: machinery
- System: Imaging — Layer: machinery
- System: Ops — Layer: machinery
- System: Style — Layer: machinery
- System: Studio — Layer: studio
- System: Smoke — Layer: machinery
- System: Bench — Layer: machinery
- System: Golden live runs — Layer: machinery
- System: Sizes — Layer: machinery
- System: Game data — Layer: store (by named assignment)
- System: MCP server — Layer: consumer
- System: Setup — Layer: machinery
- System: Mesh — Layer: machinery
- System: Clip — Layer: machinery
- System: Blender scripts — Layer: machinery
- System: Godot delivery — Layer: machinery
- System: Export — Layer: machinery
- System: Repo tooling — Layer: —

Named module assignments (the straddling systems):

- Module: depthdriver.__main__ — Layer: consumer
- Module: depthdriver.core — Layer: store
- Module: depthdriver.core.backends — Layer: store
- Module: depthdriver.bodyroute — Layer: machinery
- Module: depthdriver.buildlist — Layer: machinery
- Module: depthdriver.shipcatalog — Layer: machinery
- Module: depthdriver.chain — Layer: machinery
- Module: depthdriver.core.check — Layer: machinery
- Module: depthdriver.core.compat — Layer: store
- Module: depthdriver.flow — Layer: machinery
- Module: depthdriver.jobs — Layer: machinery
- Module: depthdriver.core.migrations — Layer: store
- Module: depthdriver.notproven — Layer: machinery
- Module: depthdriver.core.pictures — Layer: store
- Module: depthdriver.hwprofiles — Layer: machinery
- Module: depthdriver.core.roadmap — Layer: machinery
- Module: depthdriver.skills — Layer: machinery
- Module: depthdriver.status — Layer: machinery
- Module: depthdriver.core.store — Layer: store
- Module: depthdriver.core.subjectschema — Layer: store
- Module: depthdriver.typedrift — Layer: machinery
- Module: depthdriver.data — Layer: store
- Module: depthdriver.data.bodyroute — Layer: store
- Module: depthdriver.data.changelog — Layer: store
- Module: depthdriver.data.cli — Layer: consumer
- Module: depthdriver.data.dataset — Layer: machinery
- Module: depthdriver.data.drift — Layer: machinery
- Module: depthdriver.data.driftacc — Layer: machinery
- Module: depthdriver.data.driftrow — Layer: machinery
- Module: depthdriver.data.lora — Layer: machinery
- Module: depthdriver.data.progression — Layer: store
- Module: depthdriver.data.refs — Layer: store
- Module: depthdriver.data.sheet — Layer: machinery
- Module: depthdriver.data.sheetcheck — Layer: machinery
- Module: depthdriver.data.train — Layer: machinery
- Module: depthdriver.data.travel — Layer: store
- Module: depthdriver.data.voice — Layer: store

Handler modules (the consumer surfaces' entry modules —
machinery importing one is the machinery->handler class):

- Handler: depthdriver.cli.main
- Handler: depthdriver.data.cli
- Handler: depthdriver.mcp.server
