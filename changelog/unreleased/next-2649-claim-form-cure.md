bump: patch
ship: yes
kind: fixed

Closing an issue now frees its claim whole, and the two contributor
documents tell one claim story (issue #2649). The claims bot's close
path once removed the `claimed` label alone, so a closed card kept
the assignee the claim had stood up — and the `active` label, where
one stood — after the work was done; the close now runs the same
free a release runs, against the holder the issue's own record
shows, so a closed card carries no standing hold. And AGENTS.md and
CONTRIBUTING.md disagreed on the claim itself — the bare `/claim`
comment against timings neither document shared (a cap of 10, a
release at 2 hours, a 30-minute sweep, against claims.yml's 40, 150
minutes and hourly sweep) — and neither carried the canonical
comment's `Address:` line, the key the claim derivation reads. Both
documents now state the one form — the comment opening `/claim` with
its `Agent:`, `Address:` and `Date:` lines — with the timings read
identically in both and matching `.github/claims.yml`.
