# Workflows

Every model run is a saved ComfyUI workflow. DepthDriver never builds a graph in code.

## The contract

- **UI format.** Save from the ComfyUI menu (Workflow > Save), not "Export (API)". The file has a `nodes` list.
- **Titled inputs.** Every node DepthDriver fills has a title that starts with `DD:`. DepthDriver finds nodes by
  title only, never by id or position, so a workflow can be rearranged freely.

  | Title | Filled with |
  |---|---|
  | `DD:prompt` | the composed prompt: style lock, type style, step recipe, subject fields, adjust-panel text |
  | `DD:negative` | the composed avoid-list |
  | `DD:image`, `DD:image2`... | input pictures (uploaded to ComfyUI first) |
  | `DD:mask` | a mask picture (`dd run --mask`); only the inpaint workflow (`proportion-fix`) takes it, and there the mask is required |
  | `DD:mesh` | an input 3D model |
  | `DD:seed`, `DD:steps` | run settings, from the adjust panel or `dd run --seed` / `--steps`; every saved sampler takes them |
  | `DD:strength` | edit strength (the sampler's denoise), from the adjust panel or `dd run --strength`; edit-kind workflows only — a still run denoises from an empty latent, so it takes no strength |
  | `DD:denoise` | how far a draw that starts from a picture may drift from that picture, from the adjust panel or `dd run --denoise`; only a workflow whose sampler starts from a picture takes it (the img2img guide-redraw) |
  | `DD:lora` | the run's first LoRA, by name (the subject's own, else the style pack's declared stack for the kind, else the style lock's); only a workflow that declares it takes one, and a workflow that takes none keeps its own saved default |
  | `DD:lora_strength` | that LoRA's strength |
  | `DD:lora2`, `DD:lora3`... | the run's next LoRAs, on chained `LoraLoaderModelOnly` nodes titled for them — a workflow declares as many slots as it carries; a style pack's declared LoRAs beyond the slots are named in the run plan's warnings, never silently dropped |
  | `DD:width`, `DD:height` | run size, from `--size` or the adjust panel; the tile workflow scales to them exactly, klein/krea/zimage size their latent with them, and a Qwen still takes a square size as its encode resolution instead |
  | `DD:seconds` | sound length, audio workflows only |
  | `DD:max_length` | review answer length, the review workflow only |
  | `DD:save` | the output node; its prefix is set per run |

- **Saved empty.** Prompt nodes are saved with no text, and load nodes with a placeholder (`dd-input.png` or
  `dd-input.glb`). Default prompts live in the game's recipes, never in a workflow.
- **Widget names.** A file saved by DepthDriver's converter lists each node's widget names in
  `properties.dd_widgets` (and which DD name fills which widget in `properties.dd_inputs`). A file saved straight from
  ComfyUI has neither; the names then come from the server's `/object_info`.
- **Unused picture slots.** A `DD:image2`... or `DD:mask` load node that gets no picture is dropped with its links, so
  one file serves "no reference" and "four references".
- **No machine paths.** No `C:/...`, no home folders. `tools/release_check.py` checks every workflow file.

## Generated API variants

Each saved workflow also has a generated API-format variant in `workflows/api/<workflow id>.json`: the graph
ComfyUI's `/prompt` API takes, built from the saved file by `depthdriver.comfy.variants` (the same conversion
the runner performs at submit time, with unfilled picture slots kept so every input stays in the graph).
They are a checked cache, not a second source — the runner still converts at submit time, and nothing reads
the variants at runtime. Regenerate them after changing a saved workflow:

```
python -m depthdriver.comfy.variants        # rewrite workflows/api/
python -m depthdriver.comfy.variants --check
```

`dd check` guards them: a variant that is missing or stale fails, and so does any catalog `DD:` input that
does not reach a node in the generated graph (no node takes it, it is dropped in conversion, its setting is
missing, or its node is left dangling) — the problem names the workflow and the input in plain words.

## The catalog entry

`workflows/catalog.yaml` lists every workflow, saved or not:

```yaml
- id: qwen-int8                # what a game's [models] section and the studio's picker use
  label: Picture from a description (Qwen Image)   # plain words for the studio
  kind: still                  # still, edit, multi-ref-still, inpaint, denoise, review, mesh, refine, tile, wang-tile, frames, video, audio
  family: qwen-image           # the one-model-at-a-time lock groups by family
  file: null                   # path under workflows/ once saved; null means Missing
  port: M3                     # the milestone that brings it
  models: {plain: "...", files: [model file names dd doctor looks for]}
  vram_mib: 8024               # measured peak, if known
  mps_mib: 5515                # measured peak of the ComfyUI process on Apple Metal, if known
  native_px: 1024              # when the model has a native pool: the side of its square, in pixels
                               # (that many pixels in total, any aspect). A run asked for far fewer
                               # pixels warns in plain words; it never blocks. Absent = flexible.
```

`models.download` records where `dd setup` fetches each file: a Hugging Face repo and path, or with
`host: github` a GitHub release asset named as `<tag>/<file>`.

A game picks which workflow each kind uses in its `[models]` section. A missing file shows as "Not built" on the
game's Build list and the action says "Not set up yet" in real mode. Practice mode runs everything.

## Running one: `dd run`

```
dd run still --type coin --step art --subject gold-coin            # pick, compose, upload, fill, queue, save
dd run edit --type coin --step art --image wip/gen/gold-coin-art/a.png --adjust "Brighter rim."
dd run mesh --type hero --step model --image plate.png --set "Decode.octree_resolution=128"
dd run refine --type hero --step model --mesh body.glb --image front.png --passes 512,1024
dd run still --type coin --step art --dry-run                      # print the filled API prompt; no ComfyUI
```

Recorded leftover (SpriteKiln audit 2026-12-06, from its scripting CLI; idea only — SpriteKiln is GPL v3.0):
a `dd run --list` discoverability flag that prints a workflow's nodes and editable inputs, so a person or an
agent can see what can be set on a workflow before running it. Not built — a note only. The catalog already
records each workflow's `DD:` inputs, and the studio's forms are derived from them; `--list` would expose the
same declarations on the CLI.

Which workflow: `--workflow`, else the recipe's `model`, else the game's `[models]` pick, else the hardware profile's
pick. `--set "Node title.widget=value"` changes one titled setting for this run (the studio's "More settings").
Outputs go to `<wip>/gen/<subject>-<step>/`. A protected subject (`[[protect]]`) refuses the action. The library
calls behind it are `depthdriver.drivers.run.plan()` / `run()`; review, auto-tune, mesh/refine retries, views and
Blender captures build on them (see `depthdriver/drivers/`).

A `frames` run returns the raw strip the workflow drew, unsliced. The strip's frame grid is a request the
model only approximately honours: figures can land off the even grid, spaced wrong, one short or one extra
(issue #1014). The studio's flatanim action measures its strip against the grid before slicing
(`depthdriver.imaging.stripgrid`) and refuses a strip whose figures do not sit on it; a strip taken from a
bare `dd run frames` carries no such measurement, so check its grid before slicing it by equal cells.

An OpenPose map that steers a pose is made by the saved `sdpose` workflow. The steps, the draw
settings, and the check that a frame followed the map are in [pose-map.md](pose-map.md).
