bump: patch
ship: yes
kind: changed

One person may now hold 40 open claims at once, up from 20
(issue #2305). The old cap again became the board's real concurrency
ceiling: every desk claims under the one account, and a claim is held
from dispatch until its issue closes — not when its pull request
merges — so the standing load is the active builders plus the
finishing-pass queue working through the claims it holds, plus builds
held on denominated walls. On 2026-12-16 the account stood at 29 held
claims with the CPU draw below the two-pool rule's ordered stretch,
and every new dispatch claim was refused by the bot and completed by
hand. The cap doubles to 40 — the same raise it took from 10 to 20
(issue #1478) — seating the measured peak with a third of headroom,
and the derivation now stands in .github/claims.yml beside the number
so the next raise reads the same way. AGENTS.md no longer names a
number of its own (it said 10, two raises stale) and points at the
config instead. Nothing else about claiming changes: the idle warning
still lands at 90 minutes and an idle claim is still released at 150.
