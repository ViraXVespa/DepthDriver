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
  | `DD:mask` | a mask picture |
  | `DD:mesh` | an input 3D model |
  | `DD:seed`, `DD:steps`, `DD:strength`, `DD:width`, `DD:height` | run settings |
  | `DD:save` | the output node; its prefix is set per run |

- **Saved empty.** Prompt nodes are saved with no text, and load nodes with a placeholder (`dd-input.png` or
  `dd-input.glb`). Default prompts live in the game's recipes, never in a workflow.
- **No machine paths.** No `C:/...`, no home folders. `tools/release_check.py` checks every workflow file.

## The catalog entry

`workflows/catalog.yaml` lists every workflow, saved or not:

```yaml
- id: qwen-int8                # what a game's [models] section and the studio's picker use
  label: Picture from a description (Qwen Image)   # plain words for the studio
  kind: still                  # still, edit, multi-ref-still, inpaint, review, mesh, refine, tile, wang-tile, frames, video, audio
  family: qwen-image           # the one-model-at-a-time lock groups by family
  file: null                   # path under workflows/ once saved; null means Missing
  port: M3                     # the milestone that brings it
  models: {plain: "...", files: [model file names dd doctor looks for]}
  vram_mib: 8024               # measured peak, if known
```

A game picks which workflow each kind uses in its `[models]` section. A missing file shows as "Not built" on the
studio's Left to build page and the action says "Not set up yet" in real mode. Practice mode runs everything.
