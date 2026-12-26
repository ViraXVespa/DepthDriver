bump: minor
ship: yes
kind: changed

The unit shards deal test_smoke by class (issue #2847):
after the board slimming (issue #2843) re-balanced the four
shards by measured module times, the one module
`tests.unit.test_smoke` alone set the board's floor — 738s in
its shard against 458s in the others — and no placement of a
whole module cures a floor the module itself is. check_pr's
partition now names the module in SPLIT_MODULES and deals its
classes as module.Class units, each class a unittest target of
its own, weighted by its own measured time in
tools/shard_weights.json (a class the table does not name takes
its module's measured share). The split is placement only:
every class runs whole, judging what it judged, and the class
units' union is the module's own load, test for test — the
partition's tests prove the equality from the loader itself.
An unsharded run still runs the module whole, unchanged.
