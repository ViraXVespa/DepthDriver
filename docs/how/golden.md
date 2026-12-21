# How DepthDriver Works — Golden & Benchmarks

Golden sets and benchmarks are how DepthDriver measures its generation setups instead of arguing about them. A model or workflow setup is scored, and its output is compared against a golden set — so a change to a setup shows up as a change in a score and a comparison, in the open, rather than as someone's impression that the pictures got better or worse.

## Features

- **Scored setups** — model and workflow setups carry scores (`depthdriver/golden/`).
- **Golden-set comparisons** — a setup's output is compared against the golden set, so drift and improvement are both visible as comparisons.
- **A benchmark surface in the Studio** — benchmark results stand in the Studio's tree (`depthdriver/studio/benchmarks.py`), where they are reviewed.

## How it interacts with the other systems

What this system measures is the [generation backends](generation.md) — the models and workflows of both routes, as setups that can be scored and compared. Its results surface in the [Studio](studio.md), alongside the work itself, so the human approving work can also see how the setup that produced it measures.

**Deeper:** [docs/GOLDEN.md](../../docs/GOLDEN.md) · [docs/BENCHMARKS.md](../../docs/BENCHMARKS.md)
