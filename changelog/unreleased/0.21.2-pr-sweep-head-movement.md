bump: patch
ship: no

The PR sweeper reads a second axis now: head movement (issue #2213).
A non-draft pull request that is conflicted, or at zero check runs
past its grace, whose head commit is older than the cure window
(30 minutes, `stale_minutes` in .github/pr-sweep.yml) is named
cure-ready: the sweeper's comment puts the head's last movement time
on its face and the `cure-ready` label marks the branch for a cure
worker under the standing claim machinery. The naming lifts when the
head moves or the stall clears. The ci-suppressed block is unchanged,
and the sweeper still dispatches nothing itself — it denominates the
stall; dispatching the cure is the desks' act. Agent activity on a
pull request (comments, polls, labels) is not branch movement and
never holds the naming back.
