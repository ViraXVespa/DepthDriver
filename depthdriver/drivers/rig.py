"""Rig a kept body into the posed blend animate renders from, and report on the external auto-riggers.

``build_blend`` is the built-in bridge (issue #1006): it runs ``depthdriver/blender/rig_mesh.py`` on a
subject's kept body GLB — import, fit the walk skeleton to the mesh, skin with a mandatory coverage
check, prove the mesh follows the bones — and lands the blend where ``drivers.animate.blend_for``
looks. Its report carries the rig's own measurements, so a fallback or a failure is a fact in the
result, not a line in a Blender log.

The probe is the older, separate question: whether an external auto-rigger can run on this
machine. It stands in ``depthdriver/drivers/rig_probe.py`` and is imported here, so every name
this module has always carried resolves where it stood.
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from depthdriver.drivers.rig_probe import (  # noqa: F401  (the probe family
    BONES, VENV_MARKERS, has_python, probe, probe_host, weight_files,
)  # stands in the sibling; the names resolve here as they stood)


class RigError(ValueError):
    pass


BODY_STEP = "body"  # the catalog step whose kept GLB build_blend rigs by default
_NAME_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


def _name(value: str, what: str) -> str:
    value = str(value or "").strip()
    if not value or any(ch not in _NAME_OK for ch in value):
        raise RigError(f"{what} is required (letters, digits, - and _)")
    return value


def _run_rig(blender: Path, spec: dict, timeout: int | None = None) -> dict:
    """Run blender/rig_mesh.py and return its RIG_RESULT verdict as data.

    The animate harness pattern — spec JSON in a temp dir, ``blender --background`` — with one
    deliberate difference from ``drivers.animate._run_blender``: that helper raises on a nonzero
    exit, but rig_mesh reports failure as a verdict (it prints RIG_RESULT with ``ok`` false and a
    plain-words reason, then exits nonzero — measured on Blender 4.0: exit 1, the verdict on
    stdout). Parsing the verdict keeps the reason the script measured instead of a traceback tail.
    No verdict at all is the harness failure _run_blender guards against, and raises the same way.

    Bounded like the animate run (#1878): `timeout` (default:
    ``animate.blender_timeout()`` — the host file's [blender]
    timeout_seconds or BLENDER_TIMEOUT); on expiry subprocess.run kills
    the child and the run raises RigError in plain words.
    """
    from depthdriver.drivers.animate import SCRIPTS, blender_timeout

    if timeout is None:
        timeout = blender_timeout()
    with tempfile.TemporaryDirectory(prefix="dd-rig-") as tmp:
        spec_path = Path(tmp) / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        try:
            proc = subprocess.run([str(blender), "--background", "--python", str(SCRIPTS / "rig_mesh.py"),
                                   "--", str(spec_path)], capture_output=True, text=True, check=False,
                                  timeout=timeout)
        except subprocess.TimeoutExpired:
            raise RigError(f"Blender took too long and was stopped (over {timeout} seconds); "
                           "the run was killed") from None
    verdict = None
    for line in proc.stdout.splitlines():
        if line.startswith("RIG_RESULT "):
            try:
                verdict = json.loads(line[len("RIG_RESULT "):])
            except json.JSONDecodeError:
                continue
    if verdict is None:
        raise RigError((proc.stderr or proc.stdout or "blender failed")[-800:])
    return verdict


def build_blend(game, subject_id: str, *, glb: Path | None = None, host: dict | None = None) -> dict:
    """Rig a subject's kept body GLB into the posed blend ``blend_for`` looks for.

    The default GLB is the body step's keep path, ``<wip>/gen/<subject>-body.glb``; ``glb`` names
    another kept file instead. The blend lands at ``<wip>/blend/<subject>.blend`` and is never
    overwritten — an existing blend (or the ``-idle`` blend animate prefers over it) is a person's
    call, not this step's. The report is returned and also written beside the blend as
    ``<subject>-rig-report.json``: the source GLB, the weights method the rig actually used
    (``automatic``, or ``proximity`` when automatic weights left the mesh uncovered — the failed
    attempt's coverage rides along as ``auto_coverage``), the skeleton fit, the final coverage
    per bone, and the in-Blender motion measurement. A rig the script refuses — an unreadable
    GLB, weights that do not cover, a mesh that does not follow its bones — raises RigError with
    the script's own reason and leaves no blend behind.
    """
    from depthdriver.drivers import animate as animate_driver
    from depthdriver.drivers import stage

    subject_id = _name(subject_id, "subject id")
    if game.protected(subject_id, "rig"):
        raise RigError(f"{subject_id} is protected from rig")
    wip = Path(game.wip)
    if glb is not None:
        source = Path(glb)
        if not source.is_file():
            raise RigError(f"the GLB to rig is not on disk: {source}")
    else:
        source = wip / "gen" / f"{subject_id}-{BODY_STEP}.glb"
        if not source.is_file():
            raise RigError(f"no kept 3D body for {subject_id} at {source} — build the 3D body "
                           "first (the body step keeps it there)")
    folder = wip / "blend"
    dest = folder / f"{subject_id}.blend"
    if dest.exists():
        raise RigError(f"{dest.name} is already on disk")
    idle = folder / f"{subject_id}-idle.blend"
    if idle.is_file():
        raise RigError(f"{idle.name} is already on disk and animate prefers it over {dest.name} — "
                       f"a person decides which blend {subject_id} animates from")
    folder.mkdir(parents=True, exist_ok=True)
    spec = animate_driver.pose_spec(subject_id, str(dest), stage.for_game(game))
    spec["glb"] = str(source)
    spec["cycle"] = animate_driver.cycle(8)
    verdict = _run_rig(animate_driver.blender_bin(host), spec)
    if not verdict.get("ok"):
        if dest.exists():  # a failed rig never leaves a blend for animate to mistake for a good one
            dest.unlink()
        raise RigError(f"rigging {subject_id} failed: {verdict.get('reason') or 'the rig script gave no reason'}")
    if not dest.is_file():
        raise RigError("rigged blend was not written")
    coverage = verdict.get("coverage") or {}
    motion = verdict.get("motion") or {}
    report = {
        "status": "pass",
        "subject": subject_id,
        "glb": str(source),
        "blend": str(dest),
        "weights": verdict.get("weights_method") or "",
        "verts": verdict.get("verts"),
        "fit": verdict.get("fit") or {},
        "coverage": {"verts": coverage.get("verts"), "unweighted": coverage.get("unweighted"),
                     "per_bone": coverage.get("per_bone") or {}},
        "motion": {"max": motion.get("max"), "mean": motion.get("mean"),
                   "moved_fraction": motion.get("moved_fraction")},
    }
    if verdict.get("auto_coverage") is not None:
        report["auto_coverage"] = verdict["auto_coverage"]
    if verdict.get("auto_error"):
        report["auto_error"] = verdict["auto_error"]
    (folder / f"{subject_id}-rig-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


__all__ = ["BONES", "BODY_STEP", "RigError", "VENV_MARKERS", "build_blend", "has_python", "probe",
           "probe_host", "weight_files"]
