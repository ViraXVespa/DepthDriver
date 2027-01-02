bump: patch
kind: fixed
ship: yes

The mesh-review adoption bar's suspicion line now counts in the corrected form (issue #2690): a counted refuted suspicion does not price into the suspicion allowance. `score_configuration` in tools/meshset/run.py prices a reading into the suspicion line only on a counted suspicion that stands unrefuted, and each entry's record names the priced count (`with_priced_suspicions`) beside the counted count, so the bar as computed and the bar as weighed are one instrument — the corrected naming main ruled on issue #2666 and applied on issue #2340, carried into the standing instrument as the coverage bar's re-earn prescribed. No bar number changes: good flags = 0, the suspicion allowance ≤ 1, the catch ≥ ⌈2n/3⌉ per entry, and unparseable ≤ 1/3 all stand as validated against the second known-verdict set (meshset-stage-v3-coverage), whose reads stand on issue #2690.
