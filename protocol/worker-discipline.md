# Worker discipline: worktrees, claims, and PR shape

Status: **settled — in force** (Vira, 2026-12-07 / 2026-12-08).

The claim flow itself — `/claim`, draft PR immediately, check in at
least every 90 minutes, one topic per PR — is the repo-root
`AGENTS.md` (§§1–2). This protocol carries the standing rules around
it that the root file does not.

## Own worktree, never the shared checkout

Workers do DepthDriver work in their **own git worktree**. The shared
main checkouts — the DepthDriver checkout in the agent workspace on
the VM, and the one under Vira's `source\repos` on the laptop — are
**not** workspaces: never switch their branch, never commit in them,
never leave them dirty.

Why: a sibling worker's branch switch under the shared checkout
already cost one job a lost commit (2026-12-07). A worker that finds
the shared checkout dirty or off main reports it; it does not clean
it up as a side quest.

## Claim discipline, extended

- Confirm the claim landed before writing code: the issue carries
  your assignment and the `claimed` label (root `AGENTS.md` §1). An
  account holds at most **10** claims.
- Work is tracked in GitHub issues: every piece of work has an issue
  in this repo, filed before or at dispatch, closed when the work
  lands. **New findings become issues at the moment they are found**
  — an audit gap, a defect, a failure cause that is a code fault —
  each with its evidence, never only a line in a report.
- A dispatched worker without an issue, or a landed PR whose issue
  stays open, is a tracking bug: fix it on sight.

## PR shape

- **Every PR body carries a live task list**: a markdown checklist of
  the work's pieces, in landing order, checked off as each piece
  lands (model: PRs #271/#272). Vira reads these to see what is
  happening at a glance. Workers keep the list current as they go —
  an out-of-date checklist is worse than none.
- One topic per PR, the whole topic in it. PRs that stack do so
  bottom-up.
- Verification is **CI-first**: push, and PR CI is the gate. A local
  `tools/check_pr.py` run is an optional pre-push read, never a
  substitute verdict. Never merge without all checks green; if CI
  shows no runs at all, see `ci-diagnosis.md` before anything else.
- Branch hygiene: `delete_branch_on_merge` is enabled on this repo,
  so merged PRs clean up automatically. Workers on unmerged or
  abandoned work delete their remote branch when the job ends without
  a merge.

## Concurrency cap

At most **6 concurrent DepthDriver work streams** — a stream is a
running worker or an open PR (a worker and its PR count once). Count
the live streams before dispatching any new job; at 6 or more, hold
the dispatch until one lands or closes. The cap exists so work does
not pile into a stacked queue of half-finished PRs that all collide
at merge time. In-flight work is never killed to satisfy the cap —
it drains; the cap gates new starts.

## Environment

- All DepthDriver Python runs through the repo venv: the `python` in
  the checkout's `.venv`. System python has no Playwright; do not
  create a fresh venv per run. (A cold start on a new machine:
  `tools/env_check.py`, per root `AGENTS.md` §3.)
- Use the repo's own MCP server (`dd mcp`, via the repo venv,
  read-only unless `--write` is needed) for catalogs, roadmap,
  status, Verify, feedback, and game data instead of grepping files.
  The server spec is `design/mcp-server.md`.
- `gh` is the primary GitHub route (logged in as ViraXVespa); plain
  `git push` over the MCP snapshot push.

## Decided

- 2026-12-07 (Vira): workers work in their own git worktree, never
  the shared checkouts — a sibling worker's branch switch under the
  shared checkout cost a job a lost commit the same day.
- 2026-12-08 (Vira): work is tracked in GitHub issues — every piece
  of work has an issue in this repo, filed before or at dispatch,
  and new findings become issues at the moment they are found, each
  with its evidence.
- 2026-12-08 (Vira): every PR body carries a live task list in
  landing order, and verification is CI-first — PR CI is the gate, a
  local check is an optional pre-push read.
- 2026-12-08 (Vira): at most 6 concurrent DepthDriver work streams;
  count the live streams before dispatching, and in-flight work
  drains — the cap gates new starts, never kills running work.
