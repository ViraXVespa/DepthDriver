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

## Status key

A protocol doc's Status line carries its *lifecycle*, one of
a closed set: `settled` (decided and in force), `in build`
(decided, being built), `open` (questions still Vira's to
answer). The same three words as the design index: the
vocabulary is closed, declared here and in `design/README.md`
and nowhere else, so a new word is a deliberate amendment to
this key, never a drift. A doc's *kind* — procedure,
checklist, standing rule — is a separate axis, stated in its
Covers line here. In the table below, the Status column
carries the lifecycle word alone; a doc's own Status line may
hang a decided-by tail on a dash after the word without
changing it.

## Protocol docs

| Doc | Covers | Status |
|---|---|---|
| (root) `AGENTS.md` | The settled working rules in seed form: claim discipline, one topic per PR, workflow-first, generic-only, verification. | settled |
| `laptop-queue.md` | All live work on Vira's laptop is serialized through one job queue: how jobs are submitted, what they may declare, and the checkout discipline that keeps jobs from fighting over the GPU or the tree. | settled |
| `smoke-watcher.md` | Operating the background smoke watcher on the laptop: it is filler that yields to queue jobs, it self-heals when missing, and it must be restarted after significant landings because it never reloads its code. | settled |
| `ci-diagnosis.md` | When a PR shows no CI runs at all, check mergeability first — a conflicting PR gets no runs. The symptom, the reliable check, the fix, and the traps. | settled |
| `worker-discipline.md` | Workers work in their own git worktree, never the shared checkouts; the claim and check-in discipline around that; PR bodies carry a live task list; the thread-pool concurrency rule; the repo venv. | settled |
| `coupling.md` | The house coupling pattern: repos that consume each other couple as live trees — the declaration, the advance/setup/status tool, the guarded hooks, the finder rule, the CI form, and the instantiation roster. | settled |
| `readme-currency.md` | The README is a living front door: proved capabilities are written up in the same flow that proves them, and every claim in it is backed by proof that exists. | settled |
| `studio-cutover.md` | The 2026-12-08 studio cutover (ran and completed, PR #538): a hard delete + one cutover on the `studio-cutover` branch, and the standing rules it taught (an instruction's purpose is part of the instruction; studio payloads/stores are part of a rebuild of the studio). Superseded as the governing plan by the SPA rebuild (#714) landing one surface at a time on main over the completed FastAPI migration (#712); kept as the dated record. | settled |
| `cutter.md` | The Cutter: this repo's clutter constitution — the dedicated cutter role, the caps doctrine (a cap is an ingestion threshold; baselines ratchet down toward the declared floor, never up), the sweep job table, and the stale-documents standing job. Adopted 2026-12-12 (issue #914) from the Cutter desk's candidate in the 2026-12-09 value-audit corpus; the cap numbers themselves live in `design/routes.yaml` and `design/prove_rules.yaml`, never restated in the constitution. | settled |
