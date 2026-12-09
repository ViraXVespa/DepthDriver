# Smoke watcher operation

Status: **settled — in force** (2026-12-07 / 2026-12-08).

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

## Decided

- 2026-12-07: the watcher yields to queue jobs by design; the
  watchdog makes a missing watcher self-healing.
- 2026-12-08: the stale-watcher failure mode is named; restarts after
  significant landings are the standing countermeasure.
