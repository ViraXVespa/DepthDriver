# Smoke watcher operation

Status: settled — in force (2026-12-07 / 2026-12-08).

The smoke system itself — cases, verdicts, the ledger, coverage — is
documented in `docs/SMOKE.md`. This protocol is only about operating
the **watcher**: the `dd smoke --watch` process that keeps the ledger
current on Vira's laptop in the background.

## What the watcher is

- **Background filler, by design.** The watcher runs owed smoke cases
  when the machine is idle and yields to laptop-queue jobs' ComfyUI
  work, resuming after its idle window. Do not modify the watcher to
  coordinate with the queue — the yielding is the design, not a bug.
- Its log, `smoke-watch.log`, is append-only, with a `watcher
  starting` marker per session. A restart never erases the previous
  session's final lines. A healthy fresh watcher logs `watcher
  starting` and the current owed count.

## The watcher self-heals — a missing watcher is not a standing state

The scheduled task `Muse\SmokeWatchdog` (script
`smoke-watchdog.ps1` in the laptop's `Muse\` folder, sources in the
agent workspace) checks every 10 minutes that a `dd.py smoke --watch`
process is alive and restarts `Muse\SmokeWatch` if not, recording
revivals in `smoke-watchdog.log` beside it.

Never diagnose "watcher down" as a standing condition: a missing
watcher is revived within the watchdog's cycle. What the watchdog
cannot revive is a **stale** watcher (below).

## The watcher never reloads its code — restart it after landings

The watcher loads its code at process start and **never reloads it**.
A watcher left running across significant DepthDriver landings
derives and runs cases with old code while looking perfectly alive —
found live 2026-12-08, when a watcher running since 2026-12-07
validated the current template with pre-#343 code and every action
case failed instantly while the watcher appeared healthy. The
systemic fix is tracked as issue #423.

The operating rule until that lands: **after significant DD landings,
restart the watcher** — kill its python processes and run the
`Muse\SmokeWatch` task — so it derives and runs cases with current
code. Confirm the restart from the log: a `watcher starting` marker
and the current owed count.

## A restart moves the checkout — or refuses (issue #833)

Restarting the **process** is not enough: on 2026-12-09 an evening's
restart left the watcher's checkout (`source\repos\DepthDriver`)
many merges behind, and the watcher re-proved cases under old
fingerprints while the studio — on current code — read the results
as stale. Two guards now stand on the start path:

- **The launcher moves the checkout.** `run-smoke-watch.ps1` (source
  in the agent workspace; installed copy in the laptop's `Muse\`
  folder — every start funnels through it: the task, the watchdog's
  revival, `restart-watch.ps1`, the queue's restart jobs) fetches
  before starting, fast-forwards a clean tree to origin/main and
  logs the move with the new stamp. A checkout it cannot land on
  current main — dirty tree, not a fast-forward, refs unreadable —
  refuses: the log says **the checkout is stale**, in those words,
  and the watcher does not start. Installing a launcher update is a
  hand copy from the workspace source; nothing else in the path
  changes.
- **The watcher refuses a stale start itself.** A starting watch is
  checked against origin/main (the probe is wired by the CLI); a
  positive mismatch refuses in the same words and runs nothing. A
  launcher that regresses therefore still cannot start one silently.
  An unreadable stamp is honest ignorance, never a refusal.

And so the next contradiction cannot hide: **every smoke status
surface names the code it computed with** — the coverage read prints
its checkout stamp under its header, the Smoke page prints its own
stamp under the verdict and the watcher's stamp (recorded in its
lock) in its heartbeat.

## Decided

- 2026-12-07: the watcher yields to queue jobs by design; the
  watchdog makes a missing watcher self-healing.
- 2026-12-08: the stale-watcher failure mode is named; restarts after
  significant landings are the standing countermeasure.
- 2026-12-09 (#833): a restart must move the checkout to current
  main or refuse saying the checkout is stale — the launcher makes
  the move, the watcher refuses a stale start itself, and every
  smoke status surface names the code it computed with.
