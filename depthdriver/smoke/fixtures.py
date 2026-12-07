"""The synthetic inputs a smoke sweep feeds the workflows: made fresh each
sweep, generic, and chosen so the verdicts have something to measure.

- `card` — a colour test card: saturated shapes on a flat ground. Edits and
  denoise runs get a picture whose colourfulness is known, so a grayscale
  output is a finding, not an opinion.
- `silhouette` — one solid figure on a flat magenta ground, the shape the
  recipes ask a generator for. Mesh runs build from it.
- `guide` — the same figure as a flat silhouette on a plain ground: the
  guide a guide-redraw run must keep.
- `mask` — black with one white disc: the red channel is what the masked
  workflows read.
- `mesh` — a small one-body .glb, written with DepthDriver's own writer.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

SIZE = 256
MAGENTA = (255, 0, 255)


def card(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), (24, 120, 60))
    d = ImageDraw.Draw(im)
    d.rectangle([16, 16, 110, 110], fill=(230, 40, 30))
    d.ellipse([140, 30, 235, 125], fill=(30, 80, 235))
    d.polygon([(60, 240), (130, 140), (200, 240)], fill=(245, 200, 25))
    d.rectangle([150, 160, 240, 245], fill=(150, 40, 200))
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
    _figure(ImageDraw.Draw(im), (235, 220, 200))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def guide(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), (210, 210, 205))
    _figure(ImageDraw.Draw(im), (70, 70, 75))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def mask(path: Path) -> Path:
    im = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    ImageDraw.Draw(im).ellipse([64, 64, 192, 192], fill=(255, 255, 255))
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


def build(folder: Path) -> dict[str, Path]:
    """Every fixture, written under `folder`; returns them by name."""
    return {"card": card(folder / "card.png"), "silhouette": silhouette(folder / "silhouette.png"),
            "guide": guide(folder / "guide.png"), "mask": mask(folder / "mask.png"),
            "mesh": mesh(folder / "mesh.glb")}
