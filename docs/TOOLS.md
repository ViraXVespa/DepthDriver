# Media tools

DepthDriver ships a small library of **non-generative media tools**: the cutting, stacking, comparing, keying,
filtering and palette steps for pictures (`dd img`), the trim, join, caption and export steps for short clips
(`dd clip`), a check for 3D models (`dd mesh`), and **ops** (`dd ops`): the picture tools as named pipeline steps a
recipe can use. They sit between ComfyUI workflows. Anything that makes pixels, meshes, audio or video is still a
[workflow](WORKFLOWS.md); these tools only measure, cut, stack, filter and clean media that already exists.

- [Pictures: `dd img`](#the-tools) (this page's main part)
- [Clips: `dd clip`](#clips-dd-clip) (needs ffmpeg)
- [3D models: `dd mesh`](#3d-models-dd-mesh)
- [Ops, filter presets and recipes: `dd ops`](#ops-pipeline-steps-made-of-the-tools)

They are built in, so a pipeline step can call them from Python, and every one is also a command:

```
dd img --help                        # every tool, grouped
dd img diff before.png after.png --heatmap what-changed.png
dd img key plate.png                 # remove a flat coloured background; the colour is found on the border
dd img stack body.png coat.png hat.png --out outfit.png
dd img info picture.png --json       # machine-readable output for scripts and agents
```

Nothing here assumes an art style. Sizes, palettes, key colours and edge rules are always parameters (a
[style pack](ROADMAP.md) can supply them later), and no tool defaults to pixel-art settings.

## Install

Pillow and numpy come with DepthDriver. Three things are **optional**; without them everything else works, and a tool
that needs one stops with a plain message that says how to get it (exit code 3, or `"error": "needs_..."` in JSON).

| Optional | Needed by | Get it | JSON error |
|---|---|---|---|
| OpenCV | `find`, `edges`, `sharpness`, `rim`, `key --method staged`, `scale --method keep-interior` | `pip install "depthdriver[cv]"` | `needs_opencv` |
| Tesseract | `dd img ocr` | install the `tesseract` program (`apt install tesseract-ocr`, `brew install tesseract`); `DD_TESSERACT=/path` if it is not on PATH | `needs_tesseract` |
| ffmpeg | every `dd clip` tool | install `ffmpeg` (it brings `ffprobe`); `DD_FFMPEG` and `DD_FFPROBE` point at them if not on PATH | `needs_ffmpeg` |

`key` uses the staged keyer when OpenCV is installed and the simple one when not. `dd doctor` says which of the three
are found. The filters for reviews (below) use only Pillow and numpy, so they give the same pixels on every machine.

## Using a tool

- Pictures in, a short plain result out. Add `--json` for JSON: `{"ok": true, "tool": "diff", ...}`.
- New pictures are written under `./dd-img-out/` as `NAME-TOOL.png`, or where `--out` says. The result lists every
  file written (`"outputs"` in JSON).
- Boxes are `x,y,w,h` in pixels with the origin at the top left. Colours are `#rrggbb`. Sizes are `64` or `64x48`.
- Exit codes (the same for `dd img`, `dd clip`, `dd mesh` and `dd ops`): `0` done, `1` a check failed (a diff over
  `--max-ratio`, text contrast too low, a visible tile seam, a shape overlap under `--min-iou`, a coloured fringe left
  on a cut-out, text that is not readable, a model that is not one body), `2` a bad argument or an unreadable input,
  `3` an optional program or package is missing (OpenCV, Tesseract, ffmpeg).

## The tools

### Look at a picture
| Tool | What it does |
|---|---|
| `info` | size, how much is opaque, content box, margins, dominant colours |
| `probe` | the colour at given pixels |
| `count` | count pixels near a colour (`--near #c86432 --tol 4`) or darker than a limit (`--dark 10`), with their box |
| `spans` | the subject row by row: runs of pixels with their colours, and the overall box |
| `regions` | find the elements on a screen and check layout: off-screen, touching the edge, outside the safe margin, overlaps, near-misses in alignment, gaps |
| `contrast` | WCAG contrast of the text in a box against its background |
| `ocr` | read the text with Tesseract and rate how readable it is: confidence, glyph height (as if the picture were 1080 rows tall, `--ref-height`), contrast, and with `--expect "TEXT"` how well it matches; `--box` reads one region, `--ok-*` set the limits; verdict `ok`, `weak` or `fail` (exit 1 on `fail` or a low `--min-conf`) |
| `gridlines` | a labeled coordinate grid drawn over the picture |

### Cut and fit
| Tool | What it does |
|---|---|
| `crop` | cut out a box, optionally enlarged with exact pixels (`--zoom 4`) |
| `trim` | cut away empty margins (transparent, or a flat background colour), keep `--pad` |
| `pad` | add margins, or place the picture unscaled on a bigger canvas (`--to 128x128`) |
| `fit` | scale the subject to fit a canvas, centred or standing on the bottom edge, with a margin |
| `fit-like` | place a cut-out on a canvas **exactly like a reference picture** (`--like ref.png`, or a recorded `--geometry W,H,L,T,R,B`): the canvas is the reference's size, the body is scaled to the reference's body and lined up by `--v-align` (default bottom) and `--h-align` (default centre). `--grid PITCH[,X,Y]` keeps coarse-grid art on its cells |
| `despeckle` | keep only the largest mass of a cut-out, or clear specks under `--min-area` |
| `flip` | mirror |
| `scale` | resize by size, factor or longest side with a method: `area` (smooth, no fringes), `nearest` (exact pixels), `detail` (keeps thin lines), `keep-interior` (smooth edge, exact inside; OpenCV) |
| `alpha` | apply a `soft`, `crisp` or `hard` edge rule to transparency |

### Colour
| Tool | What it does |
|---|---|
| `palette` | dominant colours and how many colours are used |
| `snap` | repaint every pixel with the nearest colour of a palette (`--palette "#1a1c2c,#5d275d"` or `--palette-file x.hex`), or reduce to N colours (`--quantize 16`) |

### Compare
| Tool | What it does |
|---|---|
| `diff` | count and locate changed pixels between two pictures: changed share, biggest delta, regions; `--ignore x,y,w,h` boxes, `--tol`, `--max-ratio` for CI. **Give two folders** and it pairs the pictures by file name (`--pattern "*.png"`, `--recursive`), lists names with no partner (`--strict` fails on them), and `--heatmap` is then a folder of heat maps |
| `heatmap` | the first picture dimmed with what changed in a red-to-yellow gradient (bigger change, hotter), optional region boxes |
| `overlay` | **source over target**: scale the source picture, land one of its pixels on a pixel of the target, blend at an opacity. `--rows` lists where each subject starts and ends row by row, to see which side is wider |
| `overlap` | **silhouette overlap**: both subjects are cut to their box and scaled to one height (a bigger canvas is not a bigger subject); you get an overlap score (IoU), a width ratio and a picture with source-only red, target-only green and both yellow |
| `onion` | two same-size pictures blended |
| `montage` | pictures side by side with captions, on a checkerboard so transparency shows |
| `group` | one review sheet for a group (the frames of an area, the views of a subject): every picture fitted to one cell (`--cell smallest|largest|WxH`), `--cols`, `--names` or `--labels`, long side limited by `--max-side` |
| `motion` | how much changes from frame to frame, and how many steps are completely still |

### Region patches
| Tool | What it does |
|---|---|
| `patch` | apply a **declared-region patch**: the patch names the one region it may touch (`box=`, `cell=` or `part=`), may carry the region's hash as an `expect:` precondition, and lands atomically — fill, colour-word swap, copy or stamp inside the region — with a counted audit (changed inside / changed outside, outside always zero). Refusals are named (`stale-base`, `global-effect`, `shell-mangled`, …) and write nothing. The patch travels as a quote-free line (`--patch 'region:box=0x0x32x64;fill:color=28b446'`) or as JSON on stdin (`--patch-stdin`, the route for paths and anything a shell would mangle); with `--region` alone it prints a region's hash, and with `--verify BEFORE` it judges a before/after pair against a region. The design is [region-patches.md](../design/region-patches.md) |

### Stack and frames
| Tool | What it does |
|---|---|
| `stack` | composite layers bottom to top (pieces shot from one camera stack at 0,0; or give `--size` and an `--offset` each) |
| `sheet` | pack frames into a sheet (`--cols`, `--cell`, `--gap`); the result lists how to unpack it |
| `split` | cut a sheet into frames |
| `align` | shift frames so they share a baseline, top, centre or torso position (nothing is scaled), so a loop does not wobble; the result carries each frame's measurement basis, and a frame whose alpha holds no silhouette to measure (opaque, or empty) is named and left where it was — never a silent zero |
| `smear` | a motion smear for a sprite travelling an elliptical path (`--radii RX,RY`, `--angle`, `--dir cw|ccw`): a filled band trailing it over `--trail` degrees, in graduated slices whose alpha and thickness grow toward the sprite, in the sprite's own dominant colour (or `--colour`), plus ghost copies of the sprite at earlier phases (`--ghosts`, `--ghost-step`, `--ghost-alpha`); `--frames N --advance DEG` writes an advancing sequence |

### Key and tiles
| Tool | What it does |
|---|---|
| `key` | remove a flat coloured background (a "plate") of **any colour**; the colour is found on the picture's border unless you pass `--colour`. See below |
| `plate` | repaint the flat background as one exact colour so later steps can key it with a tight tolerance |
| `seamless` | make a picture tile: shift by half, cross-fade the seam, shift back; reports the seam before and after, `--preview` writes a 2x2 tiling |
| `seams` | how visible the seam is when a picture repeats (verdict `ok`, `soft`, `seam`) |
| `wang` | the tiles, masks and sheet of a Wang or blob tile set for two materials: `--kind` `wang-corner-16`, `wang-edge-16`, `blob-47` (47 distinct masks) or `seamless`; `--masks-only` writes just the mask sheet (white = second material, the input of a masked-edit workflow), `--feather` softens the border, `--tileset res://...` also writes a Godot 4 TileSet with the peering bits |
| `pixelgrid` | for art made of cells (pixel art, mosaics): find the cell size and the picture's own cell edges, read one colour per cell (`--sample`), and paint it back at full size (`--fill`). Says "no grid" for art that is not |

### Filters for reviews
`filter` makes the **views a vision-language (VL) model reviews** alongside, or instead of, the colour picture: edge
maps, outlines, silhouettes, greyscale and thresholds, each with tunable settings. A model asked "is the anatomy
right?" or "is this cluttered?" is often more reliable on a line drawing than on a rendered picture. They are pure
Pillow and numpy (no OpenCV), so the same picture always gives the same view.

```
dd img filter --list                                # every filter with its settings and defaults
dd img filter canny hero.png --set low=30 --set high=90 --set thicken=1
dd img filter laplacian hero.png --set sigma=1.2 --set overlay=0.6    # edges drawn over the picture
```

| Filter | What it makes | Main settings |
|---|---|---|
| `canny` | thin edge lines: smooth, find gradients, thin them, keep strong chains | `sigma`, `low`, `high`, `l2` |
| `sobel`, `scharr`, `prewitt` | gradient edges (`sobel` also takes `ksize` 3 or 5) | `dir` (both, x, y), `gain`, `threshold`, `sigma` |
| `laplacian` | second-derivative edges; with `sigma` above 0 a Laplacian of Gaussian | `ksize` (1 or 3), `sigma`, `gain`, `threshold` |
| `dog` | difference of Gaussians: edges at one scale | `sigma1`, `sigma2`, `gain`, `threshold` |
| `threshold` | black and white by brightness: a fixed `level`, `-1` for an automatic (Otsu) level, or `window` above 0 for local (adaptive) brightness | `level`, `window`, `offset` |
| `blur`, `unsharp` | smooth, sharpen | `sigma`, `amount` |
| `gray`, `invert`, `equalize`, `contrast`, `posterize` | colour and tone | `clip`, `levels` |
| `silhouette`, `outline` | the shape only, or its outline (from transparency) | `alpha_min`, `fg`, `bg`; `width` |
| `flat` | lay the picture on a flat colour (removes transparency) | `bg` |

The gradient and edge filters share the look settings: `lines` (`dark` on white or `light` on black), `thicken` (grow the lines
so they survive a downscale), `overlay` (0 draws on blank paper, up to 1 draws over the original) with `color`, and
`bg` (the colour laid under transparency first). Run `dd ops show canny` for the exact list and defaults.

Sets of settings that work are saved as **filter presets** and named in a recipe: see
[Ops, filter presets and recipes](#ops-pipeline-steps-made-of-the-tools).

### OpenCV checks (optional extra)
| Tool | What it does |
|---|---|
| `find` | where a small picture appears in a bigger one (a transparent template matches through its alpha) |
| `edges` | edge density |
| `sharpness` | variance of the Laplacian: compare pictures of the same size and kind |
| `rim` | after keying: is there a fringe of the old background's hue on the cut-out's rim? (`--hue 120` for a green plate) |

### About `key`
Two keyers give the same kind of result (an RGBA picture and a few numbers):

- **simple** (Pillow and numpy): alpha from the distance to the key colour (`--tol`, `--soft`), edge pixels
  un-mixed from the plate (colour-to-alpha) and cleaned of key-colour spill. Fast and predictable on clean plates.
- **staged** (OpenCV): finds the plate on the border even when its shade drifts, builds a clean plate under the
  subject, makes a trimap, solves alpha once over the edge band, un-mixes colour and limits spill. Better on
  generated pictures and JPEG noise. `--debug-dir` writes the plate, trimap and alpha so you can see each stage.

Spill is measured against the key colour's own strong channels (magenta: red and blue over green; green: green over
red and blue; and so on), so any saturated plate works. A picture without a plate on its border comes back unchanged
and the result says so.

## Clips: `dd clip`

Trim, join, caption, compare, check and size short clips for sharing. **ffmpeg is an optional external program**;
without it every `dd clip` tool stops with how to install it (exit 3, `"error": "needs_ffmpeg"`) and nothing else
is affected. Clips are written as H.264 MP4 under `./dd-clip-out/`, or where `--out` says. A source's audio is
carried through every tool, never silently dropped: each result carries an `audio` account of what the source
held and what the output holds, and a silent source is reported as silent. Captions and labels are drawn with
Pillow and laid over the clip by ffmpeg, so no font library or `drawtext` build is needed (`--font` takes a
TrueType file).

```
dd clip trim demo.mp4 --start 1.5 --end 6
dd clip join a.mp4 b.mp4 c.mp4 --fade 0.5 --transition wipeleft
dd clip verify dd-clip-out/a-join.mp4                       # check the joined clip against the manifest its join published
dd clip audiocheck film.mp4 score.wav --template 12,14 --frame 340   # prove the soundtrack sits where the picture says
dd clip mix ad.mp4 bed.wav --duck 12 --hit 4.2 --hit 9.8    # the bed under the voice, ducked, with hits on the cuts
dd clip master film.mp4 --target -14                        # the soundtrack mastered to the posting loudness, its true peak under -1 dBTP
dd clip continuity film.mp4                                 # the cuts, blends and palette shifts inside a clip
dd clip colourmatch film.mp4 --ref master.mp4               # bring the clip's scenes onto the master's colour footing
dd clip seqextract film.mp4 0 41 96                         # save frames by index, counted by decoding in order
dd clip caption demo.mp4 --cue 0,2,"Before" --cue 2,4,"After" --pos bottom
dd clip title "The Deep" --move tracking                    # an animated title card: the type opens its tracking, then holds
dd clip wipe before.mp4 after.mp4 --labels Before,After     # a line sweeps across and reveals the second clip
dd clip export demo.mp4 --to x                              # inside 1280x720, 140 s, 512 MB, 60 fps
```

| Tool | What it does |
|---|---|
| `info` | size, frame rate, length, file size, codec |
| `trim` | keep `--start` to `--end` |
| `join` | clips in order; a plain cut, or `--fade` seconds of crossfade with any ffmpeg `--transition`; on the `fade` transition the picture blend travels the `--curve` easing (the stills side's names: linear, smooth, in, out; default linear), while the soundtrack's crossfade keeps its standing shape. Later clips are fitted to the first one's size. Also writes the join's interval manifest beside the output (`<name>-join.json`): each part's source, length, start/end in the output, the fade at each end, the curve the blend travelled, each part's audio disposition (`present-reencoded` when its soundtrack is in the output — the join resamples, mixes and re-encodes its parts' audio, never a stream copy — or `absent` when it has none), the total, and the join's audio account: `all-present`, `none`, or `mixed`, where a mixed join names its silent parts, whose slots are padded with silence so the soundtrack runs the full length |
| `verify` | check a joined clip against its join manifest: re-probes the clip and fails (exit 1, naming the part) if a boundary, a span or the total has drifted from the manifest by more than `--tol` seconds (default 0.25); at a curved crossfade the boundary is read by containment — the transition's strong run inside the recorded span — because a curved blend's weak ends run under the measure's floor, and the span's edges stand unmeasured there, named in the part's note |
| `audiocheck` | prove a clip's soundtrack sits where its picture says: find a window of the source it was laid from in the delivered audio (`--template START,END` of the `source` file; `--expect` and `--search` place and bound the search), check the attack peak against a claimed frame (`--frame`, or `--at` a time), the RMS continuity, and the closing fade (`--fade`) |
| `mix` | lay a music bed under a clip's voice: the bed (a clip or an audio file; only its soundtrack is used) loops or trims to the clip's length, ducks by `--duck` dB where the voice speaks (`--attack` and `--release` time the duck's move), and takes a hit of `--hit-db` dB over `--hit-dur` seconds at each `--hit` cut point. The picture is carried untouched, and the result carries the mix's measured account: each track's state (a silent voice or bed is reported silent), the bed's treatment and the gain it actually reached, any scaling a hot mix took, and the output's peak and RMS |
| `master` | bring a clip's soundtrack to a named loudness for posting — the last audio step before export: the integrated loudness is measured (BS.1770), one linear gain takes it to `--target` LUFS (default -14, the posting target) with the true peak held under `--ceiling` dBTP (default -1); when the ceiling binds, the gain stops there and the shortfall is named, never absorbed quietly. The dynamics are untouched and the picture is carried untouched. The delivered file is re-measured, and the result carries the measured account: loudness, true peak and loudness range before and after, the gain applied, whether the ceiling limited it, and the miss against the target — a delivered file measuring more than 0.5 LU from its target is still written, and the tool exits 1 and names the miss. A clip with no soundtrack, or a silent one, is refused by name |
| `continuity` | read a clip's internal continuity: the scene cuts, blends and palette shifts inside it, each with its time, and the palette of each scene |
| `colourmatch` | bring a clip's scenes onto one colour footing: each scene (continuity's own segmentation) is matched to a reference — `--ref` a clip (its whole-clip palette) or a still frame (its palette) — or, with no reference, to the clip's own first scene, by one per-channel gain and offset computed from the scene's measured mean and spread against the footing's (`--strength` 0..1 blends the match toward identity; a gain is clamped to 0.25..4 and a near-flat channel takes the offset only). A transition span takes the correction of the scene it leads into, so every frame is corrected exactly once. The result carries the measured account: the footing, and per scene the palette and spread before, the gain and offset applied, and the palette and its distance to the footing after — the after numbers read off the delivered file over the same spans, with continuity's own read of the result as its note |
| `sigscan` | count a colour signature in every frame (`--near COLOR`, `--tol` per channel, `--box` to restrict the area, `--floor` the count a frame needs to hold it): the per-frame counts, the frames it is present in, the highest count in any frame, and whether the clip is clean of it |
| `caption` | one caption (`--text --start --end`) or timed `--cue START,END,TEXT` captions; `--pos` top, bottom, top-left, top-right. `--sidecar srt` / `--sidecar vtt` (repeatable) also writes the same cue list as a `.srt` / `.vtt` sidecar beside the output — one cue source, both artefacts, so the burned-in text and the platform-readable captions can never drift apart; a cue end of 0 resolves to the clip's length. `--sidecar-only` writes only the sidecars, with no burned-in video |
| `title` | an animated title card from one line of text (the content is the caller's: words, `--fg`/`--bg` colours, `--font`): `--move reveal` (the letters fade in left to right), `tracking` (the letter gaps open to `--tracking` px) or `slide` (the line rises into place, fading in); the move runs over `--dur` seconds through the `--ease` curve (the stills side's easing names: linear, smooth, in, out) and the finished card holds for `--hold`; `--size` and `--fps` name the card, and the result carries the render's account (move, curve, frames, font size, final tracking) |
| `sbs` | two clips side by side (`--stack v`: one over the other) with labels |
| `wipe` | before/after slider with labels; `--hold`, `--sweep`, `--once` |
| `pip` | a small clip in a corner of a big one |
| `crop`, `zoom`, `fit` | cut to a box (`x,y,w,h`, or fractions); animated zoom and pan between two boxes, the move travelling the `--curve` easing (the stills side's names: linear, smooth, in, out; default smooth); scale to an exact size with `--fill pad|crop|blur` |
| `frames` | save PNG frames `--every` N seconds or `--at` given seconds |
| `seqextract` | save the frames at the given indexes as PNG, counted by decoding the stream in order — safe on joined files, where a frame-counting filter's counter restarts at a mid-stream parameter change |
| `export` | a copy sized for posting. `--to x`: MP4 inside 1280x720 (720x1280 for a tall source), at most 140 s, 512 MB, 60 fps. `--to gif`: 15 fps, 640 px wide, 15 MB. A copy over a limit is still written, and the tool exits 1 and says which limit |

From Python: `from depthdriver.clip import edit` (`info`, `trim`, `join`, `verify_join`, `audiocheck`,
`mix`, `master`, `continuity`, `colourmatch`, `sigscan`, `caption`, `write_sidecars`, `title`, `sbs`, `wipe`, `pip`, `crop`, `zoom`, `fit`, `frames`,
`seqextract`, `export`); every function raises `NeedsFFmpeg` when ffmpeg is missing and `ClipError` with ffmpeg's last message
when it fails. Clip tools stay **CLI-only** (and this Python module). They are not registered as ops: ops are
picture and mesh steps a recipe can run.

## 3D models: `dd mesh`

```
dd mesh check body.glb --min-span 0.5 --min-verts 1000
```

Decides whether a `.glb` is **one body**: the model is cut into `--bands` slices along the height axis (`--up`, glTF
says `y`); an empty slice is a gap (a floating head, a missing leg), the height must reach `--min-span` and the model
must have `--min-verts` vertices, and the biggest connected piece must hold `--min-share` (default 0.6) of the
vertices, or it is "fragmented". The defaults check nothing game-specific; a game passes its own limits. Reads
positions and triangles itself (numpy only), so it needs no 3D library. Exit 1 says why in `reason`.

## Ops: pipeline steps made of the tools

An **op** is one tool as a named, typed step: an id (`trim`, `fit`, `canny`, `wang-masks`, `glb-check`), a one-line
description, settings with types and defaults, and what it takes (a picture, pictures, a file, nothing) and makes
(pictures or facts). `dd ops list` lists them, `dd ops show canny` gives one op's settings and which actions use it.
The built-in ops are the picture, filter, Wang, OCR and `.glb` tools above; ops that need an optional program say so
(`needs: tesseract`) and stop with the usual message when it is missing.

```
dd ops run trim hero.png
dd ops chain hero.png --ops '[{op: trim}, {op: fit, size: canvas, anchor: bottom}, {op: snap}]'
dd ops chain hero.png --preset edges --set low=20          # a filter preset, with one setting changed
dd ops chain hero.png --recipe hero/art                    # the ops a step's recipe lists
dd ops prepare hero.png --role isolated                    # the views a review of that role would get
dd ops presets                                             # the filter presets (shipped plus the game's own)
dd ops check                                               # every ops chain and preset in this game is valid
```

**Chains.** A chain is a list of steps. A step is `{op: id, setting: value, ...}` or `{preset: name, set: {...}, name: view}`.
Each step receives the pictures the one before made; a check passes its pictures on and adds its facts to the result;
a check with `fail` makes the chain not OK. The size words `canvas` and `source` mean the game's `[export]`
`canvas_px` and `source_px`. A preset is a named chain; `set` changes a setting on every op in it that has that
setting (an error if none does); presets may include presets (a loop is an error).

**In a recipe** (`recipes/<type>/<step>.yaml`):

```yaml
ops:                      # run on the pictures the step's action makes, before they are saved
- {op: key}
- {op: despeckle}
- {op: fit, size: canvas, anchor: bottom}
prepare:                  # views a vision-language review gets (see below)
- edges
- {preset: edges, set: {low: 20, high: 60}, name: edges-loose}
- {name: shape, ops: [{op: silhouette}, {op: blur, sigma: 1}]}
prepare_original: true    # send the original picture as well (default true)
```

**Filter presets for VL reviews.** `prepare` lists the views made **before** a vision-language check, so a review
can look at an edge map or a silhouette next to the picture. An entry is a preset name, a preset with `set`
overrides and a `name`, or `{name, ops: [...]}`. The same `prepare` (and `prepare_original`) can sit on a checklist
role in `style/checks.yaml`, so every check of that role gets the views; a step recipe's own `prepare` wins over its
role's. The presets themselves are in two places, laid over each other (same id replaces):

- shipped: [`depthdriver/catalog/filters.yaml`](../depthdriver/catalog/filters.yaml): `edges`, `edges-fine`,
  `edges-coarse`, `edges-over`, `sobel`, `scharr`, `laplacian`, `detail`, `outline`, `silhouette`, `gray`,
  `high-contrast`, `binary`;
- the game's own: `depthdriver/style/filters.yaml` (schema `dd.filters/1`; `dd init` writes an empty, commented one).

The shipped thresholds are starting points, set gently so low-contrast art still shows edges; tune them on your own
pictures with `dd ops chain ... --preset NAME --set k=v`, or replace a preset in the game's `style/filters.yaml`.
From Python, the call a picture-check action makes is `depthdriver.ops.prepare_for_review(game, pictures, role=...)`,
which returns the originals, the filtered views, and `send`: a flat list of **separate images** (originals first, then
each view) that a review should pass to the model. They are never composed into one sheet; that is the call the
picture-check actions make.

**Marks.** An op has no mark of its own. It is marked through the actions that use it: an action in
`depthdriver/catalog/actions.yaml` may list `ops: [...]`, and the Working / Broken row is the action's
(`type/step/action`) as for any action. There is no new scope in the marks.

**Third-party ops.** Off by default, and in-process: an op is Python code that runs with your permissions, so only
turn these on for code you trust. Both switches live in the **host file** (this machine's, never committed), so a
cloned repo cannot enable its own code.

- A game folder: `<content>/ops/*.py` loads only when the host file has `[ops]` `folder = true`. A leftover
  `[ops] folder` in the game's `depthdriver.toml` is ignored; `dd check` and `dd doctor` say so.
- An installed package: an entry point in the group `depthdriver.ops` loads only for the `"pkg:op"` entries listed
  in the host file's `[ops]` `allow = ["pkg:op", ...]` — the package's distribution name and the op id. A package
  no entry names is not imported at all.

A module provides `OPS = [Op(...), ...]` (see [CONTRIBUTING](../CONTRIBUTING.md#add-an-op)). An id that a built-in already
uses is skipped; a module that fails to load is reported by `dd ops list` and `dd check` and skipped.

## From a pipeline step

The same code, without the command line. Every function takes and returns Pillow images (RGBA) or plain data:

```python
from depthdriver.imaging import crop, stack, compare, key, palette, resize, imgio

body, coat = imgio.load("body.png"), imgio.load("coat.png")
look = stack.restack([body, coat])                       # layers bottom to top
keyed, stats = key.key(imgio.load("plate.png"))          # any plate colour
small = resize.scale_to(crop.trim(keyed), (128, 128), method="area", alpha="crisp")
report = compare.diff(imgio.load("before.png"), imgio.load("after.png"), tol=2)
snapped = palette.snap(small, palette.load_palette("#1a1c2c,#5d275d,#b13e53"))
```

| Module | Holds |
|---|---|
| `imgio` | `load`, `save`, `parse_color`, `parse_box`, `parse_size`, `parse_point` |
| `color` | `dist`, `rgb_to_lab`, `hsv`, `hue_gap`, `delta_e`, `background_refs`, `contrast_ratio` |
| `crop` | `bbox`, `core_box`, `crop`, `trim`, `pad`, `pad_to`, `fit`, `fit_like`, `geometry`, `flip`, `split_grid` |
| `clean` | `keep_largest`, `drop_specks` |
| `resize` | `resize_rgba`, `scale_nearest`, `scale_to`, `shrink`, `shrink_detail`, `alpha_policy` |
| `palette` | `dominant`, `count_colors`, `quantize`, `load_palette`, `snap` |
| `stack` | `restack`, `pack_sheet`, `unpack_sheet`, `align` |
| `compare` | `diff`, `heatmap`, `place` (+ `edge_rows`), `overlap`, `onion`, `montage`, `compose_group`, `diff_folders`, `checker`, `motion` |
| `key` | `key`, `key_simple`, `key_staged`, `detect_colour`, `remap_plate` |
| `look` | `describe`, `probe`, `count_matching`, `spans`, `regions`, `layout`, `annotate`, `contrast`, `grid_overlay`, `zoom` |
| `tile` | `make_seamless`, `seam_score`, `tiled` |
| `filters` | `apply`, `coerce`, `settle`, `PARAMS`, `FILTERS` (`canny`, `sobel`, `laplacian`, ... each a function of a picture) |
| `wang` | `masks`, `tile_mask`, `sheet`, `mask_sheet`, `preview`, `terrain_tileset` |
| `ocr` | `analyse`, `read`, `read_words`, `have_tesseract` (raise `NeedsTesseract` without the program) |
| `pixelgrid` | `detect_pitch`, `detect`, `sample`, `fill` |
| `cv` | `find`, `edges`, `sharpness`, `rim_tint` (raise `NeedsOpenCV` without the extra) |

These are plain building blocks. The same code is also available as [ops](#ops-pipeline-steps-made-of-the-tools):
`from depthdriver import ops` gives `builtin_ops()`, `available_ops(game)`, `run_chain(...)`, `apply_recipe(...)` and
`prepare_for_review(...)`.

## What is not here

- **Anything that generates pixels.** That is a ComfyUI workflow (the [workflow-first rule](../CONTRIBUTING.md#the-workflow-first-rule)).
- **Neural denoising.** Denoising is a ComfyUI workflow, not a Python tool: the shipped `scunet-denoise`
  workflow (SCUNet, measured on the reference card). The PSNR file (`scunet_color_real_psnr.pth`) is the
  default; the GAN file is sharper but invents detail.
- **Promo and advanced clip editing** from the game DepthDriver grew out of (tracked portrait crops, promo chips,
  mark/callout/punch, an edit-spec file, before/after auto-layout) stay in that game; they are not DepthDriver tools.
  The clip tools above stay small, and stay CLI-only (not ops).
- **Game-specific measuring** (a character's proportions, a game's sprite packing) belongs in the game.

## Credits and licenses

The tools are DepthDriver's own code (Apache-2.0), adapted from the image, clip and mesh libraries of the game DepthDriver grew out
of, which has the same author. They use Pillow (HPND), numpy (BSD-3-Clause) and, optionally, OpenCV (Apache-2.0).
The optional programs are not bundled and keep their own licenses: ffmpeg (LGPL or GPL, depending on the build) and
Tesseract (Apache-2.0); DepthDriver only runs them as separate programs.
Algorithms used are standard ones: premultiplied area averaging, Lab colour distance, Canny edges, normalised
template correlation, Telea inpainting (through OpenCV) and colour-to-alpha un-mixing. No third-party source code
was copied in.

To add a tool, see [CONTRIBUTING.md](../CONTRIBUTING.md#add-an-image-tool); to add an op, [Add an op](../CONTRIBUTING.md#add-an-op).
