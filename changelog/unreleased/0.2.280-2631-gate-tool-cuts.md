bump: patch
ship: no
kind: changed

The test census's fourth cut build (issue #2631) removes the
gate-tool suites' shape share, each file's split re-derived per
test from its own read rather than taken at the census's 50%
estimate — the suites have doubled since the audit, and the
growth is the bite and record-semantics mass that landed with
the machinery itself, so the derived cut is 48 of 216 test
functions: test_check_pr.py's e2e plan class, its unscoped guard
inventory, the shard partition's arithmetic and the platform
path derivations; test_pre_pr_gate.py's branch parse, verdict
tally, landing-check invocation shape and report shape;
test_release_check.py's two real-tree agreements, its
allow-marker parser and its clean-tree read; test_roadmap_check.py's
locator derivations and env-flag table; test_docs_check.py's
copies-agree class whole — the guards' own runs over the real
tree are the standing exercise of those agreements — with the
CLI table's re-derivation and the field-notes reader's
completeness derivations; and test_front_door_check.py's
real-registry read. test_env_check.py cuts nothing: the suite
is a planted-fact world entire, with no real-tree inventory for
a gate run to stand as the exercise of. What stands is what the
record classified as planted-defect proof or sole proof: the
guard-scoping rules, the step and unit runners' failure
semantics, the timing log's one-row-per-run record, the claim
verdicts, the landing consumption and its incapacity
conversion, the delta-scoping marker, the release check's
planted worlds, the roadmap gate's closure attribution, the
docs guards' planted drift, the front-door registry's rules,
and the env check's broken-fact namings. No production code
changes.
