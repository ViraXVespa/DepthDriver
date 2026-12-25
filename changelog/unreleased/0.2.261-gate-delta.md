bump: minor
ship: yes
kind: changed

The pre-PR gate stops queueing whole, and re-gating goes
delta-scoped (issue #2602). Run through the heavy queue, the
gate now travels under its own class: a gate-class job is
admitted the moment the queue's runner sees it and is never
counted against the queue's cap, where the gate previously
borrowed suite and release-check classes and waited FIFO
behind heavy work — 65 runs on 2026-12-19 waited 1,069
minutes against 408 running. Inside the gate, a green run
writes a marker in the worktree's git directory carrying the
run's head and tree, and only a green run writes it. A tree
byte-identical to the marker's owes no tree-bound check a
run — the verdict carries, with only the claim read live,
since its input is the board rather than the tree — and any
other advance is judged over the union range since the
marker's head, the branch's own advance plus everything the
base brought in, instead of the whole set from the top. A
marker that cannot be read, names another branch, or was
left behind by a rebase is answered with a full run and its
reason printed. The claim-check trap is cured by the same
form: a PR-body cure still needs its empty push to re-fire
the board's claim check, but the gate run that push obliges
is a carried verdict plus one live claim read, not a full
run on an unchanged tree.
