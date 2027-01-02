"""The synthetic inputs a smoke sweep feeds the workflows: made fresh each
sweep, generic, and chosen so the verdicts have something to measure.

- `card` — a colour test card: saturated shapes on a flat ground. Edits
  get a picture whose colourfulness is known, so a grayscale output is a
  finding, not an opinion. Its content is known exactly (CARD_SHAPES,
  CARD_COLOURS), so the review case's answer can be checked against it.
  `card512` / `card1024` are the same card drawn at those sizes, for the
  repaints that come back at the size they were fed and work far under
  it if fed the small card.
- `noised_card` — the same card with gaussian noise over it at a known
  level (NOISE_SIGMA). The denoise case feeds this, never the clean card:
  denoising a clean picture proves almost nothing, while the card's flat
  ground and shapes give the judge a noise level to compare before/after
  and colour that must survive.
- `blocks` — flat colour quadrants with a speckle colour (BLOCKS_SPECKLE)
  planted as single pixels, never half of any 8x8 block. The majority-vote
  case downscales it: every output colour must already be in the picture,
  and the speckle colour must be gone — it is in no block's majority.
- `speckled` — the card with lone pixels planted: three in the flat ground
  in a colour close to the ground and one white inside the red square
  (SPECKLED_PLANTED and SPECKLED_STRAY — strays the cleanup must repaint:
  the white one interrupts a flat field, so its contrast does not save
  it) and one white pixel on the ground at the blue circle's edge
  (SPECKLED_SPARED — high-contrast, but its surroundings are no flat
  field, so it reads as detail the cleanup must keep).
- `tones` — six bands of one hue, each a step toward white from the last
  (TONES). The shade-steps case repaints it with its lighter steps: every
  band but the lightest has an in-picture colour to step to.
- `fake` — fake pixel art: a true 32x32 flat picture (FAKE_GRID) blown up
  with bilinear smoothing, so its cells are smeared and off-size. The
  unfake case must recover the 32x32 grid it was made from.
- `review` — a review file naming one failed check (`magenta`, of the
  starter game's `isolated` role) whose prompt fix is known. The correct
  case patches that fix into a copy of a saved workflow.
- `silhouette` — one solid figure on a flat magenta ground, the shape the
  recipes ask a generator for. Mesh runs build from it.
- `view_front` / `view_left` / `view_back` / `view_right` — the same figure
  from four sides, as the one pose's projections (the back mirrors the
  front; a profile is the figure from the side: head full-size, torso
  at its depth, legs together): one per multi-view mesh slot.
- `guide` — the same figure as a flat silhouette with an alpha channel at
  512x512: the guide a guide-redraw run must keep, in the shape production
  guides come in (a render with transparency, not an opaque card).
- `guide_strip` — the guide figure laid out once per frame cell in a
  1024x256 strip: the control picture a frames run feeds, so every cell
  is conditioned on the pose that cell is judged against (issue #3235).
  The guide itself stays the judge's material; the strip is only what
  the run is fed.
- `mask` — black with one white disc: the red channel is what the masked
  workflows read.
- `grass` / `stone` — two different material pictures, the pair a Wang
  blend is asked to join across the mask.
- `mesh` — a small one-body .glb, written with DepthDriver's own writer.
- `figure_mesh` — a coarse mesh of the same standing figure the silhouette
  and guide draw, so a refine run's picture and mesh describe one object.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SIZE = 256
GUIDE_SIZE = 512
MAGENTA = (255, 0, 255)
FIGURE = (235, 220, 200)

# What the card shows, in the words a correct description of it uses. The
# card is the review case's picture, and its question ("which shapes and
# colours does it show?") has this definite answer — the review judge
# checks the model's reply against these words.
CARD_SHAPES = ("square", "circle", "triangle", "rectangle")
CARD_COLOURS = ("red", "blue", "yellow", "purple", "green")

# Where each thing on the card sits, as fractions of the side (the centre
# of each shape, points on the ground) — the spots the card judge reads a
# repaint's colours from, at whatever size the repaint comes back.
CARD_REGIONS = {
    "square": [(0.246, 0.246)],
    "circle": [(0.732, 0.303)],
    "triangle": [(0.508, 0.807)],
    "rectangle": [(0.762, 0.791)],
    "background": [(0.5, 0.5), (0.06, 0.94), (0.96, 0.06)],
}
# The colour each region shows on the card as drawn — the target a
# repaint case is judged against: the repaint must come back with the
# card's own layout and colours (see the repaint cases in smoke/cases.py
# for why the target is the card itself, not a changed card).
CARD_REGION_COLOURS = {"square": "red", "circle": "blue", "triangle": "yellow",
                       "rectangle": "purple", "background": "green"}

# The exact colour each region is drawn in — the numbers the card
# judge's per-region colour read compares a repaint against (issue
# #1230: the word alone cannot see a hue rotate inside its band).
CARD_REGION_RGB = {"square": (230, 40, 30), "circle": (30, 80, 235),
                   "triangle": (245, 200, 25), "rectangle": (150, 40, 200),
                   "background": (24, 120, 60)}


def _card_image() -> Image.Image:
    im = Image.new("RGB", (SIZE, SIZE), CARD_REGION_RGB["background"])
    d = ImageDraw.Draw(im)
    d.rectangle([16, 16, 110, 110], fill=CARD_REGION_RGB["square"])
    d.ellipse([140, 30, 235, 125], fill=CARD_REGION_RGB["circle"])
    d.polygon([(60, 240), (130, 140), (200, 240)], fill=CARD_REGION_RGB["triangle"])
    # The rectangle is ~2:1 (91 wide x 46 tall, same centre as before):
    # at 91x86 it read as a second square, and the review case's model
    # named it one (issue #618) — the fixture tests pin the measured
    # aspect of the purple shape so it cannot drift back to near-square.
    d.rectangle([150, 180, 240, 225], fill=CARD_REGION_RGB["rectangle"])
    return im


def card(path: Path, size: int = SIZE) -> Path:
    """The test card, at `size`: the same shapes in the same places at
    any size, so a case can feed it at the size its model works at (an
    img2img repaint comes back at the size it was fed). The drawn sizes
    are whole multiples of the base, so the nearest-neighbour scale is
    pixel-exact."""
    im = _card_image()
    if size != SIZE:
        im = im.resize((size, size), Image.NEAREST)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# The noise level of the noised card, in pixel-value units (the card is
# flat, so this is also roughly the flat-area standard deviation the
# denoise judge measures on the input).
NOISE_SIGMA = 18.0


def noised_card(path: Path) -> Path:
    """The test card with gaussian noise over it: the denoise case's input.
    The shapes and colours stay the card's — a denoiser that flattens the
    noise but drops the colour or the shapes has not done its job either."""
    rng = np.random.default_rng(19)
    arr = np.asarray(_card_image(), dtype=np.float64)
    arr = arr + rng.normal(0.0, NOISE_SIGMA, arr.shape)
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# The speckle colour planted in `blocks`: present in the input, in no
# 8x8 block's majority, so a majority downscale must not contain it.
BLOCKS_SPECKLE = (250, 250, 250)


def blocks(path: Path) -> Path:
    """Four flat colour quadrants (each a single colour over 128x128, so
    every 8x8 block inside one is unanimous), with single speckle pixels
    planted on a sparse grid — each 8x8 block holds at most one, far under
    half. The majority-vote case's input: its output must be the four
    quadrant colours and nothing else."""
    quads = {(0, 0): (200, 60, 40), (1, 0): (40, 110, 200),
             (0, 1): (240, 190, 40), (1, 1): (60, 170, 90)}
    arr = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    for (qx, qy), col in quads.items():
        arr[qy * 128:(qy + 1) * 128, qx * 128:(qx + 1) * 128] = col
    for y in range(4, SIZE, 16):
        for x in range(4, SIZE, 16):
            arr[y, x] = BLOCKS_SPECKLE
    im = Image.fromarray(arr, "RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# Lone pixels planted in `speckled`: (x, y) spots in the card's flat
# ground, painted in a colour close to the ground — strays, not detail.
SPECKLED_PLANTED = ((128, 8), (250, 130), (60, 128))
SPECKLED_PLANT_COLOUR = (52, 148, 84)
# One white pixel inside the red square: a lone pixel too, and the one
# stray a viewer actually sees — but it used to survive every cleanup,
# because its contrast against the red marked it as detail to spare
# (issue #1233). It interrupts a flat field (the square is one colour
# for dozens of pixels in every direction), so it is a stray: the
# cleanup must repaint it with the square's red.
SPECKLED_STRAY = (60, 60)
SPECKLED_STRAY_COLOUR = (255, 255, 255)
# Every pixel the cleanup must repaint: the planted ground strays and
# the interior stray.
SPECKLED_CLEANED = SPECKLED_PLANTED + (SPECKLED_STRAY,)
# One white pixel on the ground at the blue circle's edge: high-contrast
# like the stray, but its surroundings are no flat field — the circle's
# blue reaches into them — so it sits in a worked spot and reads as
# detail to spare.
SPECKLED_SPARED = (138, 77)
SPECKLED_SPARED_COLOUR = (255, 255, 255)


def speckled(path: Path) -> Path:
    """The test card with lone pixels planted in it (see SPECKLED_*): the
    lone-cleanup case's input. How many pixels the cleanup reports is
    known exactly — SPECKLED_CLEANED, no more (the card's own pixels
    all have a neighbour sharing their colour, so none of them is lone,
    and the spared pixel is detail by the cleanup's own rule)."""
    im = _card_image()
    px = im.load()
    for x, y in SPECKLED_PLANTED:
        px[x, y] = SPECKLED_PLANT_COLOUR
    px[SPECKLED_STRAY] = SPECKLED_STRAY_COLOUR
    px[SPECKLED_SPARED] = SPECKLED_SPARED_COLOUR
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# Six tones of one hue, each a step toward white from the one before, so
# every tone but the lightest has an in-picture colour to step up to.
TONES = ((90, 20, 20), (120, 62, 62), (149, 105, 105),
         (179, 147, 147), (209, 189, 189), (239, 232, 232))


def tones(path: Path) -> Path:
    """Horizontal bands of the TONES ramp: the shade-steps case's input.
    Its lighter-step repaint must move every band but the lightest to a
    colour already in the picture — the darkest tone cannot survive."""
    arr = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    for i, col in enumerate(TONES):
        arr[i * SIZE // len(TONES):(i + 1) * SIZE // len(TONES), :] = col
    im = Image.fromarray(arr, "RGB")
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# The true grid the fake picture was blown up from.
FAKE_GRID = (32, 32)


def fake(path: Path) -> Path:
    """Fake pixel art: a true 32x32 flat picture (one palette colour per
    cell) blown up 5.5x with bilinear smoothing, so the cells are smeared
    and no longer whole pixels. The unfake case must recover the grid."""
    palette = [(230, 40, 30), (30, 80, 235), (245, 200, 25), (150, 40, 200),
               (24, 120, 60), (70, 240, 240), (250, 190, 212), (170, 110, 40)]
    rng = np.random.default_rng(3)
    idx = rng.integers(0, len(palette), FAKE_GRID[::-1])
    arr = np.array(palette, dtype=np.uint8)[idx]
    true = Image.fromarray(arr, "RGB")
    im = true.resize((FAKE_GRID[0] * 11 // 2, FAKE_GRID[1] * 11 // 2), Image.BILINEAR)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def review(path: Path) -> Path:
    """A review file in the shape the review step writes: it failed the
    `magenta` check of the starter game's `isolated` role (the picture
    was not on a flat magenta field). The correct case turns that miss
    into the check's known prompt fix."""
    import json

    doc = {"verdict": "fail", "failed": ["magenta"], "role": "isolated",
           "image": "wip/gen/smoke-correct-image.png"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return path


# The figure's head, as drawn by _figure: the ellipse's bounding box
# in fixture coordinates (PIL bounds, inclusive). Named once here so a
# judge that must know where the head is — the segment case's mask
# judge — reads the same numbers the drawing is made from, never a
# second hand-copied set that could drift from the drawing.
FIGURE_HEAD = (108, 28, 148, 68)


def _figure(d: ImageDraw.ImageDraw, fill) -> None:
    """One standing figure, centred: head, torso, legs. Deliberately asymmetric
    (one arm raised) so a flipped or doubled output is easy to spot."""
    d.ellipse(list(FIGURE_HEAD), fill=fill)                     # head
    d.rectangle([104, 68, 152, 160], fill=fill)                 # torso
    d.rectangle([146, 74, 196, 88], fill=fill)                  # raised arm
    d.rectangle([90, 74, 106, 130], fill=fill)                  # lowered arm
    d.rectangle([108, 160, 124, 238], fill=fill)                # leg
    d.rectangle([132, 160, 148, 238], fill=fill)                # leg


def silhouette(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _figure(ImageDraw.Draw(im), FIGURE)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def view_front(path: Path) -> Path:
    """The figure from the front: the silhouette itself, under a view name."""
    return silhouette(path)


def view_back(path: Path) -> Path:
    """The figure from behind: the same outline mirrored — from the back,
    the raised arm is on the other side."""
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _figure(ImageDraw.Draw(im), FIGURE)
    im = im.transpose(Image.FLIP_LEFT_RIGHT)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def _profile(d: ImageDraw.ImageDraw, fill) -> None:
    """The figure from the side, facing left: the front's pose as its
    side projection — the head at the front's size and spans, the nose
    on the facing side, the torso at its depth (the mesh figure's depth
    against the front's width), the legs together in one column a leg
    wide, on the front's axis. The arms project inside the torso's
    depth, so none shows. A second pose here contradicts the front,
    and meshes built from contradicting views multiply them into fins
    and crosses (#874)."""
    d.ellipse(list(FIGURE_HEAD), fill=fill)                 # head
    d.polygon([(108, 45), (99, 52), (108, 59)], fill=fill)  # nose
    d.rectangle([115, 68, 141, 160], fill=fill)              # torso, at its depth
    d.rectangle([120, 160, 136, 238], fill=fill)             # the legs, together


def view_left(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _profile(ImageDraw.Draw(im), FIGURE)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def view_right(path: Path) -> Path:
    """The left view mirrored, as the back view mirrors the front."""
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _profile(ImageDraw.Draw(im), FIGURE)
    im = im.transpose(Image.FLIP_LEFT_RIGHT)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def guide(path: Path) -> Path:
    """The guide fixture in production's shape: 512x512 with an alpha
    channel — the figure opaque, the ground transparent, as a Blender
    guide render comes. (An opaque card forces the guide checker onto
    its coarser luminance fallback.)"""
    im = Image.new("RGBA", (GUIDE_SIZE, GUIDE_SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    s = GUIDE_SIZE // SIZE

    def box(coords):
        return [c * s for c in coords]

    fill = (70, 70, 75, 255)
    d.ellipse(box([108, 28, 148, 68]), fill=fill)
    d.rectangle(box([104, 68, 152, 160]), fill=fill)
    d.rectangle(box([146, 74, 196, 88]), fill=fill)
    d.rectangle(box([90, 74, 106, 130]), fill=fill)
    d.rectangle(box([108, 160, 124, 238]), fill=fill)
    d.rectangle(box([132, 160, 148, 238]), fill=fill)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


# The frames strip's cell count: the frames case's declared frame count
# (caseasks' FRAMES_COUNT), restated here because the fixture is drawn
# before any case exists — the two must agree, and the smoke tests pin
# the strip's shape against the case's run size.
GUIDE_STRIP_CELLS = 4


def guide_strip(path: Path) -> Path:
    """The guide laid out as a frames strip: the same figure once per
    frame cell, at the frames case's run geometry (four 256x256 cells in
    a 1024x256 strip), in the guide's own shape — figure opaque, ground
    transparent. A frames run feeds this as its control picture: the
    workflow's one control image spans the whole strip, so a single
    square guide fed whole would stand stretched across every cell and
    no cell would be conditioned on the pose it is judged against
    (issue #3235)."""
    cell = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    _figure(ImageDraw.Draw(cell), (70, 70, 75, 255))
    im = Image.new("RGBA", (SIZE * GUIDE_STRIP_CELLS, SIZE), (0, 0, 0, 0))
    for i in range(GUIDE_STRIP_CELLS):
        im.paste(cell, (i * SIZE, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def mask(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    ImageDraw.Draw(im).ellipse([64, 64, 192, 192], fill=(255, 255, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def grass(path: Path) -> Path:
    """A grass material picture: a green ground covered in short strokes,
    the first of the Wang case's two materials."""
    rng = np.random.default_rng(7)
    base = np.zeros((SIZE, SIZE, 3), dtype=np.uint8)
    base[:, :] = (52, 110, 40)
    im = Image.fromarray(base, "RGB")
    d = ImageDraw.Draw(im)
    for _ in range(2600):
        x, y = int(rng.integers(0, SIZE)), int(rng.integers(0, SIZE))
        g = int(rng.integers(120, 200))
        d.line([x, y, x + int(rng.integers(-2, 3)), y - int(rng.integers(4, 10))],
               fill=(int(g * 0.55), g, int(g * 0.3)))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def stone(path: Path) -> Path:
    """A stone material picture: grey flagstones with darker gaps — the
    second Wang material, visibly a different surface from the grass."""
    rng = np.random.default_rng(11)
    im = Image.new("RGB", (SIZE, SIZE), (52, 52, 55))
    d = ImageDraw.Draw(im)
    for row in range(4):
        for col in range(4):
            x0, y0 = col * 64 + 4, row * 64 + 4
            tone = int(rng.integers(120, 165))
            d.rounded_rectangle([x0, y0, x0 + 56, y0 + 56], radius=10,
                                fill=(tone, tone, tone + 6))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def mesh(path: Path) -> Path:
    """A one-body strip mesh that passes the mesh checks (the test suites'
    tower shape): ten rungs up one column, triangulated."""
    from depthdriver.mesh import glb

    pts = []
    for i in range(10):
        pts.append((0.0, (i + 0.5) / 10, 0.0))
        pts.append((0.1, (i + 0.5) / 10, 0.0))
    faces = []
    for i in range(9):
        a, b, c, dd = 2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 3
        faces.append((a, b, c))
        faces.append((b, dd, c))
    path.parent.mkdir(parents=True, exist_ok=True)
    return glb.write_glb(path, np.array(pts, dtype=np.float32), np.array(faces, dtype=np.uint64))


def figure_mesh(path: Path) -> Path:
    """A coarse mesh of the same standing figure the silhouette and guide
    draw — head, torso, arms, legs as boxes, in the figure's own pose (one
    arm raised). A refine run pairs it with the figure picture, so the two
    inputs describe one object."""
    from depthdriver.mesh import glb

    # (x centre, y centre, z centre, x size, y size, z size); y up, the
    # figure stands 2 units tall with its feet at 0, facing +z.
    boxes = [
        (0.0, 1.78, 0.0, 0.34, 0.34, 0.34),      # head
        (0.0, 1.22, 0.0, 0.44, 0.78, 0.24),      # torso
        (0.48, 1.52, 0.0, 0.42, 0.12, 0.12),     # raised arm
        (-0.33, 1.28, 0.0, 0.12, 0.48, 0.12),    # lowered arm
        (-0.11, 0.42, 0.0, 0.15, 0.84, 0.15),    # leg
        (0.11, 0.42, 0.0, 0.15, 0.84, 0.15),     # leg
    ]
    pts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    for cx, cy, cz, sx, sy, sz in boxes:
        base = len(pts)
        for dx in (-sx / 2, sx / 2):
            for dy in (-sy / 2, sy / 2):
                for dz in (-sz / 2, sz / 2):
                    pts.append((cx + dx, cy + dy, cz + dz))
        # The 12 triangles of one box, over its 8 corners (x, y, z bits).
        for a, b, c in ((0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5),
                        (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
                        (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)):
            faces.append((base + a, base + b, base + c))
    path.parent.mkdir(parents=True, exist_ok=True)
    return glb.write_glb(path, np.array(pts, dtype=np.float32), np.array(faces, dtype=np.uint64))


# The file each fixture is written to under a fixtures folder — one table
# for build() and write_fixture both, so the two can never disagree about
# what a fixture's name means or where its bytes land.
_FILES = {"card": "card.png", "card512": "card-512.png", "card1024": "card-1024.png",
          "noised_card": "noised-card.png", "blocks": "blocks.png",
          "speckled": "speckled.png", "tones": "tones.png", "fake": "fake.png",
          "review": "review.json", "silhouette": "silhouette.png",
          "view_front": "view-front.png", "view_left": "view-left.png",
          "view_back": "view-back.png", "view_right": "view-right.png",
          "guide": "guide.png", "guide_strip": "guide-strip.png",
          "mask": "mask.png", "grass": "grass.png",
          "stone": "stone.png", "mesh": "mesh.glb", "figure_mesh": "figure-mesh.glb"}


def write_fixture(name: str, folder: Path) -> Path:
    """One fixture by name, written under `folder` — the single-fixture
    door build() is built on, so a caller that needs one fixture's drawn
    bytes (the fingerprint's material hash, in smoke/cases.py) renders
    exactly what a sweep would feed."""
    writers = {"card": lambda p: card(p), "card512": lambda p: card(p, 512),
               "card1024": lambda p: card(p, 1024), "noised_card": noised_card,
               "blocks": blocks, "speckled": speckled, "tones": tones, "fake": fake,
               "review": review, "silhouette": silhouette, "view_front": view_front,
               "view_left": view_left, "view_back": view_back, "view_right": view_right,
               "guide": guide, "guide_strip": guide_strip, "mask": mask, "grass": grass, "stone": stone,
               "mesh": mesh, "figure_mesh": figure_mesh}
    if name not in writers:
        raise ValueError(f"no fixture named {name}")
    folder.mkdir(parents=True, exist_ok=True)
    return writers[name](folder / _FILES[name])


def build(folder: Path) -> dict[str, Path]:
    """Every fixture, written under `folder`; returns them by name."""
    return {name: write_fixture(name, folder) for name in _FILES}


# ---- the planted grids (the grid op cases' material) -------------------------
# The grid op cases (smoke/cases.py) feed grids, not pictures: a planted grid and
# the grid it must become, written in brick notation — `#` a filled cell, `.`
# an empty one. The ops under test are deterministic from their recorded
# seed, so the expected grid is exact, cell for cell; each pair below was
# derived from the brick's own rules and is pinned by the smoke tests, so a
# rules change that moves a result moves the case's fingerprint with it (the
# grids ride in the case's run record, which is fingerprinted).
#
# What each grid is planted to prove:
#   connect  one-cell gaps — vertical, horizontal and diagonal — are
#            bridged, and nothing else in the grid changes.
#   grow     a cell with three filled neighbours fills, and so does a cell
#            with a filled opposite pair; cells with two adjacent or one
#            filled neighbour stay empty, and a solid block is untouched.
#   retract  one-cell-wide spurs on a solid body retract tip-first over the
#            brick's repeats; every body cell has two or more filled
#            neighbours and survives.
#   smooth   a lone cell and a tip are removed; a one-cell hole and a notch
#            are filled. The tip sits on the grid's last rows, where the
#            notch rule cannot reach the cell under it first.
#   sprinkle from the smoke seed: two new cells land beside a planted cell
#            (the beside-a-filled-cell rule) and one lands alone (the rare
#            anywhere rule); the rest of the field stays empty.
#   cleanup  the whole recipe over one planted layout, one shared seed:
#            connect bridges a gap; sprinkle's fills then give grow two
#            cells no earlier stage could take (a three-neighbour cell
#            beside the feeder, an opposite pair completed by a stray);
#            smooth squares the connected column and marches its notch
#            fills along the spur's flanks; retract prunes the dead ends
#            the earlier stages left, the spur's tip among them. Every
#            stage changes the grid — a stage passing through silently
#            is the failure this fixture exists to catch.
#   marching a 5x5 point grid whose sixteen 2x2 neighbourhoods are exactly
#            the sixteen marching-squares masks, each once; the expected
#            grid is those masks, one hex digit per tile.
GRIDS = {
    "connect": {
        "planted": ("..............",
                    ".#............",
                    "..............",
                    ".#............",
                    "..............",
                    "....#.#.......",
                    "..............",
                    "..........#...",
                    "..............",
                    "............#."),
        "expect": ("..............",
                   ".#............",
                   ".#............",
                   ".#............",
                   "..............",
                   "....###.......",
                   "..............",
                   "..........#...",
                   "...........#..",
                   "............#."),
    },
    "grow": {
        "planted": ("...............",
                    "..#....#....#..",
                    ".#.#.......#...",
                    ".......#.......",
                    "...............",
                    "...............",
                    "...........###.",
                    ".#.........###.",
                    "...........###.",
                    "...............",
                    "..............."),
        "expect": ("...............",
                   "..#....#....#..",
                   ".###...#...#...",
                   ".......#.......",
                   "...............",
                   "...............",
                   "...........###.",
                   ".#.........###.",
                   "...........###.",
                   "...............",
                   "..............."),
    },
    "retract": {
        "planted": ("..........",
                    "...#......",
                    "...#......",
                    "..###.....",
                    "..######..",
                    "..###.....",
                    "...#......",
                    "..........",
                    ".........."),
        "expect": ("..........",
                   "..........",
                   "..........",
                   "..###.....",
                   "..###.....",
                   "..###.....",
                   "..........",
                   "..........",
                   ".........."),
    },
    "smooth": {
        "planted": ("................",
                    "......###..##...",
                    "..#...#.#..#....",
                    "......###.......",
                    "................",
                    "................",
                    "................",
                    "................",
                    "...##...........",
                    "....#..........."),
        "expect": ("................",
                   "......###..##...",
                   "......###..##...",
                   "......###.......",
                   "................",
                   "................",
                   "................",
                   "................",
                   "....#...........",
                   "....#..........."),
    },
    "sprinkle": {
        "planted": ("...................",
                    "...................",
                    "..#.....#.....#....",
                    "...................",
                    "...................",
                    "...................",
                    ".....#.....#.......",
                    "...................",
                    "...................",
                    "..................."),
        "expect": ("...................",
                   "..............#....",
                   "..#.....#.....#....",
                   "............#.#....",
                   "...................",
                   "...................",
                   ".....#.....#.......",
                   "...................",
                   "...................",
                   "..................."),
    },
    "cleanup": {
        "planted": (".....#................",
                    "..##..................",
                    "....#.................",
                    "......................",
                    "......................",
                    "........#.............",
                    "......................",
                    "........#.............",
                    ".................#....",
                    "......................",
                    "........###...........",
                    "........#######.......",
                    "........###...........",
                    "......................",
                    "......................"),
        "expect": (".....#................",
                   "..###.................",
                   "..###.................",
                   "......................",
                   "......................",
                   ".......##.............",
                   ".......##.............",
                   ".......##.............",
                   "................#.....",
                   "......................",
                   "........#####.........",
                   "........######........",
                   "........######........",
                   "......................",
                   "...............#......"),
    },
    "marching": {
        "planted": ("###..",
                    ".#.#.",
                    "...##",
                    ".##..",
                    "###.."),
        # The dressed tiles are corner masks 0-15, written one hex digit
        # per tile — the only fixture whose expected grid is not binary.
        "expect": ("7b58",
                   "216d",
                   "4ca3",
                   "ef90"),
        "expect_hex": True,
    },
}


def _parse_grid(rows, *, hex_digits: bool = False) -> list[list[int]]:
    if hex_digits:
        return [[int(ch, 16) for ch in row] for row in rows]
    return [[1 if ch == "#" else 0 for ch in row] for row in rows]


def grid_fixture(name: str) -> tuple[list[list[int]], list[list[int]]]:
    """A planted grid and the grid it must become, as lists of int rows.
    The pair is a case definition (see GRIDS): both halves ride in the op
    case's run record, so redrawing either re-proves the case."""
    entry = GRIDS.get(name)
    if entry is None:
        raise ValueError(f"no grid fixture named {name}")
    return (_parse_grid(entry["planted"]),
            _parse_grid(entry["expect"], hex_digits=bool(entry.get("expect_hex"))))


# ---- planted pictures (issue #1078) ---------------------------------------
#
# The picture op cases' planted material, in the GRIDS idiom: token rows,
# one character per pixel, decoded through PICTURE_TOKENS. An entry is a
# case definition — the planted rows, any auxiliary picture a path setting
# points at, and the expected outcome ride in the op case's run record, so
# redrawing any of them re-proves the case. `expect` names the outcome the
# op judge (verdicts.judge_op) holds the run to: `rows` for the first
# returned picture, `rows_list` for every returned picture in order, and
# `facts` for the returned data, matched fact for fact on the named keys.
# `scale` blows each token up to a scale-by-scale block (the OCR word and
# the anim strip plant at reading size, not at token size).

PICTURE_TOKENS = {
    ".": (0, 0, 0, 0),          # clear
    "k": (0, 0, 0, 255),        # black
    "w": (255, 255, 255, 255),  # white
    "r": (255, 0, 0, 255),
    "g": (0, 255, 0, 255),
    "b": (0, 0, 255, 255),
    "y": (255, 255, 0, 255),
    "m": (255, 0, 255, 255),
    "c": (0, 255, 255, 255),
    "R": (200, 32, 32, 255),    # palette-bucket reds/greens/blues: distinct
    "G": (32, 200, 32, 255),    # 4-bit buckets, so the palette facts are
    "B": (32, 32, 200, 255),    # exact shares, never bucket averages
    "S": (220, 40, 40, 255),    # the snap pair's two palette colours,
    "U": (40, 40, 220, 255),    # named in the case's settings as hex
    "X": (200, 60, 60, 255),    # the colour-lock block
    "q": (220, 120, 120, 255),  # a red tint at saturation 0.45: over the
                                # rim check's tint floor, under its
                                # leftover floor
    "d": (32, 32, 32, 255),     # the ground the stack ops lay sheets on
}

PICTURES = {
    "flip-basic": {
        "planted": ("rk.",
                    "bkw"),
        "expect": {"rows": (".kr",
                            "wkb")},
    },
    "crop-window": {
        "planted": ("rkwb",
                    "gycm",
                    "RRGB"),
        "expect": {"rows": ("kw",
                            "yc")},
    },
    "pad-corner": {
        "planted": ("rk",
                    "wk"),
        "expect": {"rows": ("bbb",
                            "brk",
                            "bwk")},
    },
    "diff-pair": {
        "planted": ("rkw",
                    "bgr"),
        "other": ("rkw",
                  "bgy"),
        "expect": {"facts": {"status": "changed", "changed_px": 1,
                             "ratio": 0.166667, "max_delta": 255,
                             "mean_delta": 42.5, "score": 0.833333,
                             "bbox": [2, 1, 3, 2], "regions": [[2, 1, 3, 2]]}},
    },
    "info-mix": {
        "planted": ("rrbb",
                    "rr.k"),
        "expect": {"facts": {"size": [4, 2], "mode": "RGBA",
                             "alpha_pct": 87.5, "partial_alpha_pct": 0.0,
                             "box": [0, 0, 4, 2],
                             "margins": {"left": 0, "top": 0, "right": 0,
                                         "bottom": 0},
                             "palette": [{"color": "#FF0000", "percent": 57.1},
                                         {"color": "#0000FF", "percent": 28.6},
                                         {"color": "#000000", "percent": 14.3}]}},
    },
    "palette-shares": {
        "planted": ("RRRR",
                    "RRRR",
                    "GGBB",
                    "GGBB"),
        "expect": {"facts": {"colors_used": 3,
                             "dominant": [{"color": "#C82020", "percent": 50.0},
                                          {"color": "#2020C8", "percent": 25.0},
                                          {"color": "#20C820", "percent": 25.0}]}},
    },
    "group-pair": {
        "frames": (("rk",
                    "wk"),
                   ("bw",
                    "kb")),
        "expect": {"rows": ("dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "ddddddddrkddddddddbwdddddddd",
                            "ddddddddwkddddddddkbdddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd",
                            "dddddddddddddddddddddddddddd")},
    },
    "montage-pair": {
        "frames": (("rk",
                    "wk"),
                   ("bw",
                    "kb")),
        "expect": {"rows": ("ddddddd",
                            "drkdbwd",
                            "dwkdkbd",
                            "ddddddd")},
    },
    "split-sheet": {
        "planted": ("rkwb",
                    "gycm"),
        "expect": {"rows_list": (("rk",
                                  "gy"),
                                 ("wb",
                                  "cm"))},
    },
    "key-plate": {
        "planted": ("gggg",
                    "grrg",
                    "gggg"),
        "expect": {"rows": ("....",
                            ".rr.",
                            "...."),
                   "facts": {"method": "simple", "colour": "#00FF00",
                             "clear_px": 10, "opaque_px": 2}},
    },
    "plate-ring": {
        "planted": ("gggg",
                    "gbbg",
                    "gbbg",
                    "gggg"),
        "expect": {"rows": ("mmmm",
                            "mbbm",
                            "mbbm",
                            "mmmm")},
    },
    "snap-pair": {
        "frames": (("SU",
                    "US"),
                   ("SU",
                    "US")),
        "expect": {"rows_list": (("SU",
                                  "US"),
                                 ("SU",
                                  "US")),
                   "facts": {"frames": 2, "palette_size": 2, "mode": "loop",
                             "flips": 0}},
    },
    "lock-pair": {
        "frames": (("......",
                    ".XXXX.",
                    ".XXXX.",
                    ".XXXX.",
                    ".XXXX.",
                    "......"),
                   ("......",
                    ".XXXX.",
                    ".XXXX.",
                    ".XXXX.",
                    ".XXXX.",
                    "......")),
        "expect": {"rows_list": (("......",
                                  ".XXXX.",
                                  ".XXXX.",
                                  ".XXXX.",
                                  ".XXXX.",
                                  "......"),
                                 ("......",
                                  ".XXXX.",
                                  ".XXXX.",
                                  ".XXXX.",
                                  ".XXXX.",
                                  "......")),
                   "facts": {"frames": 2, "strength": 1.0, "mean_shift": 0.0,
                             "max_shift": 0.0, "matched_px": 32}},
    },
    "wfc-checker": {
        "planted": ("SUSU",
                    "USUS",
                    "SUSU",
                    "USUS"),
        "expect": {"rows": ("SUSUSU",
                            "USUSUS",
                            "SUSUSU",
                            "USUSUS",
                            "SUSUSU",
                            "USUSUS"),
                   "facts": {"patterns": 2, "seed": 1, "attempts": 1,
                             "width": 6, "height": 6, "pattern_size": 2,
                             "periodic": True}},
    },
    "rim-block": {
        "planted": (".........",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    ".qqqqqqq.",
                    "........."),
        "expect": {"facts": {"rim_px": 24, "halo_px": 24, "halo_pct": 100.0,
                             "interior_tint_pct": 100.0, "leftover_px": 0,
                             "leftover_blobs": 0, "verdict": "clean"}},
    },
    "sharpness-edge": {
        "planted": ("kkww",
                    "kkww",
                    "kkww",
                    "kkww"),
        "expect": {"facts": {"laplacian_variance": 32512.5}},
    },
    "ocr-word": {
        "planted": ("wwwwwwwwwwwwwwwwwwwwwww",
                    "wwwwwwwwwwwwwwwwwwwwwww",
                    "wwwwwwwwwwwwwwwwwwwwwww",
                    "wwwkwwwwwkwwwkkkkkkkwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkkkkkkkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwwwwkwwwwww",
                    "wwwkwwwwwkwwwkkkkkkkwww",
                    "wwwwwwwwwwwwwwwwwwwwwww",
                    "wwwwwwwwwwwwwwwwwwwwwww",
                    "wwwwwwwwwwwwwwwwwwwwwww"),
        "scale": 8,
        "expect": {"facts": {"text": "HI", "words": 1, "match": 1.0,
                             "read": "ok"}},
    },
    "anim-strip": {
        "planted": ("................................",
                    "................................",
                    "..rrrr....rrrr....rrrr....rrrr..",
                    "..rrrr....rrrr....rrrr....rrrr..",
                    "..rrrr....rrrr....rrrr....rrrr..",
                    "..rrrr....rrrr....rrrr....rrrr..",
                    "................................",
                    "................................"),
        "scale": 4,
        "expect": {"facts": {"ok": True, "frames": 4}},
    },
    "guide-frame": {
        "planted": ("......",
                    ".kkkk.",
                    ".kkkk.",
                    ".kkkk.",
                    ".kkkk.",
                    "......"),
        "expect": {"facts": {"ok": True, "iou": 1.0, "box_iou": 1.0,
                             "centroid_shift": 0.0}},
    },
}


def picture_fixture(name: str) -> dict:
    """One planted-picture fixture (see PICTURES): the whole entry rides
    in the op case's run record, so redrawing it re-proves the case."""
    entry = PICTURES.get(name)
    if entry is None:
        raise ValueError(f"no picture fixture named {name}")
    return entry


def picture_from_rows(rows, scale: int = 1) -> Image.Image:
    """Decode token rows (PICTURE_TOKENS) into an RGBA picture, each
    token a scale-by-scale block. Ragged rows and unknown tokens are
    refused in plain words — a fixture typo fails at derivation or run
    time, never as a silently wrong picture."""
    rows = [str(row) for row in rows]
    if not rows or not rows[0]:
        raise ValueError("a picture fixture needs at least one token row")
    width = len(rows[0])
    if any(len(row) != width for row in rows):
        raise ValueError("a picture fixture's rows are all one width")
    unknown = sorted({ch for row in rows for ch in row} - set(PICTURE_TOKENS))
    if unknown:
        raise ValueError(f"picture fixture tokens not in PICTURE_TOKENS: {unknown}")
    im = Image.new("RGBA", (width, len(rows)))
    im.putdata([PICTURE_TOKENS[ch] for row in rows for ch in row])
    if scale > 1:
        im = im.resize((width * scale, len(rows) * scale),
                       Image.Resampling.NEAREST)
    return im
