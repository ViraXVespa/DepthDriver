# Which check runs where

Status: current
Read when: adding a check, wondering whether a check exists, planning verification that involves the reference PC

## The rule

Every generative-adjacent check has a named home, and the home is the cheapest
place that can honestly run it. GPU-free checks run in CI, on the PR that
touches them — a check that only runs live, by hand, is a check that silently
stops running. Checks that genuinely need the card or a real model stay on the
reference PC, and there they are *managed* — a watcher, a scheduled runner, a
queue job with a recorded result — never an agent's ritual re-invented per
task. When a check moves, this note's table moves with it.

## In CI (GitHub, no GPU)

| Check | Where it runs |
|---|---|
| Workflow files are UI format, carry no machine paths, prompt nodes saved empty | `tools/release_check.py`, in every PR's `check_pr` run |
| Every catalog workflow's API variant is current; every declared `DD:` input reaches a node | `workflow_variant_problems` in `dd check`, run by `check_pr` on the fake game and a fresh `dd init` |
| Catalog ↔ files: every setup's workflow loads and fills, declared inputs and weights match the saved files | `tests/unit/test_comfy.py` catalog tests |
| A fill sends what the recipe intended (the prompt proof, generalised to every filled value) | `fill_problems` at the one fill funnel, `depthdriver/drivers/run.py::plan()` — planted-defect tests in `test_drivers_run.py` (issue #352) |
| Every wired action runs end to end in practice mode | `tests/unit/test_practice_actions.py` — a gauntlet type offers every action; a job ending done/failed was exercised, an error or a refusal fails the test (issue #368) |
| Golden live-run shapes: practice still tells the live story | `tests/unit/test_golden.py` — the committed archive is valid and current, and the practice replay matches it (issue #354) |
| Sizes suite configuration: the pairs are well-formed, the asks are the fixed set | `tests/unit/test_sizes.py` (the runs themselves are live — see below) |
| The studio's whole user loop in practice mode, phone size | The two e2e jobs, when a PR touches the studio or the e2e run |

## On the reference PC (managed, not rituals)

| Check | Managed form |
|---|---|
| Smoke currency: stale cases re-run, results recorded in the ledger | The smoke watcher (`dd smoke --watch`, task `Muse\SmokeWatch`, kept alive by `Muse\SmokeWatchdog`) <!-- release-check: allow (laptop scheduled-task names: operational facts the note must name to be followable) --> — background filler that yields to other work. Case re-runs after machinery changes need no hand at all: staleness is fingerprint-driven, the watcher picks them up |
| The sizes suite: the fixed asks at each candidate pair, scored | The live-checks runner (task `Muse\LiveChecks`, weekly) <!-- release-check: allow (laptop scheduled-task names: operational facts the note must name to be followable) --> submits a `dd sizes` job through the laptop queue; the batch and its decision table land in the sizes store. Enrolled by issue #368 |
| Golden recapture after workflow or catalog changes | Event-driven, deliberately not scheduled: CI names the staleness (the golden fingerprint no longer matches), a person or agent runs `dd golden --capture` through the queue, the refreshed archive is committed. The shape check then holds practice to the new story |
| Golden staleness reminder: is a recapture owed? | The live-checks runner (task `Muse\LiveChecks`, weekly) <!-- release-check: allow (laptop scheduled-task names: operational facts the note must name to be followable) --> also submits a golden freshness job through the queue: on current main it compares the committed archive's fingerprint with the suite's and logs the verdict in `live-checks.log` either way — current, or stale with the capture's date. A reminder only: it never recaptures, so the recapture above stays a deliberate, reviewed act (issue #409) |
| First live proof of a new workflow or model (VRAM, wiring, output sanity) | Event-driven by design — it belongs to the change that introduces the workflow, as that PR's laptop-queue proof. The smoke case and golden capture it leaves behind are what make it managed afterwards |

## What deliberately has no check

Nothing generative is faked into passing: CI never pretends a practice result
is a live one (practice artifacts say SIMULATED, golden shapes compare form,
never pixels), and a live check that cannot run — card busy, ComfyUI down —
records that it did not run rather than passing quietly.
