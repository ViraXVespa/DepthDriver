# How DepthDriver Works — Generation Backends: The Two Routes

Generation is where new media gets made, and DepthDriver's pipeline takes that work by two routes. The routes are not interchangeable claims: the first is proved, in daily production; the second is built in, and its results are the arriving proof, not the premise. Both routes write what they make into the subject store.

## The two routes

- **The agent's own tools** — your agent drives the pipeline with the tools it already has. This route is proved, in daily production.
- **DepthDriver's local AI** — generation on your own GPU, through saved ComfyUI workflows. Built in; its results are the arriving proof, not the premise.

## Features

- **Saved workflows, catalogued** — the local route runs from a workflow catalog (`workflows/catalog.yaml`) across named families: still, edit, inpaint, frames, video, tile, mesh, segment, refine, denoise, review, audio, api, wang.
- **A custom node where one was needed** — the seamless-tile work carries its own ComfyUI node (`comfy_nodes/dd_seamless_tile`).
- **A one-step macOS setup** — the `macos-6gb` profile installs ComfyUI, the Metal fixes in `comfy_nodes/dd_mps` and a small model set ([macos-setup.md](../macos-setup.md)).
- **An OpenPose map** — the saved `sdpose` workflow draws the skeleton an OpenPose ControlNet reads, and the same workflow reads a generated frame back to check the pose ([pose-map.md](../pose-map.md)).
- **Recipes over the imaging ops** — the routes compose the [imaging toolkit's](imaging.md) named ops into the recipes they run.

## How it interacts with the other systems

Both routes write their results into the [subject store](subject-store.md), where the work joins the subject's record for review in the [Studio](studio.md). The local route is what the GPU queue feeds (`protocol/laptop-queue.md`). [Golden & benchmarks](golden.md) measures the backends' model and workflow setups, and [smoke](smoke.md) exercises the generation surfaces among the surfaces it checks.

**Deeper:** [design/generation-backends.md](../../design/generation-backends.md)
