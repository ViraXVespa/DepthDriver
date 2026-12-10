# The benchmark system

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

## 4.1 Goal

Reliably test and score model setups (workflow plus settings plus profile) on the same work, keep every result
picture for side-by-side comparison, and run batches from the studio. Results feed hardware profile
recommendations and Working / Broken marks.

## 4.2 Suite format (`dd.bench/1`)

```yaml
# benchmarks/suites/characters-basic.yaml   (generic suites in DepthDriver; game suites in the game repo)
schema: dd.bench/1
id: characters-basic
label: Characters, front and side
kind: still                      # which workflow kind it tests (or edit, mesh, ...)
subject_type: character          # resolves fields, recipes and checks like a real subject
seeds: [11, 22, 33, 44]          # fixed; every setup runs every seed
cases:
- id: mannequin
  fields: {summary: "A clean mannequin in a T-pose, arms out, feet apart."}
  references: [refs/mannequin-front.png]          # optional input or comparison pictures
  expect:                                         # checklist traits, scored per result
  - {trait: "arms straight out", weight: 2}
  - {trait: "feet apart, feet not blocks"}
  - {trait: "no text, no border"}
  views: [front, side]
- id: hooded-scout
  fields: {summary: "A small scout in a green hood with a short bow."}
  expect: [{trait: "green hood"}, {trait: "holds a bow"}]
setups: [qwen-int8, klein-base-4b, zimage-turbo]  # workflow ids; or "all of kind"
settings: {width: 1024, height: 1024}             # shared; per-setup overrides allowed
```

## 4.3 Metrics

| Metric | How | Note |
|---|---|---|
| Time to result | wall clock per run, plus model load time separately | first run after a family switch is reported apart |
| VRAM peak | `nvidia-smi` sampled during the run | fills `vram_mib` evidence for profiles |
| Accuracy (machine) | Qwen3-VL checklist: each `expect` trait yes/no with a short reason; score = weighted share | the M4 review workflow; same prompt template every time (versioned, so misses can be compared across versions) |
| Accuracy (human) | phone rating per result: each trait yes/no, plus 1-5 overall; plus "the checker missed this" (4.5a) | blind: setup names hidden until rated |
| Iterations to approval | in normal studio use: runs per approved picture, per setup | real-world signal, not a suite run |
| Style-lock adherence | checklist traits from the style lock (palette, outline, background) plus palette distance after the last chain step that changes colours (signal-chain.md §7.2) | |
| Image-tool signals | configurable edge-detection and similar filters (`dd img`) turned into numbers or overlays that the VL review can be shown next to the picture | feeds the checklist, never replaces a person |
| Consistency across views | Qwen3-VL "same character?" on front/side/back pairs, plus silhouette-height ratios (OpenCV) | for multi-view suites |
| Failure rate | runs that error, out of memory, or are blank | |

## 4.4 Run records and results store

- A run record per (suite, case, seed, setup): settings, profile id, card name, DepthDriver version, workflow
  file hash, times, VRAM peak, scores, the result file name. Schema `dd.bench.run/1`, one JSON lines file per
  batch.
- **Pictures stay local** by default (`<wip>/bench/<batch>/`), because they are large and may be unreleased art.
  **Summaries are committed** (`depthdriver/bench/<suite>.json`: per setup per profile, median and spread), so
  a repo shows results without the images. Generic DepthDriver suites can commit a small, downscaled contact
  sheet under `docs/media/` within the release check's caps.

## 4.5 Studio UI (phone-friendly)

- **Benchmarks** under Coverage: list of suites with last results ("Klein 4B: 8 of 10 traits, 14 s, 7.9 GB").
- **Set up a batch:** pick a suite, tick setups (each with its fit chip for this PC), seeds count; shows an
  estimate of total time from past runs; queues as one long job that respects one GPU job at a time and one
  family at a time (runs grouped by family to avoid reload churn).
- **Compare:** a swipeable grid, one row per case, one column per setup (two columns on a phone, pick which),
  tap to enlarge, the same seed lined up. Blind rating mode hides setup names.
- **Results to marks:** after a batch, the studio offers "Mark Working" for setups above a threshold and
  "Mark Broken" with the failing traits as the note (never automatic: a person confirms).

## 4.5a Checker-miss feedback (decided 2026-12-05, question 20)

The Qwen3-VL checklist will sometimes pass a picture that a person fails, or fail it for the wrong reason, or not
list the trait that actually matters. Vira wants a way to flag that, so the checklist improves.

- **"The checker missed this."** On any result a person rates or rejects (in a benchmark compare, and also in a
  normal "Did that work?" or review step) there is one extra button. It records the picture, which checklist
  trait the checker got wrong or "a problem the checklist does not list" with a few words in the person's own
  language, what the checker said, and what the person says. Plain words only; no ids on screen.
- **Where it goes.** A checker miss is filed through the shipped feedback reporting, as kind
  `checker-miss` on a `dd.feedback/1` record: the picture, which checklist trait the checker got wrong
  (or `"not listed"` when the problem is one the checklist does not list), what the checker said about
  that trait, and the person's own words. It never changes a mark by itself (question 23 still
  holds) — filing one touches no mark.
- **How it feeds improvement.** The feedback list counts misses per trait ("arms straight out: missed 5
  of 12"), and the unlisted problems people keep writing in. A person then rewords a trait, splits it,
  or adds a new one to the suite's `expect` list or the generic checklist; checklist and prompt
  template versions are recorded in run records so a before/after rate can be compared. Whether an agent may
  propose the wording changes is left for later. When benchmark batches exist, the same counts belong on
  the batch too (`dd bench misses`); until then the feedback list is where they live.
- Roadmap item: `checker-miss-flags`.

## 4.6 Feeding hardware profiles

A batch on a card records peaks and times per setup; `dd bench export --profile` writes a suggested
`profiles/<size>.toml` diff (picks plus `why` lines citing the batch), which a contributor opens as a PR or the
"Benchmark result or setup recommendation" issue template. 16 GB batches update the baseline; others update
community recommendations.

Far future (roadmap item `telemetry`, after benchmarks; not designed here): optional, off-by-default, opt-in
anonymous telemetry (hardware hash, model usage and VRAM, generation speed, tune iteration counts, pass/fail)
would feed these same community recommendations and benchmark summaries, privacy first.

## 4.7 Fairness rules

- Same prompts (recipe plus style lock plus case fields), same seeds, same resolution and steps unless the
  suite says a setup's own defaults are under test.
- One model family on the GPU at a time; on 16 GB, never two GPU jobs; text encoders on the CPU as the profile
  says. Load time measured and reported apart from generation time.
- Warm-up run discarded per family; the order of setups rotates per seed to spread thermal drift.
- The scorer (Qwen3-VL) runs after the batch, as its own family, never interleaved.
- Results carry the workflow file hash; a changed workflow is a new setup row, not a silent update.
