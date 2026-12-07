"""The synthetic inputs a smoke sweep feeds the workflows: made fresh each
sweep, generic, and chosen so the verdicts have something to measure.

- `card` — a colour test card: saturated shapes on a flat ground. Edits and
  denoise runs get a picture whose colourfulness is known, so a grayscale
  output is a finding, not an opinion. Its content is known exactly
  (CARD_SHAPES, CARD_COLOURS), so the review case's answer can be checked
  against it. `card512` / `card1024` are the same card drawn at those
  sizes, for the repaints that come back at the size they were fed and
  work far under it if fed the small card.
- `silhouette` — one solid figure on a flat magenta ground, the shape the
  recipes ask a generator for. Mesh runs build from it.
- `view_front` / `view_left` / `view_back` / `view_right` — the same figure
  from four sides, drawn differently per side (a back view's raised arm
  swaps sides; a profile is narrow, with its legs in stride). Multi-view
  mesh runs get one per slot, the way a real subject's views differ.
- `guide` — the same figure as a flat silhouette with an alpha channel at
  512x512: the guide a guide-redraw run must keep, in the shape production
  guides come in (a render with transparency, not an opaque card).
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


def card(path: Path, size: int = SIZE) -> Path:
    """The test card, drawn at `size`: the same shapes in the same places
    at any size, so a case can feed it at the size its model works at
    (an img2img repaint comes back at the size it was fed)."""
    s = size / SIZE
    im = Image.new("RGB", (size, size), (24, 120, 60))
    d = ImageDraw.Draw(im)
    d.rectangle([16 * s, 16 * s, 110 * s, 110 * s], fill=(230, 40, 30))
    d.ellipse([140 * s, 30 * s, 235 * s, 125 * s], fill=(30, 80, 235))
    d.polygon([(60 * s, 240 * s), (130 * s, 140 * s), (200 * s, 240 * s)], fill=(245, 200, 25))
    d.rectangle([150 * s, 160 * s, 240 * s, 245 * s], fill=(150, 40, 200))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def _figure(d: ImageDraw.ImageDraw, fill) -> None:
    """One standing figure, centred: head, torso, legs. Deliberately asymmetric
    (one arm raised) so a flipped or doubled output is easy to spot."""
    d.ellipse([108, 28, 148, 68], fill=fill)                    # head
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


def _profile(d: ImageDraw.ImageDraw, fill, *, facing_left: bool) -> None:
    """The figure in profile: a narrow body, head over the torso, one arm
    hanging, the legs in stride — a side view's genuinely different shape."""
    cx = 128
    d.ellipse([cx - 16, 28, cx + 16, 68], fill=fill)                       # head
    d.rectangle([cx - 13, 68, cx + 13, 160], fill=fill)                    # torso
    d.rectangle([cx - 6, 74, cx + 4, 140], fill=fill)                      # hanging arm
    if facing_left:
        d.polygon([(cx - 10, 160), (cx + 6, 160), (cx - 34, 238), (cx - 18, 238)], fill=fill)   # front leg, forward
        d.polygon([(cx - 6, 160), (cx + 10, 160), (cx + 30, 238), (cx + 46, 238)], fill=fill)    # back leg, trailing
    else:
        d.polygon([(cx - 10, 160), (cx + 6, 160), (cx + 18, 238), (cx + 34, 238)], fill=fill)
        d.polygon([(cx - 6, 160), (cx + 10, 160), (cx - 46, 238), (cx - 30, 238)], fill=fill)


def view_left(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _profile(ImageDraw.Draw(im), FIGURE, facing_left=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def view_right(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), MAGENTA)
    _profile(ImageDraw.Draw(im), FIGURE, facing_left=False)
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


def build(folder: Path) -> dict[str, Path]:
    """Every fixture, written under `folder`; returns them by name."""
    return {"card": card(folder / "card.png"),
            "card512": card(folder / "card-512.png", 512),
            "card1024": card(folder / "card-1024.png", 1024),
            "silhouette": silhouette(folder / "silhouette.png"),
            "view_front": view_front(folder / "view-front.png"),
            "view_left": view_left(folder / "view-left.png"),
            "view_back": view_back(folder / "view-back.png"),
            "view_right": view_right(folder / "view-right.png"),
            "guide": guide(folder / "guide.png"), "mask": mask(folder / "mask.png"),
            "grass": grass(folder / "grass.png"), "stone": stone(folder / "stone.png"),
            "mesh": mesh(folder / "mesh.glb"), "figure_mesh": figure_mesh(folder / "figure-mesh.glb")}
