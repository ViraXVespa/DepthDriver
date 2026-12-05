"""One camera, one light and one world scale for Blender captures, from the game's export sizes.

Characters, props, tiles and effects read this record so everything is drawn at the same pixels per unit.
A HUD icon is front-on and does not use the world camera. This module does not launch Blender.
"""
from __future__ import annotations

ORTHO_SCALE = 4
WALK_FRAMES = 8


def world(canvas_px: int, *, ortho_scale: int = ORTHO_SCALE, frames: int = WALK_FRAMES) -> dict:
    """The shared capture record. Pixels per unit is the canvas over the ortho scale."""
    if canvas_px % ortho_scale:
        raise ValueError(f"canvas {canvas_px} does not divide by the camera scale {ortho_scale}")
    return {"id": "world",
            "camera": {"id": "world-ortho", "type": "ORTHO", "ortho_scale": ortho_scale, "location": (0.0, -6.0, 0.9),
                       "euler_x": 1.5707963267948966},
            "light": {"id": "flat", "kind": "FLAT", "shadows": False},
            "pixels_per_unit": canvas_px // ortho_scale, "canvas": canvas_px, "alpha": "straight", "filter": "nearest",
            "frames": frames}


def hud(canvas_px: int) -> dict:
    return {"id": "hud", "front": True, "camera": {"id": "front", "orbit": False}, "canvas": canvas_px,
            "alpha": "straight", "filter": "nearest"}


def for_game(game) -> dict:
    return world(int(game.export.get("canvas_px") or 128))


def capture_spec(record: dict, out: str, frames: int, lift: float = 0.0, probe: str = "") -> dict:
    """What a Blender capture script reads: output, size, camera, light, frames."""
    cam = record["camera"]
    return {"out": out, "size": record["canvas"], "ortho_scale": cam["ortho_scale"], "cam_x": cam["location"][0],
            "cam_y": cam["location"][1], "cam_z": cam["location"][2], "cam_rx": cam["euler_x"],
            "light": record["light"]["kind"], "alpha": record["alpha"], "filter": record["filter"], "frames": frames,
            "lift": lift, "probe": probe, "record": record["id"]}
