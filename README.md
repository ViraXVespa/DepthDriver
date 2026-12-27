<h1 align="center">DepthDriver</h1>

<p align="center">Add <b>Depth</b> to AI media production with an operations layer that <b>Drives</b> it: subjects with memory, tools your agent calls directly, and a human who stays in charge.</p>
<p align="center"><sub>Depth means rich, connected subject data; Driver means the layer that carries it from first concept to finished work.</sub></p>

<p align="center"><b><!-- claim: readme-lead --> Your agent does the work. You approve it. DepthDriver keeps it consistent.</b><br>
An agent-native operations layer for media production: <!-- claim: readme-subjects --> one record per subject carrying its features,
style lock and references, an imaging toolkit your agent calls directly instead of improvising scripts,
validation that checks the work, and a plain-words studio where a human reviews and approves what ships.</p>

<p align="center"><b><!-- claim: readme-two-media --> Proved in production, in two media.</b> Games are the flagship vertical — a full
<!-- claim: readme-godot-pipeline --> subject-to-export pipeline, proved end to end for Godot — and video is the second: the same subject
records and imaging operations <!-- claim: readme-video-today --> are carrying real video production today. The pipeline
takes its work by two routes. <!-- claim: readme-generation-agent-route --> Your agent can drive it with its own
tools — that route is proved, in daily production. Or DepthDriver's local AI can generate on your own GPU, through
saved workflows: built in, and <!-- claim: readme-generation-arriving --> its results are the arriving proof, not the premise.</p>

<p align="center"><b><!-- claim: readme-tells-you --> And it tells you what's broken.</b> Every model and workflow is marked Working, Broken or
Untested, and after each run the studio asks "Did that work?" — when something fails, DepthDriver says so,
in plain words, instead of failing quietly.</p>

<p align="center"><b>📱 Built for non-technical people first.</b> <!-- claim: readme-phone-first --> The studio is phone-first and speaks plain words:
no nodes, no terminals, no file names on screen. If you can review photos on your phone, you can run it.</p>

<p align="center"><b>Try it now: <a href="https://viraxvespa.github.io/DepthDriver/demo/">live studio demo</a></b> —
<!-- claim: readme-demo --> the real studio in practice mode over a made-up game, nothing to install.</p>

<p align="center"><b>Browse the showroom: <a href="https://viraxvespa.github.io/DepthDriver/showcase/">the feature showcase</a></b> —
what DepthDriver does, organised by the problem it solves, <!-- claim: readme-showroom --> every feature with its proof status in plain words.</p>

<p align="center"><b>The index: <a href="docs/INDEX.md">every command, feature, and MCP tool</a></b> —
<!-- claim: readme-index --> generated from the tool, so the list cannot drift from what it actually does.</p>

<p align="center"><b>Start with the concepts: <a href="docs/what-is-depthdriver.md">What is DepthDriver?</a></b> —
what it is and why it is; then <a href="docs/how-it-works.md">How does DepthDriver work?</a> — its systems at a glance.</p>

<p align="center">
  <a href="https://github.com/ViraXVespa/DepthDriver/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/ViraXVespa/DepthDriver/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/license-Apache--2.0-blue.svg"></a>
  <a href="pyproject.toml"><img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-blue.svg"></a>
  <a href="ROADMAP.md"><img alt="Roadmap" src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/ViraXVespa/DepthDriver/main/roadmap-badge.json"></a>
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
    <td align="center"><sub>Home: what needs you</sub></td>
    <td align="center"><sub>Pictures waiting on a step</sub></td>
    <td align="center"><sub>"Did that work?"</sub></td>
    <td align="center"><sub>The Build list</sub></td>
  </tr>
</table>

<sub>Screenshots: the studio in practice mode on a made-up game, "Lantern Hollow", at phone size. Practice mode
draws placeholder figures; no model made these pictures. Retake them with `python tools/readme_shots.py`.</sub>

> **Where it stands:** the initial roadmap is **complete — <!-- claim: readme-roadmap-done --> 129 of 129 pieces of work done** (2026-12-08;
> its frozen record is [docs/ROADMAP-0.2.0.md](docs/ROADMAP-0.2.0.md)), and the current line's
> [roadmap](#roadmap) is generated from its source so it cannot drift from the plan. The
> studio, practice mode, the subject store with approval gates, hardware profiles, Working / Broken marks
> with the Build list, and the signal-chain data model all work today — that operations layer is the
> proved part, and none of it is a claim on faith: a **124-case smoke suite** — 82 of its cases run
> <!-- claim: readme-smoke-suite --> against a real ComfyUI and 41 run on the CPU alone — exercises the workflows,
> the studio actions and every layout brick end to end on the reference machine, and keeps re-running
> whatever goes stale (see [Proved, not promised](#proved-not-promised)). Generation is
> built on top of that layer, and it runs by the same two routes: an agent driving its own tools through
> the pipeline — the route the production above already runs on — and the local pipeline, where pictures,
> edits, 3D models, tiles, animation and sound are wired to run on your own GPU through saved ComfyUI
> workflows, and finished work exports to the game. Putting the local pipeline through a full production
> generation phase is the current work (the generation milestone in
> the [roadmap](#roadmap) below) — <!-- claim: readme-generation-not-demonstrated --> until it lands, the local route's generation results are not claimed as demonstrated.
> The next version's roadmap — the current line, chunk by chunk — is [below](#roadmap).

## What it is

A **subject** is an outline of everything one thing in your game needs: its features (what it is, its fields,
stats and behaviour notes) and its assets (pictures, a 3D model, clips, sounds). Subjects are linked to each other
(this outfit is worn by that character, this enemy drops that item) so the things in your game can interact.
DepthDriver walks each subject through the steps your game defines, in a chain of stages (idea, shape, extras,
make, finish). Every picture, mesh, clip or sound comes from a **saved ComfyUI workflow** you can open and change
by hand; DepthDriver fills its inputs, queues it, and tidies the result. A step can ask for a **spread of
variants in one go** — every variant is judged, the best is approved, and the rest stay on the step as options
for later. You and your teammates approve or reject each result from a phone on the same Wi-Fi. After every run the studio asks "Did that work?", and the answer lands
in a Build list in your game repo, so everyone knows which models and workflows are trusted, which are broken,
and which nobody has tried.

No paid APIs, no cloud, no weights in the repo. Your GPU, your models, your game's rules. **Any art style:** pixel
art is one example (it is the look of the game DepthDriver grew out of), not an assumption.

How a subject flows through the pipeline is diagrammed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#diagrams).

## Why does it exist?

After months of working with token quotas and subscriptions to make art for a game on a limited budget, there was
no public tool that reliably covered the whole job — subjects, style, approvals and export — on local hardware.
So DepthDriver is being built to be that tool: one pipeline that carries a subject from a description on your
phone to game-ready assets, on your own GPU. More background is on the repo
[wiki](https://github.com/ViraXVespa/DepthDriver/wiki).

## Quick start

```
git clone https://github.com/ViraXVespa/DepthDriver
cd DepthDriver
pip install -e ".[studio]"      # gives you the `dd` command and the studio (or: pip install -r requirements.txt; python dd.py)

cd path/to/your-game
dd init --name "My Game"         # depthdriver.toml, depthdriver/ with the starter types, a host file template
dd setup                         # this machine: poll the GPU, pick its hardware profile, download its models
dd check                         # validates the config offline
dd doctor                        # this machine: ComfyUI, models, Blender, GPU, hardware profile, port
dd studio --simulate             # practice mode: open the printed address on your phone
```

No GPU and no ComfyUI needed for practice mode. `dd setup` needs ComfyUI installed (it never installs it)
and downloads the model files your hardware profile picks, flagging license-gated models before touching
them — the whole flow is in [docs/SETUP.md](docs/SETUP.md). `dd init` never overwrites files; pick starter types with
`--types character,item,area`. As a submodule: `git submodule add https://github.com/ViraXVespa/DepthDriver
tools/depthdriver`, then `python tools/depthdriver/dd.py ...` from the game repo.

Already have a Godot 4 project and just want to watch the whole loop — store, studio, export, art on a stage
in your own engine — before committing to anything? `dd godot trial --into <your Godot project>` builds a
small, complete DepthDriver setup inside one folder of your project; deleting the folder removes it
completely ([docs/TRIAL.md](docs/TRIAL.md)).

Full command reference: [docs/CLI.md](docs/CLI.md).

References: commands in [docs/CLI.md](docs/CLI.md), config in [docs/CONFIG.md](docs/CONFIG.md), architecture in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), models in [docs/MODELS.md](docs/MODELS.md), and the operational
lessons learned running it in [docs/field-notes/](docs/field-notes/README.md).

## The questions it answers

### "How do I get consistent art for my whole game from local models?"

Every game has a **style lock** in its `depthdriver.toml`: a prompt, an avoid-list, reference pictures and an
optional palette that go in front of every prompt, with per-type additions (`[style.types.enemy]`). The starter
lock is neutral; you describe your own look. How it is composed and checked:
[docs/CONFIG.md](docs/CONFIG.md#the-style-lock).

### "How do I go from a description to an animated, game-ready sprite or 3D model without paid APIs?"

A subject type is a list of steps. Each step's actions call saved ComfyUI workflows on your own GPU — pictures,
mesh, refine, rig and render, clips — with Python only for the non-generative parts. Animation renders its
posed clay under a raking light with shadows, so a walk cycle actually reads as movement from the front
instead of a flat silhouette. Which model runs each
step: [docs/MODELS.md](docs/MODELS.md#what-runs-where); how they fit together:
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#diagrams).

- **Today:** `dd init` gives you the starter types with their steps, fields and gates. Practice mode walks any
  of them end to end with placeholder results. Real mode is built to run the same steps on your GPU, with
  **Send to the game** delivering the approved results — the production generation phase that proves real
  mode at scale is the work in progress on the [roadmap](#roadmap), so <!-- claim: readme-real-mode-arriving --> real-mode generation output is
  arriving, not yet demonstrated.

### "How do I keep my game's art style locked across hundreds of assets?"

The style lives in one place, in your game repo, and every subject of a type walks the same steps with the same
recipes. Approved pictures are copied next to the subject's record (`depthdriver/subjects/<type>/<id>/`) and
travel with the repo. Coverage shows which of the slots your game already uses have been sent from DepthDriver.
Automatic picture checks (a vision-language model, Qwen3-VL) run against the game's rules on the results.
The consistency route is built into the subject system: a character's approved portrait feeds the group
picture, and a working configuration — with its limits — was recorded from early live runs. Cast-wide
<!-- claim: readme-consistency-arriving --> consistency at production scale is part of the generation phase now in progress, not a finished claim.

### "Can I run this on my 16 GB GPU?"

Yes: **<!-- claim: readme-baseline --> 16 GB is the official baseline**, and the numbers are measured, not guessed. DepthDriver keeps one model family
on the GPU at a time, text encoders on the CPU, and never runs two GPU jobs at once.

Pick a **hardware profile** (`profiles/8gb.toml`, `12gb`, `16gb`, `24gb`) in your host file. `dd profiles` lists
what each one runs, `dd doctor` says how every model your game uses fits this PC, and the studio marks every
setup *Fits*, *Tight*, *Heavy*, or *Too big*. The 8, 12 and 24 GB profiles are **community setup recommendations**:
plausible picks from the 16 GB measurements, <!-- claim: readme-community-profiles --> untested, waiting for someone with that card. Details and estimates:
[docs/VRAM.md](docs/VRAM.md).

### "How do non-artists or teammates review and approve assets from a phone?"

`dd studio` serves a phone-first web app on your network (optional PIN). Home shows what **needs your OK**; each
picture gets Approve, Reject or Regenerate, plus which side it shows. Steps stay locked until the one before is
approved, so nothing half-finished reaches the game. Practice mode (`--simulate`) has its own store, so anyone can
learn the studio without touching real work; in real mode every button, Regenerate included, runs for real.

### "How do I know which models and workflows actually work?"

Every workflow (each model choice is its own row) and every action on a step is **Working**, **Broken** or
**Untested**, with notes. After a run the studio asks "Did that work?". Answers go into the game's marks,
held in the game's store (files or SQLite — the store is configurable per game, SQLite by default), and the studio rewrites `depthdriver/BUILD.md`: Broken first, then Untested, then what
is not built yet. `dd build-list --check` keeps it honest in your game's CI.

### "Working is one thing — how do I know which setup is *best* for a job?"

`dd bench` runs a fixed suite — the same asks the smoke tests use, so the two can never drift apart — against
the model setups you name, repeats every task with fixed seeds, scores each setup on the same measures, and
keeps **every** result picture, so two setups' attempts at the same task can be compared side by side in the
studio's gallery. Choose from numbers instead of vibes: [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

### "Can my agent drive it, not just me?"

Yes. `dd mcp` <!-- claim: readme-mcp --> runs a local MCP server (over 100 tools, read-only unless you pass `--write`): game data,
catalogs, the roadmap, Working / Broken status, smoke coverage, Verify, feedback, and the full `dd img`
toolkit — the same surface the studio uses, so an agent works through the pipeline instead of around it.
The design: [docs/design/mcp-server.md](docs/design/mcp-server.md).

The flow from a run to the Build list is diagrammed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#diagrams).

## Proved, not promised

What is proved today is the operations layer and the machinery around generation — exercised end to end,
on the reference 16 GB machine, by machinery that runs whether or not anyone is watching:

- <!-- claim: proved-smoke --> <!-- claim: proved-smoke-breakdown --> **124 smoke cases** — 37 workflows, 60 actions, 26 op cases covering all six layout bricks plus
  marching squares, and 1 command case. Of the 124, 82 run real workflows and real studio actions against a
  real ComfyUI, 41 run on the CPU alone (the op and command cases and 14 of the actions; the nightly CI runs
  exactly those), and 1 — the composite case — stands declared skipped. They judge what comes
  back (grids judged cell-for-cell, masks by adherence, sheets against their own packing spec). A background
  watcher re-runs whatever goes stale: [docs/SMOKE.md](docs/SMOKE.md). This proves the machinery works;
  it is not, by itself, a claim about finished generated content.
- <!-- claim: proved-animation --> **Animation that reads — a measured prototype result:** the lit-clay render route was measured live
  against its flat predecessor on a prototype run — the finished front walk strip's frame-to-frame change
  rose from 0.17% to 2.70%, and the shading survives the palette snap (15 colours in the finished frames,
  up from 7). The route is built on those numbers; production animation arrives with the generation phase.
- <!-- claim: proved-variants --> **Variant spreads — one early live run:** a single live piece run generated four variants in one pass;
  two drew real pieces, two came back near-empty — and the pick landed on a drawn one, approved on the
  subject like a person's pick. That run shows the spread-and-pick machinery working end to end; it is an
  early result, not a quality claim.
- <!-- claim: proved-tilesets --> **Tilesets with a seam gate:** the seam gate measures tiles for seams and the export path carries them
  into the game; the marching-squares op case proves all sixteen tile masks, each exactly once. Generating
  tilesets at production scale is part of the arriving generation phase.
- <!-- claim: proved-dialogue --> **Dialogue that exports whole:** branching dialogue is authored as decisions and options — each option
  carrying its own wording — and exports to the game under derived keys, validated by `dd check`
  ([the design](docs/design/dialogue-choices.md)).
- <!-- claim: proved-golden --> **Golden runs:** `dd golden` captures the fixed flows live on the reference PC into a checked-in archive,
  so practice mode's shapes are checked against recorded runs of the real pipeline's machinery
  ([docs/GOLDEN.md](docs/GOLDEN.md)).
- <!-- claim: proved-still-arriving --> **Still arriving:** a full production generation phase — a whole game's content generated end to end on
  this pipeline, judged piece by piece. That phase is the current work (the generation milestone in the
  [roadmap](#roadmap)), and it is the proof the generation claims above are waiting on.

## How the pieces fit

DepthDriver is generic: it ships no game's names, art or prompts (the release check enforces that). Everything
about your game lives in your repo; everything about your machine lives in the host file. DepthDriver can sit in
your game as a git submodule.

How the pieces fit together is diagrammed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#diagrams).

## Core goals

| | Goal | Where it stands |
|---|---|---|
| 📱 | **Non-technical users first.** The phone studio is the main way in: plain words, big buttons, approvals and notes. Technical users get the `dd` command and the files on top, never instead. | **Works today** for the studio; every screen is checked at phone size for plain words and tap size. |
| 🗃️ | **One source of truth for the whole game.** Descriptions, lore, dialog, how things relate (this enemy drops that item, this NPC lives in that area) and the assets themselves, in one place in your repo, so people and agents go smoothly from idea to implementation. | **Works today:** <!-- claim: goals-source-of-truth --> subjects, fields, typed links, approved pictures, marks, lore upload and the data export are in (`dd data`; [the game-data design](docs/design/game-data.md)). |
| 🖥️ | **16 GB of VRAM is the official baseline.** Everything is built, measured and tested on a 16 GB card. Other sizes are community setup recommendations. | **Works today:** the 16 GB profile is measured; 8, 12 and 24 GB profiles ship as community recommendations, untested, contributions wanted. |
| 🧭 | **Grows by contribution.** People add subject types, bricks (reusable step building blocks), workflows, nodes and art style packs; DepthDriver combines them into a route for what you ask for ("an 8-direction character with swappable outfits"). | **Works today:** types, workflows, bricks, style packs and scenario routing are all in and contributable. |
| 📊 | **Benchmarks you can trust.** Test and score model setups for accuracy, speed, VRAM, iterations to approval and style adherence; keep every result picture for side-by-side comparison; set up and run batch tests from the studio. | **Works today:** `dd bench` <!-- claim: goals-bench --> runs the fixed suite with fixed seeds, scores every setup on the same measures, and keeps every result picture for the studio's side-by-side gallery ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). |

## Feature tour

What works today and what each milestone brings — the full tour, with screenshots, lives in
[docs/FEATURES.md](docs/FEATURES.md). The single index of commands, that tour, and the MCP tools
is [docs/INDEX.md](docs/INDEX.md).

## Roadmap

The plan lives in [`design/roadmap.yaml`](design/roadmap.yaml), the single source of truth
(GameRight's roadmap system); the block below and [ROADMAP.md](ROADMAP.md) are generated from it by
`gameright doc roadmap render`, so they cannot drift from the plan. The roadmap is modelled at chunk
level: the work chunks are the items, grouped by the piece of work they break down. The initial
roadmap is complete: **129 of 129** pieces of work done (2026-12-08) — its frozen archive is
[docs/ROADMAP-0.2.0.md](docs/ROADMAP-0.2.0.md). Work that needs hardware beyond the 16 GB baseline is
kept in [docs/FUTURE-WORK.md](docs/FUTURE-WORK.md) until someone with that hardware can do it.

![roadmap](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/ViraXVespa/DepthDriver/main/roadmap-badge.json)

<!-- roadmap:begin -->
**207 of 296 pieces done (70%), and 2 in the holding pen (5 done).**

███████░░░ 70%

- M11 — The second clear: the enlarged smoke set run clean end to end on current code, and the readiness declaration: 34 of 40 done (In Progress)
- M12 — Generation in production, re-scoped: the focused test set first, then the game's content program on the new serving layer: 3 of 17 done (In Progress)
- M13 — The studio rebuilt: the from-scratch interface finished and deployed (slices 3-8): 15 of 15 done (Done)
- M14 — The front door kept current: the README's proved-capabilities account, updated as proof lands: 1 of 1 done (Done)
- M15 — GameRight adopted: the roadmap, protocol, code map, design documentation and changelog on GameRight's machinery: 15 of 15 done (Done)
- M16 — The serving layer moved: the studio on FastAPI + uvicorn, migrated slice by slice: 4 of 4 done (Done)
- M17 — The studio front-end rebuilt: a full SPA, landed surface by surface: 32 of 38 done (In Progress)
- M18 — The contest findings: the agent-surface and data-model gaps the contest stress test surfaced, closed: 8 of 12 done (In Progress)
- M19 — The refs system: planned ref trees and pools, scenario rules, generated gap fills: 7 of 8 done (In Progress)
- M20 — Stream exclusion: named datastreams a consumer can switch off at the store: 3 of 4 done (In Progress)
- M21 — The relation model completed: vocabulary, prop grammar, and queryable links: 2 of 5 done (In Progress)
- M22 — The MT test set: the game's own characters in the game's art style, generated through DD and standing in the game: 0 of 3 done (Audited)
- M23 — The VL tuning line: every judging surface tuned against known-verdict material and passing its stated bar before its verdicts count: 7 of 9 done (In Progress)
- M24 — Mesh judging: the mesh surface’s corpus and bar, and the verdicts held on them re-earned: 4 of 8 done (In Progress)
- M25 — The door/job organization: the ground-up reassessment’s DepthDriver carries — the address restored, the blocked set disposed: 15 of 18 done (In Progress)
- M26 — House tooling and CI: the tree’s own machinery, checks and records kept true: 13 of 21 done (In Progress)
- M27 — Queue and watcher machinery: the laptop queue, the self-feeding feeder and the smoke watcher’s standing machinery: 5 of 6 done (In Progress)
- M28 — Drivers, imaging and generation wiring: the generation routes and image machinery the studio drives: 18 of 27 done (In Progress)
- M29 — The core store, game data and export: the subject store and what a game takes out of it: 5 of 11 done (In Progress)
- M30 — Project use and de-gaming: DepthDriver worked on real projects, its game-shaped assumptions named and lifted: 11 of 13 done (In Progress)
- M31 — Clip, film and media workflows: the assembled-media surfaces — clips, film and the contest-era production line: 3 of 11 done (In Progress)
- M32 — The B17 marketing sets: the front door and the marketing surfaces the rework named: 0 of 7 done (Audited)
- M33 — The banned-word scrub: the house’s accounting word family out of the tree, in her replacement vocabulary: 2 of 2 done (Done)
- M34 — The agentic loop: whole games built by an outside agent against DepthDriver, friction filed in the act: 0 of 1 done (Audited)
- Holding pen — 2 open (5 done), not yet assigned to a milestone

Full roadmap: [ROADMAP.md](ROADMAP.md)
<!-- roadmap:end -->

## Hardware notes

- **Practice mode:** any machine with Python 3.11+ and a browser.
- **Real runs:** an NVIDIA GPU, [ComfyUI](https://github.com/comfyanonymous/ComfyUI) with the custom
  nodes each workflow lists, the model files you choose to download, and Blender for the 3D steps.
- **16 GB is the official baseline:** everything in the catalog with a known size fits, Qwen3-VL and Direct3D-V3
  tightly, and the full-size Qwen Image within a few hundred MiB of the limit; Wan 2.2 14B does not fit.
- **8, 12, 24 GB are community setup recommendations:** they ship untested. If you have one of these cards, your
  numbers are the most useful contribution there is (see [CONTRIBUTING.md](CONTRIBUTING.md#add-a-hardware-profile),
  or send a [benchmark result](https://github.com/ViraXVespa/DepthDriver/issues/new?template=benchmark.yml)).
- 32 GB of system RAM is assumed, since text encoders live on the CPU.

## The studio on your network

The studio listens on all addresses (port 8189) so a phone on the same Wi-Fi can open it. On a shared network
set a PIN in the host file (`[studio] pin = "..."`, or `--pin`, or `DD_STUDIO_PIN`); phones enter it once.
For this PC only, use `--host 127.0.0.1`. Put your name in `[me] name` so your marks and notes carry it.

> **Starter model note.** The starter config picks **FLUX.2 klein base 4B** (fp8) for pictures and edits:
> Apache-2.0, so a game built on the default can be sold. It was picked on 2026-12-07 from a measured
> comparison of the four candidates (Qwen-Image 2.1, FLUX.2 klein 4B, Z-Image Turbo, SDXL) on the
> reference 16 GB machine — about 17 s a picture at an 8.73 GB peak, with quality matching the best of
> them. **Qwen-Image 2.1** stays in the catalog as a pick (it follows prompts and reference pictures
> best) but is under a **non-commercial** license (see [docs/MODELS.md](docs/MODELS.md)), so it is no
> longer the default. Games already on Qwen-Image keep their own choice.

## Models and licenses

DepthDriver never ships model weights. You download them yourself and **you must check each license for your
use**. The table — what each model is used for, its license, and what to watch out for — lives in
[docs/MODELS.md](docs/MODELS.md).

## Contribute

**Help us get there faster.** The goal is a finished, open-source art studio for game makers that runs entirely
on your own GPU. No tokens to buy, no subscriptions, no cloud. Describe a character on your phone from the comfort
of your bed, approve the pictures, the 3D model and the animation with your thumb, and find it in your game when
you sit back down. Every milestone gets closer, and **every contributor makes it arrive sooner**:

- 🟢 **New here?** Grab a [good first issue](https://github.com/ViraXVespa/DepthDriver/labels/good%20first%20issue):
  small, real tasks straight from the roadmap.
- 🖥️ **Have a GPU?** Your VRAM numbers turn the 8, 12 and 24 GB community setups into tested ones.
- 🎨 **Have a style or a workflow that works?** Share it and every game can use it.
- 🗺️ **Want the big picture?** The [roadmap](ROADMAP.md) shows the current line's state, chunk by
  chunk; [future work](docs/FUTURE-WORK.md) lists what is waiting on hardware or a design.

Start with [CONTRIBUTING.md](CONTRIBUTING.md).

### Contribute with your agent

**Send this message to your agent or bot to contribute right now:**

```text
Read https://raw.githubusercontent.com/ViraXVespa/DepthDriver/refs/heads/main/docs/AGENT-START.md and follow it. 
```

That simple prompt should be all you need to get your agent helping out immediately!

DepthDriver grows by contribution: **subject types**, reusable **bricks** (step building blocks), **workflows**,
**nodes**, and **art style packs** combine into routes for more and more kinds of games.

One rule above all: **workflow-first.** Anything that makes pixels, meshes, audio or video is a saved ComfyUI
workflow; Python only fills its `DD:*` inputs and does the non-generative work around it. Start with
[CONTRIBUTING.md](CONTRIBUTING.md). Please follow the [Code of Conduct](CODE_OF_CONDUCT.md); report security
problems as described in [SECURITY.md](SECURITY.md).

## The family

DepthDriver is one of three projects developed in tandem:

- **[WhatDwellsBelow](https://github.com/ViraXVespa/WhatDwellsBelow)** — the game DepthDriver builds <!-- release-check: allow -->
  content for; play it on [itch.io](https://viraxvespa.itch.io/wdb). <!-- release-check: allow -->
- **[GameRight](https://github.com/ViraXVespa/GameRight)** — the portable agent coding harness both
  projects are built with.

All three are being built with AI agents, in the open — that story is a thread running through them,
and the other repos are where to watch it happen.

## License

DepthDriver is Apache-2.0. See [LICENSE](LICENSE). Models you download keep their own licenses ([docs/MODELS.md](docs/MODELS.md)).
