"""2D frames steered by OpenPose maps (issues #3089, #3090).

A frames run on the SD 1.5 pose setup draws one frame at a time. The
pose-draw workflow turns an OpenPose frame into the map the ControlNet
reads. The sdpose workflow reads a picture back as that same map. A
frame whose read misses the control map is drawn again.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

# A miss is a frame whose lower body shares too little of the control
# map. Measured on the macos-6gb walk pair: a standing read covered
# 0.20 of the walk map's legs, and a walking read covered 0.68.
POSE_OVERLAP_MIN = 0.45
POSE_TRIES = 3
# A passing map lifts one foot. A standing read keeps both feet down
# and can still cover the map (issue #3094): on the front passing map
# the two foot lows differed by 66 px, and a standing read of that
# frame differed by 2 px while the leg overlap read 0.74.
LIFT_MAP_MIN = 30
LIFT_READ_MIN = 24
# A front map's shoulders stay apart. A side read collapses them
# (issue #3099): front reads spanned 74–118 px, side reads 29–36 px.
SHOULDER_SPAN_MIN = 55

# A pose frame asked only for a "plain background" still painted a room
# (issue #3091). These words are the ask that kept the ground plain.
PLAIN_GROUND = "plain flat medium gray background, empty studio backdrop, no scenery"
PLAIN_NEGATIVE = (
    "interior, room, window, columns, stone hall, furniture, "
    "detailed background, scenery, landscape"
)
PLAIN_RGB = (168, 168, 168)
# Walk frames added a scarf, a cape and a bare midriff the reference
# does not wear (issue #3097). A garment the prompt names stays allowed.
GARMENT_AVOID = ("scarf", "cape", "staff", "weapon", "bare midriff")

# OpenPose body order, canvas 512. Each row is x, y. Scores are 1.
_WALK = (
    # contact: the figure's left foot forward, right foot back, arms opposite
    ((268, 86), (262, 124), (228, 132), (206, 188), (188, 236),
     (292, 130), (322, 176), (348, 214),
     (244, 248), (286, 332), (328, 418),
     (276, 250), (232, 338), (188, 426),
     (258, 78), (276, 78), (248, 86), (286, 84)),
    # passing: the left leg holds the body, the right knee bends and its foot lifts.
    # Shoulders and feet stay on their own sides so the map reads front, not profile.
    ((262, 84), (258, 122), (228, 132), (206, 184), (194, 228),
     (292, 130), (314, 176), (328, 218),
     (244, 248), (220, 278), (216, 332),
     (276, 250), (278, 336), (280, 424),
     (252, 76), (270, 76), (242, 84), (280, 82)),
    # contact: the figure's right foot forward, left foot back
    ((268, 86), (262, 124), (228, 132), (198, 176), (176, 214),
     (292, 130), (314, 188), (332, 236),
     (244, 248), (214, 334), (176, 422),
     (276, 250), (314, 336), (352, 418),
     (258, 78), (276, 78), (248, 86), (286, 84)),
    # passing, other side: the right leg holds, the left knee bends and its foot lifts
    ((262, 84), (258, 122), (228, 132), (210, 176), (198, 218),
     (292, 130), (318, 184), (330, 228),
     (244, 250), (242, 336), (240, 424),
     (276, 248), (300, 278), (304, 332),
     (252, 76), (270, 76), (242, 84), (280, 82)),
)


def _flat(points: tuple[tuple[int, int], ...]) -> list[float]:
    out: list[float] = []
    for x, y in points:
        out.extend((float(x), float(y), 1.0))
    return out


def walk_pose(index: int, *, width: int = 512, height: int = 512) -> dict:
    """One walk-cycle OpenPose frame, scaled to the canvas."""
    body = _WALK[index % len(_WALK)]
    sx, sy = width / 512, height / 512
    scaled = tuple((round(x * sx), round(y * sy)) for x, y in body)
    # Feet sit just past each ankle: right ankle is body 10, left is 13.
    rankle, lankle = scaled[10], scaled[13]
    feet = (
        (rankle[0] - 8, rankle[1] + 16), (rankle[0] - 16, rankle[1] + 12), (rankle[0] + 8, rankle[1] + 12),
        (lankle[0] + 8, lankle[1] + 16), (lankle[0] + 16, lankle[1] + 12), (lankle[0] - 8, lankle[1] + 12),
    )
    return {
        "canvas_width": width,
        "canvas_height": height,
        "people": [{
            "pose_keypoints_2d": _flat(scaled),
            "foot_keypoints_2d": _flat(feet),
            "face_keypoints_2d": [0.0] * (70 * 3),
            "hand_right_keypoints_2d": [0.0] * (21 * 3),
            "hand_left_keypoints_2d": [0.0] * (21 * 3),
        }],
    }


def pose_text(frame: dict) -> str:
    return json.dumps(frame, separators=(",", ":"))


def _skeleton(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    return rgb.max(axis=2) > 32


def pose_overlap(control: Path, read: Path) -> float:
    """Share of the control map's legs covered by the frame's own pose read.

    The legs are the lower part of the map. A standing read can cover
    much of a walk map's arms and still miss the stride, so the legs
    are the part the check reads."""
    a = _skeleton(control)
    b = _skeleton(read)
    if a.shape != b.shape:
        b_im = Image.fromarray(b.astype(np.uint8) * 255).resize((a.shape[1], a.shape[0]), Image.NEAREST)
        b = np.asarray(b_im) > 127
    cut = int(a.shape[0] * 0.55)
    a, b = a[cut:], b[cut:]
    want = int(a.sum())
    if want == 0:
        return 0.0
    # A one-pixel tolerance: the read is the same drawing, not the same pixels.
    grown = b.copy()
    grown[1:, :] |= b[:-1, :]
    grown[:-1, :] |= b[1:, :]
    grown[:, 1:] |= b[:, :-1]
    grown[:, :-1] |= b[:, 1:]
    return float((a & grown).sum() / want)


def _foot_lows(path: Path) -> tuple[int, int] | None:
    """Lowest lit pixel on each side of the figure, in the lower body."""
    mask = _skeleton(path)
    cols = np.where(mask.any(0))[0]
    if len(cols) == 0:
        return None
    mid = int((int(cols[0]) + int(cols[-1])) / 2)
    lower = mask[int(mask.shape[0] * 0.55):]

    def lowest(side: np.ndarray) -> int | None:
        ys = np.where(side)[0]
        return int(ys.max()) if len(ys) else None

    left, right = lowest(lower[:, :mid]), lowest(lower[:, mid:])
    if left is None or right is None:
        return None
    return left, right


def lift_holds(control: Path, read: Path) -> bool:
    """A map that lifts one foot is held only when the read lifts one too."""
    want = _foot_lows(control)
    got = _foot_lows(read)
    if want is None or got is None:
        return False
    if abs(want[0] - want[1]) < LIFT_MAP_MIN:
        return True
    return abs(got[0] - got[1]) >= LIFT_READ_MIN


def _shoulder_span(path: Path) -> float | None:
    """Distance between the right-shoulder and left-shoulder joint colors."""
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.int16)
    def joint_x(color: tuple[int, int, int]) -> float | None:
        hit = np.abs(rgb - np.array(color, dtype=np.int16)).sum(2) < 40
        xs = np.where(hit)[1]
        return float(xs.mean()) if len(xs) else None
    right, left = joint_x((255, 170, 0)), joint_x((85, 255, 0))
    if right is None or left is None:
        return None
    return abs(left - right)


def facing_holds(control: Path, read: Path) -> bool:
    """A front map is held only when the read's shoulders stay apart."""
    want = _shoulder_span(control)
    got = _shoulder_span(read)
    if want is None or got is None:
        return False
    if want < SHOULDER_SPAN_MIN:
        return True
    return got >= SHOULDER_SPAN_MIN


def pose_holds(control: Path, read: Path) -> bool:
    return (pose_overlap(control, read) >= POSE_OVERLAP_MIN
            and lift_holds(control, read)
            and facing_holds(control, read))


def plain_prompt(prompt: str) -> str:
    """The frame ask, with the plain-ground sentence the draw needs."""
    text = (prompt or "").strip()
    if PLAIN_GROUND in text:
        return text
    return f"{text} {PLAIN_GROUND}".strip()


def plain_negative(negative: str | None, prompt: str = "") -> str:
    """The avoid-list, with the room words and the garments the prompt did not ask for."""
    text = (negative or "").strip()
    if PLAIN_NEGATIVE not in text:
        text = f"{text}, {PLAIN_NEGATIVE}" if text else PLAIN_NEGATIVE
    named = (prompt or "").lower()
    extras = [word for word in GARMENT_AVOID if word not in named and word not in text]
    if extras:
        text = f"{text}, {', '.join(extras)}"
    return text


def _saved(plan) -> Path:
    if plan.dest is None or not Path(plan.dest).is_file():
        raise RuntimeError("the pose workflow finished without saving a picture")
    return Path(plan.dest)


def draw_walk_map(game, dest: Path, index: int, *, width: int, height: int, client=None) -> Path:
    """Draw one walk frame's OpenPose map."""
    from depthdriver.drivers import run as runner

    dest.mkdir(parents=True, exist_ok=True)
    plan = runner.run(
        game, "pose", workflow="pose-draw", client=client, dest=dest,
        type_id="character", step="animation",
        set_widgets={"DD:pose": {"pose": pose_text(walk_pose(index, width=width, height=height))}},
    )
    return _saved(plan)


def read_pose(game, picture: Path, dest: Path, *, client=None) -> Path:
    """Read a picture back as an OpenPose map."""
    from depthdriver.drivers import run as runner

    dest.mkdir(parents=True, exist_ok=True)
    plan = runner.run(
        game, "pose", workflow="sdpose", client=client, dest=dest,
        type_id="character", step="animation", images=[picture],
    )
    return _saved(plan)


def composite_plain(frame: Path, mask: Path, dest: Path) -> Path:
    """The figure from the mask, placed on plain gray ground."""
    with Image.open(frame) as im:
        picture = im.convert("RGBA")
    with Image.open(mask) as im:
        alpha = im.convert("L")
    if alpha.size != picture.size:
        alpha = alpha.resize(picture.size, Image.NEAREST)
    arr = np.asarray(alpha)
    # Growing the mask kept the generated rim, a pale fringe on the
    # plain ground. Shrinking one pixel drops that rim.
    grown = arr.copy()
    grown[1:, :] = np.minimum(grown[1:, :], arr[:-1, :])
    grown[:-1, :] = np.minimum(grown[:-1, :], arr[1:, :])
    grown[:, 1:] = np.minimum(grown[:, 1:], arr[:, :-1])
    grown[:, :-1] = np.minimum(grown[:, :-1], arr[:, 1:])
    share = float((arr > 127).mean())
    if share < 0.02 or share > 0.85:
        raise RuntimeError("the character mask did not cover the figure")
    picture.putalpha(Image.fromarray(grown))
    ground = Image.new("RGBA", picture.size, PLAIN_RGB + (255,))
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.alpha_composite(ground, picture).convert("RGB").save(dest)
    return dest


def cut_to_plain(game, frame: Path, dest: Path, *, client=None) -> Path:
    """Cut the figure with the segment workflow and place it on plain ground.

    A pose frame can still paint scenery behind the figure (issue #3091).
    The saved sam3-segment workflow finds the character. The mask is the
    cut; the ground behind it is plain gray."""
    from depthdriver.drivers import run as runner

    dest.mkdir(parents=True, exist_ok=True)
    plan = runner.run(
        game, "segment", workflow="sam3-segment", client=client, dest=dest / "mask",
        type_id="character", step="animation", images=[frame], prompt="the character",
    )
    return composite_plain(frame, _saved(plan), dest / "plain.png")


def draw_frame(game, reference: Path, pose_map: Path, dest: Path, *, prompt: str,
               seed: int, width: int, height: int, client=None,
               negative: str | None = None) -> Path:
    """Draw one frame from the approved picture and its OpenPose map."""
    from depthdriver.drivers import run as runner

    dest.mkdir(parents=True, exist_ok=True)
    plan = runner.run(
        game, "frames", workflow="sd15-pose-frames", client=client, dest=dest,
        type_id="character", step="animation",
        images=[reference, pose_map], prompt=plain_prompt(prompt),
        negative=plain_negative(negative, prompt), seed=seed, size=(width, height),
    )
    return _saved(plan)
