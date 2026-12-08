# Verification discipline

Status: current
Read when: verifying a change, merging, a red suite

## CI is the gate; the local check is a preview

Verification is CI-first. A pull request's CI runs the affected tests plus the e2e gate, and the
full suite runs on every push to main and nightly — that is the verification a merge stands on.
`tools/check_pr.py` in its affected mode is an optional pre-push read: useful for catching a
mistake early, never the gate itself. Local suites on a shared, loaded machine are slow enough
that treating them as the gate mostly teaches workers to verify less.

This was a deliberate change of rule, made after local-first verification kept colliding with
machine contention. When you arrive from the repo's older text, this page is the current word;
[CONTRIBUTING.md](../../../CONTRIBUTING.md) describes the mechanics either way.

## Merged means every check passed

A check job that has *finished* is not a check that has *passed*. A PR was once merged while one
of its jobs was red, because the merge decision counted "no longer pending" instead of reading
the verdicts. Before merging: every required check green, read one by one. If checks go red for
reasons that look unrelated to the change, prove that on the pristine main branch first — and
stop and report rather than merging through it.

## Blame CI last

A missing or odd CI run is usually the change's own shadow: a test-merge of the branch against
current main reproduces most "platform" mysteries locally in the small. Test-merge before
blaming the platform. Conversely, main going red right after a merge is evidence about the merge,
not about the night: the full suite sees combinations no single PR's affected-tests run could.
