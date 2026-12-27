"""Blender captures: render a clip from a posed blend, a block mannequin to pose, and the stand-in layer check.

Blender renders are allowed outside ComfyUI (docs/BUILD-SESSIONS.md). The scripts that run inside Blender are
``depthdriver/blender/*.py``; this module writes their JSON spec, runs ``blender --background`` and finishes the
frames (key a plate if the render is opaque, integer nearest downscale to the game's canvas, palette snap,
hard alpha), then writes one strip per facing.

Turnaround orbits the camera (1, 4 or 8 facings). Neutral renders one camera and copies that picture onto every
facing, for a blob or another object that has no front. A walk swings the limb bones on the one armature in the
posed blend (thigh/shin/foot/upper_arm .L/.R); a rest clip needs no bones. A talk clip rendered with a line's
viseme track (style/lipsync.py, issue #2545) swings the jaw: each frame's mouth openness is the track sampled
at that frame, and the frames after the line's end are rest — the character says the line and stops. The jaw
channel moves a `jaw` bone where the blend carries one (the block mannequin's pose spec builds one); where it
does not, the channel stands unfed and the clip's report names that, never silently. A piece name hides every other mesh, so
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

from PIL import Image, ImageChops

from depthdriver.blender import rig_math
from depthdriver.drivers import finish, stage
from depthdriver.drivers.turnaround import FACINGS, facings_for, yaw_for

SCRIPTS = Path(__file__).resolve().parent.parent / "blender"
# Motion floor for a multi-frame clip (frame_motion's measure: per facing,
# the peak share of pixels changed from the first frame; the clip's score is
# its largest facing peak). Calibration, measured on this pipeline's own
# finished frames (issue #1005): the frozen clip that prompted the gate — a
# mesh whose skinning weights failed, so the bones swung and the mesh never
# followed — scores exactly 0 on every facing. Real walks score ~2% at
# their peak facing: a kept character's walk 1.86% (its facings span
# 0.16–1.86%), the block mannequin's walk 2.37% (facings 0.37–2.37%). The
# floor sits between, at 0.1%: about twenty times under the weakest real
# clip score, and above the only frozen measurement there is, which is
# exactly nothing. Per-facing peaks ride in the report either way, so a
# single still facing stays visible to a reviewer without failing a clip
# that demonstrably moves.
MOTION_FLOOR = 0.001
STANCES = ("turnaround", "neutral")
WALK_BONES = ("thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R", "upper_arm.L", "upper_arm.R")
STAND_PIECES = ("body", "eyes", "coat")
# The frame rate a talk clip samples its line's track at, and how far
# the jaw drops at full openness (radians about its hinge): sprite
# talk is read at a dozen frames a second, and a half-radian drop is
# a mouth plainly open on a canvas-sized figure.
TALK_FPS = 12
_JAW_DROP = 0.5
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


def talk_cycle(track: dict, *, fps: int = TALK_FPS, tail: int = 3) -> list[dict]:
    """One line's talk, as per-frame rows: the limbs at rest, and a
    `mouth` channel carrying the line's viseme track (style/
    lipsync.py) sampled at each frame's centre — then `tail` rest
    frames with the mouth shut, so the clip says the line and stops
    when it ends instead of looping a generic cycle. A track with no
    spans is refused in plain words: a talk clip with no line is the
    caller's mistake to name, not a cycle to invent."""
    from depthdriver.style import lipsync

    seconds = float((track or {}).get("seconds") or 0.0)
    if not (track or {}).get("spans") or seconds <= 0:
        raise AnimateError("a talk clip needs a line's viseme track with spans "
                           "to drive it — derive one from the line's text "
                           "(style/lipsync.py) and pass it as the track")
    if fps <= 0:
        raise AnimateError("a talk clip's frame rate must be positive")
    spoken = max(1, round(seconds * fps))
    rows = []
    for index in range(spoken + max(0, tail)):
        row = dict(rest()[0])
        row["frame"] = index
        row["mouth"] = round(lipsync.openness_at(track, (index + 0.5) / fps), 4) \
            if index < spoken else 0.0
        rows.append(row)
    return rows


def pose_spec(subject_id: str, dest: str, record: dict) -> dict:
    """A block mannequin with the walk bones. Bone roll stays 0, which keeps local X lateral on these bones."""
    camera = record["camera"]
    skeleton: list[dict] = [
        {"name": "jaw", "head": [0.0, 0.02, 1.43], "tail": [0.0, -0.10, 1.36], "parent": ""},
    ]
    parts: list[dict] = [
        {"at": [0.0, 0.0, 1.08], "size": [0.62, 0.30, 0.50], "group": ""},
        {"at": [0.0, 0.0, 1.50], "size": [0.38, 0.32, 0.36], "group": ""},
        {"at": [0.0, -0.09, 1.37], "size": [0.26, 0.16, 0.13], "group": "jaw"},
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
    return {"dest": dest, "mesh": subject_id, "bones": list(WALK_BONES) + ["jaw"], "skeleton": skeleton, "parts": parts,
            "figure_height": rig_math.figure_span(parts),
            "ortho_scale": camera["ortho_scale"], "cam_x": camera["location"][0], "cam_y": camera["location"][1],
            "cam_z": camera["location"][2], "cam_rx": camera["euler_x"]}


def clip_spec(out: Path, *, clip: str, stance: str, dirs: int, frames: int, size: int, piece: str | None = None,
              track: dict | None = None, fps: int = TALK_FPS) -> dict:
    """What depthdriver/blender/capture.py reads. A talk clip with a
    line's track speaks that track (talk_cycle); a talk clip without
    one, and every other non-walk clip, rests — the track is the
    difference between saying a line and holding a pose, and it is
    never invented here."""
    cams = cameras_for(stance, dirs)
    if clip == "walk":
        rows = cycle(frames)
    elif clip == "talk" and track is not None:
        rows = talk_cycle(track, fps=fps)
    else:
        rows = rest()
    spec = {"out": str(out), "size": int(size), "cameras": list(cams), "yaws": {c: yaw_for(c) for c in cams},
            "cycle": rows, "rest": clip != "walk", "bones": list(WALK_BONES),
            "mouth": clip == "talk" and track is not None, "jaw_drop": _JAW_DROP}
    if piece:
        spec["piece"] = piece
    return spec


def blender_bin(host: dict | None = None) -> Path:
    from depthdriver.setup.discovery import _blender
    from depthdriver.config.host import load_host

    host = host if host is not None else load_host()
    found = _blender(str((host.get("blender") or {}).get("path") or ""))
    if not found:
        raise AnimateError("Blender is not set up: set [blender] path in the host file (dd host)")
    return Path(found)


# A Blender run's ceiling in seconds (#1878): generous, because a real render
# is minutes — and finite, because a hung Blender otherwise blocks its job
# forever, past the reach of Cancel, which is only read between steps. The
# host file's [blender] timeout_seconds overrides it.
BLENDER_TIMEOUT = 1800


def blender_timeout(host: dict | None = None) -> int:
    """The Blender ceiling: the host file's [blender] timeout_seconds, else BLENDER_TIMEOUT.

    A value that is not a positive whole number falls back to the default
    rather than refusing a run over a host-file typo."""
    from depthdriver.config.host import load_host

    host = host if host is not None else load_host()
    try:
        seconds = int((host.get("blender") or {}).get("timeout_seconds"))
    except (TypeError, ValueError):
        return BLENDER_TIMEOUT
    return seconds if seconds > 0 else BLENDER_TIMEOUT


def _run_blender(blender: Path, script: str, spec: dict, marker: str, blend: Path | None = None,
                 timeout: int | None = None) -> str:
    """Run one Blender script and return its stdout.

    Bounded by `timeout` (default: blender_timeout()): on expiry
    subprocess.run kills the child, and the run raises AnimateError in
    plain words instead of leaving the calling job blocked forever (#1878)."""
    if timeout is None:
        timeout = blender_timeout()
    with tempfile.TemporaryDirectory(prefix="dd-blender-") as tmp:
        spec_path = Path(tmp) / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        args = [str(blender), "--background"]
        if blend is not None:
            copy = Path(tmp) / blend.name
            shutil.copy2(blend, copy)
            args.append(str(copy))
        args += ["--python", str(SCRIPTS / script), "--", str(spec_path)]
        try:
            proc = subprocess.run(args, capture_output=True, text=True, check=False, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AnimateError(f"Blender took too long and was stopped (over {timeout} seconds); "
                               "the run was killed") from None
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


def frame_motion(frames: list[Image.Image]) -> float:
    """How much a clip's frames move, as the peak fraction of pixels changed from the first frame.

    Every later frame is compared to the first: a pixel counts as changed when any channel
    differs. Identical frames measure exactly 0. The mean-difference measure the #1005
    evidence was taken with is dominated by how much of the frame the background fills;
    the changed-pixel fraction is the same on a tight crop or a wide one, so the floor
    means the same thing for every subject."""
    if len(frames) < 2:
        return 0.0
    first = frames[0].convert("RGBA")
    peak = 0.0
    for frame in frames[1:]:
        peak = max(peak, _changed_fraction(first, frame))
    return peak


def _changed_fraction(first: Image.Image, frame: Image.Image) -> float:
    """Fraction of pixels where any channel differs between two frames."""
    diff = ImageChops.difference(first, frame.convert("RGBA"))
    r, g, b, a = diff.split()
    # Collapse the four difference bands to their per-pixel maximum, so a pixel
    # changed in several channels still counts as one changed pixel.
    merged = ImageChops.lighter(ImageChops.lighter(r, g), ImageChops.lighter(b, a))
    hist = merged.histogram()
    total = merged.size[0] * merged.size[1]
    return (total - hist[0]) / total if total else 0.0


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
                piece: str | None = None, host: dict | None = None, render_px: int | None = None,
                track: dict | None = None, fps: int = TALK_FPS) -> dict:
    """Render the clip, pixel-finish it to the game's canvas and write one strip per facing under
    <wip>/review/<subject>-<clip>[/<piece>]/. The blend file is a copy and is not saved.

    A multi-frame whole-subject clip must also move: if no facing's finished frames change
    from their first frame beyond MOTION_FLOOR, the report is written with status fail and
    the measured motion, and the call raises — a frozen clip is never handed back as a
    pass for a caller to register. One-frame (rest) clips are exempt by construction, and
    a single piece layer is measured and reported but not gated: a layer that does not
    itself move (the eyes, on a walk whose head is still) is legitimate, and the assembled
    clip is what must move.

    A talk clip rendered with a line's track (issue #2545) is gated on the jaw the track
    drives: where the blend carries no jaw bone the mouth channel stands unfed — the
    report names it under `jaw` and the frozen gate does not fire on a mouth the blend
    could not move; where the jaw stands fed, the gate applies as it does to any clip,
    because a fed jaw that moves nothing is a defect of the same kind as a frozen walk."""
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
    spec = clip_spec(raw, clip=clip, stance=stance, dirs=dirs, frames=frames, size=size, piece=piece,
                     track=track, fps=fps)
    out = _run_blender(blender_bin(host), "capture.py", spec, "WALK_RESULT", blend=source)
    rows = spec["cycle"]
    jaw_fed = None
    if spec["mouth"]:
        for line in out.splitlines():
            if line.startswith("WALK_RESULT "):
                try:
                    jaw_fed = bool(json.loads(line[len("WALK_RESULT "):]).get("jaw"))
                except ValueError:
                    jaw_fed = None
    palette = (game.config.get("style") or {}).get("palette") or None
    if palette and not Path(palette).is_absolute():
        palette = str(Path(game.content) / palette)
    written: dict[str, list[str]] = {}
    sheets: list[str] = []
    motion: dict[str, float] = {}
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
        if len(rows) > 1:
            motion[facing] = round(frame_motion(frames_im), 6)
        sheet, _spec = finish.strip(frames_im)
        sheet.save(folder / f"{facing}-sheet.png")
        written[facing] = [p.name for p in pixels]
        sheets.append(f"{facing}-sheet.png")
    report = {"status": "pass", "clip": clip, "stance": stance, "dirs": dirs, "frames": len(rows), "facings": written,
              "sheets": sheets, "source": source.name}
    if piece:
        report["piece"] = piece
    jaw_unfed = False
    if spec["mouth"]:
        report["track"] = {"key": (track or {}).get("key"), "beat": (track or {}).get("beat"),
                           "seconds": (track or {}).get("seconds"), "fps": fps}
        if jaw_fed:
            report["jaw"] = "fed — the blend's jaw bone carried the track's mouth channel"
        else:
            jaw_unfed = True
            report["jaw"] = ("unfed — the blend carries no jaw bone, so the track's mouth "
                             "channel moved nothing; the track stands in this report as "
                             "the clip's direction record")
    frozen = False
    if motion:
        peak = max(motion.values())
        report["motion"] = {"floor": MOTION_FLOOR, "peak": peak, "facings": motion}
        frozen = piece is None and peak <= MOTION_FLOOR and not jaw_unfed
        if frozen:
            report["status"] = "fail"
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if frozen:
        raise AnimateError(
            f"the {clip} clip for {subject_id} did not move: in every facing the finished frames "
            f"stay within {peak * 100:.2f}% changed pixels of the first frame, under the "
            f"{MOTION_FLOOR * 100:.2f}% motion floor — the mesh is not following the bones "
            f"(check the blend's skinning weights); the failed report is in {folder}")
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


__all__ = ["BLENDER_TIMEOUT", "FACINGS", "MOTION_FLOOR", "STANCES", "TALK_FPS", "WALK_BONES", "AnimateError", "blend_for",
           "blender_timeout", "cameras_for", "clip_spec",
           "cycle", "finish_frame", "frame_motion", "pose_spec", "render_clip", "render_stand_in", "stance_of",
           "stand_match", "talk_cycle", "write_pose"]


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
