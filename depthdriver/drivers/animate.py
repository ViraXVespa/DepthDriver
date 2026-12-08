"""Blender captures: render a clip from a posed blend, a block mannequin to pose, and the stand-in layer check.

Blender renders are allowed outside ComfyUI (docs/BUILD-SESSIONS.md). The scripts that run inside Blender are
``depthdriver/blender/*.py``; this module writes their JSON spec, runs ``blender --background`` and finishes the
frames (key a plate if the render is opaque, integer nearest downscale to the game's canvas, palette snap,
hard alpha), then writes one strip per facing.

Turnaround orbits the camera (1, 4 or 8 facings). Neutral renders one camera and copies that picture onto every
facing, for a blob or another object that has no front. A walk swings the limb bones on the one armature in the
posed blend (thigh/shin/foot/upper_arm .L/.R); a rest clip needs no bones. A piece name hides every other mesh, so
each clothing or body piece is a transparent frame on the same camera, pose and origin; `imaging.stack.restack`
pastes them back in capture order. A fused mesh is not split into layers.

Blender is found from the host file ``[blender] path``, then PATH and the usual install folders.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from depthdriver.drivers import finish, stage
from depthdriver.drivers.turnaround import FACINGS, facings_for, yaw_for

SCRIPTS = Path(__file__).resolve().parent.parent / "blender"
STANCES = ("turnaround", "neutral")
WALK_BONES = ("thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R", "upper_arm.L", "upper_arm.R")
STAND_PIECES = ("body", "eyes", "coat")
_SWING = 0.45
_KNEE = 0.70
_ARM = 0.35
_NAME_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


class AnimateError(ValueError):
    pass


def stance_of(value: str | None) -> str:
    """Turnaround orbits. Neutral is one picture copied onto every facing. Empty means turnaround."""
    v = str(value or "turnaround").strip().lower()
    if v not in STANCES:
        raise AnimateError(f"unknown stance {v}")
    return v


def cameras_for(stance: str, dirs: int) -> tuple[str, ...]:
    """Cameras to render. Neutral uses the front camera only."""
    named = facings_for(dirs)
    return ("down",) if stance_of(stance) == "neutral" else named


def cycle(frames: int) -> list[dict]:
    """One looping walk. Opposite legs and arms stay opposed. Hands are not in the list."""
    if frames < 3:
        raise AnimateError("a walk needs at least 3 frames")
    rows = []
    for index in range(frames):
        swing = math.sin(index / frames * math.tau)
        rows.append({
            "frame": index,
            "thigh_l": round(swing * _SWING, 4), "thigh_r": round(-swing * _SWING, 4),
            "shin_l": round(max(-swing, 0.0) * _KNEE, 4), "shin_r": round(max(swing, 0.0) * _KNEE, 4),
            "foot_l": round(-(swing * _SWING + max(-swing, 0.0) * _KNEE), 4),
            "foot_r": round(-(-swing * _SWING + max(swing, 0.0) * _KNEE), 4),
            "arm_l": round(-swing * _ARM, 4), "arm_r": round(swing * _ARM, 4),
        })
    return rows


def rest() -> list[dict]:
    return [{"frame": 0, "thigh_l": 0, "thigh_r": 0, "shin_l": 0, "shin_r": 0, "foot_l": 0, "foot_r": 0, "arm_l": 0, "arm_r": 0}]


def pose_spec(subject_id: str, dest: str, record: dict) -> dict:
    """A block mannequin with the walk bones. Bone roll stays 0, which keeps local X lateral on these bones."""
    camera = record["camera"]
    skeleton: list[dict] = []
    parts: list[dict] = [
        {"at": [0.0, 0.0, 1.08], "size": [0.62, 0.30, 0.50], "group": ""},
        {"at": [0.0, 0.0, 1.50], "size": [0.38, 0.32, 0.36], "group": ""},
    ]
    for side, sign in (("L", 1.0), ("R", -1.0)):
        skeleton.extend((
            {"name": f"thigh.{side}", "head": [sign * 0.12, 0.0, 0.85], "tail": [sign * 0.12, 0.0, 0.45], "parent": ""},
            {"name": f"shin.{side}", "head": [sign * 0.12, 0.0, 0.45], "tail": [sign * 0.12, 0.0, 0.08], "parent": f"thigh.{side}"},
            {"name": f"foot.{side}", "head": [sign * 0.12, 0.0, 0.08], "tail": [sign * 0.12, -0.16, 0.04], "parent": f"shin.{side}"},
            {"name": f"upper_arm.{side}", "head": [sign * 0.30, 0.0, 1.32], "tail": [sign * 0.30, 0.0, 0.92], "parent": ""},
        ))
        parts.extend((
            {"at": [sign * 0.12, 0.0, 0.65], "size": [0.18, 0.18, 0.40], "group": f"thigh.{side}"},
            {"at": [sign * 0.12, 0.0, 0.265], "size": [0.16, 0.16, 0.37], "group": f"shin.{side}"},
            {"at": [sign * 0.12, -0.08, 0.05], "size": [0.16, 0.24, 0.10], "group": f"foot.{side}"},
            {"at": [sign * 0.30, 0.0, 1.12], "size": [0.16, 0.16, 0.42], "group": f"upper_arm.{side}"},
        ))
    return {"dest": dest, "mesh": subject_id, "bones": list(WALK_BONES), "skeleton": skeleton, "parts": parts,
            "ortho_scale": camera["ortho_scale"], "cam_x": camera["location"][0], "cam_y": camera["location"][1],
            "cam_z": camera["location"][2], "cam_rx": camera["euler_x"]}


def clip_spec(out: Path, *, clip: str, stance: str, dirs: int, frames: int, size: int, piece: str | None = None) -> dict:
    """What depthdriver/blender/capture.py reads."""
    cams = cameras_for(stance, dirs)
    spec = {"out": str(out), "size": int(size), "cameras": list(cams), "yaws": {c: yaw_for(c) for c in cams},
            "cycle": cycle(frames) if clip == "walk" else rest(), "rest": clip != "walk", "bones": list(WALK_BONES)}
    if piece:
        spec["piece"] = piece
    return spec


def blender_bin(host: dict | None = None) -> Path:
    from depthdriver.cli.main import _blender
    from depthdriver.config.host import load_host

    host = host if host is not None else load_host()
    found = _blender(str((host.get("blender") or {}).get("path") or ""))
    if not found:
        raise AnimateError("Blender is not set up: set [blender] path in the host file (dd host)")
    return Path(found)


def _run_blender(blender: Path, script: str, spec: dict, marker: str, blend: Path | None = None) -> str:
    with tempfile.TemporaryDirectory(prefix="dd-blender-") as tmp:
        spec_path = Path(tmp) / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        args = [str(blender), "--background"]
        if blend is not None:
            copy = Path(tmp) / blend.name
            shutil.copy2(blend, copy)
            args.append(str(copy))
        args += ["--python", str(SCRIPTS / script), "--", str(spec_path)]
        proc = subprocess.run(args, capture_output=True, text=True, check=False)
    if proc.returncode != 0 or marker not in proc.stdout:
        raise AnimateError((proc.stderr or proc.stdout or "blender failed")[-800:])
    return proc.stdout


def _name(value: str, what: str) -> str:
    value = str(value or "").strip()
    if not value or any(ch not in _NAME_OK for ch in value):
        raise AnimateError(f"{what} is required (letters, digits, - and _)")
    return value


def write_pose(game, subject_id: str, *, host: dict | None = None) -> Path:
    """Write <wip>/blend/<subject>.blend: a block mannequin with walk bones. An existing blend is not replaced."""
    subject_id = _name(subject_id, "subject id")
    if game.protected(subject_id, "animate"):
        raise AnimateError(f"{subject_id} is protected from animate")
    dest = Path(game.wip) / "blend" / f"{subject_id}.blend"
    if dest.exists():
        raise AnimateError(f"{dest.name} is already on disk")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _run_blender(blender_bin(host), "pose.py", pose_spec(subject_id, str(dest), stage.for_game(game)), "POSE_RESULT")
    if not dest.is_file():
        raise AnimateError("posed blend was not written")
    return dest


def blend_for(game, subject_id: str) -> Path:
    folder = Path(game.wip) / "blend"
    for name in (f"{subject_id}-idle.blend", f"{subject_id}.blend"):
        if (folder / name).is_file():
            return folder / name
    raise AnimateError(f"no posed blend for {subject_id} in {folder}")


def finish_frame(image: Path, dest: Path, canvas: int, *, colors: int = 16, palette=None) -> None:
    """Key an opaque render, nearest-downscale to the canvas, snap the palette, hard alpha."""
    with Image.open(image) as src:
        im = src.convert("RGBA")
    if im.getextrema()[3][0] == 255:
        from depthdriver.imaging.key import key_simple
        im, _info = key_simple(im)
    dest.parent.mkdir(parents=True, exist_ok=True)
    finish.pixel(im, canvas, colors=colors, palette=palette).save(dest)


def render_clip(game, subject_id: str, *, clip: str, dirs: int = 8, frames: int = 8, stance: str | None = None,
                piece: str | None = None, host: dict | None = None, render_px: int | None = None) -> dict:
    """Render the clip, pixel-finish it to the game's canvas and write one strip per facing under
    <wip>/review/<subject>-<clip>[/<piece>]/. The blend file is a copy and is not saved."""
    clip = _name(clip, "clip name")
    piece = _name(piece, "piece name") if piece is not None else None
    if game.protected(subject_id, "animate"):
        raise AnimateError(f"{subject_id} is protected from animate")
    stance = stance_of(stance)
    canvas = int(game.export.get("canvas_px") or 128)
    size = int(render_px or game.export.get("source_px") or canvas * 4)
    named = facings_for(dirs)
    source = blend_for(game, subject_id)
    folder = Path(game.wip) / "review" / f"{subject_id}-{clip}"
    if piece:
        folder = folder / piece
    raw = folder / "raw"
    if raw.exists():
        shutil.rmtree(raw)
    raw.mkdir(parents=True)
    spec = clip_spec(raw, clip=clip, stance=stance, dirs=dirs, frames=frames, size=size, piece=piece)
    _run_blender(blender_bin(host), "capture.py", spec, "WALK_RESULT", blend=source)
    rows = spec["cycle"]
    palette = (game.config.get("style") or {}).get("palette") or None
    if palette and not Path(palette).is_absolute():
        palette = str(Path(game.content) / palette)
    written: dict[str, list[str]] = {}
    sheets: list[str] = []
    for facing in named:
        from_facing = "down" if stance == "neutral" else facing
        pixels = []
        for row in rows:
            n = int(row["frame"])
            src = raw / f"{from_facing}-{n:02d}.png"
            if not src.is_file():
                raise AnimateError(f"missing render {src.name}")
            dest = folder / f"{facing}-{n:02d}.png"
            if stance == "neutral" and facing != "down":
                shutil.copy2(folder / f"down-{n:02d}.png", dest)
            else:
                finish_frame(src, dest, canvas, palette=palette)
            pixels.append(dest)
        frames_im = [Image.open(p).convert("RGBA") for p in pixels]
        sheet, _spec = finish.strip(frames_im)
        sheet.save(folder / f"{facing}-sheet.png")
        written[facing] = [p.name for p in pixels]
        sheets.append(f"{facing}-sheet.png")
    report = {"status": "pass", "clip": clip, "stance": stance, "dirs": dirs, "frames": len(rows), "facings": written,
              "sheets": sheets, "source": source.name}
    if piece:
        report["piece"] = piece
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def render_stand_in(game, folder: Path, *, host: dict | None = None) -> dict:
    """Shoot three parented blocks with the game's capture record; check the restacked pieces match the stack."""
    folder = Path(folder)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    record = stage.for_game(game)
    spec = stage.capture_spec(record, str(folder), 3, 0.2, "hoop")
    out = _run_blender(blender_bin(host), "stand_in.py", spec, "STAND_RESULT")
    if "MISSING_PIECE" not in out:
        raise AnimateError("the stand-in script rendered a missing piece")
    bad = stand_match(folder)
    return {"status": "fail" if bad else "pass", "problems": bad, "record": record["id"],
            "pixels_per_unit": record["pixels_per_unit"], "shot": 3, "pieces": list(STAND_PIECES)}


def stand_match(folder: Path, frames: int = 3) -> list[str]:
    """Restack of the isolated sheets matches the combined frames on disk, and the eyes move with the body."""
    from depthdriver.imaging.stack import restack

    bad: list[str] = []
    try:
        for frame in range(frames):
            with Image.open(folder / f"stack-{frame:02d}.png") as s:
                stack = s.convert("RGBA")
            pieces = []
            for name in STAND_PIECES:
                with Image.open(folder / f"{name}-{frame:02d}.png") as p:
                    pieces.append(p.convert("RGBA"))
            if restack(pieces).tobytes() != stack.tobytes():
                bad.append(f"stand-in frame {frame} restack differs")
        with Image.open(folder / "eyes-00.png") as a, Image.open(folder / "eyes-01.png") as b:
            if a.convert("RGBA").tobytes() == b.convert("RGBA").tobytes():
                bad.append("stand-in eyes did not move with the body")
    except (OSError, ValueError) as exc:
        bad.append(f"stand-in compare {exc}")
    return bad


__all__ = ["FACINGS", "STANCES", "WALK_BONES", "AnimateError", "blend_for", "cameras_for", "clip_spec", "cycle",
           "finish_frame", "pose_spec", "render_clip", "render_stand_in", "stance_of", "stand_match", "write_pose"]


def pick_keyframes(frames: list[Image.Image]) -> list[int]:
    """Three reference frames of a clip: the first, the median and the most different from the first.

    Only images shaped like the first frame count as frames of the clip. A differently
    shaped image — a packed sheet read as a frame, say — is never a pick: it used to score
    a sentinel maximum for differing in shape, which crowned the sheet itself the "most
    different frame" (issue #465)."""
    if len(frames) < 3:
        raise AnimateError("a clip needs at least 3 frames to pick keyframes")
    import numpy as np

    first = np.asarray(frames[0].convert("RGBA"), dtype=np.int32)
    scores: dict[int, int] = {}
    for i, im in enumerate(frames):
        arr = np.asarray(im.convert("RGBA"), dtype=np.int32)
        if arr.shape == first.shape:
            scores[i] = int(np.abs(arr - first).sum())
    if len(scores) < 3:
        raise AnimateError("a clip needs at least 3 frames of one shape to pick keyframes")
    order = sorted(scores, key=lambda i: scores[i])
    picked: list[int] = []
    for i in (0, order[len(order) // 2], order[-1]):
        if i not in picked:
            picked.append(i)
    return picked
