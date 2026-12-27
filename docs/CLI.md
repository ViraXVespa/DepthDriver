# Command reference

Every `dd` command, one line each. The table is generated from the command parser
(`python tools/cli_doc.py --write`); the PR checks fail when it is stale, so what is
here is what the installed `dd` actually offers. The quick start in the README shows
the first five. Subcommands (`dd data …`, `dd smoke …`, `dd img …`) are listed by each
command's own `--help`; the bigger ones have feature docs too
([STORAGE.md](STORAGE.md) for `dd data`, [SMOKE.md](SMOKE.md) for `dd smoke`).

`dd` is the entry point: the installed `dd` command, or `python dd.py` from a checkout
(`python tools/depthdriver/dd.py` when DepthDriver is a submodule of the game). When `dd`
is not on PATH — usual on Windows, where the installer puts `dd.exe` in a Scripts folder —
`python -m depthdriver` is that same entry, and it runs from the game's own folder. The
game's content tree is also named `depthdriver/` and is not this package; the entry point
loads the installed package anyway (issue #1867). The same goes for a
`python -m depthdriver.<module>` form run from that folder, such as
`python -m depthdriver.comfy.variants`.

| Command | What it does |
|---|---|
| `dd init` | set up a project: depthdriver.toml, starter types, and a generated starter scenario per type |
| `dd check` | validate the project's config, types, recipes and lists (offline) |
| `dd doctor` | check this machine and the project; runs nothing |
| `dd migrate` | upgrade the project's versioned documents through the migration registry (list them first with --dry-run), move pre-unification marks into the store, move old marks to their new homes, remove mirrored link copies and rewrite map-shaped lists as key arrays |
| `dd types-drift` | measure the game's type copies against the shipped starter template, with the game's divergence record read beside it: every template declaration a copy does not carry, named; a declaration the record grounds on a consumers read's citation named as the game's own ground; exits 1 when a carried copy has drifted (read only) |
| `dd profiles` | list the hardware profiles and what each one runs |
| `dd studio` | start the phone studio |
| `dd build-list` | write the project's depthdriver/BUILD.md |
| `dd skills` | write the game's depthdriver/SKILLS.md — the project-aware agent skills, generated from its setup |
| `dd status` | list the game's Working / Broken marks and notes (read only) |
| `dd run` | run one workflow for a subject step on its route (the local ComfyUI route needs ComfyUI; --dry-run does not; --backend runs it as a job of record) |
| `dd run-answer` | answer an agent-route run's request with the artifacts you made (issue #1808), or with your route's refusal when your tools declined it (issue #2715) |
| `dd keyset` | generate a subject's pose keys as one set against a master key's skeleton (needs ComfyUI) |
| `dd img` | image tools: crop, stack, compare, key, palette, ... (dd img --help) |
| `dd clip` | video clip tools: trim, join, caption, wipe, export (needs ffmpeg) |
| `dd mesh` | 3D model checks (dd mesh --help) |
| `dd ops` | pipeline ops: the image tools as named steps; recipes and reviews use them (dd ops --help) |
| `dd data` | read and write game data: create subjects, facets, tags and typed links |
| `dd mcp` | MCP server for agents: the whole system over one local stdio connection (read-only unless --write) |
| `dd scenarios` | list, show, find and apply scenario routes |
| `dd smoke` | live generation smoke: run the rigging checks against ComfyUI, or print coverage |
| `dd bench` | benchmarks for model setups: run the fixed suite with fixed seeds and score each setup, or print the latest batch's scores |
| `dd sizes` | size-configuration tests for Q34: run the fixed asks at each candidate draw/make pair with fixed seeds and score them, or print the latest batch's decision table |
| `dd golden` | golden live runs: capture the fixed flows live on the reference PC into the checked-in archive, print it, or check practice mode's shapes against it |
| `dd ingest` | bring art made elsewhere into a subject: slice a sprite sheet into frames, in review like made art |
| `dd video` | ingest video as citable source material: frames, transcript, on-screen text |
| `dd audio` | ingest audio as citable source material: measures, transcript, voice |
| `dd glyphs` | controller button glyph sets: list, render, add to a game |
| `dd brand` | brand assets coverage: the declaration, derived lockups, the prove check |
| `dd godot` | set up Godot projects (the portable testbed) |
| `dd setup` | set up this machine: poll the hardware, pick its profile, download its models |
| `dd nodes` | the ComfyUI node packs: what the workflows declare, what the registry pins, what is installed — and installing the pinned revs |
| `dd telemetry` | opt-in anonymous telemetry: status, preview, send, drop or test pending reports |
| `dd version` | print the version |

Flags worth knowing: `dd studio --simulate` is practice mode; `dd studio --status`
reads the studio's liveness (answering? its checkout? its last recorded exit?)
and starts nothing; `dd build-list --check`
and `dd profiles --check` validate without writing (CI runs both). The `dd img`
OpenCV checks need `pip install "depthdriver[cv]"`, and its `ocr` needs the Tesseract
program. The studio's server is an extra too: `dd studio` needs
`pip install "depthdriver[studio]"`, and names that install itself when
the extra is missing.

Config reference: [CONFIG.md](CONFIG.md). Architecture: [ARCHITECTURE.md](ARCHITECTURE.md).
