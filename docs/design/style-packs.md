# Art style packs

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

- **The `pixel` action** ("Turn into pixel art") is in 12 of the 13 starter types. The first draft proposed
  renaming it to a generic `finish` action. **Withdrawn after Vira's answer:** finishing is a *stage* of a
  subject's chain and pixelating is a *step* that can sit at several places in it. See signal-chain.md §7.3 for what
  `pixel` becomes and what happens to mark keys.
- **Studio previews use `image-rendering: pixelated`** (thumbnails, the big picture, compare; `studio.css`):
  right for pixel art, blocky for painted art. Should follow the pack's `preview` (question 33, recommendation
  taken: follow the pack, smooth when no pack; it changes how the reference game's studio looks unless its config
  says `preview = crisp`).
- **Export defaults** in code (`depthdriver/config/load.py`: `canvas_px` 128, `source_px` 256,
  `pixels_per_metre` 128) and the starter config are pixel-art sized. **PENDING (question 34):** they stay as they
  are. Vira will test sizes in the reference game once the studio is running and decide then; no neutral larger
  defaults (such as 512/1024) are locked in. The pack's `sizes` still lets a game override them.
- **Field presets** (`depthdriver/catalog/fields.yaml`) describe tiles as "128 pixels per metre by default".
- **Practice mode**'s fake `pixel` job says "Shrink to N and keep the palette"; follows whatever `pixel` becomes
  in signal-chain.md.
