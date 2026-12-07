# Live smoke runs (`dd smoke`)

A smoke run checks, one component at a time, that everything is rigged up
properly for generation: it runs real workflows and real studio actions through
DepthDriver's own machinery against a real ComfyUI, and judges what comes back
with the checkers DepthDriver already has. Nobody has to eyeball the outputs
for the run to mean something.

It exists because of a bug nothing caught: the seamless-tile decode cropped
the wrong axes, tiles came out grayscale with their height unpadded, and every
existing check still passed — nothing measured the pictures. A smoke case
measures them.

## Running it

```
dd smoke                # run every case that is missing or stale
dd smoke --all          # run every case, fresh passes included
dd smoke klein-base-4b tile   # named cases only (a workflow id, or an action name)
dd smoke --coverage     # print the coverage report; run nothing
```

`dd smoke` is a local tool, not a CI job: run it when the studio and the card
are otherwise idle. It goes one case at a time, waits politely while the
ComfyUI queue is busy (it never interrupts a studio session), and writes each
result to the ledger as it finishes — stop it halfway and the finished cases
still count. A case that passed is not re-run while it is fresh; `--force`
re-runs anyway.

Before running, the sweep orders its cases by model footprint: cases that
share a base model run together (and, inside a group, cases that share their
auxiliary models — VAE, encoders, ControlNet patches), so the card is not
unloading and reloading weights case by case. The order depends only on each
case's own footprint, so filtering to the missing or stale cases keeps their
relative order — an interrupted sweep resumes where the ordering left off,
never re-scrambled. The run summary reports how many base-model swaps the
ordering actually caused, against what the selection order would have cost.

Runs happen in a scratch game DepthDriver builds for itself from the starter
template, so a smoke run never touches a real game's subjects. The pictures it
feeds in (a colour test card, a mask, a guide silhouette, a small mesh) are
synthetic and made fresh each sweep. What a run makes does not stay in the
scratch game — see "Kept outputs" below.

## Cases

Cases come from the catalogs, so coverage is automatic:

- **Every saved workflow gets a case.** It runs the workflow through the run
  driver at the smallest sane size that does not change what is being tested
  (a model with a recorded native pool runs at that pool; anything else that
  takes a size runs at 512). A workflow with no saved file has no case — the
  coverage report lists it as missing, like the Build list does.
- **Actions get cases where a workflow case does not cover the action's own
  wiring** — registration, seam measurement, the tileset a Wang run writes,
  the keep rules. Those are declared by hand in
  `depthdriver/catalog/smoke.yaml`, one data file, next to the other catalogs.
  The same file holds per-workflow overrides (a size, a skip with its reason).

## Verdicts

Each case ends in one of three verdicts:

- **pass** — the run finished and the output passed its checks.
- **fail** — the run failed, or the output failed a check, with the reason in
  plain words.
- **unjudged** — the run finished and saved output, but no automatic check
  judges that kind of output yet (sound, today). An unjudged case says so;
  it never counts as covered.

Picture checks reuse what exists: the output decodes, its dimensions are what
was asked for, it is not blank, and its mean saturation clears a floor when
colour is expected — the grayscale bug is the founding example. Tiles add the
seam score, guide redraws add the guide checker, meshes are parsed and
measured with the one-body judge's numbers recorded. Every verdict carries
its `notProven` list: a passing smoke proves the rigging works, never that a
picture looks right.

## The ledger and coverage

Results live in `smoke.json` beside this machine's host file (never in a
repo): per case, the time, the machine, the verdict, the key measurements,
the wall time, the peak VRAM when the poll completed, and a fingerprint of
what was tested — the workflow file, its catalog row and the case definition.

A case is **stale** when its fingerprint no longer matches what is on disk:
the workflow changed, the catalog row changed, or the case definition
changed since its last pass. `dd smoke --coverage` (and the MCP
`smoke_coverage` tool) report, per workflow, per action and per model:
covered, failed, unjudged, stale, never run, or no case — so implementing a
new model and seeing exactly what is untested is the same screen.

## Kept outputs

A verdict is only as checkable as the output it was based on, and the scratch
game is rebuilt by the next sweep — so each run's judged outputs are copied
out of the scratch game into a kept store beside the ledger:

```
smoke-artifacts/<case>/latest/    the most recent run's outputs
smoke-artifacts/<case>/failing/   the most recent failing run's outputs
```

The retention rule is deliberately small — a case keeps at most two runs:

- `latest` is replaced by every run that produced output.
- `failing` is replaced by a failing run, and removed when a pass
  supersedes it. An unjudged run neither supersedes nor is kept as one:
  the failing outputs stay until a pass says the rigging works again.
- A run that produced nothing (it crashed before making anything) replaces
  nothing.

A review case's output is the model's answer, kept as a text file. Ledger
entries reference the kept files by paths relative to the ledger's home, so
older readers are unaffected — the references are additive fields.

## The studio page

The studio's **Smoke** page (in the console row next to Build, Coverage and
Verify) shows the same ledger as a page: coverage at a glance, then every
workflow and action case with its state, its last run (when, by whom, on
which machine, how long, the peak card memory), its measurements and
problems in plain words, what the run does not prove — and the kept outputs
themselves. Pictures are shown in the page, meshes open in the 3D viewer,
sound and video play in place, a review answer can be read, and anything
else downloads. A kept file that has been removed by hand shows as a note,
not a broken picture.

The page is a viewer: runs still start from `dd smoke` (or the background
watcher), because a run needs the card to itself in a way a page visit
should not have to arrange. Practice mode never reads the machine's real
ledger — its Smoke page lists the cases with nothing run.

The same ledger also annotates the Build page's model picker: each setup
carries a smoke badge (passed, with when; failed; stale; never run; ran,
unjudged; interrupted; skipped — and "No smoke case" for a setup whose
workflow is not saved yet). The badge is read from the ledger every time
the picker loads; nothing about testing is stored on the setup or in the
catalog, so the ledger stays the one record and the picker is never out
of date with it.
