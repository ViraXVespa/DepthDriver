bump: patch
ship: no
kind: changed

The test census's second cut build (issue #2629) removes the
first-pass classes the blades record classified — the tests that
assert constants, restate a derivation's own declarations, freeze a
value whose truth lives in the code beside it, or check only that
something exists where the flow uses it next. The cuts: 44 test
functions in test_smoke.py (the derivation-restatement family and
the prompt-carries-an-ask existence check), the guide-wiring
restatements in test_geometric_judges.py, the literal measurement
pins in test_keycal.py, the standings arithmetic in
test_smoke_categories.py, the gate's text pins in
test_pre_pr_gate.py, the template load checks in four template
suites, the tool-registration singles in four suites, the shipped
pairs and ask-id freezes in test_sizes.py, the generated-paths
existence check in test_resolve_generated.py, single specimens in
test_claims.py, test_telemetry.py, test_mesh_judging_bound.py,
test_notproven.py, test_rig_math.py, test_imaging_mask.py,
test_img_colour_args.py and test_export_godot.py, and 32
presence-only assert statements across the two e2e scripts. What
the record classified as sole proof stands: the records fold's
semantics, the two-source defaults agreement in test_host_schema.py,
the absence asserts in the e2e scripts, and test_schema_ids.py's
provenance-header guard. No production code changes.
