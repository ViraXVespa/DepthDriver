# Game config

A game that uses DepthDriver has one settings file and one folder:

```
<game>/
  depthdriver.toml              # settings (TOML)
  depthdriver/
    types/*.yaml                # one file per subject type: steps, fields, actions
    types/_fields.yaml          # optional: override a shared field preset
    lists.yaml                  # option lists the type files point at
    recipes/<type>/<step>.yaml  # default prompt per step (the only place default prompts live)
    style/checks.yaml           # picture checklists (roles)
    style/refs/                 # style reference pictures
    subjects/                   # one record per subject (committed)
    wip/                        # scratch: generated pictures, reviews, job state, practice mode (gitignored)
```

`dd init` writes all of this with starter types. `dd check` validates it offline. Schemas are in `schemas/`.

## Finding the game

`--game PATH`, then the `DD_GAME` environment variable, then the first `depthdriver.toml` found walking up from
the current folder, then the parent repo when DepthDriver is a submodule.

## depthdriver.toml (schema `dd.config/1`)

| Section | Keys | Notes |
|---|---|---|
| top | `schema`, `name`, `depthdriver` | `name` shows as the studio title |
| `[paths]` | `content`, `wip`, `export`, `lock` | relative to the game root; `lock` is optional |
| `[types]` | `order` | type ids in the order the studio lists them; each needs `types/<id>.yaml` |
| `[export]` | `target`, `canvas_px`, `source_px`, `pixels_per_metre`, `tileset`, `godot_version`, `res_root`, `preview_command` | game contract size and engine |
| `[style]` | `prompt`, `negative`, `refs`, `palette`, `apply_refs_to` | the game-wide style lock, put in front of every prompt |
| `[style.types.<id>]` | `mode` (`extend` or `replace`), `prompt`, `negative` | per-type style |
| `[models]` | `still`, `edit`, `review`, `mesh`, `refine`, ... | workflow id per kind from `workflows/catalog.yaml` |
| `[gpu]` | `profile` | VRAM profile hint |
| `[[protect]]` | `subject`, `actions`, `reason` | actions the studio refuses on that subject |
| `[[reserve]]` | `id`, `reason` | ids a new subject cannot take |
| `[[hide]]` | `files`, `tokens` | file names, or parts of names, the studio never shows |
| `[[seams]]` | `id`, `want` | work the game itself still needs; listed under Left to build |
| `[[coverage]]` | `type` plus `dirs`, `files`, or `file` + `pattern` | what the game uses today; each match is a slot |
| `[release]` | `denylist_file` | |

## Type file (`dd.type/1`)

```yaml
schema: dd.type/1
id: enemy
label: Enemy
note: Design, behaviour, stats, versions     # shown under the type on Home
parent_field: details.place.parent           # optional: a placed piece must name its parent
steps:
- id: description
  label: Description                         # optional; defaults to the id in plain words
  fields:
  - {use: summary}                           # a shared preset (depthdriver/catalog/fields.yaml)
  - {key: look, label: Look, kind: long, required: true}
  - {key: clips, label: Clips, kind: multi, options: {list: enemy_clips}, must: [walk]}
  actions: [generate, tune, review, frame, variant, pixel]
  needs: [pictures]                          # pictures, mesh, clips: what Approve this step waits for
  group: versions                            # optional: steps in one group can be approved in any order
```

Field kinds: `text`, `long`, `number`, `choice`, `multi`, `bool`, `color`, `list`, `table` (with `columns`),
`group` (with `fields`), `subject` (with `of`). Every step gets Start in front and Send to the game at the end.

## Host file (this machine only)

`DD_HOST_FILE`, else `%APPDATA%\DepthDriver\host.toml` on Windows, else `~/.config/depthdriver/host.toml`.
Never commit it. `dd init` writes a template.

```toml
[comfy]
url = "http://127.0.0.1:8188"
root = ""        # ComfyUI folder that holds models/ and custom_nodes/
output = ""      # if not <root>/output
models = ""      # if models live outside <root>/models

[blender]
path = ""

[gpu]
vram_gb = 16
profile = "16gb"

[studio]
host = "0.0.0.0" # LAN; 127.0.0.1 for this PC only
port = 8189
pin = ""         # optional: phones enter it once
```

Environment overrides: `DD_COMFY_URL`, `DD_COMFY_ROOT`, `DD_COMFY_OUTPUT`, `DD_COMFY_MODELS`, `DD_BLENDER`,
`DD_GPU_PROFILE`, `DD_STUDIO_HOST`, `DD_STUDIO_PORT`, `DD_STUDIO_PIN`. Practice mode: `DD_SIMULATE=1` (or
`--simulate`); `DD_SIM_DELAY` sets seconds per fake stage.
