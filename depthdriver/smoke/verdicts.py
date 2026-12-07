"""Automated verdicts for smoke outputs, reusing DepthDriver's own checkers.

Every judge returns the same shape: {verdict, measurements, problems,
notProven}. Verdicts are `pass`, `fail`, or `unjudged` — a kind no automatic
check judges yet (sound) says `unjudged` rather than dressing an existence
check up as a pass. A smoke pass proves the rigging works; each judge's
`notProven` says what it does not prove, in the house style (core/notproven).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.core.notproven import GENERIC, not_proven

# Every word a smoke run can end with. The judges in this module produce
# JUDGED; the runner adds the rest (a run stopped on purpose, a run that
# never started because ComfyUI stayed busy, a case declared skipped in
# smoke.yaml). The ledger schema takes its verdict list from VERDICTS, so a
# word added here is the only edit a new verdict needs.
JUDGED = ("pass", "fail", "unjudged")
VERDICTS = JUDGED + ("interrupted", "blocked", "skipped")

# A colour-expected picture whose mean saturation sits under this floor is, for
# smoke purposes, grayscale: fully desaturated output measures 0.000, and real
# generations of the vivid test prompts measure far above this line.
SATURATION_FLOOR = 0.05
# A picture whose brightness barely varies is blank, whatever its colour.
BLANK_STD = 2.0

PICTURE_NOT_PROVEN = [
    "Whether the picture looks right, reads at game size, or matches the subject it was meant to be.",
    "Whether the model's quality is good — the smoke proves the rigging runs and the output is sane, not that it is well made.",
]
TILE_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether the tile's colours and shading match the rest of the game — the seam score measures the join only.",
]
GUIDE_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether the drawing's details are right beyond where its silhouette sits against the guide's.",
]
MESH_NOT_PROVEN = [
    "Whether the mesh looks like the subject, or is fit to rig and use — the smoke proves a parseable body came back, not a good one.",
    "Whether the one-body judge passing or failing on a synthetic input says anything about real subjects.",
]
CARD_NOT_PROVEN = [
    "Whether the repaint kept the card's edges, shading and fine detail — the check reads the colour at each shape's centre, not the drawing's quality.",
    "Whether the model repaints a real subject this faithfully — the smoke proves it on the test card, whose layout is fixed and known.",
]
REVIEW_NOT_PROVEN = [
    "Whether the answer pairs each colour with the right shape — the check reads the words the answer names, not the pairing.",
    "Whether the model sees this well in a real picture — the smoke proves it reads the test card, whose answer is known.",
]
STRIP_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether each frame keeps the guide's pose — guide-keeping is the guide-redraw case's proof, with the guide checker; this case proves the strip's shape: the asked-for frames, side by side, each holding a figure.",
]
AUDIO_NOT_PROVEN = [
    "Whether the sound is any good, or even audible as intended — no automatic check judges sound yet, so this case is unjudged by design.",
]


def _out(verdict: str, measurements: dict, problems: list[str], declared) -> dict:
    return {"verdict": verdict, "measurements": measurements, "problems": problems,
            "notProven": not_proven(declared)}


def picture_stats(path: Path) -> dict:
    """Decode a picture and measure it: size, mean saturation, brightness spread.
    Raises OSError/ValueError when the file is not a picture that decodes."""
    with Image.open(path) as im:
        im.load()
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
        size = (im.size[0], im.size[1])
    from depthdriver.imaging.color import hsv

    _h, sat, val = hsv(rgb)
    return {"width": size[0], "height": size[1],
            "saturation": round(float(sat.mean()), 4),
            "brightness_std": round(float(val.std() * 255.0), 2)}


def judge_picture(path: Path, *, expect_size: tuple[int, int] | None = None, color: bool = True,
                  declared=PICTURE_NOT_PROVEN) -> dict:
    """The picture checks: exists, decodes, the size asked for, not blank, and —
    when colour is expected — not grayscale. The grayscale line is the founding
    example: a seamless decode once cropped the channel axis away and every
    tile came out at saturation 0.000 while every other check passed."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no picture was saved at {Path(path).name}"], declared)
    try:
        stats = picture_stats(Path(path))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the saved file does not decode as a picture ({exc})"], declared)
    problems: list[str] = []
    if expect_size and (stats["width"], stats["height"]) != tuple(expect_size):
        problems.append(f"the picture is {stats['width']}x{stats['height']}, but {expect_size[0]}x{expect_size[1]} was asked for")
    if stats["brightness_std"] < BLANK_STD:
        problems.append("the picture is blank (its brightness barely varies)")
    if color and stats["saturation"] < SATURATION_FLOOR:
        problems.append(f"the picture is grayscale (mean saturation {stats['saturation']:.3f}, under the {SATURATION_FLOOR} floor) "
                        "— colour was expected, so something in the path dropped the colour channels")
    return _out("fail" if problems else "pass", stats, problems, declared)


MASK_NOT_PROVEN = [
    "Whether the mask covers the part it was asked for — the check measures how much of the picture the mask claims, not where; the placement is judged by the cutout built on the mask, or by eye.",
    "Whether the mask's edges are tight enough to cut a layer from — the smoke proves the rigging returns a sane mask, not a production-grade one.",
]


def judge_mask(path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """The mask checks: exists, decodes, the size asked for, and claims a sane
    share of the picture. An empty mask means the finder missed its part; a mask
    claiming (nearly) the whole picture means it found nothing in particular —
    the same failure wearing the opposite sign."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no picture was saved at {Path(path).name}"], MASK_NOT_PROVEN)
    try:
        with Image.open(path) as im:
            im.load()
            grey = np.asarray(im.convert("L"), dtype=np.uint8)
            size = (im.size[0], im.size[1])
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the saved file does not decode as a picture ({exc})"], MASK_NOT_PROVEN)
    coverage = float((grey > 127).mean())
    measurements = {"width": size[0], "height": size[1], "coverage": round(coverage, 4)}
    problems: list[str] = []
    if expect_size and size != tuple(expect_size):
        problems.append(f"the mask is {size[0]}x{size[1]}, but {expect_size[0]}x{expect_size[1]} was asked for")
    if coverage <= 0.0:
        problems.append("the mask is empty — the finder found none of the part it was asked for")
    elif coverage >= 0.98:
        problems.append(f"the mask claims {coverage:.0%} of the picture — it found nothing in particular")
    return _out("fail" if problems else "pass", measurements, problems, MASK_NOT_PROVEN)


def _colour_name(rgb) -> str:
    """A plain colour word for one RGB colour, by hue — the words the card
    judge reports and compares (the card's own colours sit well inside
    their bands). A colour with little saturation has no hue to name."""
    from depthdriver.imaging.color import hsv

    _h, sat, _v = hsv(np.asarray([[rgb]], dtype=np.uint8))
    h, s = float(_h[0, 0]), float(sat[0, 0])  # hue in degrees, saturation 0-1
    if s < 0.2:
        return "grey"
    if h < 12 or h >= 343:
        return "red"
    if h < 32:
        return "orange"
    if h < 68:
        return "yellow"
    if h < 168:
        return "green"
    if h < 192:
        return "cyan"
    if h < 258:
        return "blue"
    if h < 310:
        return "purple"
    return "pink"


def judge_card(path: Path, *, expect: dict | None = None) -> dict:
    """A repaint of the test card (an img2img or reference-guided edit):
    the picture checks, then the card's own regions — each shape's centre
    and the ground must read as the target card's colours (the card with
    the one named change made). A repaint promises the layout and colours
    follow the input and the description; it never promised pixel-exact
    keeping, so the centres are what is checked, not the edges. The case
    carries the expectation (fixtures.CARD_TARGET_COLOURS and which
    region is the change), the way the review case carries its words."""
    result = judge_picture(path, declared=CARD_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    regions = (expect or {}).get("regions") or {}
    if not regions:
        return result
    from depthdriver.smoke.fixtures import CARD_REGIONS

    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    height, width = rgb.shape[:2]
    radius = max(2, round(width * 0.03))
    changed = (expect or {}).get("changed")
    for name, want in regions.items():
        found = []
        for fx, fy in CARD_REGIONS[name]:
            cx, cy = round(fx * (width - 1)), round(fy * (height - 1))
            patch = rgb[max(0, cy - radius):cy + radius + 1, max(0, cx - radius):cx + radius + 1]
            found.append(_colour_name(patch.reshape(-1, 3).mean(axis=0)))
        result["measurements"][f"region_{name}"] = ", ".join(found)
        if any(got != want for got in found):
            got = next(g for g in found if g != want)
            if name == changed:
                result["problems"].append(
                    f"the {name} should be {want} — that is the change the ask names — "
                    f"but it reads {got}: the repaint did not make the change")
            elif name == "background":
                result["problems"].append(
                    f"the background should stay {want}, but it reads {got}: "
                    "the repaint did not keep the card's ground")
            else:
                result["problems"].append(
                    f"the {name} should stay {want}, but it reads {got}: "
                    "the repaint did not keep the card's layout")
    if result["problems"]:
        result["verdict"] = "fail"
    return result


def judge_tile(path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """A tile: the picture checks plus the seam score. A visible seam fails;
    a faint one passes with the score recorded, the way the tile action reports it."""
    result = judge_picture(path, expect_size=expect_size, declared=TILE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    from depthdriver.imaging.tile import seam_score

    with Image.open(path) as im:
        seam = seam_score(im.convert("RGB"))
    result["measurements"].update({f"seam_{k}": v for k, v in seam.items()})
    if seam["verdict"] == "seam":
        result["verdict"] = "fail"
        result["problems"].append(f"the tile shows a visible seam when it repeats (worst edge step {seam['worst']}x the usual step inside the picture)")
    return result


def judge_guide(guide_path: Path, out_path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """A guide redraw: the picture checks plus the guide checker against the
    guide the run was given. Keeping the guide is the workflow's whole job."""
    result = judge_picture(out_path, expect_size=expect_size, declared=GUIDE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    from depthdriver.imaging.guidecheck import check_guide

    with Image.open(guide_path) as g, Image.open(out_path) as f:
        check = check_guide(g.convert("RGBA"), f.convert("RGBA"))
    result["measurements"].update({"guide_iou": check.get("iou"), "guide_box_iou": check.get("box_iou"),
                                   "guide_centroid_shift": check.get("centroid_shift")})
    if not check.get("ok"):
        result["verdict"] = "fail"
        result["problems"].append(f"the drawing did not keep its guide: {check.get('message')}")
    return result


def judge_mesh(path: Path) -> dict:
    """A mesh: the file exists, parses as a .glb, and has vertices and faces.
    The one-body judge's numbers are recorded as measurements; on a synthetic
    input its pass/fail is information, not the verdict — the smoke question is
    whether the rigging produced a body at all."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no mesh was saved at {Path(path).name}"], MESH_NOT_PROVEN)
    from depthdriver.mesh import glb

    try:
        pts, faces = glb.load(Path(path))
        rep = glb.check(Path(path))
    except Exception as exc:  # a bad .glb is a finding, not a crash
        return _out("fail", {}, [f"the saved file does not parse as a .glb ({exc})"], MESH_NOT_PROVEN)
    measurements = {"verts": int(len(pts)), "faces": int(len(faces)),
                    "one_body_ok": bool(rep.get("ok")), "one_body_share": rep.get("share"),
                    "pieces": rep.get("pieces")}
    problems = []
    if not len(pts) or not len(faces):
        problems.append("the mesh has no vertices or no faces — it parsed, but there is no body in it")
    return _out("fail" if problems else "pass", measurements, problems, MESH_NOT_PROVEN)


def judge_review(text: str, expect: dict | None = None) -> dict:
    """A review run: the workflow answered with text, and — when the case
    carries an expectation — the answer is checked against it. The review
    case's picture is the test card, whose content is known exactly, so a
    reply that never names the card's shapes and colours has not seen the
    card, however fluent it reads. Without an expectation the older rule
    stands: any non-empty answer passes."""
    text = (text or "").strip()
    if not text:
        return _out("fail", {"reply_chars": 0}, ["the review workflow returned no text"], REVIEW_NOT_PROVEN)
    measurements: dict = {"reply_chars": len(text)}
    problems: list[str] = []
    if expect:
        import re

        words = set(re.findall(r"[a-z]+", text.lower()))
        missing = [w for group in ("shapes", "colours") for w in expect.get(group) or []
                   if w.lower() not in words]
        measurements["answer_missing"] = missing
        if missing:
            problems.append("the answer does not name " + ", ".join(missing) +
                            " — the test card shows them, so the answer is not describing the card")
    return _out("fail" if problems else "pass", measurements, problems, REVIEW_NOT_PROVEN)


# A strip cell that holds a standing figure on a plain ground has the
# figure covering a small share of the cell (the fixture figure covers
# about a seventh of its cell). A cell far under the band is blank or
# near it; a cell far over it is filled edge to edge — texture, not a
# figure in a frame.
STRIP_MIN_SHARE = 0.02
STRIP_MAX_SHARE = 0.80


def judge_strip(path: Path, *, frames: int, expect_size: tuple[int, int] | None = None) -> dict:
    """A frames strip: the picture checks on the whole canvas, then the
    strip's own shape — it slices into the asked-for number of frames and
    every frame holds a figure (a silhouette share inside the sane band,
    read with the guide checker's masking rule, so a silhouette means the
    same thing in both judges). Frames are not compared to the guide:
    guide-keeping is guide-redraw's proof, and a strip conditioned on one
    guide promises frames of the subject, not four copies of the guide."""
    result = judge_picture(path, expect_size=expect_size, declared=STRIP_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    from depthdriver.imaging.guidecheck import _mask

    with Image.open(path) as im:
        strip = im.convert("RGBA")
    if strip.width % frames:
        result["verdict"] = "fail"
        result["problems"].append(f"the strip is {strip.width}px wide, which does not slice "
                                  f"into {frames} whole frames")
        return result
    cell_w = strip.width // frames
    shares = []
    for i in range(frames):
        cell = strip.crop((i * cell_w, 0, (i + 1) * cell_w, strip.height))
        shares.append(round(float(_mask(cell).mean()), 4))
    result["measurements"].update({"frames": frames, "frame_shares": shares})
    empty = [i + 1 for i, s in enumerate(shares) if s < STRIP_MIN_SHARE]
    filled = [i + 1 for i, s in enumerate(shares) if s > STRIP_MAX_SHARE]
    if empty:
        result["verdict"] = "fail"
        result["problems"].append("frame(s) " + ", ".join(map(str, empty)) +
                                  " hold no figure — the strip did not draw the subject in every frame")
    if filled:
        result["verdict"] = "fail"
        result["problems"].append("frame(s) " + ", ".join(map(str, filled)) +
                                  " are filled edge to edge — a frame of a strip holds a figure, not a texture")
    return result


def judge_audio(path: Path) -> dict:
    """Sound: the file exists and carries bytes. Nothing judges the content
    yet, so the verdict is unjudged — recorded, visible, never counted as covered."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no sound was saved at {Path(path).name}"], AUDIO_NOT_PROVEN)
    size = Path(path).stat().st_size
    if size < 512:
        return _out("fail", {"bytes": size}, [f"the saved sound is only {size} bytes — it saved a stub, not a sound"], AUDIO_NOT_PROVEN)
    return _out("unjudged", {"bytes": size}, [], AUDIO_NOT_PROVEN)


JUDGES = {"picture": judge_picture, "tile": judge_tile, "guide": judge_guide,
          "strip": judge_strip, "mesh": judge_mesh, "review": judge_review,
          "audio": judge_audio, "card": judge_card}
GENERIC_NOT_PROVEN = [GENERIC]
