# Art style packs

Status: current plan

Split from `docs/design/part-b.md` on 2026-12-06. Wording is unchanged except cross-references, which now name the doc they point to.

## 6.1 Not pixel-art only

Pixel art is the baseline of the game DepthDriver grew out of, not of DepthDriver. A game's look comes from its
style lock; a **style pack** is a contributable preset the style lock builds on. A pack's default processing is a
**default chain** (signal-chain.md): stages with ordered steps, which a game, a type or one subject may then change. (The
first draft had a `finish:` list and a "finish action"; signal-chain.md replaces both.)

A style lock can also name LoRA connections (`[style].loras`, `{name, strength}`): the name is the LoRA file
name as installed in ComfyUI's `models/loras`, never a path and never the file itself. A workflow that takes
`DD:lora` (and `DD:lora_strength`) uses the lock's first LoRA; the rest are dropped, and a setup that takes no
LoRA keeps its own saved default. The studio shows selectors near the model picker, and the picture screen's
adjust panel shows the lock's LoRAs. Config and wiring are verifiable in practice mode; real confirmation needs
ComfyUI plus the LoRA files on the person's own PC (the Verify screen lists the LoRA-taking workflows for that).

```yaml
# styles/pixel-art/style.yaml
schema: dd.style/1
id: pixel-art
version: 1.0.0
label: Pixel art
prompt: "Pixel art, readable at {canvas_px} pixels, flat colors, dark outline."
negative: "blur, gradient shading, antialiasing, photo"
refs: []                                    # shareable reference pictures only
chain:                                      # default signal chain (signal-chain.md): stages with default steps
  finish:                                   # the Finish stage; pixelate is a step in it, not an action
    - {step: pixelate, to: canvas_px, method: nearest}
    - {step: palette-snap, palette: from_style_or_game}
sizes: {canvas_px: 128, source_px: 256}     # defaults a game may override
preview: crisp                              # crisp (pixelated upscale) or smooth
suggests: {still: [qwen-int8], edit: [qwen-int8-edit]}   # by kind; profiles still decide fit
```

A game sets `[style] pack = "pixel-art@1"`; its own `prompt`, `negative`, `refs` and `palette` extend or replace
the pack's (the same `mode` rule as `[style.types.*]`). Other packs: `painted`, `low-poly-3d` (empty Finish stage,
export a mesh), `ink`, `hd-sprite` (Finish stage: trim and frame only).

## 6.2 Where generic code assumes pixel art (audit, 2026-12-05)

Fixed in Part A (small config defaults):

- The starter style prompt was "Game sprite, readable at 128 pixels, flat colors". It is now neutral ("Game art,
  one clear subject, clean readable silhouette, consistent lighting, no text, no border"), with pixel-art and
  painted examples as comments.
- Starter `[export]` comments said "before the pixel finish"; now "before the finish pass", noting that 128/256
  suit pixel art and should be raised for painted or HD art.
- The character template's palette help said "Colours the pixel finish keeps"; now "Colours the finish pass
  keeps (for example a pixel-art palette)".
- Hardware profiles had a `gen_px = 256` limit. Picture size is an art-style choice, not a hardware one, so it was
  removed; sizes come from the game's `source_px`.

Not fixed (bigger than a config default; questions 32 to 34):

- **The `pixel` action** ("Turn into pixel art") is in every starter type but lore. The first draft proposed
  renaming it to a generic `finish` action. **Withdrawn after Vira's answer:** finishing is a *stage* of a
  subject's chain and pixelating is a *step* that can sit at several places in it. See signal-chain.md §7.3 for what
  `pixel` becomes and what happens to mark keys.
- **Studio previews use `image-rendering: pixelated`** (thumbnails, the big picture, compare; the studio stylesheet):
  right for pixel art, blocky for painted art. **Fixed in PR #62:** previews follow the pack's `preview`
  (crisp packs draw pixels hard, everything else smooth; smooth when no pack), set from the registry on every
  info load.
- **Export defaults** in code (`depthdriver/config/load.py`: `canvas_px` 128, `source_px` 256,
  `pixels_per_metre` 128) and the starter config are pixel-art sized. **PENDING (question 34):** they stay as they
  are. Vira will test sizes in the reference game once the studio is running and decide then; no neutral larger
  defaults (such as 512/1024) are locked in. The pack's `sizes` still lets a game override them.
  (Decided 2026-12-08: the defaults stay 128/256; see design-questions.md question 34 and docs/SIZES.md.)
- **Field presets** (`depthdriver/catalog/fields.yaml`) describe tiles as "128 pixels per metre by default".
- **Practice mode**'s fake `pixel` job says "Shrink to N and keep the palette"; follows whatever `pixel` becomes
  in signal-chain.md.

## 6.3 Shipped (PR #62, 2026-12-06)

The pack format is `dd.style/1` (`schemas/style.schema.json`; `depthdriver/style/packs.py`), the
pixel-art pack ships in `styles/pixel-art/style.yaml`, and the spec item is done. Decisions taken while
implementing:

- **Two tiers, mirroring bricks:** a game's own `depthdriver/styles/<id>/style.yaml` is found first, then
  the shipped `styles/<id>/style.yaml`. A pack file that will not load is listed under `broken` with the
  reason in plain words, and never breaks the list.
- **Reference:** `[style] pack = "pixel-art@1"` — the id, and the major version it accepts (`@1` matches
  `1.0.0` and `1.2.0`); no version takes the first pack with the id. An unknown or malformed reference is
  refused in plain words, at load (`load_game` problems), at pick (`set_pack`), and by `dd check`.
- **Layering:** pack, then game, then type. Prompt and avoid-list join in that order; refs run pack (resolved
  against the pack's folder), game, type; LoRAs are game, then type, then pack (the game's entry wins a
  repeated name); palette is type, then game, then pack. A type in `mode = "replace"` replaces the pack and
  the game below it, per key — only for the keys the type names.
- **Templates:** the pack's prompt and negative fill `{canvas_px}` and `{source_px}` with the game's export
  sizes; a chain step param may name `canvas_px` / `source_px` the same way, and `from_style_or_game` for the
  palette the style lock resolves to. A pack palette that is a file in the pack's folder resolves against
  that folder; a hex list stays as written.
- **Pack sizes are defaults:** `Game.export` merges the pack's `sizes` under the game's own `[export]`; the
  hardcoded 128/256 stay the fallback (question 34, unchanged).
- **Pack chain:** `chain_for` appends the pack's default steps at the end of their stage's run, before the
  export step. Every pack step stands, even when the type already has a step of the same kind or the pack
  names a kind twice: neither step is dropped (Vira's ruling on issue #1905 — an earlier form skipped the
  pack step, treating the type's step as that instance). The overlap is flagged where the pack is chosen
  and in `dd check`, and each step can be switched off on its own. Pack step instance
  ids are `pack:<stage>:<kind>`, numbered (`-2`, `-3`, …) when a pack names a kind again in the same
  stage; the cable check covers them. The `palette-snap` action (M10) is the new
  kind the pack's second finish step needs: it repaints a picture with the style lock's palette, and refuses
  in plain words when there is no palette to snap to. The pixel action's ops already bundle the pack's two
  finish steps as one job.
- **Studio:** the Build page has a Style pack card next to the LoRA card (pick, details, broken packs); the
  pick writes `[style] pack` in real mode and `wip/_sim/pack.json` in practice mode, never the toml. The
  registry carries the pack list and the active pack; `POST /style/pack` answers it; the Pages demo shim
  answers it in memory. Previews follow the pack (§6.2, fixed).
- **MCP:** `pack` (one pack by reference), `packs` (the list, paged), `set_pack` (needs `--write`).
- **Validation:** the active pack's semantic problems (unknown stage or step kind, suggested workflow that
  does not exist, missing reference picture, bad size) are game problems at load; every broken pack file is
  reported by `dd check`.

Follow-ups (not this PR): pack steps in `flow.plan` and the subject step list — `plan`'s sequential gating
would treat a never-"done" pack step as blocking everything after it, so the pack's chain is visible on the
Build pack card and in `dd check` only — plus subject edits naming pack steps (needs the insert-a-step work);
marking the pack's suggested setups in the model picker.
