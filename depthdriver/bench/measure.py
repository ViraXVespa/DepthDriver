"""Benchmark measurements and scores: pure functions over run records and
kept pictures, so the scoring can be tested without a model run.

The measures reuse the repo's existing primitives rather than inventing
new ones: palette proximity in OKLab at the animation QA drift checker's
own distance (imaging/animqa.py's DRIFT_DE), and cross-run consistency
from that same checker's drift measurements (off-palette share against
the first run's palette, accent retention).
"""
from __future__ import annotations

import statistics
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.imaging import animqa
from depthdriver.imaging.color import rgb_to_oklab

# The distance the drift checker calls "the same colour" — one threshold
# for every palette measure in the repo, so adherence and drift agree.
PALETTE_DE = animqa.DRIFT_DE


def _hex_rgb(text: str) -> tuple[int, int, int]:
    text = text.lstrip("#")
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def palette_adherence(path: Path, palette: tuple[str, ...]) -> float | None:
    """The share of a picture's pixels within PALETTE_DE (OKLab) of a
    palette colour. None when the picture does not decode. The picture is
    sampled at most 256x256 — adherence is a population share, and the
    sample keeps the measure fast on 1024px outputs."""
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((256, 256))
            px = np.asarray(im, dtype=np.uint8).reshape(-1, 3)
    except (OSError, ValueError):
        return None
    if not len(px):
        return None
    centres = rgb_to_oklab(np.array([_hex_rgb(h) for h in palette], dtype=np.uint8)).astype(np.float64)
    lab = rgb_to_oklab(px).astype(np.float64)
    d = np.sqrt(((lab[:, None, :] - centres[None]) ** 2).sum(-1)).min(axis=1)
    return round(float((d <= PALETTE_DE).mean()), 4)


def consistency(paths: list[Path]) -> dict | None:
    """How consistently a task's runs drew the same subject: the drift
    checker over the run outputs (first output as the reference). Returns
    {off_palette_worst, accent_retention} or None when fewer than two
    outputs decode at one size — an absent measure, never an invented one."""
    images: list[Image.Image] = []
    for p in paths:
        try:
            with Image.open(p) as im:
                images.append(im.convert("RGBA").copy())
        except (OSError, ValueError):
            continue
    if len(images) < 2:
        return None
    size = statistics.mode(im.size for im in images)
    images = [im for im in images if im.size == size]
    if len(images) < 2:
        return None
    try:
        drift = animqa.check_drift(images)
    except (ValueError, IndexError):
        return None
    m = drift.get("measurements") or {}
    shares = m.get("off_palette_shares") or []
    return {"off_palette_worst": max(shares) if shares else None,
            "accent_retention": m.get("accent_retention")}


def score_runs(runs: list[dict]) -> dict:
    """The headline scores for one task's repeated runs: accuracy (the pass
    share of the judged runs — unjudged and errored runs are counted, not
    silently dropped), median seconds, and the peak VRAM any run used."""
    judged = [r for r in runs if r.get("verdict") in ("pass", "fail")]
    passed = [r for r in judged if r["verdict"] == "pass"]
    seconds = [r["seconds"] for r in runs if isinstance(r.get("seconds"), (int, float))]
    vrams = [r["vram_mib"] for r in runs if isinstance(r.get("vram_mib"), int)]
    return {
        "runs": len(runs),
        "judged": len(judged),
        "passed": len(passed),
        "accuracy": round(len(passed) / len(judged), 4) if judged else None,
        "median_seconds": round(statistics.median(seconds), 2) if seconds else None,
        "peak_vram_mib": max(vrams) if vrams else None,
    }


def score_tune(report: dict) -> dict:
    """The tune task's score from the tune report: iterations to approval
    (turns) when the loop passed; the stop word otherwise, in plain words."""
    status = report.get("status")
    return {"status": status,
            "turns": report.get("turns") if status == "pass" else None,
            "limit": report.get("limit")}
