# Model lessons

Status: current
Read when: judging or comparing models, picking sizes, a setup that looks broken

## Ask every model at its home size

A starter-model comparison once asked every model for a 512×512 picture. The SDXL result came out
mangled, and for a while the shipped SDXL setup was suspected broken. It was not: SDXL's home size
is 1024×1024, its shipped default asks for exactly that, and at its home size its output matched
its baseline. The harness was wrong, not the setup.

The rule: a comparison is only a comparison when each model is asked the way it is meant to be
used — its native size, its shipped defaults. A model judged at a size far from its home pool is
being judged on the harness. (DepthDriver warns, rather than blocks, when a requested size is far
below a model's native pool, for the same reason.)

## A split build may ship without its text encoders

Stable Diffusion 3.5 Medium's common download is a split build: the checkpoint carries the
diffusion model and the VAE, and nothing else — no CLIP-L, no CLIP-G, no T5. Loaded naively it
cannot understand a prompt at all. The encoders live as separate files and the workflow loads them
from the text encoders folder; [docs/VRAM.md](../../VRAM.md) records the arrangement.

The rule generalises: before blaming a workflow, check what the weights file actually contains.
A checkpoint's name says what family it is, not what parts it carries.

## Text encoders often belong on the CPU

Several picture setups only fit their hardware profile because the text encoder stays on the CPU:
Qwen Image (both the int8 and the full-size builds) and Krea 2 Turbo are the standing examples.
The encoder runs once per prompt; the diffusion model runs every step. When a setup is over its
profile's memory, moving the encoder is the first lever — before shrinking the picture or
accepting a slower route.

## A virtual GPU can compute wrongly without failing

On a macOS cloud machine, SD 1.5 drew flat colour and SAM 3.1 returned empty masks, with no error.
PyTorch's biased linear layer was wrong on that GPU. `comfy_nodes/dd_mps` tests for it and works
around it. When a new machine's output is blank, compare one run on the CPU before blaming the model.

## What a fair comparison showed

The starter-model comparison, run fairly (each model at its home size, same asks), is why the
starter defaults are what they are: Qwen Image int8 follows words best but is slow; Flux Klein 4B
is the balanced starter default; Z-Image Turbo is fastest but its measured peak puts it over the
12 GB profile. The measured peaks behind those sentences are in [docs/VRAM.md](../../VRAM.md) — when
a new model is compared, add its row there, measured the way [measuring.md](measuring.md) says.
