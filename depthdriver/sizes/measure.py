"""Size-suite measurements: the finish, and the draw-size quality reading.

Pure functions over kept pictures, so the scoring can be tested without a
model run. The measures reuse the repo's existing primitives rather than
inventing new ones, the benchmark suite's rule:

- the finish is a box downscale — the exact area average, what a pixel at
  game size actually shows (the animation QA readability checker's
  choice, imaging/animqa.py, for the same reason);
- contrast is animqa's own `_contrast` (the luma spread the readability
  checker measures), taken over the whole picture — generated stills are
  opaque, so there is no alpha figure for its mask to bound, and the
  whole picture is the honest interior;
- detail is the typical step between neighbouring pixels — the quantity
  the seam score (imaging/tile.py) normalises a wrap step by;
- colour is the picture judge's own mean saturation
  (smoke/verdicts.picture_stats).
"""
from __future__ import annotations

import statistics
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.imaging import animqa
from depthdriver.imaging.tile import seam_score
from depthdriver.smoke.verdicts import picture_stats


def finish(made: Path, draw: int, dest: Path) -> Path | None:
    """The finished picture: the made picture brought down to the draw
    size, the way a game receives it. None when the made picture does
    not decode (the run's verdict already says why)."""
    try:
        with Image.open(made) as im:
            im.load()
            small = im.convert("RGB").resize((draw, draw), Image.BOX)
    except (OSError, ValueError):
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    small.save(dest)
    return dest


def _contrast(path: Path) -> float | None:
    """animqa's interior-contrast measure over the whole picture."""
    try:
        with Image.open(path) as im:
            arr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError):
        return None
    if arr.size == 0:
        return None
    mask = np.ones(arr.shape[:2], dtype=bool)
    return animqa._contrast(arr, mask)


def _detail(path: Path) -> float | None:
    """The typical step between neighbouring pixels (luma, 0-255): how
    much fine detail is present at this size."""
    try:
        with Image.open(path) as im:
            arr = np.asarray(im.convert("RGB"), dtype=np.float64)
    except (OSError, ValueError):
        return None
    if arr.shape[0] < 2 or arr.shape[1] < 2:
        return None
    luma = arr @ np.array([0.30, 0.59, 0.11])
    steps = [float(np.abs(np.diff(luma, axis=0)).mean()),
             float(np.abs(np.diff(luma, axis=1)).mean())]
    return round(float(np.mean(steps)), 3)


def _saturation(path: Path) -> float | None:
    try:
        return float(picture_stats(path)["saturation"])
    except (OSError, ValueError, KeyError):
        return None


def draw_quality(made: Path, finished: Path) -> dict:
    """How the finished draw-size picture holds up, against the made
    picture it came from. Every value is None when its picture does not
    decode — an absent measure, never an invented one."""
    made_contrast, draw_contrast = _contrast(made), _contrast(finished)
    made_sat, draw_sat = _saturation(made), _saturation(finished)
    return {
        "contrast_kept": (round(draw_contrast / made_contrast, 4)
                          if made_contrast and draw_contrast is not None else None),
        "draw_contrast": round(draw_contrast, 2) if draw_contrast is not None else None,
        "draw_detail": _detail(finished),
        "colour_kept": (round(draw_sat / made_sat, 4)
                        if made_sat and draw_sat is not None else None),
    }


def seam_at_draw(finished: Path) -> dict | None:
    """The seam checker's score of the finished draw-size tile — the
    thing the game actually repeats. None when it does not decode."""
    try:
        with Image.open(finished) as im:
            return seam_score(im.convert("RGB"))
    except (OSError, ValueError):
        return None


def _median(values: list) -> float | None:
    values = [v for v in values if isinstance(v, (int, float))]
    return round(statistics.median(values), 4) if values else None


def score_ask(runs: list[dict]) -> dict:
    """The headline scores for one ask at one pair: the benchmark scores
    (accuracy, median seconds, peak VRAM) plus the medians of the
    draw-size quality measures — and, for the tile, the seam's worst and
    median over the runs (the worst is the headline: one visible seam is
    the failure the question worries about)."""
    from depthdriver.bench.measure import score_runs

    scores = score_runs(runs)
    qualities = [r.get("draw_quality") or {} for r in runs]
    scores["draw_quality"] = {
        key: _median([q.get(key) for q in qualities])
        for key in ("contrast_kept", "draw_contrast", "draw_detail", "colour_kept")}
    worsts = [(r.get("seam") or {}).get("worst") for r in runs]
    worsts = [w for w in worsts if isinstance(w, (int, float))]
    if worsts:
        scores["seam"] = {"worst": max(worsts), "median": round(statistics.median(worsts), 3)}
    return scores
