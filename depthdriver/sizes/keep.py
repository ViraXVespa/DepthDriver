"""One judged run, and the keeping of its made picture.

Split out of the size runner under DD #2023's file-cap cutback,
verbatim: a repetition's verdict (the smoke runner's exceptions
folded the way a sweep folds them) and the finish (each made
picture brought down to the pair's draw size and kept beside it,
so what is measured is what a person later opens).
"""
from __future__ import annotations

import shutil
from pathlib import Path

from depthdriver.comfy.client import ComfyCancelled
from depthdriver.smoke import runner as smoke_runner

from . import measure, store as store_mod, suite


def _one_run(case, game, client, fixture_paths: dict, out_root: Path, seed: int,
             cancelled=None) -> tuple[dict, list[Path]]:
    """One repetition of one case: (verdict, output paths), with the
    smoke runner's exceptions folded the way a sweep folds them — a
    broken run is a finding (a fail record), never a sunk batch. A
    cancel propagates."""
    try:
        return smoke_runner._run_workflow_case(case, game, client, fixture_paths,
                                               out_root, cancelled=cancelled, seed=seed)
    except (smoke_runner.CaseInterrupted, ComfyCancelled):
        raise
    except Exception as exc:  # noqa: BLE001 — a broken run is a finding
        return ({"verdict": "fail", "measurements": {}, "notProven": [],
                 "problems": [f"{type(exc).__name__}: {exc}"], "request": None}, [])


def _keep(batch_id: str, pair: suite.Pair, ask: suite.Ask, seed: int,
          made: Path, store_file: Path) -> tuple[list[dict], Path, Path | None]:
    """Copy a run's made picture into the batch's artifact folder and
    finish it there: the draw-size picture is made from the kept copy,
    so what is measured is what a person later opens. Returns the
    artifact references, the kept made picture, and the finished
    picture's path (None when the made picture does not decode)."""
    root = store_mod.artifacts_root(store_file) / batch_id / pair.id / ask.id
    root.mkdir(parents=True, exist_ok=True)
    kept_made = root / f"seed-{seed}-make{made.suffix}"
    shutil.copyfile(made, kept_made)
    refs = [{"name": kept_made.name, "role": "made",
             "path": f"size-artifacts/{batch_id}/{pair.id}/{ask.id}/{kept_made.name}"}]
    finished = measure.finish(kept_made, pair.draw, root / f"seed-{seed}-draw.png")
    if finished is not None:
        refs.append({"name": finished.name, "role": "finished",
                     "path": f"size-artifacts/{batch_id}/{pair.id}/{ask.id}/{finished.name}"})
    return refs, kept_made, finished
