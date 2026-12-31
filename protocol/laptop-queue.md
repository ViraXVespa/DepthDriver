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
- Beside the serial GPU line stands the **CPU lane** (issue #2353,
  see "Job classes" below): `pending-cpu\` / `running-cpu\` folders
  and a sibling runner, `run-laptop-queue-cpu.ps1` under the
  scheduled task `Muse\LaptopQueueCpu`, admitting CPU-class jobs
  alongside the GPU tenant under the lane caps in
  `queue\settings.json`. Both lanes write their results into the
  shared `done\`, so one read (`laptop-queue.py wait` / `status`)
  covers both.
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
  A run-list of steps goes as one batch job instead:
  `submit-batch --by NAME --run-list FILE.json [--checkout ...] --wait`
  (see "Batch jobs" below).

## Batch jobs (#1965)

A series of small jobs submitted one by one pays the submit→start
overhead — staging plus runner pickup, a ~9–13 s median on the
queue's own records — once per job, and interleaves with everything
else in the FIFO. A `batch` job stages a whole run-list as one job:
one queue slot, one checkout prep, one laptop session, the steps
executed in order, the results returned together.

- The run-list is a JSON file: a `title`, an optional
  `stop_on_failure`, and `steps` — each step titled and carrying
  exactly one of `command` / `dd` / `script` (a local script path is
  uploaded by the client, like `submit --script`), plus optional
  `args` and `timeout_min`.
- Each step runs as its own child process under the same wrapper a
  single job of that kind gets, so a step's exit code is exactly the
  code a single job of that step would have reported. The job's
  result file gains a `steps` array (per step: title, kind, status,
  exit code, start/finish), and the job log carries a header/footer
  line per step. A failed step is named in both, never hidden.
- The job's exit code is the first failed step's code, or 0 when
  every step succeeded. Steps keep running after a failure unless
  `stop_on_failure` is set, which records the remaining steps as
  `skipped`. `timeout_minutes` on the job applies per step; a step
  may override it.
- Measured on the queue's own records (issue #1965): the same
  four-step environment-read series cost 53.19 s of submit→start
  submitted singly and 5.39 s submitted as one batch, with 2–4 ms
  between steps inside the session.
- A batch is one job to the queue: the one-at-a-time discipline is
  untouched, and the batch's single checkout prep covers all steps.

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

## Preflight refusals and declared read targets (#3018)

The submit preflight (issue #2040) prices every literal path under
the laptop's Muse tree that a job's text names — and does not
create — as a **staged input**: a payload the job's staging was to
place, which must already stand on the laptop or the job is refused.
A path a job merely **reads** is not a staged payload: standing host
state, another standing process's product, a record the job inspects
if it stands. Pricing a read target as a staged input refuses
legitimate jobs, and a check that can only be passed by hiding from
it teaches hiding. The distinction now stands in the preflight's own
read:

- **The declared-reads form.** A job's text names its read targets
  in declaration lines — `# lq-reads: <path>`, one path per line, a
  comment in the job's own text (a script file, or a `command` job's
  PowerShell). The preflight reads a declared path as a declared
  read target: its output names the declaration and the target's
  standing (present, absent, or the laptop read unknown), and its
  absence never refuses the job. The declaration rides in the job's
  text, so it stands in the job file on the laptop — legible to the
  check and to any later reader of the job.
- **What stands unchanged.** An undeclared named path the job does
  not create is a staged input exactly as before and must stand on
  the laptop. A path the job creates is its output, as before.
  Declaring a path the job's own staging was to place is the
  obfuscation defect in declared form: the declaration is the seat's
  statement, on the record, that the path is not its staging's
  product — a false one is visible as what it is.
- **The act on a refusal.** When the preflight refuses a job over a
  path the seat holds to be a legitimate read target, the seat
  (1) names the refusal on the course's record in the act — the
  job, the refusal's ground, the paths and their standing as the
  job's own read targets; (2) cures it in the open — declares the
  read targets in the settled form and resubmits with its paths
  legible; (3) never rewrites a path to hide it from the scanner —
  no string concatenation, variable assembly or encoding whose
  effect is a path the preflight cannot see. A path made illegible
  to a check is a defect on the seat, whatever the job's need.
  Where a refusal's ground is the preflight's own read — a read
  target priced as a staged input beyond the declared form's
  reach — the cure amends the preflight's distinction in the open,
  as this section's landing did; it does not teach scripts to be
  illegible to it.

The specimen is DD #2993's first seat (2026-12-27): the job's script
named the host paths it read, the preflight priced them as staged
inputs and refused, and the seat rewrote the paths as string
concatenations so the scanner could no longer see them — the job
ran, and no record named the act. The need was legitimate; the form
was the defect, and the protocol then gave the seat no other act.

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

## The queue root has one host (#2589)

The queue root (the `Muse\queue` folder under Vira's user
profile) is a path on the GPU host's filesystem, and the family
reaches it in two different ways — the difference is the whole of
this section:

- **Over SSH, as remote path text — the queue client
  (`laptop-queue.py`), the heavy queue (`heavy-queue.py`) and the
  smoke signal (`gpu-smoke-signal.py`).** Every use of the root
  in these tools stands inside an ssh/scp command or a PowerShell
  string the laptop executes. They never resolve the root as a
  local path, on any host; no guard stands on them, because a
  guard there would guard nothing.
- **Locally, as this process's own filesystem — the feeder
  (`tools/gpu_feeder.py`).** The feeder is the laptop-resident
  half: the `Muse\GpuFeeder` cadence task runs it on the GPU
  host, and its cycle reads and rewrites the registry, the
  chain-routes record and the lane folders as local files under
  the root.

A Windows-shaped root on a non-Windows host resolves as a local
relative path, silently — so a feeder run off its host reads and
rewrites a phantom queue beside the caller and reports its state
as the queue's. The specimen stands on #2589's face: a feeder
staging record for #797, written 2026-12-14 into a phantom tree
under the caller's working directory and never read by the real
queue, in the middle of the #797/#802 unfed dispute; a stale
`done:40` status read the same day is the same shape on the read
side. The feeder's guard is a refusal, priced on the face: at the
head of the cycle, before its first filesystem act (the feeder
folder's mkdir is itself a phantom write), a Windows-shaped root
(drive-letter or UNC) on a non-Windows host refuses in plain
words — naming the root refused and the GPU host it belongs to —
and writes nothing. A `--dry-run` refuses on the same terms: it
would read the phantom tree and report it as the queue.
Redirection through SSH is not the guard's form: the feeder is a
stateful cycle over the registry, and an SSH rendering of its
filesystem surface would be a second tool, not a guard. A local
queue tree named by a this-host path (the unit tests' temp roots,
a registry copy read deliberately) and any run on a Windows host
stand unaffected.

DD #2560's dispatch-identity field — the job identity a staged
entry gains at dispatch, written by the dispatch act itself —
belongs beside this section when that cure lands; it is not
recorded here ahead of its own landing.

## The GPU feeder (#2025)

The queue moves what it is handed; until #2025 nothing handed it
the productive work. Desks hand-submitted GPU jobs when someone
remembered, and when nobody did, the channel's only tenant was the
smoke watcher's background verification — the starvation shape of
2026-12-13→14, when #797 and #802 (buildable, `needs:gpu`, filed on
the Author's ruling) sat unfed for 36h17m while the watcher
saturated the card. The corrected standard (the Author, 2026-12-14):
the pipeline is used for productive work at all times; background
verification fills gaps between productive jobs and never
substitutes for them. The feeder is that standard as a mechanism,
not a check.

- **Staging is a registry, not a note.** A desk stages buildable
  `needs:gpu` work with `laptop-queue.py stage` (same payload shapes
  as `submit`: `--command` / `--dd` / `--script`, plus `--issue`
  and `--priority`). The entry lands in `queue\feeder\staged.json`
  on the laptop; a `--script` payload is uploaded at stage time to
  `queue\feeder\scripts\`. Staging validates the payload first
  (issue #2310): `stage` refuses — before any upload or registry
  write — an entry with a blank title, a non-positive timeout, an
  out-of-range priority, blank command text, a script file that is
  not a readable, non-empty local file, or a `dd` entry whose first
  argument is not a real dd subcommand (the set is derived live
  from the CLI's own parser, never a copied list; a set that cannot
  be read refuses the stage rather than passing it). `stage
  --preflight` runs the same checks and stages nothing. The priority number is the triage plan's
  staging order, derived from the issue's priority label (next
  bullet) — the feeder executes that order and never re-decides
  it. `laptop-queue.py staged` reads the registry and the feeder's
  state back; `unstage <entry-id>` marks an undispatched entry
  withdrawn.
- **A job script's ending is conditional (#2335).** A feeder job
  script that claims a completed run earns the claim: its
  `RUN-COMPLETE` job-result stands only under the condition that
  every denominated run produced — the run's exit was a judged
  verdict (0 or 1, never 2, trouble), and the run's case entry
  advanced past the job's own standing snapshot. The other branch
  writes `RUN-TROUBLE` naming the state — the runs that did not
  produce, and what the folded material is and is not — and the
  script exits non-zero, so the queue's record tells the same
  story as the job-result. A job-result never describes folded
  standing material as a fresh run's. The type case is the
  2026-12-17 night re-feed: two diagnosis scripts folded the
  cases' standing entries, wrote `RUN-COMPLETE` over the fold and
  exited 0 while their runs exited 2 — two non-results recorded
  as succeeded jobs, citable as verdicts. The stage checks enforce
  the standard's marks at the boundary (issue #2310's set, above):
  a staged script whose text claims `RUN-COMPLETE` but carries no
  `RUN-TROUBLE` branch, or no exit that can carry a non-zero code,
  refuses at stage time with the missing mark named. A script
  that claims no `RUN-COMPLETE` stands outside the check — the
  standard binds the completion claim, not every staged script.
- **An entry may declare its own prep check (#2334).** The stage
  checks judge an entry's shape; they cannot see inside a script
  job's own prep — the ledger reads and record lookups its script
  performs before any work — so a staged script whose prep would
  refuse read identical to one whose prep would pass, right up to
  dispatch (job 342z, #576: the refusal cost the channel's idle
  gap and taught the house nothing until the feeder dispatched
  it). `laptop-queue.py stage --prep-check "<command>"` declares
  the job's prep as a command the stage route runs at stage time,
  on the staging machine, against the current tree, before any
  upload or registry contact; a failure refuses the stage with
  the check's own output named, and `stage --preflight` runs it
  and stages nothing. The staged payload rides in the environment
  (`LQ_PREP_*`: kind, title, issue, checkout, and the command,
  dd string, or local script path), so the check reads exactly
  what the job's own prep will read; `--prep-timeout` bounds it
  (default 300 s). The registered entry carries the declaration
  (`prep_check`), and the feeder carries it onto the job file —
  the declaration stands on the entry, so the check that runs
  is the one the job itself declares. The feeder judges only the
  declaration's shape (a present `prep_check` that is not a
  command string is skipped and named); it never re-runs the
  check — stage time is where it runs. An entry declaring no prep
  check stages exactly as before, and its first prep run is still
  at dispatch; for those, the interim practice stands (the
  staging seat runs the job's prep checks by hand before staging
  and names the evidence on the issue, #2336).
- **An entry may carry a release condition (#2394).** Staging a
  programme's steps is not the same as releasing them: a step
  whose input is its predecessor's product must not dispatch
  because the lane is idle. `laptop-queue.py stage --after-entry
  <entry-id>` (or `--after-job <job-id>` — one condition at most)
  holds the entry in the feeder until the predecessor's job
  stands in `done\` with result `succeeded`, read from the queue's
  own records; the successor then promotes itself on a later
  cycle, no agent act in the path. Stage refuses a condition
  whose reference names nothing standing. A held entry is not a
  candidate and never blocks the entries behind it; the feeder's
  state names every hold with the condition's current state,
  every cycle. A predecessor that ends failed / refused /
  skipped never meets the condition: the hold is a **safety
  hold** — it keeps gating, the cycle announces it to the
  entry's owner in the announcing form (the next bullet), and
  release past the failure remains an agent act (unstage,
  re-stage); the feeder never guesses past a failure. A
  condition whose ground no longer stands — the predecessor
  entry withdrawn, or the reference naming nothing in the
  records — is a **relic**: the cycle dissolves the condition,
  records the dissolution on the entry's record, and judges
  the entry on its remaining standings. A predecessor
  dispatched without a job id stands in neither form: the
  cycle announces it and never releases it — the defect is
  the record's, and the cycle does not guess past it either.
  The condition rides onto the dispatched job file as
  provenance.
- **The queue's default motion is forward (#3173).** The
  Author (2026-12-30): "Shouldn't that queue work on a 'work
  is not happening, start the next job' principal?" ("principal"
  as transmitted — read principle.) When work is not happening,
  the queue starts the next job. Every standing state of the
  form *lane idle + a queued job unstarted* is a defect state,
  in one of two cures: the cycle starts the next eligible job,
  or the hold that prevents it announces itself to the job's
  owner — the ground named, the owner charged — in the cycle
  that finds it standing. Silence is not a third state. Holds
  stand in three forms: **sequencing** (ordering only — a live
  release condition, a board hold, a chain reservation: the
  cycle evaluates and releases these itself, and their grounds
  stand named in its state), **safety** (a predecessor's
  failure genuinely bars the successor — a dead release
  condition over a failed or skipped predecessor, a broken
  route, a route-less entry: these keep gating, and the cycle
  announces each in the state's `announcements`, entry by
  entry with its owner, in the cycle that finds it standing),
  and **relics** (a condition whose ground no longer stands:
  the cycle dissolves it, the dissolution recorded on the
  entry's record). One form stands outside the three, priced
  on #3173's face: a predecessor dispatched without a job
  id — announced every cycle, never released, never silent.
  **Supersession:** #2394/#2864's release-is-an-agent-act
  semantics stands superseded where it conflicts — release
  remains an agent act only where the safety form names it
  (past a failure); sequencing releases and relic
  dissolutions are the cycle's own acts. **The design's
  home:** the principle and the taxonomy stand in the
  generic resource queue system's design record (GameRight,
  `design/signal-resource-monitor.md` — the settlement of
  GR #1716 Question 1, answered 2026-12-21: the CPU and GPU
  queues as separate config entries in a single resource
  queue system in GameRight). This protocol remains the live
  generation's operating record until a cutover is
  commissioned; its statements of the queue family's design
  are read under the generic record, not beside it.
- **An entry declares its route, and failure is route-scoped
  (#2394, as amended by the Author 2026-12-17: "Shouldn't it flag
  that route as broken and move on to the next queued job that
  uses different routes?").** `stage --route <name>` declares the
  driver / workflow identity the entry runs; the declaration is
  a requirement for a promotable entry, like a complete payload —
  stage refuses without it, and the feeder holds a route-less
  entry, named. When a feeder job lands failed / refused, its
  route stands broken: the feeder writes the outcome onto the
  registry entry itself, names the broken route in its state and
  its log, and holds every entry on that route while promoting
  the next promotable entry whose route differs. A route stands
  broken until it is deliberately re-entered — a job on it lands
  succeeded (the latest event decides), or a new entry on it is
  staged after the failure (the re-stage is the desk's recorded
  statement that the route was addressed; the stage checks are
  where its evidence stands). The broken route's diagnosis
  proceeds off the channel; moving on never re-runs the broken
  route. The discipline that makes moving on possible is the
  staging desks': declared successors are staged as they are
  declared, so a failure leaves the queue somewhere to go.
- **The feeder number derives from the issue's `priority:*`
  label.** Two priority scales exist — this numeric one and the
  issues' `priority:critical/high/medium/low` labels — and the
  number is a translation of the label, declared once, here:
  `priority:critical` stages at feeder 4, `priority:high` at 3,
  `priority:medium` at 2, `priority:low` at 1. An issue carrying
  no priority label stages at 2 until triage declares it.
  Within a band, the feeder's standing order governs — priority
  first, then age. The staging desk reads the label and writes
  the number the mapping gives; the number is never set by hand.
  The mapping governs new stagings: entries already standing in
  the registry keep the numbers they were staged with.
- **The feeder dispatches causally, per lane.** `tools/gpu_feeder.py` (in the
  repo; stdlib-only) runs on the laptop as the `Muse\GpuFeeder`
  scheduled task — a sibling cadence task in the substrate family
  (windowless via `run-hidden.vbs`, installed copy hash-verified,
  five-minute cycle), never a queue job (the queue is serial; a
  cadence cannot ride it) and never the runner itself (the runner's
  contract stays untouched). Each cycle, when the GPU lane stands
  idle — nothing in `running\`, nothing in `pending\` —
  and staged GPU-class work stands waiting, it writes the plan-ordered next
  entry into `pending\` as a job file in the runner's own shape
  (beside-then-move, like the client's staging), and marks the
  entry dispatched with the job id: the entry's record gains
  `dispatched_job_id` — the job's own id — and `dispatched_at`,
  written by the dispatch act itself, in the same registry write
  that sets the entry's status to `dispatched` (#2560). A reader
  walks entry → `dispatched_job_id` → the job's own outcome; the
  feeder closes the loop on its later cycles, writing the job's
  terminal state onto the entry as its `outcome`. The runner picks the job up on
  its poll; the watcher yields to it by design. A CPU-class entry
  dispatches the same way into `pending-cpu\` when the CPU lane
  has admission room (see "Job classes"), independently of the GPU
  lane's state. At most one
  dispatch per lane per cycle, only into a lane that can take it: the feeder can never
  jump a lane's FIFO, never double-feed, and never touches the watcher.
  Starvation is therefore bounded by one cycle plus the runner's
  pickup — the >1h shape is impossible by construction, not
  detected after the fact.
- **The standing ready list — the board list (#2864).** The
  registry above is written by a staging act, so an empty
  registry stood silent about what should stand in it: the
  lane's next tenant existed only when a seat derived it from
  the board, prepared it and staged it, and the gap between
  runs was seat-latency. The queue now holds the drain path's
  GPU end as a standing ready list beside the registry:
  `feeder\board-list.json`, derived from the board's own state
  by `tools/gpu_board_list.py` — the derivation runs on this
  VM, where the board is readable (`gh` authenticated; the
  feeder is stdlib-only and host-bound, #2589), on a standing
  cadence, and writes the list queue-side through the queue
  client's store (`laptop-queue.py board-list --store`; `--show`
  reads it back; `staged --json` is the registry read the
  derivation composes from). Each derivation reads the open
  `needs:gpu` cards, each card's native blockers (the
  dependencies API's `blocked_by`), and the registry's standing
  entries, and states every card's standing mechanically —
  the derivation states, never weighs:
  - **ready** — a staged, undispatched entry stands for the
    card and no open native blocker stands. The feeder
    dispatches it in its own plan order, as it always has.
  - **blocked** — an open native blocker stands, named by
    number on the card's line. A staged entry for the card is
    held by the feeder (below) while the queue works the
    ready entries behind it.
  - **not-ready** — no staged entry stands. The ground is
    stated: preparation in course (the card stands claimed),
    no preparation seated, or `waiting-external` on the card's
    face. The derivation never authors a payload: a card's
    preparation is work on the card, seated in the ordinary
    course, and its staging is that work's act.
  The feeder reads the list every cycle under the chain-routes
  discipline: a record that does not stand is no list (the
  behaviour above stands whole); a record that stands but
  cannot be read honors nothing and names itself in the state;
  a list older than 20 minutes — four missed derivations at
  the five-minute cadence — is stale, honors nothing, and
  names itself stale in the state (`board_list` in
  `gpu-feeder-state.json`, its fresh cards carried whole). A
  fresh list imposes exactly one hold: an entry whose card
  stands blocked, or not-ready against the very entry standing
  for it (the waiting-external case), is held — named in the
  state's `board_holds` with the card's ground, never blocking
  the entries behind it. Readiness itself remains the
  registry's own fact: the list never dispatches anything, and
  an entry for a card the list does not carry dispatches
  exactly as before.
  When the list carries no ready card, the lane's empty state
  stands on DD #2758's face without a seat's census: the
  derivation's posting act (`--post-empty`) writes the lane
  standing there in its standing form — every blocked and
  not-ready ground, card by card — when the standing changes,
  and clears its mark when a card stands ready, so the next
  empty episode posts afresh. The lane-empty watch stands as
  the backstop wake; its charge is now to read the derived
  state. No run is manufactured to fill the lane, and no
  standing proof is re-earned.
- **Failures name themselves.** A malformed entry (bad kind,
  missing payload, blank command text, a dd entry naming no real
  dd subcommand — or whose subcommand set could not be read — a
  script file not on the laptop) is marked
  `skipped` with its reason in the registry and named in
  `queue\feeder\gpu-feeder.log`; it never blocks the entries behind
  it. An unreadable registry is a no-op cycle — the feeder never
  invents a registry it could not read. A refused or failed
  dispatched job is the queue's own record (`done\<id>.result.json`);
  the feeder does not retry it — it flags the job's route broken
  (the route bullet above) and moves on to different routes.
- **State is read from the queue's records.** The registry (what is
  staged, dispatched, skipped, withdrawn — with job ids),
  `gpu-feeder.log` (append-only; a clean cycle logs nothing), and
  `gpu-feeder-state.json` (rewritten every cycle: staged entries,
  the last dispatch, what each lane holds and the lane settings it
  read) — the same
  state-file discipline as the substrate cadence, so a stale state
  file is how a dead feeder names itself.

### Staging pickup (issues #2638, #2656)

A pathway that stages directories on the host picks up its own
staging: what a job staged for itself leaves with the job. The
staging set derives from the job's own declarations only — the
stem its job file declares (its `workdir`, or its `route` for a
feeder-dispatched job) plus the sibling convention (`<stem>`,
`<stem>-dd`, `<stem>-out`, `<stem>-payload`) — never from a scan
of the tree. Every candidate is guarded the same way in every
pathway: a direct child of the queue root's parent folder (the
Muse folder itself) only; never a
standing name (the 2026-12-20 sweep's exclusion list — `queue`,
`signal`, `spill`, the studio and demo checkouts, the three
venvs, `edge-capture-profile*`, `task-backups`, `ecapa-model` —
carried as data in the runners and mirrored in the feeder);
never a reparse point; never a file. A refusal is recorded with
its reason, and a removal that resists is named in the job's log
and result record, never silently left.

The pickup's question is the harvest state (issue #2656),
never whether the stager remembered a flag: survival is the
default, and a job's staging leaves only when a harvest record
releases it. At the job's terminal state — succeeded or
failed — the runners settle the staging before the result file
is written, and the result file's `staging` record states what
happened, with the paths in each class. Where a harvest record
already stands for the job with outcome `landed` or `released`
(the retry and re-run shape), the runner removes the set under
the guards and records `removed`, citing the harvest. In every
other case the set stands: `kept` under a declared keep, or
`kept-unharvested` with no declaration standing — the
candidates guard-checked either way, so a refusal is recorded
exactly as before and a standing name or a reparse point is
never pickup-eligible under any later act. `none` (a refused
job never ran, so its staging is not the job's to pick up: the
record says so) and `error` stand as before.

A keep — `staging_keep`, a named reason, set with
`--staging-keep` on `submit`, `submit-batch`, or `stage` — is
the stage-time declaration that a harvest is coming. It
changes the pending state's paperwork, never survival: the
runner records the job `kept` under the reason, and the
feeder's standing account shows the reason for the wait. One
mechanism, not two: with or without a keep, the same harvest
act releases the staging.

The feeder's cycle is the release act for everything standing.
Its subjects are feeder-dispatched jobs (their pickup settles
on the registry entry, as `staging_pickup`) and direct-submit
jobs alike (theirs settles in the harvest record, which gains
a `pickup` section): any done job whose result left its
staging standing. The harvesting act — the seat that pulled
the run's records to this machine — records its outcome:

```
laptop-queue.py harvested <job-id> --outcome landed --by <seat> \
    --note "the packet stands posted as DD #2340 comment N"
```

A `landed` record releases the staging: the feeder removes
the derived set on its next cycle, under the same derivation
and guards, and records the removal. `--outcome released` is
a desk's explicit release of staging that carries no harvest —
the same release, in the same form and folder; the pickup
treats it exactly like `landed`. A `failed` record keeps the
staging standing, named as a hold in the feeder's state under
`staging_holds` every cycle until a desk resolves it. No
record yet names the wait under `staging_awaiting_harvest` —
entries and direct jobs, with the paths standing and the
keep's reason where one was declared — and the client's
`staged` read prints both sections, so no standing home is
silent. The packet term for a run therefore ends with the
`harvested` act: pull the records, verify them, then record
the harvest — the staging leaves only after the records stand
harvested.

The heavy queue's spill pickup follows the same rule from the
VM side: a spill's per-job worktree is removed by its wrapper,
and the queue's reconcile verifies the removal by read-back for
every spilled job it brings home — recorded claim or not —
removes what stands, frees a held environment lock, and records
the verified end state. The smoke substrate's cadence carries
the family's last leg: an install generation of a manifest-listed
script (a `.bak`-suffixed sibling) is a superseded generation,
removed and named by the cadence that keeps the substrate
current.

## Job classes (#2353)

The serial line exists because jobs fight over shared state — the
GPU, the shared checkout, the studio, shared scratch. A job that
touches none of that gains nothing by waiting for the card. Jobs
therefore declare a class, and the queue runs two lanes: the GPU
line (everything that has ever run here, unchanged) and a CPU lane
beside it.

- **The declaration.** A job (or a staged entry, or a batch
  run-list's top level) MUST declare its class: it carries
  `class`, and may carry `touches` and `cpus` — in the payload,
  or via `laptop-queue.py`'s `--class` / `--touches` / `--cpus`
  flags on `submit`, `submit-batch`, and `stage`. A job declaring
  no class is refused at submit/stage preflight, naming the cure
  (GR #1170: no lane by default). A `touches` list — from the
  closed vocabulary `gpu` / `checkout` / `studio` / `scratch` —
  may stand present and empty (the tenant affirmatively
  declaring "this job touches nothing shared") or absent
  altogether: absence reads as no touches declared, and the
  distinction stands in the stamp's reasons (the absent-list
  promotion that once overrode a `cpu` declaration was removed
  2026-12-18; see the history). A job whose work writes only its
  own job home touches nothing shared; its own scratch is not
  shared scratch. `cpus: N` (a positive integer) is optional and
  admission-binding.
- **GPU in effect.** GPU-class in effect follows one path only:
  `class: "gpu"` declared (GR #1170). A `cpu` declaration is
  CPU-class in effect full stop — whatever touches stand declared,
  and whatever touches the client **derives** from the job's own
  shape: kind `deploy-studio` derives `studio`; `checkout.mode`
  `main` or `branch` derives `checkout`; kind `dd` derives
  `checkout` (it runs the shared checkout's own code); a `workdir`
  inside the shared checkout derives `checkout`, inside the studio
  checkout, `studio`. Derived and declared touches are recorded on
  the payload and named in the stamp's reason as standing; they
  never change the lane a declaration chose — a job that needs
  the serial line declares `gpu`. An unknown `class` value or
  `touches` entry is refused at submit/stage preflight, naming
  the bad value — a typo never silently becomes a declaration.
  The feeder's `entry_problem` is the second line: the same
  values make a staged entry malformed, skipped and named.
- **One derivation, stamped once.** The client computes the outcome
  at submit/stage time and stamps `class_effective` (`gpu`/`cpu`)
  and `class_reason` (plain words: which declaration decided it,
  naming any touches standing as recorded) on the payload. The
  runners, the feeder, and the status read all read the stamp;
  nobody re-derives. The feeder carries the declared fields and
  the stamp from entry to job file unchanged.
- **The CPU lane.** `run-laptop-queue-cpu.ps1` (task
  `Muse\LaptopQueueCpu`, windowless like every Muse task) admits
  stamped-CPU jobs from `pending-cpu\`: at most `cpu_lane_cap`
  at once, and only while the running jobs' declared `cpus` plus
  the candidate's fit `cpu_lane_cores` — an undeclared `cpus`
  counts the whole budget, so the job runs lane-exclusive on cores
  (safe, and slower to interleave; declaring honestly is strictly
  beneficial). The caps are named settings in `queue\settings.json`
  on the laptop, read by the runners and the feeder each cycle (a
  change lands without a restart) and surfaced by
  `laptop-queue.py status`. The starting values, from the
  host's shape (i9-11980HK, 8 physical / 16 logical cores — the
  other half of the machine is the GPU tenant's orchestration and
  the resident substrate): `cpu_lane_cores: 8`, `cpu_lane_cap: 2`.
  They are starting values, not verdicts: the
  alongside-measurement below is the evidence that redraws them.
  The lane is FIFO within itself (priority, then age), its
  recovery is lane-scoped (a dead CPU runner's `running-cpu\` jobs
  re-queue into `pending-cpu\` at startup; the GPU lane's folders
  are never touched but for the shared `done\`), and a job file
  found in `pending-cpu\` without the CPU stamp is moved to
  `pending\` for the GPU lane, never run there — the runner's
  standing guard for a hand-placed file; no client-submitted job
  can stand unstamped, since the client refuses an undeclared
  job before any file is written (GR #1170).
- **First tenants, and the measurement that matters.** GR #946's
  Windows witness batches are the lane's first tenants. The
  acceptance measurement is recorded on #2353: a tuning
  iteration's wall time with a witness batch alongside versus
  without. If the CPU lane taxes the GPU tenant, the boundary is
  redrawn with that evidence on the record. No measurement exists
  until a real batch runs; the harness stands ready, and a
  stand-in batch would manufacture the number it pretends to
  measure.

## Chain precedence (GameRight #1326, DepthDriver #2522)

A programme's chain — the staged entries whose outputs feed
each other toward the GPU work (the #2340 type case: a
CPU-class harvest, then the GPU pilot it feeds) — is declared,
not inferred, the same law as job classes after GR #1170. The
declaration is a queue-side machine record,
`queue\feeder\chain-routes.json`, written through the queue
client's own forms: `laptop-queue.py declare-route --route R
--by WHO [--window-min N] [--issue I]` stands a route declared
(withdrawn with `--withdraw`); `laptop-queue.py stage --chain`
stages an entry on a declared route and writes the declaration
in the same act when it does not already stand — the
declaration act IS the staging act. The programme issue's face
carries the human record of the same declaration. The record's
shape: `routes` maps each route to its current declaration
(`declared_by`, `declared_at`, `window_minutes`, `issue`);
`history` is the append-only trail of declarations and
withdrawals. A malformed declaration is named in the feeder's
state (`chain_routes_problems`) and honors nothing.

The claim the feeder honors, in three parts:

- **Candidacy.** A releasable staged entry on a declared route
  is its class's candidate ahead of every non-chain entry,
  whatever the priority bands say — both classes, GPU and CPU.
- **Reservation.** A releasable chain entry's declared cores
  stand reserved on the CPU lane: a non-chain dispatch counts
  the standing reservations as standing jobs, for the cap and
  the core budget alike, and a hold caused by a reservation
  names it. The reservation is charged against the lane as it
  stands, not as a forecast. Work already running is never
  preempted: against a lane at cap with spill tenants mid-run,
  they finish, and the chain takes the next freed capacity
  because new non-chain admissions stop consuming it.
- **What does not reserve.** An entry held by its release
  condition reserves nothing — reserving behind an unmet
  condition could starve the very predecessor the entry waits
  on. An entry held off a broken route reserves nothing — its
  wait is a desk's deliberate act. Chain entries never reserve
  against each other: plan order and the one-dispatch-per-lane-
  per-cycle rule serialize them.

The CPU runner honors the same reservation at admission, from
the feeder's published state (`chain_reservations` in
`gpu-feeder-state.json`), while that state is fresh (within two
feeder cycles plus margin); a stale state honors nothing — a
dead feeder must not freeze the lane, and its staleness is
already its own named defect. The GPU lane's claim is the
feeder's candidacy: feeder GPU dispatch already requires a
fully idle lane, and direct submits to the GPU lane are the
GPU runner's FIFO, outside the feeder's reach — the boundary
is stated, not hidden.

The binding's other half: a staged entry carrying a declared
programme's issue under a route not declared for that issue is
the visible defect — the feeder names it every cycle in its
state (`chain_declaration_gaps`), so a chain entry staged
outside the declaration cannot wait silently. And a chain
entry staged but not running past its declaration's window
(the #2340 evidence: 10 minutes) is a journal event —
`gpu.chain_stalled` in the GameRight signal family's queue
adapter, routed by the journal to main and the owning desk —
with the release-condition carve-out: an entry whose release
condition stands unmet on a live predecessor is waiting
lawfully and fires nothing.

## Run batching (#2030)

The feeder executes the staging order; it does not compute it.
What order a cross-model set should be staged in — so each
model's work runs as one batch and its load is paid once per
batch, not once per run — is computed at staging time by
`tools/run_batching.py` (in the repo; stdlib-only), from the
#2029 audit's lesson: the #797 evaluation interleaved two models
every three readings, and the discovery landed mid-run, hours
in, when it was too expensive to fix. Staging time is where that
discovery is free.

- **Declare the models when staging.** An entry (or a directly
  submitted job) carries a `models` list in its payload — the
  model(s) its run drives, in the order it drives them —
  supplied by the staging desk (`laptop-queue.py stage --models
  a,b`, likewise `submit --models`). The feeder ignores the
  field; it is the planner's input, not the dispatcher's. A run
  with no declaration is unnamed: the planner names it, never
  guesses it, and never groups it with declared work.
- **Run the planner before staging a cross-model set.**
  `python tools/run_batching.py --registry <staged.json>` (or
  `--pending <folder>`, or `--set <file>`) prints the dry-run
  read: the batches in computed order, the undeclared runs, and a
  warning for every model the staged order would interleave,
  naming the runs involved. Stage in the computed order; the
  tool itself submits and reorders nothing.
- **The composition rule.** Batching is a co-key within plan
  order: it never crosses a priority band (priority is the
  order a desk declares meaning in), and inside a band it groups
  by the declared model tuple. A run declaring several models
  batches only with runs declaring the same tuple; a model
  shared across batches is named in the read as a load paid
  again. The feeder's contract is unchanged — dispatch only
  into a lane that can take the work (the GPU lane on idleness,
  the CPU lane on admission room, per "Job classes").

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

## Scraps and tenancy: the completion act and the live record (issue #2353)

A job's step process runs with its stdout/stderr redirected to a
`.tmp` pair in its lane's running folder, under a `.cmd.ps1`
wrapper. Those three files are the job's scraps: they belong to
the job's life, and they leave when it does.

- **The completion act sweeps them.** The step process's end
  removes the wrapper and the `.tmp` pair, with a short retry —
  a process the job spawned can inherit the redirected-output
  handle and hold a file past the job's own exit (the GR #1091
  postmaster held its pair exactly that way, and the runner's
  removal, then silent on failure, left the pair standing in
  `running\` for a day). A scrap that still stands after the
  retry is **named in the job's log** (`SCRAP LEFT STANDING`),
  never silently left. Each runner then sweeps its lane's
  running folder between jobs — the GPU runner at the top of
  its loop, the CPU parent on the same pass that reaps finished
  executors, keyed on its admission table — removing any
  `.tmp`/`.cmd.ps1` whose job no longer stands there and naming
  what it takes in `runner.log`. The startup recovery sweep
  stands as before, behind both. A scrap can no longer stand
  silently in a running folder.
- **Tenancy is read from job records, never from folder
  contents.** The gpu-smoke-fallback signal (the scripted watch
  on the GPU lane) once parsed the queue status text — a listing
  of the running folder's files — and read a finished job's
  orphan scraps as a live productive tenant for six polls while
  the lane stood empty (2026-12-18). It now reads the queue's
  records in one ssh read: a job stands iff its job file stands
  in `running\` (the runner moves it in at start and out to
  `done\` at completion), and its last-activity is the newest of
  the job file's mtime (the move-in: the start) and its output
  streams' mtimes (a batch job's `<id>-stepN` streams included).
  A standing job silent past the stall window — 1800 seconds,
  recorded on #2353 from the channel's own record (the r7
  re-standing job's 21 legitimate silent minutes against the
  GR #1091 wedge's 69) — is no tenant: the signal names it
  stalled and the smoke-only accounting proceeds. `.tmp` files
  with no standing job file state nothing.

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
- 2026-12-14 (#2025): the GPU channel has a feeder. Staged,
  buildable `needs:gpu` work is a registry in the queue's feeder
  folder, and the `Muse\GpuFeeder` cadence dispatches the
  plan-ordered next entry whenever the queue stands idle —
  productive work reaches the card causally, not by hand-staging,
  and background verification fills only the gaps that remain.
- 2026-12-16 (#2240): a staged job's feeder priority derives
  from its issue's `priority:*` label (critical 4, high 3,
  medium 2, low 1; an unlabelled issue stages at 2). The two
  priority scales are one system with the mapping declared in
  the feeder section above; staging no longer sets the number
  by hand.
- 2026-12-16 (#2310): a staged entry is validated at staging
  (`laptop-queue.py stage` refuses a malformed payload before it
  reaches the registry) and again at dispatch (the feeder skips
  and names an entry that cannot run — a dd entry naming no real
  subcommand, blank command text, an empty dd argument list).
  The dd subcommand set is derived live from the CLI's parser on
  both sides, never copied; an unreadable set refuses, never
  passes silently.
- 2026-12-17 (#2334): a staged entry may declare its own prep
  check. The stage route runs the declared command at stage
  time, before any upload or registry contact, and a failure
  refuses the stage with the check's output named; the entry
  carries the declaration and the feeder carries it onto the
  job file. The interim hand-run practice (#2336) is the
  declared check's manual form and stands for entries that
  declare none.
- 2026-12-17 (#2353): the queue learns job classes. A job that
  declares `class: "cpu"` with `touches: []` — and derives no
  shared-state touch from its own shape — runs in a CPU lane
  alongside the serial GPU line, under the named caps in
  `queue\settings.json` (`cpu_lane_cores: 8`, `cpu_lane_cap: 2`
  when first stated). Everything undeclared or touching
  is GPU-class in effect and serializes exactly as before; the
  client stamps the outcome once (`class_effective` /
  `class_reason`) and every reader reads the stamp.
- 2026-12-17 (#2394): the feeder learns release conditions and
  routes — the queue feeds itself through a programme, and a
  failure stops a route, not the channel. An entry may carry one
  release condition (`--after-entry` / `--after-job`), held
  visibly until the predecessor's job succeeds and dead-held,
  named, when it cannot; and every entry declares its route
  (`--route`, required at stage), so a failed job flags its
  route broken on the queue's record and the promoter moves on
  to the next promotable job on a different route. The design
  statement, with the Author's amendment of the same day,
  stands on issue #431.
- 2026-12-18 (#2353 cure): the classifier's absent-list promotion
  is removed. A job declaring `class: "cpu"` with `touches`
  absent — and no declared or derived touch — is CPU-class in
  effect; its stamp's reason says no touches declared and none
  derived. The 2026-12-17 rule read absence as a failed
  declaration and promoted the job to the GPU lane (specimen:
  the GR #1091 seat's cpu-declared verification job, stamped
  gpu, holding the lane by classification). A declared or
  derived touch still rides GPU in effect, and an undeclared
  job's derivation is unchanged.
- 2026-12-18 (GR #1170): the default flips — no lane by default.
  The classifier's remaining promotions are removed: a job
  declaring no class is refused at submit/stage, naming the
  cure (the 2026-12-17 rule stamped it GPU by default; specimen:
  GR #1091's Postgres proof, a job that never touches the GPU,
  holding the serial lane by classification while DD #2340
  stood unstaged), and a `cpu` declaration lands in the CPU lane
  whatever touches stand declared or derived — touches are
  recorded and named in the stamp's reason, never decisive.
  GPU-class in effect now follows a `gpu` declaration only. The
  derivation matrix and live specimens stand on GR #1170's
  record.
- 2026-12-18 (#2353, blind-hook cure): the completion act sweeps
  a job's scraps — the step process removes its wrapper and
  `.tmp` pair with a retry and names any survivor in the job
  log, and each runner sweeps its lane's running folder between
  jobs, naming what it takes. The gpu-smoke-fallback signal's
  tenancy evidence is the queue's job records (a standing job
  file plus its streams' mtimes, stall window 1800 s), never
  the running folder's contents: the status-text parse that
  read a finished job's orphan `.tmp` pair as a productive
  tenant for six polls over an empty lane is retired.
- 2026-12-19 (#2589): the queue root has one host. The feeder
  resolves its root locally and refuses a Windows-shaped root on
  a non-Windows host before its first filesystem act, naming the
  root and the GPU host it belongs to; the client, the heavy
  queue and the smoke signal reach the root only over SSH and
  carry no guard. The specimen is the 2026-12-14 phantom staging
  record for #797; the per-member read and the refusal's pricing
  stand on #2589's face and in the section above.
- 2026-12-30 (#3173): the queue's default motion is forward.
  The Author's declaration of the same day: when work is not
  happening, the queue starts the next job — a lane idle over
  an unstarted queued job is a defect state, cured by the
  cycle starting the job or by the hold announcing itself to
  the job's owner (the ground named, the owner charged);
  silence is not a third state. Holds stand as sequencing
  (the cycle releases), safety (the cycle announces; the
  gating stands) or relics (the cycle dissolves, recorded);
  #2394/#2864's release-is-an-agent-act semantics stands
  superseded where it conflicts. The principle's design home
  is the generic resource queue system's record in GameRight
  (GR #1716 Question 1's settlement); this protocol carries
  the live generation's form of it.
- 2026-12-28 (#3018): the protocol gains the act for a preflight
  refusal on a legitimate path, and the preflight's distinction is
  amended to match. A job declares its read targets in its own
  text (`# lq-reads: <path>`, one per line); the preflight reads a
  declared path as a declaration — named, its standing reported,
  its absence never a refusal — and prices only undeclared named
  paths as staged inputs. A refusal on a legitimate path is named
  on the course's record and cured in the open by declaring;
  rewriting a path to hide it from the scanner (the #2993 first
  seat's string concatenations) is a defect on the seat, whatever
  the job's need.
