# Test righting course — DepthDriver staging (the repo's driving record)

Homed in the DepthDriver repo 2026-12-27 under DD #3014, from the DepthDriver desk's goal workspace, where this staging was authored on 2026-12-26. This file is the course's driving record — the read the feed's course 1 (GameRight #2249) opens with. The text below stands as authored; nothing in it was re-derived for the homing.

One statement corrected on the record, not in silence: the opening condition the text names — Grok Bot's last GameRight PR (#2004) landing — stands discharged (GR #2004 landed; the Build seat stands on course 1), so the course is open. The drift figures bind the anchor tree they name (origin/main `50d170d4`) as authored.

---

# Test righting course — DepthDriver staging

Derived 2026-12-26 from DD #2661's firing record (anchor `6ffc805f`; the record's summary comment 7973879189 and per-test table, comments 7973881229–7973886675), against the standing tree at origin/main `50d170d4`. A preparation act: nothing here is cut; the course opens when Grok Bot's last GameRight PR (#2004) lands.

## The derivation

The record's table lists 5,085 file+name keys; resolved against the anchor tree, the keys stand as the record's 5,097 occurrences (nine keys stand under two or three classes of one file, adding twelve occurrences; every key assigned, none unassigned). Classes reconcile exactly with the record's cross-tab: (a) fired, true catch **139** · (b) fired, environmental/flake only **287** (272 inside mass-failure runs, 15 whose following fix touched only the test file) · (c) never fired **4,671**.

**Family** = a test module; within a module, the class-group is the sub-family the table breaks out. 197 module families; 982 class-groups. The never-fired population below counts occurrences.

**Drift, anchor → origin/main `50d170d4`:** repo-wide under `tests/`, the anchor counts 205 files / 5,097 test methods by ast walk — the count reproduces the record's population exactly — and origin/main counts 221 files / 5,663 methods: **+566 net** since the anchor. Of the growth, +396 stands in the record's own 197 files (now 5,493) and +170 in files new since the anchor. Inside the 197: 320 methods in class-groups new since the anchor (28 files; `test_scene_panels.py` +92 the largest), 97 names added inside standing families, 21 anchor names gone, no class-group gone whole; 35 of 982 class-groups drifted at all, 24 of 197 modules. The record's verdicts bind the anchor population; everything grown since the anchor stands outside them and carries no firing verdict either way.

## Course order

Per the righting course (research report §5, re-priced against the Author's 0.2:1 target): mutation samples first, then the classified-and-never-fired families, then the remaining never-fired families largest first. Class (a) — the 139 with a catch record — is untouchable by any cut derivation and appears in the table only as context.

### 1. Mutation-sample candidates (DepthDriver's half of the research course's step 2)

- **tests/unit/test_smoke.py** — 542 never-fired of 578 occurrences; 36 true catches. The largest suite in the repo; sampled first.
- **tests/unit/test_studio.py** — 114 never-fired of 363; 30 true catches; 219 of the house's 272 mass-failure firings stand here (see the review list). The heaviest scaffolding ratio sampled by the research.
  (The research course's third named suite, GameRight's signaling-fit, is GameRight's half and stands in GameRight's staging, not this one.)

### 2. The classified-and-never-fired families — the record's 384 (keys)

The ledger's own candidate ground: families classified by the census builds but never individually justified, and never fired. C-n = the never-derived tier (133 keys); C-h = the headline tier's unnamed remainders (251 keys). By module, largest first (keys):

- tests/unit/test_baseline_pawl.py — 41 classified never-fired (C-h 41, C-n 0); module never-fired total 42 occurrences
- tests/unit/test_pre_pr_gate.py — 33 classified never-fired (C-h 33, C-n 0); module never-fired total 33 occurrences
- tests/unit/test_front_door_check.py — 29 classified never-fired (C-h 29, C-n 0); module never-fired total 29 occurrences
- tests/unit/test_storage_backends.py — 29 classified never-fired (C-h 0, C-n 29); module never-fired total 29 occurrences
- tests/unit/test_docs_check.py — 28 classified never-fired (C-h 28, C-n 0); module never-fired total 28 occurrences
- tests/unit/test_golden.py — 26 classified never-fired (C-h 0, C-n 26); module never-fired total 26 occurrences
- tests/unit/test_check_pr.py — 23 classified never-fired (C-h 23, C-n 0); module never-fired total 28 occurrences
- tests/unit/test_baseline_growth.py — 17 classified never-fired (C-h 0, C-n 17); module never-fired total 17 occurrences
- tests/unit/test_roadmap_check.py — 17 classified never-fired (C-h 17, C-n 0); module never-fired total 17 occurrences
- tests/unit/test_env_check.py — 16 classified never-fired (C-h 16, C-n 0); module never-fired total 16 occurrences
- tests/unit/test_migrations.py — 16 classified never-fired (C-h 0, C-n 16); module never-fired total 17 occurrences
- tests/unit/test_release_check.py — 13 classified never-fired (C-h 13, C-n 0); module never-fired total 13 occurrences
- tests/unit/test_store_concurrency.py — 13 classified never-fired (C-h 0, C-n 13); module never-fired total 13 occurrences
- tests/unit/test_referential.py — 12 classified never-fired (C-h 0, C-n 12); module never-fired total 12 occurrences
- tests/unit/test_resolve_generated.py — 11 classified never-fired (C-h 0, C-n 11); module never-fired total 12 occurrences
- tests/unit/test_lora.py — 8 classified never-fired (C-h 8, C-n 0); module never-fired total 8 occurrences
- tests/unit/test_panel_packets.py — 8 classified never-fired (C-h 8, C-n 0); module never-fired total 8 occurrences
- tests/unit/test_tuningcorpus.py — 8 classified never-fired (C-h 8, C-n 0); module never-fired total 8 occurrences
- tests/unit/test_baseline_gr_check.py — 7 classified never-fired (C-h 0, C-n 7); module never-fired total 7 occurrences
- tests/unit/test_probes.py — 7 classified never-fired (C-h 7, C-n 0); module never-fired total 8 occurrences
- tests/unit/test_export_targets.py — 5 classified never-fired (C-h 5, C-n 0); module never-fired total 6 occurrences
- tests/unit/test_train.py — 5 classified never-fired (C-h 5, C-n 0); module never-fired total 5 occurrences
- tests/unit/test_data_sheetcheck.py — 4 classified never-fired (C-h 4, C-n 0); module never-fired total 4 occurrences
- tests/unit/test_demo.py — 3 classified never-fired (C-h 3, C-n 0); module never-fired total 3 occurrences
- tests/unit/test_panel_film.py — 3 classified never-fired (C-h 3, C-n 0); module never-fired total 4 occurrences
- tests/unit/test_link_index.py — 2 classified never-fired (C-h 0, C-n 2); module never-fired total 3 occurrences

### 3. All module families by never-fired size (occurrences), largest first

The full course order within this tier is this list's order; tiers 1–2 above are taken out of it ahead of their place here.

1. tests/unit/test_smoke.py — never-fired 542 of 578 (a 36, b 0)
2. tests/unit/test_data.py — never-fired 206 of 211 (a 2, b 3)
3. tests/unit/test_data_refs.py — never-fired 138 of 142 (a 1, b 3)
4. tests/unit/test_studio.py — never-fired 114 of 363 (a 30, b 219)
5. tests/unit/test_meshset.py — never-fired 105 of 105 (a 0, b 0)
6. tests/unit/test_clip.py — never-fired 103 of 105 (a 0, b 2)
7. tests/unit/test_drivers_run.py — never-fired 86 of 99 (a 11, b 2)
8. tests/unit/test_config.py — never-fired 78 of 80 (a 1, b 1)
9. tests/unit/test_mcp.py — never-fired 75 of 83 (a 4, b 4)
10. tests/unit/test_gpu_feeder.py — never-fired 73 of 73 (a 0, b 0)
11. tests/unit/test_claims.py — never-fired 67 of 67 (a 0, b 0)
12. tests/unit/test_keyset.py — never-fired 65 of 65 (a 0, b 0)
13. tests/unit/test_mesh_corroborate.py — never-fired 60 of 61 (a 0, b 1)
14. tests/unit/test_comfy.py — never-fired 56 of 59 (a 2, b 1)
15. tests/unit/test_keyreg.py — never-fired 56 of 56 (a 0, b 0)
16. tests/unit/test_imaging.py — never-fired 55 of 57 (a 0, b 2)
17. tests/unit/test_setup.py — never-fired 53 of 58 (a 5, b 0)
18. tests/unit/test_bench.py — never-fired 47 of 47 (a 0, b 0)
19. tests/unit/test_progression.py — never-fired 45 of 45 (a 0, b 0)
20. tests/unit/test_animqa.py — never-fired 44 of 44 (a 0, b 0)
21. tests/unit/test_baseline_pawl.py — never-fired 42 of 43 (a 0, b 1)
22. tests/unit/test_dialogue_choices.py — never-fired 40 of 40 (a 0, b 0)
23. tests/unit/test_ops.py — never-fired 40 of 43 (a 0, b 3)
24. tests/unit/test_scene_decisions.py — never-fired 39 of 39 (a 0, b 0)
25. tests/unit/test_fingerprint_records.py — never-fired 36 of 36 (a 0, b 0)
26. tests/unit/test_ref_fills.py — never-fired 35 of 38 (a 3, b 0)
27. tests/unit/test_bricks.py — never-fired 33 of 35 (a 2, b 0)
28. tests/unit/test_pre_pr_gate.py — never-fired 33 of 34 (a 0, b 1)
29. tests/unit/test_scenarios.py — never-fired 33 of 33 (a 0, b 0)
30. tests/unit/test_cli.py — never-fired 32 of 38 (a 1, b 5)
31. tests/unit/test_packs.py — never-fired 32 of 32 (a 0, b 0)
32. tests/unit/test_proportion.py — never-fired 32 of 36 (a 0, b 4)
33. tests/unit/test_affected_tests.py — never-fired 30 of 34 (a 0, b 4)
34. tests/unit/test_sizes.py — never-fired 30 of 30 (a 0, b 0)
35. tests/unit/test_front_door_check.py — never-fired 29 of 29 (a 0, b 0)
36. tests/unit/test_marks.py — never-fired 29 of 34 (a 4, b 1)
37. tests/unit/test_review.py — never-fired 29 of 29 (a 0, b 0)
38. tests/unit/test_storage_backends.py — never-fired 29 of 33 (a 4, b 0)
39. tests/unit/test_check_pr.py — never-fired 28 of 28 (a 0, b 0)
40. tests/unit/test_docs_check.py — never-fired 28 of 29 (a 1, b 0)
41. tests/unit/test_tween.py — never-fired 28 of 28 (a 0, b 0)
42. tests/unit/test_nodes.py — never-fired 27 of 27 (a 0, b 0)
43. tests/unit/test_streams.py — never-fired 27 of 31 (a 0, b 4)
44. tests/unit/test_dataset.py — never-fired 26 of 26 (a 0, b 0)
45. tests/unit/test_golden.py — never-fired 26 of 27 (a 1, b 0)
46. tests/unit/test_video_ingest.py — never-fired 26 of 28 (a 0, b 2)
47. tests/unit/test_treatments.py — never-fired 25 of 25 (a 0, b 0)
48. tests/unit/test_audio_diarize.py — never-fired 24 of 24 (a 0, b 0)
49. tests/unit/test_backends.py — never-fired 24 of 24 (a 0, b 0)
50. tests/unit/test_regionpatch.py — never-fired 24 of 24 (a 0, b 0)
51. tests/unit/test_vram.py — never-fired 24 of 24 (a 0, b 0)
52. tests/unit/test_chain.py — never-fired 23 of 25 (a 2, b 0)
53. tests/unit/test_colourgate.py — never-fired 23 of 23 (a 0, b 0)
54. tests/unit/test_flatfinish.py — never-fired 23 of 23 (a 0, b 0)
55. tests/unit/test_markergate.py — never-fired 23 of 23 (a 0, b 0)
56. tests/unit/test_animate.py — never-fired 22 of 22 (a 0, b 0)
57. tests/unit/test_export_contract.py — never-fired 22 of 23 (a 1, b 0)
58. tests/unit/test_brand.py — never-fired 21 of 21 (a 0, b 0)
59. tests/unit/test_drift.py — never-fired 21 of 21 (a 0, b 0)
60. tests/unit/test_figurekey.py — never-fired 21 of 21 (a 0, b 0)
61. tests/unit/test_store_flow.py — never-fired 21 of 21 (a 0, b 0)
62. tests/unit/test_anchors.py — never-fired 19 of 19 (a 0, b 0)
63. tests/unit/test_facereg.py — never-fired 19 of 19 (a 0, b 0)
64. tests/unit/test_glyphs.py — never-fired 19 of 20 (a 1, b 0)
65. tests/unit/test_godot_testbed.py — never-fired 19 of 19 (a 0, b 0)
66. tests/unit/test_rewrite.py — never-fired 19 of 20 (a 0, b 1)
67. tests/unit/test_smoke_why.py — never-fired 19 of 20 (a 1, b 0)
68. tests/unit/test_story_scene.py — never-fired 19 of 19 (a 0, b 0)
69. tests/unit/test_streams_pipeline.py — never-fired 19 of 19 (a 0, b 0)
70. tests/unit/test_telemetry.py — never-fired 19 of 24 (a 5, b 0)
71. tests/unit/test_posevar.py — never-fired 18 of 18 (a 0, b 0)
72. tests/unit/test_profiles.py — never-fired 18 of 24 (a 3, b 3)
73. tests/unit/test_stylegate.py — never-fired 18 of 18 (a 0, b 0)
74. tests/unit/test_assemble.py — never-fired 17 of 17 (a 0, b 0)
75. tests/unit/test_baseline_growth.py — never-fired 17 of 18 (a 0, b 1)
76. tests/unit/test_grow.py — never-fired 17 of 17 (a 0, b 0)
77. tests/unit/test_mesh_review.py — never-fired 17 of 17 (a 0, b 0)
78. tests/unit/test_migrations.py — never-fired 17 of 17 (a 0, b 0)
79. tests/unit/test_rig_math.py — never-fired 17 of 17 (a 0, b 0)
80. tests/unit/test_roadmap_check.py — never-fired 17 of 17 (a 0, b 0)
81. tests/unit/test_route.py — never-fired 17 of 17 (a 0, b 0)
82. tests/unit/test_tile_seam.py — never-fired 17 of 17 (a 0, b 0)
83. tests/unit/test_tune.py — never-fired 17 of 17 (a 0, b 0)
84. tests/unit/test_body_route.py — never-fired 16 of 16 (a 0, b 0)
85. tests/unit/test_env_check.py — never-fired 16 of 16 (a 0, b 0)
86. tests/unit/test_guidecheck.py — never-fired 16 of 16 (a 0, b 0)
87. tests/unit/test_ingest.py — never-fired 16 of 16 (a 0, b 0)
88. tests/unit/test_material_maps.py — never-fired 16 of 16 (a 0, b 0)
89. tests/unit/test_stageqa.py — never-fired 16 of 16 (a 0, b 0)
90. tests/unit/test_voice_block.py — never-fired 16 of 16 (a 0, b 0)
91. tests/unit/test_cutout.py — never-fired 15 of 15 (a 0, b 0)
92. tests/unit/test_driverid.py — never-fired 15 of 17 (a 2, b 0)
93. tests/unit/test_genacct.py — never-fired 15 of 15 (a 0, b 0)
94. tests/unit/test_jobs.py — never-fired 15 of 15 (a 0, b 0)
95. tests/unit/test_lipsync.py — never-fired 15 of 15 (a 0, b 0)
96. tests/unit/test_studio_liveness.py — never-fired 15 of 15 (a 0, b 0)
97. tests/unit/test_filters_wang.py — never-fired 14 of 19 (a 0, b 5)
98. tests/unit/test_host_schema.py — never-fired 14 of 18 (a 4, b 0)
99. tests/unit/test_mesh_driver.py — never-fired 14 of 14 (a 0, b 0)
100. tests/unit/test_propset.py — never-fired 14 of 14 (a 0, b 0)
101. tests/unit/test_subject_travel.py — never-fired 14 of 14 (a 0, b 0)
102. tests/unit/test_voice_embed.py — never-fired 14 of 16 (a 0, b 2)
103. tests/unit/test_workflow_variants.py — never-fired 14 of 16 (a 2, b 0)
104. tests/unit/test_audio_ingest.py — never-fired 13 of 13 (a 0, b 0)
105. tests/unit/test_grid_recovery.py — never-fired 13 of 13 (a 0, b 0)
106. tests/unit/test_look.py — never-fired 13 of 13 (a 0, b 0)
107. tests/unit/test_message_scan.py — never-fired 13 of 13 (a 0, b 0)
108. tests/unit/test_recolour.py — never-fired 13 of 13 (a 0, b 0)
109. tests/unit/test_release_check.py — never-fired 13 of 15 (a 0, b 2)
110. tests/unit/test_run_batching.py — never-fired 13 of 13 (a 0, b 0)
111. tests/unit/test_scene_panels.py — never-fired 13 of 13 (a 0, b 0)
112. tests/unit/test_store_concurrency.py — never-fired 13 of 13 (a 0, b 0)
113. tests/unit/test_stripgrid.py — never-fired 13 of 13 (a 0, b 0)
114. tests/unit/test_triage_page.py — never-fired 13 of 13 (a 0, b 0)
115. tests/unit/test_wfc.py — never-fired 13 of 16 (a 0, b 3)
116. tests/unit/test_coupling.py — never-fired 12 of 12 (a 0, b 0)
117. tests/unit/test_dialog.py — never-fired 12 of 12 (a 0, b 0)
118. tests/unit/test_godot_trial.py — never-fired 12 of 12 (a 0, b 0)
119. tests/unit/test_imaging_mask.py — never-fired 12 of 12 (a 0, b 0)
120. tests/unit/test_notproven.py — never-fired 12 of 12 (a 0, b 0)
121. tests/unit/test_referential.py — never-fired 12 of 12 (a 0, b 0)
122. tests/unit/test_resolve_generated.py — never-fired 12 of 12 (a 0, b 0)
123. tests/unit/test_rig_driver.py — never-fired 12 of 13 (a 1, b 0)
124. tests/unit/test_sequence.py — never-fired 12 of 13 (a 0, b 1)
125. tests/unit/test_building_views.py — never-fired 11 of 14 (a 3, b 0)
126. tests/unit/test_normal_map.py — never-fired 11 of 11 (a 0, b 0)
127. tests/unit/test_notation.py — never-fired 11 of 11 (a 0, b 0)
128. tests/unit/test_ocr.py — never-fired 11 of 11 (a 0, b 0)
129. tests/unit/test_smear.py — never-fired 11 of 11 (a 0, b 0)
130. tests/unit/test_workflow_pairs.py — never-fired 11 of 11 (a 0, b 0)
131. tests/unit/test_census.py — never-fired 10 of 10 (a 0, b 0)
132. tests/unit/test_judgeid.py — never-fired 10 of 10 (a 0, b 0)
133. tests/unit/test_seam_proof.py — never-fired 10 of 12 (a 0, b 2)
134. tests/unit/test_app_bundle_check.py — never-fired 9 of 9 (a 0, b 0)
135. tests/unit/test_build_app.py — never-fired 9 of 9 (a 0, b 0)
136. tests/unit/test_catalog_forms.py — never-fired 9 of 9 (a 0, b 0)
137. tests/unit/test_changelog.py — never-fired 9 of 9 (a 0, b 0)
138. tests/unit/test_export_staleness.py — never-fired 9 of 9 (a 0, b 0)
139. tests/unit/test_find_flagged.py — never-fired 9 of 9 (a 0, b 0)
140. tests/unit/test_floor_check.py — never-fired 9 of 9 (a 0, b 0)
141. tests/unit/test_geometric_judges.py — never-fired 9 of 9 (a 0, b 0)
142. tests/unit/test_marching.py — never-fired 9 of 9 (a 0, b 0)
143. tests/unit/test_mesh.py — never-fired 9 of 10 (a 0, b 1)
144. tests/unit/test_mesh_judging_bound.py — never-fired 9 of 11 (a 0, b 2)
145. tests/unit/test_audio_batch.py — never-fired 8 of 8 (a 0, b 0)
146. tests/unit/test_audio_transcribe.py — never-fired 8 of 8 (a 0, b 0)
147. tests/unit/test_export_many.py — never-fired 8 of 8 (a 0, b 0)
148. tests/unit/test_hardware.py — never-fired 8 of 8 (a 0, b 0)
149. tests/unit/test_lora.py — never-fired 8 of 8 (a 0, b 0)
150. tests/unit/test_panel_packets.py — never-fired 8 of 9 (a 1, b 0)
151. tests/unit/test_pose_variants.py — never-fired 8 of 8 (a 0, b 0)
152. tests/unit/test_probes.py — never-fired 8 of 8 (a 0, b 0)
153. tests/unit/test_showcase.py — never-fired 8 of 9 (a 1, b 0)
154. tests/unit/test_subject_references.py — never-fired 8 of 8 (a 0, b 0)
155. tests/unit/test_tuningcorpus.py — never-fired 8 of 8 (a 0, b 0)
156. tests/unit/test_verb_registration.py — never-fired 8 of 9 (a 1, b 0)
157. tests/unit/test_voicecal.py — never-fired 8 of 8 (a 0, b 0)
158. tests/unit/test_baseline_gr_check.py — never-fired 7 of 7 (a 0, b 0)
159. tests/unit/test_compat.py — never-fired 7 of 7 (a 0, b 0)
160. tests/unit/test_mesh_preview.py — never-fired 7 of 7 (a 0, b 0)
161. tests/unit/test_pictures_registry.py — never-fired 7 of 7 (a 0, b 0)
162. tests/unit/test_post_ops.py — never-fired 7 of 7 (a 0, b 0)
163. tests/unit/test_repeated_work.py — never-fired 7 of 7 (a 0, b 0)
164. tests/unit/test_smoke_keptrun.py — never-fired 7 of 7 (a 0, b 0)
165. (the tag-suggestions test module — retired with its feature, issue #3139; never-fired 7 of 7 at the anchor, not re-counted)
166. tests/unit/test_video_batch.py — never-fired 7 of 7 (a 0, b 0)
167. tests/unit/test_views.py — never-fired 7 of 7 (a 0, b 0)
168. tests/unit/test_agent_tune.py — never-fired 6 of 6 (a 0, b 0)
169. tests/unit/test_biome_generate.py — never-fired 6 of 6 (a 0, b 0)
170. tests/unit/test_check_single_pass.py — never-fired 6 of 6 (a 0, b 0)
171. tests/unit/test_export_godot.py — never-fired 6 of 6 (a 0, b 0)
172. tests/unit/test_export_targets.py — never-fired 6 of 6 (a 0, b 0)
173. tests/unit/test_img_colour_args.py — never-fired 6 of 6 (a 0, b 0)
174. tests/unit/test_practice_shapes.py — never-fired 6 of 6 (a 0, b 0)
175. tests/unit/test_preview_run.py — never-fired 6 of 6 (a 0, b 0)
176. tests/unit/test_temp_trees.py — never-fired 6 of 6 (a 0, b 0)
177. tests/unit/test_keycal.py — never-fired 5 of 5 (a 0, b 0)
178. tests/unit/test_sheet.py — never-fired 5 of 5 (a 0, b 0)
179. tests/unit/test_smoke_categories.py — never-fired 5 of 5 (a 0, b 0)
180. tests/unit/test_train.py — never-fired 5 of 5 (a 0, b 0)
181. tests/unit/test_data_sheetcheck.py — never-fired 4 of 4 (a 0, b 0)
182. tests/unit/test_game_data_examples.py — never-fired 4 of 4 (a 0, b 0)
183. tests/unit/test_mcp_service.py — never-fired 4 of 4 (a 0, b 0)
184. tests/unit/test_panel_film.py — never-fired 4 of 4 (a 0, b 0)
185. tests/unit/test_smoke_artifacts.py — never-fired 4 of 4 (a 0, b 0)
186. tests/unit/test_smoke_freshderive.py — never-fired 4 of 4 (a 0, b 0)
187. tests/unit/test_demo.py — never-fired 3 of 3 (a 0, b 0)
188. tests/unit/test_link_index.py — never-fired 3 of 3 (a 0, b 0)
189. tests/unit/test_rig_stage.py — never-fired 3 of 3 (a 0, b 0)
190. tests/unit/test_screen_scan.py — never-fired 2 of 2 (a 0, b 0)
191. tests/unit/test_trigger_evals.py — never-fired 2 of 4 (a 2, b 0)
192. tests/unit/test_destinations.py — never-fired 1 of 1 (a 0, b 0)
193. tests/unit/test_item_view.py — never-fired 1 of 1 (a 0, b 0)
194. tests/unit/test_schema_ids.py — never-fired 1 of 1 (a 0, b 0)
195. tests/unit/test_stale_start.py — never-fired 1 of 1 (a 0, b 0)
196. tests/unit/test_index_doc.py — never-fired 0 of 1 (a 0, b 1)
197. tests/unit/test_practice_actions.py — never-fired 0 of 1 (a 1, b 0)

## The review list — class (b), environmental/flake only: 287 occurrences

**Not the cut list.** These tests fired, but only inside mass-failure runs (272) or with a following fix that touched only the test file (15). They stand for review — what they prove, if anything, is a judgement the firing record cannot make — ahead of any family decision that touches them. By module, largest first:

- tests/unit/test_studio.py — b 219 (infra 219, test-defect 0); never-fired 114, true catches 30
- tests/unit/test_cli.py — b 5 (infra 5, test-defect 0); never-fired 32, true catches 1
- tests/unit/test_filters_wang.py — b 5 (infra 5, test-defect 0); never-fired 14, true catches 0
- tests/unit/test_affected_tests.py — b 4 (infra 0, test-defect 4); never-fired 30, true catches 0
- tests/unit/test_mcp.py — b 4 (infra 4, test-defect 0); never-fired 75, true catches 4
- tests/unit/test_proportion.py — b 4 (infra 0, test-defect 4); never-fired 32, true catches 0
- tests/unit/test_streams.py — b 4 (infra 4, test-defect 0); never-fired 27, true catches 0
- tests/unit/test_data.py — b 3 (infra 3, test-defect 0); never-fired 206, true catches 2
- tests/unit/test_data_refs.py — b 3 (infra 3, test-defect 0); never-fired 138, true catches 1
- tests/unit/test_ops.py — b 3 (infra 3, test-defect 0); never-fired 40, true catches 0
- tests/unit/test_profiles.py — b 3 (infra 3, test-defect 0); never-fired 18, true catches 3
- tests/unit/test_wfc.py — b 3 (infra 3, test-defect 0); never-fired 13, true catches 0
- tests/unit/test_clip.py — b 2 (infra 2, test-defect 0); never-fired 103, true catches 0
- tests/unit/test_drivers_run.py — b 2 (infra 2, test-defect 0); never-fired 86, true catches 11
- tests/unit/test_imaging.py — b 2 (infra 2, test-defect 0); never-fired 55, true catches 0
- tests/unit/test_mesh_judging_bound.py — b 2 (infra 0, test-defect 2); never-fired 9, true catches 0
- tests/unit/test_release_check.py — b 2 (infra 1, test-defect 1); never-fired 13, true catches 0
- tests/unit/test_seam_proof.py — b 2 (infra 2, test-defect 0); never-fired 10, true catches 0
- tests/unit/test_video_ingest.py — b 2 (infra 2, test-defect 0); never-fired 26, true catches 0
- tests/unit/test_voice_embed.py — b 2 (infra 2, test-defect 0); never-fired 14, true catches 0
- tests/unit/test_baseline_growth.py — b 1 (infra 0, test-defect 1); never-fired 17, true catches 0
- tests/unit/test_baseline_pawl.py — b 1 (infra 0, test-defect 1); never-fired 42, true catches 0
- tests/unit/test_comfy.py — b 1 (infra 1, test-defect 0); never-fired 56, true catches 2
- tests/unit/test_config.py — b 1 (infra 1, test-defect 0); never-fired 78, true catches 1
- tests/unit/test_index_doc.py — b 1 (infra 0, test-defect 1); never-fired 0, true catches 0
- tests/unit/test_marks.py — b 1 (infra 1, test-defect 0); never-fired 29, true catches 4
- tests/unit/test_mesh.py — b 1 (infra 1, test-defect 0); never-fired 9, true catches 0
- tests/unit/test_mesh_corroborate.py — b 1 (infra 0, test-defect 1); never-fired 60, true catches 0
- tests/unit/test_pre_pr_gate.py — b 1 (infra 1, test-defect 0); never-fired 33, true catches 0
- tests/unit/test_rewrite.py — b 1 (infra 1, test-defect 0); never-fired 19, true catches 0
- tests/unit/test_sequence.py — b 1 (infra 1, test-defect 0); never-fired 12, true catches 0

## Full per-family table

Per module: totals (occurrences at the anchor), the module's stated purpose, its drift. Per class-group: size (anchor occurrences), never-fired count, purpose (from its docstring where one stands; the source is marked where the purpose is read from a name), drift against origin/main.

### tests/unit/test_smoke.py
Never-fired 542 of 578 occurrences (a 36, b/infra 0, b/test-defect 0). Purpose: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift within standing families: +4 added, −17 gone.

- **ReviewTests** — 120 tests, never-fired 119 (a 1, b 0). Judges: The VL review follow-up, offline: the template assembled with and without its reference section, the reply parsing (clean, messy, unparseable), the owed-ness rules, and… Drift: +1 added, −9 gone.
- **RunnerFakeTests** — 71 tests, never-fired 66 (a 5, b 0). Judges: Whole cases through the runner against the fake: the ledger gains real entries, VRAM is recorded from the poll, and the founding path — the tile action — passes on a… Drift: unchanged since the anchor.
- **WatchTests** — 52 tests, never-fired 50 (a 2, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **VerdictTests** — 49 tests, never-fired 47 (a 2, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **NotesTests** — 35 tests, never-fired 35 (a 0, b 0). Judges: Smoke notes: a person's comments and flags on smoke results. Drift: unchanged since the anchor.
- **LockTests** — 25 tests, never-fired 25 (a 0, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **DerivationTests** — 18 tests, never-fired 17 (a 1, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: +2 added, −8 gone.
- **LedgerCoverageTests** — 20 tests, never-fired 16 (a 4, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **SpecimenMeterTests** — 13 tests, never-fired 13 (a 0, b 0). Judges: Issue #2348: the VL meter. Drift: unchanged since the anchor.
- **TerritoryCaseTests** — 19 tests, never-fired 13 (a 6, b 0). Judges: Territory cases (issue #353): an action may carry further cases on other types and steps, with ids of their own — `action:<name>@<type>/<step>` — beside the action's own… Drift: +1 added.
- **FingerprintPrincipleTests** — 22 tests, never-fired 13 (a 9, b 0). Judges: The staleness principle, pinned component by component (issue #344): a case goes stale exactly when what it tests changed. Drift: unchanged since the anchor.
- **ArtifactTests** — 12 tests, never-fired 12 (a 0, b 0). Judges: The kept store's retention rule: latest is replaced by every run that made something; a failing run's outputs are kept until a pass supersedes them; a run that made… Drift: unchanged since the anchor.
- **MediaTests** — 12 tests, never-fired 12 (a 0, b 0). Judges: The pictures the review step makes of non-picture results (the smoke media module): clay renders of a known body, the frame-diff sampler's picking, the drawn sound of a… Drift: unchanged since the anchor.
- **OpCaseTests** — 10 tests, never-fired 10 (a 0, b 0). Judges: The op cases (gap audit 2, issues #443-#449): the layout bricks and the marching-squares step had no case, and case identity could not name an op. Drift: unchanged since the anchor.
- **ProofDivisionTests** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #1069: every case carries a derived division of proof — which axes its deterministic judge certifies, which rest on the VL review, and which rest on nothing — so a… Drift: unchanged since the anchor.
- **SetupBlockedTests** — 9 tests, never-fired 9 (a 0, b 0). Judges: Issue #1753: a setup failure — a model the server cannot see, a node pack that is not installed, the server gone, an optional extra missing — records `blocked` with a… Drift: unchanged since the anchor.
- **CheckoutStateTests** — 9 tests, never-fired 9 (a 0, b 0). Judges: Issue #1116: the currency probe, against real git fixtures. Drift: unchanged since the anchor.
- **CommandCaseTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: export-dataset had no smoke reach at any level (issue #1080). Drift: unchanged since the anchor.
- **DocumentedSkipTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #2043: the documented-issue skip. Drift: unchanged since the anchor.
- **CheckoutHeadTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: The code-currency probe and the re-exec, against real git. Drift: unchanged since the anchor.
- **CheckoutAdvanceTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #2022: the watch's own fast-forward, against real git. Drift: unchanged since the anchor.
- **LedgerForwardCompatTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Forward-compatible ledger reads (issue #1517): the watcher advances on its own clock, a deployed reader on a human's, so a schema addition lands in the ledger before an… Drift: unchanged since the anchor.
- **PictureOpCaseTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The picture op cases (issue #1078): Cutter's smoke-case audit found seventeen built-in ops no workflow, action or case reached — every reach a manual tool surface no… Drift: unchanged since the anchor.
- **LedgerReviewWriteTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The ledger's review writes (issue #941): record_review and record_review_error are the ledger's own entry points — the review path delegates to them — and both guard on… Drift: unchanged since the anchor.
- **TimeoutCancelTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1872: a job that hit its timeout was abandoned, never cancelled — it kept its model family and the one-job slot, refused the next case's job with a 409 that… Drift: unchanged since the anchor.
- **ScheduleTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **CaselessWaveTests** — 7 tests, never-fired 4 (a 3, b 0). Judges: Issue #391: the coverage audit's gaps 2 and 4. Drift: unchanged since the anchor.
- **SelectTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The live smoke system, offline: case derivation from the catalogs, the verdicts (including the founding failure — a saturation-0 picture must fail), the ledger,… Drift: unchanged since the anchor.
- **CliGateTests** — 5 tests, never-fired 2 (a 3, b 0). Judges: The dd smoke CLI's gates (issues #1756, #1758, #1759): what it refuses, in plain words, before anything runs — and what it no longer refuses. Drift: unchanged since the anchor.
- **GuardTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The yield guard's safety rule, without a whole case around it. Drift: unchanged since the anchor.
- **ReviewerReliabilityTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: The reliability readout's settlement buckets (issue #2340, iteration 4): a direction-contradiction settlement counts in its own bucket — raised but in no bucket would… Drift: unchanged since the anchor.

### tests/unit/test_data.py
Never-fired 206 of 211 occurrences (a 2, b/infra 3, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +4 added, −0 gone.

- **DataLayer** — 39 tests, never-fired 39 (a 0, b 0). Judges: Tests over data layer (no docstring; from the class name). Drift: +4 added.
- **PairRecords** — 15 tests, never-fired 15 (a 0, b 0). Judges: Pair records (relation-model extension slice 1, #838; design §1): checked statements about a pair of subjects that are NOT links. Drift: unchanged since the anchor.
- **MirroredLinks** — 13 tests, never-fired 13 (a 0, b 0). Judges: Records written before the data layer hold mirrored link copies: saving a subject copied each link onto the other record. Drift: unchanged since the anchor.
- **KindEndpoints** — 12 tests, never-fired 12 (a 0, b 0). Judges: The kind-endpoint and participation qualifiers (relation-model extension slice 4, #841; design §4): an end of a link may name a kind rather than the individual, and a… Drift: unchanged since the anchor.
- **UpdateLink** — 11 tests, never-fired 11 (a 0, b 0). Judges: A stored link's values are corrected in place (issue #828): `add_link` refuses different values on an existing link by design, and no surface exposed even the remove… Drift: unchanged since the anchor.
- **AboutQualifier** — 10 tests, never-fired 10 (a 0, b 0). Judges: The `about` qualifier (relation-model extension slice 2, #839; design §2): a link may name a third subject it is about — its subject matter, never an end of it. Drift: unchanged since the anchor.
- **ProjectIdentity** — 10 tests, never-fired 10 (a 0, b 0). Judges: #1244: a record states its project; resolving a name binds within the caller's project or names the crossing — never silently. Drift: unchanged since the anchor.
- **PhasedLinks** — 10 tests, never-fired 10 (a 0, b 0). Judges: The `phase` qualifier (relation-model extension slice 3, #840; design §3): a pair whose state changed over time stores one link per phase — each an ordinary link with… Drift: unchanged since the anchor.
- **SymmetricRelations** — 10 tests, never-fired 10 (a 0, b 0). Judges: A symmetric relation (its inverse is itself — the minigame's `related`, lore to lore) is the one link from both sides: adding it from the other side stores no second… Drift: unchanged since the anchor.
- **PropGrammar** — 9 tests, never-fired 9 (a 0, b 0). Judges: The object-form prop declaration (relation-model slice 2, #773; design §3.2): a choice kind with a declared list of values, `many` (the value is a list of the kind) and… Drift: unchanged since the anchor.
- **LinkedFlagAttribution** — 9 tests, never-fired 9 (a 0, b 0). Judges: Issue #1248: in a multi-agent session every editor's changes flag the same linked records, so an unattributed "Might need a look" flag reads as noise on records the… Drift: unchanged since the anchor.
- **StoredLinkSweep** — 9 tests, never-fired 9 (a 0, b 0). Judges: The `dd check` stored-link sweep (relation-model slice 3, #774; design §4): reads never re-check a stored link, so a declaration narrowed after the fact — a type… Drift: unchanged since the anchor.
- **FindLinks** — 8 tests, never-fired 8 (a 0, b 0). Judges: Whole-game link queries (relation-model slice 4, #775; design §3.4): `find_links` in the data layer, wrapped by `dd data links` and the MCP `links` tool the way `graph`… Drift: unchanged since the anchor.
- **PropDeclarations** — 7 tests, never-fired 7 (a 0, b 0). Judges: Malformed object-form declarations refuse at load, in plain words. Drift: unchanged since the anchor.
- **LinkedReviewFlags** — 7 tests, never-fired 6 (a 0, b 1). Judges: The per-type opt-in (game-data.md §3.6): a description or lore change through the data layer marks linked subjects "Might need a look" only when the changed subject's… Drift: unchanged since the anchor.
- **DataExport** — 6 tests, never-fired 5 (a 0, b 1). Judges: `dd data export`: the game's data as one generated file the game loads. Drift: unchanged since the anchor.
- **ProjectFixedId** — 4 tests, never-fired 4 (a 0, b 0). Judges: #1959: the identity a record is stamped with is the project's fixed id, written once at setup — renaming the project (its display name in the config) moves no record's… Drift: unchanged since the anchor.
- **ChainEditsThroughData** — 5 tests, never-fired 4 (a 0, b 1). Judges: `dd data set ... chain.edits`: a subject's step changes through the data layer. Drift: unchanged since the anchor.
- **LinkedFlagSurfaceAnswers** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1919: the flags are attributed correctly on every surface, but only the CLI with an explicit --by marked the answer's own flags `mine` — the Studio answers passed… Drift: unchanged since the anchor.
- **IndexLookups** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1962: name, tag and type lookups answer from the index — the name compared on the index row, the tag from the backend's tag index — and load only the records they… Drift: unchanged since the anchor.
- **KindAcceptance** — 2 tests, never-fired 2 (a 0, b 0). Judges: The design's §4.4/§4.5 acceptance on a starter-shaped game with this repo's neutral stand-in names: a beast whose kind ambushed a sibling in part — never the beast alone… Drift: unchanged since the anchor.
- **AboutAcceptance** — 2 tests, never-fired 2 (a 0, b 0). Judges: The design's §2.4 acceptance, on a starter-shaped game with this repo's neutral stand-in names: a commander's order to a courier about a captive, and two reporters to… Drift: unchanged since the anchor.
- **DataCliReadParity** — 3 tests, never-fired 2 (a 1, b 0). Judges: The CLI read presents the same record the MCP read returns (#736): facets, every step's section data, prompts and links in the plain read, and the stream `exclude`… Drift: unchanged since the anchor.
- **SetFieldsSingleSave** — 2 tests, never-fired 1 (a 1, b 0). Judges: Issue #1964: a `set_fields` batch applies every item to one in-memory copy and saves once — one record write and one change row for the whole batch — and a batch refused… Drift: unchanged since the anchor.
- **DataApi** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over data api (no docstring; from the class name). Drift: unchanged since the anchor.
- **PhaseAcceptance** — 1 tests, never-fired 1 (a 0, b 0). Judges: The design's §3.4 acceptance on a starter-shaped game with this repo's neutral stand-in names: a herald who first guarded the captain, then was dispatched by her — and… Drift: unchanged since the anchor.

### tests/unit/test_data_refs.py
Never-fired 138 of 142 occurrences (a 1, b/infra 3, b/test-defect 0). Purpose: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift within standing families: unchanged.

- **VideoConsumption** — 19 tests, never-fired 19 (a 0, b 0). Judges: Issue #1213, stage 2 of the fix: the consumption path. Drift: unchanged since the anchor.
- **Verbs** — 16 tests, never-fired 16 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **Signatures** — 12 tests, never-fired 12 (a 0, b 0). Judges: #1215, under Vira's ruling: "Core enum plus free-form signatures." The expressions family's slots stay the closed core, checked as before; a subject's declared… Drift: unchanged since the anchor.
- **DesignChanges** — 11 tests, never-fired 11 (a 0, b 0). Judges: Issue #1100: a design change on an established subject propagates. Drift: unchanged since the anchor.
- **VideoPool** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #1213: pools accepted pictures only, so a subject's motion references — an idle loop, a walk cycle — had no pool home: the file sat loose in the subject folder,… Drift: unchanged since the anchor.
- **Associations** — 12 tests, never-fired 9 (a 0, b 3). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **Sweep** — 8 tests, never-fired 8 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **FamilyDeclarations** — 7 tests, never-fired 7 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **CellCatalog** — 5 tests, never-fired 5 (a 0, b 0). Judges: Bulk ingest from a harvested cell catalog (issue #1246): the cells file through add_ref, the report names what landed, what was already there and what was refused, and… Drift: unchanged since the anchor.
- **SubjectDrawScaleSchema** — 5 tests, never-fired 5 (a 0, b 0). Judges: #1414: draw_scale is an integer with minimum 1 in the type schema, the subject schema, and the export schema. Drift: unchanged since the anchor.
- **Rules** — 5 tests, never-fired 5 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **FacetLift** — 5 tests, never-fired 5 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **RefRulesSubjectSchema** — 5 tests, never-fired 5 (a 0, b 0). Judges: #1408: a subject record's refs.ref_rules, through the real validate() entry. Drift: unchanged since the anchor.
- **Families** — 4 tests, never-fired 4 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **SignatureSlotsSchema** — 4 tests, never-fired 4 (a 0, b 0). Judges: #1215: refs.slots entries are the subject's signature declarations — the expressions family only, a slot-shaped name, nothing else riding on an entry. Drift: unchanged since the anchor.
- **SubjectLinkSchema** — 3 tests, never-fired 3 (a 0, b 0). Judges: #1413: a stored link's rel and id are strings, the same types the export schema already requires. Drift: unchanged since the anchor.
- **RecordShape** — 3 tests, never-fired 2 (a 1, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **Tree** — 2 tests, never-fired 2 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **ImageFields** — 2 tests, never-fired 2 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **VideoConsumptionRealClip** — 1 tests, never-fired 1 (a 0, b 0). Judges: The real extractor over a real clip: two solid segments (red, then blue, two seconds each), so the sampler's controls have a known change at a known time — the first… Drift: unchanged since the anchor.
- **FamilyDeclarationsStudio** — 1 tests, never-fired 1 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **Studio** — 1 tests, never-fired 1 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.
- **RulesStudio** — 1 tests, never-fired 1 (a 0, b 0). Judges: Reference pools: the record block, the families, the verbs, the tree, the sweep. Drift: unchanged since the anchor.

### tests/unit/test_studio.py
Never-fired 114 of 363 occurrences (a 30, b/infra 219, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +7 added, −2 gone.

- **AnimationActions** — 20 tests, never-fired 10 (a 2, b 8). Judges: M7 in real mode: animate renders through the animate driver (Blender faked the way test_animate fakes it), flatanim runs the frames-2d workflow and slices its strip, i2v… Drift: unchanged since the anchor.
- **SmokePage** — 27 tests, never-fired 8 (a 3, b 16). Judges: The Smoke page: the machine's smoke ledger served as coverage, with each entry's kept outputs attached and servable — and practice mode showing none of the machine's… Drift: unchanged since the anchor.
- **ApprovalActor** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1946: an approval records who made it. Drift: unchanged since the anchor.
- **PlainWordsAndGroups** — 8 tests, never-fired 7 (a 0, b 1). Judges: The UX pass: check results speak the checklist's own plain words (never a raw id), and the Verify queue arrives grouped so the screen can fold it into sections. Drift: unchanged since the anchor.
- **OwnOrigin** — 7 tests, never-fired 7 (a 0, b 0). Judges: The transport's boundary (#1841): the studio refuses requests that do not come from itself — a cross-site POST, an API post not sent as application/json, a Host header… Drift: unchanged since the anchor.
- **Guards** — 48 tests, never-fired 6 (a 3, b 39). Judges: Tests over guards (no docstring; from the class name). Drift: +1 added.
- **StudioSubstrate** — 8 tests, never-fired 6 (a 0, b 2). Judges: The studio's substrate stamp (issue #843, R4): the process names the code it serves — at startup, and on /info beside the checkout as it stands now, with the divergence… Drift: unchanged since the anchor.
- **ChunkedBody** — 5 tests, never-fired 5 (a 0, b 0). Judges: Request bodies sent chunked (#1844): a body with no Content-Length is read and handled like any other — never dropped for lacking the header (the old read answered as if… Drift: unchanged since the anchor.
- **SmokeWatcherCodeClock** — 5 tests, never-fired 5 (a 0, b 0). Judges: The freshness clock's second hand (issue #2322): the ledger is the watch's record, made under the watch's code, and the watch and the studio keep separate checkouts —… Drift: unchanged since the anchor.
- **LoginThrottle** — 5 tests, never-fired 5 (a 0, b 0). Judges: The PIN login attempt limit's shape (#1842), read off the throttle directly with a clock the test moves by hand: when the pause engages, how it grows, that it is per… Drift: unchanged since the anchor.
- **SmokeWatcherState** — 10 tests, never-fired 5 (a 0, b 5). Judges: The Smoke page's watcher line reads the watch's own record, served on the payload as `watcher`: a live watch's activity (the case it is running right now) is carried… Drift: unchanged since the anchor.
- **SmokeFreshnessClock** — 4 tests, never-fired 4 (a 0, b 0). Judges: The Smoke payload's freshness clock (issue #1978): the figures are computed from a derivation, and a derivation is a fact about the code that ran it. Drift: unchanged since the anchor.
- **JobRegistry** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over job registry (no docstring; from the class name). Drift: unchanged since the anchor.
- **StillOwnership** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1953: a picture belongs to the subject it was made for. Drift: unchanged since the anchor.
- **MarkContract** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1840: the mark endpoint's error paths answer in contract. Drift: unchanged since the anchor.
- **ListOneScan** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1961: the subject list reads every subject's pending count, and each subject's stills used to rescan the whole scratch folders — the list was quadratic in store… Drift: unchanged since the anchor.
- **GuideRedraw** — 10 tests, never-fired 3 (a 0, b 7). Judges: The guide loop in real mode: the action runs the guide-redraw workflow over the guide, checks the drawing with the real guide checker, and redraws on failure — a new… Drift: unchanged since the anchor.
- **PinAttemptLimit** — 3 tests, never-fired 3 (a 0, b 0). Judges: The attempt limit on the wire (#1842): past the free count the login refuses — the right PIN included, unchecked — and names the wait; a success inside the limit clears… Drift: unchanged since the anchor.
- **RecipeDoor** — 7 tests, never-fired 3 (a 0, b 4). Judges: The Build page's "open the recipe" door (issue #497, design §7.7.4): a recipe reads in plain words and edits through the generation backend's recipe loading — a save… Drift: unchanged since the anchor.
- **SectionSaveFlagAnswers** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1919: a Studio section save answered with the flagged list but no `mine` marks — it called linked_flags without the signer. Drift: unchanged since the anchor.
- **TurnaroundSheet** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #924: the turnaround action wires the sheet machinery (sheet_prompt + split_sheet) into a production caller — one still run asks for the 2x2 sheet, the sheet is… Drift: unchanged since the anchor.
- **PracticeWalk** — 11 tests, never-fired 2 (a 4, b 5). Judges: Tests over practice walk (no docstring; from the class name). Drift: unchanged since the anchor.
- **Tiles** — 7 tests, never-fired 2 (a 0, b 5). Judges: M6 in real mode: the tile action runs the tile workflow and measures the seam; the wang action paints one masked-edit tile per mask from two approved materials and packs… Drift: unchanged since the anchor.
- **Verify** — 6 tests, never-fired 1 (a 2, b 3). Judges: Tests over verify (no docstring; from the class name). Drift: unchanged since the anchor.
- **ComfyTicker** — 12 tests, never-fired 1 (a 1, b 10). Judges: The header ticker's read: GET /comfy says what the generation server is up to, in the states the header can show. Drift: unchanged since the anchor.
- **RunRefsLoadFailure** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over run refs load failure (no docstring; from the class name). Drift: unchanged since the anchor.
- **ShellContract** — 11 tests, never-fired 1 (a 0, b 10). Judges: The serving contract, pinned on the studio's one shell. Drift: unchanged since the anchor.
- **WiredActions** — 1 tests, never-fired 1 (a 0, b 0). Judges: The exhaustive wired guard (single-source audit, Finding 9). Drift: unchanged since the anchor.
- **Gates** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over gates (no docstring; from the class name). Drift: unchanged since the anchor.
- **ChainEditor** — 6 tests, never-fired 0 (a 0, b 6). Judges: The steps editor's endpoints: replace a subject's chain edits, previews on/off. Drift: unchanged since the anchor.
- **Sound** — 8 tests, never-fired 0 (a 5, b 3). Judges: M8 in real mode: the sound action runs the audio workflow for one cue and the file that comes back is registered on the subject as its sound. Drift: +4 added.
- **SmokeNotes** — 8 tests, never-fired 0 (a 1, b 7). Judges: Comments and flags on smoke results, through the studio API: they live in the notes file beside the ledger (never in the ledger itself), snapshot the run they were made… Drift: unchanged since the anchor.
- **RunRefsRecord** — 1 tests, never-fired 0 (a 0, b 1). Judges: Issue #766: a made picture's record names the references it was fed and who chose each — the answer to "was it even shown the right refs?" stands on the run's own… Drift: unchanged since the anchor.
- **AskPictures** — 5 tests, never-fired 0 (a 2, b 3). Judges: The single-job view carries the job's pictures and their check reviews, so the "Did that work?" sheet can show them (PR #38). Drift: unchanged since the anchor.
- **RunRefsPreview** — 3 tests, never-fired 0 (a 0, b 3). Judges: Issue #766: the pre-flight card's refs line reads the same assembly the run will use — run-plan carries what a run would be fed, who chose each ref, and the pool the… Drift: unchanged since the anchor.
- **CompileChain** — 3 tests, never-fired 0 (a 2, b 1). Judges: S2: a subject's chain compiled into one ComfyUI workflow (practice mode: file work only). Drift: unchanged since the anchor.
- **SmokeInputsPage** — 3 tests, never-fired 0 (a 1, b 2). Judges: What a run was given, on the Smoke page: a run's recorded inputs are served beside its outputs with their roles, the kept input files resolve through the same guarded… Drift: unchanged since the anchor.
- **SpaShell** — 3 tests, never-fired 0 (a 0, b 3). Judges: SPA step 0 (#757): the shell serves the new app's committed bundle under /app/ — the entry page, its hashed assets, and the fallback inside the app for addresses the… Drift: −1 gone.
- **ChainEdits** — 2 tests, never-fired 0 (a 0, b 2). Judges: Tests over chain edits (no docstring; from the class name). Drift: unchanged since the anchor.
- **Feedback** — 11 tests, never-fired 0 (a 1, b 10). Judges: Tests over feedback (no docstring; from the class name). Drift: +2 added.
- **PanelSlotArt** — 7 tests, never-fired 0 (a 0, b 7). Judges: Character-slot panels (issue #230, docs/design/story-scenes.md): a panel framed `slot` is made in full-canvas layers (behind, front, mask) around a named slot, each… Drift: unchanged since the anchor.
- **CableRefusal** — 3 tests, never-fired 0 (a 0, b 3). Judges: Tests over cable refusal (no docstring; from the class name). Drift: −1 gone.
- **PanelArt** — 12 tests, never-fired 0 (a 1, b 11). Judges: Story-scene panel art (issue #228, docs/design/story-scenes.md): the panels step makes one picture per panel row — the row's words as the prompt's core, the recipe's… Drift: unchanged since the anchor.
- **RealPictureChecks** — 5 tests, never-fired 0 (a 0, b 5). Judges: The M4 picture checks in real mode: review, correct, tune and reference run on the review/tune drivers over a fake ComfyUI that answers vision asks. Drift: unchanged since the anchor.
- **CutoutActions** — 3 tests, never-fired 0 (a 0, b 3). Judges: The cutout action end to end on a fake ComfyUI (CutoutComfy answers the driver's segment and edit runs): approved picture in, part layers, rest layer, stack and parts… Drift: unchanged since the anchor.
- **PerRunWords** — 3 tests, never-fired 0 (a 0, b 3). Judges: Issue #492: a generate job may carry its own words — the run form's 'For this run only' scope (§7.4). Drift: unchanged since the anchor.
- **Picker** — 5 tests, never-fired 0 (a 1, b 4). Judges: Tests over picker (no docstring; from the class name). Drift: unchanged since the anchor.
- **SmokeDerivationCache** — 2 tests, never-fired 0 (a 0, b 2). Judges: The Smoke payload's case definitions are derived once per backend and re-derived only when the files that define them change (issue #647: derivation re-read the… Drift: unchanged since the anchor.
- **TraitsAndPieces** — 2 tests, never-fired 0 (a 0, b 2). Judges: Issue #323: the character's traits step (renamed from looks) declares what the player can change and which subject supplies each category; the piece art itself is… Drift: unchanged since the anchor.
- **Pin** — 1 tests, never-fired 0 (a 0, b 1). Judges: The PIN gate (#713): part of the serving contract, pinned against the studio's one shell — the FastAPI shell. Drift: unchanged since the anchor.
- **PanelSlotPractice** — 1 tests, never-fired 0 (a 0, b 1). Judges: The same slot story in practice mode: layers are faked under the same rules, so a practice scene can finish a slot panel exactly as far as a real one can — and its… Drift: unchanged since the anchor.
- **PreviewPractice** — 4 tests, never-fired 0 (a 1, b 3). Judges: M8 in practice mode: the preview action's simulator returns the real result's shape — the same keys, the same value kinds, plus `simulated` — and pairs pictures the… Drift: unchanged since the anchor.
- **StyleLoras** — 6 tests, never-fired 0 (a 0, b 6). Judges: Tests over style loras (no docstring; from the class name). Drift: unchanged since the anchor.
- **Preview** — 4 tests, never-fired 0 (a 0, b 4). Judges: M8 in real mode: the preview action pairs the picture waiting for an OK with the one approved for its slot before it, composes the pair into a before/after sheet and… Drift: unchanged since the anchor.
- **PreviewRun** — 4 tests, never-fired 0 (a 0, b 4). Judges: M8 in real mode: the preview run packs the changed picture — picked the same way the Preview sheet picks it — into a copy of the game, films it there, and registers the… Drift: unchanged since the anchor.
- **LivePush** — 3 tests, never-fired 0 (a 0, b 3). Judges: Serving migration slice 3 (#755): the FastAPI shell's websocket at /api/studio/live pushes the live state — the jobs list, per-job views and the smoke watcher's state —… Drift: unchanged since the anchor.
- **ShellContractWrites** — 1 tests, never-fired 0 (a 0, b 1). Judges: The write surfaces, run as one sequence against one practice game on the one shell. Drift: unchanged since the anchor.

### tests/unit/test_meshset.py
Never-fired 105 of 105 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The known-verdict mesh set's machinery (#801): the manifest model and its validation, the construction recipes verified by their own checks, and the harness's judging… Drift within standing families: +10 added, −0 gone.

- **ProtocolSecondIteration** — 13 tests, never-fired 13 (a 0, b 0). Judges: DD #2555: the second iteration — fix 1's content checked both ways (the observation contradiction and the corroboration rescue), the locus twin's shared fate, the… Drift: unchanged since the anchor.
- **Harness** — 12 tests, never-fired 12 (a 0, b 0). Judges: The known-verdict mesh set's machinery (#801): the manifest model and its validation, the construction recipes verified by their own checks, and the harness's judging… Drift: +3 added.
- **DetachmentDetermination** — 9 tests, never-fired 9 (a 0, b 0). Judges: DD #2599: the detachment determination — the measured piece count read against the subject's declared count, owed on every judged entry whether or not a reviewer speaks. Drift: unchanged since the anchor.
- **ProtocolDetachmentPass** — 7 tests, never-fired 7 (a 0, b 0). Judges: Fix 3 (DD #2526): the dedicated detachment pass — a separate read asking only whether every part is connected. Drift: unchanged since the anchor.
- **ProtocolPerViewObservation** — 7 tests, never-fired 7 (a 0, b 0). Judges: Fix 2 (DD #2526): observations are recorded per view, and the synthesis may not sum a part's appearances across views into a duplication claim. Drift: unchanged since the anchor.
- **Manifest** — 7 tests, never-fired 7 (a 0, b 0). Judges: The known-verdict mesh set's machinery (#801): the manifest model and its validation, the construction recipes verified by their own checks, and the harness's judging… Drift: unchanged since the anchor.
- **Recreation** — 7 tests, never-fired 7 (a 0, b 0). Judges: The recreation record and the recreation path (issue #945): enrolment records the enrolled run's full ask and its inputs' provenance; the record backfills from the… Drift: +4 added.
- **ProtocolGroundedAbsence** — 6 tests, never-fired 6 (a 0, b 0). Judges: Fix 1 (DD #2526): an absence claim counts only with its per-panel grounding. Drift: unchanged since the anchor.
- **FabricationCache** — 6 tests, never-fired 6 (a 0, b 0). Judges: The fabrication cache (#2057): the presented sheet + prompt for one (entry, representation) are fabricated once — across readings and across runs — and re-fabricated… Drift: +3 added.
- **ProportionDetermination** — 5 tests, never-fired 5 (a 0, b 0). Judges: DD #2607: the proportion determination — the head step, the head occupancy and the band mass shares read against the reference's own values, owed on every judged entry… Drift: unchanged since the anchor.
- **PresentationAgreement** — 5 tests, never-fired 5 (a 0, b 0). Judges: The instrument's charge/presentation agreement (issues #2155, #2156, #2157): the presented scenario names the references that are attached, and the charge names the… Drift: unchanged since the anchor.
- **ProtocolSubstanceRescue** — 4 tests, never-fired 4 (a 0, b 0). Judges: DD #2640: the voiding leg prefers the counted, misclassification-named settlement wherever a claim's substance can be named. Drift: unchanged since the anchor.
- **PartialRun** — 4 tests, never-fired 4 (a 0, b 0). Judges: A live run's ending against its statement (#2324): job p8bm exited reporting success on 24 of 78 readings when ComfyUI died mid-run — the entries that failed at… Drift: unchanged since the anchor.
- **AggregateShape** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #2325: the aggregate refuses a record shape it cannot score, naming the mismatch instead of dying on a bare KeyError, and a crashed aggregate leaves its failure… Drift: unchanged since the anchor.
- **Harvest** — 3 tests, never-fired 3 (a 0, b 0). Judges: Enrolment records what a reading presents (issues #2156, #2158): every view picture the run recorded, the front picture first, each under the role the run recorded — and… Drift: unchanged since the anchor.
- **Measure** — 2 tests, never-fired 2 (a 0, b 0). Judges: The known-verdict mesh set's machinery (#801): the manifest model and its validation, the construction recipes verified by their own checks, and the harness's judging… Drift: unchanged since the anchor.
- **LiveOrder** — 2 tests, never-fired 2 (a 0, b 0). Judges: The live judging loop's order (#2029): model-major, so each model's readings are contiguous and it loads once per run. Drift: unchanged since the anchor.
- **GuardTool** — 1 tests, never-fired 1 (a 0, b 0). Judges: The check_pr guard (issue #944): the committed manifest is judged by the set's own validation, in the gate. Drift: unchanged since the anchor.
- **Constructions** — 1 tests, never-fired 1 (a 0, b 0). Judges: The known-verdict mesh set's machinery (#801): the manifest model and its validation, the construction recipes verified by their own checks, and the harness's judging… Drift: unchanged since the anchor.

### tests/unit/test_clip.py
Never-fired 103 of 105 occurrences (a 0, b/infra 2, b/test-defect 0). Purpose: dd clip on tiny clips made here with ffmpeg's own test sources (no video files are committed). Drift within standing families: +3 added, −0 gone.

- **Clips** — 26 tests, never-fired 25 (a 0, b 1). Judges: dd clip on tiny clips made here with ffmpeg's own test sources (no video files are committed). Drift: +3 added.
- **ClipsColourmatch** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #2076: the colour match — continuity reads palette drift and corrects none of it. Drift: unchanged since the anchor.
- **ClipsAudiocheck** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #1089: the Video B audiocheck, ported — a delivered file's soundtrack measured against the source it was laid from, on the delivered file itself. Drift: unchanged since the anchor.
- **ClipsMix** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #2077: the mix — a bed laid under a voice, ducked where the voice speaks, hit at the cut points. Drift: unchanged since the anchor.
- **ClipsAudio** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1083: a clip op carries the source's soundtrack; a join's manifest accounts for every part's. Drift: unchanged since the anchor.
- **ClipsTitle** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #2078: the title card — one line of the caller's type, animated by a named move and eased by a named curve. Drift: unchanged since the anchor.
- **SigScan** — 6 tests, never-fired 6 (a 0, b 0). Judges: dd clip sigscan (issue #1088): a colour signature counted in every frame — the Video B method from FIX-RECORD.md, where the banner was bounded to session frames 549-613… Drift: unchanged since the anchor.
- **ClipsMaster** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #2073: the loudness master — a clip's soundtrack brought to a named target, its true peak held under a ceiling. Drift: unchanged since the anchor.
- **SeqExtract** — 6 tests, never-fired 6 (a 0, b 0). Judges: dd clip seqextract (issue #1090): frames by index, counted by a sequential decode. Drift: unchanged since the anchor.
- **ClipsFrames** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #1084: an export inside the rate cap applies no fps filter at all, and the frame count is verified against the input — a changed count is reported with both… Drift: unchanged since the anchor.
- **ClipsJoinFrames** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1091: verify_join measures the frames at a join against their sources — the boundary classification, the source diffs, and the exit-frame contract ported from the… Drift: unchanged since the anchor.
- **SidecarText** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #2075: the caption cue list's sidecar forms, read as the documents a platform would read — no ffmpeg: the formatters are pure text over the cue list. Drift: unchanged since the anchor.
- **CheckLimits** — 3 tests, never-fired 3 (a 0, b 0). Judges: The five named limits, including the frame rate. Drift: unchanged since the anchor.
- **ClipsDecodeCheck** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1378: decode_check measures the decode itself — every stream decoded and reported, each length counted from the decoded frames/samples, never the container's own… Drift: unchanged since the anchor.
- **WithoutFFmpeg** — 2 tests, never-fired 1 (a 0, b 1). Judges: dd clip on tiny clips made here with ffmpeg's own test sources (no video files are committed). Drift: unchanged since the anchor.

### tests/unit/test_drivers_run.py
Never-fired 86 of 99 occurrences (a 11, b/infra 2, b/test-defect 0). Purpose: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift within standing families: +11 added, −0 gone.

- **Plan** — 36 tests, never-fired 27 (a 9, b 0). Judges: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift: +3 added.
- **Compose** — 13 tests, never-fired 13 (a 0, b 0). Judges: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift: +8 added.
- **PlanRefs** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #766: plan() assembles a run's references from the subject's pool — the pick, the game default (identity), the style lock's floor — and the plan records what it… Drift: unchanged since the anchor.
- **SizeWarning** — 10 tests, never-fired 8 (a 1, b 1). Judges: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift: unchanged since the anchor.
- **Choose** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1022: asking the run for the animation step's own kind — "clip", what the step makes — failed with "no workflow None for clip", naming the empty pick instead of… Drift: unchanged since the anchor.
- **TemplateCompose** — 4 tests, never-fired 4 (a 0, b 0). Judges: The shipped starter game, where the #1020 stress test landed: the npc animation step's packet, composed from the template's own types, style and recipes. Drift: unchanged since the anchor.
- **SentProof** — 4 tests, never-fired 4 (a 0, b 0). Judges: The plan proves its fill: `sent` is read back out of the filled workflow, and a fill that does not hold the prepared values refuses the run. Drift: unchanged since the anchor.
- **DefaultSize** — 5 tests, never-fired 4 (a 1, b 0). Judges: Issue #616: no size asked for must mean the model's native pool, not the workflow file's saved placeholder latent. Drift: unchanged since the anchor.
- **EditPictureSize** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #694: an edit run with no size asked for takes its size from the picture it was given — the run redraws that picture, so the pool default resampled the result away… Drift: unchanged since the anchor.
- **ChooseLeftOut** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1775: a run of a kind the active profile leaves out refuses with the profile's own reason, instead of queueing the catalog's first workflow of the kind — the… Drift: unchanged since the anchor.
- **Finish** — 2 tests, never-fired 2 (a 0, b 0). Judges: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift: unchanged since the anchor.
- **PlanAssociations** — 2 tests, never-fired 1 (a 0, b 1). Judges: Issue #769: a run planned through a brick step that declares refs is fed them by association — the autoconfigure, end to end. Drift: unchanged since the anchor.
- **Cancel** — 1 tests, never-fired 1 (a 0, b 0). Judges: Style compose, picking and filling a workflow for a subject step (dry, no ComfyUI), the finishes, `dd run`. Drift: unchanged since the anchor.

### tests/unit/test_config.py
Never-fired 78 of 80 occurrences (a 1, b/infra 1, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +1 added, −0 gone.

- **Loading** — 17 tests, never-fired 16 (a 0, b 1). Judges: Tests over loading (no docstring; from the class name). Drift: unchanged since the anchor.
- **FieldFloorsSchema** — 8 tests, never-fired 8 (a 0, b 0). Judges: #1414: the same field, the same definition, in every schema that declares it. Drift: unchanged since the anchor.
- **Encodings** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1855: files saved by ordinary Windows tools carry a byte-order mark (UTF-8 from Out-File -Encoding utf8 and older Notepad, UTF-16 from PowerShell's `>` and… Drift: unchanged since the anchor.
- **StyleLoras** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over style loras (no docstring; from the class name). Drift: unchanged since the anchor.
- **Discovery** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over discovery (no docstring; from the class name). Drift: +1 added.
- **RefRulesTypeSchema** — 5 tests, never-fired 5 (a 0, b 0). Judges: #1408: a type declaration's ref_rules, through the real validate() entry. Drift: unchanged since the anchor.
- **StarterFacets** — 5 tests, never-fired 5 (a 0, b 0). Judges: Tests over starter facets (no docstring; from the class name). Drift: unchanged since the anchor.
- **StarterShapes** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over starter shapes (no docstring; from the class name). Drift: unchanged since the anchor.
- **StarterOptionalStats** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over starter optional stats (no docstring; from the class name). Drift: unchanged since the anchor.
- **ListsSchema** — 3 tests, never-fired 3 (a 0, b 0). Judges: #1417: lists.schema.json pinned only the container — every value could be any array or any object, so a list of integers or a nested object passed load and failed later,… Drift: unchanged since the anchor.
- **Catalogs** — 4 tests, never-fired 3 (a 1, b 0). Judges: Tests over catalogs (no docstring; from the class name). Drift: unchanged since the anchor.
- **SchemaKeywords** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1268: the validator silently ignored minProperties and propertyNames, both of which shipped schemas rely on. Drift: unchanged since the anchor.
- **FacetKindSchema** — 2 tests, never-fired 2 (a 0, b 0). Judges: #1415: a facet is a list of words or an object of fields. Drift: unchanged since the anchor.
- **LoraEntrySchema** — 2 tests, never-fired 2 (a 0, b 0). Judges: #1409: the LoRA entry shape, through the real validate() entry at all three sites it is declared: config's style block, config's per-type style layer (both now $ref… Drift: unchanged since the anchor.
- **HiddenNameCase** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1859: the [[hide]] gate judged the name as typed, with case-sensitive matching, so on a case-insensitive host a hidden file could be read by spelling its name in… Drift: unchanged since the anchor.
- **ShippedSchemaKeywords** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over shipped schema keywords (no docstring; from the class name). Drift: unchanged since the anchor.
- **ModelPicks** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over model picks (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_mcp.py
Never-fired 75 of 83 occurrences (a 4, b/infra 4, b/test-defect 0). Purpose: The MCP server, against the spec (docs/design/mcp-server.md). Drift within standing families: +9 added, −0 gone.

- **McpCase** — 47 tests, never-fired 41 (a 3, b 3). Judges: The MCP server, against the spec (docs/design/mcp-server.md). Drift: +9 added.
- **ServerSubstrate** — 15 tests, never-fired 15 (a 0, b 0). Judges: Issue #844: the server names its substrate, and names a move. Drift: unchanged since the anchor.
- **ListPagingCase** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #1925: the pagination contract (design/mcp-server.md) says every list operation is paged, but eleven returned whole dumps. Drift: unchanged since the anchor.
- **SetFieldsCase** — 4 tests, never-fired 3 (a 1, b 0). Judges: Issue #1211: writing one subject took a create plus a set per field — a long chain of independent calls with no atomicity, so an interrupted writer left a partial record… Drift: unchanged since the anchor.
- **AgentTuneCase** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #2065: the tune loop on the agent route — the server asks, the agent reviews and edits with its own tools, the loop keeps the discipline and the dd.tune/1 report. Drift: unchanged since the anchor.
- **OrientationCase** — 4 tests, never-fired 3 (a 0, b 1). Judges: Issue #1210: the surface is large and flat, and a cold caller had no cheap way to learn what families of tools exist before enumerating everything — the smith-test… Drift: unchanged since the anchor.

### tests/unit/test_gpu_feeder.py
Never-fired 73 of 73 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift within standing families: unchanged.

- **ChainTests** — 13 tests, never-fired 13 (a 0, b 0). Judges: Chain precedence (GameRight #1326, DepthDriver #2522): a staged entry on a declared chain route is its lane's candidate ahead of non-chain entries, and its declared… Drift: unchanged since the anchor.
- **MalformedTests** — 10 tests, never-fired 10 (a 0, b 0). Judges: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift: unchanged since the anchor.
- **ClassTests** — 9 tests, never-fired 9 (a 0, b 0). Judges: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift: unchanged since the anchor.
- **ConditionTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: Release conditions (issue #2394): an entry held on its predecessor's success promotes itself when that job completes — no agent act in the path — and a hold is a named… Drift: unchanged since the anchor.
- **HarvestKeyedPickupTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Harvest-keyed pickup (issue #2656): the runner leaves every job's staging standing at its terminal state -- kept under a declared keep, or kept-unharvested with no… Drift: unchanged since the anchor.
- **RouteTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: Route standing (issue #2394, as amended by the Author 2026-12-17): a failure flags its route, not the channel — the feeder records the outcome on the entry, holds the… Drift: unchanged since the anchor.
- **StagingPickupTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Staging pickup (issue #2638): a job that declared a keep kept its staging past its terminal state, because its records are harvested from it afterwards. Drift: unchanged since the anchor.
- **PrepCheckTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: The declared prep check (issue #2334): the declaration belongs on the entry. Drift: unchanged since the anchor.
- **DispatchTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift: unchanged since the anchor.
- **HostGuardTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The host guard (issue #2589): the feeder resolves its root locally, so a Windows-shaped root on a non-Windows host is a phantom queue beside the caller. Drift: unchanged since the anchor.
- **HoldTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift: unchanged since the anchor.
- **MergeTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: The GPU channel feeder (tools/gpu_feeder.py, issue #2025). Drift: unchanged since the anchor.

### tests/unit/test_claims.py
Never-fired 67 of 67 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift within standing families: +4 added, −1 gone.

- **Sweep** — 19 tests, never-fired 19 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **ClaimDesk** — 13 tests, never-fired 13 (a 0, b 0). Judges: The claim convention's third act (issue #1900): a claim moves the `desk:` label to the claiming desk — known by the /claim comment's `desk:` argument first, claims.yml's… Drift: unchanged since the anchor.
- **Claim** — 11 tests, never-fired 11 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **LedgerRead** — 6 tests, never-fired 6 (a 0, b 0). Judges: The read the redesign stands on (#2532): the issue's own record — the binding comments, the label, the assignee — and nothing else. Drift: unchanged since the anchor.
- **Release** — 6 tests, never-fired 6 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: +4 added, −1 gone.
- **Checkin** — 3 tests, never-fired 3 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **Commands** — 3 tests, never-fired 3 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **Closeout** — 2 tests, never-fired 2 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **PullRequests** — 2 tests, never-fired 2 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **Config** — 1 tests, never-fired 1 (a 0, b 0). Judges: tools/claims.py with a fake GitHub: claim, already claimed, release, warning, expiry, the per-person limit. Drift: unchanged since the anchor.
- **HttpClient** — 1 tests, never-fired 1 (a 0, b 0). Judges: The real client against a tiny local server: paths, bodies and parsing. Drift: unchanged since the anchor.

### tests/unit/test_keyset.py
Never-fired 65 of 65 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift within standing families: unchanged.

- **InterruptionRetry** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1227, the retry half: a generation call the service interrupts is retried — bounded, with backoff — before the attempt is scored as failed. Drift: unchanged since the anchor.
- **CheckpointResume** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1227, the resume half: kept poses persist with their verdicts in the run's output folder, and a resumed run skips them — a resubmission is a continuation, not a… Drift: unchanged since the anchor.
- **Composition** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #1698: the composition entry. Drift: unchanged since the anchor.
- **GuideCollapse** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1150: a pose whose generator is not following its guide at all — same low overlap, same wrong size, every seed — is named for that, in its record and in the set's… Drift: unchanged since the anchor.
- **Refusals** — 5 tests, never-fired 5 (a 0, b 0). Judges: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift: unchanged since the anchor.
- **AttemptFeedback** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1195: a try's adherence reads change the next try's conditioning — the loop's hands, not just its voice. Drift: unchanged since the anchor.
- **UnmeasuredLines** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1134: a drawing whose hip the reader could only place at a fixed share is not compared against the master's measured hip — the pose is named for the unmeasured… Drift: unchanged since the anchor.
- **SecondFigure** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1195: a drawing that carries a second figure is failed under that name — the landmark rows read across two bodies are not a measurement of either, so the attempt… Drift: unchanged since the anchor.
- **InLoopGate** — 3 tests, never-fired 3 (a 0, b 0). Judges: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift: unchanged since the anchor.
- **GuideIntake** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1237: the loop validates what it is handed, not only what it makes — a guide carrying scenery is named at intake, before a single generation is spent being… Drift: unchanged since the anchor.
- **FeaturesInTheLoop** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1149: the feature colours the loop's own unmeasured text prescribes are a first-class input to `generate_keyset`, read on the master, the guides and the drawings… Drift: unchanged since the anchor.
- **MasterForms** — 2 tests, never-fired 2 (a 0, b 0). Judges: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift: unchanged since the anchor.
- **GuideRedrawWorkflowChoice** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1308: the generator can name the guide-redraw workflow a draw runs on — the shipped `guide-redraw` by default, the img2img sibling when a caller measures that… Drift: unchanged since the anchor.
- **GuideRedrawFeed** — 2 tests, never-fired 2 (a 0, b 0). Judges: The production generator (`guide_redraw_generator`) feeds the workflow a guide FILE from a folder that outlives the run — `cmd_keyset` reuses the same runs folder… Drift: unchanged since the anchor.
- **OffCanvasDrawings** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1703: a drawing that comes back off the guide's canvas is named and not measured — never resized onto the canvas. Drift: unchanged since the anchor.
- **KeysetCliFeatures** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1304: the loop's features remedy (#1149) was unreachable from `dd keyset` — the only production entry point: its parser had no feature options and `cmd_keyset`… Drift: unchanged since the anchor.
- **PoseNames** — 2 tests, never-fired 2 (a 0, b 0). Judges: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift: unchanged since the anchor.
- **Conditioning** — 1 tests, never-fired 1 (a 0, b 0). Judges: Key-set generation (issue #1104): the generation-time loop that holds one skeleton across a character's pose keys. Drift: unchanged since the anchor.

### tests/unit/test_mesh_corroborate.py
Never-fired 60 of 61 occurrences (a 0, b/infra 0, b/test-defect 1). Purpose: The mesh corroboration layer (#798): the claim vocabulary and its checks, against the recorded #709/#718 claim corpus and constructed defects. Drift within standing families: +4 added, −0 gone.

- **Corroborate** — 61 tests, never-fired 60 (a 0, b 1). Judges: The mesh corroboration layer (#798): the claim vocabulary and its checks, against the recorded #709/#718 claim corpus and constructed defects. Drift: +4 added.

### tests/unit/test_comfy.py
Never-fired 56 of 59 occurrences (a 2, b/infra 1, b/test-defect 0). Purpose: ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes. Drift within standing families: unchanged.

- **SavedWorkflows** — 21 tests, never-fired 18 (a 2, b 1). Judges: ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes. Drift: unchanged since the anchor.
- **Splice** — 6 tests, never-fired 6 (a 0, b 0). Judges: S2's compile: saved workflows spliced into one, each step's picture feeding the next. Drift: unchanged since the anchor.
- **ClientStopOllama** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #952: unloading an Ollama model is a named operation on the client, spoken to Ollama's own HTTP API — client code shells out to no process. Drift: unchanged since the anchor.
- **SentValues** — 4 tests, never-fired 4 (a 0, b 0). Judges: Reading a fill back: the values a filled workflow actually holds, and the problems named when it does not hold the values it was filled with. Drift: unchanged since the anchor.
- **ClientServerRecord** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1754: the client states the server build a run ran against — the ComfyUI version from /system_stats and the node packs from /object_info — and states nothing when… Drift: unchanged since the anchor.
- **Prepare** — 4 tests, never-fired 4 (a 0, b 0). Judges: ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes. Drift: unchanged since the anchor.
- **WaitCancel** — 4 tests, never-fired 4 (a 0, b 0). Judges: The cancel path against a fake that answers the way ComfyUI does: the queue names the running and pending prompts, and a stop is a POST whose body says which prompt it… Drift: unchanged since the anchor.
- **ClientNoServer** — 3 tests, never-fired 3 (a 0, b 0). Judges: ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes. Drift: unchanged since the anchor.
- **UploadNames** — 3 tests, never-fired 3 (a 0, b 0). Judges: Uploads are named by content, not by file name (issue #1874): the stub answers the way ComfyUI does — it records the multipart body and names the file what it was sent… Drift: unchanged since the anchor.
- **GraphGuard** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1757: every workflow case's planned graph — the exact graph drivers.run.plan() builds and the runner would queue — is checked against the trimmed core-node… Drift: unchanged since the anchor.
- **NodePacks** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1747: the packs a workflow needs are declared in the catalog with pinned sources, the check guard holds every saved workflow to its declarations, and the doctor… Drift: unchanged since the anchor.
- **Weights** — 1 tests, never-fired 1 (a 0, b 0). Judges: ComfyUI client (no server) and the saved-workflow fill: titles, picture slots, Qwen references, Hi3D passes. Drift: unchanged since the anchor.

### tests/unit/test_keyreg.py
Never-fired 56 of 56 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Skeleton registration and proportion stability (issue #1092): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a… Drift within standing families: unchanged.

- **FeatureLandmarks** — 9 tests, never-fired 9 (a 0, b 0). Judges: Issue #1105: landmarks read from caller-supplied features, and every fallible line labelled with how it was read. Drift: unchanged since the anchor.
- **ClassAndWindowFeatures** — 7 tests, never-fired 7 (a 0, b 0). Judges: Issue #1149: a feature's colours may be a colour class or an HSV window, not only exact tones. Drift: unchanged since the anchor.
- **ProvenanceConsistency** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1134: a set gate compares a landmark line only where the whole set read it the same measured way. Drift: unchanged since the anchor.
- **DerivedToneWindows** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1194: a feature declared as measured tones derives the drift-tolerant form itself. Drift: unchanged since the anchor.
- **SpreadGate** — 5 tests, never-fired 5 (a 0, b 0). Judges: Skeleton registration and proportion stability (issue #1092): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a… Drift: unchanged since the anchor.
- **Surfaces** — 5 tests, never-fired 5 (a 0, b 0). Judges: The same step and check on the dd img CLI (and with it the MCP img_ tools, which are built from the same registry) and as chain ops. Drift: unchanged since the anchor.
- **ResidualBasis** — 4 tests, never-fired 4 (a 0, b 0). Judges: The residual gate's basis rule: a line read on two silhouette bases is two different measurements, so the measures that hang on it are unmeasured — the routes may agree… Drift: unchanged since the anchor.
- **Registration** — 3 tests, never-fired 3 (a 0, b 0). Judges: Skeleton registration and proportion stability (issue #1092): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a… Drift: unchanged since the anchor.
- **WarpBasis** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1147: the warp built its output on a transparent canvas, so a key whose figure touches a frame edge came out of registration with transparent margins it never… Drift: unchanged since the anchor.
- **Landmarks** — 3 tests, never-fired 3 (a 0, b 0). Judges: Skeleton registration and proportion stability (issue #1092): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a… Drift: unchanged since the anchor.
- **AnimQaWiring** — 3 tests, never-fired 3 (a 0, b 0). Judges: The check joins anim-qa only when asked: the default verdict set is the set existing callers (and the smoke judge) already know. Drift: unchanged since the anchor.
- **ReportShape** — 2 tests, never-fired 2 (a 0, b 0). Judges: Skeleton registration and proportion stability (issue #1092): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a… Drift: unchanged since the anchor.
- **EvidenceSet** — 2 tests, never-fired 2 (a 0, b 0). Judges: The gate over the published table: the raw set must fail on its spread (25px of height, legs 58-89px), and — the finding the check was redesigned for — the warped set… Drift: unchanged since the anchor.

### tests/unit/test_imaging.py
Never-fired 55 of 57 occurrences (a 0, b/infra 2, b/test-defect 0). Purpose: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift within standing families: +2 added, −0 gone.

- **Stack** — 8 tests, never-fired 8 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Key** — 7 tests, never-fired 7 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: +2 added.
- **Resize** — 5 tests, never-fired 5 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Crop** — 5 tests, never-fired 5 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Compare** — 5 tests, never-fired 5 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Ladder** — 5 tests, never-fired 5 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Look** — 4 tests, never-fired 4 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Cli** — 5 tests, never-fired 3 (a 0, b 2). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Palette** — 3 tests, never-fired 3 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **TesseractThreadLimit** — 2 tests, never-fired 2 (a 0, b 0). Judges: The OCR child caps OpenMP unless the caller already did (issue #1044). Drift: unchanged since the anchor.
- **JoinScore** — 2 tests, never-fired 2 (a 0, b 0). Judges: The wang join read (issue #2357, slice 2), validated by construction: a set composed from the two materials through the tiles' own masks joins exactly, and a tile… Drift: unchanged since the anchor.
- **Imgio** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **OpenCvChecks** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **PixelGrid** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Clean** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **ErrorsAreTyped** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.
- **Tile** — 1 tests, never-fired 1 (a 0, b 0). Judges: The built-in image tools, on tiny pictures generated here (no picture files are committed). Drift: unchanged since the anchor.

### tests/unit/test_setup.py
Never-fired 53 of 58 occurrences (a 5, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **PlanFiles** — 11 tests, never-fired 11 (a 0, b 0). Judges: Tests over plan files (no docstring; from the class name). Drift: unchanged since the anchor.
- **PollGpuVendors** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #1950: the poll reads any vendor's GPU — ComfyUI's /system_stats first (recorded replies per vendor), the vendor tools when ComfyUI is not running — and never an… Drift: unchanged since the anchor.
- **SetupCli** — 14 tests, never-fired 9 (a 5, b 0). Judges: Tests over setup cli (no docstring; from the class name). Drift: unchanged since the anchor.
- **PollGpu** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over poll gpu (no docstring; from the class name). Drift: unchanged since the anchor.
- **Assess** — 5 tests, never-fired 5 (a 0, b 0). Judges: Tests over assess (no docstring; from the class name). Drift: unchanged since the anchor.
- **ChooseProfileInteractive** — 4 tests, never-fired 4 (a 0, b 0). Judges: The interactive picker's Enter offer names the profile it takes (issue #1845): the number, the label and the id, exactly as the printed list presents that profile —… Drift: unchanged since the anchor.
- **MeasuredNote** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over measured note (no docstring; from the class name). Drift: unchanged since the anchor.
- **Fetch** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over fetch (no docstring; from the class name). Drift: unchanged since the anchor.
- **SourceConflictNote** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over source conflict note (no docstring; from the class name). Drift: unchanged since the anchor.
- **UpdateHost** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over update host (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_bench.py
Never-fired 47 of 47 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift within standing families: unchanged.

- **StudioTests** — 10 tests, never-fired 10 (a 0, b 0). Judges: The Benchmarks page's backend: the payload in real and practice mode, and the practice refusal to run a real batch. Drift: unchanged since the anchor.
- **RunnerTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **SuiteTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **StoreTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **MeasureTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **BenchmarksStoreSchema** — 4 tests, never-fired 4 (a 0, b 0). Judges: #1410: the benchmarks store document, through the real validate() entry. Drift: unchanged since the anchor.
- **ReportTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **SeedParseTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **StyleLockTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.
- **ExitTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Benchmarks: suite derivation, scoring math, the store, the report, and a full batch run against a fake case runner (no ComfyUI, no model runs). Drift: unchanged since the anchor.

### tests/unit/test_progression.py
Never-fired 45 of 45 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Progression flags and compound conditions (docs/design/interaction-history.md). Drift within standing families: unchanged.

- **ExportAndCheck** — 7 tests, never-fired 7 (a 0, b 0). Judges: Progression flags and compound conditions (docs/design/interaction-history.md). Drift: unchanged since the anchor.
- **PickedRoundTrip** — 6 tests, never-fired 6 (a 0, b 0). Judges: Authored tables + a condition using the leaf: dd check is quiet, the export carries the tree, and a dangling reference is refused. Drift: unchanged since the anchor.
- **ConditionKeyNotes** — 6 tests, never-fired 6 (a 0, b 0). Judges: Content keys against the declared conditions (issue #2121). Drift: unchanged since the anchor.
- **ConditionGrammarSchemaParity** — 6 tests, never-fired 6 (a 0, b 0). Judges: #1407: one condition grammar, enforced identically by the progression schema (authoring) and the data-export schema (contract). Drift: unchanged since the anchor.
- **ProgressionFiles** — 5 tests, never-fired 5 (a 0, b 0). Judges: Progression flags and compound conditions (docs/design/interaction-history.md). Drift: unchanged since the anchor.
- **ConditionChecks** — 5 tests, never-fired 5 (a 0, b 0). Judges: check_condition against the worked example's catalogs, no store needed until subject existence is asked about. Drift: unchanged since the anchor.
- **BoolWordIds** — 4 tests, never-fired 4 (a 0, b 0). Judges: The YAML 1.1 boolean words as ids (issue #1902): the documented option id is `yes`, and PyYAML's 1.1 resolver loaded it as a bool, so the documented leaf failed dd check… Drift: unchanged since the anchor.
- **PickedLeaves** — 4 tests, never-fired 4 (a 0, b 0). Judges: check_condition on picked leaves (docs/design/dialogue-choices.md): the leaf's shape, and its references resolving against the named subject's authored decisions and… Drift: unchanged since the anchor.
- **RelationsInteractions** — 2 tests, never-fired 2 (a 0, b 0). Judges: Progression flags and compound conditions (docs/design/interaction-history.md). Drift: unchanged since the anchor.

### tests/unit/test_animqa.py
Never-fired 44 of 44 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift within standing families: unchanged.

- **FigureMasked** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #1137: the aggregate over whole-frame mass grades the set as if it were the figure — on the canary strip the island counts ran 186–353% of the figure. Drift: unchanged since the anchor.
- **Collage** — 6 tests, never-fired 6 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **SceneMode** — 6 tests, never-fired 6 (a 0, b 0). Judges: The #864 field finding: on composited scene crops the island check counts set pieces as strays and the drift check flags intended transformations, so the gate could… Drift: unchanged since the anchor.
- **Drift** — 4 tests, never-fired 4 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **WholeCheck** — 4 tests, never-fired 4 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **FootSlide** — 3 tests, never-fired 3 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **OpSurface** — 3 tests, never-fired 3 (a 0, b 0). Judges: The checker is reachable where checkers live: the anim-qa op (makes=data) over a strip picture, failing as a check on a defective strip and refusing a strip that does… Drift: unchanged since the anchor.
- **LoopSeam** — 3 tests, never-fired 3 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **Readability** — 2 tests, never-fired 2 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **Islands** — 2 tests, never-fired 2 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **SplitStrip** — 2 tests, never-fired 2 (a 0, b 0). Judges: Deterministic animation QA: every check proven on a planted defect and on a clean clip — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **CliSurface** — 1 tests, never-fired 1 (a 0, b 0). Judges: dd img anim-qa carries the masked mode through its own parser: --figure-mask per frame, --figure-protect as a spec. Drift: unchanged since the anchor.

### tests/unit/test_baseline_pawl.py
Never-fired 42 of 43 occurrences (a 0, b/infra 0, b/test-defect 1). Purpose: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift within standing families: unchanged.

- **TheLandedRead** — 8 tests, never-fired 8 (a 0, b 0). Judges: bp.check_landed: the tree as it stands, no base. Drift: unchanged since the anchor.
- **TheRender** — 7 tests, never-fired 7 (a 0, b 0). Judges: The landing render (issue #2256): with the ledger texts read, a change whose baselines and growth records stand as they stood at the base and whose ledger is the… Drift: unchanged since the anchor.
- **UpwardMoves** — 7 tests, never-fired 7 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **TheGrowthRecords** — 5 tests, never-fired 5 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **TheLedger** — 4 tests, never-fired 4 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **DownwardMoves** — 4 tests, never-fired 4 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **TheParsers** — 4 tests, never-fired 4 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **TheMigration** — 2 tests, never-fired 2 (a 0, b 0). Judges: The baseline pawl (tools/baseline_pawl.py, issues #1730/#2179). Drift: unchanged since the anchor.
- **TheLandedReadOnTheStandingTree** — 2 tests, never-fired 1 (a 0, b 1). Judges: The standing tree itself, read whole: the migration's records (design/baseline-growth.d/0000-ledger.json) and every landed growth record stand in the committed ledger,… Drift: unchanged since the anchor.

### tests/unit/test_dialogue_choices.py
Never-fired 40 of 40 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Authored dialogue decisions (issue #313, docs/design/dialogue-choices.md). Drift within standing families: unchanged.

- **Validation** — 24 tests, never-fired 24 (a 0, b 0). Judges: dialog_problems: the dd check sweep over the authored shape. Drift: unchanged since the anchor.
- **DecisionNameIndex** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1911: data.json carries a decision-name index — each authoring subject under its type/id, with its decision ids and their option ids in authored order — so a… Drift: unchanged since the anchor.
- **WriteTime** — 4 tests, never-fired 4 (a 0, b 0). Judges: The table machinery's own refusals, against the shipped columns. Drift: unchanged since the anchor.
- **TemplateShape** — 3 tests, never-fired 3 (a 0, b 0). Judges: Authored dialogue decisions (issue #313, docs/design/dialogue-choices.md). Drift: unchanged since the anchor.
- **ExportPins** — 3 tests, never-fired 3 (a 0, b 0). Judges: The subject export carries the tables inside the dialog section exactly as authored; the lifted `dialog` key stays the lines list. Drift: unchanged since the anchor.
- **FacetDialog** — 2 tests, never-fired 2 (a 0, b 0). Judges: A dialog facet (the hero shape) carrying the tables is judged too, and data.json carries its tables as authored. Drift: unchanged since the anchor.

### tests/unit/test_ops.py
Never-fired 40 of 43 occurrences (a 0, b/infra 3, b/test-defect 0). Purpose: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift within standing families: +1 added, −0 gone.

- **ThirdParty** — 10 tests, never-fired 10 (a 0, b 0). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: unchanged since the anchor.
- **Chains** — 7 tests, never-fired 7 (a 0, b 0). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: unchanged since the anchor.
- **Registry** — 7 tests, never-fired 7 (a 0, b 0). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: unchanged since the anchor.
- **Prepare** — 7 tests, never-fired 7 (a 0, b 0). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: +1 added.
- **ContextPalette** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #1924: Context.for_game reads the style lock's palette rule whole (type, then game, then pack — style-packs.md §6.3) through Game.style_for, the way the Studio… Drift: unchanged since the anchor.
- **RecipeOps** — 4 tests, never-fired 3 (a 0, b 1). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: unchanged since the anchor.
- **OpsCommand** — 3 tests, never-fired 1 (a 0, b 2). Judges: Ops: the registry, chains and presets, recipe `ops`, review `prepare`, and third-party loading (off by default). Drift: unchanged since the anchor.

### tests/unit/test_scene_decisions.py
Never-fired 39 of 39 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Scene-native decision points (issue #331, docs/design/dialogue-choices.md, "Decisions in story scenes"). Drift within standing families: unchanged.

- **Validation** — 21 tests, never-fired 21 (a 0, b 0). Judges: dialog_problems over a scene's script: the dialog list widened, plus the scene rules over the beats. Drift: unchanged since the anchor.
- **PickedLeaf** — 4 tests, never-fired 4 (a 0, b 0). Judges: A picked leaf naming a scene subject resolves through the same index as a dialog pick — one leaf, no second dialect. Drift: unchanged since the anchor.
- **TemplateShape** — 4 tests, never-fired 4 (a 0, b 0). Judges: Scene-native decision points (issue #331, docs/design/dialogue-choices.md, "Decisions in story scenes"). Drift: unchanged since the anchor.
- **WriteTime** — 3 tests, never-fired 3 (a 0, b 0). Judges: The table machinery's own refusals, against the shipped columns. Drift: unchanged since the anchor.
- **ExportPins** — 3 tests, never-fired 3 (a 0, b 0). Judges: The subject export carries the tables inside the script section exactly as authored; a scene declaring no decisions exports its script without them. Drift: unchanged since the anchor.
- **DecisionNameIndex** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1911: a scene's decisions join data.json's decision-name index like a dialog's — the scene under its type/id, its decision ids with their option ids — while its… Drift: unchanged since the anchor.
- **RoundTrip** — 2 tests, never-fired 2 (a 0, b 0). Judges: The authored script survives the store on both backends, and the decision index reads the scene's tables. Drift: unchanged since the anchor.

### tests/unit/test_fingerprint_records.py
Never-fired 36 of 36 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The fingerprint records' landing machinery (tools/fingerprint_records.py, issue #2212). Drift within standing families: unchanged.

- **CheckTests** — 18 tests, never-fired 18 (a 0, b 0). Judges: The fingerprint records' landing machinery (tools/fingerprint_records.py, issue #2212). Drift: unchanged since the anchor.
- **VerifyTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The fingerprint records' landing machinery (tools/fingerprint_records.py, issue #2212). Drift: unchanged since the anchor.
- **PlanTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The fingerprint records' landing machinery (tools/fingerprint_records.py, issue #2212). Drift: unchanged since the anchor.
- **DraftTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The fingerprint records' landing machinery (tools/fingerprint_records.py, issue #2212). Drift: unchanged since the anchor.

### tests/unit/test_ref_fills.py
Never-fired 35 of 38 occurrences (a 3, b/infra 0, b/test-defect 0). Purpose: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift within standing families: unchanged.

- **Pipeline** — 10 tests, never-fired 10 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **Targets** — 6 tests, never-fired 6 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **Verbs** — 6 tests, never-fired 6 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **AutoAccept** — 4 tests, never-fired 4 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **RecordShape** — 3 tests, never-fired 3 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **Studio** — 3 tests, never-fired 3 (a 0, b 0). Judges: The References door's fills block and its two settle words. Drift: unchanged since the anchor.
- **StudioPractice** — 1 tests, never-fired 1 (a 0, b 0). Judges: A practice-mode fill run through the studio: the run, the checks machinery and the settle are real; generation and the reviewer are faked, and the fill stands proposed,… Drift: unchanged since the anchor.
- **Mcp** — 1 tests, never-fired 1 (a 0, b 0). Judges: Gap fills (refs slice 4, #768): the fill record, worth-filling targets, the auto-accept reading, the approve/reject verbs, and the fill pipeline — generation, the… Drift: unchanged since the anchor.
- **PreRoleGame** — 1 tests, never-fired 1 (a 0, b 0). Judges: Issue #950: the template game as a game initialised before the ref-fill role landed holds it — its checks carry no such role, so the fill pipeline refuses and names the… Drift: unchanged since the anchor.
- **Cli** — 3 tests, never-fired 0 (a 3, b 0). Judges: The fill verbs from the command line: list, approve, reject — and the tree showing a waiting fill on its slot. Drift: unchanged since the anchor.

### tests/unit/test_bricks.py
Never-fired 33 of 35 occurrences (a 2, b/infra 0, b/test-defect 0). Purpose: The bricks rename: old records still load under the new name. Drift within standing families: unchanged.

- **TestIncludeExpansion** — 12 tests, never-fired 12 (a 0, b 0). Judges: A type's `include:` lines expand into steps at load (bricks.md §1.3). Drift: unchanged since the anchor.
- **TestBrickDeclarations** — 10 tests, never-fired 10 (a 0, b 0). Judges: bricks.md §1.2: a brick's `requires`, `inputs` and `gates` are read. Drift: unchanged since the anchor.
- **TestBrickAlias** — 6 tests, never-fired 6 (a 0, b 0). Judges: The bricks rename: old records still load under the new name. Drift: unchanged since the anchor.
- **TestBrickRegistry** — 7 tests, never-fired 5 (a 2, b 0). Judges: The bricks rename: old records still load under the new name. Drift: unchanged since the anchor.

### tests/unit/test_pre_pr_gate.py
Never-fired 33 of 34 occurrences (a 0, b/infra 1, b/test-defect 0). Purpose: Unit tests for tools/pre_pr_gate.py — the runner's own logic: branch/claim reading, verdict tallying, the landing-check consumption (including the GameRight incapacity… Drift within standing families: unchanged.

- **Marker** — 10 tests, never-fired 10 (a 0, b 0). Judges: The delta-scoping marker (issue #2602): the decision is a pure function of the marker and the tree's facts, and every road that is not a sound delta ends at a full run. Drift: unchanged since the anchor.
- **LandingConsumption** — 10 tests, never-fired 9 (a 0, b 1). Judges: The seam after the swap (issue #2013): the gate's one GameRight invocation is `status landing-check` over the tree's own declaration, and its rendered verdict maps back… Drift: unchanged since the anchor.
- **ClaimVerdict** — 5 tests, never-fired 5 (a 0, b 0). Judges: Unit tests for tools/pre_pr_gate.py — the runner's own logic: branch/claim reading, verdict tallying, the landing-check consumption (including the GameRight incapacity… Drift: unchanged since the anchor.
- **GateSlot** — 4 tests, never-fired 4 (a 0, b 0). Judges: The host cap (issue #2349): at most GATE_SLOTS gates run their checks on this host at once; a gate past the cap waits, and the wait is printed — announced, heartbeated,… Drift: unchanged since the anchor.
- **Timed** — 3 tests, never-fired 3 (a 0, b 0). Judges: Unit tests for tools/pre_pr_gate.py — the runner's own logic: branch/claim reading, verdict tallying, the landing-check consumption (including the GameRight incapacity… Drift: unchanged since the anchor.
- **CheckMessages** — 2 tests, never-fired 2 (a 0, b 0). Judges: The commit-message step (issue #2133): a branch whose commit message carries a refused string is a MISS naming the commit and the class — and the gate's own output never… Drift: unchanged since the anchor.

### tests/unit/test_scenarios.py
Never-fired 33 of 33 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11). Drift within standing families: unchanged.

- **TestResolveAndFind** — 9 tests, never-fired 9 (a 0, b 0). Judges: Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11). Drift: unchanged since the anchor.
- **TestStarterGeneration** — 7 tests, never-fired 7 (a 0, b 0). Judges: Setup generates one starter scenario per type the game is set up to make, from the project's configuration (issue #1935). Drift: unchanged since the anchor.
- **TestApply** — 6 tests, never-fired 6 (a 0, b 0). Judges: Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11). Drift: unchanged since the anchor.
- **TestValidate** — 6 tests, never-fired 6 (a 0, b 0). Judges: Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11). Drift: unchanged since the anchor.
- **TestScenarioFiles** — 4 tests, never-fired 4 (a 0, b 0). Judges: Scenarios: contributable routes to an outcome (dd.scenario/1, scenarios.md §5.6-§5.11). Drift: unchanged since the anchor.
- **TestDamagedMarks** — 1 tests, never-fired 1 (a 0, b 0). Judges: A damaged marks file must not take down the Scenarios door (issue #1330). Drift: unchanged since the anchor.

### tests/unit/test_cli.py
Never-fired 32 of 38 occurrences (a 1, b/infra 5, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +6 added, −0 gone.

- **Cli** — 35 tests, never-fired 29 (a 1, b 5). Judges: Tests over cli (no docstring; from the class name). Drift: +6 added.
- **StudioExtra** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1782: the studio's server packages are the [studio] extra. Drift: unchanged since the anchor.

### tests/unit/test_packs.py
Never-fired 32 of 32 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **TestPackGameIntegration** — 11 tests, never-fired 11 (a 0, b 0). Judges: Tests over pack game integration (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestPackFiles** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over pack files (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestPackStudio** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over pack studio (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestPackStepsInThePlan** — 3 tests, never-fired 3 (a 0, b 0). Judges: Pack steps are steps in flow.plan and the subject step list: they gate like any step, and a subject's own edits can name them. Drift: unchanged since the anchor.
- **TestPackRefs** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over pack refs (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestPackSecondStep** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1905: a pack's second step of the same kind stands in the chain. Drift: unchanged since the anchor.

### tests/unit/test_proportion.py
Never-fired 32 of 36 occurrences (a 0, b/infra 0, b/test-defect 4). Purpose: Silhouette and mesh measures (drivers/proportion.py). Drift within standing families: +7 added, −0 gone.

- **Masks** — 9 tests, never-fired 9 (a 0, b 0). Judges: Silhouette and mesh measures (drivers/proportion.py). Drift: unchanged since the anchor.
- **VectorisedMaskAndLargest** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #955: _mask's per-pixel classification and _largest's flood fill are vectorised; both must agree with the references above on every fixture, byte for byte. Drift: unchanged since the anchor.
- **KnownBodies** — 5 tests, never-fired 5 (a 0, b 0). Judges: #682: the chest yardstick against bodies whose widths are known. Drift: unchanged since the anchor.
- **Gates** — 5 tests, never-fired 5 (a 0, b 0). Judges: Silhouette and mesh measures (drivers/proportion.py). Drift: +7 added.
- **SourceMatch** — 4 tests, never-fired 4 (a 0, b 0). Judges: pose readings and the match sentences of drivers/proportion.source_match. Drift: unchanged since the anchor.
- **Mesh** — 3 tests, never-fired 3 (a 0, b 0). Judges: Silhouette and mesh measures (drivers/proportion.py). Drift: unchanged since the anchor.
- **ClayPlates** — 4 tests, never-fired 0 (a 0, b 4). Judges: Regression for #607: on a graded, grainy lit-clay plate the old mask fallbacks returned the whole plate (1.00/1.00/1.00) or a few background pockets (chest of a few px,… Drift: unchanged since the anchor.

### tests/unit/test_affected_tests.py
Never-fired 30 of 34 occurrences (a 0, b/infra 0, b/test-defect 4). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +1 added, −0 gone.

- **Selector** — 26 tests, never-fired 23 (a 0, b 3). Judges: Tests over selector (no docstring; from the class name). Drift: +1 added.
- **SuiteMapAgreement** — 8 tests, never-fired 7 (a 0, b 1). Judges: The suite record and the selection tables agree (issue #2368). Drift: unchanged since the anchor.

### tests/unit/test_sizes.py
Never-fired 30 of 30 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift within standing families: unchanged.

- **ReportTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.
- **StoreTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.
- **RunnerTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.
- **MeasureTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.
- **SizesStoreSchema** — 3 tests, never-fired 3 (a 0, b 0). Judges: #1410: the sizes store document, through the real validate() entry. Drift: unchanged since the anchor.
- **PairsTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.
- **SuiteTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The size suite (Q34): the pairs configuration, the asks and the cases built from them, the finish and the draw-size measures, the store, the decision-table report, and… Drift: unchanged since the anchor.

### tests/unit/test_front_door_check.py
Never-fired 29 of 29 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **RegistryHygiene** — 7 tests, never-fired 7 (a 0, b 0). Judges: Tests over registry hygiene (no docstring; from the class name). Drift: unchanged since the anchor.
- **HedgesAndScopes** — 6 tests, never-fired 6 (a 0, b 0). Judges: The qualification is part of the proof status: an arriving claim's passage carries its hedge, a scoped claim's passage its scope — rewording around the qualification is… Drift: unchanged since the anchor.
- **Registration** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over registration (no docstring; from the class name). Drift: unchanged since the anchor.
- **ProvedSection** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over proved section (no docstring; from the class name). Drift: unchanged since the anchor.
- **FeatureTour** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over feature tour (no docstring; from the class name). Drift: unchanged since the anchor.
- **Figures** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over figures (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_marks.py
Never-fired 29 of 34 occurrences (a 4, b/infra 1, b/test-defect 0). Purpose: Working / Broken marks, notes, "Did that work?", kept pictures and the Build list. Drift within standing families: unchanged.

- **Marks** — 17 tests, never-fired 14 (a 2, b 1). Judges: Working / Broken marks, notes, "Did that work?", kept pictures and the Build list. Drift: unchanged since the anchor.
- **MarksMigration** — 7 tests, never-fired 6 (a 1, b 0). Judges: The pre-unification status.json moves into the store (issue #193). Drift: unchanged since the anchor.
- **MyName** — 4 tests, never-fired 4 (a 0, b 0). Judges: POST /me: the studio asks for a name instead of recording by: None (#577). Drift: unchanged since the anchor.
- **DidThatWork** — 5 tests, never-fired 4 (a 1, b 0). Judges: Working / Broken marks, notes, "Did that work?", kept pictures and the Build list. Drift: unchanged since the anchor.
- **KeptPictures** — 1 tests, never-fired 1 (a 0, b 0). Judges: Working / Broken marks, notes, "Did that work?", kept pictures and the Build list. Drift: unchanged since the anchor.

### tests/unit/test_review.py
Never-fired 29 of 29 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift within standing families: unchanged.

- **Parse** — 7 tests, never-fired 7 (a 0, b 0). Judges: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift: unchanged since the anchor.
- **Unjudged** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #279: a reply that never covers an asked check — the live runs omitted `attachment`, then `no_text`, and the whole job died on it. Drift: unchanged since the anchor.
- **ChecklistContract** — 6 tests, never-fired 6 (a 0, b 0). Judges: The J5 fix batch (issues #2149, #2150, #2151, #2152): the reply contract charges only what its settler reads, in one text for both forms; the facing check charges… Drift: unchanged since the anchor.
- **AskerCancel** — 3 tests, never-fired 3 (a 0, b 0). Judges: The cancel seam in comfy_asker: the callback rides into the wait, a cancel raises ComfyCancelled at once (never retried like a failed ask), and a plain failure still… Drift: unchanged since the anchor.
- **SpecCancel** — 2 tests, never-fired 2 (a 0, b 0). Judges: A cancel raised by the ask reaches the caller as ComfyCancelled, never as an 'unusable reply' failure: ComfyCancelled is a ValueError subclass, so the review loop's… Drift: unchanged since the anchor.
- **Loop** — 2 tests, never-fired 2 (a 0, b 0). Judges: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift: unchanged since the anchor.
- **Plan** — 1 tests, never-fired 1 (a 0, b 0). Judges: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift: unchanged since the anchor.
- **Describe** — 1 tests, never-fired 1 (a 0, b 0). Judges: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift: unchanged since the anchor.
- **Workflow** — 1 tests, never-fired 1 (a 0, b 0). Judges: Picture review driver (drivers/review.py) with a fake ask; no model runs. Drift: unchanged since the anchor.

### tests/unit/test_storage_backends.py
Never-fired 29 of 33 occurrences (a 4, b/infra 0, b/test-defect 0). Purpose: The storage backends at parity: one shared set of operations, two stores. Drift within standing families: unchanged.

- **FilesIndexDrift** — 10 tests, never-fired 10 (a 0, b 0). Judges: Issue #1957: the files store's `index.json` is a copy of each record's id, type, name and updated stamp, and the copy can drift — a hand edit or a git merge leaves it… Drift: unchanged since the anchor.
- **BackendSelection** — 9 tests, never-fired 9 (a 0, b 0). Judges: The storage backends at parity: one shared set of operations, two stores. Drift: unchanged since the anchor.
- **BackendParity** — 4 tests, never-fired 4 (a 0, b 0). Judges: The storage backends at parity: one shared set of operations, two stores. Drift: unchanged since the anchor.
- **TagIndex** — 3 tests, never-fired 3 (a 0, b 0). Judges: The derived tag index behind the data layer's lookups (issue #1962): each backend answers `ids_with_tag` from its index — the SQLite tag table, the files index rows —… Drift: unchanged since the anchor.
- **Migration** — 6 tests, never-fired 2 (a 4, b 0). Judges: The storage backends at parity: one shared set of operations, two stores. Drift: unchanged since the anchor.
- **BackendTiming** — 1 tests, never-fired 1 (a 0, b 0). Judges: Side-by-side timings, reported and never asserted (see module docstring). Drift: unchanged since the anchor.

### tests/unit/test_check_pr.py
Never-fired 28 of 28 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **RunUnits** — 7 tests, never-fired 7 (a 0, b 0). Judges: The per-module unit phase (issue #859, finding 3): every module runs, every module is timed in the log, and a failure names its module without stopping the modules after… Drift: unchanged since the anchor.
- **GuardSteps** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over guard steps (no docstring; from the class name). Drift: unchanged since the anchor.
- **TimingLog** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #2036: every check_pr run appends exactly one timing row (start, end, mode, verdict) to the durable log — pass, fail and killed runs alike — so gate cost is a… Drift: unchanged since the anchor.
- **StepChains** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over step chains (no docstring; from the class name). Drift: unchanged since the anchor.
- **RunSteps** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over run steps (no docstring; from the class name). Drift: unchanged since the anchor.
- **StepChainsAll** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over step chains all (no docstring; from the class name). Drift: unchanged since the anchor.
- **ShardPartition** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over shard partition (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_docs_check.py
Never-fired 28 of 29 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **DocsGuardCatchesDrift** — 26 tests, never-fired 25 (a 1, b 0). Judges: Tests over docs guard catches drift (no docstring; from the class name). Drift: unchanged since the anchor.
- **FieldNotesReader** — 3 tests, never-fired 3 (a 0, b 0). Judges: The route-card reader (tools/field_notes.py) reads the real routes. Drift: unchanged since the anchor.

### tests/unit/test_tween.py
Never-fired 28 of 28 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift within standing families: unchanged.

- **Refusals** — 8 tests, never-fired 8 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **Midpoints** — 5 tests, never-fired 5 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **TheSpec** — 3 tests, never-fired 3 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **Endpoints** — 3 tests, never-fired 3 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **TheLean** — 3 tests, never-fired 3 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **HoldsOutsideTheSpan** — 3 tests, never-fired 3 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.
- **TheBob** — 3 tests, never-fired 3 (a 0, b 0). Judges: The tween painter (issue #864, Gap 2): per-layer tweening for sprite animation, generalised from the Video B production's hand-rolled layer tweens — positions lerped… Drift: unchanged since the anchor.

### tests/unit/test_nodes.py
Never-fired 27 of 27 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift within standing families: unchanged.

- **Status** — 10 tests, never-fired 10 (a 0, b 0). Judges: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift: unchanged since the anchor.
- **Install** — 9 tests, never-fired 9 (a 0, b 0). Judges: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift: unchanged since the anchor.
- **Cli** — 4 tests, never-fired 4 (a 0, b 0). Judges: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift: unchanged since the anchor.
- **Registry** — 3 tests, never-fired 3 (a 0, b 0). Judges: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift: unchanged since the anchor.
- **Installed** — 1 tests, never-fired 1 (a 0, b 0). Judges: `dd nodes`: the shared pack registry, the three-way status read and the pinned install (issue #2024). Drift: unchanged since the anchor.

### tests/unit/test_streams.py
Never-fired 27 of 31 occurrences (a 0, b/infra 4, b/test-defect 0). Purpose: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift within standing families: unchanged.

- **Projection** — 11 tests, never-fired 11 (a 0, b 0). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.
- **LoaderRefusals** — 9 tests, never-fired 9 (a 0, b 0). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.
- **Hazard** — 2 tests, never-fired 2 (a 0, b 0). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.
- **NoStreamsGame** — 2 tests, never-fired 2 (a 0, b 0). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.
- **Loader** — 2 tests, never-fired 2 (a 0, b 0). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.
- **StarterStreams** — 1 tests, never-fired 1 (a 0, b 0). Judges: The starter ships an example streams.yaml (#745, ruled on #738): three streams declared against the starter types as they ship, so the mechanism is in front of a new… Drift: unchanged since the anchor.
- **McpExclude** — 4 tests, never-fired 0 (a 0, b 4). Judges: Streams (`dd.streams/1`): the declaration loader, the read-time projection on the shared data read, the save hazard, and the MCP `exclude` argument. Drift: unchanged since the anchor.

### tests/unit/test_dataset.py
Never-fired 26 of 26 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **DatasetExport** — 11 tests, never-fired 11 (a 0, b 0). Judges: The LoRA dataset holds a game's approved pictures only: seed a subject with a picture in every review state and check the dataset takes exactly the approved ones, with… Drift: unchanged since the anchor.
- **KohyaDatasetConfig** — 10 tests, never-fired 10 (a 0, b 0). Judges: The kohya emission (issue #1013, piece A): a dataset built with kohya=True also carries the sd-scripts dataset config for its folder — the config parses, names the… Drift: unchanged since the anchor.
- **RefsDatasetExport** — 5 tests, never-fired 5 (a 0, b 0). Judges: The ref-pool source (issue #1013): a dataset built from subjects' pools holds every current picture, placed or loose, with its pool provenance in the manifest;… Drift: unchanged since the anchor.

### tests/unit/test_golden.py
Never-fired 26 of 27 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: The golden live runs, offline: the archive store, the timing bands, the shape comparator (with planted drift), and the practice replay itself — the check CI runs so a… Drift within standing families: unchanged.

- **CompareCase** — 9 tests, never-fired 9 (a 0, b 0). Judges: Planted drift: every mutation of a matching shape must be named. Drift: unchanged since the anchor.
- **GoldenExitCase** — 5 tests, never-fired 5 (a 0, b 0). Judges: cmd_golden's exit codes: 0 match, 1 drift, 2 cannot check. Drift: unchanged since the anchor.
- **PreviewShapeCase** — 3 tests, never-fired 3 (a 0, b 0). Judges: #1346: the preview flow owes a film. Drift: unchanged since the anchor.
- **StoreCase** — 3 tests, never-fired 3 (a 0, b 0). Judges: The golden live runs, offline: the archive store, the timing bands, the shape comparator (with planted drift), and the practice replay itself — the check CI runs so a… Drift: unchanged since the anchor.
- **RefusalCase** — 2 tests, never-fired 2 (a 0, b 0). Judges: The two reasons run_check refuses to compare, without replaying. Drift: unchanged since the anchor.
- **CaptureCase** — 2 tests, never-fired 2 (a 0, b 0). Judges: #1345: the capture refuses a film it could not probe — the one moment (reference PC, human watching) where the failure can be caught, instead of archiving a shape whose… Drift: unchanged since the anchor.
- **BandCase** — 1 tests, never-fired 1 (a 0, b 0). Judges: The golden live runs, offline: the archive store, the timing bands, the shape comparator (with planted drift), and the practice replay itself — the check CI runs so a… Drift: unchanged since the anchor.
- **ArchiveCase** — 1 tests, never-fired 1 (a 0, b 0). Judges: The golden live runs, offline: the archive store, the timing bands, the shape comparator (with planted drift), and the practice replay itself — the check CI runs so a… Drift: unchanged since the anchor.
- **ReplayCase** — 1 tests, never-fired 0 (a 1, b 0). Judges: The golden live runs, offline: the archive store, the timing bands, the shape comparator (with planted drift), and the practice replay itself — the check CI runs so a… Drift: unchanged since the anchor.

### tests/unit/test_video_ingest.py
Never-fired 26 of 28 occurrences (a 0, b/infra 2, b/test-defect 0). Purpose: Video ingest (issue #1012): a video becomes citable source material. Drift within standing families: unchanged.

- **VideoIngest** — 10 tests, never-fired 10 (a 0, b 0). Judges: Video ingest (issue #1012): a video becomes citable source material. Drift: unchanged since the anchor.
- **VideoTranscribe** — 4 tests, never-fired 4 (a 0, b 0). Judges: Video ingest (issue #1012): a video becomes citable source material. Drift: unchanged since the anchor.
- **ShortClipSampling** — 3 tests, never-fired 3 (a 0, b 0). Judges: A clip shorter than the sample step is readable; extraction keeps its opening frame instead of reporting that the file produced nothing (#1046). Drift: unchanged since the anchor.
- **TornRecord** — 3 tests, never-fired 3 (a 0, b 0). Judges: A torn record.json is named in plain words and does not hide the other videos (issue #1257). Drift: unchanged since the anchor.
- **Times** — 2 tests, never-fired 2 (a 0, b 0). Judges: Video ingest (issue #1012): a video becomes citable source material. Drift: unchanged since the anchor.
- **VideoScreenText** — 2 tests, never-fired 2 (a 0, b 0). Judges: Video ingest (issue #1012): a video becomes citable source material. Drift: unchanged since the anchor.
- **CandidateStaging** — 1 tests, never-fired 1 (a 0, b 0). Judges: Candidate frames are staged beside the kept frames, not on the system temp disk (issue #1045). Drift: unchanged since the anchor.
- **FrameNameOrder** — 1 tests, never-fired 1 (a 0, b 0). Judges: ffmpeg's %04d names widen, and a string sort would play frame 10000 before frame 9999 (issue #1256). Drift: unchanged since the anchor.
- **VideoMcp** — 2 tests, never-fired 0 (a 0, b 2). Judges: The read-back through the MCP server — the way agents drive DD. Drift: unchanged since the anchor.

### tests/unit/test_treatments.py
Never-fired 25 of 25 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift within standing families: unchanged.

- **Words** — 5 tests, never-fired 5 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **Resolution** — 5 tests, never-fired 5 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **PostApplication** — 5 tests, never-fired 5 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **CompileTreatments** — 3 tests, never-fired 3 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **SceneCheck** — 3 tests, never-fired 3 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **ClipApplication** — 2 tests, never-fired 2 (a 0, b 0). Judges: Authored treatments (issue #2550): the vocabulary's resolution, the words the generative kinds speak, the post kinds' exact application, the scene check's judging, and… Drift: unchanged since the anchor.
- **JobTreatments** — 2 tests, never-fired 2 (a 0, b 0). Judges: The film job on the agent route, with a frame grain treatment standing on the scene: the take is treated by the tooling before it registers, and its entry names the… Drift: unchanged since the anchor.

### tests/unit/test_audio_diarize.py
Never-fired 24 of 24 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Speaker turns and closed-cast attribution (issue #1586, voice slice 6; the diarization follow-on #1064): the diarizer provider boundary, the light diarizer, the… Drift within standing families: unchanged.

- **Attribution** — 8 tests, never-fired 8 (a 0, b 0). Judges: The #1064 acceptance, in the fixture space: two subjects enrolled on the dialogue's two voices; one confirmed, one left proposed; the cast names both. Drift: unchanged since the anchor.
- **DiarizeLeg** — 6 tests, never-fired 6 (a 0, b 0). Judges: Speaker turns and closed-cast attribution (issue #1586, voice slice 6; the diarization follow-on #1064): the diarizer provider boundary, the light diarizer, the… Drift: unchanged since the anchor.
- **DiarizationErrorRate** — 5 tests, never-fired 5 (a 0, b 0). Judges: Speaker turns and closed-cast attribution (issue #1586, voice slice 6; the diarization follow-on #1064): the diarizer provider boundary, the light diarizer, the… Drift: unchanged since the anchor.
- **CheckTurns** — 5 tests, never-fired 5 (a 0, b 0). Judges: Speaker turns and closed-cast attribution (issue #1586, voice slice 6; the diarization follow-on #1064): the diarizer provider boundary, the light diarizer, the… Drift: unchanged since the anchor.

### tests/unit/test_backends.py
Never-fired 24 of 24 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift within standing families: +4 added, −0 gone.

- **Declaration** — 5 tests, never-fired 5 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: unchanged since the anchor.
- **Capabilities** — 5 tests, never-fired 5 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: unchanged since the anchor.
- **AgentSession** — 4 tests, never-fired 4 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: +2 added.
- **PlanningRefusals** — 3 tests, never-fired 3 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: unchanged since the anchor.
- **Cli** — 3 tests, never-fired 3 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: +2 added.
- **JobOfRecord** — 2 tests, never-fired 2 (a 0, b 0). Judges: The substitution seam (issue #1808): registered execution backends behind the run path — the capability derivation and its planning-time refusals, the agent route's… Drift: unchanged since the anchor.
- **McpGenerate** — 2 tests, never-fired 2 (a 0, b 0). Judges: The generate family over one Server: start on the declared agent route, read the standing request, answer it, and watch the job land with the step record on the subject. Drift: unchanged since the anchor.

### tests/unit/test_regionpatch.py
Never-fired 24 of 24 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift within standing families: unchanged.

- **Contract** — 8 tests, never-fired 8 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.
- **ShellRoutes** — 4 tests, never-fired 4 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.
- **Cli** — 4 tests, never-fired 4 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.
- **RefusalsByName** — 4 tests, never-fired 4 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.
- **LineGrammar** — 2 tests, never-fired 2 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.
- **Precondition** — 2 tests, never-fired 2 (a 0, b 0). Judges: Region patches (issue #2091): the declared region binds, the precondition fails as stale, a refusal writes nothing, and the line form's grammar is its shell safety —… Drift: unchanged since the anchor.

### tests/unit/test_vram.py
Never-fired 24 of 24 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **VramGuardFigures** — 8 tests, never-fired 8 (a 0, b 0). Judges: Tests over vram guard figures (no docstring; from the class name). Drift: unchanged since the anchor.
- **VramFitsCells** — 5 tests, never-fired 5 (a 0, b 0). Judges: The VRAM.md table's Fits cells judge against the 16 GB profile's own fit computation (depthdriver.core.profiles.fit). Drift: unchanged since the anchor.
- **VramSyncFigures** — 4 tests, never-fired 4 (a 0, b 0). Judges: The write (issue #2110): restated MiB figures are rendered from the catalog, prose readings are not. Drift: unchanged since the anchor.
- **VramSyncRealFiles** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over vram sync real files (no docstring; from the class name). Drift: unchanged since the anchor.
- **SmokeVramReport** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over smoke vram report (no docstring; from the class name). Drift: unchanged since the anchor.
- **VramGuardRealFiles** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over vram guard real files (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_chain.py
Never-fired 23 of 25 occurrences (a 2, b/infra 0, b/test-defect 0). Purpose: The signal chain: stages, step kinds, cables (Part 7 of the design). Drift within standing families: unchanged.

- **InsertAndSettings** — 11 tests, never-fired 11 (a 0, b 0). Judges: The signal chain: stages, step kinds, cables (Part 7 of the design). Drift: unchanged since the anchor.
- **Stages** — 7 tests, never-fired 5 (a 2, b 0). Judges: The signal chain: stages, step kinds, cables (Part 7 of the design). Drift: unchanged since the anchor.
- **Cables** — 4 tests, never-fired 4 (a 0, b 0). Judges: The signal chain: stages, step kinds, cables (Part 7 of the design). Drift: unchanged since the anchor.
- **BypassedCables** — 2 tests, never-fired 2 (a 0, b 0). Judges: A switched-off step makes nothing, and its own actions are not reported as if it were going to run (issue #1263). Drift: unchanged since the anchor.
- **Kinds** — 1 tests, never-fired 1 (a 0, b 0). Judges: The signal chain: stages, step kinds, cables (Part 7 of the design). Drift: unchanged since the anchor.

### tests/unit/test_colourgate.py
Never-fired 23 of 23 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The colour gate and correction (issue #1112): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a miss it names… Drift within standing families: unchanged.

- **PresenceFloor** — 6 tests, never-fired 6 (a 0, b 0). Judges: Issue #1717: the old floor (0.0002 of the figure) let ~2 px of a locked colour read as present and pass on their median. Drift: unchanged since the anchor.
- **Gate** — 6 tests, never-fired 6 (a 0, b 0). Judges: The colour gate and correction (issue #1112): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a miss it names… Drift: unchanged since the anchor.
- **Correction** — 4 tests, never-fired 4 (a 0, b 0). Judges: The colour gate and correction (issue #1112): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a miss it names… Drift: unchanged since the anchor.
- **SpecLoading** — 4 tests, never-fired 4 (a 0, b 0). Judges: The colour gate and correction (issue #1112): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a miss it names… Drift: unchanged since the anchor.
- **HueWrap** — 3 tests, never-fired 3 (a 0, b 0). Judges: The colour gate and correction (issue #1112): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a miss it names… Drift: unchanged since the anchor.

### tests/unit/test_flatfinish.py
Never-fired 23 of 23 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **TestCleanLonePixels** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over clean lone pixels (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestMajorityVote** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over majority vote (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestCleanLonePixelsVectorised** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #955: the cleanup's per-pixel walk is vectorised; the outputs must stay byte-identical to the walk, which survives above as the reference these tests judge against. Drift: unchanged since the anchor.
- **TestFlatFinishPack** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over flat finish pack (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestPalettePerSubject** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over palette per subject (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestOutline** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over outline (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestShadeSteps** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over shade steps (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestFinishActionsInTheStudio** — 1 tests, never-fired 1 (a 0, b 0). Judges: The four finish steps are real actions: the real backend runs them deterministically, and practice mode fakes each one. Drift: unchanged since the anchor.

### tests/unit/test_markergate.py
Never-fired 23 of 23 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The marker gate (issue #1109): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a defect it names is unproven. Drift within standing families: unchanged.

- **RegionValidation** — 9 tests, never-fired 9 (a 0, b 0). Judges: Issue #1716: a region is validated as data before any box is cut from it. Drift: unchanged since the anchor.
- **Gate** — 7 tests, never-fired 7 (a 0, b 0). Judges: The marker gate (issue #1109): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **SpecLoading** — 5 tests, never-fired 5 (a 0, b 0). Judges: The marker gate (issue #1109): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **StagedSize** — 2 tests, never-fired 2 (a 0, b 0). Judges: The marker gate (issue #1109): every check proven on a planted defect and on a clean sprite — a gate that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.

### tests/unit/test_animate.py
Never-fired 22 of 22 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift within standing families: unchanged.

- **Pure** — 6 tests, never-fired 6 (a 0, b 0). Judges: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift: unchanged since the anchor.
- **Talk** — 5 tests, never-fired 5 (a 0, b 0). Judges: Issue #2545: a talk clip driven by a line's viseme track — the jaw channel sampled from the track, the line's frames then rest, and the mannequin built with a jaw to… Drift: unchanged since the anchor.
- **WithGame** — 4 tests, never-fired 4 (a 0, b 0). Judges: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift: unchanged since the anchor.
- **TalkRender** — 3 tests, never-fired 3 (a 0, b 0). Judges: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift: unchanged since the anchor.
- **Keyframes** — 3 tests, never-fired 3 (a 0, b 0). Judges: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift: unchanged since the anchor.
- **StandIn** — 1 tests, never-fired 1 (a 0, b 0). Judges: Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Drift: unchanged since the anchor.

### tests/unit/test_export_contract.py
Never-fired 22 of 23 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: The export contract (docs/EXPORT.md), pinned. Drift within standing families: +8 added, −0 gone.

- **LiftedKeyTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: pack_contract: the well-known keys lifted out of sections, pinned branch by branch (docs/EXPORT.md, "The lifted keys"). Drift: +8 added.
- **ExportContractTests** — 6 tests, never-fired 5 (a 1, b 0). Judges: The export contract (docs/EXPORT.md), pinned. Drift: unchanged since the anchor.
- **ExportDrawScaleSchema** — 4 tests, never-fired 4 (a 0, b 0). Judges: #1414: the export schema's draw_scale was {type: number} while the type and subject schemas declare an integer with minimum 1 — and the writer behind it (core/store.py)… Drift: unchanged since the anchor.
- **SchemaAgreementTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The export contract (docs/EXPORT.md), pinned. Drift: unchanged since the anchor.
- **ExportRelationsSchema** — 2 tests, never-fired 2 (a 0, b 0). Judges: #1412: relations in a data-export document, through the real validate() entry. Drift: unchanged since the anchor.

### tests/unit/test_brand.py
Never-fired 21 of 21 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Brand assets coverage (#2084): the declaration, the derivation, the prove check. Drift within standing families: unchanged.

- **GlyphCoverageTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: #2148: a surface passes only if the faces that render its text can draw every character in it — DejaVu covers the bracket pair the incident was about and lacks the CJK… Drift: unchanged since the anchor.
- **DeclarationTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: Brand assets coverage (#2084): the declaration, the derivation, the prove check. Drift: unchanged since the anchor.
- **CheckTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Brand assets coverage (#2084): the declaration, the derivation, the prove check. Drift: unchanged since the anchor.
- **DerivationTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: Brand assets coverage (#2084): the declaration, the derivation, the prove check. Drift: unchanged since the anchor.
- **CliTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Brand assets coverage (#2084): the declaration, the derivation, the prove check. Drift: unchanged since the anchor.

### tests/unit/test_drift.py
Never-fired 21 of 21 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift within standing families: unchanged.

- **PlantedDrift** — 5 tests, never-fired 5 (a 0, b 0). Judges: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift: unchanged since the anchor.
- **DeclaredAccessories** — 4 tests, never-fired 4 (a 0, b 0). Judges: The belt declared on the record: the accessories class is measured, and its planted departures name the belt. Drift: unchanged since the anchor.
- **LockedBasis** — 4 tests, never-fired 4 (a 0, b 0). Judges: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift: unchanged since the anchor.
- **UnmeasuredAndConsensus** — 4 tests, never-fired 4 (a 0, b 0). Judges: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift: unchanged since the anchor.
- **AccessoryDeclarations** — 2 tests, never-fired 2 (a 0, b 0). Judges: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift: unchanged since the anchor.
- **TheVerb** — 2 tests, never-fired 2 (a 0, b 0). Judges: Ref-pool drift (issue #1017): pool members and candidates measured against a subject's locked references, proven on planted departures — a check that has never been seen… Drift: unchanged since the anchor.

### tests/unit/test_figurekey.py
Never-fired 21 of 21 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift within standing families: unchanged.

- **KeyFigureTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift: unchanged since the anchor.
- **PaintOutTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift: unchanged since the anchor.
- **EnclosureTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift: unchanged since the anchor.
- **PlausibilityAuditTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift: unchanged since the anchor.
- **CompositeBackTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Figure keying (issue #1110): the keyer proven on the failure shapes it exists for, transcribed as drawn fixtures — a black coat on a near-black plum ground whose pixels… Drift: unchanged since the anchor.

### tests/unit/test_store_flow.py
Never-fired 21 of 21 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **StoreTests** — 10 tests, never-fired 10 (a 0, b 0). Judges: Tests over store tests (no docstring; from the class name). Drift: unchanged since the anchor.
- **FlowTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Tests over flow tests (no docstring; from the class name). Drift: unchanged since the anchor.
- **ProjectFieldTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: #1244 at the store: the stamp, the template copy, the validation. Drift: unchanged since the anchor.

### tests/unit/test_anchors.py
Never-fired 19 of 19 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Sprite anchors (issue #1114): the points staging needs, read from the sprite itself — proven on drawn fixtures whose hands, props and lines sit where the test put them,… Drift within standing families: unchanged.

- **GripAndContact** — 5 tests, never-fired 5 (a 0, b 0). Judges: Sprite anchors (issue #1114): the points staging needs, read from the sprite itself — proven on drawn fixtures whose hands, props and lines sit where the test put them,… Drift: unchanged since the anchor.
- **AnchorsOpVerdict** — 4 tests, never-fired 4 (a 0, b 0). Judges: The anchors op fails the chain when a sprite has no silhouette to read, including when several sprites are passed together (issue #1322). Drift: unchanged since the anchor.
- **PlateBackgrounds** — 4 tests, never-fired 4 (a 0, b 0). Judges: A plate wearing the hand or prop colour (issue #1705): the plate is the silhouette's background, so its mass is background however much of it there is — the colour reads… Drift: unchanged since the anchor.
- **LineAnchors** — 2 tests, never-fired 2 (a 0, b 0). Judges: Sprite anchors (issue #1114): the points staging needs, read from the sprite itself — proven on drawn fixtures whose hands, props and lines sit where the test put them,… Drift: unchanged since the anchor.
- **RegistryEntries** — 2 tests, never-fired 2 (a 0, b 0). Judges: Sprite anchors (issue #1114): the points staging needs, read from the sprite itself — proven on drawn fixtures whose hands, props and lines sit where the test put them,… Drift: unchanged since the anchor.
- **Report** — 2 tests, never-fired 2 (a 0, b 0). Judges: Sprite anchors (issue #1114): the points staging needs, read from the sprite itself — proven on drawn fixtures whose hands, props and lines sit where the test put them,… Drift: unchanged since the anchor.

### tests/unit/test_facereg.py
Never-fired 19 of 19 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Face hold (issue #1106): every gate proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift within standing families: unchanged.

- **HoldGate** — 11 tests, never-fired 11 (a 0, b 0). Judges: Face hold (issue #1106): every gate proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **Basis** — 5 tests, never-fired 5 (a 0, b 0). Judges: Every face read names its silhouette basis, and a comparison across bases is flagged in the verdict (issue #1141). Drift: unchanged since the anchor.
- **FaceRead** — 2 tests, never-fired 2 (a 0, b 0). Judges: Face hold (issue #1106): every gate proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **FaceCropExit** — 1 tests, never-fired 1 (a 0, b 0). Judges: Face hold (issue #1106): every gate proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.

### tests/unit/test_glyphs.py
Never-fired 19 of 20 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: Controller button glyph sets (issue #264, docs/GLYPHS.md). Drift within standing families: unchanged.

- **NormalizeTests** — 13 tests, never-fired 13 (a 0, b 0). Judges: Controller button glyph sets (issue #264, docs/GLYPHS.md). Drift: unchanged since the anchor.
- **GlyphsVersionSchema** — 2 tests, never-fired 2 (a 0, b 0). Judges: #1414: a glyph pack's version carries the same pattern as scenario's and style's version; the glyphs copy was a bare string, so version: "v2" validated against it. Drift: unchanged since the anchor.
- **RenderTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: Controller button glyph sets (issue #264, docs/GLYPHS.md). Drift: unchanged since the anchor.
- **AdoptTests** — 2 tests, never-fired 1 (a 1, b 0). Judges: Controller button glyph sets (issue #264, docs/GLYPHS.md). Drift: unchanged since the anchor.
- **ShippedSetTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Controller button glyph sets (issue #264, docs/GLYPHS.md). Drift: unchanged since the anchor.

### tests/unit/test_godot_testbed.py
Never-fired 19 of 19 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: dd godot testbed: the delivery step (idempotent, hand-edit refusal, removals, link mode) and the shipped testbed's contents. Drift within standing families: unchanged.

- **DeliverTests** — 14 tests, never-fired 14 (a 0, b 0). Judges: dd godot testbed: the delivery step (idempotent, hand-edit refusal, removals, link mode) and the shipped testbed's contents. Drift: unchanged since the anchor.
- **ShippedTestbedTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The testbed DepthDriver ships: the portable core the setup step delivers, with its sample and self-check. Drift: unchanged since the anchor.

### tests/unit/test_rewrite.py
Never-fired 19 of 20 occurrences (a 0, b/infra 1, b/test-defect 0). Purpose: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift within standing families: unchanged.

- **TestCleanupBricks** — 7 tests, never-fired 7 (a 0, b 0). Judges: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift: unchanged since the anchor.
- **TestRuleData** — 6 tests, never-fired 6 (a 0, b 0). Judges: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift: unchanged since the anchor.
- **TestMarchingSquares** — 4 tests, never-fired 4 (a 0, b 0). Judges: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift: unchanged since the anchor.
- **TestToolsAndOps** — 2 tests, never-fired 1 (a 0, b 1). Judges: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift: unchanged since the anchor.
- **TestBrickInclude** — 1 tests, never-fired 1 (a 0, b 0). Judges: Rewrite-rule cleanup bricks + the marching-squares map step: authored pattern-replacement rules over a tile-index grid, composed as bricks, and a data-driven… Drift: unchanged since the anchor.

### tests/unit/test_smoke_why.py
Never-fired 19 of 20 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: ``dd smoke --why`` (issue #356): the read that names which part of a stale case's fingerprint moved — the question that took a hand diff of ledger payloads against git… Drift within standing families: unchanged.

- **WhyTests** — 20 tests, never-fired 19 (a 1, b 0). Judges: ``dd smoke --why`` (issue #356): the read that names which part of a stale case's fingerprint moved — the question that took a hand diff of ledger payloads against git… Drift: unchanged since the anchor.

### tests/unit/test_story_scene.py
Never-fired 19 of 19 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The story-scene starter type (issue #227, docs/design/story-scenes.md). Drift within standing families: +1 added, −1 gone.

- **TemplateShape** — 5 tests, never-fired 5 (a 0, b 0). Judges: The story-scene starter type (issue #227, docs/design/story-scenes.md). Drift: +1 added, −1 gone.
- **PanelArtRest** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #2531: an approved panel picture comes to rest in the subject's own art folder — approval keeps at save, on any write path, not only through the Studio judge — and… Drift: unchanged since the anchor.
- **SlotExport** — 3 tests, never-fired 3 (a 0, b 0). Judges: The character slot in the export (issue #230): the panels lift carries each declared panel's approved picture, and a slot panel's placement and layers, so the game… Drift: unchanged since the anchor.
- **Export** — 2 tests, never-fired 2 (a 0, b 0). Judges: The story-scene starter type (issue #227, docs/design/story-scenes.md). Drift: unchanged since the anchor.
- **Links** — 2 tests, never-fired 2 (a 0, b 0). Judges: The story-scene starter type (issue #227, docs/design/story-scenes.md). Drift: unchanged since the anchor.
- **RoundTrip** — 2 tests, never-fired 2 (a 0, b 0). Judges: The story-scene starter type (issue #227, docs/design/story-scenes.md). Drift: unchanged since the anchor.
- **LayerFormPlan** — 2 tests, never-fired 2 (a 0, b 0). Judges: The generate form's Layer picker: offered where the step holds panels (the slot convention's three layers, empty pick so the backend defaults), absent anywhere else. Drift: unchanged since the anchor.

### tests/unit/test_streams_pipeline.py
Never-fired 19 of 19 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift within standing families: unchanged.

- **StudioLoad** — 6 tests, never-fired 6 (a 0, b 0). Judges: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift: unchanged since the anchor.
- **Plan** — 5 tests, never-fired 5 (a 0, b 0). Judges: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift: unchanged since the anchor.
- **TagPool** — 3 tests, never-fired 3 (a 0, b 0). Judges: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift: unchanged since the anchor.
- **SmokeRecord** — 3 tests, never-fired 3 (a 0, b 0). Judges: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift: unchanged since the anchor.
- **CliRun** — 2 tests, never-fired 2 (a 0, b 0). Judges: Stream exclusion in generation (issue #744, the #738 design's pipeline slice): the tag pool plan() pulls honours the exclusion in force, plan() records… Drift: unchanged since the anchor.

### tests/unit/test_telemetry.py
Never-fired 19 of 24 occurrences (a 5, b/infra 0, b/test-defect 0). Purpose: Telemetry: off by default, spooled verbatim, fire-and-forget. Drift within standing families: unchanged.

- **TelemetryCase** — 19 tests, never-fired 16 (a 3, b 0). Judges: Telemetry: off by default, spooled verbatim, fire-and-forget. Drift: unchanged since the anchor.
- **BenchResultCase** — 4 tests, never-fired 2 (a 2, b 0). Judges: Telemetry: off by default, spooled verbatim, fire-and-forget. Drift: unchanged since the anchor.
- **TelemetryCliCase** — 1 tests, never-fired 1 (a 0, b 0). Judges: Telemetry: off by default, spooled verbatim, fire-and-forget. Drift: unchanged since the anchor.

### tests/unit/test_posevar.py
Never-fired 18 of 18 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift within standing families: unchanged.

- **VariantGate** — 9 tests, never-fired 9 (a 0, b 0). Judges: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift: unchanged since the anchor.
- **PropMeasure** — 4 tests, never-fired 4 (a 0, b 0). Judges: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift: unchanged since the anchor.
- **Loop** — 3 tests, never-fired 3 (a 0, b 0). Judges: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift: unchanged since the anchor.
- **AskExit** — 1 tests, never-fired 1 (a 0, b 0). Judges: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift: unchanged since the anchor.
- **SubjectAccounting** — 1 tests, never-fired 1 (a 0, b 0). Judges: Pose variants (issue #1108): the prop-scale gate and the generate–measure–retry loop, proven on planted defects and on a faithful variant — a check that has never been… Drift: unchanged since the anchor.

### tests/unit/test_profiles.py
Never-fired 18 of 24 occurrences (a 3, b/infra 3, b/test-defect 0). Purpose: Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring. Drift within standing families: unchanged.

- **Shipped** — 6 tests, never-fired 5 (a 1, b 0). Judges: Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring. Drift: unchanged since the anchor.
- **MadeProfiles** — 5 tests, never-fired 5 (a 0, b 0). Judges: Profiles a person builds (the studio's setup writes them): rendered in the shipped shape, validated by the same problems() the CLI check runs, and refused — with nothing… Drift: unchanged since the anchor.
- **Pick** — 4 tests, never-fired 4 (a 0, b 0). Judges: Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring. Drift: unchanged since the anchor.
- **Wiring** — 6 tests, never-fired 3 (a 0, b 3). Judges: Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring. Drift: unchanged since the anchor.
- **Fit** — 3 tests, never-fired 1 (a 2, b 0). Judges: Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring. Drift: unchanged since the anchor.

### tests/unit/test_stylegate.py
Never-fired 18 of 18 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The style gate (issue #1113): a generated picture checked against a locked style profile on the picture as generated. Drift within standing families: unchanged.

- **StyleGateTests** — 12 tests, never-fired 12 (a 0, b 0). Judges: The style gate (issue #1113): a generated picture checked against a locked style profile on the picture as generated. Drift: unchanged since the anchor.
- **StyleGateHonestMeasuresTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The style gate (issue #1113): a generated picture checked against a locked style profile on the picture as generated. Drift: unchanged since the anchor.

### tests/unit/test_assemble.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift within standing families: +3 added, −0 gone.

- **Refusals** — 8 tests, never-fired 8 (a 0, b 0). Judges: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift: unchanged since the anchor.
- **Stacking** — 4 tests, never-fired 4 (a 0, b 0). Judges: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift: unchanged since the anchor.
- **Attachments** — 3 tests, never-fired 3 (a 0, b 0). Judges: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift: unchanged since the anchor.
- **Spec** — 1 tests, never-fired 1 (a 0, b 0). Judges: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift: +2 added.
- **Encode** — 1 tests, never-fired 1 (a 0, b 0). Judges: The assembly painter (issue #864, Gap 4): layered frame-sequence assembly, generalised from the Video B production's hand-rolled layer builder — an ordered stack of… Drift: +1 added.

### tests/unit/test_baseline_growth.py
Never-fired 17 of 18 occurrences (a 0, b/infra 0, b/test-defect 1). Purpose: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift within standing families: unchanged.

- **RefusalForm** — 5 tests, never-fired 5 (a 0, b 0). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.
- **ChainCheck** — 4 tests, never-fired 4 (a 0, b 0). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.
- **TheUnion** — 3 tests, never-fired 3 (a 0, b 0). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.
- **Collect** — 2 tests, never-fired 2 (a 0, b 0). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.
- **TheCommittedTree** — 2 tests, never-fired 2 (a 0, b 0). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.
- **Append** — 2 tests, never-fired 1 (a 0, b 1). Judges: The growth ledger renderer (tools/baseline_growth.py, #2179). Drift: unchanged since the anchor.

### tests/unit/test_grow.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift within standing families: unchanged.

- **Refusals** — 5 tests, never-fired 5 (a 0, b 0). Judges: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift: unchanged since the anchor.
- **StartAndCompletion** — 4 tests, never-fired 4 (a 0, b 0). Judges: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift: unchanged since the anchor.
- **Glow** — 3 tests, never-fired 3 (a 0, b 0). Judges: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift: unchanged since the anchor.
- **MonotonicGrowth** — 3 tests, never-fired 3 (a 0, b 0). Judges: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift: unchanged since the anchor.
- **SeamRegistration** — 2 tests, never-fired 2 (a 0, b 0). Judges: The grow painter (issue #864, Gap 3): growth moments for sprite animation, generalised from the Video B production's hand-rolled stage-up painter — a structure scaling… Drift: unchanged since the anchor.

### tests/unit/test_mesh_review.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **MeshReview** — 17 tests, never-fired 17 (a 0, b 0). Judges: Tests over mesh review (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_migrations.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift within standing families: unchanged.

- **TestRefusals** — 4 tests, never-fired 4 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestLadder** — 4 tests, never-fired 4 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestEncodings** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1855: the migration scan reads the game config itself, so the encoding tolerance stands there too — a byte-order mark is the same file, and another encoding is a… Drift: unchanged since the anchor.
- **TestRegistryFacts** — 2 tests, never-fired 2 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestStatusBothBackends** — 2 tests, never-fired 2 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestCheckOffers** — 1 tests, never-fired 1 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestCli** — 1 tests, never-fired 1 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.
- **TestConfigStep** — 1 tests, never-fired 1 (a 0, b 0). Judges: The migration registry (#1948): the version ladder, the refusals, and the all-or-nothing run. Drift: unchanged since the anchor.

### tests/unit/test_rig_math.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift within standing families: unchanged.

- **Fit** — 4 tests, never-fired 4 (a 0, b 0). Judges: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift: unchanged since the anchor.
- **Motion** — 4 tests, never-fired 4 (a 0, b 0). Judges: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift: unchanged since the anchor.
- **ProximityWeights** — 4 tests, never-fired 4 (a 0, b 0). Judges: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift: unchanged since the anchor.
- **Coverage** — 2 tests, never-fired 2 (a 0, b 0). Judges: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift: unchanged since the anchor.
- **ScriptShape** — 2 tests, never-fired 2 (a 0, b 0). Judges: The Blender script's load-bearing order, pinned as text (the test_animate style): automatic weights, then the coverage check, then the fallback, then the motion proof —… Drift: unchanged since the anchor.
- **SegmentDistance** — 1 tests, never-fired 1 (a 0, b 0). Judges: Rig maths (depthdriver/blender/rig_math.py): fit, proximity weights, coverage, motion verdict. Drift: unchanged since the anchor.

### tests/unit/test_roadmap_check.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The roadmap gate (tools/roadmap_check.py): the locator, the absent-tooling pass, the required-mode failure CI demands (issue #996), the verdict of the real check carried… Drift within standing families: unchanged.

- **ClosureDerived** — 8 tests, never-fired 8 (a 0, b 0). Judges: Issue #1310: a merge closing a cited issue stales the renders at the moment of merge, and no PR CI can see it — the closure does not exist until the merge happens. Drift: unchanged since the anchor.
- **RoadmapCheck** — 6 tests, never-fired 6 (a 0, b 0). Judges: The roadmap gate (tools/roadmap_check.py): the locator, the absent-tooling pass, the required-mode failure CI demands (issue #996), the verdict of the real check carried… Drift: unchanged since the anchor.
- **BlankedDerivation** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #956, read with #1310. Drift: unchanged since the anchor.

### tests/unit/test_route.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: tools/route.py with a fake GitHub: selection derives each issue's address from its record, the routing statement speaks the claims grammar, and no post happens before… Drift within standing families: unchanged.

- **DeriveTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: tools/route.py with a fake GitHub: selection derives each issue's address from its record, the routing statement speaks the claims grammar, and no post happens before… Drift: unchanged since the anchor.
- **SelectionTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: tools/route.py with a fake GitHub: selection derives each issue's address from its record, the routing statement speaks the claims grammar, and no post happens before… Drift: unchanged since the anchor.
- **DeriveStateTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: tools/route.py with a fake GitHub: selection derives each issue's address from its record, the routing statement speaks the claims grammar, and no post happens before… Drift: unchanged since the anchor.
- **RouteActTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: tools/route.py with a fake GitHub: selection derives each issue's address from its record, the routing statement speaks the claims grammar, and no post happens before… Drift: unchanged since the anchor.

### tests/unit/test_tile_seam.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Tile seam pass: the latent-roll maths, and the tile workflow's wiring of it. Drift within standing families: unchanged.

- **RollAndPad** — 5 tests, never-fired 5 (a 0, b 0). Judges: Tile seam pass: the latent-roll maths, and the tile workflow's wiring of it. Drift: unchanged since the anchor.
- **WrapperCalls** — 4 tests, never-fired 4 (a 0, b 0). Judges: The seam model's wrapper, driven the way ComfyUI actually calls it. Drift: unchanged since the anchor.
- **RollOffsets** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tile seam pass: the latent-roll maths, and the tile workflow's wiring of it. Drift: unchanged since the anchor.
- **WrapDecodeCrop** — 3 tests, never-fired 3 (a 0, b 0). Judges: The seamless decode's crop, against ComfyUI's real picture layout. Drift: unchanged since the anchor.
- **WorkflowWiring** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tile seam pass: the latent-roll maths, and the tile workflow's wiring of it. Drift: unchanged since the anchor.

### tests/unit/test_tune.py
Never-fired 17 of 17 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Auto-tune loop (drivers/tune.py) with a fake review and a fake edit. Drift within standing families: unchanged.

- **Tune** — 9 tests, never-fired 9 (a 0, b 0). Judges: Auto-tune loop (drivers/tune.py) with a fake review and a fake edit. Drift: unchanged since the anchor.
- **Cancel** — 4 tests, never-fired 4 (a 0, b 0). Judges: The cancel seam: run_tune checks the callback between turns, and a ComfyCancelled out of an edit propagates as a cancel — never as an 'error' report, and no report is… Drift: unchanged since the anchor.
- **SourceMatch** — 2 tests, never-fired 2 (a 0, b 0). Judges: The tune-source-match addition: a turn that drifted from the starting picture's silhouette earns one match sentence, said once per run. Drift: unchanged since the anchor.
- **StandingLines** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #2065: the caller's standing lines — locked structural lines and re-statements — ride every turn's edit text exactly as written. Drift: unchanged since the anchor.

### tests/unit/test_body_route.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The npc body step's two routes (issue #1218): the mesh route as it always was, and the sprite route — approved body pictures plus a measures read taken from them, every… Drift within standing families: unchanged.

- **SpriteRouteGateTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The sprite route's finish contract, in flow's own states. Drift: unchanged since the anchor.
- **SpriteReadTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The read itself: values with provenance, unmeasured with reasons, and the refusals that keep it honest. Drift: unchanged since the anchor.
- **MeshRouteTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The mesh route is the contract as it stood: an approved mesh finishes the step, and nothing about the sprite option moves it. Drift: unchanged since the anchor.
- **McpSurfaceTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The option's MCP surface: the art-needs map speaks for the sprite route, and body_read / body_route take and show the read. Drift: unchanged since the anchor.
- **ProportionPrimitiveTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: The npc body step's two routes (issue #1218): the mesh route as it always was, and the sprite route — approved body pictures plus a measures read taken from them, every… Drift: unchanged since the anchor.

### tests/unit/test_env_check.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The environment check, tested without a real machine: every probe goes through a fake runner and temp directories, so each fact can be broken one at a time and the check… Drift within standing families: unchanged.

- **EnvCheckWorld** — 11 tests, never-fired 11 (a 0, b 0). Judges: The environment check, tested without a real machine: every probe goes through a fake runner and temp directories, so each fact can be broken one at a time and the check… Drift: unchanged since the anchor.
- **ReportShape** — 3 tests, never-fired 3 (a 0, b 0). Judges: The environment check, tested without a real machine: every probe goes through a fake runner and temp directories, so each fact can be broken one at a time and the check… Drift: unchanged since the anchor.
- **OptionalFacts** — 2 tests, never-fired 2 (a 0, b 0). Judges: The environment check, tested without a real machine: every probe goes through a fake runner and temp directories, so each fact can be broken one at a time and the check… Drift: unchanged since the anchor.

### tests/unit/test_guidecheck.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Verify-against-guide: synthetic guide/frame pairs, the never-warp rule, the practice-mode loop, and the catalog scaffolding for guide-redraw. Drift within standing families: unchanged.

- **CheckGuide** — 11 tests, never-fired 11 (a 0, b 0). Judges: Verify-against-guide: synthetic guide/frame pairs, the never-warp rule, the practice-mode loop, and the catalog scaffolding for guide-redraw. Drift: unchanged since the anchor.
- **SilhouetteBasis** — 4 tests, never-fired 4 (a 0, b 0). Judges: The silhouette's basis (issue #1141): a plate read stands on its corner pixel only while the border ring agrees with it. Drift: unchanged since the anchor.
- **PracticeLoop** — 1 tests, never-fired 1 (a 0, b 0). Judges: Verify-against-guide: synthetic guide/frame pairs, the never-warp rule, the practice-mode loop, and the catalog scaffolding for guide-redraw. Drift: unchanged since the anchor.

### tests/unit/test_ingest.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py, and the studio path built on them (see TestIngestStudio below). Drift within standing families: unchanged.

- **TestSliceGrid** — 7 tests, never-fired 7 (a 0, b 0). Judges: Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py, and the studio path built on them (see TestIngestStudio below). Drift: unchanged since the anchor.
- **TestIngestStudio** — 6 tests, never-fired 6 (a 0, b 0). Judges: The fixture proof: a drawn sheet with known frames goes in through the studio's own doors, and the approval flow treats what lands exactly like made art. Drift: unchanged since the anchor.
- **TestProvenance** — 2 tests, never-fired 2 (a 0, b 0). Judges: Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py, and the studio path built on them (see TestIngestStudio below). Drift: unchanged since the anchor.
- **TestIngestCli** — 1 tests, never-fired 1 (a 0, b 0). Judges: Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py, and the studio path built on them (see TestIngestStudio below). Drift: unchanged since the anchor.

### tests/unit/test_material_maps.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **TestMaterialMapsWiring** — 5 tests, never-fired 5 (a 0, b 0). Judges: Tests over material maps wiring (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestLitPreview** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over lit preview (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestRoughnessMap** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over roughness map (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestEmissiveMap** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over emissive map (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestHeightMap** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over height map (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_stageqa.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Staged-frame measures: the ported production reads proven on planted staging — a figure at a known sole line and height share reads back its numbers, soles that disagree… Drift within standing families: unchanged.

- **Path** — 5 tests, never-fired 5 (a 0, b 0). Judges: Staged-frame measures: the ported production reads proven on planted staging — a figure at a known sole line and height share reads back its numbers, soles that disagree… Drift: unchanged since the anchor.
- **Staging** — 5 tests, never-fired 5 (a 0, b 0). Judges: Staged-frame measures: the ported production reads proven on planted staging — a figure at a known sole line and height share reads back its numbers, soles that disagree… Drift: unchanged since the anchor.
- **WholeCheck** — 4 tests, never-fired 4 (a 0, b 0). Judges: Staged-frame measures: the ported production reads proven on planted staging — a figure at a known sole line and height share reads back its numbers, soles that disagree… Drift: unchanged since the anchor.
- **MeasureFrame** — 2 tests, never-fired 2 (a 0, b 0). Judges: Staged-frame measures: the ported production reads proven on planted staging — a figure at a known sole line and height share reads back its numbers, soles that disagree… Drift: unchanged since the anchor.

### tests/unit/test_voice_block.py
Never-fired 16 of 16 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift within standing families: unchanged.

- **Profile** — 4 tests, never-fired 4 (a 0, b 0). Judges: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift: unchanged since the anchor.
- **RecordShape** — 4 tests, never-fired 4 (a 0, b 0). Judges: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift: unchanged since the anchor.
- **DesignChanges** — 3 tests, never-fired 3 (a 0, b 0). Judges: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift: unchanged since the anchor.
- **Seating** — 3 tests, never-fired 3 (a 0, b 0). Judges: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift: unchanged since the anchor.
- **Situations** — 2 tests, never-fired 2 (a 0, b 0). Judges: The subject voice block (issue #1586, voice slice 4): voice references seated with the reference pool's supersession semantics, the stored profile's lifecycle, voice… Drift: unchanged since the anchor.

### tests/unit/test_cutout.py
Never-fired 15 of 15 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The cutout driver: parts found, claims resolved front-over-back, completions under the visible pixels, the rest layer, and the stack proof — with the two model runs… Drift within standing families: unchanged.

- **BuildRig** — 10 tests, never-fired 10 (a 0, b 0). Judges: The cutout driver: parts found, claims resolved front-over-back, completions under the visible pixels, the rest layer, and the stack proof — with the two model runs… Drift: unchanged since the anchor.
- **Keyed** — 3 tests, never-fired 3 (a 0, b 0). Judges: The cutout driver: parts found, claims resolved front-over-back, completions under the visible pixels, the rest layer, and the stack proof — with the two model runs… Drift: unchanged since the anchor.
- **ParseParts** — 2 tests, never-fired 2 (a 0, b 0). Judges: The cutout driver: parts found, claims resolved front-over-back, completions under the visible pixels, the rest layer, and the stack proof — with the two model runs… Drift: unchanged since the anchor.

### tests/unit/test_driverid.py
Never-fired 15 of 17 occurrences (a 2, b/infra 0, b/test-defect 0). Purpose: The driver identity (issue #1754): a workflow or action case's fingerprint carries which run path its run travels and which version of that path — the code that turns… Drift within standing families: unchanged.

- **DriverPartTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: The part itself: its shape, its kind keying, and the code it names — read off the live derivation, the way a run records it. Drift: unchanged since the anchor.
- **LegPartitionTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The legs partition the run path (issue #2601): each leg's roots stand in its own closure alone, so a gated subtree's code stands in exactly one leg's identity — the core… Drift: unchanged since the anchor.
- **CarrierSetTests** — 5 tests, never-fired 3 (a 2, b 0). Judges: Which cases carry which leg, pinned over the live census (issue #2601): the derivation's carrier rule, read off every case. Drift: unchanged since the anchor.
- **StableSetTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The closure records module constants as stable text; a set's repr is ordered by hash, randomised per process, so a set recorded by repr would give one checkout a… Drift: unchanged since the anchor.

### tests/unit/test_genacct.py
Never-fired 15 of 15 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Generation accounting (issue #1111): every gated attempt recorded against the gates that judged it, read back as a true success rate. Drift within standing families: unchanged.

- **ReportArithmetic** — 6 tests, never-fired 6 (a 0, b 0). Judges: Generation accounting (issue #1111): every gated attempt recorded against the gates that judged it, read back as a true success rate. Drift: unchanged since the anchor.
- **GateOutcomes** — 5 tests, never-fired 5 (a 0, b 0). Judges: Generation accounting (issue #1111): every gated attempt recorded against the gates that judged it, read back as a true success rate. Drift: unchanged since the anchor.
- **LedgerRoundTrip** — 4 tests, never-fired 4 (a 0, b 0). Judges: Generation accounting (issue #1111): every gated attempt recorded against the gates that judged it, read back as a true success rate. Drift: unchanged since the anchor.

### tests/unit/test_jobs.py
Never-fired 15 of 15 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Job event sequence numbers survive the in-memory trim and a reload. Drift within standing families: unchanged.

- **CrossProcess** — 5 tests, never-fired 5 (a 0, b 0). Judges: Two registries on one file (issue #1966): the watcher follows a run it did not start, live, and can ask it to stop. Drift: unchanged since the anchor.
- **MemoryRetention** — 3 tests, never-fired 3 (a 0, b 0). Judges: Finished jobs past KEEP leave memory, and a finished job's events cap at the same 200 the file keeps (issue #1852). Drift: unchanged since the anchor.
- **EventSequence** — 2 tests, never-fired 2 (a 0, b 0). Judges: Job event sequence numbers survive the in-memory trim and a reload. Drift: unchanged since the anchor.
- **SharedFile** — 2 tests, never-fired 2 (a 0, b 0). Judges: Two registries on one file (issue #1847): saves merge, and a second model job is refused while one is still going. Drift: unchanged since the anchor.
- **SeenStamp** — 2 tests, never-fired 2 (a 0, b 0). Judges: The seen stamp (issue #1903): the record the header's finished dot derives from — it rides the job's row, survives the registry file, and a second process's read carries… Drift: unchanged since the anchor.
- **MalformedFile** — 1 tests, never-fired 1 (a 0, b 0). Judges: A jobs file that is valid JSON of the wrong shape starts empty (issue #1848). Drift: unchanged since the anchor.

### tests/unit/test_lipsync.py
Never-fired 15 of 15 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Lip sync (issue #2545): the viseme track derivation, its fit, and the mouth direction words. Drift within standing families: unchanged.

- **Track** — 11 tests, never-fired 11 (a 0, b 0). Judges: Lip sync (issue #2545): the viseme track derivation, its fit, and the mouth direction words. Drift: unchanged since the anchor.
- **Words** — 4 tests, never-fired 4 (a 0, b 0). Judges: Lip sync (issue #2545): the viseme track derivation, its fit, and the mouth direction words. Drift: unchanged since the anchor.

### tests/unit/test_studio_liveness.py
Never-fired 15 of 15 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The studio's liveness (issue #1241): a supervised run's exit is recorded with its cause; the read tells serving from down-recorded from down-unrecorded; and the read… Drift within standing families: unchanged.

- **RecordTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: The studio's liveness (issue #1241): a supervised run's exit is recorded with its cause; the read tells serving from down-recorded from down-unrecorded; and the read… Drift: unchanged since the anchor.
- **StatusTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The studio's liveness (issue #1241): a supervised run's exit is recorded with its cause; the read tells serving from down-recorded from down-unrecorded; and the read… Drift: unchanged since the anchor.
- **CmdStudioTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The studio's liveness (issue #1241): a supervised run's exit is recorded with its cause; the read tells serving from down-recorded from down-unrecorded; and the read… Drift: unchanged since the anchor.

### tests/unit/test_filters_wang.py
Never-fired 14 of 19 occurrences (a 0, b/infra 5, b/test-defect 0). Purpose: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift within standing families: unchanged.

- **Filters** — 7 tests, never-fired 6 (a 0, b 1). Judges: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift: unchanged since the anchor.
- **WangMasks** — 5 tests, never-fired 5 (a 0, b 0). Judges: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift: unchanged since the anchor.
- **FitLikeAndGroup** — 2 tests, never-fired 2 (a 0, b 0). Judges: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift: unchanged since the anchor.
- **FolderDiff** — 2 tests, never-fired 1 (a 0, b 1). Judges: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift: unchanged since the anchor.
- **Ocr** — 3 tests, never-fired 0 (a 0, b 3). Judges: Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here. Drift: unchanged since the anchor.

### tests/unit/test_host_schema.py
Never-fired 14 of 18 occurrences (a 4, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: +3 added, −0 gone.

- **Host** — 10 tests, never-fired 9 (a 1, b 0). Judges: Tests over host (no docstring; from the class name). Drift: unchanged since the anchor.
- **SingleSource** — 5 tests, never-fired 3 (a 2, b 0). Judges: Finding 12: the host defaults are written once (DEFAULTS). Drift: +3 added.
- **Schema** — 3 tests, never-fired 2 (a 1, b 0). Judges: Tests over schema (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_mesh_driver.py
Never-fired 14 of 14 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Mesh/refine driver (drivers/mesh.py): plate framing, stage retry, checks and the keep-file rule. Drift within standing families: unchanged.

- **Judge** — 4 tests, never-fired 4 (a 0, b 0). Judges: Mesh/refine driver (drivers/mesh.py): plate framing, stage retry, checks and the keep-file rule. Drift: unchanged since the anchor.
- **Runs** — 4 tests, never-fired 4 (a 0, b 0). Judges: Mesh/refine driver (drivers/mesh.py): plate framing, stage retry, checks and the keep-file rule. Drift: unchanged since the anchor.
- **Cancel** — 4 tests, never-fired 4 (a 0, b 0). Judges: The cancel seam: run_mesh/run_refine forward the callback into the run's wait, and a ComfyCancelled out of a try propagates — it is not a failed try, and nothing is kept. Drift: unchanged since the anchor.
- **Plate** — 2 tests, never-fired 2 (a 0, b 0). Judges: Mesh/refine driver (drivers/mesh.py): plate framing, stage retry, checks and the keep-file rule. Drift: unchanged since the anchor.

### tests/unit/test_propset.py
Never-fired 14 of 14 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift within standing families: unchanged.

- **StationDefects** — 3 tests, never-fired 3 (a 0, b 0). Judges: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **SpecShape** — 3 tests, never-fired 3 (a 0, b 0). Judges: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **VerticalWhole** — 2 tests, never-fired 2 (a 0, b 0). Judges: The whole stood up: stations run along the silhouette's height, so the span they are divided by is the height too (issue #1706 — the span stayed the width, and a correct… Drift: unchanged since the anchor.
- **CleanSet** — 2 tests, never-fired 2 (a 0, b 0). Judges: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **ColourDefects** — 2 tests, never-fired 2 (a 0, b 0). Judges: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.
- **ChainOp** — 1 tests, never-fired 1 (a 0, b 0). Judges: The gate as a recipe chain op — the surface a generated set answers to after generate + snap. Drift: unchanged since the anchor.
- **SilhouetteDefects** — 1 tests, never-fired 1 (a 0, b 0). Judges: The prop-set gate (issue #1107): every check proven on a planted defect and on a clean set — a check that has never been seen failing on a defect it names is unproven. Drift: unchanged since the anchor.

### tests/unit/test_subject_travel.py
Never-fired 14 of 14 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Single-subject travel (#1016): a subject exported from one game as a bundle and imported into another — whole record, its pictures, the links that can connect, and… Drift within standing families: unchanged.

- **RefusalTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: Single-subject travel (#1016): a subject exported from one game as a bundle and imported into another — whole record, its pictures, the links that can connect, and… Drift: unchanged since the anchor.
- **BundleNamesPanelPictures** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #2531: the travel bundle names an approved panel picture it does not carry — gone under missing, standing in scratch under outside — instead of standing silent… Drift: unchanged since the anchor.
- **RoundTripTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: Single-subject travel (#1016): a subject exported from one game as a bundle and imported into another — whole record, its pictures, the links that can connect, and… Drift: unchanged since the anchor.
- **ExportReportTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Single-subject travel (#1016): a subject exported from one game as a bundle and imported into another — whole record, its pictures, the links that can connect, and… Drift: unchanged since the anchor.
- **ProvenanceFixedId** — 1 tests, never-fired 1 (a 0, b 0). Judges: #1959: a bundle's provenance names the exporting project by its fixed id — a rename between two exports moves `source_game` (the display name) and leaves… Drift: unchanged since the anchor.
- **CliTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: Single-subject travel (#1016): a subject exported from one game as a bundle and imported into another — whole record, its pictures, the links that can connect, and… Drift: unchanged since the anchor.

### tests/unit/test_voice_embed.py
Never-fired 14 of 16 occurrences (a 0, b/infra 2, b/test-defect 0). Purpose: Voice embedding and the consistency read (issue #1586, voice slice 3): the embedder provider boundary, the profile-to-be, and voicecheck in the house judge shape. Drift within standing families: unchanged.

- **VoiceEmbed** — 12 tests, never-fired 12 (a 0, b 0). Judges: Voice embedding and the consistency read (issue #1586, voice slice 3): the embedder provider boundary, the profile-to-be, and voicecheck in the house judge shape. Drift: unchanged since the anchor.
- **VoiceEmbedMcp** — 4 tests, never-fired 2 (a 0, b 2). Judges: Voice embedding and the consistency read (issue #1586, voice slice 3): the embedder provider boundary, the profile-to-be, and voicecheck in the house judge shape. Drift: unchanged since the anchor.

### tests/unit/test_workflow_variants.py
Never-fired 14 of 16 occurrences (a 2, b/infra 0, b/test-defect 0). Purpose: Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and generation correctness for representative workflows (tile-seamless' Scale fix… Drift within standing families: +1 added, −0 gone.

- **Determinism** — 4 tests, never-fired 4 (a 0, b 0). Judges: Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and generation correctness for representative workflows (tile-seamless' Scale fix… Drift: unchanged since the anchor.
- **LoaderFolders** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #1745: a catalog download entry must record the folder the loader that reads the file actually reads — dd setup saves to the recorded folder, and the loader looks… Drift: unchanged since the anchor.
- **Negative** — 3 tests, never-fired 3 (a 0, b 0). Judges: Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and generation correctness for representative workflows (tile-seamless' Scale fix… Drift: unchanged since the anchor.
- **RepresentativeWorkflows** — 3 tests, never-fired 3 (a 0, b 0). Judges: Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and generation correctness for representative workflows (tile-seamless' Scale fix… Drift: +1 added.
- **EveryCatalogWorkflow** — 3 tests, never-fired 1 (a 2, b 0). Judges: Generated API-format workflow variants: determinism, the DD:-inputs-reach-a-node guard, and generation correctness for representative workflows (tile-seamless' Scale fix… Drift: unchanged since the anchor.

### tests/unit/test_audio_ingest.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Audio ingest (issue #1586, voice slice 1): audio becomes citable source material, measured as it lands. Drift within standing families: unchanged.

- **AudioIngest** — 8 tests, never-fired 8 (a 0, b 0). Judges: Audio ingest (issue #1586, voice slice 1): audio becomes citable source material, measured as it lands. Drift: unchanged since the anchor.
- **AudioVideoLegs** — 2 tests, never-fired 2 (a 0, b 0). Judges: Audio ingest (issue #1586, voice slice 1): audio becomes citable source material, measured as it lands. Drift: unchanged since the anchor.
- **AudioMcp** — 2 tests, never-fired 2 (a 0, b 0). Judges: The read-back through the MCP server — the way agents drive DD. Drift: unchanged since the anchor.
- **Citations** — 1 tests, never-fired 1 (a 0, b 0). Judges: Audio ingest (issue #1586, voice slice 1): audio becomes citable source material, measured as it lands. Drift: unchanged since the anchor.

### tests/unit/test_grid_recovery.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **TestGridRecoveryMath** — 10 tests, never-fired 10 (a 0, b 0). Judges: Tests over grid recovery math (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestGridRecoveryWiring** — 3 tests, never-fired 3 (a 0, b 0). Judges: Tests over grid recovery wiring (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_look.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Dedicated tests for imaging.look (issue #954). Drift within standing families: unchanged.

- **Describe** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.look (issue #954). Drift: unchanged since the anchor.
- **RegionsAndLayout** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.look (issue #954). Drift: unchanged since the anchor.
- **SpansAndMask** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.look (issue #954). Drift: unchanged since the anchor.
- **ContrastGridZoom** — 2 tests, never-fired 2 (a 0, b 0). Judges: Dedicated tests for imaging.look (issue #954). Drift: unchanged since the anchor.
- **ProbeAndCount** — 2 tests, never-fired 2 (a 0, b 0). Judges: Dedicated tests for imaging.look (issue #954). Drift: unchanged since the anchor.

### tests/unit/test_message_scan.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift within standing families: unchanged.

- **Redaction** — 3 tests, never-fired 3 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.
- **BracketedForms** — 3 tests, never-fired 3 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.
- **TrailerForm** — 3 tests, never-fired 3 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.
- **RegistryShape** — 1 tests, never-fired 1 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.
- **TheLiteralStandsNowhere** — 1 tests, never-fired 1 (a 0, b 0). Judges: The guard's own tree carries none of the strings it refuses: not the module, not the gate that runs it, not this test file. Drift: unchanged since the anchor.
- **CleanMessages** — 1 tests, never-fired 1 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.
- **HousePrivateName** — 1 tests, never-fired 1 (a 0, b 0). Judges: Unit tests for tools/message_scan.py — the commit-message scan for the strings that must not travel in a commit message (issue #2133). Drift: unchanged since the anchor.

### tests/unit/test_recolour.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The described colour change, made exactly: the ask parser's conservatism, the selective recolour's exactness (only the source colour's pixels change, shading survives),… Drift within standing families: unchanged.

- **RecolourTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: The described colour change, made exactly: the ask parser's conservatism, the selective recolour's exactness (only the source colour's pixels change, shading survives),… Drift: unchanged since the anchor.
- **ParseTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The described colour change, made exactly: the ask parser's conservatism, the selective recolour's exactness (only the source colour's pixels change, shading survives),… Drift: unchanged since the anchor.
- **PaletteTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The described colour change, made exactly: the ask parser's conservatism, the selective recolour's exactness (only the source colour's pixels change, shading survives),… Drift: unchanged since the anchor.
- **SignatureTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The described colour change, made exactly: the ask parser's conservatism, the selective recolour's exactness (only the source colour's pixels change, shading survives),… Drift: unchanged since the anchor.

### tests/unit/test_release_check.py
Never-fired 13 of 15 occurrences (a 0, b/infra 1, b/test-defect 1). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **ReleaseCheck** — 15 tests, never-fired 13 (a 0, b 2). Judges: Tests over release check (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_run_batching.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The run batching planner (tools/run_batching.py, issue #2030). Drift within standing families: unchanged.

- **InterleavedTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.
- **InputShapeTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.
- **UndeclaredTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.
- **PriorityBandTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.
- **MultiModelTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.
- **SingleModelTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: The run batching planner (tools/run_batching.py, issue #2030). Drift: unchanged since the anchor.

### tests/unit/test_scene_panels.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Story scenes: the panel graph is validated by `dd check` (issue #2120). Drift within standing families: unchanged.

- **PanelGraph** — 11 tests, never-fired 11 (a 0, b 0). Judges: Story scenes: the panel graph is validated by `dd check` (issue #2120). Drift: unchanged since the anchor.
- **PanelGraphShapes** — 2 tests, never-fired 2 (a 0, b 0). Judges: The helper's own shapes, read straight off a record dict. Drift: unchanged since the anchor.

### tests/unit/test_store_concurrency.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The subject store's cross-process concurrency contract (issue #1947). Drift within standing families: +1 added, −0 gone.

- **ContractOnBothBackends** — 7 tests, never-fired 7 (a 0, b 0). Judges: The merge/refuse contract, in-process, on each backend in turn. Drift: +1 added.
- **TwoProcesses** — 4 tests, never-fired 4 (a 0, b 0). Judges: The evidence standard's own shape: real processes, stale reads. Drift: unchanged since the anchor.
- **BackendRevisionCheck** — 2 tests, never-fired 2 (a 0, b 0). Judges: The conditional write itself, at the backend's own face. Drift: unchanged since the anchor.

### tests/unit/test_stripgrid.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The strip grid check (issue #1014): a frames strip is measured against the even grid the flatanim handler slices by, before slicing is trusted. Drift within standing families: unchanged.

- **StripGridCheck** — 13 tests, never-fired 13 (a 0, b 0). Judges: The strip grid check (issue #1014): a frames strip is measured against the even grid the flatanim handler slices by, before slicing is trusted. Drift: unchanged since the anchor.

### tests/unit/test_triage_page.py
Never-fired 13 of 13 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The triage dashboard build: parsing, rendering, and the CLI contract. Drift within standing families: unchanged.

- **RunTriageTest** — 5 tests, never-fired 5 (a 0, b 0). Judges: The triage dashboard build: parsing, rendering, and the CLI contract. Drift: unchanged since the anchor.
- **MachineryNoteTest** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #2233: the page names the machinery in the executable's own words (its --version) — never from a scan of this builder's environment, whose packages are not… Drift: unchanged since the anchor.
- **ParseTest** — 3 tests, never-fired 3 (a 0, b 0). Judges: The triage dashboard build: parsing, rendering, and the CLI contract. Drift: unchanged since the anchor.
- **RenderTest** — 1 tests, never-fired 1 (a 0, b 0). Judges: The triage dashboard build: parsing, rendering, and the CLI contract. Drift: unchanged since the anchor.

### tests/unit/test_wfc.py
Never-fired 13 of 16 occurrences (a 0, b/infra 3, b/test-defect 0). Purpose: WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained completion, plain-words contradictions, and the overlapping model. Drift within standing families: unchanged.

- **TestSimpleTiled** — 7 tests, never-fired 7 (a 0, b 0). Judges: WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained completion, plain-words contradictions, and the overlapping model. Drift: unchanged since the anchor.
- **TestOverlapping** — 4 tests, never-fired 4 (a 0, b 0). Judges: WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained completion, plain-words contradictions, and the overlapping model. Drift: unchanged since the anchor.
- **TestDerivedAdjacency** — 2 tests, never-fired 2 (a 0, b 0). Judges: WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained completion, plain-words contradictions, and the overlapping model. Drift: unchanged since the anchor.
- **TestCommands** — 3 tests, never-fired 0 (a 0, b 3). Judges: WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained completion, plain-words contradictions, and the overlapping model. Drift: unchanged since the anchor.

### tests/unit/test_coupling.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The coupling tool (tools/coupling.py, issue #2112): the advance guards are the pattern's safety — a partner is fast-forwarded only when it stands clean on its declared… Drift within standing families: unchanged.

- **CouplingAdvanceTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: Layout per test: <tmp>/host (the consumer repo), <tmp>/Partner (a clone of <tmp>/origin), so the declared sibling default resolves the partner with no config at all. Drift: unchanged since the anchor.
- **VenvCouplingScopeTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: An advance refreshes only the venv coupled to the tree that advanced — never a venv coupled to another checkout. Drift: unchanged since the anchor.
- **CouplingStampTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: roadmap_check's stamp: a venv carrying the coupling marker names the coupled tree's live HEAD; a venv without one earns no stamp. Drift: unchanged since the anchor.
- **CouplingConfigTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The config half, where the host's git keeps repo-local keys. Drift: unchanged since the anchor.

### tests/unit/test_dialog.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Dialog assembly and the smoothness read (issue #1586, voice slice 7): the assembly's side of the contract (two-pass loudnorm to a stated target, true-silence gaps,… Drift within standing families: unchanged.

- **TestSabotage** — 7 tests, never-fired 7 (a 0, b 0). Judges: dialogcheck over hand-built renders: each defect planted, each caught by name. Drift: unchanged since the anchor.
- **TestAssembly** — 5 tests, never-fired 5 (a 0, b 0). Judges: Dialog assembly and the smoothness read (issue #1586, voice slice 7): the assembly's side of the contract (two-pass loudnorm to a stated target, true-silence gaps,… Drift: unchanged since the anchor.

### tests/unit/test_godot_trial.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: dd godot trial: the self-contained trial folder — a real trial game, its export and its art, built inside a Godot project that has no DepthDriver of its own; refresh… Drift within standing families: +1 added, −0 gone.

- **TrialTests** — 12 tests, never-fired 12 (a 0, b 0). Judges: dd godot trial: the self-contained trial folder — a real trial game, its export and its art, built inside a Godot project that has no DepthDriver of its own; refresh… Drift: +1 added.

### tests/unit/test_imaging_mask.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Dedicated tests for the mask helpers and the keep-interior shrink. Drift within standing families: unchanged.

- **MaskGeometry** — 9 tests, never-fired 9 (a 0, b 0). Judges: Dedicated tests for the mask helpers and the keep-interior shrink. Drift: unchanged since the anchor.
- **KeepInterior** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for the mask helpers and the keep-interior shrink. Drift: unchanged since the anchor.

### tests/unit/test_notproven.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift within standing families: unchanged.

- **TaxonomyTraits** — 3 tests, never-fired 3 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.
- **Helper** — 3 tests, never-fired 3 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.
- **StudioSurfaces** — 3 tests, never-fired 3 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.
- **ReviewResult** — 1 tests, never-fired 1 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.
- **RunCheck** — 1 tests, never-fired 1 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.
- **VerifyShapedCheckers** — 1 tests, never-fired 1 (a 0, b 0). Judges: The `notProven` list (core/notproven.py) and the QA taxonomy traits. Drift: unchanged since the anchor.

### tests/unit/test_referential.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Referential integrity: the remove-subject operation and the sweep that names stored references whose target is gone (issue #1954). Drift within standing families: unchanged.

- **Referential** — 10 tests, never-fired 10 (a 0, b 0). Judges: Referential integrity: the remove-subject operation and the sweep that names stored references whose target is gone (issue #1954). Drift: unchanged since the anchor.
- **BackendDelete** — 2 tests, never-fired 2 (a 0, b 0). Judges: Referential integrity: the remove-subject operation and the sweep that names stored references whose target is gone (issue #1954). Drift: unchanged since the anchor.

### tests/unit/test_resolve_generated.py
Never-fired 12 of 12 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift within standing families: unchanged.

- **Registry** — 5 tests, never-fired 5 (a 0, b 0). Judges: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift: unchanged since the anchor.
- **TableSplice** — 3 tests, never-fired 3 (a 0, b 0). Judges: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift: unchanged since the anchor.
- **DeletedByOneSide** — 2 tests, never-fired 2 (a 0, b 0). Judges: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift: unchanged since the anchor.
- **SetupDrivers** — 1 tests, never-fired 1 (a 0, b 0). Judges: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift: unchanged since the anchor.
- **MergeDriver** — 1 tests, never-fired 1 (a 0, b 0). Judges: The generated-file merge resolver (tools/resolve_generated.py), the merge driver that refuses mid-merge (tools/merge_driver_generated.py) and the per-clone wiring… Drift: unchanged since the anchor.

### tests/unit/test_rig_driver.py
Never-fired 12 of 13 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: Rig driver (drivers/rig.py): build_blend's plumbing with the Blender run faked. Drift within standing families: unchanged.

- **BuildBlend** — 10 tests, never-fired 9 (a 1, b 0). Judges: Rig driver (drivers/rig.py): build_blend's plumbing with the Blender run faked. Drift: unchanged since the anchor.
- **RunRig** — 3 tests, never-fired 3 (a 0, b 0). Judges: _run_rig's parsing contract: the verdict is data, on success and on failure alike. Drift: unchanged since the anchor.

### tests/unit/test_sequence.py
Never-fired 12 of 13 occurrences (a 0, b/infra 1, b/test-defect 0). Purpose: Frame sequences: temporal palette hysteresis (snap-seq) and colour lock. Drift within standing families: unchanged.

- **TestHysteresis** — 5 tests, never-fired 5 (a 0, b 0). Judges: Frame sequences: temporal palette hysteresis (snap-seq) and colour lock. Drift: unchanged since the anchor.
- **TestColourLock** — 4 tests, never-fired 4 (a 0, b 0). Judges: Frame sequences: temporal palette hysteresis (snap-seq) and colour lock. Drift: unchanged since the anchor.
- **TestSharedPaletteBinning** — 3 tests, never-fired 3 (a 0, b 0). Judges: Issue #990: palette learning over ~1M unique colours took minutes because k-means seeding + Lloyd scale with the unique-colour count. Drift: unchanged since the anchor.
- **TestWiring** — 1 tests, never-fired 0 (a 0, b 1). Judges: Frame sequences: temporal palette hysteresis (snap-seq) and colour lock. Drift: unchanged since the anchor.

### tests/unit/test_building_views.py
Never-fired 11 of 14 occurrences (a 3, b/infra 0, b/test-defect 0). Purpose: Linked building views (issue #269): a building subject declares its views (exterior, interiors) and its doors on one step; each view's picture is made on that step, a… Drift within standing families: unchanged.

- **ViewSetFlow** — 4 tests, never-fired 4 (a 0, b 0). Judges: The completeness story: declared views without an approved picture made for them block the step's finish, named one by one. Drift: unchanged since the anchor.
- **ViewGeneration** — 4 tests, never-fired 3 (a 1, b 0). Judges: Generation through the real backend with a fake ComfyUI: a view's own words reach the prompt, a based-on view lends its approved picture, and the refusals speak plainly. Drift: unchanged since the anchor.
- **ViewFormPlan** — 2 tests, never-fired 2 (a 0, b 0). Judges: The generate form's View picker: offered where the step declares views (defaulting to the first unfinished one), absent anywhere else. Drift: unchanged since the anchor.
- **TemplateShape** — 1 tests, never-fired 1 (a 0, b 0). Judges: Linked building views (issue #269): a building subject declares its views (exterior, interiors) and its doors on one step; each view's picture is made on that step, a… Drift: unchanged since the anchor.
- **ViewSetExport** — 3 tests, never-fired 1 (a 2, b 0). Judges: The export lift: the set rides the subject document with roles, the approved pictures' file names, and the doors' routing. Drift: unchanged since the anchor.

### tests/unit/test_normal_map.py
Never-fired 11 of 11 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **TestNormalMapMath** — 7 tests, never-fired 7 (a 0, b 0). Judges: Tests over normal map math (no docstring; from the class name). Drift: unchanged since the anchor.
- **TestNormalMapWiring** — 4 tests, never-fired 4 (a 0, b 0). Judges: Tests over normal map wiring (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_notation.py
Never-fired 11 of 11 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift within standing families: +1 added, −0 gone.

- **ProblemsCase** — 3 tests, never-fired 3 (a 0, b 0). Judges: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift: unchanged since the anchor.
- **ParseRenderCase** — 3 tests, never-fired 3 (a 0, b 0). Judges: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift: unchanged since the anchor.
- **ScaleTimesCase** — 2 tests, never-fired 2 (a 0, b 0). Judges: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift: unchanged since the anchor.
- **WordsCase** — 2 tests, never-fired 2 (a 0, b 0). Judges: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift: unchanged since the anchor.
- **SceneCheckCase** — 1 tests, never-fired 1 (a 0, b 0). Judges: The action notation (issue #2585): parse, canonical render, check, words, and the time-scale transform. Drift: +1 added.

### tests/unit/test_ocr.py
Never-fired 11 of 11 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Dedicated tests for imaging.ocr (issue #954). Drift within standing families: unchanged.

- **Analyse** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.ocr (issue #954). Drift: unchanged since the anchor.
- **Words** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.ocr (issue #954). Drift: unchanged since the anchor.
- **Rating** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.ocr (issue #954). Drift: unchanged since the anchor.
- **Binary** — 2 tests, never-fired 2 (a 0, b 0). Judges: Dedicated tests for imaging.ocr (issue #954). Drift: unchanged since the anchor.

### tests/unit/test_smear.py
Never-fired 11 of 11 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift within standing families: unchanged.

- **Palette** — 3 tests, never-fired 3 (a 0, b 0). Judges: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift: unchanged since the anchor.
- **Refusals** — 2 tests, never-fired 2 (a 0, b 0). Judges: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift: unchanged since the anchor.
- **Graduation** — 2 tests, never-fired 2 (a 0, b 0). Judges: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift: unchanged since the anchor.
- **TrailingSide** — 2 tests, never-fired 2 (a 0, b 0). Judges: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift: unchanged since the anchor.
- **Ghosts** — 2 tests, never-fired 2 (a 0, b 0). Judges: The smear painter (issue #864, Gap 1): a motion smear and ghost afterimages for a sprite travelling an elliptical path, generalised from the Video B production's… Drift: unchanged since the anchor.

### tests/unit/test_workflow_pairs.py
Never-fired 11 of 11 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The still/edit pair guard (issue #934): the catalog's twins are derived, the committed pairs agree on their backbone, a planted divergence is named, and the exemption… Drift within standing families: unchanged.

- **PlantedDivergence** — 4 tests, never-fired 4 (a 0, b 0). Judges: The still/edit pair guard (issue #934): the catalog's twins are derived, the committed pairs agree on their backbone, a planted divergence is named, and the exemption… Drift: unchanged since the anchor.
- **ExemptionHonesty** — 3 tests, never-fired 3 (a 0, b 0). Judges: The still/edit pair guard (issue #934): the catalog's twins are derived, the committed pairs agree on their backbone, a planted divergence is named, and the exemption… Drift: unchanged since the anchor.
- **PairDerivation** — 2 tests, never-fired 2 (a 0, b 0). Judges: The still/edit pair guard (issue #934): the catalog's twins are derived, the committed pairs agree on their backbone, a planted divergence is named, and the exemption… Drift: unchanged since the anchor.
- **CommittedPairs** — 2 tests, never-fired 2 (a 0, b 0). Judges: The still/edit pair guard (issue #934): the catalog's twins are derived, the committed pairs agree on their backbone, a planted divergence is named, and the exemption… Drift: unchanged since the anchor.

### tests/unit/test_census.py
Never-fired 10 of 10 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Object-state tracking + station census (issue #1085). Drift within standing families: unchanged.

- **Census** — 4 tests, never-fired 4 (a 0, b 0). Judges: Object-state tracking + station census (issue #1085). Drift: unchanged since the anchor.
- **Classify** — 4 tests, never-fired 4 (a 0, b 0). Judges: Object-state tracking + station census (issue #1085). Drift: unchanged since the anchor.
- **Track** — 1 tests, never-fired 1 (a 0, b 0). Judges: Object-state tracking + station census (issue #1085). Drift: unchanged since the anchor.
- **Cli** — 1 tests, never-fired 1 (a 0, b 0). Judges: Object-state tracking + station census (issue #1085). Drift: unchanged since the anchor.

### tests/unit/test_judgeid.py
Never-fired 10 of 10 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The judge identity (issue #717): a case's fingerprint carries which judge read its result AND which version of that judge — the code behind its verdict, and for reviewed… Drift within standing families: unchanged.

- **IdentityTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: The judge identity (issue #717): a case's fingerprint carries which judge read its result AND which version of that judge — the code behind its verdict, and for reviewed… Drift: unchanged since the anchor.
- **ClosureTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The source closure itself: what a verdict path reaches is in, what it does not reach is out, and module constants it reads are carried as values. Drift: unchanged since the anchor.
- **CasePartTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: Every derived case carries its judge's identity as the judge part of its fingerprint, with the review component present exactly on the cases the review reads. Drift: unchanged since the anchor.

### tests/unit/test_seam_proof.py
Never-fired 10 of 12 occurrences (a 0, b/infra 2, b/test-defect 0). Purpose: Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with a broken edge fails with the failure at the seams; a set with a damaged interior fails as an… Drift within standing families: unchanged.

- **TestBrokenSetsFailWhereTheyBreak** — 4 tests, never-fired 4 (a 0, b 0). Judges: Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with a broken edge fails with the failure at the seams; a set with a damaged interior fails as an… Drift: unchanged since the anchor.
- **TestPerfectSetsPass** — 4 tests, never-fired 4 (a 0, b 0). Judges: Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with a broken edge fails with the failure at the seams; a set with a damaged interior fails as an… Drift: unchanged since the anchor.
- **TestPlateauProperty** — 2 tests, never-fired 2 (a 0, b 0). Judges: Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with a broken edge fails with the failure at the seams; a set with a damaged interior fails as an… Drift: unchanged since the anchor.
- **TestCommand** — 2 tests, never-fired 0 (a 0, b 2). Judges: Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with a broken edge fails with the failure at the seams; a set with a damaged interior fails as an… Drift: unchanged since the anchor.

### tests/unit/test_app_bundle_check.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: tools/app_bundle_check.py: the studio bundle's standing verify. Drift within standing families: unchanged.

- **StandingVerify** — 9 tests, never-fired 9 (a 0, b 0). Judges: tools/app_bundle_check.py: the studio bundle's standing verify. Drift: unchanged since the anchor.

### tests/unit/test_build_app.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: tools/build_app.py: the dependency currency proof behind --check. Drift within standing families: unchanged.

- **DepsCurrent** — 7 tests, never-fired 7 (a 0, b 0). Judges: tools/build_app.py: the dependency currency proof behind --check. Drift: unchanged since the anchor.
- **EnsureDeps** — 2 tests, never-fired 2 (a 0, b 0). Judges: tools/build_app.py: the dependency currency proof behind --check. Drift: unchanged since the anchor.

### tests/unit/test_catalog_forms.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Studio forms derived from the catalog: the DD input declarations behind the adjust panel, the setting keys derived from them, and the form plan a catalog action's fields… Drift within standing families: unchanged.

- **DdInputDeclarations** — 4 tests, never-fired 4 (a 0, b 0). Judges: Studio forms derived from the catalog: the DD input declarations behind the adjust panel, the setting keys derived from them, and the form plan a catalog action's fields… Drift: unchanged since the anchor.
- **FormPlan** — 3 tests, never-fired 3 (a 0, b 0). Judges: The pure form plan (web/js/form_plan.js) driven in node: each declared input type maps to its control with defaults/ranges/choices, a synthetic action yields a complete… Drift: unchanged since the anchor.
- **KindWords** — 1 tests, never-fired 1 (a 0, b 0). Judges: Every workflow kind in the catalog has its plain word in KIND_WORDS. Drift: unchanged since the anchor.
- **CommandFields** — 1 tests, never-fired 1 (a 0, b 0). Judges: The fields the studio form is built from: catalog hints ride through commands() untouched, and a synthetic action's varied fields all survive. Drift: unchanged since the anchor.

### tests/unit/test_changelog.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The SQLite change record and the readable changelog rendered from it. Drift within standing families: unchanged.

- **ChangelogExport** — 4 tests, never-fired 4 (a 0, b 0). Judges: The SQLite change record and the readable changelog rendered from it. Drift: unchanged since the anchor.
- **ChangeRecord** — 3 tests, never-fired 3 (a 0, b 0). Judges: The SQLite change record and the readable changelog rendered from it. Drift: unchanged since the anchor.
- **HookInstall** — 2 tests, never-fired 2 (a 0, b 0). Judges: The SQLite change record and the readable changelog rendered from it. Drift: unchanged since the anchor.

### tests/unit/test_export_staleness.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Export staleness (issue #1955): a sent subject edited since its send. Drift within standing families: unchanged.

- **ExportStaleness** — 9 tests, never-fired 9 (a 0, b 0). Judges: Export staleness (issue #1955): a sent subject edited since its send. Drift: unchanged since the anchor.

### tests/unit/test_find_flagged.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: (no module docstring; the module's tests are grouped by class below) Drift within standing families: unchanged.

- **LineHits** — 6 tests, never-fired 6 (a 0, b 0). Judges: Tests over line hits (no docstring; from the class name). Drift: unchanged since the anchor.
- **MainRuns** — 2 tests, never-fired 2 (a 0, b 0). Judges: Tests over main runs (no docstring; from the class name). Drift: unchanged since the anchor.
- **GuardHint** — 1 tests, never-fired 1 (a 0, b 0). Judges: Tests over guard hint (no docstring; from the class name). Drift: unchanged since the anchor.

### tests/unit/test_floor_check.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The Python-floor guard (tools/floor_check.py, issue #1687). Drift within standing families: unchanged.

- **FloorGuardNames** — 5 tests, never-fired 5 (a 0, b 0). Judges: The Python-floor guard (tools/floor_check.py, issue #1687). Drift: unchanged since the anchor.
- **FloorGuardLookalikes** — 2 tests, never-fired 2 (a 0, b 0). Judges: The Python-floor guard (tools/floor_check.py, issue #1687). Drift: unchanged since the anchor.
- **FloorGuardSyntax** — 2 tests, never-fired 2 (a 0, b 0). Judges: The Python-floor guard (tools/floor_check.py, issue #1687). Drift: unchanged since the anchor.

### tests/unit/test_geometric_judges.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Planted proofs for issue #1767: the smoke cases whose purpose is a geometric claim about a fixture the suite draws itself — the segment case's mask, the composition… Drift within standing families: unchanged.

- **MaskPlacementTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The segment case asks for the figure's head. Drift: unchanged since the anchor.
- **GuideProofTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The planted pair the guide wiring stands on: a drawing that keeps the guide's figure passes the guide judge; a drawing whose figure departs from it fails the guide judge… Drift: unchanged since the anchor.
- **FramesProofTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The frames case promises the same figure at the same size and in the same position in every frame. Drift: unchanged since the anchor.

### tests/unit/test_marching.py
Never-fired 9 of 9 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Dedicated tests for imaging.marching (issue #954). Drift within standing families: unchanged.

- **Table** — 4 tests, never-fired 4 (a 0, b 0). Judges: Dedicated tests for imaging.marching (issue #954). Drift: unchanged since the anchor.
- **Dress** — 3 tests, never-fired 3 (a 0, b 0). Judges: Dedicated tests for imaging.marching (issue #954). Drift: unchanged since the anchor.
- **CellsAndTileset** — 2 tests, never-fired 2 (a 0, b 0). Judges: Dedicated tests for imaging.marching (issue #954). Drift: unchanged since the anchor.

### tests/unit/test_mesh.py
Never-fired 9 of 10 occurrences (a 0, b/infra 1, b/test-defect 0). Purpose: The .glb single-body check, on meshes written here. Drift within standing families: unchanged.

- **Glb** — 10 tests, never-fired 9 (a 0, b 1). Judges: The .glb single-body check, on meshes written here. Drift: unchanged since the anchor.

### tests/unit/test_mesh_judging_bound.py
Never-fired 9 of 11 occurrences (a 0, b/infra 0, b/test-defect 2). Purpose: The mesh judging bound (#2092): the corroboration context is built once per entry, its expensive measurements are computed once per context, and the geometry is bounded… Drift within standing families: unchanged.

- **ContextReuse** — 3 tests, never-fired 3 (a 0, b 0). Judges: One context build per entry, however many rows the entry has. Drift: unchanged since the anchor.
- **OversizedBound** — 3 tests, never-fired 3 (a 0, b 0). Judges: The geometry bound, on a mesh past the raster's face limit. Drift: unchanged since the anchor.
- **BeforeIdentity** — 5 tests, never-fired 3 (a 0, b 2). Judges: The small-mesh battery, byte for byte against the pre-fix tree. Drift: unchanged since the anchor.

### tests/unit/test_audio_batch.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Batch composition over the voice pipeline, and the canon backfill (issue #1586, voice slice 8; the backfill is #1063's remainder). Drift within standing families: unchanged.

- **MixedBatch** — 3 tests, never-fired 3 (a 0, b 0). Judges: One clean source, one the providers never reach, one corrupt. Drift: unchanged since the anchor.
- **BackfillMiniature** — 3 tests, never-fired 3 (a 0, b 0). Judges: The backfill's disposition logic on a miniature store: one video with a soundtrack, one without. Drift: unchanged since the anchor.
- **AttributeAndOffer** — 1 tests, never-fired 1 (a 0, b 0). Judges: The composition with the subject voice block: attribution over a closed cast, and the embedding leg's spans offered — proposed, never auto-confirmed, and never moving a… Drift: unchanged since the anchor.
- **BatchMcp** — 1 tests, never-fired 1 (a 0, b 0). Judges: The batch through the MCP server — the way agents drive DD. Drift: unchanged since the anchor.

### tests/unit/test_audio_transcribe.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Audio transcription (issue #1586, voice slice 2; #1063's audio leg): an ingested audio source's transcript step, over the video family's provider boundary. Drift within standing families: unchanged.

- **AudioTranscribe** — 5 tests, never-fired 5 (a 0, b 0). Judges: Audio transcription (issue #1586, voice slice 2; #1063's audio leg): an ingested audio source's transcript step, over the video family's provider boundary. Drift: unchanged since the anchor.
- **CommandSplit** — 2 tests, never-fired 2 (a 0, b 0). Judges: The command template's split: POSIX rules eat Windows backslashes, so the Windows branch must keep real laptop paths whole. Drift: unchanged since the anchor.
- **AudioTranscribeMcp** — 1 tests, never-fired 1 (a 0, b 0). Judges: Audio transcription (issue #1586, voice slice 2; #1063's audio leg): an ingested audio source's transcript step, over the video family's provider boundary. Drift: unchanged since the anchor.

### tests/unit/test_export_many.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Store.export_many: the batch export (issue #1963). Drift within standing families: unchanged.

- **ExportManyContract** — 4 tests, never-fired 4 (a 0, b 0). Judges: Store.export_many: the batch export (issue #1963). Drift: unchanged since the anchor.
- **ExportManyParity** — 2 tests, never-fired 2 (a 0, b 0). Judges: The batch result is the loop result, byte for byte. Drift: unchanged since the anchor.
- **ExportManyWrites** — 2 tests, never-fired 2 (a 0, b 0). Judges: The write counts, counted by wrapping the store's file writer. Drift: unchanged since the anchor.

### tests/unit/test_hardware.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The studio's Hardware surface (#539): this PC, its profiles, making a new one, and the license gate in front of any download. Drift within standing families: unchanged.

- **RealMode** — 4 tests, never-fired 4 (a 0, b 0). Judges: The studio's Hardware surface (#539): this PC, its profiles, making a new one, and the license gate in front of any download. Drift: unchanged since the anchor.
- **PracticeFlow** — 4 tests, never-fired 4 (a 0, b 0). Judges: The studio's Hardware surface (#539): this PC, its profiles, making a new one, and the license gate in front of any download. Drift: unchanged since the anchor.

### tests/unit/test_lora.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The subject LoRA slot (issue #1013, piece C): registration of a training run's output onto its subject, and the subject tier in composition. Drift within standing families: unchanged.

- **Registration** — 8 tests, never-fired 8 (a 0, b 0). Judges: The subject LoRA slot (issue #1013, piece C): registration of a training run's output onto its subject, and the subject tier in composition. Drift: unchanged since the anchor.

### tests/unit/test_panel_packets.py
Never-fired 8 of 9 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: Per-panel packets on the composer and the MCP surface (issue #2512). Drift within standing families: unchanged.

- **AnswerPath** — 7 tests, never-fired 7 (a 0, b 0). Judges: The identity back (issue #2513): the agent-route run for a panels step names its panel row in the step request it serves and in the answer it accepts, and register-back… Drift: unchanged since the anchor.
- **McpSurface** — 1 tests, never-fired 1 (a 0, b 0). Judges: Per-panel packets on the composer and the MCP surface (issue #2512). Drift: unchanged since the anchor.
- **CastLend** — 1 tests, never-fired 0 (a 1, b 0). Judges: Per-panel packets on the composer and the MCP surface (issue #2512). Drift: unchanged since the anchor.

### tests/unit/test_pose_variants.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Pose variants (issue #1106): the generation path that draws the face fresh under the subject's face reference, gated by the face-hold check. Drift within standing families: unchanged.

- **PoseVariants** — 8 tests, never-fired 8 (a 0, b 0). Judges: The shipped template game: a character plans the full shipped tree (identity, expressions, reactions, actions, detail) and its steps have recipes — the game a pose run… Drift: unchanged since the anchor.

### tests/unit/test_probes.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: tools/probes.py — the prover's own mechanics, fixture-tested before any real injection (DD #2354's settled form: the sandbox falsifies the suite, never the chain). Drift within standing families: unchanged.

- **FilingShapeTests** — 6 tests, never-fired 6 (a 0, b 0). Judges: tools/probes.py — the prover's own mechanics, fixture-tested before any real injection (DD #2354's settled form: the sandbox falsifies the suite, never the chain). Drift: unchanged since the anchor.
- **LedgerTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: tools/probes.py — the prover's own mechanics, fixture-tested before any real injection (DD #2354's settled form: the sandbox falsifies the suite, never the chain). Drift: unchanged since the anchor.

### tests/unit/test_showcase.py
Never-fired 8 of 9 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: The showcase guard (tools/build_showcase.py). Drift within standing families: unchanged.

- **FloorplanCoverage** — 3 tests, never-fired 3 (a 0, b 0). Judges: The showcase guard (tools/build_showcase.py). Drift: unchanged since the anchor.
- **ClaimsDiscipline** — 3 tests, never-fired 3 (a 0, b 0). Judges: The showcase guard (tools/build_showcase.py). Drift: unchanged since the anchor.
- **ExamplesAreReal** — 2 tests, never-fired 2 (a 0, b 0). Judges: The showcase guard (tools/build_showcase.py). Drift: unchanged since the anchor.
- **ShowcaseIsCurrent** — 1 tests, never-fired 0 (a 1, b 0). Judges: The showcase guard (tools/build_showcase.py). Drift: unchanged since the anchor.

### tests/unit/test_subject_references.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Generic subject columns judged by `dd check` (issue #335). Drift within standing families: unchanged.

- **SubjectReferences** — 8 tests, never-fired 8 (a 0, b 0). Judges: Generic subject columns judged by `dd check` (issue #335). Drift: unchanged since the anchor.

### tests/unit/test_tuningcorpus.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The tuning corpus's enrolment guard (issue #2340): a bar set is refused when a specimen states less than a sound bar case requires. Drift within standing families: unchanged.

- **BarSetGuardTests** — 8 tests, never-fired 8 (a 0, b 0). Judges: The tuning corpus's enrolment guard (issue #2340): a bar set is refused when a specimen states less than a sound bar case requires. Drift: unchanged since the anchor.

### tests/unit/test_verb_registration.py
Never-fired 8 of 9 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: The verb-registration guard (tools/verb_registration.py, issue #922). Drift within standing families: unchanged.

- **PlantedDivergence** — 6 tests, never-fired 6 (a 0, b 0). Judges: The verb-registration guard (tools/verb_registration.py, issue #922). Drift: unchanged since the anchor.
- **LiveRegistrations** — 3 tests, never-fired 2 (a 1, b 0). Judges: The verb-registration guard (tools/verb_registration.py, issue #922). Drift: unchanged since the anchor.

### tests/unit/test_voicecal.py
Never-fired 8 of 8 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Calibration of the voice consistency read (issue #1586, voice slice 5): the published calibration record, the band rule that derives the read's verdict bands from it,… Drift within standing families: unchanged.

- **BandRule** — 4 tests, never-fired 4 (a 0, b 0). Judges: Calibration of the voice consistency read (issue #1586, voice slice 5): the published calibration record, the band rule that derives the read's verdict bands from it,… Drift: unchanged since the anchor.
- **CalibratedBehaviour** — 4 tests, never-fired 4 (a 0, b 0). Judges: The read over labelled takes, in the fixture space, judged by the calibrated bands. Drift: unchanged since the anchor.

### tests/unit/test_baseline_gr_check.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The GameRight baselines gate (tools/baseline_gr_check.py): the locator, the absent-tooling pass, the required-mode failure CI demands, and the verdict of the real… Drift within standing families: unchanged.

- **BaselineGrCheck** — 7 tests, never-fired 7 (a 0, b 0). Judges: The GameRight baselines gate (tools/baseline_gr_check.py): the locator, the absent-tooling pass, the required-mode failure CI demands, and the verdict of the real… Drift: unchanged since the anchor.

### tests/unit/test_compat.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Issue #1672: the pin-compat read, the lists rewrite it ships with, and the studio's startup refusal landing in the error stream. Drift within standing families: unchanged.

- **PinCompat** — 4 tests, never-fired 4 (a 0, b 0). Judges: Issue #1672: the pin-compat read, the lists rewrite it ships with, and the studio's startup refusal landing in the error stream. Drift: unchanged since the anchor.
- **ListsRewrite** — 2 tests, never-fired 2 (a 0, b 0). Judges: Issue #1672: the pin-compat read, the lists rewrite it ships with, and the studio's startup refusal landing in the error stream. Drift: unchanged since the anchor.
- **StudioRefusal** — 1 tests, never-fired 1 (a 0, b 0). Judges: Issue #1672: the pin-compat read, the lists rewrite it ships with, and the studio's startup refusal landing in the error stream. Drift: unchanged since the anchor.

### tests/unit/test_mesh_preview.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The preview-grade mesh copy (issue #708): the same shape at a fraction of the weight, the kept file never touched. Drift within standing families: unchanged.

- **PreviewBytes** — 6 tests, never-fired 6 (a 0, b 0). Judges: The preview-grade mesh copy (issue #708): the same shape at a fraction of the weight, the kept file never touched. Drift: unchanged since the anchor.
- **BuildPreview** — 1 tests, never-fired 1 (a 0, b 0). Judges: The preview-grade mesh copy (issue #708): the same shape at a fraction of the weight, the kept file never touched. Drift: unchanged since the anchor.

### tests/unit/test_pictures_registry.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The store-owned picture registry (#1951). Drift within standing families: unchanged.

- **PictureRegistry** — 7 tests, never-fired 7 (a 0, b 0). Judges: The store-owned picture registry (#1951). Drift: unchanged since the anchor.

### tests/unit/test_post_ops.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The clip post operators (issue #2585): freeze, shake and flash as registered ops — named, composable in a chain over files, and deterministic. Drift within standing families: unchanged.

- **PostOpsCase** — 7 tests, never-fired 7 (a 0, b 0). Judges: The clip post operators (issue #2585): freeze, shake and flash as registered ops — named, composable in a chain over files, and deterministic. Drift: unchanged since the anchor.

### tests/unit/test_repeated_work.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift within standing families: unchanged.

- **SqliteBackendReads** — 3 tests, never-fired 3 (a 0, b 0). Judges: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift: unchanged since the anchor.
- **ChainKinds** — 1 tests, never-fired 1 (a 0, b 0). Judges: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift: unchanged since the anchor.
- **GlyphFonts** — 1 tests, never-fired 1 (a 0, b 0). Judges: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift: unchanged since the anchor.
- **BuildListPlans** — 1 tests, never-fired 1 (a 0, b 0). Judges: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift: unchanged since the anchor.
- **ScenarioResolveSharing** — 1 tests, never-fired 1 (a 0, b 0). Judges: F-006 (issue #985): the repeated-work verdicts, pinned shut. Drift: unchanged since the anchor.

### tests/unit/test_smoke_keptrun.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Prevents: a case's kept-run diagnosis going back to hand assembly — packet, outputs, card and graph hunted down one artefact at a time from wherever they happen to live,… Drift within standing families: unchanged.

- **KeptRunTests** — 7 tests, never-fired 7 (a 0, b 0). Judges: Prevents: a case's kept-run diagnosis going back to hand assembly — packet, outputs, card and graph hunted down one artefact at a time from wherever they happen to live,… Drift: unchanged since the anchor.

### The tag-suggestions tests (retired, issue #3139)
The module stood at 7 tests (the SuggestTags class), never-fired 7 of 7 at the anchor, judging the tag-suggestions feature. The feature retired whole on the Author's decision (issue #3139) and the module was removed with it; its population leaves the course's count here, in the removing change, as the drift form requires.

### tests/unit/test_video_batch.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Batch video ingest (issue #1082): a manifest, per-item state, resume. Drift within standing families: unchanged.

- **BatchIngest** — 7 tests, never-fired 7 (a 0, b 0). Judges: Batch video ingest (issue #1082): a manifest, per-item state, resume. Drift: unchanged since the anchor.

### tests/unit/test_views.py
Never-fired 7 of 7 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Matched views from a recipe and the 2x2 turnaround sheet (drivers/views.py). Drift within standing families: unchanged.

- **Views** — 7 tests, never-fired 7 (a 0, b 0). Judges: Matched views from a recipe and the 2x2 turnaround sheet (drivers/views.py). Drift: unchanged since the anchor.

### tests/unit/test_agent_tune.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The agent-route tune loop (drivers/agent_tune.py, issue #2065). Drift within standing families: unchanged.

- **AgentTune** — 6 tests, never-fired 6 (a 0, b 0). Judges: The agent-route tune loop (drivers/agent_tune.py, issue #2065). Drift: unchanged since the anchor.

### tests/unit/test_biome_generate.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Generate on an environment's art step names the step's materials (issue #683). Drift within standing families: unchanged.

- **MaterialWords** — 4 tests, never-fired 4 (a 0, b 0). Judges: The helper's reading of the tiles table, and of no tiles: only a row's name speaks — a piece id is a station in the set, never a material (issue #1766: the biome art… Drift: unchanged since the anchor.
- **BiomeArtGenerate** — 2 tests, never-fired 2 (a 0, b 0). Judges: End to end: a biome walked to its art step, generate queued. Drift: unchanged since the anchor.

### tests/unit/test_check_single_pass.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: `dd check` reads each record once (issue #1960). Drift within standing families: unchanged.

- **SnapshotReads** — 4 tests, never-fired 4 (a 0, b 0). Judges: The snapshot's own contract, at small scale. Drift: unchanged since the anchor.
- **SinglePassCheck** — 2 tests, never-fired 2 (a 0, b 0). Judges: `dd check` reads each record once (issue #1960). Drift: unchanged since the anchor.

### tests/unit/test_export_godot.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Godot TileSet export for Wang / blob sheets: mask tables, peering bits, packing, the .tres text. Drift within standing families: unchanged.

- **Masks** — 3 tests, never-fired 3 (a 0, b 0). Judges: Godot TileSet export for Wang / blob sheets: mask tables, peering bits, packing, the .tres text. Drift: unchanged since the anchor.
- **Write** — 3 tests, never-fired 3 (a 0, b 0). Judges: Godot TileSet export for Wang / blob sheets: mask tables, peering bits, packing, the .tres text. Drift: unchanged since the anchor.

### tests/unit/test_export_targets.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The delivery-target seam and the send (issue #2313). Drift within standing families: unchanged.

- **PlainFilesCheckAndAtomicity** — 2 tests, never-fired 2 (a 0, b 0). Judges: The delivery-target seam and the send (issue #2313). Drift: unchanged since the anchor.
- **UnknownTargetRefused** — 1 tests, never-fired 1 (a 0, b 0). Judges: The delivery-target seam and the send (issue #2313). Drift: unchanged since the anchor.
- **ExportWithoutGodot** — 1 tests, never-fired 1 (a 0, b 0). Judges: The delivery-target seam and the send (issue #2313). Drift: unchanged since the anchor.
- **OneSendBothTargets** — 1 tests, never-fired 1 (a 0, b 0). Judges: The delivery-target seam and the send (issue #2313). Drift: unchanged since the anchor.
- **FailingTargetIsNamed** — 1 tests, never-fired 1 (a 0, b 0). Judges: A target is data: a target registered by the test alone joins the send, and its failure is named in plain words, left out of the sent record, and removes nothing the… Drift: unchanged since the anchor.

### tests/unit/test_img_colour_args.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The imaging CLI's two colour parsers (issue #1127). Drift within standing families: unchanged.

- **AnchorsColourFlagsThroughTheCli** — 3 tests, never-fired 3 (a 0, b 0). Judges: Every form died before the fix: no flags (the None), a class name, a JSON window. Drift: unchanged since the anchor.
- **ParserContracts** — 2 tests, never-fired 2 (a 0, b 0). Judges: The imaging CLI's two colour parsers (issue #1127). Drift: unchanged since the anchor.
- **PoseVariantColourFlagsThroughTheCli** — 1 tests, never-fired 1 (a 0, b 0). Judges: The pose-variant side held the surviving definition and worked; its flags must keep parsing as RGB tuples after the rename. Drift: unchanged since the anchor.

### tests/unit/test_practice_shapes.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Practice results carry the real measure's shape (issue #928). Drift within standing families: unchanged.

- **PracticeShapes** — 5 tests, never-fired 5 (a 0, b 0). Judges: Practice results carry the real measure's shape (issue #928). Drift: unchanged since the anchor.
- **PracticeAsk** — 1 tests, never-fired 1 (a 0, b 0). Judges: Practice results carry the real measure's shape (issue #928). Drift: unchanged since the anchor.

### tests/unit/test_preview_run.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Preview runs (drivers/preview_run.py): the changed subject is packed into a disposable copy of the game, the copy is run and filmed, and the game's real tree is never… Drift within standing families: unchanged.

- **PreviewRunDriver** — 6 tests, never-fired 6 (a 0, b 0). Judges: Preview runs (drivers/preview_run.py): the changed subject is packed into a disposable copy of the game, the copy is run and filmed, and the game's real tree is never… Drift: unchanged since the anchor.

### tests/unit/test_temp_trees.py
Never-fired 6 of 6 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The temp-tree reaper (issue #2205): a killed or timed-out test run never reaches the atexit cleanup, so its dd-test-* roots stand forever unless the next run reaps them. Drift within standing families: unchanged.

- **ReapStaleRootsTests** — 5 tests, never-fired 5 (a 0, b 0). Judges: The temp-tree reaper (issue #2205): a killed or timed-out test run never reaches the atexit cleanup, so its dd-test-* roots stand forever unless the next run reaps them. Drift: unchanged since the anchor.
- **FreshGameReapHookTests** — 1 tests, never-fired 1 (a 0, b 0). Judges: fresh_game reaps once per process, before creating its own root. Drift: unchanged since the anchor.

### tests/unit/test_keycal.py
Never-fired 5 of 5 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Ground-truth calibration of the landmark reader (issue #1229): figures drawn to known plans, every reader route scored against the placed rows. Drift within standing families: unchanged.

- **Calibration** — 3 tests, never-fired 3 (a 0, b 0). Judges: Ground-truth calibration of the landmark reader (issue #1229): figures drawn to known plans, every reader route scored against the placed rows. Drift: unchanged since the anchor.
- **Fixtures** — 2 tests, never-fired 2 (a 0, b 0). Judges: Ground-truth calibration of the landmark reader (issue #1229): figures drawn to known plans, every reader route scored against the placed rows. Drift: unchanged since the anchor.

### tests/unit/test_sheet.py
Never-fired 5 of 5 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Portable character reference sheets (issue #1015): compose, lock, verify. Drift within standing families: unchanged.

- **Sheets** — 5 tests, never-fired 5 (a 0, b 0). Judges: Portable character reference sheets (issue #1015): compose, lock, verify. Drift: unchanged since the anchor.

### tests/unit/test_smoke_categories.py
Never-fired 5 of 5 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The Smoke surface's pools, held to the one accounting (issue #2005). Drift within standing families: unchanged.

- **MachineAuthorsFromPayload** — 3 tests, never-fired 3 (a 0, b 0). Judges: The machine authors are the payload's, not the page's (issue #2300): the surface classifies the VL review's flag — the disposition read is the classification the… Drift: unchanged since the anchor.
- **SmokePools** — 2 tests, never-fired 2 (a 0, b 0). Judges: One surface, one population: the pools, and the standings the queue's rules promise. Drift: unchanged since the anchor.

### tests/unit/test_train.py
Never-fired 5 of 5 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The training runner (issue #1013, piece B): a prepared run's record, routing and job script, and the submission that carries it. Drift within standing families: unchanged.

- **PreparedRun** — 5 tests, never-fired 5 (a 0, b 0). Judges: The training runner (issue #1013, piece B): a prepared run's record, routing and job script, and the submission that carries it. Drift: unchanged since the anchor.

### tests/unit/test_data_sheetcheck.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The pool-sheet pattern check (issue #2400): a pattern standing in one view of a subject's sheets and in no other is a candidate; a consistent sheet is silent. Drift within standing families: unchanged.

- **SheetPatterns** — 4 tests, never-fired 4 (a 0, b 0). Judges: The pool-sheet pattern check (issue #2400): a pattern standing in one view of a subject's sheets and in no other is a candidate; a consistent sheet is silent. Drift: unchanged since the anchor.

### tests/unit/test_game_data_examples.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: design/game-data.md §3.5's worked examples, run as written (issue #1913). Drift within standing families: unchanged.

- **StepNameSuggestion** — 3 tests, never-fired 3 (a 0, b 0). Judges: A set path whose first part names a step refuses with the `sections.<step>.<field>` path written out; a name that is neither facet nor step keeps the plain refusal. Drift: unchanged since the anchor.
- **Section35WorkedExamples** — 1 tests, never-fired 1 (a 0, b 0). Judges: Every worked `dd data` command in §3.5, run in the form the doc carries, against a starter game seeded for the doc's own cast (enemy/wolf, item/wolf-pelt). Drift: unchanged since the anchor.

### tests/unit/test_mcp_service.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The resident MCP service (issue #2033): the stdio server's `Server` served as one long-lived process on unix sockets. Drift within standing families: unchanged.

- **TestEndpoints** — 3 tests, never-fired 3 (a 0, b 0). Judges: The resident MCP service (issue #2033): the stdio server's `Server` served as one long-lived process on unix sockets. Drift: unchanged since the anchor.
- **TestDerivation** — 1 tests, never-fired 1 (a 0, b 0). Judges: The resident MCP service (issue #2033): the stdio server's `Server` served as one long-lived process on unix sockets. Drift: unchanged since the anchor.

### tests/unit/test_panel_film.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The panels step executes video (issue #2542): the film compile, the count, the art-needs packets, and the studio job on the agent route. Drift within standing families: unchanged.

- **Counting** — 2 tests, never-fired 2 (a 0, b 0). Judges: The panels step executes video (issue #2542): the film compile, the count, the art-needs packets, and the studio job on the agent route. Drift: unchanged since the anchor.
- **AgentRouteJob** — 1 tests, never-fired 1 (a 0, b 0). Judges: The studio film job on a game that declares the agent route: each take waits on its own session, the answer files it against its panel, and the count moves. Drift: unchanged since the anchor.
- **LipSyncCompile** — 1 tests, never-fired 1 (a 0, b 0). Judges: Issue #2545: the compile resolves a filmed panel's spoken lines and carries their mouth tracks in the segment — the speaker's dialog lines by key, the tracks keyed to… Drift: unchanged since the anchor.

### tests/unit/test_smoke_artifacts.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The smoke store's own key. Drift within standing families: unchanged.

- **CaseKeyTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The smoke store's own key. Drift: unchanged since the anchor.
- **KeepReviewSheetTests** — 2 tests, never-fired 2 (a 0, b 0). Judges: The review packet's picture (issue #1693): the exact sheet or panel a VL review was sent, kept in the case's review slot so it survives the review phase's scratch. Drift: unchanged since the anchor.

### tests/unit/test_smoke_freshderive.py
Never-fired 4 of 4 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The fresh derivation (issue #1978): the smoke cases derived by the checkout's current code, read across a process boundary by a process whose own code may be older. Drift within standing families: unchanged.

- **FreshDerivationTests** — 4 tests, never-fired 4 (a 0, b 0). Judges: The fresh derivation (issue #1978): the smoke cases derived by the checkout's current code, read across a process boundary by a process whose own code may be older. Drift: unchanged since the anchor.

### tests/unit/test_demo.py
Never-fired 3 of 3 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The served demo (issue #2456): the demo serve's public name. Drift within standing families: unchanged.

- **ServedNameTests** — 3 tests, never-fired 3 (a 0, b 0). Judges: The demo's public name (issue #2456): a demo serve exists to be read at a public address the machine does not call itself (its funnel door), so the name is declared at… Drift: unchanged since the anchor.

### tests/unit/test_link_index.py
Never-fired 3 of 3 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The reverse-link index (issue #1956): `linked_ids` answers from an index, and a save reads O(links) records, not O(store). Drift within standing families: unchanged.

- **FilesLinksFileIsChecked** — 1 tests, never-fired 1 (a 0, b 0). Judges: The reverse-link index (issue #1956): `linked_ids` answers from an index, and a save reads O(links) records, not O(store). Drift: unchanged since the anchor.
- **LinkedIdsIdentity** — 1 tests, never-fired 1 (a 0, b 0). Judges: The reverse-link index (issue #1956): `linked_ids` answers from an index, and a save reads O(links) records, not O(store). Drift: unchanged since the anchor.
- **MeasuredSaveReads** — 1 tests, never-fired 1 (a 0, b 0). Judges: One propagating save reads the hub plus its linked subjects, at 200 subjects and at 2,000 alike. Drift: unchanged since the anchor.

### tests/unit/test_rig_stage.py
Never-fired 3 of 3 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: Rig probe (blocked is a report) and the capture stage record. Drift within standing families: unchanged.

- **Rig** — 2 tests, never-fired 2 (a 0, b 0). Judges: Rig probe (blocked is a report) and the capture stage record. Drift: unchanged since the anchor.
- **Stage** — 1 tests, never-fired 1 (a 0, b 0). Judges: Rig probe (blocked is a report) and the capture stage record. Drift: unchanged since the anchor.

### tests/unit/test_screen_scan.py
Never-fired 2 of 2 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The two end-to-end suites share one screen scan (issue #977). Drift within standing families: unchanged.

- **ScreenScan** — 2 tests, never-fired 2 (a 0, b 0). Judges: The two end-to-end suites share one screen scan (issue #977). Drift: unchanged since the anchor.

### tests/unit/test_trigger_evals.py
Never-fired 2 of 4 occurrences (a 2, b/infra 0, b/test-defect 0). Purpose: Trigger evals for the MCP tool descriptions (depthdriver/mcp/evals.py). Drift within standing families: unchanged.

- **TriggerEvalsCase** — 4 tests, never-fired 2 (a 2, b 0). Judges: Trigger evals for the MCP tool descriptions (depthdriver/mcp/evals.py). Drift: unchanged since the anchor.

### tests/unit/test_destinations.py
Never-fired 1 of 1 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The chrome's destination list matches the router it points at (issue #938). Drift within standing families: unchanged.

- **Destinations** — 1 tests, never-fired 1 (a 0, b 0). Judges: The chrome's destination list matches the router it points at (issue #938). Drift: unchanged since the anchor.

### tests/unit/test_item_view.py
Never-fired 1 of 1 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The Smoke item-view settings are one shape, checked on the one frontend. Drift within standing families: unchanged.

- **ItemViewSettings** — 1 tests, never-fired 1 (a 0, b 0). Judges: The Smoke item-view settings are one shape, checked on the one frontend. Drift: unchanged since the anchor.

### tests/unit/test_schema_ids.py
Never-fired 1 of 1 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The provenance header copied across the schema set agrees in every copy (the one agreement this file still proves; the $id convention, the glyph const and the one-line… Drift within standing families: unchanged.

- **SchemaIds** — 1 tests, never-fired 1 (a 0, b 0). Judges: The provenance header copied across the schema set agrees in every copy (the one agreement this file still proves; the $id convention, the glyph const and the one-line… Drift: unchanged since the anchor.

### tests/unit/test_stale_start.py
Never-fired 1 of 1 occurrences (a 0, b/infra 0, b/test-defect 0). Purpose: The stale-start probe is required on every watch (issue #936). Drift within standing families: unchanged.

- **StaleStartWiring** — 1 tests, never-fired 1 (a 0, b 0). Judges: The stale-start probe is required on every watch (issue #936). Drift: unchanged since the anchor.

### tests/unit/test_index_doc.py
Never-fired 0 of 1 occurrences (a 0, b/infra 0, b/test-defect 1). Purpose: The what-it-does index (tools/index_doc.py, issue #562). Drift within standing families: unchanged.

- **IndexGuardCatchesDrift** — 1 tests, never-fired 0 (a 0, b 1). Judges: The what-it-does index (tools/index_doc.py, issue #562). Drift: unchanged since the anchor.

### tests/unit/test_practice_actions.py
Never-fired 0 of 1 occurrences (a 1, b/infra 0, b/test-defect 0). Purpose: Every wired action, run end to end in practice mode (issue #368). Drift within standing families: unchanged.

- **PracticeActions** — 1 tests, never-fired 0 (a 1, b 0). Judges: Every wired action, run end to end in practice mode (issue #368). Drift: unchanged since the anchor.
