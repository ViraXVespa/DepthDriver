"""Deterministic finishes (allowed outside ComfyUI): pixel finish and frame strips.

pixel(): integer nearest downscale to the game's canvas, palette snap (a palette file or N dominant colours),
hard alpha. A keyed background must already be transparent (`dd img key`). strip(): frames side by side with
the frame spec a game exporter reads.
"""
from __future__ import annotations

from PIL import Image

from depthdriver.imaging import palette as pal
from depthdriver.imaging import resize


def pixel(im: Image.Image, size: int, *, colors: int = 16, palette=None) -> Image.Image:
    im = im.convert("RGBA")
    if im.width % size or im.height % size:
        raise ValueError(f"{im.width}x{im.height} is not an integer multiple of {size}")
    if im.width // size != im.height // size:
        raise ValueError(f"{im.width}x{im.height} does not scale to a square of {size}")
    small = im if im.size == (size, size) else resize.scale_nearest(im, size=(size, size))
    snapped = pal.snap(small, pal.load_palette(palette)) if palette else pal.quantize(small, colors)
    return resize.alpha_policy(snapped, "hard")


def strip(frames: list[Image.Image]) -> tuple[Image.Image, dict]:
    """One horizontal strip of same-size frames, and its spec {count, columns, w, h, origin}."""
    if not frames:
        raise ValueError("a strip needs at least one frame")
    w, h = frames[0].size
    for f in frames:
        if f.size != (w, h):
            raise ValueError(f"frame is {f.width}x{f.height}, not {w}x{h}")
    sheet = Image.new("RGBA", (w * len(frames), h), (0, 0, 0, 0))
    for i, f in enumerate(frames):
        sheet.paste(f.convert("RGBA"), (i * w, 0))
    return sheet, {"count": len(frames), "columns": len(frames), "w": w, "h": h, "origin": [0, 0]}
