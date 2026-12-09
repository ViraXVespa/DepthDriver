# Agent protocol

This directory holds the agent protocol docs for DepthDriver: how
agents work in and around this repo. Design docs for the tool itself
live in `design/`; the two never mix in one file.

The entry point is the repo-root `AGENTS.md`, which carries the
working rules in seed form (claim before you start, one topic per PR,
verify before you report). This directory is where protocol detail
grows — by decisions, not by drift, the same way the root seed did.

Some of these protocols operate machinery that lives on Vira's
machines rather than in this repo (the laptop job queue, the smoke
watcher). The repo doc is the operating contract; each doc names the
machine-side sources it governs.

## Protocol docs

| Doc | Covers | Status |
|---|---|---|
| (root) `AGENTS.md` | The settled working rules: claim discipline, one topic per PR, workflow-first, generic-only, verification. | seed — in place |
| `laptop-queue.md` | All live work on Vira's laptop is serialized through one job queue: how jobs are submitted, what they may declare, and the checkout discipline that keeps jobs from fighting over the GPU or the tree. | settled — in force |
| `smoke-watcher.md` | Operating the background smoke watcher on the laptop: it is filler that yields to queue jobs, it self-heals when missing, and it must be restarted after significant landings because it never reloads its code. | settled — in force |
| `ci-diagnosis.md` | When a PR shows no CI runs at all, check mergeability first — a conflicting PR gets no runs. The symptom, the reliable check, the fix, and the traps. | settled — in force |
| `worker-discipline.md` | Workers work in their own git worktree, never the shared checkouts; the claim and check-in discipline around that; PR bodies carry a live task list; the concurrency cap; the repo venv. | settled — in force |
| `readme-currency.md` | The README is a living front door: proved capabilities are written up in the same flow that proves them, and every claim in it is backed by proof that exists. | settled — in force |
| `studio-cutover.md` | The studio rebuild lands as a hard delete + one cutover, not a slice-by-slice takeover: remaining surfaces build on the `studio-cutover` branch, the old UI is deleted wholesale in the cutover PR, and studio payloads/stores are part of the rebuild. | settled — in force |
