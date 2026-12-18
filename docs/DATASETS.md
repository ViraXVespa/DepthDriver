# Training datasets: a LoRA from your game's approved pictures

DepthDriver's style locks let a game *use* LoRAs. This is how a game gets
one of its own: `dd data export-dataset` builds a training-ready dataset
from the art DepthDriver generated for the game — and only the art a person
**approved**. A picture that was rejected in review never enters the
dataset, and neither does one still waiting for a verdict. The dataset is
also what training runs from: `dd data train-lora` (below) prepares a run
over it and submits the training itself as one job.

```
dd data export-dataset [--out FOLDER] [--name NAME]
                       [--resolution 512|768|1024] [--trigger WORD] [--no-trigger]
```

The same call is the MCP server's `export_dataset` tool (it needs `--write`).

## Where it lands

By default, `depthdriver/datasets/<name>` inside the game — never the
export folder, whose tree is the game's contract and holds nothing else.
The name defaults to the dataset's trigger word. Re-running replaces the
previous dataset's own files (the ones its manifest lists) and leaves
anything else in the folder alone.

## The layout

```
<dataset>/
  manifest.md          what went in, per subject — and what was left out, and why
  manifest.json        the same as a machine record (schema dd.dataset/1)
  <subject>-<picture>.png     the picture, rendered as a training square
  <subject>-<picture>.txt     its caption, beside it
  masks/<subject>-<picture>.png   the picture's alpha mask, for masked training
```

## How a picture is rendered

Each approved picture is centred on a dark matte square at its **native
resolution bucket** — 256, 384, 512, 768 or 1024, the smallest bucket its
own size fits, capped by `--resolution`. Pictures are never upscaled; a
picture bigger than its bucket is scaled down to fit inside it with
headroom. A picture that was approved keeps its committed (kept) copy as
the source, so the dataset holds the exact file the game holds.

## Captions

A caption is built from the subject's own record, in this order, joined
with commas:

1. the **trigger word** — by default `<game>_style` (the game's name as one
   word, then `_style`); `--trigger` names another, `--no-trigger` drops it;
2. the subject's **name**;
3. its **type** (the type's label, when that says more than the name);
4. the picture's **view** (`front view`, …) when the record knows it;
5. the subject's **tags**;
6. the subject's **description words** — a `description` field from its
   facets, else its `lore`, trimmed to a caption-sized line.

## What is left out, and why

The manifest names every picture that did not go in, per subject, with its
reason: *rejected in review*, *not approved yet*, *hidden in the studio*,
*approved, but the picture file is missing*, *an animation clip, not a
single picture*, *a 3D model / a sound, not a picture*, or *the picture
could not be read*. Subjects with no pictures at all are listed too, so
the manifest accounts for the whole game.

## Training: `dd data train-lora`

```
dd data train-lora SUBJECT --arch sdxl|flux1|flux2-klein [paths and overrides]
dd data train-lora --dataset FOLDER --arch … [--no-submit]
```

The same call is the MCP server's `train_lora` tool (it needs `--write`).

A run starts from a **subject** (`npc/ikael`, as type/id) — its ref-pool
dataset is refreshed through `export-dataset`'s kohya path, so the run
trains the set as it stands — or from a **dataset folder** standing as it
is, whose manifest must carry the kohya config `export-dataset --kohya`
wrote. The architecture names the route, and the route is the Kohya
family's own tooling, in its own argument forms — nothing is wrapped in a
parallel vocabulary:

| arch | trainer | entry point |
|---|---|---|
| `sdxl` | kohya sd-scripts | `sdxl_train_network.py` |
| `flux1` | kohya sd-scripts | `flux_train_network.py` |
| `flux2-klein` | kohya musubi-tuner | `flux_2_train_network.py`, after its two pre-caching steps |

The trainer checkout and the base model (with its companions — FLUX.1's
CLIP-L, T5-XXL and ae; FLUX.2's DiT, ae and text encoder) are machine
paths: named on the command line for the run, or standing in the host
file's `[train]` section. A trainer checkout can be pinned to a commit
(`--trainer-commit`, or the host file's pin); the job verifies the pin
before training and refuses a checkout that has moved.

Everything a run does is written down before anything trains, in a **run
folder** beside the dataset:

```
<dataset>.runs/<stamp>/
  dataset_config.toml   the run's own copy of the dataset config
  args.json             the trainer's full argument set, step by step
  train.ps1             the generated job script
  run.json              the run record (schema dd.train-run/1)
```

The run record names the trainer and its commit, the entry point, the
architecture, the base model, the training parameters (network dim and
alpha, learning rate, epochs, seed — defaults ship in
`depthdriver/data/train.toml`, per architecture, and every one is
overridable per run), the trigger, and the dataset manifest the run
trained from. Submission is one laptop-queue job; the job lands
`<subject>-lora.safetensors` and the trainer's full output as `train.log`
in the run folder. `--no-submit` prepares the whole folder and submits
nothing. A refusal — a missing model path, a dataset with no kohya
record, a moved checkout — is stated in plain words before anything is
written or queued.

The preparation approach (approved-only collection, matte squares at
native buckets, caption files beside the images) is adapted from
[GameAssetStudio](https://github.com/JaySpiffy/GameAssetStudio)'s
`lora_trainer.py` — MIT, Copyright (c) 2026 JaySpiffy.
