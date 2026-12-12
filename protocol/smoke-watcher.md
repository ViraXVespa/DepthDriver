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

## The substrate is verified on a cadence (issue #1041)

The guards above all stand on the start path. What they cannot do is
notice time passing: the watcher restarts itself only when its
checkout **moves**, and nothing moves the laptop checkout between
restarts — so when main advances, a healthy-looking watcher runs
stale code indefinitely. Found live 2026-12-11: a watcher restarted
onto main at 19:25 was 184 commits behind by 22:06, the gap including
judge-closure fingerprint re-pins, and its verdicts in between were
judged on pre-drain rules. The manual restart-after-landings duty
was the only countermeasure, and at the current merge rate no manual
restart stays current for an hour.

The durable fix is a verification cadence that lives beside the
watcher, not inside it: the scheduled task `Muse\SmokeSubstrate`
(script `smoke-substrate-check.ps1` in the laptop's `Muse\` folder,
source in the agent workspace) runs every 15 minutes and compares,
each cycle:

- **The watcher's running code against current main.** It fetches,
  reads the watcher's announced stamp (its own "my code is from
  checkout" line in `smoke-watch.log`) and origin/main, and when the
  gap between them touches the code its verdicts are made of — any
  change under `depthdriver/`, `catalog/` or `workflows/`, or 100+
  commits of drift of any kind — it **re-seats** the watcher: stop
  only the `smoke --watch` python processes, then start the
  `Muse\SmokeWatch` task, whose launcher fetches and fast-forwards
  before starting. The launcher is never invoked in the foreground
  (that shape wedged the queue on 2026-12-11). A dirty checkout is
  never moved and the watcher is never killed into a launcher
  refusal: the drift is named in the substrate log and left for a
  human. Re-seats are debounced to one per 30 minutes; the case
  attempt a re-seat interrupts stands interrupted in the ledger and
  is superseded — the bounded cost every restart of this watcher
  carries. Drift that touches no verdict code is named in the state
  file and the log, not re-seated: the threshold is the judge
  closure, not the commit count, because a restart is not free and
  a docs-only wave changes no verdict.
- **The installed scripts against their sources.** The resident
  scripts in the laptop's `Muse\` folder — the launcher, the
  watchdog, the restart script, the queue runner and its restarter,
  the studio starter, the substrate check itself, and the
  windowless task launcher every `Muse\` task starts through
  (issue #1564; protocol/laptop-queue.md) — are hand
  copies of canonical sources in the agent workspace (the install
  class that left the pre-#833 launcher in place for a day).
  `substrate-manifest.json`, generated from those sources by
  `make-substrate-manifest.py`, records each source's SHA-256; the
  cadence hashes the installed copies against it every cycle. A
  mismatch, a missing file, or a missing manifest is named in the
  log with both hashes. This leg detects and names; it cannot
  repair, because the canonical sources do not live on the laptop —
  the repair is a re-install from the workspace (script and manifest
  together, one step), and the log is its evidence.

Every cycle rewrites `smoke-substrate-state.json` beside the log
with the full comparison — watcher stamp, origin/main, drift count,
judge-relevant files, per-script verdicts, last re-seat — so a
reader (the heartbeat's watcher-substrate check reads exactly this
comparison) sees the state without parsing prose, and a stale state
file is how a dead cadence names itself. Findings and actions are
appended to `smoke-substrate.log`; a clean cycle logs nothing there.

Where the cadence lives was a real choice, made from the installed
record: a queue job cannot be a cadence (the queue is serial, GPU
jobs run for hours, and queue jobs may switch the checkout this
check must never fight); a watcher self-check would put the fix
inside the artefact that is stale — it would reach the watcher only
through the restart it exists to cause, and a background filler
process mutating its own checkout widens the blast radius the
foreground wedge already mapped; folding it into the watchdog would
make every substrate edit re-open the liveness contract. A sibling
task keeps both contracts small, and each is hash-verified by the
other leg's read.

## Decided

- 2026-12-07: the watcher yields to queue jobs by design; the
  watchdog makes a missing watcher self-healing.
- 2026-12-08: the stale-watcher failure mode is named; restarts after
  significant landings are the standing countermeasure.
- 2026-12-09 (#833): a restart must move the checkout to current
  main or refuse saying the checkout is stale — the launcher makes
  the move, the watcher refuses a stale start itself, and every
  smoke status surface names the code it computed with.
- 2026-12-11 (#1041): the resident substrate is verified on a
  cadence — the `Muse\SmokeSubstrate` task compares the watcher's
  running stamp against current main every 15 minutes and re-seats
  it through `Muse\SmokeWatch` when the gap touches verdict code;
  the installed scripts are hash-checked against a manifest of
  their canonical sources on the same cycle, and drift that cannot
  be repaired from the laptop is named in `smoke-substrate.log`,
  never silently absorbed.
