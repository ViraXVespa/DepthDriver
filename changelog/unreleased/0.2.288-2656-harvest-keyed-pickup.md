bump: minor
ship: yes
kind: changed

The staging pickup is keyed on harvest state (issue #2656).
Before, a job's staging was removed by default at its terminal
state and survived only where a keep had been declared at
stage time, so a proof run staged without a keep lost its run
home — and the packet evidence in it — to the pickup. Now the
runners leave every job's staging standing at its terminal
state, recorded `kept` under a declared keep or
`kept-unharvested` with no declaration standing, unless a
harvest record already released it; survival is the default
and removal is the harvest's act. The feeder's cycle releases
everything standing, for feeder-dispatched jobs (settled on
the entry) and direct-submit jobs alike (settled in the
harvest record): a `landed` harvest removes the derived set
under the standing guards, a `released` outcome — a desk's
explicit release of staging that carries no harvest — is the
same release in the same form, and a `failed` harvest keeps
the staging standing, named as a hold. The standing account
names every wait with its paths and its keep's reason where
one was declared, in the feeder's state and the queue client's
`staged` read, so no standing home is silent. A keep is
reconciled as what it always was: the stage-time declaration
that a harvest is coming — it changes the pending state's
paperwork, never survival. The queue protocol's staging
pickup section states the cured rule.
