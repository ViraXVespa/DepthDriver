# Feature tour

What works today and what each milestone brings. States: works, or the milestone that brings it.

| | Feature | State |
|---|---|---|
| 🌐 | Live demo on GitHub Pages: the studio in practice mode, in your browser | works |
| 📱 | Phone-first studio on your network, optional PIN | works |
| 🧪 | Practice mode: the whole studio with placeholder results, separate store | works |
| 🧩 | Your own subject types: steps, fields, lists, gates, per-step recipes | works |
| ✅ | Approvals with gates: a step opens only when the one before is approved | works |
| 🗂️ | Subject store in your repo; approved pictures travel with it | works |
| 🛡️ | Protect list: actions the studio refuses on a subject you never want regenerated | works |
| 🏷️ | Working / Broken / Untested marks, notes, "Did that work?" | works |
| 📋 | Build list in the game repo, with a CI staleness check | works |
| 🛠️ | Built-in image tools (`dd img`): crop, trim, stack, sheets, diff and heat maps (pictures or whole folders), source/target overlay and overlap, chroma key for any colour, palette snap, seamless tiles, Wang tile masks, edge and outline filters for model reviews, OCR readability check; JSON output for agents ([TOOLS.md](TOOLS.md)) | works |
| 🎞️ | Clip tools (`dd clip`, optional ffmpeg): trim, join, captions, before/after wipe, X-sized export; 3D model one-body check (`dd mesh`) | works |
| 🧱 | Ops: the tools as named pipeline steps; recipes can run an `ops` chain and prepare filtered views for a vision-language review; third-party ops are off by default | works (review wiring comes with M4) |
| 🖥️ | Hardware profiles: 16 GB official baseline, 8 / 12 / 24 GB community recommendations | works (16 GB measured; others untested) |
| 🎨 | Style lock composed into every run, model picker | M3 |
| 🔍 | Picture checks and auto-tune (Qwen3-VL) | M4 |
| 🧊 | 3D from pictures, refine, proportion checks, viewer | M5 |
| 🧱 | Seamless tiles and Wang tilesets | M6 |
| 🏃 | Rigging, animation, 2D frames, image-to-video | M7 |
| 🔊 | Sound, Godot export, Preview | M8 |
| 🗃️ | One source of truth: lore, dialog, typed links between things, export into the game | lore upload works; rest planned |
| 📊 | Benchmarks: scored model setups, side-by-side gallery, batch runs from the studio | planned |
| 🎨 | Art style packs: pixel art, painted, low-poly... as contributable presets | planned |
| 🧭 | Scenario routing: combine contributed types, bricks and workflows for what you ask for | planned |

<table>
  <tr>
    <td><img src="media/steps.png" width="200" alt="A subject's steps: done, needs your OK, locked"></td>
    <td><img src="media/review.png" width="200" alt="Reviewing one picture: Approve, Reject, Regenerate"></td>
    <td><img src="media/this-pc.png" width="200" alt="This PC: the hardware profile and how each model setup fits"></td>
  </tr>
  <tr>
    <td align="center"><sub>Steps open one at a time</sub></td>
    <td align="center"><sub>Approve, reject, regenerate</sub></td>
    <td align="center"><sub>What fits this PC</sub></td>
  </tr>
</table>
