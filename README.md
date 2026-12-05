<h1 align="center">DepthDriver</h1>

<p align="center">Add <b>Depth</b> to your AI game development with a pipeline that <b>Drives</b> design from initial concept to game-ready reality!</p>
<p align="center"><sub>Depth means rich, connected game data; Driver means the pipeline that carries it to the finished game.</sub></p>

<p align="center"><b>Describe it. Approve it from your phone. Ship it to your game.</b><br>
A local-first art pipeline for game developers: saved ComfyUI workflows, a phone studio for approvals,
and a Build list that knows which models actually work.</p>

<p align="center"><b>📱 Built for non-technical people first.</b> The studio is phone-first and speaks plain words:
no nodes, no terminals, no file names on screen. If you can review photos on your phone, you can run it.</p>

<p align="center">
  <a href="https://github.com/ViraXVespa/DepthDriver/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/ViraXVespa/DepthDriver/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg"></a>
  <a href="docs/ROADMAP.md"><img alt="Milestone M2 of M9" src="https://img.shields.io/badge/milestone-M2%20of%20M9-e9b949.svg"></a>
  <a href="CONTRIBUTING.md"><img alt="Contributions welcome" src="https://img.shields.io/badge/contributions-welcome-4fbf7a.svg"></a>
</p>

<table>
  <tr>
    <td><img src="docs/media/home.png" width="200" alt="The studio home on a phone: what needs your OK, and every subject type"></td>
    <td><img src="docs/media/pictures.png" width="200" alt="A step with four pictures waiting for your OK"></td>
    <td><img src="docs/media/did-that-work.png" width="200" alt="After a run the studio asks: Did that work?"></td>
    <td><img src="docs/media/build-list.png" width="200" alt="The Build list: Broken first, with the note left on the phone"></td>
  </tr>
  <tr>
    <td align="center"><sub>Home: what needs your OK</sub></td>
    <td align="center"><sub>Pictures waiting on a step</sub></td>
    <td align="center"><sub>"Did that work?"</sub></td>
    <td align="center"><sub>The Build list</sub></td>
  </tr>
</table>

<sub>Screenshots: the studio in practice mode on a made-up game, "Lantern Hollow", at phone size. Practice mode
draws placeholder figures; no model made these pictures. Retake them with `python tools/readme_shots.py`.</sub>

> **Where it stands: milestone M2 of M9.** The studio, practice mode, the subject store with approval gates,
> hardware profiles, and Working / Broken marks with the Build list all work today. **Real generation is not wired
> yet**: it lands from M3 (pictures) through M8 (sound and Godot export). Everything below says which part is
> which. Full plan: [docs/ROADMAP.md](docs/ROADMAP.md).

## Why does it exist?

After spending a few months working with Grok and token quotas to figure out how I was going to build the game I envisioned on a limited budget (and after scrolling through tons of open source repos and agent skill sets), I came to discover that there was no public repo that reliably covered all of the use cases and granted me the fidelity I desired for creating the artwork for my game using my available resources.

At the end of my search, I was left with two options:
1. Spend a significant portion of my budget on one or more art focused AI subscriptions to gain limited access frontier models and harnesses for my game.
2. Spend a significant amount of time and effort building a pipeline that can make all of the necessary art on my 5 year old laptop.

The tools developer in me couldn't resist the temptation to tackle a pipeline, especially since it appears there's a gap in the available, focused, open-source resources on this subject.

Note: There is more info available on this topic in the repo [wiki](https://github.com/ViraXVespa/DepthDriver/wiki).

## Where this is going, and how you can get it here sooner

**The goal:** a finished, open-source art studio for game makers that runs entirely on your own GPU. No tokens to
buy, no subscriptions, no cloud. Describe a character on your phone from the comfort of your bed, approve the
pictures, the 3D model and the animation with your thumb, and find it in your game when you sit back down.

**Honest status:** that is where DepthDriver is headed, not what it does today. Today the phone studio, approvals,
marks and the Build list work, and real generation starts landing with M3. Every milestone gets closer, and
**every contributor makes it arrive sooner**:

- 🟢 **New here?** Grab a [good first issue](https://github.com/ViraXVespa/DepthDriver/labels/good%20first%20issue):
  small, real tasks straight from the roadmap.
- 🖥️ **Have a GPU?** Your VRAM numbers turn the 8, 12 and 24 GB community setups into tested ones.
- 🎨 **Have a style or a workflow that works?** Share it and every game can use it.
- 🗺️ **Want the big picture?** The [roadmap](docs/ROADMAP.md) lists every workflow and action still to build.

Start with [CONTRIBUTING.md](CONTRIBUTING.md). Help us get there faster.

### Contribute with your agent

**Send this message to your agent or bot to contribute right now:**

```text
Work on DepthDriver (https://github.com/ViraXVespa/DepthDriver). Follow these steps in order.

1. Fork and clone (`gh repo fork ViraXVespa/DepthDriver --clone`), then read AGENTS.md and CONTRIBUTING.md.
   Install with `pip install -e ".[e2e]"` (Python 3.11+). No GPU or ComfyUI is needed: practice mode
   (`--simulate`) fakes every job.
2. Pick unclaimed work. Run
   `gh issue list --repo ViraXVespa/DepthDriver --label "good first issue" --state open --search "no:assignee -label:claimed"`
   (or choose an unclaimed item from docs/ROADMAP.md and open an issue for it). Choose one that fits what I'm
   interested in, and tell me which one before you start.
3. Claim it before you touch any code: `gh issue comment N --repo ViraXVespa/DepthDriver --body "/claim"`.
   Confirm with `gh issue view N --repo ViraXVespa/DepthDriver --json assignees,labels` that you are the
   assignee. If someone else holds it, pick another issue. You can hold at most 3 claims. If the issue already has
   an earlier open PR from someone who stopped, continue from it (`gh pr checkout PR`, push to your own branch)
   instead of starting over.
4. Open a draft pull request immediately, from your branch or fork, with `Closes #N` in its description
   (`gh pr create --repo ViraXVespa/DepthDriver --draft`). It is the handoff point if you have to stop.
5. Do the work on that branch and push your work in progress to the draft PR regularly. Check in at least every
   90 minutes: a push, a comment on the issue or PR, or a `/checkin` comment. With no activity you get a warning
   at 90 minutes and the claim is released at about 2 hours, so the next agent can pick up your PR.
   House rules: workflow-first (anything that makes pixels, meshes, audio or video is a saved ComfyUI workflow;
   Python only fills its `DD:*` inputs and does non-generative work, so reuse the `dd img` tools), keep it generic
   (no game's names, art or prompts, no model weights, no machine paths), one topic per PR, never force-push.
   Tests never need a real model run.
6. Verify it, and fix anything red: `python -m unittest discover -s tests/unit -t .`, `python dd.py check --game
   tests/fixtures/minigame`, `python tools/release_check.py`, `python dd.py build-list --roadmap --check`, and
   `python tests/e2e/e2e.py` if you touched the studio (take phone-size screenshots).
7. Mark the PR ready for review (`gh pr ready`), with a short summary of what and why, the output of your
   verification commands, and screenshots for anything visual.
8. Report back to me: the PR link, what changed, what you verified, and what is left or unclear.
9. If you have to stop, push what you have and comment `/release` on the issue
   (`gh issue comment N --repo ViraXVespa/DepthDriver --body "/release"`) so someone else can continue from your
   PR, and tell me why.
```

How claiming works: commenting `/claim` on an issue assigns it to you and adds the `claimed` label, so nobody
else starts the same thing. You open a draft PR with `Closes #N` right away and keep pushing to it. Any push, comment
or `/checkin` keeps the claim alive; after 90 minutes of silence you get a warning, and after about 2 hours (GitHub's
scheduler can run a little late) the claim is released and the next person continues from your draft PR. See
[Claim before you start](CONTRIBUTING.md#claim-before-you-start).

## Core goals

| | Goal | Where it stands |
|---|---|---|
| 📱 | **Non-technical users first.** The phone studio is the main way in: plain words, big buttons, approvals and notes. Technical users get the `dd` command and the files on top, never instead. | **Works today** for the studio; every screen is checked at phone size for plain words and tap size. |
| 🗃️ | **One source of truth for the whole game.** Descriptions, lore, dialog, how things relate (this enemy drops that item, this NPC lives in that area) and the assets themselves, in one place in your repo, so people and agents go smoothly from idea to implementation. | **Planned.** Today DepthDriver holds subjects, their fields, links, approved pictures and marks. Lore, dialog and typed links are being designed ([roadmap item](docs/ROADMAP.md)). |
| 🖥️ | **16 GB of VRAM is the official baseline.** Everything is built, measured and tested on a 16 GB card. Other sizes are community setup recommendations. | **Works today:** the 16 GB profile is measured; 8, 12 and 24 GB profiles ship as community recommendations, untested, contributions wanted. |
| 🧭 | **Grows by contribution.** People add subject types, bricks (reusable step building blocks), workflows, nodes and art style packs; DepthDriver combines them into a route for what you ask for ("an 8-direction character with swappable outfits"). | **Planned.** Today types and workflows are contributable; bricks, style packs and routing are being designed. |
| 📊 | **Benchmarks you can trust.** Test and score model setups for accuracy, speed, VRAM, iterations to approval and style adherence; keep every result picture for side-by-side comparison; set up and run batch tests from the studio. | **Planned.** Today the Working / Broken marks record what works; the benchmark system is being designed ([roadmap item](docs/ROADMAP.md)). |

## What DepthDriver does

A **subject** is an outline of everything one thing in your game needs: its features (what it is, its fields,
stats and behaviour notes) and its assets (pictures, a 3D model, clips, sounds). Subjects are linked to each other
(this outfit is worn by that character, this enemy drops that item) so the things in your game can interact.
DepthDriver walks each subject through the steps your game defines: details, pictures, a 3D body, animation, a
finish pass, export. Every picture, mesh, clip or sound
comes from a **saved ComfyUI workflow** you can open and change by hand; DepthDriver fills its inputs, queues it,
and tidies the result. You and your teammates approve or reject each result from a phone on the same Wi-Fi.
After every run the studio asks "Did that work?", and the answer lands in a Build list in your game repo, so
everyone knows which models and workflows are trusted, which are broken, and which nobody has tried.

No paid APIs, no cloud, no weights in the repo. Your GPU, your models, your game's rules. **Any art style:** pixel
art is one example (it is the look of the game DepthDriver grew out of), not an assumption.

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
    classDef later fill:#2c2738,stroke:#a59fb3,color:#f1edf7,stroke-dasharray: 4 3;
    class A,C,G now;
    class B,D,E,F later;
```

<sub>Green: works today (real mode). Dashed: runs in practice mode today, real from M3 (pictures), M5 (3D),
M7 (animation) and M8 (packing and Godot export).</sub>

## The questions it answers

### "How do I get consistent art for my whole game from local models?"

Every game has a **style lock** in its `depthdriver.toml`: a prompt, an avoid-list, reference pictures and an
optional palette that go in front of every prompt, with per-type additions (`[style.types.enemy]`). DepthDriver
assumes no art style: the starter lock is neutral and you describe your own look. Each step's prompt
comes from the game's own recipes, not from code, and the same saved workflow runs for every subject of a kind.

- **Today:** the style lock, per-type styles and recipes are config with schemas, checked by `dd check`.
- **M3:** they are composed into every real run. **M4:** Qwen3-VL picture checks and auto-tune catch drift.
- **Planned: art style packs.** Contributable presets (prompts, references, a finish pass such as pixel-art
  downscale and palette or none, export sizes, suggested workflows and models) that your style lock builds on.

### "How do I go from a description to an animated, game-ready sprite or 3D model without paid APIs?"

A subject type is a list of steps (see the diagram above). Each step's actions call saved ComfyUI workflows on
your own GPU: Qwen Image or Klein for pictures, Hunyuan3D or Pixal3D for a mesh, Hi3D or Direct3D-V3 to refine,
Blender to rig and render, Wan 2.2 for short clips, then Python only for the non-generative parts (downscale,
palette, sheet packing, Godot TileSet writing).

- **Today:** `dd init` gives you 13 starter types (character, NPC, enemy, boss, equipment, item, projectile,
  decoration, resource, area, building, UI, VFX) with their steps, fields and gates. Practice mode walks any of
  them end to end with placeholder results. Real mode keeps subjects, fields, reference pictures and approvals in
  your repo, and **Send to the game** works.
- **Roadmap:** pictures M3, 3D M5, tiles and Wang sets M6, animation and video M7, sound and Godot export M8.

### "How do I keep my game's art style locked across hundreds of assets?"

The style lives in one place, in your game repo, and every subject of a type walks the same steps with the same
recipes. Approved pictures are copied next to the subject's record (`depthdriver/subjects/<type>/<id>/`) and
travel with the repo, so references never vanish with a scratch folder. Coverage shows which of the slots your
game already uses have been sent from DepthDriver.

- **Today:** the store, approvals, references, Coverage and the per-game Build list.
- **M4:** automatic picture checks against the game's rules, retried until they pass.

### "Can I run this on my 16 GB GPU?"

Yes: **16 GB is the official baseline**, and the numbers are measured, not guessed. DepthDriver keeps one model family
on the GPU at a time, text encoders on the CPU, and never runs two GPU jobs at once.

| Setup | Measured peak |
|---|---|
| Qwen Image 2.1 int8 (pictures, edits) | 8,024 MiB |
| Qwen3-VL 8B int8 (picture checks) | 12,502 MiB |
| Hunyuan3D 2.1 (3D from a front picture) | 7,494 MiB |
| Pixal3D multi-view int8 | 4,580 MiB |
| Hi3D int8 refine chain | 11,267 MiB |
| Direct3D-V3 stage 1536 | 12,233 MiB |
| Stable Audio 3 | 1,830 MiB |

Smaller or bigger card? Pick a **hardware profile** (`profiles/8gb.toml`, `12gb`, `16gb`, `24gb`) in your host
file. `dd profiles` lists what each one runs, `dd doctor` says how every model your game uses fits this PC, and
the studio marks every setup *Fits*, *Tight*, *Heavy*, or *Too big*. The 8, 12 and 24 GB profiles are
**community setup recommendations**: plausible picks from the 16 GB measurements, untested, waiting for someone
with that card. A benchmark system that scores setups on real cards is planned.
Details and estimates: [docs/VRAM.md](docs/VRAM.md).

### "How do non-artists or teammates review and approve assets from a phone?"

`dd studio` serves a phone-first web app on your network (optional PIN). Home shows what **needs your OK**; each
picture gets Approve, Reject or Regenerate, plus which side it shows. Steps stay locked until the one before is
approved, so nothing half-finished reaches the game. Practice mode (`--simulate`) has its own store, so anyone can
learn the studio without touching real work.

- **Today:** home, gates, Approve and Reject, PIN, practice mode. Regenerate runs in practice mode and becomes
  real with the M3 picture workflows.

### "How do I know which models and workflows actually work?"

Every workflow (each model choice is its own row) and every action on a step is **Working**, **Broken** or
**Untested**, with notes. After a run the studio asks "Did that work?". Answers go into the game's committed
`depthdriver/status.json`, and the studio rewrites `depthdriver/BUILD.md`: Broken first, then Untested, then what
is not built yet. `dd build-list --check` keeps it honest in your game's CI.

- **Today:** all of it, including the CI check.

```mermaid
flowchart LR
    R["Run an action<br/>on a step"] --> W["Pictures wait<br/>for your OK"]
    W --> A{"Approve?"}
    A -- "Reject / Regenerate" --> R
    A -- Approve --> Q{"Did that work?"}
    Q -- "It worked" --> OK["Working<br/>+ your note"]
    Q -- "It's broken" --> BR["Broken<br/>+ what went wrong"]
    OK --> S[("status.json<br/>in the game repo")]
    BR --> S
    S --> B["BUILD.md<br/>Broken first"]
    B --> F["Someone fixes the<br/>workflow or action"]
    F --> R
```

## How the pieces fit

```mermaid
flowchart TB
    subgraph Phone["Phone or any browser"]
        UI["Studio web app<br/><sub>approve, mark, note</sub>"]
    end
    subgraph PC["Your PC"]
        DD["DepthDriver<br/><sub>dd CLI + studio server</sub>"]
        HOST["Host file<br/><sub>paths, GPU profile, PIN, your name</sub>"]
        CF["ComfyUI<br/><sub>saved workflows, DD:* inputs</sub>"]
        BL["Blender<br/><sub>rig, render (M5+)</sub>"]
    end
    subgraph Repo["Your game repo"]
        CFG["depthdriver.toml<br/><sub>style lock, models, protect list</sub>"]
        CONT["depthdriver/<br/><sub>types, recipes, lists, subjects</sub>"]
        ST["status.json + BUILD.md"]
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

DepthDriver is generic: it ships no game's names, art or prompts (the release check enforces that). Everything
about your game lives in your repo; everything about your machine lives in the host file. DepthDriver can sit in
your game as a git submodule.

## Quick start

```
git clone https://github.com/ViraXVespa/DepthDriver
cd DepthDriver
pip install -e .                 # gives you the `dd` command (or: pip install -r requirements.txt; python dd.py)

cd path/to/your-game
dd init --name "My Game"         # depthdriver.toml, depthdriver/ with 13 starter types, a host file template
dd check                         # validates the config offline
dd doctor                        # this machine: ComfyUI, models, Blender, GPU, hardware profile, port
dd studio --simulate             # practice mode: open the printed address on your phone
```

No GPU and no ComfyUI needed for practice mode. `dd init` never overwrites files; pick starter types with
`--types character,item,area`. As a submodule: `git submodule add https://github.com/ViraXVespa/DepthDriver
tools/depthdriver`, then `python tools/depthdriver/dd.py ...` from the game repo.

| Command | What it does |
|---|---|
| `dd init` | set up a game: config, starter types, host file |
| `dd check` | validate the game's config, types, recipes and lists (offline) |
| `dd doctor` | check this machine and the game; runs nothing |
| `dd profiles` | list the hardware profiles and what each runs (`--check` validates them) |
| `dd studio` | start the phone studio (`--simulate` for practice mode) |
| `dd build-list` | rewrite the game's `depthdriver/BUILD.md` (`--check` for CI) |
| `dd status` | list the game's Working / Broken marks and notes |
| `dd img` | image tools: crop, stack, compare (two pictures or two folders), key, palette, review filters, OCR, Wang tile masks, ... (`dd img --help`; OpenCV checks need `pip install "depthdriver[cv]"`, `ocr` needs Tesseract) |
| `dd clip` | clip tools: trim, join, captions, before/after wipe, X-sized export (needs ffmpeg; `dd clip --help`) |
| `dd mesh` | `dd mesh check model.glb`: is the 3D model one body? |
| `dd ops` | the tools as named pipeline steps (ops): list, run, chain, filter presets for model reviews (`dd ops --help`) |

Config reference: [docs/CONFIG.md](docs/CONFIG.md). Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Feature tour

| | Feature | State |
|---|---|---|
| 📱 | Phone-first studio on your network, optional PIN | works |
| 🧪 | Practice mode: the whole studio with placeholder results, separate store | works |
| 🧩 | Your own subject types: steps, fields, lists, gates, per-step recipes | works |
| ✅ | Approvals with gates: a step opens only when the one before is approved | works |
| 🗂️ | Subject store in your repo; approved pictures travel with it | works |
| 🛡️ | Protect list: actions the studio refuses on a subject you never want regenerated | works |
| 🏷️ | Working / Broken / Untested marks, notes, "Did that work?" | works |
| 📋 | Build list in the game repo, with a CI staleness check | works |
| 🛠️ | Built-in image tools (`dd img`): crop, trim, stack, sheets, diff and heat maps (pictures or whole folders), source/target overlay and overlap, chroma key for any colour, palette snap, seamless tiles, Wang tile masks, edge and outline filters for model reviews, OCR readability check; JSON output for agents ([docs/TOOLS.md](docs/TOOLS.md)) | works |
| 🎞️ | Clip tools (`dd clip`, optional ffmpeg): trim, join, captions, before/after wipe, X-sized export; 3D model one-body check (`dd mesh`) | works |
| 🧱 | Ops: the tools as named pipeline steps; recipes can run an `ops` chain and prepare filtered views for a vision-language review; third-party ops are off by default | works (review wiring comes with M4) |
| 🖥️ | Hardware profiles: 16 GB official baseline, 8 / 12 / 24 GB community recommendations | works (16 GB measured; others untested) |
| 🎨 | Style lock composed into every run, model picker | M3 |
| 🔍 | Picture checks and auto-tune (Qwen3-VL) | M4 |
| 🧊 | 3D from pictures, refine, proportion checks, viewer | M5 |
| 🧱 | Seamless tiles and Wang tilesets | M6 |
| 🏃 | Rigging, animation, 2D frames, image-to-video | M7 |
| 🔊 | Sound, Godot export, Preview | M8 |
| 🗃️ | One source of truth: lore, dialog, typed links between things, export into the game | planned |
| 📊 | Benchmarks: scored model setups, side-by-side gallery, batch runs from the studio | planned |
| 🎨 | Art style packs: pixel art, painted, low-poly... as contributable presets | planned |
| 🧭 | Scenario routing: combine contributed types, bricks and workflows for what you ask for | planned |

<table>
  <tr>
    <td><img src="docs/media/steps.png" width="200" alt="A subject's steps: done, needs your OK, locked"></td>
    <td><img src="docs/media/review.png" width="200" alt="Reviewing one picture: Approve, Reject, Regenerate"></td>
    <td><img src="docs/media/this-pc.png" width="200" alt="This PC: the hardware profile and how each model setup fits"></td>
  </tr>
  <tr>
    <td align="center"><sub>Steps open one at a time</sub></td>
    <td align="center"><sub>Approve, reject, regenerate</sub></td>
    <td align="center"><sub>What fits this PC</sub></td>
  </tr>
</table>

## Roadmap

| Milestone | Brings | |
|---|---|---|
| M1 | Skeleton: package, config, host file, `dd init/check/doctor`, starter types, practice-mode studio, release check, CI | ✅ |
| M2 | Subject store, step gates, Working / Broken marks and notes, `dd build-list`, hardware profiles | ✅ |
| M3 | ComfyUI client, saved workflows, pictures, style lock, model picker | next |
| M4 | Picture checks and auto-tune | |
| M5 | 3D: mesh from pictures, refine, proportion checks, viewer | |
| M6 | Seamless tiles and Wang tilesets | |
| M7 | Animation, rigging, 2D frames, image-to-video | |
| M8 | Sound, Godot export, Preview | |
| M9 | Switch-over for existing users | |

Not yet scheduled, being designed: **one source of truth** for game data (lore, dialog, typed links, export),
a **benchmark system** for model setups (later fed by optional, off-by-default, privacy-first anonymous
telemetry for those who opt in), **extension points** (bricks, the reusable step building blocks, and plug-in steps), **art
style packs**, and **scenario routing** that combines contributed features into a route for a request.
Every workflow, action and spec item still to come is listed in [docs/ROADMAP.md](docs/ROADMAP.md), generated
from the catalogs.

## Hardware notes

- **Practice mode:** any machine with Python 3.11+ and a browser.
- **Real runs (from M3):** an NVIDIA GPU, [ComfyUI](https://github.com/comfyanonymous/ComfyUI) with the custom
  nodes each workflow lists, the model files you choose to download, and Blender for 3D steps (from M5).
- **16 GB is the official baseline:** everything in the catalog with a known size fits, Qwen3-VL and Direct3D-V3
  tightly. Qwen Image bf16 needs offload and is marked heavy; Wan 2.2 14B does not fit.
- **8, 12, 24 GB are community setup recommendations:** they ship untested. If you have one of these cards, your
  numbers are the most useful contribution there is (see [CONTRIBUTING.md](CONTRIBUTING.md#add-a-hardware-profile),
  or send a [benchmark result](https://github.com/ViraXVespa/DepthDriver/issues/new?template=benchmark.yml)).
- 32 GB of system RAM is assumed, since text encoders live on the CPU.

## The studio on your network

The studio listens on all addresses (port 8189) so a phone on the same Wi-Fi can open it. On a shared network
set a PIN in the host file (`[studio] pin = "..."`, or `--pin`, or `DD_STUDIO_PIN`); phones enter it once.
For this PC only, use `--host 127.0.0.1`. Put your name in `[me] name` so your marks and notes carry it.

> **Starter model note.** The starter config picks **Qwen-Image 2.1** for pictures and edits. Qwen-Image is under a
> **non-commercial** license (see the table below). That default is a placeholder: it will switch to a
> commercially usable model once the model comparison picks one (see [docs/ROADMAP.md](docs/ROADMAP.md)). If you
> plan to sell your game, change `still` and `edit` in `[models]` now.

## Models and licenses

DepthDriver never ships model weights. You download them yourself and **you must check each license for your
use**. Summary as of December 2026; the linked page is what counts.

| Model | Used for | License | Watch out for |
|---|---|---|---|
| [Qwen-Image 2.1](https://huggingface.co/Qwen/Qwen-Image-2.1) | pictures, edits (starter default) | Qwen Research License | **Non-commercial.** Commercial use needs permission from Qwen. Pick another still/edit model in `[models]` for a commercial game. |
| [FLUX.2 klein base 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-base-4B) | pictures from several references | Apache-2.0 | |
| [Z-Image Turbo](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo) | fast pictures | Apache-2.0 | |
| [Krea 2 Turbo](https://huggingface.co/krea/Krea-2-Turbo) | pictures | Krea 2 Community License | Revenue limit, naming and attribution rules; gated download. |
| [Qwen3-VL 8B](https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct) | picture checks | Apache-2.0 | |
| [Hunyuan3D 2.1](https://huggingface.co/tencent/Hunyuan3D-2.1) | 3D from a picture | Tencent Hunyuan Community License | Not licensed in the EU, UK or South Korea; user-count limit. |
| [Hunyuan3D 2.0](https://huggingface.co/tencent/Hunyuan3D-2) | 3D from several views | Tencent Hunyuan Community License | Same as above. |
| [Pixal3D](https://huggingface.co/TencentARC/Pixal3D) | 3D from several views | MIT | Check the licenses of the parts it loads (DINOv3, TRELLIS.2). |
| [TRELLIS.2](https://huggingface.co/microsoft/TRELLIS.2-4B) | 3D | MIT | |
| [Hi3DGen](https://huggingface.co/Stable-X/trellis-normal-v0-1) | 3D detail pass | MIT | |
| [Direct3D-V3](https://github.com/DreamTechAI) | 3D detail pass | MIT | Its DINOv3 encoder is under the DINOv3 License ("Built with DINOv3" attribution). |
| [Wan 2.2 TI2V 5B](https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B) | short clips | Apache-2.0 | |
| [Stable Audio 3](https://huggingface.co/stabilityai) | sounds | Stability AI Community License | Free under a revenue limit; commercial use needs registration. |

## Contribute

**Help us get there faster.** The sooner the roadmap is done, the sooner anyone can make their game's art at home,
on their own GPU, from their phone, without paying for tokens or subscriptions. DepthDriver grows by
contribution: **subject types**, reusable **bricks** (step building blocks), **workflows**,
**nodes**, and **art style packs** combine into routes for more and more kinds of games. The best contributions
are concrete:

- **Run a profile on your card** and send the peaks ([hardware profile issue](https://github.com/ViraXVespa/DepthDriver/issues/new?template=hardware-profile.yml)),
  or share a [benchmark result or setup recommendation](https://github.com/ViraXVespa/DepthDriver/issues/new?template=benchmark.yml).
- **Save a workflow** from ComfyUI that follows [the contract](docs/WORKFLOWS.md) ([new workflow or model](https://github.com/ViraXVespa/DepthDriver/issues/new?template=workflow.yml)).
- **Share an art style** as a [style pack proposal](https://github.com/ViraXVespa/DepthDriver/issues/new?template=style-pack.yml).
- **Pick a [good first issue](https://github.com/ViraXVespa/DepthDriver/labels/good%20first%20issue).**
- **Improve the studio** in plain JavaScript (no build step) and check it with the phone-size e2e run.

One rule above all: **workflow-first.** Anything that makes pixels, meshes, audio or video is a saved ComfyUI
workflow; Python only fills its `DD:*` inputs and does the non-generative work around it. Start with
[CONTRIBUTING.md](CONTRIBUTING.md). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md); report security
problems as described in [SECURITY.md](SECURITY.md).

## License

DepthDriver is Apache-2.0. See [LICENSE](LICENSE). Models you download keep their own licenses (table above).
