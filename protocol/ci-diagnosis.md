# CI diagnosis: "no runs at all" usually means merge conflicts

Status: **settled — in force** (Vira named the cause, 2026-12-08).

## The symptom

A PR shows **no workflow runs at all** on new heads — not failed
runs, absent ones. `gh pr checks` says "no checks reported"; the head
commit's check-runs total is 0. Other branches' runs fire normally.

## Check mergeability first

Before suspecting a GitHub outage or an event drop, check whether the
PR is mergeable:

```
gh api repos/ViraXVespa/DepthDriver/pulls/<N> --jq .mergeable
```

`false` means conflicting — and that is the cause. GitHub cannot
build the test merge commit the `pull_request` workflows run against,
so a conflicting PR gets **no runs at all**. Branch pushes do not
rescue it: CI's push trigger is main-only.

The REST `mergeable` field is the reliable read. The GraphQL
`mergeable` / `mergeStateStatus` fields can lag at `UNKNOWN`.

## The fix

Merge `origin/main` into the branch, resolve the conflicts, push.
Runs fire on the new head.

Do **not** waste time on empty commits, close/reopen cycles, or
replacement PRs — the conflict follows the branch, and every one of
those was tried in the incident below.

## The trap

Runs on an early head do **not** prove the branch is healthy. A later
main merge touching the same files can make the branch conflicting
mid-flight, and CI silently stops from that moment. Long-lived
branches that touch hot files (the smoke case files, the smoke test
suite) should merge main early and often.

## The evidence

2026-12-08, PRs #476/#484: zero runs on every head for ~90 minutes
while other branches fired normally. Workflow config, draft state,
and skip-tokens all verified innocent; the head commit's check-runs
total was literally 0 in the API. Vira named the cause — merge
conflicts. Merging main in (conflicts resolved as unions of both
sides' live work) made runs fire immediately on the new head.

## Decided

- 2026-12-08 (Vira): a PR with no CI runs at all is checked for
  mergeability first — merge conflicts are the standing first
  suspect, read through the REST `mergeable` field. The fix is
  merging main in and resolving; empty commits, close/reopen cycles,
  and replacement PRs are not tried again.
