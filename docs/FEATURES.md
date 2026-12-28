# Feature tour

What works today and what is still planned. Milestone-by-milestone state lives in the
[roadmap](ROADMAP.md), which is generated from the catalogs; this page only says whether a
feature itself is in.

| | Feature | State |
|---|---|---|
| 🌐 | <!-- claim: features-live-demo --> Live demo on GitHub Pages: the studio in practice mode, in your browser | works |
| 📱 | <!-- claim: features-phone-studio --> Phone-first studio on your network, optional PIN | works |
| 🧪 | <!-- claim: features-practice-mode --> Practice mode: the whole studio with placeholder results, separate store | works |
| 🧩 | <!-- claim: features-subject-types --> Your own subject types: steps, fields, lists, gates, per-step recipes | works |
| ✅ | <!-- claim: features-approvals --> Approvals with gates: a step opens only when the one before is approved | works |
| 🗂️ | <!-- claim: features-subject-store --> Subject store in your repo; approved pictures travel with it | works |
| 🛡️ | <!-- claim: features-protect-list --> Protect list: actions the studio refuses on a subject you never want regenerated | works |
| 🏷️ | <!-- claim: features-marks --> Working / Broken marks, notes, "Did that work?" | works |
| 📋 | <!-- claim: features-build-list --> Build list in the game repo, with a CI staleness check | works |
| 🛠️ | <!-- claim: features-img-tools --> Built-in image tools (`dd img`): crop, trim, stack, sheets, diff and heat maps (pictures or whole folders), source/target overlay and overlap, chroma key for any colour, palette snap, seamless tiles, Wang tile masks, edge and outline filters for model reviews, OCR readability check; JSON output for agents ([TOOLS.md](TOOLS.md)) | works |
| 🎞️ | <!-- claim: features-clip-tools --> Clip tools (`dd clip`, optional ffmpeg): trim, join, captions, before/after wipe, X-sized export; 3D model one-body check (`dd mesh`) | works |
| 🧱 | <!-- claim: features-ops --> Ops: the tools as named pipeline steps; recipes can run an `ops` chain and prepare filtered views for a vision-language review; third-party ops are off by default | works |
| 🖥️ | <!-- claim: features-hardware-profiles --> Hardware profiles: 16 GB official baseline, 8 / 12 / 24 GB community recommendations and a measured 6 GB macOS profile; build your own in the studio's Hardware page, with license-gated models flagged before any download | works (16 GB measured; others untested) |
| 🎨 | <!-- claim: features-style-lock --> Style lock composed into every run, model picker | works |
| 🔍 | <!-- claim: features-picture-checks --> Picture checks and auto-tune (Qwen3-VL) | works |
| 🧊 | <!-- claim: features-3d --> 3D from pictures, refine, proportion checks, viewer | works |
| 🧱 | <!-- claim: features-tiles --> Seamless tiles and Wang tilesets | works |
| 🏃 | <!-- claim: features-animation --> Rigging, animation, 2D frames, image-to-video | works |
| 📥 | <!-- claim: features-ingest --> Bring in art you already have: slice a sprite sheet into frames (or one picture), provenance recorded, reviewed and approved like made art (`dd ingest` or the studio) | works |
| 🔊 | <!-- claim: features-sound-export --> Sound, Godot export, Preview | works: Preview shows before/after, and a preview run packs the change into a copy of the game, runs it, and films it |
| 🗃️ | <!-- claim: features-source-of-truth --> One source of truth: lore, dialog, typed links between things, export into the game | works |
| 📊 | <!-- claim: features-benchmarks --> Benchmarks: scored model setups, side-by-side gallery, batch runs from the studio | works |
| 🎨 | <!-- claim: features-style-packs --> Art style packs: two packs ship (pixel art and flat finish); the format is contributable | works |
| 🧭 | <!-- claim: features-scenario-routing --> Scenario routing: combine contributed types, bricks and workflows for what you ask for | works |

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
