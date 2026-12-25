bump: minor
ship: yes
kind: added

Smoke now runs only the cases that fit the active setup (issue
#1781). Before a sweep schedules anything, each selected case is
read against the setup the run stands on: the active hardware
profile and the run game's [uses]. A workflow case whose kind the
profile leaves out on purpose — the 8 GB and 12 GB profiles leave
kinds out by design — or whose kind the [uses] gate off or route
to an agent, and an action case whose action stands closed under
the same [uses] verdicts the Studio hides by (issue #1780), is
listed in the run's results as "not for this setup" with the
reason in plain words, and counted in the run's summary. It is
not run, not failed, and not written to the ledger — it did not
run, so there is no run to record; the run's own listing is its
record. Op and command cases exercise no kind and no gated
action, so they always fit. docs/SMOKE.md's verdicts section
describes the new listing.
