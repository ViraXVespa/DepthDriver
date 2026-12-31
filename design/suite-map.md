# Suite map

Status: record

One row per suite, naming the code-map row it proves. The
substitute record beside the code-map (issue #2367): the
code-map excludes tests by its recorded call (#590 — the
test modules are the package's proof, not one of its
systems), so the suite-to-row join stands here instead, in
the code-map's record shape. A row named here is a system
in design/code-map-rows.md (the code map's authored source
since the publish form split it, issue #2937); a suite's row reaches its desk
through the row-to-door join design/routes.yaml already
carries.

The row rule (the carried rule, from GameRight's
CHECK_SYSTEMS and its code-map): a suite names the row of
the code it proves — for a unit module, the row claiming
the code under test; for a guard, the row of the code that
renders its verdict; for a standalone suite, the row
claiming the suite's own system. A suite whose proof
spans rows names each row it proves. A suite answering to
the whole tree stands as its own entry saying so, in the
form GameRight's root suite takes; a suite proving no
product row is named as such, with what it does prove
stated — never silently rowed.

The population, counted from the runners (2026-12-21): the
unit suite's 197 modules; the guards phase's 22 guards
(the registry design/affected.yaml declares — GUARD_INPUTS
is tools/affected_tests.py's read of it — minus the three prove checks
that stand addressed by the carried CHECK_SYSTEMS table
and step 37's join, plus the release check the registry
deliberately stands outside itself); the three e2e suites;
and the five standalone suites (smoke, bench, golden,
sizes, probe). 227 entries. The prove umbrella's checks
stand outside this record by design: their rows are the
carried system's own table, and a second copy here would
be the drift the agreement check (issue #2368, plan step
39) exists to kill. That check is this record's stated
consumer-to-come; until it stands, this record's currency
is kept the way the code-map's was before its check — by
the landing that changes a suite owing this record its
line.

## Unit modules (tests/unit)

| Suite | Row it proves | The suite's files |
| --- | --- | --- |
| test_affected_tests | Repo tooling | `tests/unit/test_affected_tests.py` |
| test_agent_tune | Drivers | `tests/unit/test_agent_tune.py` |
| test_agentrun | Drivers | `tests/unit/test_agentrun.py` |
| test_anchors | Imaging | `tests/unit/test_anchors.py` |
| test_animate | Drivers | `tests/unit/test_animate.py` |
| test_animqa | Imaging | `tests/unit/test_animqa.py` |
| test_app_bundle_check | Repo tooling | `tests/unit/test_app_bundle_check.py` |
| test_assemble | Imaging | `tests/unit/test_assemble.py` |
| test_audio_batch | Package shell | `tests/unit/test_audio_batch.py` |
| test_audio_diarize | Package shell | `tests/unit/test_audio_diarize.py` |
| test_audio_ingest | Package shell | `tests/unit/test_audio_ingest.py` |
| test_audio_transcribe | Package shell | `tests/unit/test_audio_transcribe.py` |
| test_backends | Core store & flow | `tests/unit/test_backends.py` |
| test_baseline_gr_check | Repo tooling | `tests/unit/test_baseline_gr_check.py` |
| test_baseline_growth | Repo tooling | `tests/unit/test_baseline_growth.py` |
| test_baseline_pawl | Repo tooling | `tests/unit/test_baseline_pawl.py` |
| test_bench | Bench | `tests/unit/test_bench.py` |
| test_biome_generate | Drivers | `tests/unit/test_biome_generate.py` |
| test_body_route | Game data | `tests/unit/test_body_route.py` |
| test_brand | Package shell | `tests/unit/test_brand.py` |
| test_bricks | Catalog | `tests/unit/test_bricks.py` |
| test_build_app | Repo tooling | `tests/unit/test_build_app.py` |
| test_building_views | Drivers | `tests/unit/test_building_views.py` |
| test_candidateset | Repo tooling | `tests/unit/test_candidateset.py` |
| test_catalog_forms | Studio | `tests/unit/test_catalog_forms.py` |
| test_census | Imaging | `tests/unit/test_census.py` |
| test_chain | Core store & flow | `tests/unit/test_chain.py` |
| test_changelog | Game data | `tests/unit/test_changelog.py` |
| test_check_pr | Repo tooling | `tests/unit/test_check_pr.py` |
| test_check_single_pass | Core store & flow | `tests/unit/test_check_single_pass.py` |
| test_check_sweep_guards | Core store & flow | `tests/unit/test_check_sweep_guards.py` |
| test_cjk_face | Style | `tests/unit/test_cjk_face.py` |
| test_claims | Repo tooling | `tests/unit/test_claims.py` |
| test_cli | CLI | `tests/unit/test_cli.py` |
| test_clip | Clip | `tests/unit/test_clip.py` |
| test_colourgate | Imaging | `tests/unit/test_colourgate.py` |
| test_comfy | ComfyUI client | `tests/unit/test_comfy.py` |
| test_compat | Core store & flow | `tests/unit/test_compat.py` |
| test_config | Config & host | `tests/unit/test_config.py` |
| test_coupling | Repo tooling | `tests/unit/test_coupling.py` |
| test_cutout | Drivers | `tests/unit/test_cutout.py` |
| test_data | Game data | `tests/unit/test_data.py` |
| test_data_refs | Game data | `tests/unit/test_data_refs.py` |
| test_data_sheetcheck | Game data | `tests/unit/test_data_sheetcheck.py` |
| test_dataset | Game data | `tests/unit/test_dataset.py` |
| test_declared_extras | Repo tooling | `tests/unit/test_declared_extras.py` |
| test_demo | Studio | `tests/unit/test_demo.py` |
| test_destinations | Studio | `tests/unit/test_destinations.py` |
| test_derivations | Style + Core store & flow + MCP server | `tests/unit/test_derivations.py` |
| test_dialog | Package shell | `tests/unit/test_dialog.py` |
| test_dialogue_choices | Game data | `tests/unit/test_dialogue_choices.py` |
| test_docs_check | Repo tooling | `tests/unit/test_docs_check.py` |
| test_drift | Game data | `tests/unit/test_drift.py` |
| test_driverid | Smoke | `tests/unit/test_driverid.py` |
| test_drivers_run | Drivers | `tests/unit/test_drivers_run.py` |
| test_effects | Style + MCP server | `tests/unit/test_effects.py` |
| test_env_check | Repo tooling | `tests/unit/test_env_check.py` |
| test_export_contract | Export | `tests/unit/test_export_contract.py` |
| test_export_godot | Export | `tests/unit/test_export_godot.py` |
| test_export_many | Core store & flow | `tests/unit/test_export_many.py` |
| test_export_staleness | Core store & flow | `tests/unit/test_export_staleness.py` |
| test_export_targets | Export | `tests/unit/test_export_targets.py` |
| test_facereg | Imaging | `tests/unit/test_facereg.py` |
| test_figurekey | Imaging | `tests/unit/test_figurekey.py` |
| test_filters_wang | Imaging | `tests/unit/test_filters_wang.py` |
| test_find_flagged | Repo tooling | `tests/unit/test_find_flagged.py` |
| test_fingerprint_records | Repo tooling | `tests/unit/test_fingerprint_records.py` |
| test_flatfinish | Imaging | `tests/unit/test_flatfinish.py` |
| test_floor_check | Repo tooling | `tests/unit/test_floor_check.py` |
| test_front_door_check | Repo tooling | `tests/unit/test_front_door_check.py` |
| test_game_data_examples | Game data | `tests/unit/test_game_data_examples.py` |
| test_genacct | Smoke | `tests/unit/test_genacct.py` |
| test_geometric_judges | Smoke | `tests/unit/test_geometric_judges.py` |
| test_glyphs | Package shell | `tests/unit/test_glyphs.py` |
| test_godot_subjects | Studio + Export + Godot delivery | `tests/unit/test_godot_subjects.py` |
| test_godot_testbed | Godot delivery | `tests/unit/test_godot_testbed.py` |
| test_godot_trial | Godot delivery | `tests/unit/test_godot_trial.py` |
| test_golden | Golden live runs | `tests/unit/test_golden.py` |
| test_gpu_board_list | Repo tooling | `tests/unit/test_gpu_board_list.py` |
| test_gpu_feeder | Repo tooling | `tests/unit/test_gpu_feeder.py` |
| test_grid_recovery | Imaging | `tests/unit/test_grid_recovery.py` |
| test_grow | Imaging | `tests/unit/test_grow.py` |
| test_guidecheck | Imaging | `tests/unit/test_guidecheck.py` |
| test_hardware | Studio | `tests/unit/test_hardware.py` |
| test_hardware_shapes | Studio | `tests/unit/test_hardware_shapes.py` |
| test_host_schema | Config & host | `tests/unit/test_host_schema.py` |
| test_hoststack | Smoke | `tests/unit/test_hoststack.py` |
| test_imaging | Imaging | `tests/unit/test_imaging.py` |
| test_imaging_mask | Imaging | `tests/unit/test_imaging_mask.py` |
| test_img_colour_args | Imaging | `tests/unit/test_img_colour_args.py` |
| test_init_walk | CLI | `tests/unit/test_init_walk.py` |
| test_index_doc | Repo tooling | `tests/unit/test_index_doc.py` |
| test_ingest | Package shell | `tests/unit/test_ingest.py` |
| test_item_view | Smoke | `tests/unit/test_item_view.py` |
| test_jobs | Core store & flow | `tests/unit/test_jobs.py` |
| test_judgeid | Smoke | `tests/unit/test_judgeid.py` |
| test_keycal | Imaging | `tests/unit/test_keycal.py` |
| test_keyreg | Imaging | `tests/unit/test_keyreg.py` |
| test_keyset | Drivers | `tests/unit/test_keyset.py` |
| test_layer_check | Repo tooling | `tests/unit/test_layer_check.py` |
| test_link_index | Core store & flow | `tests/unit/test_link_index.py` |
| test_lipsync | Style + Drivers | `tests/unit/test_lipsync.py` |
| test_look | Imaging | `tests/unit/test_look.py` |
| test_lora | Game data | `tests/unit/test_lora.py` |
| test_macos_setup | Setup | `tests/unit/test_macos_setup.py` |
| test_marching | Imaging | `tests/unit/test_marching.py` |
| test_markergate | Imaging | `tests/unit/test_markergate.py` |
| test_marks | Core store & flow | `tests/unit/test_marks.py` |
| test_material_maps | Imaging | `tests/unit/test_material_maps.py` |
| test_material_maps_functions | Imaging | `tests/unit/test_material_maps_functions.py` |
| test_mcp | MCP server | `tests/unit/test_mcp.py` |
| test_mcp_approvals | MCP server | `tests/unit/test_mcp_approvals.py` |
| test_mcp_client | MCP server | `tests/unit/test_mcp_client.py` |
| test_mcp_scene_walk | MCP server | `tests/unit/test_mcp_scene_walk.py` |
| test_mcp_service | MCP server | `tests/unit/test_mcp_service.py` |
| test_mesh | Mesh | `tests/unit/test_mesh.py` |
| test_mesh_corroborate | Mesh | `tests/unit/test_mesh_corroborate.py` |
| test_mesh_driver | Drivers | `tests/unit/test_mesh_driver.py` |
| test_mesh_judging_bound | Mesh | `tests/unit/test_mesh_judging_bound.py` |
| test_mesh_preview | Mesh | `tests/unit/test_mesh_preview.py` |
| test_mesh_review | Mesh | `tests/unit/test_mesh_review.py` |
| test_meshset | Repo tooling | `tests/unit/test_meshset.py` |
| test_message_scan | Repo tooling | `tests/unit/test_message_scan.py` |
| test_migrations | Core store & flow | `tests/unit/test_migrations.py` |
| test_model_prompts | Style | `tests/unit/test_model_prompts.py` |
| test_module_shadow | Package shell | `tests/unit/test_module_shadow.py` |
| test_nodes | ComfyUI client | `tests/unit/test_nodes.py` |
| test_normal_map | Imaging | `tests/unit/test_normal_map.py` |
| test_notproven | Core store & flow | `tests/unit/test_notproven.py` |
| test_notation | Style + Game data | `tests/unit/test_notation.py` |
| test_ocr | Imaging | `tests/unit/test_ocr.py` |
| test_ops | Ops | `tests/unit/test_ops.py` |
| test_packs | Style | `tests/unit/test_packs.py` |
| test_panel_composite | Drivers + Style + Studio | `tests/unit/test_panel_composite.py` |
| test_panel_elements | Drivers + Style + Game data | `tests/unit/test_panel_elements.py` |
| test_panel_film | Style + Studio + MCP server | `tests/unit/test_panel_film.py` |
| test_panel_packets | Style + MCP server | `tests/unit/test_panel_packets.py` |
| test_pictures_registry | Core store & flow | `tests/unit/test_pictures_registry.py` |
| test_pictures_registry_legacy | Core store & flow | `tests/unit/test_pictures_registry_legacy.py` |
| test_platekey | Imaging | `tests/unit/test_platekey.py` |
| test_platform_tests | Repo tooling | `tests/unit/test_platform_tests.py` |
| test_post_ops | Ops + Clip | `tests/unit/test_post_ops.py` |
| test_pose_variants | Drivers | `tests/unit/test_pose_variants.py` |
| test_poseframes | Drivers | `tests/unit/test_poseframes.py` |
| test_posevar | Imaging | `tests/unit/test_posevar.py` |
| test_practice_actions | Studio | `tests/unit/test_practice_actions.py` |
| test_practice_shapes | Smoke | `tests/unit/test_practice_shapes.py` |
| test_pre_pr_gate | Repo tooling | `tests/unit/test_pre_pr_gate.py` |
| test_preview_run | Drivers | `tests/unit/test_preview_run.py` |
| test_probes | Repo tooling | `tests/unit/test_probes.py` |
| test_profiles | Core store & flow | `tests/unit/test_profiles.py` |
| test_progression | Game data | `tests/unit/test_progression.py` |
| test_proportion | Drivers | `tests/unit/test_proportion.py` |
| test_propset | Imaging | `tests/unit/test_propset.py` |
| test_recolour | Imaging | `tests/unit/test_recolour.py` |
| test_ref_fills | Drivers | `tests/unit/test_ref_fills.py` |
| test_referential | Core store & flow | `tests/unit/test_referential.py` |
| test_regionpatch | Imaging | `tests/unit/test_regionpatch.py` |
| test_release_check | Repo tooling | `tests/unit/test_release_check.py` |
| test_repeated_work | the whole tree — its tests pin optimisation equivalence across functions in several rows (issue #985's dispositions); no one row is its subject | `tests/unit/test_repeated_work.py` |
| test_resolve_generated | Repo tooling | `tests/unit/test_resolve_generated.py` |
| test_review | Drivers | `tests/unit/test_review.py` |
| test_rewrite | Imaging | `tests/unit/test_rewrite.py` |
| test_rig_driver | Drivers | `tests/unit/test_rig_driver.py` |
| test_rig_judge | Blender scripts | `tests/unit/test_rig_judge.py` |
| test_rig_math | Blender scripts | `tests/unit/test_rig_math.py` |
| test_rig_stage | Drivers | `tests/unit/test_rig_stage.py` |
| test_rigset | Repo tooling | `tests/unit/test_rigset.py` |
| test_roadmap_board | Repo tooling | `tests/unit/test_roadmap_board.py` |
| test_roadmap_check | Repo tooling | `tests/unit/test_roadmap_check.py` |
| test_route | Repo tooling | `tests/unit/test_route.py` |
| test_run_batching | Repo tooling | `tests/unit/test_run_batching.py` |
| test_scenarios | Catalog | `tests/unit/test_scenarios.py` |
| test_scene_decisions | Game data | `tests/unit/test_scene_decisions.py` |
| test_scene_panels | Game data | `tests/unit/test_scene_panels.py` |
| test_scene_sound_cues | Game data + Style | `tests/unit/test_scene_sound_cues.py` |
| test_schema_ids | the whole tree — it ranges over the tree's schema set as a set (the schemas/ folder), which no one row claims | `tests/unit/test_schema_ids.py` |
| test_screen_scan | no row — it proves the shared screen scan (tests/screen_scan.py) the e2e suites below stand on; test support, claimed by no row under #590 | `tests/unit/test_screen_scan.py` |
| test_seam_proof | Imaging | `tests/unit/test_seam_proof.py` |
| test_sequence | Imaging | `tests/unit/test_sequence.py` |
| test_setup | Setup | `tests/unit/test_setup.py` |
| test_sheet | Game data | `tests/unit/test_sheet.py` |
| test_showcase | Repo tooling | `tests/unit/test_showcase.py` |
| test_skills | Config & host | `tests/unit/test_skills.py` |
| test_sizes | Sizes | `tests/unit/test_sizes.py` |
| test_smear | Imaging | `tests/unit/test_smear.py` |
| test_smoke | Smoke | `tests/unit/test_smoke.py` |
| test_smoke_artifacts | Smoke | `tests/unit/test_smoke_artifacts.py` |
| test_smoke_categories | Smoke | `tests/unit/test_smoke_categories.py` |
| test_smoke_contents_judge | Smoke | `tests/unit/test_smoke_contents_judge.py` |
| test_smoke_flagged_judges | Smoke | `tests/unit/test_smoke_flagged_judges.py` |
| test_smoke_freshderive | Smoke | `tests/unit/test_smoke_freshderive.py` |
| test_smoke_keptrun | Smoke | `tests/unit/test_smoke_keptrun.py` |
| test_smoke_signals | Smoke | `tests/unit/test_smoke_signals.py` |
| test_smoke_signals_primitive | Smoke | `tests/unit/test_smoke_signals_primitive.py` |
| test_smoke_use_gating | Smoke | `tests/unit/test_smoke_use_gating.py` |
| test_smoke_why | Smoke | `tests/unit/test_smoke_why.py` |
| test_sound_classes | Package shell | `tests/unit/test_sound_classes.py` |
| test_sound_finish | Package shell | `tests/unit/test_sound_finish.py` |
| test_sprite_trial_fixes | Drivers | `tests/unit/test_sprite_trial_fixes.py` |
| test_stageqa | Imaging | `tests/unit/test_stageqa.py` |
| test_stale_start | Smoke | `tests/unit/test_stale_start.py` |
| test_storage_backends | Core store & flow | `tests/unit/test_storage_backends.py` |
| test_store_concurrency | Core store & flow | `tests/unit/test_store_concurrency.py` |
| test_store_flow | Core store & flow | `tests/unit/test_store_flow.py` |
| test_story_scene | Game data | `tests/unit/test_story_scene.py` |
| test_streams | Game data | `tests/unit/test_streams.py` |
| test_streams_pipeline | Game data | `tests/unit/test_streams_pipeline.py` |
| test_stripgrid | Imaging | `tests/unit/test_stripgrid.py` |
| test_studio | Studio | `tests/unit/test_studio.py` |
| test_studio_liveness | Studio | `tests/unit/test_studio_liveness.py` |
| test_studio_running_lock | Studio | `tests/unit/test_studio_running_lock.py` |
| test_studio_use_gating | Studio | `tests/unit/test_studio_use_gating.py` |
| test_stylegate | Imaging | `tests/unit/test_stylegate.py` |
| test_subject_references | Core store & flow | `tests/unit/test_subject_references.py` |
| test_subject_travel | Game data | `tests/unit/test_subject_travel.py` |
| test_telemetry | Package shell | `tests/unit/test_telemetry.py` |
| test_temp_trees | no row — it proves the test suite's own temp-tree reaper (tests/helpers.py); test support, claimed by no row under #590 | `tests/unit/test_temp_trees.py` |
| test_tile_seam | ComfyUI client | `tests/unit/test_tile_seam.py` |
| test_train | Game data | `tests/unit/test_train.py` |
| test_treatments | Style + Imaging + Studio | `tests/unit/test_treatments.py` |
| test_triage_page | Repo tooling | `tests/unit/test_triage_page.py` |
| test_trigger_evals | MCP server | `tests/unit/test_trigger_evals.py` |
| test_tune | Drivers | `tests/unit/test_tune.py` |
| test_tuningcorpus | Smoke | `tests/unit/test_tuningcorpus.py` |
| test_tween | Imaging | `tests/unit/test_tween.py` |
| test_typedrift | Core store & flow | `tests/unit/test_typedrift.py` |
| test_typeset | Style + MCP server | `tests/unit/test_typeset.py` |
| test_uses | Config & host | `tests/unit/test_uses.py` |
| test_verb_registration | Repo tooling | `tests/unit/test_verb_registration.py` |
| test_video_batch | Package shell | `tests/unit/test_video_batch.py` |
| test_video_ingest | Package shell | `tests/unit/test_video_ingest.py` |
| test_views | Drivers | `tests/unit/test_views.py` |
| test_voice_block | Package shell | `tests/unit/test_voice_block.py` |
| test_voice_embed | Package shell | `tests/unit/test_voice_embed.py` |
| test_voicecal | Package shell | `tests/unit/test_voicecal.py` |
| test_vram | Repo tooling | `tests/unit/test_vram.py` |
| test_wfc | Imaging | `tests/unit/test_wfc.py` |
| test_workflow_pairs | ComfyUI client | `tests/unit/test_workflow_pairs.py` |
| test_workflow_variants | ComfyUI client | `tests/unit/test_workflow_variants.py` |

## Guards (tools/check_pr.py's guards phase)

| Suite | Row it proves | The suite's files |
| --- | --- | --- |
| app_bundle | Repo tooling | `tools/app_bundle_check.py` |
| cli_doc | Repo tooling | `tools/cli_doc.py` |
| code_map | the code-map itself — its verdict judges every row's claims in design/code-map-rows.md | design/code-map-rows.md, read by the carried code-map check |
| dd_check | Core store & flow | `depthdriver/core/check.py, over tests/fixtures/minigame` |
| declared_deps | Repo tooling | `tools/declared_extras.py` |
| docs | Repo tooling | `tools/docs_check.py` |
| fingerprint_records | Repo tooling | `tools/fingerprint_records.py` |
| floor | Repo tooling | `tools/floor_check.py` |
| fresh_init | CLI + Core store & flow | tools/check_pr.py's chain: dd init, then dd check and build-list on the fresh game |
| front_door | Repo tooling | `tools/front_door_check.py` |
| game_list | Core store & flow | `depthdriver/buildlist/__init__.py` |
| index_doc | Repo tooling | `tools/index_doc.py` |
| layers | Repo tooling | `tools/layer_check.py` |
| mcp_doc | Repo tooling | `tools/mcp_doc.py` |
| meshset | Repo tooling | `tools/meshset_check.py` |
| profiles | Core store & flow | `depthdriver/hwprofiles/__init__.py` |
| release | Repo tooling | `tools/release_check.py` |
| roadmap | Repo tooling | `tools/roadmap_check.py` |
| showcase | Repo tooling | `tools/build_showcase.py` |
| verb_registration | Repo tooling | `tools/verb_registration.py` |
| vram | Repo tooling | `tools/vram_check.py` |
| wheel | the whole tree — it proves the built wheel installs and the package answers whole, every row at once | tools/check_pr.py's wheel build + install smoke |

## E2E suites (tests/e2e)

| Suite | Row it proves | The suite's files |
| --- | --- | --- |
| e2e minigame walks | Studio | `tests/e2e/e2e.py` (the studio's phone surfaces in practice mode, over the fake game) |
| e2e starter walks | Studio + CLI | `tests/e2e/e2e.py` (the same walks over a fresh starter from dd init; the scaffold half is the CLI's) |
| e2e demo click-through | Studio | `tests/e2e/pages_demo.py` (the served demo's click-through: Home, a subject, a Generate job to completion, Coverage, Verify, a feedback report) |

## Standalone suites

| Suite | Row it proves | The suite's files |
| --- | --- | --- |
| smoke suite | Smoke | `depthdriver/smoke/` (the case-catalog run; its CPU-only selection is the nightly's smoke-cpu job) |
| bench suite | Bench | `depthdriver/bench/suite.py` |
| golden suite | Golden live runs | `depthdriver/golden/suite.py` |
| sizes suite | Sizes | `depthdriver/sizes/suite.py` |
| probe suite | Repo tooling | `tools/probes.py` |
| platform sweep | Repo tooling | `design/platform_cases.yaml`, `tests/platform_checks.py` (the on-demand cross-platform sweep; the unit modules it lists run there and leave the per-PR selection) |
