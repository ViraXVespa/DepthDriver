# Benchmarks for model setups (`dd bench`)

A smoke run proves the rigging works: each setup runs once, with one seed,
and the verdict says pass or fail. A benchmark answers the next question —
**how well does this setup perform, next to the others?** — so a person can
choose a model for a job, a card, or a style, from numbers instead of vibes.

A benchmark runs a fixed suite against a set of model setups, repeats every
task with fixed seeds, scores each setup on the same measures, and keeps
**every** result picture, so two setups' attempts at the same task can be
looked at side by side. It is a local tool, not a CI job, like `dd smoke`:
run it when the card is otherwise idle.

```bash
dd bench                     # run the suite for every benchmarkable setup
dd bench klein-base-4b sdxl  # named setups only
dd bench --tasks make,tune   # a subset of the tasks
dd bench --seeds 7,8,9       # a different fixed seed set (recorded in the batch)
dd bench --report            # print the latest batch's scores; run nothing
dd bench --list              # the setups and the tasks each one gets; run nothing
```

## The suite

The tasks are not a second set of test definitions. Each task **is** a smoke
workflow case — the same fixed prompt, fixtures, size and judge the smoke
run uses — so the two systems can never drift apart, and a setup's benchmark
ask is exactly the ask its smoke verdict was based on. What a benchmark adds
is repetition, scoring, and retention.

- **`make`** — every picture-producing setup: its smoke case, once per seed.
  (Setups whose case makes a mesh, a sound, a video or a text answer are not
  benchmarked: their outputs are not single comparable pictures, and
  repetition would measure nothing the smoke verdict does not already say.
  Smoke-skipped setups are excluded with their reason.)
- **`style`** — still setups only: the same case again, once per seed, in a
  bench scratch game carrying the **benchmark style lock** (fixed words and
  a fixed palette, in `depthdriver/bench/suite.py`). Every setup faces the
  same lock, so adherence compares fairly.
- **`tune`** — edit setups only: the production auto-tune loop
  (`drivers/tune.py`), starting from a fixed picture (two drawn figures,
  made fresh each batch) against a fixed checklist (the `bench-tune` role:
  exactly one subject), with the setup as the editor, the usual review
  model as the reviewer, a four-turn limit and a fixed base seed. The score
  is how many turns approval took.

The seed set is fixed at **101, 202, 303** — three repetitions: enough to
see variance, cheap enough to run the whole catalog. A batch records the
seed set it used; scores from different seed sets are never mixed, because
a batch is one seed set and one suite fingerprint (the workflow files, the
catalog rows, the case definitions and the bench suite definition — the
same fingerprinting habit as the smoke ledger).

Runs happen in a scratch game built from the starter template, like
smoke's, so a benchmark never touches a real game's subjects. The style
task's scratch game is a second build of the same template with the
benchmark lock written into its `[style]` section.

## Scores

Per setup, per task, from the task's runs:

- **Accuracy** — the share of runs whose judge verdict was *pass*.
- **Speed** — the median wall-clock seconds per run.
- **VRAM peak** — the highest peak card memory over the runs, polled the
  same way the smoke runner polls it.
- **Consistency** (`make` and `style`) — the repeated outputs measured
  against each other with the animation QA drift checker
  (`imaging/animqa.check_drift`): the worst run's off-palette share and the
  accent retention ride as the numbers. Lower off-palette share = the
  setup draws the same subject the same way more reliably.
- **Style adherence** (`style`) — per output, the share of its pixels
  within the drift checker's OKLab distance (0.12) of a lock-palette
  colour, averaged over the runs. Proximity to the palette, measured the
  same way for every setup.
- **Iterations to approval** (`tune`) — the turns the tune loop used when
  it passed; when it stopped another way, the stop word (*limit*, *hold*,
  *error*) is the score, in plain words.

Every score carries its `notProven` lines, in the smoke tradition: a pass
is the judges' checks, not beauty; adherence is palette proximity, not
taste; consistency is measured across repeated generations of one ask —
consistency across camera views rides the mesh path, which this suite
does not benchmark; and a tune count pairs the editor with the review
model — the reviewer is the same for every setup, so comparisons hold,
but the number is the pair's, not the editor's alone.

## Known gaps

- **Mesh setups are not benchmarked.** The suite covers picture-producing
  and editing setups; mesh cases are excluded with the reason named in the
  run. Consistency is therefore measured across repeated generations of
  one ask — consistency across camera views rides the mesh path and is
  not scored here. Deferred by decision (Vira, 2026-12-07): meshes don't
  need benchmarks for now; this section is where the gap lives until
  that changes.

## The store and the kept pictures

Results live in `benchmarks.json` beside this machine's host file (never
in a repo), with the shape declared in `schemas/benchmarks.schema.json`
(`dd.benchmarks/1`), written atomically and checked on write and read —
the smoke ledger's pattern, including the `DD_BENCH_FILE` override. The
store holds every batch; the latest batch is what reports read.

Each run's judged outputs are copied out of the scratch game into
`benchmark-artifacts/<batch>/<setup>/<task>/seed-<seed>.<ext>` beside the
store. **Every** result picture is kept — unlike the smoke store's two
slots — because side-by-side comparison is the point of a benchmark. A
batch directory is the unit of retention: deleting one deletes that
batch's pictures, and its store entry says plainly that they are gone
(readers show a note, not a broken picture). Each run record also carries
its request verbatim, captured at send time like the smoke ledger's —
prompt, negative, seed, size, workflow, settings — never reconstructed.

## What the results feed

`dd bench --report` prints the score table and, per setup:

- **A hardware-profile fit**: the smallest shipped profile (8 / 12 / 16 /
  24 GB; vendor profiles such as `macos-6gb` are left out) whose card holds the setup's measured peak, next to the peak the
  catalog records. This is the landing step for benchmark measurements,
  the way `dd smoke --vram` is for smoke's: the report never writes the
  catalog or a profile — promoting a number stays a deliberate edit.
- **Mark candidates**: a setup whose `make` runs all failed is named a
  *Broken candidate*; a setup whose `make` runs all passed, a *Working
  candidate*. Marks live in a game's own store and benchmarks run in a
  scratch game, so the bench names candidates and a person applies them
  (the Build page's picker is where marks are set) — the bench never
  writes a game's marks.

## Sharing a batch (opt-in telemetry)

If telemetry is on in your host file (`[telemetry] enabled = true`, off
by default — [TELEMETRY.md](TELEMETRY.md)), a finished batch also spools
one `bench_result` report per setup per task: the setup, the task, the
seed set, the suite fingerprint and the scores, grouped by your
hardware-class hash. The reports wait in the same readable spool as
every other report (`dd telemetry preview` shows them verbatim before
anything sends), so running `dd bench` with telemetry on is the whole
contribution — no issue or PR needed to share the numbers. The kept
pictures and the batch's requests never leave the machine; only the
scores do.

## The studio page

The studio's **Benchmarks** page (in the console row next to Smoke) shows
the latest batch: the score table, the profile fits and mark candidates,
and each task's kept pictures as a strip per setup for side-by-side
looking. A run form — setup checkboxes, task checkboxes — starts a batch
on a background thread and the page follows its progress; a batch in
flight refuses a second start in plain words. Practice mode shows a
canned practice batch, clearly labelled, and refuses real runs: a
benchmark needs a real ComfyUI, the same as a smoke run does.

## The MCP surface

One read tool, `bench_report`: the latest batch's scores, fits and
candidates, the same rows the CLI report prints. Running a batch stays a
CLI / studio act.
