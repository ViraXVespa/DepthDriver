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
# A back-turned read keeps the shoulders apart and drops the face
# points (issue #3105). Front reads of the walk carried 655–717 white
# face pixels in the upper picture; the back read carried 50.
FACE_WHITE_MIN = 200
# A framed sprite keeps empty margins around the figure. Passed whole,
# those margins fill the identity picture (issue #3106): the walk left
# the plate, and the contact read covered 0.35 of the map. The same
# figure, cropped and placed large on the plain ground, held the map
# at 0.69–0.72 and kept the plate's person.
REFERENCE_MARGIN = 16
GROUND_DELTA = 48

# A pose frame asked only for a "plain background" still painted a room
# (issue #3091). These words are the ask that kept the ground plain.
PLAIN_GROUND = "plain flat medium gray background, empty studio backdrop, no scenery"
PLAIN_NEGATIVE = (
    "interior, room, window, columns, stone hall, furniture, "
    "detailed background, scenery, landscape"
)
PLAIN_RGB = (168, 168, 168)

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
    """Lowest pixel of each side's main leg, in the lower body.

    A pose read can leave a stray foot dot below a lifted foot. The
    lowest lit pixel then sits on the ground and a real lift is
    rejected. The main leg is the largest connected blob on that side."""
    mask = _skeleton(path)
    cols = np.where(mask.any(0))[0]
    if len(cols) == 0:
        return None
    mid = int((int(cols[0]) + int(cols[-1])) / 2)
    lower = mask[int(mask.shape[0] * 0.55):]

    def lowest(side: np.ndarray) -> int | None:
        seen = np.zeros(side.shape, dtype=bool)
        best_n, best_low = 0, None
        height, width = side.shape
        for y in range(height):
            for x in range(width):
                if not side[y, x] or seen[y, x]:
                    continue
                stack = [(y, x)]
                seen[y, x] = True
                count, low = 0, y
                while stack:
                    cy, cx = stack.pop()
                    count += 1
                    if cy > low:
                        low = cy
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < height and 0 <= nx < width and side[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            stack.append((ny, nx))
                if count > best_n:
                    best_n, best_low = count, low
        return best_low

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


def _face_white(path: Path) -> int:
    """White face-point pixels in the upper part of a pose read."""
    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    top = rgb[: int(rgb.shape[0] * 0.30)]
    white = (top[:, :, 0] > 200) & (top[:, :, 1] > 200) & (top[:, :, 2] > 200)
    return int(white.sum())


def facing_holds(control: Path, read: Path) -> bool:
    """A front map is held only when the read still faces front.

    Shoulders that stay apart reject a side view. A back view can keep
    the shoulders apart and drop the face points, so a front map also
    asks the read for those points."""
    want = _shoulder_span(control)
    got = _shoulder_span(read)
    if want is None or got is None:
        return False
    if want < SHOULDER_SPAN_MIN:
        return True
    return got >= SHOULDER_SPAN_MIN and _face_white(read) >= FACE_WHITE_MIN


def pose_holds(control: Path, read: Path) -> bool:
    return (pose_overlap(control, read) >= POSE_OVERLAP_MIN
            and lift_holds(control, read)
            and facing_holds(control, read))


def _figure_mask(picture: Image.Image) -> np.ndarray:
    """The figure, apart from a transparent or flat corner ground."""
    rgba = picture.convert("RGBA")
    arr = np.asarray(rgba)
    alpha = arr[:, :, 3]
    if int(alpha.min()) < 250:
        return alpha > 16
    rgb = arr[:, :, :3].astype(np.int16)
    corners = np.concatenate([
        rgb[:8, :8].reshape(-1, 3),
        rgb[:8, -8:].reshape(-1, 3),
        rgb[-8:, :8].reshape(-1, 3),
        rgb[-8:, -8:].reshape(-1, 3),
    ])
    ground = np.median(corners, axis=0)
    return np.abs(rgb - ground).sum(axis=2) > GROUND_DELTA


def prepare_reference(path: Path, dest: Path, *, width: int, height: int) -> Path:
    """The approved figure, cropped and placed large on the frame ground.

    A framed sprite's empty margins otherwise fill the identity picture,
    and the walk leaves the plate (issue #3106)."""
    with Image.open(path) as im:
        rgba = im.convert("RGBA")
    mask = _figure_mask(rgba)
    ys, xs = np.where(mask)
    if len(xs) == 0:
        raise RuntimeError("the approved picture has no figure to steer the frame")
    crop = rgba.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    room_w = max(1, width - 2 * REFERENCE_MARGIN)
    room_h = max(1, height - 2 * REFERENCE_MARGIN)
    scale = min(room_w / crop.width, room_h / crop.height)
    size = (max(1, round(crop.width * scale)), max(1, round(crop.height * scale)))
    figure = crop.resize(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (width, height), PLAIN_RGB + (255,))
    canvas.alpha_composite(figure, ((width - figure.width) // 2, height - figure.height - REFERENCE_MARGIN))
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(dest)
    return dest


def plain_prompt(prompt: str) -> str:
    """The frame ask, with the plain-ground sentence the draw needs."""
    text = (prompt or "").strip()
    if PLAIN_GROUND in text:
        return text
    return f"{text} {PLAIN_GROUND}".strip()


def plain_negative(negative: str | None, prompt: str = "") -> str:
    """The avoid-list, with the room words. Clothes come from the approved picture."""
    text = (negative or "").strip()
    if PLAIN_NEGATIVE not in text:
        text = f"{text}, {PLAIN_NEGATIVE}" if text else PLAIN_NEGATIVE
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
    prepared = prepare_reference(reference, dest / "reference.png", width=width, height=height)
    plan = runner.run(
        game, "frames", workflow="sd15-pose-frames", client=client, dest=dest,
        type_id="character", step="animation",
        images=[prepared, pose_map], prompt=plain_prompt(prompt),
        negative=plain_negative(negative, prompt), seed=seed, size=(width, height),
    )
    return _saved(plan)
