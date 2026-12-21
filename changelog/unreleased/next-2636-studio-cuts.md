bump: patch
ship: no
kind: changed

DD #2636 (census §3.6, the tail — clusters K11+K12, studio/smoke/subjects): ten tests retired on their per-test derivation — test_find_flagged's two usage-error specimens and its real-tree-clean echo, test_grid_recovery's catalog-entry specimen, test_host_schema's anyOf acceptance specimen, test_sizes' two acceptance-only schema specimens (the store's validate() refuses loudly at every real write; the refusal direction stands in the same class), test_smoke_keptrun's two specimens, and test_smoke_why's CLI-shape specimen. 284 of the clusters' 294 tests stand, each named with its sole-proof behaviour in the Understand on #2636; test_host_schema's consumer-fallbacks specimen stands per DD #2629, binding. No production code changes.
