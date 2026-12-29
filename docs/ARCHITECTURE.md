# Architecture

```
dd.py / dd (console script)      depthdriver/cli/main.py plus the data, smoke and scenario modules: every dd command
                                 (docs/CLI.md is the full list, generated from the parser)
depthdriver/config/              find.py (which project), host.py (this machine), load.py (Game), schema.py (validator)
depthdriver/core/                store.py (subjects, links, flags, export, lock)
depthdriver/filelock.py          the family lock (the store's backends and the job registry share it)
depthdriver/bodyroute/           the body routes' record half (the route option, the stored read, its fingerprint)
depthdriver/buildlist/           BUILD.md, ROADMAP.md
depthdriver/chain/               the step chain and its edits
depthdriver/flow/                step gates
depthdriver/hwprofiles/          hardware profiles: which workflow per kind, how each fits
depthdriver/jobs/                the job registry
depthdriver/notproven/           the not-proven vocabulary
depthdriver/shipcatalog/         the shipped catalog (actions, workflows, field presets)
depthdriver/skills/              the skills read
depthdriver/status/              Working / Broken marks and notes
depthdriver/typedrift/           the type-drift read
depthdriver/imaging/             built-in image tools (crop, stack, compare, key, palette, ...), cli.py is `dd img`;
                                 non-generative only, see TOOLS.md; filters.py (review filters), wang.py, ocr.py
depthdriver/clip/                ffmpeg clip tools (`dd clip`); ffmpeg is optional and found at run time
depthdriver/mesh/                .glb reader and the one-body check (`dd mesh`), numpy only
depthdriver/ops/                 the tools as named ops: core.py (Op, settings), builtin.py (the registry), chains.py
                                 (chains, filter presets, recipe `ops`, review `prepare`), plugins.py (third-party ops,
                                 off by default), cli.py is `dd ops`
depthdriver/comfy/               client.py (ComfyUI over HTTP: upload, queue, wait, save outputs, free; one model family
                                 loaded at a time), workflows.py (fill a saved UI workflow by DD:* titles into an API prompt)
depthdriver/style/compose.py     the prompt for one run: style lock, type style, recipe, subject fields, adjust text
depthdriver/drivers/             the pipeline steps that make or finish an asset: run.py (`dd run`: pick, compose, upload,
                                 fill, queue, save), review.py (vision-language checklist review, describe), tune.py
                                 (auto-tune loop), proportion.py (silhouette and mesh measures), mesh.py (mesh and refine
                                 runs, plate framing, keep-file rule), views.py (matched views, 2x2 turnaround sheet),
                                 animate.py + turnaround.py + stage.py (Blender captures), rig.py (rigger probe),
                                 finish.py (pixel finish, strips)
depthdriver/blender/             scripts that run inside Blender (capture, pose, stand-in); never imported
depthdriver/export/godot/        tileset.py (blob-47 and Wang TileSet .tres for a packed sheet)
depthdriver/cli/runner.py        shared tool plumbing: text or --json output, exit codes 0/1/2/3
depthdriver/catalog/             actions.yaml (every studio action, plain words, milestone), fields.yaml (presets)
depthdriver/studio/              server.py (HTTP, PIN), api.py (routes), backend.py (real mode),
                                 sim.py + fakes.py (practice mode), web/ (the phone page, no build step)
depthdriver/templates/project/      what dd init copies
workflows/                       catalog.yaml and the saved ComfyUI workflows (still/, edit/, review/, mesh/, refine/, tile/, audio/)
depthdriver/setup/               dd setup and dd doctor: GPU poll, profile pick, model downloads; managed.py installs
                                 the ComfyUI a profile carries (macos-setup.md)
comfy_nodes/                     ComfyUI packs DepthDriver ships: dd_seamless_tile, dd_mps
profiles/                        hardware profiles (macos-6gb, 8gb, 12gb, 16gb reference, 24gb); see VRAM.md
schemas/                         JSON Schema for every file DepthDriver reads or writes
docs/design/part-b.md             index of the design docs (DRAFT; not built)
docs/design/*.md                  signposts: the designs live in design/ (promoted #589); these are pointers, plus part-b, design-questions, inspirations (see docs/design/README.md)
tools/release_check.py           run before every push
tools/claims.py                  /claim, /checkin, /release, the hourly idle sweep, and a close-out worklist of open issues a merged pull request is linked to — it never closes them (run by .github/workflows/claims.yml; settings in .github/claims.yml)
tools/readme_shots.py            retakes the README screenshots in docs/media/
tests/                           unit (stdlib unittest), e2e (Playwright), fixtures/minigame
```

**Generic vs game.** DepthDriver holds code, generic workflows, schemas, templates and docs. A game holds its
config, types, recipes, style lock, subjects, outputs and test status. DepthDriver contains no game's names;
`tools/release_check.py` enforces it.

**Two modes, one page.** Real mode works on the game's subjects and export folder. Practice mode
(`--simulate`) uses the same store code on `<wip>/_sim`, with fake long jobs and pictures marked SIMULATED,
so nothing reaches the game, with its own marks and Build list. In real mode an action runs when the catalog
marks it wired; an action that is not wired yet answers "Not set up yet" and is on the Build list with the
milestone that brings it.

**Marks and the Build list.** The marks document (schema `dd.status/1`, held in the game's store —
`status.json` in a file store) holds Working / Broken marks per workflow and
per `type/step/action`, and notes on those and on `type/step`. A missing row means not marked yet; things
with no mark still run. A job records what it ran (`ask_about`: the action and the workflow `[models]` picks for its kind); when it
finishes, the page that started it asks "Did that work?" and the answer marks both rows; with the model
picker, a "Mark the model too" checkbox (on by default) lets one answer mark the action alone or the action
and the workflow it used. Marks record `by` from the
host file `[me] name` when it is set. Every change rewrites
`BUILD.md` from the catalog, the marks and `[[seams]]`; the output has no clock in it, so
`dd build-list --check` is exact. DepthDriver's own roadmap is separate machinery: its source
is `design/roadmap.yaml`, rendered by the GameRight tooling (docs/GAMERIGHT.md) and read
in-tool by `depthdriver/core/roadmap.py`.

**Store.** Records, the index and approved files are committed (`depthdriver/subjects/`); approving a picture
copies it to `subjects/<type>/<id>/`, and un-approving removes that copy. Scratch (`depthdriver/wip/`) is not
committed; an approved file whose scratch copy is gone still shows from the store.

**One model at a time.** GPU jobs run one at a time; a lock file records which model family is loaded.

**The page.** Plain ES modules, no bundler. It reads everything about types, steps, fields, actions and labels
from `/api/studio/info`, so a game's type files drive the whole UI.

## Diagrams

**The subject pipeline.** How a subject flows from a description to game-ready assets.

```mermaid
flowchart LR
    A["Describe<br/><sub>fields your game defines</sub>"] --> B["Pictures<br/><sub>ComfyUI + style lock</sub>"]
    B --> C{"Approve<br/>on your phone"}
    C -- reject / redo --> B
    C -- approved --> D["3D body<br/><sub>mesh, refine</sub>"]
    D --> E["Rig and animate<br/><sub>Blender, clips</sub>"]
    C -- flat art --> F["Finish pass<br/><sub>from your style: e.g. pixel art<br/>downscale + palette, or none</sub>"]
    E --> F
    F --> G["Send to the game<br/><sub>record + files</sub>"]
    classDef now fill:#183a26,stroke:#4fbf7a,color:#f1edf7;
    class A,B,C,D,E,F,G now;
```

<sub>Every step runs in real mode today; practice mode runs the same chain with placeholder results.</sub>

**Marks: from a run to the Build list.** After a run the studio asks "Did that work?"; the answer marks the workflow and the action Working or Broken, and the Build list rewrites Broken first.

```mermaid
flowchart LR
    R["Run an action<br/>on a step"] --> W["Pictures wait<br/>for your OK"]
    W --> A{"Approve?"}
    A -- "Reject / Regenerate" --> R
    A -- Approve --> Q{"Did that work?"}
    Q -- "It worked" --> OK["Working<br/>+ your note"]
    Q -- "It's broken" --> BR["Broken<br/>+ what went wrong"]
    OK --> S[("marks<br/>in the game store")]
    BR --> S
    S --> B["BUILD.md<br/>Broken first"]
    B --> F["Someone fixes the<br/>workflow or action"]
    F --> R
```

**How the pieces fit.**

```mermaid
flowchart TB
    subgraph Phone["Phone or any browser"]
        UI["Studio web app<br/><sub>approve, mark, note</sub>"]
    end
    subgraph PC["Your PC"]
        DD["DepthDriver<br/><sub>dd CLI + studio server</sub>"]
        HOST["Host file<br/><sub>paths, GPU profile, PIN, your name</sub>"]
        CF["ComfyUI<br/><sub>saved workflows, DD:* inputs</sub>"]
        BL["Blender<br/><sub>rig, render</sub>"]
    end
    subgraph Repo["Your game repo"]
        CFG["depthdriver.toml<br/><sub>style lock, models, protect list</sub>"]
        CONT["depthdriver/<br/><sub>types, recipes, lists, subjects</sub>"]
        ST["marks + BUILD.md"]
        EX["export/<br/><sub>what the game loads</sub>"]
    end
    UI <-- "Wi-Fi" --> DD
    HOST --> DD
    DD -- "queue workflow" --> CF
    CF -- "pictures, meshes" --> DD
    DD --> BL
    DD <--> CFG
    DD <--> CONT
    DD --> ST
    DD -- "Send to the game" --> EX
```
