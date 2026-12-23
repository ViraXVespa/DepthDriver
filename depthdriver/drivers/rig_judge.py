"""Judge a finished rigged blend: the rig seat's bridge (DD #2709).

``judge_blend`` runs ``depthdriver/blender/rig_judge_measure.py`` on
a skinned .blend — the rig stage's output, or any rigged artefact of
its shape — and settles the seat's claims over the measurement with
``depthdriver/blender/rig_judge.py``'s pure judge. The blend is posed
under the animate stage's authored walk rows (``drivers.animate.cycle``),
the same rows the line ships from. ``base`` names the rig's base
artefact where one stands (a corpus enrolment, a subject's declared
reference): the fit-state claims and the crossed-weights margin read
against it, and read indeterminate without one.

The verdict is the judge's own dict: a headline that states its
scope, the corroborated claims, and every claim's determination with
its measurements. Until the seat's bar over DD #2708's corpus stands
earned on DD #2709's record, verdicts from this bridge count for
nothing — the seat may be built and exercised, and that is all.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from depthdriver.blender import rig_judge


class RigJudgeError(RuntimeError):
    """The measurement could not be taken or read."""


def measure_blend(blender: Path, blend: Path, rows: list[dict],
                  frame_height: float | None = None) -> dict:
    """Run rig_judge_measure.py on one blend and return its record.

    The animate harness pattern — inputs in a temp dir,
    ``blender --background`` — parsing the RIG_JUDGE_MEASURE line the
    script prints. No record at all is a harness failure and raises
    with the output's tail, as _run_rig does for the rig stage.
    ``frame_height`` frames the head band (the base's height, when
    the blend is measured for a proportion read against that base);
    the record names the frame it was taken under.
    """
    from depthdriver.drivers.animate import SCRIPTS

    with tempfile.TemporaryDirectory(prefix="dd-rig-judge-") as tmp:
        cycle_path = Path(tmp) / "cycle.json"
        cycle_path.write_text(json.dumps({"rows": rows}), encoding="utf-8")
        out_path = Path(tmp) / "measure.json"
        argv = [str(blender), "--background", "--python",
                str(SCRIPTS / "rig_judge_measure.py"), "--",
                str(blend), str(cycle_path), str(out_path)]
        if frame_height is not None:
            argv.append(repr(float(frame_height)))
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
    record = None
    for line in proc.stdout.splitlines():
        if line.startswith("RIG_JUDGE_MEASURE "):
            try:
                record = json.loads(line[len("RIG_JUDGE_MEASURE "):])
            except json.JSONDecodeError:
                continue
    if record is None:
        raise RigJudgeError((proc.stderr or proc.stdout or "blender failed")[-800:])
    return record


def judge_blend(blend: Path, base: Path | None = None, *,
                host: dict | None = None, lines: dict | None = None) -> dict:
    """Judge one rigged blend, against its named base where one stands.

    Returns the pure judge's verdict dict, with the artefact paths
    the verdict was read from carried beside it.
    """
    from depthdriver.drivers import animate as animate_driver

    blender = animate_driver.blender_bin(host)
    rows = animate_driver.cycle(8)
    base_measure = measure_blend(blender, Path(base), rows) if base is not None else None
    frame = base_measure["height"] if base_measure is not None else None
    measure = measure_blend(blender, Path(blend), rows, frame)
    verdict = rig_judge.judge_rig(measure, base_measure, lines)
    verdict["blend"] = str(blend)
    verdict["base"] = str(base) if base is not None else None
    return verdict


__all__ = ["RigJudgeError", "measure_blend", "judge_blend"]
