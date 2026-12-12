# Laptop job queue

Status: settled — in force (Vira, 2026-12-07; studio deploy rule
amended 2026-12-08, see `studio-cutover.md`).

All live work on Vira's laptop goes through one job queue — ComfyUI
proofs, smoke runs, studio deploys, studio restarts. Never drive the
laptop concurrently from multiple jobs: concurrent jobs fight over
the GPU and cause constant model swapping. Submit and wait instead.

## The machinery

- The queue lives on the laptop in the `Muse\queue\` folder under
  Vira's user profile (`pending\` / `running\` / `done\`). The runner
  is `run-laptop-queue.ps1` under the scheduled task
  `Muse\LaptopQueue`: one job at a time, FIFO; a higher `priority`
  number jumps ahead.
- The runner's sources live in the agent workspace:
  `run-laptop-queue.ps1`, `register-laptop-queue-task.ps1`,
  `restart-queue-runner.ps1`, `laptop-queue.py`, and
  `laptop-queue-README.md` (installed copy: `queue\README.md` — the
  full operator doc).
- Submit and inspect from the VM with the agent workspace's
  `laptop-queue.py`:
  `submit --by NAME --title T (--dd "smoke --coverage" | --command "..."
  | --script file.ps1 | --deploy-studio) [--checkout as-is|main|branch:NAME]
  [--priority N] --wait`; `wait <id>` and `status [id]` to inspect.

## Checkout discipline

- Jobs declare the checkout state they need. The runner switches the
  laptop checkout **between** jobs only, never during one.
- A job that needs a switch over a dirty tree is **refused** —
  recorded, and its command never runs. A refusal is a fact to report,
  not a lock to pick.
- Wrinkle (found 2026-12-07): the runner's `branch:NAME` checkout does
  **not** fetch first, so the laptop's local branch can sit at a stale
  ref and a proof job silently runs against old code. Until the runner
  is fixed, a branch job that must run the true head needs a
  fetch+reset repair job first — or the job verifies the checked-out
  head itself.

## Job kinds and their traps

- `command` jobs run PowerShell: `&&` is invalid there. Use a
  `script` job for anything multi-step.
- A queue job can report exit 0 on a PowerShell **parse** failure.
  Verify a job's effects by reading the state back, never by the
  exit code alone.
- Studio deploys are the standard `deploy-studio` job kind, not
  ad-hoc restarts.

## Live job logs (#1146)

A job's output is a liveness surface, not just a record. While a job
runs, its live output is `running\<id>.out.tmp` (the runner assembles
`done\<id>.log` from it at exit), and anyone watching the job reads
that file to tell a healthy long run from a hang. Python
block-buffers stdout when it is redirected to a file, so a Python job
that never flushes writes nothing until it exits (or a buffer
fills): on 2026-12-11 the Video B keyset final pass ran healthily
for over half an hour with an unmoving log, and proving it was alive
took GPU forensics instead of a log read.

The contract:

- The runner sets `PYTHONUNBUFFERED=1` in the job process
  environment for **every** job, whatever its kind — `command`,
  `script`, `dd`, and the runner's own `deploy-studio` steps alike —
  so any Python a job runs streams its output as it is produced.
- Job scripts and wrappers that invoke Python directly use
  `python -u` as belt-and-braces, in case a job scrubs its own
  environment.

State of the tooling: the `dd` job wrapper already sets the
variable; the runner-level set that covers the other kinds is the
#1146 runner update, made in `run-laptop-queue.ps1` in the agent
workspace and installed on the laptop from there.

## The studio has its own checkout

Since 2026-12-07 the studio no longer serves from the shared laptop
checkout. It has its own checkout in a `Muse\studio-DepthDriver`
folder under the same profile (own venv, on main), launched by
`start-studio.ps1`. A `deploy-studio` job updates **that**
checkout in place — fetch + fast-forward-only pull on main; a dirty
tree refuses — and never switches the shared checkout, whatever
`checkout` field the job carries.

Studio deploys ride studio landings: when a studio change lands on
main, a `deploy-studio` job runs as part of the same flow. During the
studio cutover this is suspended — no deploys happen off the
`studio-cutover` branch; one deploy follows the cutover merge (see
`studio-cutover.md`).

## Deploy hardening (#639)

A deploy may fail, but it must not leave the studio down. Two
incidents set the shape: a start step that died terminated
(0xC000013A) after a good checkout update (2026-12-09 03:54), and the
FastAPI slice-1 deploy, where the new requirements were installed
into the wrong checkout's venv and the studio died on
`ModuleNotFoundError` (2026-12-09 11:47). The standard `deploy-studio`
job therefore runs, in order:

1. Update the studio checkout (fetch, clean tree, checkout `main`,
   pull --ff-only), remembering the pre-deploy commit.
2. Install the studio checkout's `requirements.txt` into the studio
   checkout's **own** venv. The interpreter path is built from the
   studio checkout only, so no other tree's venv can receive the
   install. An install failure aborts the deploy here — the running
   studio has not been touched.
3. Stop the 8189 listener and start `Muse\StudioServer`. Success
   requires the studio to be listening **and answering an HTTP
   request**; a launcher task that finishes with a nonzero result
   (the terminated-start signature) fails the start at once.
4. A failed start is retried once. A second failure rolls the studio
   checkout back to the pre-deploy commit, reinstalls that commit's
   requirements into the studio venv, and restarts the old studio;
   the job reports failure either way, and its log says whether the
   old studio is running again or the studio is genuinely down.

## The runner's installed copy is hash-verified (issue #1041)

The runner is a hand copy: `run-laptop-queue.ps1` is edited in the
agent workspace and copied to the laptop, and nothing in that step
proves the copy landed — the install class that left a pre-guard
smoke launcher in place for a day while every reference agreed the
guard existed (issue #1041). The substrate cadence that watches the
smoke watcher (protocol/smoke-watcher.md) therefore hash-checks the
runner and its restarter, `restart-queue-runner.ps1`, on the same
15-minute cycle: `substrate-manifest.json` in the laptop's `Muse\`
folder records the SHA-256 of each canonical source (generated by
`make-substrate-manifest.py` in the workspace), and a mismatch is
named in `smoke-substrate.log` with both hashes. Installing a runner
change is now one step — copy the script and the regenerated
manifest together — and the cadence is the proof it landed.

## Every laptop task starts windowless (issue #1564)

The laptop is Vira's desktop, not a server: no process the machinery
spawns on it may show a window. A scheduled task that launches
`powershell.exe` directly breaks this twice over, both observed live
by window sampling on the machine (2026-12-12):

- The console window exists before `-WindowStyle Hidden` is
  applied: a visible flash (~0.5 s) at **every** task start — with
  the substrate cadence on a 15-minute cycle and the watchdog on a
  10-minute cycle, that alone is a desktop pop every few minutes.
- A non-elevated console is delegated to the desktop terminal host,
  whose window belongs to the host process: the hosted process
  cannot hide it at all. The smoke watcher's task ran unelevated,
  so a terminal window opened at every watcher (re)start and stayed
  for the watcher's whole session.

The rule: **every `Muse\` scheduled task starts through
`run-hidden.vbs`** (source in the agent workspace; installed copy in
the laptop's `Muse\` folder, hash-verified by the substrate
cadence like the other resident scripts). It is a GUI-subsystem
launcher: it owns no console, starts the task's PowerShell with its
console hidden from birth, waits for it, and exits with the child's
exit code — so task state (Running while the child runs) and
`LastTaskResult` behave exactly as a direct action did, and a direct
`powershell.exe` task action is a defect, not a style choice. The
per-task register scripts (`register-*-task.ps1` in the workspace)
all encode this; a new resident task registers through the launcher
from its first day. Processes spawned *inside* the machinery (job
children under the runner, the watcher's own children) inherit the
hidden consoles and were verified windowless by the same sampling.

## Decided

- 2026-12-07 (Vira): all live laptop work is serialized through the
  queue; the queue is the one serial resource everything GPU-bound
  waits on.
- 2026-12-07: the studio checkout split (above) — what the studio
  serves can no longer be flipped by another job's branch checkout.
- 2026-12-09 (#639): the deploy hardening above — requirements
  install into the studio checkout's own venv before the restart,
  success requires the studio answering HTTP, one start retry, and a
  rollback that restarts the old studio rather than leaving it down.
- 2026-12-11 (#1041): the queue runner's installed copy is
  hash-verified against its workspace source on the substrate
  cadence; a runner install ships the script and the regenerated
  hash manifest as one step.
- 2026-12-11 (#1146): job logs are live — the runner sets
  `PYTHONUNBUFFERED=1` in the job process environment for every job
  (see "Live job logs" above); a silent log must never again be
  indistinguishable from a hang.
- 2026-12-12 (#1564): every `Muse\` scheduled task starts through
  the windowless launcher (`run-hidden.vbs`); a direct
  `powershell.exe` task action is a defect. Verified by window
  sampling on the laptop, not by configuration inspection.
