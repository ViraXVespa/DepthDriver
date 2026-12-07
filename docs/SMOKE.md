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
synthetic and made fresh each sweep.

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
