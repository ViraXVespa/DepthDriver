# Laptop job queue

Status: **settled — in force** (Vira, 2026-12-07; studio deploy rule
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

## Decided

- 2026-12-07 (Vira): all live laptop work is serialized through the
  queue; the queue is the one serial resource everything GPU-bound
  waits on.
- 2026-12-07: the studio checkout split (above) — what the studio
  serves can no longer be flipped by another job's branch checkout.
