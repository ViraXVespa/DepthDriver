"""The background-removal judge (issue #3067): the mask a matte workflow
saves must cover the silhouette fixture's whole figure and nothing else."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.core.notproven import not_proven

MATTE_NOT_PROVEN = [
    "Whether the mask's edges are tight enough to cut a sprite from — the check proves the mask covers the figure's place, not the quality of its edge.",
]
MIN_OVERLAP = 0.8


def judge_matte(path: Path) -> dict:
    from depthdriver.smoke import fixtures

    def out(measurements: dict, problems: list[str]) -> dict:
        return {"verdict": "fail" if problems else "pass", "measurements": measurements,
                "problems": problems, "notProven": not_proven(MATTE_NOT_PROVEN)}

    try:
        with Image.open(path) as im:
            claimed = np.asarray(im.convert("L"), dtype=np.uint8) > 127
    except (OSError, ValueError) as exc:
        return out({}, [f"no readable mask was saved ({exc})"])
    figure = Image.new("L", (fixtures.SIZE, fixtures.SIZE), 0)
    fixtures._figure(ImageDraw.Draw(figure), 255)
    height, width = claimed.shape
    want = np.asarray(figure.resize((width, height), Image.NEAREST), dtype=np.uint8) > 127
    overlap = float((claimed & want).sum() / max(1, (claimed | want).sum()))
    measurements = {"width": width, "height": height, "coverage": round(float(claimed.mean()), 4),
                    "figure_iou": round(overlap, 4)}
    problems = []
    if overlap < MIN_OVERLAP:
        problems.append(f"the mask overlaps the figure by {overlap:.0%}, under {MIN_OVERLAP:.0%} — "
                        "it should cover the whole figure and none of the ground")
    return out(measurements, problems)
