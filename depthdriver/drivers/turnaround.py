"""Eight orthographic facings for a mesh that faces world -Y (the capture scene's convention).

Yaw 0 puts the camera on +Y and shows the back; yaw grows toward +X. Sprites are named by the direction the
nose points in the picture (down = toward the viewer).
"""
from __future__ import annotations

FACINGS = ("down", "down_left", "left", "up_left", "up", "up_right", "right", "down_right")

# Degrees. Camera position is (sin(yaw), cos(yaw)) at the body's mid height.
YAW = {"down": 180, "down_left": 135, "left": 90, "up_left": 45, "up": 0, "up_right": 315, "right": 270, "down_right": 225}

DIR_SETS = {1: ("down",), 4: ("down", "left", "up", "right"), 8: FACINGS}

# Scene nose axis, then a turnaround-sheet cell, then the camera name. The opposite nose swaps the side cameras.
_CELL_CAMERA = {
    "-y": {"front": "down", "back": "up", "left": "left", "right": "right"},
    "+y": {"front": "down", "back": "up", "left": "right", "right": "left"},
}


def yaw_for(facing: str) -> int:
    key = facing.strip().lower().replace("-", "_")
    if key not in YAW:
        raise ValueError(f"unknown facing {facing}")
    return YAW[key]


def facings_for(dirs: int) -> tuple[str, ...]:
    if dirs not in DIR_SETS:
        raise ValueError("dirs must be 1, 4, or 8")
    return DIR_SETS[dirs]


def camera_for(axis: str, cell: str) -> str:
    """Camera whose face points the same way as a turnaround cell (front, back, left, right)."""
    table = _CELL_CAMERA.get(str(axis).strip().lower())
    if table is None:
        raise ValueError(f"unknown facing axis {axis}")
    side = str(cell).strip().lower()
    if side not in table:
        raise ValueError(f"unknown cell {cell}")
    return table[side]
