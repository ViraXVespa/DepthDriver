# Working the repo

Status: current
Read when: planning or reviewing work — PR shape, audits, disagreements about what is true

## One topic per PR — the whole topic

Related work is batched so each PR covers its whole area at once: one topic per PR, but the whole
topic in that PR. Splitting a topic across PRs by file or by hour leaves every PR half-reviewable
and the topic revisited for weeks. The exception is a deliberate stack: dependent PRs branch one
from the previous and merge bottom-up, in order, each still a whole topic.

Every PR body carries a task checklist of the work's pieces, in landing order, kept current as
the work lands. A reader should be able to see what is happening at a glance; an out-of-date
checklist is worse than none.

## Claims exist so work is never doubled blind

The claim discipline in [AGENTS.md](../../../AGENTS.md) is not ceremony: with several agents working
in parallel, the claim is how the next worker knows a topic is held, and the draft PR is how they
continue it if the holder goes quiet. Work whose shape depends on an unsettled upstream design is
not started against an invented stand-in — it is flagged as dependent, and the person who owns the
decision makes it. Building on a guess and reconciling later has already cost one full rework.

## Audits: verify before fixing

Audit passes — especially fresh-eyes ones — tend to invent findings or inflate their importance
when real issues run out. Triage skeptically: a finding with a proven reproduction gets fixed; a
suspicion gets verified before any fix is dispatched; and "clean" is an acceptable audit result.
A round that finds nothing has still done its job.

## When reports disagree, believe the live one

When a live test on real hardware contradicts a catalog, a check, or a confident memory, the live
result is the evidence and the record is the suspect — dig there first. The matching rule for CI:
when a check's verdict and a merge's timing disagree, test-merge before blaming the platform
(see [verification.md](verification.md)).
