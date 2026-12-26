bump: patch
ship: yes
kind: changed

A PR head that already contains the base tip — the branch merged up,
the head the exact tree that would land — is now judged as the landing
it is (issue #2317). CI runs the push form on such a head: the whole
unit suite and every guard unscoped (`check_pr --full`), where before
it ran the affected selection like any other head. The selection
structurally misses three classes — a whole-tree test nobody added to
the always-run set, a guard whose declared inputs understate its
subject, and two landings that break only together — and all three are
caught when the full set judges the exact tree that lands. During
iteration the affected selection stands, so the full price is paid on
the head that lands, not on every push. The selector names the shape
(`tools/affected_tests.py --landing-head`: the base ref an ancestor of
the head ref), the test-verdict job re-derives the same shape so its
summary names the selection the shards actually executed, and the
selector's docstring carries the mechanism's statement of what it does
not catch — board-derived content outside the tree (the roadmap
render's live derivation; issue #2527 is its specimen), a landing
verified and then merged stale (branch protection's strict
up-to-date requirement is what forces the fresh run), and the
verdicts that are not the suite's or the guards' to give.
