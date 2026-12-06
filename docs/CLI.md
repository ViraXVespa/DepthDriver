# Command reference

Every `dd` command, one line each. The quick start in the README shows the first five.

| Command | What it does |
|---|---|
| `dd init` | set up a game: config, starter types, host file |
| `dd check` | validate the game's config, types, recipes and lists (offline) |
| `dd doctor` | check this machine and the game; runs nothing |
| `dd profiles` | list the hardware profiles and what each runs (`--check` validates them) |
| `dd studio` | start the phone studio (`--simulate` for practice mode) |
| `dd build-list` | rewrite the game's `depthdriver/BUILD.md` (`--check` for CI) |
| `dd status` | list the game's Working / Broken marks and notes |
| `dd img` | image tools: crop, stack, compare, key, palette, review filters, OCR, Wang tile masks, ... (`dd img --help`; OpenCV checks need `pip install "depthdriver[cv]"`, `ocr` needs Tesseract) |
| `dd clip` | clip tools: trim, join, captions, before/after wipe, X-sized export (needs ffmpeg; `dd clip --help`) |
| `dd mesh` | `dd mesh check model.glb`: is the 3D model one body? |
| `dd ops` | the tools as named pipeline steps (ops): list, run, chain, filter presets for model reviews (`dd ops --help`) |

Config reference: [CONFIG.md](CONFIG.md). Architecture: [ARCHITECTURE.md](ARCHITECTURE.md).
