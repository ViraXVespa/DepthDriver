# Image tools

DepthDriver ships a small library of **non-generative image tools**: the cutting, stacking, comparing, keying and
palette steps that sit between ComfyUI workflows. Anything that makes pixels, meshes, audio or video is still a
[workflow](WORKFLOWS.md); these tools only measure, cut, stack and clean pictures that already exist.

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

Pillow and numpy come with DepthDriver. OpenCV is an optional extra for the few tools that need it:

```
pip install "depthdriver[cv]"
```

Without it everything else works; a tool that needs OpenCV stops with the install command above (exit code 3, or
`"error": "needs_opencv"` in JSON). Tools that need it: `find`, `edges`, `sharpness`, `rim`, `key --method staged`,
`scale --method keep-interior`. `key` uses the staged keyer when OpenCV is installed and the simple one when not.

## Using a tool

- Pictures in, a short plain result out. Add `--json` for JSON: `{"ok": true, "tool": "diff", ...}`.
- New pictures are written under `./dd-img-out/` as `NAME-TOOL.png`, or where `--out` says. The result lists every
  file written (`"outputs"` in JSON).
- Boxes are `x,y,w,h` in pixels with the origin at the top left. Colours are `#rrggbb`. Sizes are `64` or `64x48`.
- Exit codes: `0` done, `1` a check failed (a diff over `--max-ratio`, text contrast too low, a visible tile seam, a
  shape overlap under `--min-iou`, a coloured fringe left on a cut-out), `2` a bad argument or an unreadable picture,
  `3` the tool needs the OpenCV extra.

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
| `gridlines` | a labeled coordinate grid drawn over the picture |

### Cut and fit
| Tool | What it does |
|---|---|
| `crop` | cut out a box, optionally enlarged with exact pixels (`--zoom 4`) |
| `trim` | cut away empty margins (transparent, or a flat background colour), keep `--pad` |
| `pad` | add margins, or place the picture unscaled on a bigger canvas (`--to 128x128`) |
| `fit` | scale the subject to fit a canvas, centred or standing on the bottom edge, with a margin |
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
| `diff` | count and locate changed pixels between two pictures: changed share, biggest delta, regions; `--ignore x,y,w,h` boxes, `--tol`, `--max-ratio` for CI |
| `heatmap` | the first picture dimmed with what changed in a red-to-yellow gradient (bigger change, hotter), optional region boxes |
| `overlay` | **source over target**: scale the source picture, land one of its pixels on a pixel of the target, blend at an opacity. `--rows` lists where each subject starts and ends row by row, to see which side is wider |
| `overlap` | **silhouette overlap**: both subjects are cut to their box and scaled to one height (a bigger canvas is not a bigger subject); you get an overlap score (IoU), a width ratio and a picture with source-only red, target-only green and both yellow |
| `onion` | two same-size pictures blended |
| `montage` | pictures side by side with captions, on a checkerboard so transparency shows |
| `motion` | how much changes from frame to frame, and how many steps are completely still |

### Stack and frames
| Tool | What it does |
|---|---|
| `stack` | composite layers bottom to top (pieces shot from one camera stack at 0,0; or give `--size` and an `--offset` each) |
| `sheet` | pack frames into a sheet (`--cols`, `--cell`, `--gap`); the result lists how to unpack it |
| `split` | cut a sheet into frames |
| `align` | shift frames so they share a baseline, top, centre or torso position (nothing is scaled), so a loop does not wobble |

### Key and tiles
| Tool | What it does |
|---|---|
| `key` | remove a flat coloured background (a "plate") of **any colour**; the colour is found on the picture's border unless you pass `--colour`. See below |
| `plate` | repaint the flat background as one exact colour so later steps can key it with a tight tolerance |
| `seamless` | make a picture tile: shift by half, cross-fade the seam, shift back; reports the seam before and after, `--preview` writes a 2x2 tiling |
| `seams` | how visible the seam is when a picture repeats (verdict `ok`, `soft`, `seam`) |
| `pixelgrid` | for art made of cells (pixel art, mosaics): find the cell size and the picture's own cell edges, read one colour per cell (`--sample`), and paint it back at full size (`--fill`). Says "no grid" for art that is not |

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
| `imgio` | `load`, `save`, `to_np`, `from_np`, `parse_color`, `parse_box`, `parse_size`, `parse_point` |
| `color` | `dist`, `rgb_to_lab`, `hsv`, `hue_gap`, `delta_e`, `background_refs`, `contrast_ratio` |
| `crop` | `bbox`, `core_box`, `crop`, `trim`, `pad`, `pad_to`, `fit`, `fit_axis`, `flip`, `split_grid` |
| `clean` | `keep_largest`, `drop_specks` |
| `resize` | `resize_rgba`, `scale_nearest`, `scale_to`, `shrink`, `shrink_detail`, `alpha_policy` |
| `palette` | `dominant`, `count_colors`, `quantize`, `load_palette`, `snap` |
| `stack` | `restack`, `pack_sheet`, `unpack_sheet`, `align`, `content_box` |
| `compare` | `diff`, `heatmap`, `place` (+ `edge_rows`), `overlap`, `onion`, `montage`, `checker`, `motion` |
| `key` | `key`, `key_simple`, `key_staged`, `detect_colour`, `remap_plate` |
| `look` | `describe`, `probe`, `count_matching`, `spans`, `regions`, `layout`, `annotate`, `contrast`, `grid_overlay`, `zoom` |
| `tile` | `make_seamless`, `seam_score`, `tiled` |
| `pixelgrid` | `detect_pitch`, `detect`, `sample`, `fill` |
| `cv` | `find`, `edges`, `sharpness`, `rim_tint` (raise `NeedsOpenCV` without the extra) |

These are plain building blocks. Which step calls which, and whether an op becomes a pipeline step that can be
marked Working or Broken, is not decided yet; for now they are code and commands, not recipes.

## What is not here

- **Anything that generates pixels.** That is a ComfyUI workflow (the [workflow-first rule](../CONTRIBUTING.md#the-workflow-first-rule)).
- **Video editing** (trim, join, captions, before/after wipes with ffmpeg) and **neural denoising** are not built in.
- **Game-specific measuring** (a character's proportions, a game's sprite packing) belongs in the game.

## Credits and licenses

The tools are DepthDriver's own code (Apache-2.0), adapted from the image library of the game DepthDriver grew out
of, which has the same author. They use Pillow (HPND), numpy (BSD-3-Clause) and, optionally, OpenCV (Apache-2.0).
Algorithms used are standard ones: premultiplied area averaging, Lab colour distance, Canny edges, normalised
template correlation, Telea inpainting (through OpenCV) and colour-to-alpha un-mixing. No third-party source code
was copied in.

To add a tool, see [CONTRIBUTING.md](../CONTRIBUTING.md#add-an-image-tool).
