"""2D animation frames from a subject's approved picture (issue #3044).

A sprite-route subject has no 3D model to pose, so its clips are made by
moving the picture itself: the whole figure bobs, sways, lunges, recoils or
falls, and when the subject has a cutout rig (`drivers/cutout.py`) each of
the rig's parts also swings about its pivot. Nothing here draws new pixels;
every frame is the approved picture's own pixels, moved.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image

FRAMES = 8
FPS = 8
LOOPS = ("idle", "walk", "run", "talk")
LIMBS = ("arm", "leg", "hand", "foot", "boot", "wing", "tail", "weapon", "sword", "paw", "claw")


def _pose(clip: str, t: float) -> dict:
    """The whole figure's pose at `t` (0 to 1) of a clip. Offsets are shares of the figure's height."""
    wave = math.sin(2 * math.pi * t)
    pulse = math.sin(math.pi * t)
    pose = {"dx": 0.0, "dy": 0.0, "sx": 1.0, "sy": 1.0, "turn": 0.0, "alpha": 1.0, "flash": 0.0, "swing": 0.0}
    if clip == "walk":
        pose.update(dy=-0.03 * abs(wave), turn=2.5 * wave, swing=14 * wave)
    elif clip == "run":
        pose.update(dy=-0.06 * abs(wave), turn=4 * wave, sy=1 + 0.03 * abs(wave), swing=24 * wave)
    elif clip == "attack":
        pose.update(dx=0.08 * pulse, sx=1 + 0.08 * pulse, sy=1 + 0.08 * pulse, turn=-8 * pulse, swing=35 * pulse)
    elif clip == "hurt":
        pose.update(dx=-0.05 * pulse + 0.015 * math.sin(6 * math.pi * t), flash=0.6 * pulse, swing=-10 * pulse)
    elif clip == "death":
        pose.update(turn=70 * t, dy=0.05 * t, alpha=1 - 0.85 * t, swing=-15 * t)
    elif clip == "talk":
        pose.update(dy=-0.012 * abs(wave), sy=1 + 0.015 * abs(wave), swing=6 * wave)
    else:  # idle, and any clip named otherwise
        pose.update(sy=1 + 0.02 * wave, sx=1 - 0.01 * wave, swing=3 * wave)
    return pose


def load_rig(folder: Path) -> list[dict] | None:
    """A cutout rig's layers back to front, or None when the folder holds no whole rig."""
    data = Path(folder) / "parts.json"
    if not data.is_file():
        return None
    try:
        doc = json.loads(data.read_text(encoding="utf-8"))
        rows = [{"name": "rest", "file": doc["rest"]["file"], "pivot": None}]
        rows += sorted(doc["parts"], key=lambda p: p["order"])
        out = []
        for row in rows:
            with Image.open(Path(folder) / row["file"]) as im:
                out.append({"name": row["name"], "pivot": row.get("pivot"), "image": im.convert("RGBA")})
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _figure(picture: Image.Image, rig: list[dict] | None, swing: float) -> Image.Image:
    if not rig:
        return picture
    out = Image.new("RGBA", rig[0]["image"].size, (0, 0, 0, 0))
    side = 1
    for layer in rig:
        im = layer["image"]
        name = layer["name"].lower()
        if layer["pivot"] and swing:
            limb = any(word in name for word in LIMBS)
            angle = swing * side if limb else swing * 0.2
            if limb:
                side = -side
            im = im.rotate(angle, resample=Image.BICUBIC, center=tuple(layer["pivot"]))
        out.alpha_composite(im)
    return out


def _place(figure: Image.Image, box: tuple[int, int, int, int], pose: dict) -> Image.Image:
    """The figure moved by `pose` about the middle of its feet."""
    x0, y0, x1, y1 = box
    height = max(1, y1 - y0)
    fx, fy = (x0 + x1) / 2, float(y1)
    a = math.radians(pose["turn"])
    c, s = math.cos(a), math.sin(a)
    # Forward: scale, turn, then shift. PIL's affine wants the inverse.
    m = np.array([[c * pose["sx"], -s * pose["sy"]], [s * pose["sx"], c * pose["sy"]]])
    inv = np.linalg.inv(m)
    tx, ty = fx + pose["dx"] * height, fy + pose["dy"] * height
    ox, oy = np.array([fx, fy]) - inv @ np.array([tx, ty])
    out = figure.transform(figure.size, Image.AFFINE, (*inv[0], ox, *inv[1], oy), resample=Image.BICUBIC)
    if pose["flash"] or pose["alpha"] < 1:
        arr = np.asarray(out).astype(np.float32)
        arr[..., :3] += (255 - arr[..., :3]) * pose["flash"]
        arr[..., 3] *= pose["alpha"]
        out = Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGBA")
    return out


def render(picture: Image.Image, clip: str, *, size: int, rig: list[dict] | None = None,
           frames: int = FRAMES) -> list[Image.Image]:
    """`frames` square frames of `clip`, the figure standing in the middle of a `size` canvas."""
    picture = picture.convert("RGBA")
    base = _figure(picture, rig, 0.0)
    box = base.getchannel("A").point(lambda v: 255 if v >= 128 else 0).getbbox()
    if box is None:
        raise ValueError("the picture has no figure to animate: every pixel is transparent")
    # Fit the figure into the canvas with room around it to move.
    w, h = box[2] - box[0], box[3] - box[1]
    scale = (size * 0.8) / max(w, h)
    fw, fh = max(1, round(w * scale)), max(1, round(h * scale))
    left, top = (size - fw) // 2, size - fh - round(size * 0.08)

    def fit(im: Image.Image) -> Image.Image:
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(im.crop(box).resize((fw, fh), Image.LANCZOS), (left, top))
        return canvas

    if rig:
        rig = [{"name": r["name"], "image": fit(r["image"]),
                "pivot": None if not r["pivot"] else (left + (r["pivot"][0] - box[0]) * scale,
                                                      top + (r["pivot"][1] - box[1]) * scale)} for r in rig]
    fitted = fit(base)
    spot = (left, top, left + fw, top + fh)
    looping = clip in LOOPS or clip not in ("attack", "hurt", "death")
    out = []
    for i in range(frames):
        t = i / frames if looping else i / max(1, frames - 1)
        pose = _pose(clip, t)
        out.append(_place(_figure(fitted, rig, pose["swing"]), spot, pose))
    return out
