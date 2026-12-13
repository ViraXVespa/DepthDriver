# Size configurations (`dd sizes`) — the Q34 evidence suite

Q34 (docs/design/design-questions.md) asked: **when a game
has no style pack, what default sizes should DepthDriver use?** It is
settled — keep 128/256; the decision and its evidence close this doc.
Every
picture has two sizes that matter — the **draw size** (the size the game
draws the finished picture at) and the **make size** (the size it is
generated at, before the finish steps bring it down). The recorded
candidates are exactly two draw/make pairs:

- **128/256** — what DepthDriver does today.
- **512/1024** — the recorded recommendation, held back until testing
  settled it. (A style pack still sets its own sizes either way; the
  pixel-art pack's are 128/256.)

This suite is the machine counterpart of the manual Q34 test pack: it runs
a small set of fixed asks at each candidate pair, with fixed seeds, scores
what comes back, and keeps **every** result picture — the made picture and
the finished draw-size picture — so the pairs can be compared side by
side, and re-run as the models change. It is a local tool, not a CI job,
like `dd smoke` and `dd bench`: run it when the card is otherwise idle.

```bash
dd sizes                     # run every ask at every configured pair
dd sizes 512/1024            # one pair only
dd sizes --asks figure,tile  # a subset of the asks
dd sizes --seeds 7,8,9       # a different fixed seed set (recorded in the batch)
dd sizes --report            # print the latest batch as Q34's decision table; run nothing
dd sizes --list              # the pairs, the asks, and the setups they use; run nothing
```

## The suite

The varied axis is the size pair, and only the size pair. Everything else
is fixed, the way the smoke and benchmark suites fix their asks:

- **The asks** — the manual pack's three pictures, in the smoke tradition
  of concrete, checkable words:
  - **figure** — a character-style still: a single standing figure in a
    long red cloak, full body, on a plain white background. (The still
    tradition's canonical ask is the potion bottle; a figure serves the
    size question better — a figure's fine detail is what a small draw
    size spends first — so the bottle ask moves to the item slot, where
    it belongs.)
  - **item** — the canonical still ask itself, verbatim: the red glass
    potion bottle. An item is the picture a game draws smallest.
  - **tile** — the smoke tile case's ask, verbatim: a seamless grass
    texture, edge to edge. The tile matters because Q34's own worry is
    whether a bigger tile still joins up seamlessly.
- **The setups** — the profile's own picks, resolved the way production
  resolves them: the still pick (FLUX.2 Klein base 4B on the shipped
  profiles) for figure and item, and the tile workflow for the tile. A
  batch records the setups it used.
- **No references.** The still runs are text-only. The still pick can take
  reference pictures, but a reference is a fixed-size input — feeding one
  would put a second size into a test that is only about the pair, so the
  suite leaves the reference slots empty and the fill drops them, as it
  does for any reference-less generation.
- **The seeds** — the benchmark set, **101, 202, 303**: three repetitions,
  enough to see variance. A batch records its seed set and its suite
  fingerprint (the asks, the workflow files, the pairs), and batches with
  different fingerprints are never mixed.

The pairs live in `depthdriver/catalog/sizes.yaml` — **adding a candidate
pair is one line there.** Nothing else in the suite names a size.

One honest wrinkle the data will show: the 128/256 pair generates at
256 px, well under the still model's native pool (1024). DepthDriver
already warns rather than blocks in that case, and Q34 is precisely the
question of what that costs — the suite measures it instead of assuming
it, and the report says so.

## What a run does

For each pair, ask and seed, the suite runs the ask's case through the
smoke runner (the same machinery, the same VRAM poll, the same idle wait)
at the pair's **make size**, then finishes the picture the way a game
receives it: a box downscale to the **draw size** — the exact area
average, what a pixel at game size actually shows (the animation QA
readability checker's choice, for the same reason). Both pictures are
kept.

## Scores

Per pair, per ask, from the ask's runs:

- **Accuracy** — the share of runs whose judge verdict was *pass* (the
  picture judge for figure and item; the tile judge for the tile, whose
  verdict already includes a visible-seam failure at make size).
- **Speed** — the median wall-clock seconds per run.
- **VRAM peak** — the highest peak card memory over the runs.
- **Draw-size quality** — a deterministic reading of the finished
  draw-size picture, reusing the imaging toolkit's own measures:
  - *contrast kept* — the finished picture's interior contrast as a
    share of the made picture's, by the animation QA readability
    checker's own contrast measure (its luma spread). Generated stills
    are opaque, so the reading is taken over the whole picture rather
    than a figure mask.
  - *contrast at draw size* and *detail at draw size* — the finished
    picture's own luma spread, and its typical step between neighbouring
    pixels (the quantity the seam score normalises by): how much
    internal detail is actually there at the size the game draws.
  - *colour kept* — the finished picture's mean saturation as a share
    of the made picture's (the picture judge's own saturation measure).
- **Seam score** (tile only) — the seam checker's score of the
  **finished draw-size tile**, the thing the game actually repeats:
  about 1 means the join is invisible; over 2.5 it shows. The headline
  is the worst run's score.

Every score carries its `notProven` lines, in the smoke tradition: the
draw-size measures are contrast and edge readings, not beauty; the
judges check what their checks check; and no score here says what a
game's own style pack should choose — Q34 is only about the defaults a
game *without* a pack gets.

## The store and the kept pictures

Results live in `sizes.json` beside this machine's host file (never in a
repo), with the shape declared in `schemas/sizes.schema.json`
(`dd.sizes/1`), written atomically and checked on write and read — the
benchmark store's pattern, including the `DD_SIZES_FILE` override. The
store holds every batch; the latest batch is what reports read.

Each run's two pictures are copied into
`size-artifacts/<batch>/<pair>/<ask>/seed-<seed>-make.<ext>` and
`seed-<seed>-draw.png` beside the store. A batch directory is the unit of
retention. Each run record also carries its request verbatim, captured
at send time like the smoke ledger's.

## What the results feed

`dd sizes --report` prints the latest batch as **Q34's decision table**,
in the manual pack's decision order:

1. **Failures first** — any run that failed, at either pair, with its
   problems in plain words.
2. **Draw-size quality** — per ask, per pair: what the finish kept, and
   what is actually there at draw size.
3. **Cost** — per pair: the median seconds and the peak VRAM.

It closes with what the recorded runs support so far, in plain words,
from the numbers in the batch and nothing else. **The report never
changes a default, and neither does anything else in this suite.**

**The decision has landed** (2026-12-08, Q34, by Muse under Vira's <!-- release-check: allow (decision-record attribution: the log must say who decided) -->
delegation): the defaults stay **128/256**. The first live batch
(`sizes-20261208-011830`, reference PC, both pairs × figure/item/tile ×
seeds 101/202/303) ran 18 runs with no failures at either pair; the
tile seam was effectively tied (worst 1.38 at 128/256 vs 1.33 at
512/1024); at draw size 128/256 kept more contrast and detail on every
ask (figure 96.0/2.9 vs 82.6/0.7; item 89.4/3.9 vs 82.1/0.7; tile
10.6/11.0 vs 5.2/4.7); and 512/1024 cost about 4× the time
(slowest-ask median 40.6 s vs 10.2 s). One caveat, recorded with the
decision: the result is model-dependent — the starter model's softness
at 1024 drives the detail gap — so the suite makes re-testing under a
different default model cheap, and the game's content-checklist phase
is the real-world check that could reopen the question. When it
reopens, adding a pair to `sizes.yaml` and re-running is the whole
job.
