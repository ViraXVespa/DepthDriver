"""Automated verdicts for smoke outputs, reusing DepthDriver's own checkers.

Every judge returns the same shape: {verdict, measurements, problems,
notProven}. Verdicts are `pass`, `fail`, or `unjudged` — a kind no automatic
check judges yet (sound) says `unjudged` rather than dressing an existence
check up as a pass. A smoke pass proves the rigging works; each judge's
`notProven` says what it does not prove, in the house style (depthdriver/notproven).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.notproven import ANIM_QA_NOT_PROVEN, GENERIC, not_proven

# The judges that read a handler's result rather than a picture live
# in result_verdicts.py (split along the family's seam, issue #913's
# ratchet) and are re-exported here — the runner and the judge
# registry address them through this module, as they always have.
from depthdriver.smoke.result_verdicts import (  # noqa: F401
    judge_check, judge_declared_contents, judge_cutout, judge_describe,
    judge_mesh_check, judge_overlay, judge_report, judge_reviewed,
    judge_tune)

# Every word a smoke run can end with. The judges in this module produce
# JUDGED; the runner adds the rest (a run stopped on purpose, a run that
# never started because ComfyUI stayed busy, a run whose job passed its
# timeout and was cancelled at the deadline, a case declared skipped in
# smoke.yaml). The ledger schema takes its verdict list from VERDICTS, so a
# word added here is the only edit a new verdict needs.
JUDGED = ("pass", "fail", "unjudged")
VERDICTS = JUDGED + ("interrupted", "blocked", "skipped", "timeout")

# A colour-expected picture whose mean saturation sits under this floor is, for
# smoke purposes, grayscale: fully desaturated output measures 0.000, and real
# generations of the vivid test prompts measure far above this line.
SATURATION_FLOOR = 0.05
# A picture whose brightness barely varies is blank, whatever its colour.
BLANK_STD = 2.0
# A picture can clear the brightness line and still be an empty field: a
# model that draws nothing returns the background colour with a whisper of
# VAE mottling over it, and the mottling alone can push brightness_std past
# BLANK_STD (issue #467's empty magenta field measured 2.74 and passed).
# The second line is about content, not variation: if fewer than this share
# of a picture's pixels differ from its single most common colour by more
# than FLAT_TOLERANCE on any channel, nothing was drawn on the field.
# Measured on #467's evidence: empty fields put 0.3–1.1% of their pixels
# elsewhere; the most background-heavy real generation measured (a figure
# and flat shapes on magenta) still put 16.6% elsewhere.
FLAT_TOLERANCE = 32
FLAT_MIN_ELSEWHERE = 0.02
# The flatness census's lines (issue #1234): inside a region the source
# picture holds flat, a derived map (normal, height, roughness, emissive)
# may put at most this share of the region's deep-interior pixels more
# than a level from the value the map should hold there before the judge
# names the region mottled. The census reads the deep interior — pixels
# whose whole neighbourhood out to the derivation's pillow bevel
# (imaging.normal.PILLOW_BEVEL) carries their exact source colour — so
# the ring by a boundary, where a bevel legitimately lives, is never
# counted against a map. A census needs at least FLAT_CENSUS_MIN_INTERIOR
# interior pixels to say anything; a picture with no flat region that
# broad is reported with an empty census, not failed on an absence.
# Measured on #1234's evidence shape (a 39,000-pixel flat silhouette):
# the unbounded pillow derivation put 49% of the deep interior more than
# a level from flat; the bounded one puts 0%.
FLAT_DEVIATING_MAX = 0.05
FLAT_CENSUS_MIN_INTERIOR = 16

# The near-black line for the Smoke page's darkness label (issue #1055):
# a picture whose mean brightness — the mean luma picture_stats records
# as brightness_mean, on the 0–255 scale — sits under this line is
# near-black, and its block on the page says so in plain words. Cold, a
# genuinely dark picture and a broken one are indistinguishable standing
# black on a face; the broken half is already failed in words by the
# checks above, and this line is what lets a reader tell "dark and
# drawn" from "dark and broken" without opening the record. Darkness is
# not a defect and no judge fails on it — the line names a fact, it
# does not grade one. Measured on round 9's evidence: the dark
# reference (a case's guide picture, 85% of its pixels at luma 16 or
# under) reads a mean brightness of 10.6; the bright outputs measured
# beside it read 110.1 and 113.9. The line sits in the empty band
# between, nearer the dark end, so only genuinely near-black pictures
# are named. The page mirrors this line where it renders the label
# (studio/app/src/smoke/media.tsx).
NEAR_BLACK_BRIGHTNESS_MEAN = 48.0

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
    "Whether the mesh is fit to rig and use, or right in its surface detail — the smoke proves a parseable body came back; the VL review that follows sees untextured clay renders of it, so texture, colour and fine surface stay unproven there too.",
    "Whether the one-body judge passing or failing on a synthetic input says anything about real subjects.",
]
MESH_ONE_BODY_NOT_PROVEN = [
    "Whether the mesh is fit to rig and use, or right in its surface detail — the smoke proves one connected body came back; the VL review that follows sees untextured clay renders of it, so texture, colour and fine surface stay unproven there too.",
    "Whether the one piece is shaped like the subject — the check counts connected pieces and their sizes, not the body's proportions.",
]
# The one-body line for workflow mesh cases: the largest connected piece
# must hold at least this share of the vertices the faces use. The
# scenarios promise "no extra bodies", and a detached piece holding more
# than a tenth of the body is a body, not the "small detached speck" the
# old 0.6 line's comment claimed to tolerate — at 0.6 a second piece of
# 39% passed (issue #1077). The line now sits at nine-tenths: the honest
# outputs the suite measures (its fake mesh outputs) read 1.0, and the
# two-piece report the mesh-check judge pins as honest (issue #1072)
# reads 0.97, so the line passes real one-body output with margin while
# a comparable second piece fails by name. This is the smoke verdict's
# own line, deliberately stricter than mesh/glb.analyse's min_share
# default: that default is the meshset analysis's bar, a different
# consumer with its own claim, and the two no longer pretend to be one
# line.
ONE_BODY_MIN_SHARE = 0.9
# What a refine verdict still does not prove, on top of the mesh
# lists: the before/after read measures that the shape moved and
# stayed the fed body's size, never that it moved toward the
# reference — that direction is the VL review's call.
REFINE_NOT_PROVEN = (
    "Whether the refined body is closer to the subject than the body it was fed — "
    "the check measures that the shape moved by a real amount and stayed the fed "
    "body's size, not that it moved toward the reference; the VL review judges "
    "that against the reference picture.")
# A refinement must move the body's silhouette by at least this
# share of the two silhouettes' union (front and side projections
# together) to count as a refinement at all (issue #1071). Measured
# on the fed fixture body, the coarse box figure: returning it
# untouched reads 0.000; widening every vertex by half a percent of
# its height — about one raster cell of outline — reads 0.044; the
# same figure with its boxes rounded to ellipsoids, the least a
# real refine does to a box body, reads 0.213. The line sits
# between the nudge and the rounding.
REFINE_MIN_SILHOUETTE_DELTA = 0.10
# And the refined body must stay the fed body's size while it
# moves: an axis extent outside this band of the fed body's is a
# different body, not a refinement of it.
REFINE_EXTENT_MIN = 0.75
REFINE_EXTENT_MAX = 1.33
CARD_NOT_PROVEN = [
    "Whether the repaint kept the card's edges, shading and fine detail — the check reads the colour at each shape's centre, not the drawing's quality.",
    "Whether the model repaints a real subject this faithfully — the smoke proves it on the test card, whose layout is fixed and known.",
    "Whether a described change takes from the model — on this flat card none does at the saved strength (probed live 2026-12-07: the circle's colour, the ground's colour and an added star all hold at 0.75–0.92, and at 1.0 the model regenerates and misbinds). A pure colour change is a different path: the variant action makes it exactly, without the model, and the variant action case proves that path on this card; changes on textured art are outside what this fixture can judge.",
]
REVIEW_NOT_PROVEN = [
    "Whether the answer pairs each colour with the right shape — the check reads the words the answer names, not the pairing.",
    "Whether the model sees this well in a real picture — the smoke proves it reads the test card, whose answer is known.",
]
STRIP_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether each frame keeps the guide's pose — guide-keeping is the guide-redraw case's proof, with the guide checker; this case proves the strip's shape: the asked-for frames, side by side, each holding a figure.",
]
ANIM_NOT_PROVEN = STRIP_NOT_PROVEN + ANIM_QA_NOT_PROVEN
FRAMES_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether each frame's drawing is right beyond where its silhouette sits against the guide's — the check reads silhouettes, not detail.",
    "Whether the strip animates well — the check reads each frame against the guide, not the movement between frames: the animation QA's measures (foot-slide, loop seam, drift) are the anim judge's, and no frame here is read against its neighbours.",
]
AUDIO_NOT_PROVEN = [
    "Whether the sound matches what was asked, or sounds any good — the machine checks prove the file is a real, content-bearing sound: it decodes, runs a real length, sounds through most of its length, and is not one unvarying tone. That it is the asked sound they cannot prove, so the case is unjudged by design.",
    "Whether the VL review's drawn picture of the sound shows more than gross faults — a waveform over a spectrogram can show silence, clipping or a stub, but the model cannot listen, so the sound's content, tuning and quality stay unproven there too.",
]
DENOISE_NOT_PROVEN = [
    "Whether the denoised picture kept its fine detail — the check measures noise in the card's flat areas only, and a run that blurred everything would also quiet them; the card's shapes surviving is checked only by the picture checks (not blank, colour kept).",
    "Whether the model's quality is good on real pictures — the smoke proves the rigging removes a known level of noise from a known picture.",
]
PIXEL_NOT_PROVEN = [
    "Whether the pixel art reads well at game size — the check proves the size and that the colours stayed within the finish's clean set, not that the shrink kept the subject recognisable.",
]
MAJORITY_NOT_PROVEN = [
    "Whether the downscale kept the picture's look — the check proves the majority rule itself (no invented colours, a colour in no block's majority is gone), not that the chosen cell size suits the art.",
]
PALETTE_NOT_PROVEN = [
    "Whether the palette suits the game — the check proves every colour in the output is one of the palette's, not that the nearest-colour choices look right.",
]
UNFAKE_NOT_PROVEN = [
    "Whether the recovered picture is pixel-perfect — the check proves the grid was found and the output is at the true size; a cell whose smeared colours vote the wrong way is not caught.",
]
LONE_NOT_PROVEN = [
    "Whether the cleanup spared the right detail in real art — the check proves it on planted pixels: strays repainted (the flat ground's, and the white one interrupting the red square's flat field), one high-contrast pixel in a worked spot kept, the cleaned count exact, and no stray left in the output by the cleanup's own rule.",
]
OUTLINE_NOT_PROVEN = [
    "Whether the outline colour suits the picture — the check proves the ring was drawn in the derived colour and the body's own colours were not repainted, not that the colour looks right.",
]
SHADES_NOT_PROVEN = [
    "Whether the steps look right in the game's lighting — the check proves each colour stepped to another colour already in the picture, never an invented one.",
]
NORMAL_NOT_PROVEN = [
    "Whether the relief reads well under the game's lights — the check proves the flat areas' interiors carry the flat normal (a deviation census inside each region the picture holds flat), the alpha survived, and the edges slope, not that the shading looks right.",
]
MATERIAL_NOT_PROVEN = [
    "Whether the materials feel right — the check proves the set is complete (height, roughness, emissive and the lit preview), that the maps match the picture's size and alpha, that each map holds the picture's flat areas flat (a deviation census inside each flat region), and that the preview is lit, not that the roughness suits the metal or the glow suits the gem.",
]
FRAME_NOT_PROVEN = [
    "Whether the framed picture sits well in the game's layout — the check proves it is centred on the canvas at canvas size, not that the size suits the subject.",
]
EXPORT_NOT_PROVEN = [
    "Whether the game loads and plays the exported document — the case proves the send wrote the subject's document in the export shape; loading it is the game's own tests' business.",
]
CORRECT_NOT_PROVEN = [
    "Whether the patched prompt makes the next generation pass — the check proves the missed check's fix reached the workflow's prompt and negative, not that the model will obey it.",
]
PREVIEW_NOT_PROVEN = PICTURE_NOT_PROVEN + [
    "Whether the two panels are the right pictures — the check proves the sheet's shape for the pair the run named; the pairing itself is covered by the studio's own tests.",
    "Whether the change between the panels is the change that was wanted — the check proves both panels hold picture, not that the difference is the intended one.",
]


def _out(verdict: str, measurements: dict, problems: list[str], declared) -> dict:
    return {"verdict": verdict, "measurements": measurements, "problems": problems,
            "notProven": not_proven(declared)}


def picture_stats(path: Path) -> dict:
    """Decode a picture and measure it: size, mean saturation, brightness
    spread, and mean brightness — the mean luma (PIL's "L" conversion, the
    0–255 scale), recorded as brightness_mean. The value channel's own
    mean is not the measure: a saturated colour's brightest channel
    reads high while the picture stands mid-dark to an eye (round 9's
    bright magenta output: value mean 241, luma mean 113.9), and the
    label the number feeds — "this picture is near-black" — is an eye's
    claim. The reference numbers the near-black line was drawn on
    (10.6 dark, 110.1 and 113.9 bright) are luma means.
    Raises OSError/ValueError when the file is not a picture that decodes."""
    with Image.open(path) as im:
        im.load()
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
        luma = np.asarray(im.convert("L"), dtype=np.float64)
        size = (im.size[0], im.size[1])
    from depthdriver.imaging.color import hsv

    _h, sat, val = hsv(rgb)
    # The most common colour, and the share of pixels that differ from it
    # by more than FLAT_TOLERANCE on some channel — the "anything was
    # actually drawn" measure the flat-field check in judge_picture reads.
    flat = rgb.reshape(-1, 3).astype(np.int64)
    packed = (flat[:, 0] << 16) | (flat[:, 1] << 8) | flat[:, 2]
    _vals, counts = np.unique(packed, return_counts=True)
    top = int(_vals[counts.argmax()])
    modal = np.array([(top >> 16) & 255, (top >> 8) & 255, top & 255])
    elsewhere = float((np.abs(flat - modal).max(axis=1) > FLAT_TOLERANCE).mean())
    return {"width": size[0], "height": size[1],
            "saturation": round(float(sat.mean()), 4),
            "brightness_std": round(float(val.std() * 255.0), 2),
            "brightness_mean": round(float(luma.mean()), 2),
            "elsewhere_share": round(elsewhere, 4)}


def judge_picture(path: Path, *, expect_size: tuple[int, int] | None = None, color: bool = True,
                  declared=PICTURE_NOT_PROVEN) -> dict:
    """The picture checks: exists, decodes, the size asked for, not blank, not
    one flat colour, and — when colour is expected — not grayscale. The
    grayscale line is the founding example: a seamless decode once cropped
    the channel axis away and every tile came out at saturation 0.000 while
    every other check passed."""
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
    if stats["elsewhere_share"] < FLAT_MIN_ELSEWHERE:
        problems.append(f"the picture is one flat colour (only {stats['elsewhere_share']:.1%} of its "
                        "pixels differ from its most common colour) — nothing was drawn on the field")
    if color and stats["saturation"] < SATURATION_FLOOR:
        problems.append(f"the picture is grayscale (mean saturation {stats['saturation']:.3f}, under the {SATURATION_FLOOR} floor) "
                        "— colour was expected, so something in the path dropped the colour channels")
    return _out("fail" if problems else "pass", stats, problems, declared)


def _colour_name(rgb) -> str:
    """A plain colour word for one RGB colour, by hue — the words the card
    judge reports and compares (the card's own colours sit well inside
    their bands). The bands live in imaging.color, shared with the
    recolour that makes a described colour change exactly, so the word
    the judge reads is the word the change was made in."""
    from depthdriver.imaging.color import colour_name

    return colour_name(rgb)


# How far a repaint may move a region's interior colour, worst channel,
# and still be the same colour (issue #1230). The word read cannot see
# inside a hue band, and the VL-miss ledger's edit cases drifted inside
# one: the card's purple (150, 40, 200) came back (180, 69, 203),
# (120, 43, 212) and (116, 44, 210) across runs and workflows — worst
# channels 30, 30 and 34 — and its red moved 20, every one of them
# machine-passed. A faithful repaint of a flat interior sits well
# inside this line; the ledger's drifts all cross it.
REGION_RGB_TOLERANCE = 16


def judge_card(path: Path, *, expect: dict | None = None) -> dict:
    """A repaint of the test card (an img2img edit): the picture checks,
    then the card's own regions — each shape's centre and the ground must
    read as the colours the case expects (the repaint cases carry the
    card's own colours: the repaint must come back with the same layout
    and colours, redrawn). A repaint never promised pixel-exact keeping,
    so the centres are what is checked, not the edges. The case carries
    the expectation, the way the review case carries its words.

    Each region is read twice: as a colour word (the layout check) and
    as a measured interior colour against the card's exact colour (or,
    for the changed region, the named colour's exact card colour),
    within REGION_RGB_TOLERANCE on the worst channel — the word cannot
    see a hue rotate inside its band, and the ledger's edit cases did
    exactly that (issue #1230). The measured colours are reported
    beside the picture's aggregates as region_<name>_rgb."""
    result = judge_picture(path, declared=CARD_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    regions = (expect or {}).get("regions") or {}
    if not regions:
        return result
    from depthdriver.smoke.fixtures import CARD_REGION_COLOURS, CARD_REGION_RGB, CARD_REGIONS

    with Image.open(path) as im:
        rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
    height, width = rgb.shape[:2]
    radius = max(2, round(width * 0.03))
    changed = (expect or {}).get("changed")
    palette_rgb = {word: CARD_REGION_RGB[region]
                   for region, word in CARD_REGION_COLOURS.items()}
    for name, want in regions.items():
        found = []
        means = []
        for fx, fy in CARD_REGIONS[name]:
            cx, cy = round(fx * (width - 1)), round(fy * (height - 1))
            patch = rgb[max(0, cy - radius):cy + radius + 1, max(0, cx - radius):cx + radius + 1]
            mean = patch.reshape(-1, 3).mean(axis=0)
            means.append(mean)
            found.append(_colour_name(mean))
        result["measurements"][f"region_{name}"] = ", ".join(found)
        measured = tuple(int(round(c)) for c in np.mean(means, axis=0))
        result["measurements"][f"region_{name}_rgb"] = ", ".join(str(c) for c in measured)
        want_rgb = palette_rgb.get(want) if name == changed else CARD_REGION_RGB[name]
        if want_rgb is not None:
            delta = max(abs(m - w) for m, w in zip(measured, want_rgb))
            if delta > REGION_RGB_TOLERANCE:
                if name == changed:
                    result["problems"].append(
                        f"the {name} should be {want} {want_rgb} — its colour reads "
                        f"{measured}, {delta} points off on the worst channel, past the "
                        f"{REGION_RGB_TOLERANCE}-point line: the repaint named the change "
                        "but did not land its colour")
                else:
                    result["problems"].append(
                        f"the {name}'s colour drifted: it reads {measured} against the "
                        f"card's {want_rgb} — {delta} points on the worst channel, past "
                        f"the {REGION_RGB_TOLERANCE}-point line a repaint may move a "
                        "colour by and still be the same colour")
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


# The contents read's lines (issue #2340, extending #2357's measures
# into the residue the smoke bar run's misses lived in). The read
# works at a longest side of 256: a generation's texture averages out
# under area-averaging while a shape's geometry is scale-free, and at
# native resolution a textured ground's exact-modal colour can cover
# 1% of the picture and its shapes shatter into sub-floor fragments
# of colour words (the bar run's sdxl-turbo still: 99 yellow
# fragments, none of them a content). A component under half a
# percent of the picture is a speck — texture and anti-aliasing
# debris, recorded in contents_specks, never a content. The fill
# line: the fixture card's worst honest component reads 0.846 of its
# declared shape's filled area (the triangle, whose edges bleed out
# of its colour word's mask at this scale), every other honest
# component across the bar run's evidence reads 0.96 or over, and
# the ring the sd15 still drew for its disc reads 0.635 with its
# centre naming the ground's yellow — the line sits between the
# honest reads and the ring, and the centre leg stands independent
# of it.
CONTENTS_READ_SIDE = 256
CONTENTS_SPECK_SHARE = 0.005
CONTENTS_FILL_LINE = 0.72


def _contents_shape(fill: float, aspect: float) -> str:
    """The shape class a component's own geometry names: its filled
    share of its bounding box, and the box's aspect for the quad
    split. The bands are the flat-shape geometry's own — a filled
    quad fills its box, a disc fills pi/4 of it, a triangle half —
    each with room for a generation's soft edges."""
    if fill >= 0.90:
        return "square" if aspect <= 1.30 else "rectangle"
    if 0.68 <= fill <= 0.88:
        return "circle"
    if 0.40 <= fill <= 0.62:
        return "triangle"
    return "other"


def _contents_filled_area(shape: str, width: int, height: int) -> float:
    """The area a filled shape of this kind takes inside a box of
    this size — the denominator a component's fill is read against."""
    if shape == "circle":
        return float(np.pi) / 4.0 * width * height
    if shape == "triangle":
        return 0.5 * width * height
    return float(width * height)


def judge_contents(path: Path, *, expect: dict | None = None) -> dict:
    """The card's contents, counted (issue #2340): the measurements
    the runner folds into a card case's entry, and into the SD
    reference stills' entries — how many contents the picture
    carries, which colour-and-shape pairs they read as, and whether
    each declared shape stands filled. The declared contents are
    the case's expectation (its regions, the way judge_card takes
    them) or, without one, the fixture card's own four shapes.

    The read: the picture area-averaged to CONTENTS_READ_SIDE, every
    pixel named by imaging.color's colour words; the ground is the
    modal word; a content is an 8-connected mass of one non-ground
    word at or over the speck floor, classed by its own geometry
    (_contents_shape). Fill is settled per declared shape by the
    largest mass of its declared colour: its area against the filled
    area of the declared shape at its own box, and the word at its
    centre. A picture that does not stand or does not decode folds
    nothing — the measure did not speak. A thin shape drawn in a
    colour the bands name as the ground's word is the ground to this
    read (the zimage edit's pale outline ring names green): a stated
    limit of word-band reads, judge_card's own property."""
    from collections import Counter

    from depthdriver.imaging._mask import components
    from depthdriver.imaging.color import pixel_colour_names
    from depthdriver.smoke.fixtures import CARD_REGION_COLOURS, CARD_SHAPES

    if not Path(path).is_file():
        return {}
    try:
        with Image.open(path) as im:
            image = im.convert("RGB")
    except (OSError, ValueError):
        return {}
    scale = CONTENTS_READ_SIDE / max(image.size)
    if scale < 1:
        image = image.resize((round(image.size[0] * scale),
                              round(image.size[1] * scale)), Image.BOX)
    rgb = np.asarray(image, dtype=np.uint8)
    height, width = rgb.shape[:2]
    total = height * width
    names = pixel_colour_names(rgb)
    ground = Counter(names.reshape(-1).tolist()).most_common(1)[0][0]
    off_ground = names != ground
    contents: list[dict] = []
    specks = 0
    for word in sorted(set(names[off_ground].tolist())):
        count, labels, areas, _edges = components(off_ground & (names == word))
        for label in range(1, count + 1):
            area = areas[label]
            if area < CONTENTS_SPECK_SHARE * total:
                specks += 1
                continue
            ys, xs = np.nonzero(labels == label)
            box_w = int(xs.max() - xs.min() + 1)
            box_h = int(ys.max() - ys.min() + 1)
            fill = area / (box_w * box_h)
            contents.append({
                "word": word,
                "shape": _contents_shape(fill, max(box_w, box_h) / min(box_w, box_h)),
                "area": area, "box": (box_w, box_h),
                "centre": str(names[(int(ys.min()) + int(ys.max())) // 2,
                                    (int(xs.min()) + int(xs.max())) // 2])})
    regions = (expect or {}).get("regions") or CARD_REGION_COLOURS
    declared = [(regions[shape], shape) for shape in CARD_SHAPES if shape in regions]
    found = Counter(f"{c['word']} {c['shape']}" for c in contents)
    wanted = Counter(f"{word} {shape}" for word, shape in declared)
    unfilled: list[str] = []
    ratios: list[float] = []
    for word, shape in declared:
        candidates = [c for c in contents if c["word"] == word]
        if not candidates:
            continue
        biggest = max(candidates, key=lambda c: c["area"])
        ratio = biggest["area"] / _contents_filled_area(shape, *biggest["box"])
        ratios.append(ratio)
        if ratio < CONTENTS_FILL_LINE or biggest["centre"] != word:
            unfilled.append(f"{shape} (filled share {ratio:.2f}, "
                            f"centre reads {biggest['centre']})")
    out: dict = {"contents_count": len(contents),
                 "contents_declared": len(declared),
                 "contents_specks": specks,
                 "contents_pairs": ", ".join(sorted(found.elements())),
                 "contents_missing": ", ".join(sorted((wanted - found).elements())),
                 "contents_extra": ", ".join(sorted((found - wanted).elements()))}
    if ratios:
        out["contents_fill"] = round(min(ratios), 3)
        out["contents_unfilled"] = ", ".join(unfilled)
    return out


FIGURE_NOT_PROVEN = [
    "Whether the figure is the same person — the check reads the silhouette's proportions, placement and arm arrangement against the reference figure's, not an identity.",
    "Whether the cloak is well made — the check reads that a substantial share of the figure reads red, not the garment's shape or fall.",
    "Whether the drawing is any good — flat shapes on the fixture's ground are what this fixture can judge; the review judges the picture itself.",
]


def _figure_read(rgb: np.ndarray) -> dict | None:
    """A figure's shape read off a picture whose ground is the
    fixture's magenta: how much of the frame the figure takes, its
    proportions and placement, and its arms — how far the figure
    reaches right at shoulder height (the reference's raised arm)
    and left at waist height (its lowered one). None when no figure
    stands out from the ground."""
    dist = np.abs(rgb.astype(np.int32) - np.array([255, 0, 255])).max(axis=2)
    mask = dist > 60
    if mask.sum() < 100:
        return None
    height, width = mask.shape
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    box_h, box_w = y1 - y0 + 1, x1 - x0 + 1

    def band(f0: float, f1: float) -> tuple[int, int]:
        part = mask[y0 + int(f0 * box_h):y0 + int(f1 * box_h), :]
        cols = np.nonzero(part.any(axis=0))[0]
        return int(cols.min()), int(cols.max())

    mid_lo, mid_hi = band(0.55, 0.65)      # the torso alone
    _, high_hi = band(0.20, 0.30)          # the shoulder band
    low_lo, _ = band(0.25, 0.40)           # the waist band
    red = ((rgb[:, :, 0].astype(np.int32)
            - np.maximum(rgb[:, :, 1], rgb[:, :, 2])) > 60) & (rgb[:, :, 0] > 100)
    return {"share": float(mask.mean()), "aspect": box_w / box_h,
            "centre": (float(xs.mean() / width), float(ys.mean() / height)),
            "reach_right_high": (high_hi - mid_hi) / width,
            "reach_left_low": (mid_lo - low_lo) / width,
            "red_share": float((red & mask).sum() / mask.sum())}


def judge_figure(path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """A reference generation that must keep its figure (issue #1068):
    the picture checks, then the output's figure read against the
    silhouette fixture's own — the proportions, placement and arm
    arrangement the ask promises to preserve — and the one change
    the ask names, a red cloak, read as the figure's red share. The
    case used to be judged as a plain picture, so the input returned
    untouched passed and a different figure in a cloak passed: the
    claimed axis was judged by no layer. The bars are set from the
    fixture's own read (share 0.152, aspect 0.507, shoulder reach
    0.172, waist reach 0.055, red share 0.0): a generated redraw
    varies, a different figure does not fit inside them."""
    result = judge_picture(path, expect_size=expect_size, declared=FIGURE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    import tempfile

    from depthdriver.smoke import fixtures

    with Image.open(path) as im:
        out = _figure_read(np.asarray(im.convert("RGB"), dtype=np.uint8))
    with tempfile.TemporaryDirectory() as td:
        fixture_path = fixtures.silhouette(Path(td) / "silhouette.png")
        with Image.open(fixture_path) as im:
            want = _figure_read(np.asarray(im.convert("RGB"), dtype=np.uint8))
    if out is None:
        result["problems"].append(
            "no figure stands out from the magenta ground — the generation "
            "did not keep a figure on the ground it was asked for")
        result["verdict"] = "fail"
        return result
    m = result["measurements"]
    m["figure_share"] = f"{out['share']:.3f} (reference {want['share']:.3f})"
    m["figure_aspect"] = f"{out['aspect']:.2f} (reference {want['aspect']:.2f})"
    m["figure_centre"] = (f"{out['centre'][0]:.2f}, {out['centre'][1]:.2f} "
                          f"(reference {want['centre'][0]:.2f}, {want['centre'][1]:.2f})")
    m["reach_right_high"] = f"{out['reach_right_high']:.3f}"
    m["reach_left_low"] = f"{out['reach_left_low']:.3f}"
    m["cloak_red_share"] = f"{out['red_share']:.3f}"
    if not want["share"] * 0.5 <= out["share"] <= want["share"] * 1.9:
        result["problems"].append(
            f"the figure takes {out['share']:.3f} of the frame against the "
            f"reference's {want['share']:.3f} — a figure of a different scale "
            "came back, not the reference redrawn")
    if abs(out["aspect"] - want["aspect"]) > 0.18:
        result["problems"].append(
            f"the figure's proportions read {out['aspect']:.2f} wide-to-tall "
            f"against the reference's {want['aspect']:.2f} — the redraw "
            "changed the figure's build")
    if (abs(out["centre"][0] - want["centre"][0]) > 0.13
            or abs(out["centre"][1] - want["centre"][1]) > 0.13):
        result["problems"].append(
            "the figure stands somewhere else in the frame than the "
            "reference — its placement was part of what had to survive")
    if out["reach_right_high"] < 0.08:
        result["problems"].append(
            "no arm reaches out at shoulder height on the reference's side — "
            "the raised arm the ask names did not survive the redraw")
    if not 0.02 <= out["reach_left_low"] <= 0.10:
        result["problems"].append(
            "the lowered arm's reach at the waist is missing or grown — "
            "the arm arrangement the ask names did not survive the redraw")
    if out["red_share"] < 0.10:
        result["problems"].append(
            "the figure carries almost no red — the cloak the ask names as "
            "the one change is not there")
    if result["problems"]:
        result["verdict"] = "fail"
    return result


MASK_NOT_PROVEN = [
    "Whether the mask's edges are tight enough to cut a layer from — the check proves the mask sits on the part it was asked for, on the suite's drawn figure, whose head region is known; it does not prove a production-grade edge.",
    "Whether the finder segments a real picture's named part this exactly — the placement is proven against the fixture's drawn head, not against a part a person would have to mark by eye.",
]

# The mask's placement bar (issue #1767): the segment case asks for one
# named part — the head — whose region the fixture's own drawing fixes,
# so the mask and the region must mostly coincide: most of the mask on
# the part, and most of the part under the mask. The line is the
# majority line, not a tuned fit: the whole-figure mask puts about an
# eighth of itself inside the head region and the ground puts none of
# itself there, so a half is the weakest line that still separates the
# right mask from the wrong ones the case's purpose names, and the
# weakest line that still means "mostly".
MASK_HEAD_MIN_SHARE = 0.5


def _head_region(shape: tuple[int, int]) -> np.ndarray:
    """The silhouette fixture's head as a boolean mask at `shape`
    (height, width): the ellipse the fixture's figure is drawn with
    (fixtures.FIGURE_HEAD), drawn the fixture's own way and scaled to
    the mask's canvas — a segment run returns its mask at the size it
    was fed, and the head's place is a share of the canvas, not a pixel
    address, so the region scales with it."""
    from PIL import ImageDraw

    from depthdriver.smoke import fixtures

    height, width = shape
    im = Image.new("L", (fixtures.SIZE, fixtures.SIZE), 0)
    ImageDraw.Draw(im).ellipse(list(fixtures.FIGURE_HEAD), fill=255)
    if (width, height) != (fixtures.SIZE, fixtures.SIZE):
        im = im.resize((width, height), Image.NEAREST)
    return np.asarray(im, dtype=np.uint8) > 127


def judge_mask(path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """The mask checks: exists, decodes, the size asked for, claims a sane
    share of the picture — and sits on the part the case named. An empty
    mask means the finder missed its part; a mask claiming (nearly) the
    whole picture means it found nothing in particular — the same failure
    wearing the opposite sign. The sanity checks alone cannot tell the
    right mask from a wrong one of a sane size: the segment case asks for
    the figure's head, and the fixture that case feeds draws the figure
    itself, so the head's region is known exactly — the mask must lie
    mostly on it and cover most of it. Before this read existed, the
    whole-figure mask and the ground itself passed a case whose purpose
    names both as the wrong answers (issue #1767)."""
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
    if not problems:
        claimed = grey > 127
        head = _head_region(grey.shape)
        inside = int((claimed & head).sum())
        containment = inside / int(claimed.sum())
        head_coverage = inside / int(head.sum())
        measurements.update({
            "head_iou": round(inside / int((claimed | head).sum()), 4),
            "head_containment": round(containment, 4),
            "head_coverage": round(head_coverage, 4)})
        if head_coverage < MASK_HEAD_MIN_SHARE:
            problems.append(
                f"the mask covers {head_coverage:.0%} of the figure's head — the part "
                "it was asked for sits mostly outside the mask, so the mask names "
                "the ground or another part, not the head")
        if containment < MASK_HEAD_MIN_SHARE:
            problems.append(
                f"only {containment:.0%} of the mask lies on the figure's head — "
                "the mask claims much more than the part it was asked for")
    return _out("fail" if problems else "pass", measurements, problems, MASK_NOT_PROVEN)


DEPTH_NOT_PROVEN = [
    "Whether the map's values are right in absolute terms — the check proves the depth ordering and the spread on the suite's drawn figure, whose near and far regions are known; it does not prove calibrated distances, fine depth detail, or the map's worth as a compositing input.",
    "Whether the model reads a real picture's depth this cleanly — the ordering is proven against the fixture's flat ground and solid figure, not against a scene with graded depth.",
]

# The depth lines (issue #1062): the depth case feeds the silhouette
# fixture — one solid figure on a flat ground — whose depth reading is
# known before any model runs: the figure stands in front of its
# ground, so a right map separates the two regions by a margin (the
# figure's mean brighter than the ground's, near reading white) and
# varies across the picture. The wrong answers the case's purpose
# names sit on the other sides of these lines: a flat map separates
# nothing (spread and margin both near zero), an inverted map
# separates them the wrong way (a negative margin), and a map of a
# different picture puts its bright region somewhere else, so the
# margin against this picture's figure collapses. The spread line is
# a whisper line: a true map of this fixture is bimodal — two flat
# regions at two depths — so its 5–95 percentile span is a large
# share of the scale; 16 levels sits far under any true reading and
# far above a flat field's mottling. The margin line is a tenth of
# the scale: the true separation on this fixture measures most of the
# scale, and a wrong picture's bright region aligns with this
# picture's figure only by chance, which a tenth still separates.
DEPTH_SPREAD_MIN = 16
DEPTH_MARGIN_MIN = 25


def _figure_region(before: np.ndarray) -> np.ndarray:
    """The fed picture's figure as a boolean mask: every pixel that is
    not the picture's ground. The ground is the picture's most common
    colour (the silhouette fixture's flat field, most of its frame);
    the figure is what stands on it. Derived from the picture the run
    was fed, never from a second hand-drawn copy of it."""
    flat = before.reshape(-1, before.shape[-1])
    colours, counts = np.unique(flat, axis=0, return_counts=True)
    ground = colours[int(np.argmax(counts))]
    return np.abs(before.astype(np.int32) - ground.astype(np.int32)).max(axis=2) > 60


def judge_depth(before: Path, path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """The depth checks: the map exists, decodes, comes back at the
    fed picture's size — and reads the fed picture's depth: not flat,
    and the figure nearer (brighter) than its ground by the margin.
    The sanity checks alone cannot tell the right map from the wrong
    ones the case's purpose names — a flat map, an inverted map and a
    map of another picture are all sane grayscale pictures of the
    right size — so the verdict reads the map against the picture it
    was made from, the way the mask judge reads its mask against the
    fixture's known head region (issue #1062, on the mask judge's
    form, adapted: the mask judge's regions are the fixture's drawn
    shapes; this judge's are the fed picture's own two regions)."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no picture was saved at {Path(path).name}"], DEPTH_NOT_PROVEN)
    try:
        with Image.open(path) as im:
            im.load()
            grey = np.asarray(im.convert("L"), dtype=np.uint8)
            size = (im.size[0], im.size[1])
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the saved file does not decode as a picture ({exc})"], DEPTH_NOT_PROVEN)
    if not Path(before).is_file():
        return _out("fail", {}, [f"the picture the map was made from is missing at {Path(before).name}"], DEPTH_NOT_PROVEN)
    with Image.open(before) as im:
        im.load()
        fed = np.asarray(im.convert("RGB"), dtype=np.uint8)
        fed_size = (im.size[0], im.size[1])
    measurements = {"width": size[0], "height": size[1]}
    problems: list[str] = []
    if expect_size and size != tuple(expect_size):
        problems.append(f"the map is {size[0]}x{size[1]}, but {expect_size[0]}x{expect_size[1]} was asked for")
    if size != fed_size:
        problems.append(
            f"the map is {size[0]}x{size[1]}, but the picture it was made from is "
            f"{fed_size[0]}x{fed_size[1]} — a depth map comes back at its picture's own size")
    if not problems:
        figure = _figure_region(fed)
        lo, hi = np.percentile(grey, [5, 95])
        spread = float(hi - lo)
        figure_mean = float(grey[figure].mean()) if figure.any() else 0.0
        ground_mean = float(grey[~figure].mean()) if (~figure).any() else 0.0
        margin = figure_mean - ground_mean
        measurements.update({"spread": round(spread, 2),
                             "figure_mean": round(figure_mean, 2),
                             "ground_mean": round(ground_mean, 2),
                             "margin": round(margin, 2)})
        if spread < DEPTH_SPREAD_MIN:
            problems.append(
                f"the map is flat — its values span only {spread:.0f} levels, "
                "so it separates nothing in the picture")
        elif margin < 0:
            problems.append(
                f"the map reads the figure farther than its ground (figure mean "
                f"{figure_mean:.0f} against ground {ground_mean:.0f}) — the depth "
                "is inverted, near and far swapped")
        elif margin < DEPTH_MARGIN_MIN:
            problems.append(
                f"the map barely separates the figure from its ground (figure mean "
                f"{figure_mean:.0f} against ground {ground_mean:.0f}, a margin of "
                f"{margin:.0f} levels) — it does not read this picture's depth")
    return _out("fail" if problems else "pass", measurements, problems, DEPTH_NOT_PROVEN)


POSE_NOT_PROVEN = [
    "Whether the skeleton is the pose the frame asked for — the check proves a colored skeleton on black, not that every joint is right.",
    "Whether a generated frame followed this map — that read belongs to the frames run that drew the frame.",
]


def judge_pose(path: Path, *, expect_size: tuple[int, int] | None = None) -> dict:
    """The pose-map checks: the map exists, decodes, sits on a black ground,
    and carries a colored skeleton. A blank field, a photograph, and a map
    with almost no drawn limbs all fail."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no picture was saved at {Path(path).name}"], POSE_NOT_PROVEN)
    try:
        with Image.open(path) as im:
            im.load()
            rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
            size = (im.size[0], im.size[1])
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the saved file does not decode as a picture ({exc})"], POSE_NOT_PROVEN)
    lit = rgb.max(axis=2) > 32
    share = float(lit.mean()) if lit.size else 0.0
    dark = float((rgb.max(axis=2) <= 32).mean()) if rgb.size else 0.0
    colored = lit & ((rgb.max(axis=2) - rgb.min(axis=2)) > 40)
    measurements = {"width": size[0], "height": size[1], "skeleton_share": round(share, 4),
                    "black_share": round(dark, 4)}
    problems: list[str] = []
    if expect_size and size != tuple(expect_size):
        problems.append(f"the map is {size[0]}x{size[1]}, but {expect_size[0]}x{expect_size[1]} was asked for")
    if dark < 0.6:
        problems.append(f"the ground is not black — only {dark:.0%} of the map is dark")
    if not 0.001 < share < 0.35:
        problems.append(f"the skeleton covers {share:.1%} of the map")
    if lit.any() and float(colored.sum() / max(int(lit.sum()), 1)) < 0.5:
        problems.append("the drawn limbs are not the OpenPose colors")
    return _out("fail" if problems else "pass", measurements, problems, POSE_NOT_PROVEN)


INPAINT_NOT_PROVEN = [
    "Whether the repaint inside the mask looks right, or matches the ask's words — the check proves the change stayed inside the mask, the masked content was replaced, and the fill reads as the covered region's own ground colour within the re-encode distance; it does not prove the words, a seamless texture, or that a keeper the mask crosses survived.",
    "Whether the model honours a mask on a real picture this exactly — the smoke proves the rigging on the test card, whose pixels are known.",
]
WANGMASK_NOT_PROVEN = [
    "Whether the blend across the mask edge is seamless, or either material looks right — the check proves each material landed on its own side of the mask, read in the fixtures' colour families, not that the join is invisible.",
    "Whether the model blends real materials this cleanly — the smoke proves the placement on the two known fixture materials.",
]
SHEET_NOT_PROVEN = ANIM_NOT_PROVEN + [
    "Whether the strip the handler sliced drew the subject well — that is the frames workflow case's proof; this case proves the handler's own work: the slicing, the aligning and the packing, judged on the sheet it registered.",
]


def _mask_region(mask_path: Path, size: tuple[int, int]) -> np.ndarray:
    """A mask fixture read the way the masked workflows read it: the red
    channel at the picture's size, white (≥128) marking the inside."""
    with Image.open(mask_path) as im:
        rgb = im.convert("RGB")
        if rgb.size != tuple(size):
            rgb = rgb.resize(tuple(size), Image.NEAREST)
        red = np.asarray(rgb)[..., 0]
    return red >= 128


# A pixel counts as changed when its largest per-channel move from the
# input passes this: a codec round-trip shifts values by a few points,
# never by this much, so a move past it is a repaint, not noise.
MASK_CHANGE_TOLERANCE = 24
# The shares an inpaint verdict is held to: outside the mask, at most
# this share of pixels may have changed (a stray speck is measurement
# noise; a repainted shape is not); inside it, at least this share of
# the pixels that held covered content must have changed (the fill
# replaces what the mask covered — the ground under it was already the
# fill's colour, so the region's whole area is the wrong denominator).
INPAINT_OUTSIDE_MAX = 0.02
INPAINT_CONTENT_MIN = 0.9
# The band around the mask's edge left out of both samples: a latent
# mask feathers a few pixels past the drawn edge, so adherence is
# judged on the cores on each side of it.
MASK_EDGE_PX = 4


def judge_inpaint(before: Path, mask_path: Path, after: Path, *,
                  expect_size: tuple[int, int] | None = None) -> dict:
    """An inpaint run: the picture checks on the output, plus the mask
    adherence the case exists for — outside the mask the output must be
    the input again (within re-encode tolerance), inside it what the
    mask covered must be gone, and the fill must read as that covered
    region's own ground colour (issue #1231)."""
    result = judge_picture(after, expect_size=expect_size, declared=INPAINT_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    try:
        with Image.open(before) as im:
            src = np.asarray(im.convert("RGB"), dtype=np.int16)
        with Image.open(after) as im:
            out = np.asarray(im.convert("RGB"), dtype=np.int16)
    except (OSError, ValueError) as exc:
        result["verdict"] = "fail"
        result["problems"].append(f"the input picture does not decode ({exc})")
        return result
    if out.shape != src.shape:
        result["verdict"] = "fail"
        result["problems"].append(f"the output is {out.shape[1]}x{out.shape[0]} but the input was "
                                  f"{src.shape[1]}x{src.shape[0]} — a masked edit keeps the frame")
        return result
    inside = _mask_region(mask_path, (src.shape[1], src.shape[0]))
    if not inside.any() or inside.all():
        result["verdict"] = "fail"
        result["problems"].append("the mask covers " +
                                  ("the whole picture" if inside.all() else "nothing") +
                                  " — adherence cannot be judged without both regions")
        return result
    from depthdriver.imaging._mask import erode

    core_in = erode(inside, MASK_EDGE_PX)
    core_out = erode(~inside, MASK_EDGE_PX)
    if not core_in.any() or not core_out.any():
        result["verdict"] = "fail"
        result["problems"].append("the mask leaves no core on one side of its edge — "
                                  "adherence cannot be judged")
        return result
    changed = np.abs(out - src).max(axis=2) > MASK_CHANGE_TOLERANCE
    outside_share = float(changed[core_out].mean())
    # What the mask covered, inside its core: the pixels that differ
    # from the region's own modal colour (its ground). The fill's proof
    # is those pixels changing — the ground between them was already
    # the colour the ask fills with.
    colours, counts = np.unique(src[core_in].reshape(-1, 3), axis=0, return_counts=True)
    ground = colours[counts.argmax()]
    content = core_in & (np.abs(src - ground).max(axis=2) > MASK_CHANGE_TOLERANCE)
    content_share = float(content.sum() / core_in.sum())
    content_changed = float(changed[content].mean()) if content.any() else 0.0
    # The fill's colour, against the covered region's own ground — the
    # colour the ask fills with (issue #1231). A disc in a different
    # green changes the covered content and still fails this.
    field_match = np.abs(out - ground).max(axis=2) <= MASK_CHANGE_TOLERANCE
    field_share = float(field_match[core_in].mean())
    result["measurements"].update({"mask_share": round(float(inside.mean()), 4),
                                   "outside_changed_share": round(outside_share, 4),
                                   "inside_changed_share": round(float(changed[inside].mean()), 4),
                                   "content_share": round(content_share, 4),
                                   "content_changed_share": round(content_changed, 4),
                                   "field_match_share": round(field_share, 4)})
    if outside_share > INPAINT_OUTSIDE_MAX:
        result["verdict"] = "fail"
        result["problems"].append(f"the run repainted outside the mask: {outside_share:.1%} of the "
                                  f"unmasked pixels changed (at most {INPAINT_OUTSIDE_MAX:.0%} is "
                                  "re-encode noise)")
    if content_share < 0.01:
        result["verdict"] = "fail"
        result["problems"].append("the mask covers nothing but the ground colour — there is no "
                                  "covered content whose removal could prove the fill")
    elif content_changed < INPAINT_CONTENT_MIN:
        result["verdict"] = "fail"
        result["problems"].append(f"the masked region still holds what it covered: only "
                                  f"{content_changed:.1%} of the covered content's pixels changed "
                                  f"— the fill did not replace them (at least "
                                  f"{INPAINT_CONTENT_MIN:.0%} must)")
    if field_share < INPAINT_CONTENT_MIN:
        colour = tuple(int(v) for v in ground)
        result["verdict"] = "fail"
        result["problems"].append(f"the fill does not match the field: only {field_share:.1%} of the "
                                  f"masked core is the covered region's own colour {colour} "
                                  f"(at least {INPAINT_CONTENT_MIN:.0%} must)")
    return result


# The two Wang fixtures' colour families, as predicates over RGB pixels:
# the grass reads green-dominant (its green channel clears the other two
# by a margin, in the base and in every stroke), the stone reads
# near-grey (its channels within a few points of each other, flagstones
# and gaps alike). A repaint of either material stays in its family
# unless something else was drawn in its place.
def _green_dominant(rgb: np.ndarray) -> np.ndarray:
    arr = rgb.astype(np.int16)
    return (arr[..., 1] - np.maximum(arr[..., 0], arr[..., 2])) >= 16


def _near_grey(rgb: np.ndarray) -> np.ndarray:
    arr = rgb.astype(np.int16)
    return (arr.max(axis=-1) - arr.min(axis=-1)) <= 16


# The shares a Wang placement verdict is held to: on each side's core,
# at least this share of pixels must read as that side's material family.
WANG_INSIDE_MIN = 0.5
WANG_OUTSIDE_MIN = 0.5

# The blend verdict's lines (issue #1232). Placement says the materials
# are on the right sides; these say the join between them is a blend and
# the inset surface is still itself. All four are shares of a scale the
# case's own pictures set, measured on composites built from the Wang
# fixtures (a hard stencil paste, and alpha ramps of 3, 6 and the full
# band width of 10px at the fixtures' 256px):
# - the colour step across the mask's edge line, net of the materials'
#   own texture step and as a share of the full step between the cores:
#   the stencil reads 1.01, the ramps 0.35 / 0.19 / 0.13. A line a
#   viewer can trace sits at the stencil's end of that scale.
WANG_EDGE_STEP_MAX = 0.5
# - the share of the band inside the mask that still reads as the first
#   material's family — the intermix the blend band carries: the
#   stencil reads 0.000, the ramps 0.108 / 0.235 / 0.451. (The mirror
#   read on the outside band is blind for these families: a grass/stone
#   mix keeps reading green-dominant until it is nearly all stone, so
#   the outside band's grey share is 0.000 on every composite, stencil
#   included — the intermix is judged where it can be seen.)
WANG_BAND_GREEN_MIN = 0.15
# - the masked core's luminance spread as a share of the second
#   fixture's own: an honest inset reads 0.94; a flattened, lifted
#   repaint of the same stone (0.4x contrast, +42 luma) reads 0.38.
WANG_CONTRAST_MIN = 0.6
# - the masked core's mean colour distance from the second fixture's,
#   in units of the fixture's own luminance spread: the honest inset
#   reads 0.36, the flattened/lifted one 1.16.
WANG_COLOUR_SHIFT_MAX = 0.75


def _straddle_step(out: np.ndarray, region: np.ndarray) -> float:
    """The mean per-channel colour step across a region's edge line:
    for every pixel pair the edge separates (a pixel in the region, its
    right or lower neighbour outside it), the mean absolute channel
    difference, averaged over all such pairs."""
    diffs = []
    m = region[:, :-1] & ~region[:, 1:]
    if m.any():
        diffs.append(np.abs(out[:, :-1].astype(np.int16) - out[:, 1:].astype(np.int16))[m])
    m = region[:-1, :] & ~region[1:, :]
    if m.any():
        diffs.append(np.abs(out[:-1].astype(np.int16) - out[1:].astype(np.int16))[m])
    if not diffs:
        return 0.0
    return float(np.concatenate(diffs).mean())


def _blend_problems(out: np.ndarray, mat2: np.ndarray, inside: np.ndarray,
                    core_in: np.ndarray, core_out: np.ndarray, margin: int,
                    result: dict) -> None:
    """The transition and character reads of a Wang blend (issue
    #1232), over a placement that already passed: the edge line, the
    intermix in the band inside the mask, and the second material's
    survival in the masked core. Appends measurements and, for each
    failed read, a problem."""
    from depthdriver.imaging._mask import erode

    outf = out.astype(np.float64)
    cin = outf[core_in].mean(axis=0)
    cout = outf[core_out].mean(axis=0)
    full_step = float(np.abs(cin - cout).mean())
    if full_step <= 0:
        return
    # The texture baseline: the same straddle read across boundaries
    # drawn deep inside each side, where no join exists — what the
    # materials' own grain contributes to an edge step.
    edge = _straddle_step(out, inside)
    controls = []
    deep_in = erode(inside, margin + 2)
    if deep_in.any() and (~deep_in & inside).any():
        controls.append(_straddle_step(out, deep_in))
    deep_out = erode(~inside, margin + 2)
    if deep_out.any() and (~deep_out & ~inside).any():
        controls.append(_straddle_step(out, deep_out))
    texture = float(np.mean(controls)) if controls else 0.0
    edge_share = max(0.0, edge - texture) / full_step

    band_in = inside & ~core_in
    green_in_band = float(_green_dominant(out[band_in]).mean()) if band_in.any() else 0.0
    axis = cin - cout
    proj = ((outf - cout) @ axis) / float(axis @ axis)
    mix_in_band = float(((proj > 0.2) & (proj < 0.8))[band_in].mean()) if band_in.any() else 0.0

    lum = outf @ np.array([0.299, 0.587, 0.114])
    lum2 = mat2.astype(np.float64) @ np.array([0.299, 0.587, 0.114])
    spread2 = float(lum2.std())
    contrast = float(lum[core_in].std()) / spread2 if spread2 > 0 else 1.0
    shift = float(np.abs(cin - mat2.astype(np.float64).reshape(-1, 3).mean(axis=0)).mean()) / spread2 \
        if spread2 > 0 else 0.0

    result["measurements"].update({
        "edge_step_share": round(edge_share, 4),
        "inside_band_green_share": round(green_in_band, 4),
        "inside_band_mix_share": round(mix_in_band, 4),
        "inside_contrast_ratio": round(contrast, 4),
        "inside_colour_shift": round(shift, 4)})
    if edge_share > WANG_EDGE_STEP_MAX:
        result["verdict"] = "fail"
        result["problems"].append(f"the mask's edge is still a line in the output: the colour "
                                  f"step across it is {edge_share:.1%} of the full step between "
                                  f"the two materials (at most {WANG_EDGE_STEP_MAX:.0%} can "
                                  f"pass) — the second surface sits in the first as a patch "
                                  f"with a traceable outline, not a blend")
    if green_in_band < WANG_BAND_GREEN_MIN:
        result["verdict"] = "fail"
        result["problems"].append(f"the two surfaces do not intermingle across the join: only "
                                  f"{green_in_band:.1%} of the band inside the mask reads as "
                                  f"the first material mixed in (at least "
                                  f"{WANG_BAND_GREEN_MIN:.0%} must) — the materials meet as a "
                                  f"wall at the edge, not as a gradient")
    if contrast < WANG_CONTRAST_MIN:
        result["verdict"] = "fail"
        result["problems"].append(f"the second material's character did not survive: the masked "
                                  f"core's contrast is {contrast:.1%} of the stone fixture's "
                                  f"own (at least {WANG_CONTRAST_MIN:.0%} must) — the inset "
                                  f"reads washed flat against its Given")
    if shift > WANG_COLOUR_SHIFT_MAX:
        result["verdict"] = "fail"
        result["problems"].append(f"the second material's colour did not survive: the masked "
                                  f"core's average colour sits {shift:.2f} of the stone "
                                  f"fixture's own variation away from the fixture's (at most "
                                  f"{WANG_COLOUR_SHIFT_MAX:.2f} can pass) — the inset is a "
                                  f"different, paler surface than its Given")


def judge_wangmask(first: Path, second: Path, mask_path: Path, after: Path, *,
                   expect_size: tuple[int, int] | None = None) -> dict:
    """A masked Wang blend: the picture checks on the output, plus the
    placement the case exists for — the second material (the stone
    fixture, near-grey) present inside the mask, the first (the grass,
    green-dominant) holding outside it. The band around the mask's edge
    is left out of both samples: the workflow blends across the edge, so
    placement is judged on the cores on each side of it.

    Placement is not transition (issue #1232): a stencil paste of the
    stone into the grass passes every placement leg while the join the
    case asks for — a soft, gradual blend — never happens. So a placed
    output is read further, in `_blend_problems`: the colour step
    across the mask's edge line (a traceable outline fails), the first
    material's share intermixed in the band inside the mask (a wall
    fails), and the second material's character in the masked core —
    its contrast and its average colour against its Given (a washed,
    paler inset fails)."""
    result = judge_picture(after, expect_size=expect_size, declared=WANGMASK_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    try:
        with Image.open(first) as im:
            mat1 = np.asarray(im.convert("RGB"))
        with Image.open(second) as im:
            mat2 = np.asarray(im.convert("RGB"))
        with Image.open(after) as im:
            out = np.asarray(im.convert("RGB"))
    except (OSError, ValueError) as exc:
        result["verdict"] = "fail"
        result["problems"].append(f"a picture the case fed does not decode ({exc})")
        return result
    if out.shape != mat1.shape:
        result["verdict"] = "fail"
        result["problems"].append(f"the output is {out.shape[1]}x{out.shape[0]} but the first "
                                  f"material was {mat1.shape[1]}x{mat1.shape[0]} — a blend "
                                  "keeps the frame")
        return result
    inside = _mask_region(mask_path, (out.shape[1], out.shape[0]))
    from depthdriver.imaging._mask import erode

    margin = max(2, round(min(out.shape[:2]) * 0.04))
    core_in = erode(inside, margin)
    core_out = erode(~inside, margin)
    if not core_in.any() or not core_out.any():
        result["verdict"] = "fail"
        result["problems"].append("the mask leaves no core on one side of its edge — "
                                  "placement cannot be judged")
        return result
    grass_share = float(_green_dominant(mat1).mean())
    stone_share = float(_near_grey(mat2).mean())
    grey_in = float(_near_grey(out[core_in]).mean())
    green_out = float(_green_dominant(out[core_out]).mean())
    result["measurements"].update({"mask_share": round(float(inside.mean()), 4),
                                   "grass_fixture_green_share": round(grass_share, 4),
                                   "stone_fixture_grey_share": round(stone_share, 4),
                                   "inside_grey_share": round(grey_in, 4),
                                   "outside_green_share": round(green_out, 4)})
    if grey_in < WANG_INSIDE_MIN:
        result["verdict"] = "fail"
        result["problems"].append(f"the second material did not land inside the mask: only "
                                  f"{grey_in:.1%} of the masked core reads as its near-grey "
                                  f"family (the stone fixture itself reads {stone_share:.1%}; "
                                  f"at least {WANG_INSIDE_MIN:.0%} must)")
    if green_out < WANG_OUTSIDE_MIN:
        result["verdict"] = "fail"
        result["problems"].append(f"the first material did not hold outside the mask: only "
                                  f"{green_out:.1%} of the outside core reads as its "
                                  f"green-dominant family (the grass fixture itself reads "
                                  f"{grass_share:.1%}; at least {WANG_OUTSIDE_MIN:.0%} must)")
    if grey_in >= WANG_INSIDE_MIN and green_out >= WANG_OUTSIDE_MIN:
        # The transition reads are only meaningful over a true
        # placement: their scales are the two cores' own colours.
        _blend_problems(out, mat2, inside, core_in, core_out, margin, result)
    return result


def judge_sheet(path: Path, *, spec: dict | None, frames: int) -> dict:
    """A flatanim down-sheet: the handler's packed product, judged as
    what it is. The strip spec the handler recorded when it packed the
    sheet (finish.strip's {count, columns, w, h}) is the claim: the
    sheet must pack exactly the frames that were asked for, at the
    spec's cell size; and the anim judge reads it as the strip it is —
    every frame holding a figure, the animation QA over the frames,
    the ground contact's steadiness among it. (No separate baseline
    bar: on an opaque strip the alignment has no alpha to anchor on,
    so the figures' exact rows are the drawing's, not the packing's —
    what the packing promises is the count and the geometry, and the
    contact patch's steadiness is the foot-slide check's, already
    gated inside the anim judge.)"""
    declared = SHEET_NOT_PROVEN
    if not isinstance(spec, dict) or spec.get("count") is None \
            or spec.get("w") is None or spec.get("h") is None:
        return _out("fail", {}, ["the run recorded no sheet spec — what the handler packed "
                                 "cannot be checked against what was asked"], declared)
    count = int(spec["count"])
    if count != int(frames):
        return _out("fail", {"sheet_frames": count},
                    [f"the sheet packs {count} frames, but {frames} were asked for"], declared)
    result = judge_anim(path, frames=count)
    result["notProven"] = not_proven(declared)
    if result["verdict"] == "fail":
        return result
    want = (int(spec["w"]) * count, int(spec["h"]))
    got = (result["measurements"]["width"], result["measurements"]["height"])
    result["measurements"]["sheet_cell"] = [int(spec["w"]), int(spec["h"])]
    if got != want:
        result["verdict"] = "fail"
        result["problems"].append(f"the sheet is {got[0]}x{got[1]}, but its spec packs {count} "
                                  f"frames of {spec['w']}x{spec['h']} — {want[0]}x{want[1]}")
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


def judge_wang(path: Path, *, kind: str, size: int, columns: int | None = None) -> dict:
    """A wang / blob tileset: the picture checks on the sheet, plus the join
    read (imaging.tile.join_score) folded into the entry the way judge_tile
    folds its seam score (issue #2357, slice 2). A visible join fails, at the
    seam score's own lines. The read stands only when the sheet is the packed
    atlas the wang action writes — the kind's tiles at the recorded size, in
    sheet order, nothing else on the canvas: a sheet of any other shape (the
    practice sheet carries a caption band over its tiles) keeps the picture
    verdict alone, and the entry carries no seam score — the shape wang
    entries stood in before this read existed, the measure not speaking
    rather than speaking wrong."""
    result = judge_picture(path)
    if result["verdict"] == "fail":
        return result
    from depthdriver.imaging import seamproof, wang
    from depthdriver.imaging.tile import join_score

    try:
        wang.check_kind(kind)
    except ValueError:
        return result
    cols = columns or wang.LAYOUT[kind][1]
    order = wang.masks(kind)
    rows = (len(order) + cols - 1) // cols
    if (result["measurements"].get("width"), result["measurements"].get("height")) != (cols * size, rows * size):
        return result
    with Image.open(path) as im:
        tiles = seamproof.tiles_from_sheet(im.convert("RGBA"), kind, size, cols)
    join = join_score(kind, tiles)
    result["measurements"].update({f"seam_{k}": v for k, v in join.items()})
    if join["verdict"] == "seam":
        result["verdict"] = "fail"
        result["problems"].append(f"the tileset shows a visible seam where its tiles join (worst join step {join['worst']}x the usual step inside the tiles)")
    return result


def seat_read(path: Path, placement: dict) -> dict:
    """The overlay seat read (issue #2357, slice 3): the placed picture's
    silhouette, taken with the guide checker's own box and centroid reads,
    against the seat the overlay action recorded applying (the placement
    record picchecks writes beside its kept pictures). The measurements
    the runner folds into the entry: the expected box and centre the
    record carries, the box the picture actually reads, their agreement
    (box IoU), and the centre's shift as a share of the canvas diagonal —
    the guide checker's own computation, so the settlement draws at its
    lines. A record carrying no expected seat, or a picture reading no
    silhouette, folds what stands and no agreement: the measure did not
    speak, and the settlement reads it so."""
    from depthdriver.imaging.guidecheck import _bbox, _box_iou, silhouette

    out: dict = {}
    expect_box = placement.get("box")
    expect_centre = placement.get("centroid")
    if expect_box is not None:
        out["placement_box_expect"] = expect_box
    if expect_centre is not None:
        out["placement_centroid_expect"] = expect_centre
    with Image.open(path) as im:
        mask, _basis = silhouette(im.convert("RGBA"))
    box = _bbox(mask)
    out["placement_box"] = list(box) if box is not None else None
    if box is None or expect_box is None or expect_centre is None:
        return out
    ys, xs = np.nonzero(mask)
    height, width = mask.shape
    diag = float(np.hypot(width, height)) or 1.0
    out["placement_box_iou"] = round(_box_iou(tuple(expect_box), box), 4)
    out["placement_centroid_shift"] = round(
        float(np.hypot(float(xs.mean()) - expect_centre[0],
                       float(ys.mean()) - expect_centre[1])) / diag, 4)
    return out


def judge_guide(guide_path: Path, out_path: Path, *, expect_size: tuple[int, int] | None = None,
                color: bool = True) -> dict:
    """A guide redraw: the picture checks plus the guide checker against the
    guide the run was given. Keeping the guide is the workflow's whole job.
    A case may waive the colour floor (color=False, declared in
    catalog/smoke.yaml): a correct redraw is a silhouette-style drawing,
    near-grayscale by nature (issue #463)."""
    result = judge_picture(out_path, expect_size=expect_size, color=color, declared=GUIDE_NOT_PROVEN)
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


def judge_mesh(path: Path, *, one_body: bool = False, before: Path | None = None) -> dict:
    """A mesh: the file exists, parses as a .glb, and has vertices and faces.

    With `one_body` — the workflow mesh/refine cases — the one-body result
    is part of the verdict: a mesh that came back fragmented fails, because
    one connected body is what those routes promise, and nothing else
    judges their output. Without it — the body/smooth action cases, whose
    drivers already gate the shape they build — the one-body numbers are
    recorded as measurements only: on a synthetic input its pass/fail is
    information, not the verdict.

    With `before` — the refine cases, workflow and edit action alike —
    the body it was fed is read against the body that came back
    (drivers/proportion.refine_reading): a refine's claim is the
    change, so a return that moved nothing, or that came back a
    different size, fails here even though it passes every mesh
    check above. Before this read existed, a refine returning its
    input byte-for-byte passed both judging layers in full
    (issue #1071)."""
    declared = MESH_ONE_BODY_NOT_PROVEN if one_body else MESH_NOT_PROVEN
    if before is not None:
        declared = declared + [REFINE_NOT_PROVEN]
    if not Path(path).is_file():
        return _out("fail", {}, [f"no mesh was saved at {Path(path).name}"], declared)
    from depthdriver.mesh import glb

    try:
        pts, faces = glb.load(Path(path))
        rep = glb.check(Path(path))
    except Exception as exc:  # a bad .glb is a finding, not a crash
        return _out("fail", {}, [f"the saved file does not parse as a .glb ({exc})"], declared)
    measurements = {"verts": int(len(pts)), "faces": int(len(faces)),
                    "one_body_ok": bool(rep.get("ok")), "one_body_share": rep.get("share"),
                    "pieces": rep.get("pieces")}
    problems = []
    if not len(pts) or not len(faces):
        problems.append("the mesh has no vertices or no faces — it parsed, but there is no body in it")
    elif one_body:
        # Measured directly, not read off the check report: the report
        # only counts pieces once its height bands pass, and fragmentation
        # is this verdict's question whatever the bands say.
        share, pieces = glb.largest_share(faces, len(pts))
        measurements["one_body_share"] = round(share, 4)
        measurements["pieces"] = pieces
        if pieces > 1 and share < ONE_BODY_MIN_SHARE:
            problems.append(f"the mesh came back in {pieces} pieces — the largest holds "
                            f"{share:.0%} of it, under the {ONE_BODY_MIN_SHARE:.0%} one-body "
                            "line; a body should come back as one piece")
    if before is not None and not problems:
        from depthdriver.drivers import proportion

        try:
            reading = proportion.refine_reading(Path(before), Path(path))
        except Exception as exc:  # a bad fed .glb is a finding, not a crash
            problems.append(f"the body it was fed does not parse as a .glb ({exc}) "
                            "— the change the refine made is unmeasured")
        else:
            measurements.update({
                "fed_verts": reading["verts_before"], "fed_faces": reading["faces_before"],
                "silhouette_delta": reading["silhouette_delta"],
                "silhouette_front": reading["silhouette_front"],
                "silhouette_side": reading["silhouette_side"],
                "extent_x": reading["extent_x"], "extent_y": reading["extent_y"],
                "extent_z": reading["extent_z"]})
            if reading["silhouette_delta"] < REFINE_MIN_SILHOUETTE_DELTA:
                problems.append(
                    f"the body came back unchanged — its front and side silhouettes differ "
                    f"from the fed body's in {reading['silhouette_delta']:.1%} of their area, "
                    f"under the {REFINE_MIN_SILHOUETTE_DELTA:.0%} a refinement must move; "
                    "a refine that returns its input has not refined anything")
            for axis in ("x", "y", "z"):
                ratio = reading[f"extent_{axis}"]
                if ratio < REFINE_EXTENT_MIN or ratio > REFINE_EXTENT_MAX:
                    problems.append(
                        f"the refined body's {axis} extent is {ratio:.2f}x the fed body's — "
                        f"outside the {REFINE_EXTENT_MIN}–{REFINE_EXTENT_MAX} band a refinement "
                        "of the same body stays in; this is a different body, not the fed one refined")
    return _out("fail" if problems else "pass", measurements, problems, declared)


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
    guide promises frames of the subject, not four copies of the guide.

    This is a stage of judge_anim, not a case judge of its own: no case
    carries the `strip` judge any more (the strip-shaped cases are judged
    as animations, which run these checks first and the animation QA on
    top), so the standalone judge key was retired (issue #387) rather
    than left as a verdict path nothing exercises."""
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


def judge_anim(path: Path, *, frames: int, expect_size: tuple[int, int] | None = None,
               loop: bool = False) -> dict:
    """An animation strip: the strip judge's shape checks first (the
    asked-for frames, each holding a figure), then the deterministic
    animation QA over the sliced frames — foot-slide, loop seam, palette
    and accent drift, neighbour agreement, stray islands, collage grids
    and gameplay-scale readability (imaging/animqa). The strip is not
    declared a loop, so the wrap is measured, not gated."""
    result = judge_strip(path, frames=frames, expect_size=expect_size)
    if result["verdict"] == "fail":
        result["notProven"] = not_proven(ANIM_NOT_PROVEN)
        return result
    from depthdriver.imaging import animqa

    with Image.open(path) as im:
        strip_frames = animqa.split_strip(im, frames)
    qa = animqa.check_animation(strip_frames, loop=loop)
    checks = qa["checks"]
    m = result["measurements"]
    foot, seam, drift = checks["foot_slide"]["measurements"], checks["loop_seam"]["measurements"], \
        checks["drift"]["measurements"]
    m.update({"anim_contact_steps": foot["contact_steps"],
              "anim_max_contact_drift_px": foot["max_contact_drift_px"],
              "anim_wrap_change": seam["wrap_change"],
              "anim_off_palette_shares": drift["off_palette_shares"],
              "anim_accent_colour": drift["accent_colour"],
              "anim_accent_retention": drift["accent_retention"],
              "anim_step_ious": drift["step_ious"],
              "anim_max_island_share": checks["islands"]["measurements"]["max_island_share"],
              "anim_grids": checks["collage"]["measurements"]["grids"]})
    for size, per in checks["readability"]["measurements"]["sizes"].items():
        m[f"anim_readability_{size}_share"] = per["share_ratios"]
        m[f"anim_readability_{size}_contrast"] = per["contrast_ratios"]
    result["problems"].extend(p for c in checks.values() for p in c["problems"])
    if result["problems"]:
        result["verdict"] = "fail"
    result["notProven"] = not_proven(ANIM_NOT_PROVEN)
    return result


def judge_frames(guide_path: Path, path: Path, *, frames: int,
                 expect_size: tuple[int, int] | None = None) -> dict:
    """A frames strip read against its guide, frame by frame: the strip
    judge's shape checks first (the strip slices into the asked-for
    frames, each holding a figure), then every frame fitted onto the
    guide the run was given with the guide checker — the same
    silhouette-overlap measure the guide judge applies to a single
    drawing, applied per frame. The measure reads silhouettes, so
    colour is waived inside it by construction; the picture checks'
    colour floor stands as the case declares it, as it did under the
    anim judge.

    The case this judge exists for promises the same figure at the
    same size and in the same position in every frame — a claim about
    each frame's agreement with the guide the frames were conditioned
    on. The anim judge cannot make that read: its contract is the
    strip's shape and the animation QA, and a good strip under it
    moves its figure between frames on purpose (its recorded good
    strip swings its arm, dy 0/12/24/12, and passes). So the per-frame
    read is a judge of its own (issue #1767), and it fails by name at
    the first frame that departs — the frames after it are not read,
    because the claim has already failed where it failed."""
    result = judge_strip(path, frames=frames, expect_size=expect_size)
    if result["verdict"] == "fail":
        result["notProven"] = not_proven(FRAMES_NOT_PROVEN)
        return result
    from depthdriver.imaging.guidecheck import check_guide

    with Image.open(guide_path) as g, Image.open(path) as im:
        guide = g.convert("RGBA")
        strip = im.convert("RGBA")
    cell_w = strip.width // frames
    for i in range(frames):
        cell = strip.crop((i * cell_w, 0, (i + 1) * cell_w, strip.height))
        check = check_guide(guide, cell)
        result["measurements"].update({
            f"frame_{i + 1}_iou": check.get("iou"),
            f"frame_{i + 1}_box_iou": check.get("box_iou"),
            f"frame_{i + 1}_centroid_shift": check.get("centroid_shift")})
        if not check.get("ok"):
            result["verdict"] = "fail"
            result["problems"].append(
                f"frame {i + 1} did not keep its guide: {check.get('message')}")
            break
    result["notProven"] = not_proven(FRAMES_NOT_PROVEN)
    return result


def _colours(path: Path) -> tuple[tuple[int, int], set, set]:
    """A picture's size, its opaque colour set and its full RGBA colour set."""
    with Image.open(path) as im:
        arr = np.asarray(im.convert("RGBA"))
    opaque = {tuple(c) for c in arr[arr[..., 3] >= 128][:, :3].tolist()}
    every = {tuple(c) for c in arr.reshape(-1, 4).tolist()}
    return (arr.shape[1], arr.shape[0]), opaque, every


def _card_ground_noise(path: Path) -> float:
    """The noise level of a test-card-shaped picture: the per-channel
    standard deviation over the card's flat ground (the top strip and the
    left strip, which no shape touches). Flat colour measures ~0; the
    noised card measures its noise sigma."""
    with Image.open(path) as im:
        arr = np.asarray(im.convert("RGB"), dtype=np.float64)
    strips = np.concatenate([arr[:14].reshape(-1, 3), arr[:, :14].reshape(-1, 3)])
    return float(strips.std(axis=0).mean())


def judge_denoise(before: Path, after: Path) -> dict:
    """A denoise run: the picture checks on the output, plus the noise
    comparison the case exists for — the flat areas of the noised card
    must come back at most half as noisy as they went in."""
    result = judge_picture(after, declared=DENOISE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    nb, na = _card_ground_noise(before), _card_ground_noise(after)
    result["measurements"].update({"noise_before": round(nb, 2), "noise_after": round(na, 2)})
    if na > 0.5 * nb:
        result["verdict"] = "fail"
        result["problems"].append(f"the flat areas are still noisy ({na:.1f} against {nb:.1f} going in) "
                                  "— the denoise left most of the noise in")
    return result


def judge_pixel(path: Path, *, expect_size: tuple[int, int]) -> dict:
    """The pixel finish: exactly the game canvas size, and a clean colour
    set — the finish quantizes to a small palette, so a many-coloured
    output is a finish that did not run."""
    result = judge_picture(path, expect_size=expect_size, declared=PIXEL_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    _size, opaque, every = _colours(path)
    result["measurements"].update({"colours": len(every), "opaque_colours": len(opaque)})
    if len(every) > 17:
        result["verdict"] = "fail"
        result["problems"].append(f"the output uses {len(every)} colours — the pixel finish "
                                   "quantizes to a small clean set, so this picture was not finished")
    return result


def judge_majority(before: Path, after: Path, *, cells: int, speckle: tuple) -> dict:
    """A majority-vote downscale: the asked-for cell count, every output
    colour already in the source (a blend or an average would invent
    colours), and the planted speckle colour — in no block's majority —
    gone."""
    result = judge_picture(after, declared=MAJORITY_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    (bw, bh), bcols, _ = _colours(before)
    (aw, ah), acols, _ = _colours(after)
    result["measurements"].update({"colours_before": len(bcols), "colours_after": len(acols)})
    if (aw, ah) != (cells, cells * bh // bw):
        result["verdict"] = "fail"
        result["problems"].append(f"the output is {aw}x{ah}, but {cells} cells across was asked for")
    invented = acols - bcols
    if invented:
        result["verdict"] = "fail"
        result["problems"].append(f"the output uses colours the source never did ({sorted(invented)[:3]}…) "
                                  "— a majority vote cannot invent a colour")
    if tuple(speckle) in acols:
        result["verdict"] = "fail"
        result["problems"].append("the speckle colour survived — it is in no block's majority, "
                                  "so the downscale did not take the majority")
    return result


def judge_palette(before: Path, after: Path, palette: list) -> dict:
    """A palette snap: the input's size (a snap repaints, it does not
    resize), and every opaque colour in the output is one of the
    palette's — the snap repaints, it does not blend."""
    (bw, bh), _bc, _be = _colours(before)
    result = judge_picture(after, expect_size=(bw, bh), declared=PALETTE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    pal = {tuple(int(c) for c in colour) for colour in palette}
    _size, opaque, _every = _colours(after)
    used = pal & opaque
    result["measurements"].update({"palette_colours_used": len(used), "palette_colours": len(pal)})
    outside = opaque - pal
    if outside:
        result["verdict"] = "fail"
        result["problems"].append(f"the output uses colours outside the palette ({sorted(outside)[:3]}…) "
                                  "— the snap did not repaint every pixel")
    if len(used) < 3:
        result["verdict"] = "fail"
        result["problems"].append(f"only {len(used)} palette colours appear — the snap flattened "
                                  "the picture instead of repainting it")
    return result


def judge_unfake(after: Path, *, grid: dict, expect: tuple[int, int]) -> dict:
    """A grid recovery: the run's own grid report names the true grid,
    and the output is at that true size."""
    result = judge_picture(after, declared=UNFAKE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    result["measurements"].update({"grid_cols": grid.get("cols"), "grid_rows": grid.get("rows"),
                                   "grid_decided": grid.get("decided")})
    if (grid.get("cols"), grid.get("rows")) != tuple(expect):
        result["verdict"] = "fail"
        result["problems"].append(f"the recovery found a {grid.get('cols')}x{grid.get('rows')} grid — "
                                  f"the picture was made from a {expect[0]}x{expect[1]} one")
    if (result["measurements"]["width"], result["measurements"]["height"]) != tuple(expect):
        result["verdict"] = "fail"
        result["problems"].append(f"the output is {result['measurements']['width']}x"
                                  f"{result['measurements']['height']}, not the true "
                                  f"{expect[0]}x{expect[1]} size")
    return result


def judge_lone(before: Path, after: Path, *, planted: list, spared: tuple) -> dict:
    """A lone-pixel cleanup, on planted pixels: each planted stray now
    wears its surroundings' colour, and the planted high-contrast detail
    pixel is untouched. And the remainder read (issue #1233): the strays
    the cleanup's own rule still finds in the output, counted beside the
    cleaned count — a run can repaint exactly the planted number and
    still leave a stray it was never told about, and the cleaned count
    alone would call that a pass."""
    from depthdriver.imaging import flatfinish

    result = judge_picture(after, declared=LONE_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    with Image.open(before) as im:
        src = np.asarray(im.convert("RGB"))
    with Image.open(after) as im:
        out_im = im.convert("RGB")
    out = np.asarray(out_im)
    if out.shape != src.shape:
        result["verdict"] = "fail"
        result["problems"].append("the output changed size — a cleanup repaints pixels, it does not resize")
        return result
    for x, y in planted:
        want = tuple(int(v) for v in src[y - 2, x])
        got = tuple(int(v) for v in out[y, x])
        if got != want:
            result["verdict"] = "fail"
            result["problems"].append(f"the lone pixel at {x},{y} is still {got} — its "
                                      f"surroundings are {want}")
    sx, sy = spared
    if tuple(int(v) for v in out[sy, sx]) != tuple(int(v) for v in src[sy, sx]):
        result["verdict"] = "fail"
        result["problems"].append("the high-contrast detail pixel was repainted — "
                                  "the cleanup must spare detail")
    remaining = flatfinish.lone_strays(out_im)
    result["measurements"]["remaining"] = len(remaining)
    if remaining:
        result["verdict"] = "fail"
        spots = ", ".join(f"{x},{y}" for x, y in remaining[:4])
        result["problems"].append(f"{len(remaining)} lone pixel(s) remain in the output "
                                  f"({spots}) — the cleanup's own rule still finds strays "
                                  f"there, whatever its cleaned count says")
    return result


def judge_outline(before: Path, after: Path, *, outline_hex: str, pixels: int) -> dict:
    """A derived outline: the output is the input with exactly the ring
    its own silhouette makes — the clear pixels 4-adjacent to the body —
    repainted in the derived colour, and every other pixel untouched.
    The colour and the ring count the output is held to are the case's
    expectation, derived from the fixture it feeds (see
    expects.action_expect), never the run's own report: a run that
    derives a different colour or ring and reports it honestly fails
    here, where the old judge — which read the expectation off the
    run's result — passed it (issue #1073). The ring geometry is
    recomputed from the input in this judge, as plain adjacency over
    the alpha channel; nothing of the derivation is reused but numpy.
    (No picture floors: the guide the case feeds is a gray figure, so
    the output is legitimately near-grayscale.)"""
    try:
        with Image.open(before) as im:
            barr = np.asarray(im.convert("RGBA"))
        with Image.open(after) as im:
            aarr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the output is not a readable picture ({exc})"], OUTLINE_NOT_PROVEN)
    measurements = {"width": int(aarr.shape[1]), "height": int(aarr.shape[0])}
    if aarr.shape != barr.shape:
        return _out("fail", measurements,
                    ["the output changed size — an outline repaints pixels, it does not resize"],
                    OUTLINE_NOT_PROVEN)
    hexs = str(outline_hex).lstrip("#")
    colour = tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))
    opaque = barr[..., 3] >= 128
    near = np.zeros(opaque.shape, dtype=bool)
    near[1:, :] |= opaque[:-1, :]
    near[:-1, :] |= opaque[1:, :]
    near[:, 1:] |= opaque[:, :-1]
    near[:, :-1] |= opaque[:, 1:]
    ring = near & ~opaque
    measurements.update({"outline_pixels": int(ring.sum()), "outline_colour": outline_hex})
    problems = []
    if not ring.any():
        problems.append("the input has no clear ring around its body for an outline to occupy — "
                        "the case's fixture is not the picture this judge was written for")
        return _out("fail", measurements, problems, OUTLINE_NOT_PROVEN)
    if int(ring.sum()) != int(pixels):
        problems.append(f"the case expects a ring of {pixels} pixels but this input's silhouette "
                        f"makes {int(ring.sum())} — the case's expectation and its fixture disagree")
    expected = barr.copy()
    expected[ring] = (*colour, 255)
    wrong = np.any(aarr != expected, axis=-1)
    if wrong.any():
        on_ring = int((wrong & ring).sum())
        on_body = int((wrong & opaque).sum())
        elsewhere = int(wrong.sum()) - on_ring - on_body
        parts = []
        if on_ring:
            parts.append(f"{on_ring} ring pixels are not the derived colour {outline_hex}")
        if on_body:
            parts.append(f"{on_body} body pixels changed — the outline must ring the body, "
                         "not repaint it")
        if elsewhere:
            parts.append(f"{elsewhere} clear pixels outside the ring changed")
        problems.append("the output is not the expected outline: " + "; ".join(parts))
    return _out("fail" if problems else "pass", measurements, problems, OUTLINE_NOT_PROVEN)


def judge_shades(before: Path, after: Path, *, steps: dict,
                 reported: dict | None = None) -> dict:
    """A shade-steps repaint: the output is the input repainted by the
    case's expected step table — every colour the picture uses moved to
    the lighter step the case declares for it (see expects.action_expect,
    derived from the fixture), pixel for pixel, alpha untouched. The
    run's own reported table never sets the expectation: a repaint that
    merges two colours into one step differs from the expected repaint
    exactly where the merger happened, however honestly the run reports
    it. The old judge read its expectations off the run's result and so
    could not see a merger at all — the six-band ramp that came back as
    four visible bands machine-passed (VL-miss ledger entry 31, issue
    #1073). When the runner hands over the run's reported table, it is
    held to the case's as well: a table naming different steps than the
    case declares is a finding even beside a right picture."""
    result = judge_picture(after, declared=SHADES_NOT_PROVEN)
    if result["verdict"] == "fail":
        return result
    try:
        with Image.open(before) as im:
            barr = np.asarray(im.convert("RGBA"))
        with Image.open(after) as im:
            aarr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError) as exc:
        result["verdict"] = "fail"
        result["problems"].append(f"the pictures are not both readable ({exc})")
        return result
    if aarr.shape != barr.shape:
        result["verdict"] = "fail"
        result["problems"].append("the repaint changed size — a step repaint repaints "
                                  "pixels, it does not resize")
        return result

    def unhex(word: str) -> tuple:
        word = str(word).lstrip("#")
        return tuple(int(word[i:i + 2], 16) for i in (0, 2, 4))

    def hexof(rgb) -> str:
        return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"

    table = {unhex(src): unhex(dst) for src, dst in steps.items()}
    opaque = barr[..., 3] >= 128
    colours, inverse = np.unique(barr[opaque][:, :3], axis=0, return_inverse=True)
    result["measurements"].update({"colours": len(colours)})
    missing = [tuple(int(v) for v in c) for c in colours
               if tuple(int(v) for v in c) not in table]
    if missing:
        result["verdict"] = "fail"
        result["problems"].append(f"the case's step table names no step for "
                                  f"{[hexof(c) for c in missing[:3]]} — the case's "
                                  "expectation and its fixture disagree")
        return result
    expected = barr.copy()
    repainted = np.array([table[tuple(int(v) for v in c)] for c in colours],
                         dtype=np.uint8)
    expected[opaque] = np.concatenate(
        [repainted[inverse], barr[opaque][:, 3:4]], axis=1)
    wrong = np.any(aarr != expected, axis=-1)
    if wrong.any():
        # Name the mergers and the strays separately: a colour the
        # repaint should have produced two of is a merger; anything
        # else is a pixel off the expected repaint.
        _as, acols, _ae = _colours(after)
        merged = sorted({hexof(c) for c in colours
                         if table[tuple(int(v) for v in c)] != tuple(int(v) for v in c)
                         and tuple(int(v) for v in c) not in acols})
        result["verdict"] = "fail"
        if merged:
            result["problems"].append(
                f"the repaint merged {merged} into their neighbours' steps — "
                f"{int(wrong.sum())} pixels differ from the expected repaint, and a "
                "colour the picture uses is gone")
        else:
            result["problems"].append(
                f"the output differs from the expected repaint in {int(wrong.sum())} "
                "pixels — each colour must move to its own declared step, no other")
    if reported is not None:
        theirs = {str(k): (v or {}).get("lighter") for k, v in reported.items()}
        if theirs != {str(k): v for k, v in steps.items()}:
            result["verdict"] = "fail"
            result["problems"].append("the run's reported step table is not the case's "
                                      "expected one — the steps a run reports are the "
                                      "steps the case declared, read off the fixture")
    return result


def _flat_interior(source: np.ndarray, depth: int) -> np.ndarray:
    """Pixels deep inside a region the source holds flat: their whole
    neighbourhood out to `depth` carries their exact colour. Eroding the
    constant-colour regions leaves the ground a derived map must hold
    flat; the ring near a colour boundary, where a bevel legitimately
    lives, is excluded. A region flush with the frame's edge erodes only
    from its in-frame boundaries."""
    h, w = source.shape[:2]
    same = np.ones((h, w), dtype=bool)
    padded = np.pad(source, ((1, 1), (1, 1), (0, 0)), mode="edge")
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dy == 0 and dx == 0:
                continue
            same &= np.all(padded[1 + dy:1 + dy + h, 1 + dx:1 + dx + w] == source, axis=-1)
    keep = same
    for _ in range(depth - 1):
        grown = np.pad(keep, 1, mode="edge")
        nxt = same.copy()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                nxt &= grown[1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
        keep = nxt
    return keep


def _flat_census(source: np.ndarray, derived: np.ndarray, flat: tuple | None = None) -> dict:
    """How far a derived map strays inside the regions the source holds flat.

    Every colour the source holds flat contributes its deep interior
    (eroded by the derivation's pillow bevel, imaging.normal.PILLOW_BEVEL,
    so a bevel at a region's edge is never counted). Each interior
    pixel's deviation is its largest channel distance from the value the
    map should hold there: `flat` when the caller names it (the normal
    map's flat normal), otherwise the map's own commonest value inside
    that colour's interior (a grey map's plateau, a roughness value).
    Returns the interior's size, the share of its pixels deviating by
    more than a level, and the worst deviation in levels."""
    from depthdriver.imaging import normal as normal_mod

    interior = _flat_interior(source, int(normal_mod.PILLOW_BEVEL))
    total = int(interior.sum())
    if total == 0:
        return {"interior_px": 0, "deviating_share": 0.0, "worst": 0}
    src_px = source[interior].reshape(-1, source.shape[-1])
    map_px = derived[interior][..., :3].astype(np.int32)
    colours, inverse = np.unique(src_px, axis=0, return_inverse=True)
    inverse = inverse.reshape(-1)
    deviating = 0
    worst = 0
    for group in range(len(colours)):
        values = map_px[inverse == group]
        if flat is not None:
            expected = np.array(flat, dtype=np.int32)
        else:
            kinds, counts = np.unique(values, axis=0, return_counts=True)
            expected = kinds[int(np.argmax(counts))].astype(np.int32)
        dev = np.abs(values - expected).max(axis=-1)
        deviating += int((dev > 1).sum())
        worst = max(worst, int(dev.max()))
    return {"interior_px": total, "deviating_share": deviating / total, "worst": worst}


def judge_normal(before: Path, after: Path) -> dict:
    """A normal map: same size, the alpha survives untouched, the flat
    areas carry the flat normal (128, 128, 255) — censused inside each
    flat region, not just counted across the whole map — and some pixels
    slope: a wholly flat map of a figure is a map that read nothing.
    (No picture floors: a correct normal map is mostly one flat colour
    by design.)"""
    try:
        with Image.open(before) as im:
            barr = np.asarray(im.convert("RGBA"))
        with Image.open(after) as im:
            aarr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the output is not a readable picture ({exc})"], NORMAL_NOT_PROVEN)
    measurements = {"width": int(aarr.shape[1]), "height": int(aarr.shape[0])}
    if aarr.shape != barr.shape:
        return _out("fail", measurements,
                    ["the map changed size — a normal map matches its picture"], NORMAL_NOT_PROVEN)
    problems = []
    if not np.array_equal(aarr[..., 3], barr[..., 3]):
        problems.append("the map's alpha differs from the picture's — the layout must survive")
    flat = np.all(aarr[..., :3] == (128, 128, 255), axis=-1)
    share = float(flat.mean())
    measurements.update({"flat_share": round(share, 4)})
    if share < 0.5:
        problems.append(f"only {share:.0%} of the map is the flat normal — the "
                        "picture's flat ground should read flat")
    if share >= 1.0:
        problems.append("the whole map is flat — the figure's edges should slope")
    census = _flat_census(barr, aarr, flat=(128, 128, 255))
    measurements.update({"flat_interior_px": census["interior_px"],
                         "flat_interior_deviating_share": round(census["deviating_share"], 4),
                         "flat_interior_worst": census["worst"]})
    if (census["interior_px"] >= FLAT_CENSUS_MIN_INTERIOR
            and census["deviating_share"] > FLAT_DEVIATING_MAX):
        problems.append(f"the picture's flat areas do not stay flat in the map: "
                        f"{census['deviating_share']:.0%} of their interior deviates from the "
                        f"flat normal (worst {census['worst']} levels) — a flat region must "
                        "derive flat, not mottle under a bevel that never tops out")
    return _out("fail" if problems else "pass", measurements, problems, NORMAL_NOT_PROVEN)


# The lit preview's per-panel legibility floor (issue #1235): a panel's
# figure must read at least this many brightness points above its own
# ground, or the panel shows a person nothing to judge from that light.
# Measured on the failure that filed the issue: the two dark panels'
# figures read BELOW their ground (−6.6 and −7.5 points on the smoke
# guide) while the lit panel read +13.7; with the preview lights'
# intensities priced for their distance, the dark panels read +7.6 and
# +11.0.
PREVIEW_LEGIBILITY_FLOOR = 5.0


def judge_material(before: Path, kept: list, roles: list) -> dict:
    """A material-map set: every companion present with its role recorded,
    each map the picture's own size with the picture's alpha, each map
    holding the picture's flat areas flat (censused inside each flat
    region), and the lit preview a row of lit panels the picture's size,
    each panel legible — its figure reading above its own ground.
    (No picture floors: the maps are grey or black by design, so only
    the preview is asked to be visibly lit.)"""
    from depthdriver.imaging import material as material_mod

    try:
        with Image.open(before) as im:
            barr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the input is not a readable picture ({exc})"], MATERIAL_NOT_PROVEN)
    want = ["height", "roughness", "emissive", "lit"]
    problems = []
    # Completeness is a question about the set, not the order the run
    # saved its maps in, so both sides are sorted before they are
    # compared. Comparing the sorted roles against the unsorted `want`
    # failed every complete set while printing the two lists as
    # identical (issue #461).
    if sorted(r for r in roles if r) != sorted(want):
        problems.append(f"the set's roles read {roles} — the full set is {want}")
    measurements = {"width": int(barr.shape[1]), "height": int(barr.shape[0])}
    by_role = dict(zip(roles, kept))
    for role in want:
        path = by_role.get(role)
        if path is None or not Path(path).is_file():
            problems.append(f"the {role} map was not saved")
            continue
        try:
            with Image.open(path) as im:
                arr = np.asarray(im.convert("RGBA"))
        except (OSError, ValueError) as exc:
            problems.append(f"the {role} map is not a readable picture ({exc})")
            continue
        if role == "lit":
            want_w = barr.shape[1] * 3 + material_mod.PREVIEW_GAP * 2
            if arr.shape[1] != want_w or arr.shape[0] != barr.shape[0]:
                problems.append(f"the lit preview is {arr.shape[1]}x{arr.shape[0]} — "
                                f"three panels of the picture's size is {want_w}x{barr.shape[0]}")
            bright = arr[..., :3].astype(np.float64).mean(axis=-1)
            measurements["preview_brightness_std"] = round(float(bright.std()), 3)
            if float(bright.std()) < BLANK_STD:
                problems.append("the lit preview is blank (its brightness barely varies) — the lights lit nothing")
            elif arr.shape[1] == want_w and arr.shape[0] == barr.shape[0]:
                # Per-panel legibility (issue #1235): the preview is the
                # surface the set is approved from, so each panel's figure
                # must read against its own ground — a whole-strip read
                # passes on the one lit panel while the others sit dark.
                figure = barr[..., 3] >= 128
                if figure.any():
                    pw = barr.shape[1]
                    for i, light in enumerate(material_mod.PREVIEW_LIGHTS):
                        x0 = i * (pw + material_mod.PREVIEW_GAP)
                        panel = bright[:, x0:x0 + pw]
                        fig_mean = float(panel[figure].mean())
                        gnd = panel[~figure]
                        gnd_mean = float(gnd.mean()) if gnd.size else \
                            float(np.mean(material_mod.PREVIEW_BACKDROP))
                        measurements[f"preview_panel_{i + 1}_figure"] = round(fig_mean, 2)
                        measurements[f"preview_panel_{i + 1}_ground"] = round(gnd_mean, 2)
                        if fig_mean - gnd_mean < PREVIEW_LEGIBILITY_FLOOR:
                            problems.append(
                                f"the lit preview's {light[0]} panel is illegible: its figure "
                                f"reads {fig_mean:.0f} against its ground's {gnd_mean:.0f} — the "
                                f"figure must read at least {PREVIEW_LEGIBILITY_FLOOR:.0f} points "
                                "above its ground for a person to judge that light's relief")
        else:
            if arr.shape != barr.shape:
                problems.append(f"the {role} map changed size — a material map matches its picture")
            elif not np.array_equal(arr[..., 3], barr[..., 3]):
                problems.append(f"the {role} map's alpha differs from the picture's — the layout must survive")
            else:
                census = _flat_census(barr, arr)
                measurements[f"{role}_flat_interior_px"] = census["interior_px"]
                measurements[f"{role}_flat_deviating_share"] = round(census["deviating_share"], 4)
                measurements[f"{role}_flat_interior_worst"] = census["worst"]
                if (census["interior_px"] >= FLAT_CENSUS_MIN_INTERIOR
                        and census["deviating_share"] > FLAT_DEVIATING_MAX):
                    problems.append(f"the {role} map mottles the picture's flat areas: "
                                    f"{census['deviating_share']:.0%} of their interior deviates "
                                    f"from its flat value (worst {census['worst']} levels) — a flat "
                                    "region must derive flat")
    return _out("fail" if problems else "pass", measurements, problems, MATERIAL_NOT_PROVEN)


def judge_frame(after: Path, *, canvas: tuple[int, int]) -> dict:
    """A framing: the picture sits on the game canvas at canvas size,
    centred — its opaque mass's centre within a fifth of the middle —
    and neither lost nor filling the frame edge to edge. (No picture
    floors: the guide the case feeds is a gray figure, so the framed
    output is legitimately near-grayscale.)"""
    try:
        with Image.open(after) as im:
            arr = np.asarray(im.convert("RGBA"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the output is not a readable picture ({exc})"], FRAME_NOT_PROVEN)
    measurements = {"width": int(arr.shape[1]), "height": int(arr.shape[0])}
    problems = []
    if (arr.shape[1], arr.shape[0]) != tuple(canvas):
        problems.append(f"the framed picture is {arr.shape[1]}x{arr.shape[0]}, "
                        f"not the {canvas[0]}x{canvas[1]} game canvas")
    mask = arr[..., 3] >= 128
    share = float(mask.mean())
    ys, xs = np.nonzero(mask)
    cx, cy = (float(xs.mean()), float(ys.mean())) if len(xs) else (-1.0, -1.0)
    measurements.update({"subject_share": round(share, 4), "centre": [round(cx, 1), round(cy, 1)]})
    if not 0.03 <= share <= 0.95:
        problems.append(f"the subject covers {share:.0%} of the canvas — the "
                        "framing lost it or filled the frame with it")
    w, h = canvas
    if abs(cx - w / 2) > w * 0.2 or abs(cy - h / 2) > h * 0.2:
        problems.append(f"the subject's centre sits at {cx:.0f},{cy:.0f} on a "
                        f"{w}x{h} canvas — not centred")
    return _out("fail" if problems else "pass", measurements, problems, FRAME_NOT_PROVEN)


def judge_export(path: Path) -> dict:
    """An export: the document the send wrote exists, parses, and is the
    game's export shape — it names the subject it exports and carries
    its areas list, and the list is not empty: an export of no areas
    wrote none of the subject's work, whatever its shape (issue
    #1072: the old judge let an empty areas list pass against a case
    whose claim is that the send writes everything approved)."""
    import json

    if not Path(path).is_file():
        return _out("fail", {}, [f"no export was written at {Path(path).name}"], EXPORT_NOT_PROVEN)
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the export does not parse ({exc})"], EXPORT_NOT_PROVEN)
    problems = []
    if not isinstance(doc, dict) or not doc.get("id"):
        problems.append("the export names no subject")
    if not isinstance((doc or {}).get("areas"), list):
        problems.append("the export carries no areas list")
    elif not doc["areas"]:
        problems.append("the export's areas list is empty — the send wrote "
                        "none of the subject's work")
    measurements = {"areas": len(doc["areas"])} if not problems else {}
    return _out("fail" if problems else "pass", measurements, problems, EXPORT_NOT_PROVEN)


def judge_correct(path: Path, *, gain: str, negative_gain: str) -> dict:
    """A correction: the patched workflow exists, parses, and its
    DD:prompt / DD:negative text gained the missed check's fix."""
    import json

    declared = CORRECT_NOT_PROVEN
    if not Path(path).is_file():
        return _out("fail", {}, [f"no patched workflow was saved at {Path(path).name}"], declared)
    try:
        ui = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the patched workflow does not parse ({exc})"], declared)
    texts = {}
    for node in ui.get("nodes") or []:
        title = str(node.get("title") or "")
        if title in ("DD:prompt", "DD:negative"):
            texts[title] = " ".join(str(v) for v in node.get("widgets_values") or []
                                    if isinstance(v, str))
    problems = []
    if gain.lower() not in texts.get("DD:prompt", "").lower():
        problems.append(f"the patched prompt does not carry the fix ({gain!r} is missing)")
    if negative_gain.lower() not in texts.get("DD:negative", "").lower():
        problems.append(f"the patched negative does not carry the fix ({negative_gain!r} is missing)")
    return _out("fail" if problems else "pass",
                {"prompt_chars": len(texts.get("DD:prompt", ""))}, problems, declared)


# The sound checks' lines (issue #923), each drawn in the empty band
# between the hollow shapes and the real sounds on the record.
# A file shorter than this is a stub, not a sound: the shortest ask
# the cases make is 2 seconds, and the duration line in judge_audio
# (under half the ask) governs those; this floor names only files
# that are barely there at all.
AUDIO_MIN_SECONDS = 0.25
# The peak line is the drawn sound's own floor: media draws the
# waveform on a 60 dB window under full scale (its
# _WAVEFORM_FLOOR_DB), so a file whose loudest sample sits under it
# already draws as silence there — the judge fails what the picture
# shows as nothing.
AUDIO_PEAK_FLOOR_DB = -60.0
# The sounding-share line: a loudness window sounds when its loudest
# sample clears the peak floor. Real sounds sound through nearly all
# of their length — the quietest real artifact the smoke holds, the
# #636 ace-step pad, sounds through 83% of its windows (its five
# silent tail seconds are the rest). A file under this share is
# silence with something at its edges.
AUDIO_MIN_SOUNDING_SHARE = 0.05
# The unvarying-tone lines, and why they stand as a conjunction. A
# single spectral line alone is not a fault — a swelling one-tone
# drone puts 99.9% of its energy in one line and is a real sound —
# and constant loudness alone is not one either: a frequency sweep
# holds its level within hundredths of a decibel. A planted test
# tone has both at once: the suite's 220 Hz tone reads a line share
# of 0.998 and a windowed loudness spread of 0.003 dB. The #636 pad
# splits its energy across two tones (0.73 in the stronger line) and
# its loudness spread reads 23.7 dB. The lines sit between those
# readings, wide of both.
AUDIO_TONE_LINE_SHARE = 0.98
AUDIO_TONE_LEVEL_SPREAD_DB = 1.0
# The loudness windows: 50 ms — short enough that a cue's events (a
# creak, a thud) fall in separate windows, long enough that a low
# tone's cycle averages out inside one.
AUDIO_WINDOW_SECONDS = 0.05


def _spectral_line_share(samples: np.ndarray) -> float:
    """The share of a sound's spectral energy in its single strongest
    line — the peak FFT bin with its two neighbours, the width a Hann
    window spreads one true tone over. The framing is the drawn
    sound's (media's spectrogram: 1024-sample Hann windows). A pure
    tone reads ~0.998; two tones read their split (the #636 pad:
    0.73 in the stronger line)."""
    win = 1024
    hop = 256
    s = samples
    if len(s) < win:
        s = np.pad(s, (0, win - len(s)))
    window = np.hanning(win).astype(np.float32)
    frames = 1 + (len(s) - win) // hop
    idx = np.arange(win)[None, :] + hop * np.arange(frames)[:, None]
    mag = np.abs(np.fft.rfft(s[idx] * window, axis=1))
    power = (mag.astype(np.float64) ** 2).mean(axis=0)
    total = float(power.sum())
    if total <= 0:
        return 0.0
    peak_bin = int(power.argmax())
    lo, hi = max(0, peak_bin - 1), min(len(power), peak_bin + 2)
    return float(power[lo:hi].sum() / total)


def audio_stats(samples: np.ndarray, rate: int) -> dict:
    """Measure a decoded sound: its length, peak, how much of it
    sounds, how widely its loudness varies, and how much of its
    spectral energy sits in a single line — the facts judge_audio's
    lines are drawn on. `samples` are mono, in -1..1, as
    media.decode_audio returns them. peak_db is None for a file with
    no samples above zero: there is no peak to measure."""
    seconds = len(samples) / float(rate)
    peak = float(np.abs(samples).max()) if len(samples) else 0.0
    win = max(1, int(rate * AUDIO_WINDOW_SECONDS))
    windows = [samples[i:i + win] for i in range(0, len(samples), win)]
    floor = 10.0 ** (AUDIO_PEAK_FLOOR_DB / 20.0)
    rms_db = []
    for w in windows:
        if len(w) and float(np.abs(w).max()) > floor:
            rms = float(np.sqrt(np.mean(w.astype(np.float64) ** 2)))
            rms_db.append(float(20.0 * np.log10(max(rms, 1e-12))))
    spread = (float(np.percentile(rms_db, 95) - np.percentile(rms_db, 5))
              if len(rms_db) >= 2 else 0.0)
    return {"seconds": round(seconds, 3), "rate": rate,
            "peak": round(peak, 4),
            "peak_db": round(float(20.0 * np.log10(peak)), 2) if peak > 0 else None,
            "sounding_share": round(len(rms_db) / len(windows), 4) if windows else 0.0,
            "level_spread_db": round(spread, 2),
            "line_share": round(_spectral_line_share(samples), 4)}


def judge_audio(path: Path, *, expect_seconds: float | None = None) -> dict:
    """Sound: the file exists, decodes, and carries content — a real
    length of sound that sounds through most of its length and is not
    silence, a stub, or one unvarying tone. Whether it is the sound
    that was asked no machine check can prove, so a content-bearing
    sound is unjudged, never dressed up as a pass; the hollow shapes
    fail by name. Until issue #923 the judge read existence and bytes
    only, so a saved silence stood exactly where a real sound stands.
    `expect_seconds` is the length the case asked for, when the
    runner knows it: a return at under half the ask is a stub
    against that ask, whatever its absolute length."""
    import wave

    from depthdriver.smoke import media

    declared = AUDIO_NOT_PROVEN
    if not Path(path).is_file():
        return _out("fail", {}, [f"no sound was saved at {Path(path).name}"], declared)
    size = Path(path).stat().st_size
    try:
        samples, rate = media.decode_audio(Path(path))
    except (RuntimeError, OSError, ValueError, EOFError, wave.Error) as exc:
        return _out("fail", {"bytes": size},
                    [f"the saved sound does not decode as audio ({exc})"], declared)
    if not len(samples):
        return _out("fail", {"bytes": size},
                    ["the saved sound holds no samples — it is a header, not a sound"],
                    declared)
    stats = audio_stats(samples, rate)
    problems: list[str] = []
    if stats["seconds"] < AUDIO_MIN_SECONDS:
        problems.append(f"the sound is {stats['seconds']:.2f} seconds long — a stub, "
                        f"not a sound (under the {AUDIO_MIN_SECONDS} second floor)")
    expect = float(expect_seconds) if expect_seconds else None
    if expect is not None and stats["seconds"] < expect / 2.0:
        problems.append(f"the sound is {stats['seconds']:.2f} seconds long, but "
                        f"{expect:g} seconds were asked for — it came back at "
                        "under half the asked length")
    if stats["peak_db"] is None or stats["peak_db"] <= AUDIO_PEAK_FLOOR_DB:
        problems.append("the sound is silent (its loudest sample sits under the "
                        "−60 dB floor the drawn sound is measured on)")
    elif stats["sounding_share"] < AUDIO_MIN_SOUNDING_SHARE:
        problems.append(f"only {stats['sounding_share']:.0%} of the sound's length "
                        "sounds at all — the file is silence with something at "
                        "its edges")
    if (stats["line_share"] > AUDIO_TONE_LINE_SHARE
            and stats["level_spread_db"] < AUDIO_TONE_LEVEL_SPREAD_DB):
        problems.append("the sound is one unvarying tone (a single spectral line "
                        "at a constant level) — a test tone, not a made sound")
    return _out("fail" if problems else "unjudged",
                {"bytes": size, **stats}, problems, declared)


def judge_preview(before: Path | None, after: Path | None, out: Path) -> dict:
    """The preview sheet: the before/after pair composed by the compare
    montage. The sheet must be exactly the montage of the pair the run
    named — two cells of the pair's largest width and height, the caption
    band over them, the montage's gap around and between — and both panel
    centres must hold picture, not the montage's flat background: an empty
    before panel shows the transparency checkerboard, never the flat
    background, so a sheet that dropped a side cannot pass as a dark panel."""
    base = judge_picture(out, declared=PREVIEW_NOT_PROVEN)
    if base["verdict"] == "fail":
        return base
    if after is None or not Path(after).is_file():
        return _out("fail", base["measurements"], ["the run named no after picture"], PREVIEW_NOT_PROVEN)
    try:
        after_stats = picture_stats(Path(after))
        bw, bh = after_stats["width"], after_stats["height"]
        if before is not None and Path(before).is_file():
            before_stats = picture_stats(Path(before))
            bw, bh = before_stats["width"], before_stats["height"]
    except (OSError, ValueError) as exc:
        return _out("fail", base["measurements"],
                    [f"a picture the run named does not decode ({exc})"], PREVIEW_NOT_PROVEN)
    cell_w, cell_h = max(after_stats["width"], bw), max(after_stats["height"], bh)
    want = (2 * cell_w + 3 * 8, cell_h + 14 + 2 * 8)
    measurements = {**base["measurements"], "cell": f"{cell_w}x{cell_h}"}
    got = (base["measurements"]["width"], base["measurements"]["height"])
    if got != want:
        return _out("fail", measurements,
                    [f"the sheet is {got[0]}x{got[1]}, not the {want[0]}x{want[1]} montage of its pair"],
                    PREVIEW_NOT_PROVEN)
    with Image.open(out) as im:
        rgb = im.convert("RGB")
        panels = []
        for i in range(2):
            cx = 8 + i * (cell_w + 8) + cell_w // 2
            cy = 8 + 14 + cell_h // 2
            panels.append([rgb.getpixel((x, y)) for x, y in
                           ((cx, cy), (cx - 2, cy), (cx + 2, cy), (cx, cy - 2), (cx, cy + 2))])
    if any(all(px == (32, 32, 32) for px in samples) for samples in panels):
        return _out("fail", measurements,
                    ["a panel centre is the montage background, not picture — a side of the pair is missing"],
                    PREVIEW_NOT_PROVEN)
    return _out("pass", measurements, [], PREVIEW_NOT_PROVEN)


GRID_NOT_PROVEN = ["Whether the resulting layout is good art — the check proves the "
                   "transformation itself, cell for cell, not that the rules make "
                   "layouts a person would want."]


TILESET_NOT_PROVEN = ("Whether Godot loads the TileSet or a game lays it out — "
                      "the check proves the file the case wrote is the wang "
                      "TileSet in form: a TileSet resource at the case's tile "
                      "size, naming both terrains, with a tile entry for every "
                      "mask of the set.")


def _tileset_problems(tileset: dict, measurements: dict) -> list[str]:
    """The TileSet leg of the marching-squares verdict: the case's
    scenario claims the wang TileSet file is written, so the text the
    runner wrote is read here — a TileSet resource, at the case's tile
    size, naming both terrains, carrying one tile entry per mask of the
    wang-corner-16 set. Until issue #1077 the runner wrote the file and
    counted its entries into the measurements, but no verdict read it:
    a broken export passed on the grid's word alone."""
    text = tileset["text"]
    problems = []
    entries = text.count("/0 = 0")
    measurements["tileset_tiles"] = entries
    if not text.startswith('[gd_resource type="TileSet" format=3]'):
        problems.append("the TileSet file the case wrote is not a TileSet resource "
                        "— its first line does not name one")
    if entries != tileset["tiles"]:
        problems.append(f"the TileSet file carries {entries} tile entries, not the "
                        f"{tileset['tiles']} of the wang set it exports")
    size = tileset["size"]
    if f"tile_size = Vector2i({size}, {size})" not in text:
        problems.append(f"the TileSet file does not carry the case's tile size "
                        f"({size}px) — it would load at Godot's default instead")
    for i, name in enumerate(tileset["terrains"]):
        if f'terrain_{i}/name = "{name}"' not in text:
            problems.append(f"the TileSet file does not name the {name!r} terrain "
                            "— the wang set's two materials are part of the export")
    return problems


def judge_grid(got, expect, *, planted=None, tileset=None) -> dict:
    """Exact grid equality, for the op cases: the layout bricks and the
    marching-squares dressing are deterministic from their recorded seed,
    so the honest bar is cell for cell against the grid the case's
    definition records — no tolerance, no sampling. A mismatch names the
    differing cells in plain words, first few by coordinate, so a failure
    reads as a finding about the rules, not a score.

    With `tileset` — the marching-squares case — the wang TileSet text
    the runner wrote from the dressed grid is judged too (see
    _tileset_problems): the scenario claims the file, so the judge
    reads it."""
    measurements: dict = {}
    if planted is not None:
        measurements["cells"] = sum(len(row) for row in planted)
        measurements["changed"] = sum(1 for y, row in enumerate(planted)
                                      for x, cell in enumerate(row)
                                      if got is not None and y < len(got)
                                      and x < len(got[y]) and got[y][x] != cell)
    if got is None:
        return _out("fail", measurements, ["the op returned no grid"], GRID_NOT_PROVEN)
    got = [list(row) for row in got]
    expect = [list(row) for row in expect]
    if len(got) != len(expect) or any(len(g) != len(e) for g, e in zip(got, expect)):
        return _out("fail", measurements,
                    [f"the grid came back {len(got[0]) if got else 0}x{len(got)}, "
                     f"not the {len(expect[0])}x{len(expect)} the case planted"],
                    GRID_NOT_PROVEN)
    differing = [(x, y, got[y][x], expect[y][x])
                 for y in range(len(expect)) for x in range(len(expect[0]))
                 if got[y][x] != expect[y][x]]
    measurements["differing"] = len(differing)
    problems = []
    if differing:
        named = ", ".join(f"({x}, {y}) is {g}, expected {e}" for x, y, g, e in differing[:6])
        more = f", and {len(differing) - 6} more" if len(differing) > 6 else ""
        problems.append(f"{len(differing)} cell{'s' if len(differing) != 1 else ''} differ "
                        f"from the expected grid: {named}{more}")
    declared = GRID_NOT_PROVEN
    if tileset is not None:
        declared = GRID_NOT_PROVEN + [TILESET_NOT_PROVEN]
        problems += _tileset_problems(tileset, measurements)
    if problems:
        return _out("fail", measurements, problems, declared)
    return _out("pass", measurements, [], declared)


OP_NOT_PROVEN = ["Whether the op's output is good art, or the picture a game "
                 "would want — the check proves the op did exactly what the "
                 "case planted, pixel for pixel and fact for fact, not that "
                 "its output is worth keeping."]


def judge_op(result, expect, *, scale: int = 1) -> dict:
    """Exact outcome equality, for the picture op cases (issue #1078): the
    ops are deterministic on the planted picture, so the honest bar is
    the outcome itself — the returned pictures pixel for pixel against
    the expected token rows (`rows` for the first picture, `rows_list`
    for every picture in order), and the returned data fact for fact on
    the keys the case declares (`facts`). A mismatch names the differing
    pixels or facts in plain words, first few by coordinate or key, so
    a failure reads as a finding about the op, not a score."""
    from depthdriver.smoke import fixtures

    measurements: dict = {}
    problems: list[str] = []
    if result is None:
        return _out("fail", measurements, ["the op returned no result"],
                    OP_NOT_PROVEN)
    if not result.ok:
        problems.append("the op did not come back ok")
    items = list(result.items or [])

    def picture_problems(got_im, rows, what):
        want = fixtures.picture_from_rows(rows, scale)
        if got_im is None or not hasattr(got_im, "size"):
            return [f"the op returned no {what}"]
        got = got_im.convert("RGBA")
        if got.size != want.size:
            return [f"the {what} came back {got.width}x{got.height}, "
                    f"not the {want.width}x{want.height} the case planted"]
        got_arr = np.asarray(got).astype(int)
        want_arr = np.asarray(want).astype(int)
        differing = np.argwhere((got_arr != want_arr).any(axis=2))
        measurements["pixels"] = int(got_arr.shape[0] * got_arr.shape[1])
        measurements["differing"] = int(len(differing))
        if not len(differing):
            return []
        named = ", ".join(
            f"({int(x)}, {int(y)}) is {tuple(int(v) for v in got_arr[y, x])}, "
            f"expected {tuple(int(v) for v in want_arr[y, x])}"
            for y, x in differing[:6])
        more = f", and {len(differing) - 6} more" if len(differing) > 6 else ""
        return [f"{len(differing)} pixel{'s' if len(differing) != 1 else ''} "
                f"differ from the expected {what}: {named}{more}"]

    if expect.get("rows") is not None:
        problems += picture_problems(items[0] if items else None,
                                     expect["rows"], "picture")
    if expect.get("rows_list") is not None:
        rows_list = expect["rows_list"]
        if len(items) != len(rows_list):
            problems.append(f"the op returned {len(items)} picture(s), "
                            f"not the {len(rows_list)} the case planted")
        for i, rows in enumerate(rows_list):
            if i < len(items):
                problems += picture_problems(
                    items[i], rows,
                    f"picture {i + 1}" if len(rows_list) > 1 else "picture")
    facts = expect.get("facts") or {}
    if facts:
        data = result.data or {}
        differing_facts = []
        for key, want in facts.items():
            got_v = data.get(key)
            if got_v != want:
                differing_facts.append(f"{key!r} is {got_v!r}, expected {want!r}")
        measurements["facts"] = len(facts)
        measurements["facts_differing"] = len(differing_facts)
        if differing_facts:
            problems.append("the returned facts differ: "
                            + "; ".join(differing_facts[:6])
                            + (f", and {len(differing_facts) - 6} more"
                               if len(differing_facts) > 6 else ""))
    if problems:
        return _out("fail", measurements, problems, OP_NOT_PROVEN)
    return _out("pass", measurements, [], OP_NOT_PROVEN)


DATASET_NOT_PROVEN = [
    "Whether the pictures would train a LoRA well — the check proves the export's "
    "accounting: the approved picture went in, what was left out is named with a "
    "reason, and the manifest is the dataset schema.",
]


def judge_dataset(manifest, expect, folder=None) -> dict:
    """The export-dataset command case: the scratch game's approved picture
    came out as a dataset, and the manifest accounts for every picture.
    The expected accounting is the case's own — how many went in, how many
    were left out, and the reason the planted rejection carries — so a
    change to what the case plants changes what a pass means. A manifest
    that is not an object fails closed."""
    if not isinstance(manifest, dict):
        return _out("fail", {}, ["the dataset wrote no manifest"], DATASET_NOT_PROVEN)
    expect = expect if isinstance(expect, dict) else {}
    raw_entries = manifest.get("entries")
    raw_excluded = manifest.get("excluded")
    entries = raw_entries if isinstance(raw_entries, list) else []
    excluded = raw_excluded if isinstance(raw_excluded, list) else []
    problems: list[str] = []
    if manifest.get("schema") != expect.get("schema"):
        problems.append(f"the manifest schema is {manifest.get('schema')!r}, "
                        f"not {expect.get('schema')!r}")
    if not isinstance(raw_entries, list):
        problems.append("the manifest lists no entries")
    elif len(entries) != expect.get("entries"):
        problems.append(f"{len(entries)} picture(s) went in, "
                        f"not the {expect.get('entries')} the case planted")
    if not isinstance(raw_excluded, list):
        problems.append("the manifest lists no exclusions")
    elif len(excluded) != expect.get("excluded"):
        problems.append(f"{len(excluded)} picture(s) were left out, "
                        f"not the {expect.get('excluded')} the case planted")
    approved = expect.get("approved")
    if approved and not any(isinstance(e, dict) and e.get("path") == approved for e in entries):
        problems.append(f"the approved picture {approved} is not in the dataset")
    rejected = expect.get("rejected")
    reason = expect.get("rejected_reason")
    rejected_rows = [e for e in excluded if isinstance(e, dict) and e.get("path") == rejected]
    if rejected and not rejected_rows:
        problems.append(f"the rejected picture {rejected} is not named in what was left out")
    elif rejected_rows and reason and rejected_rows[0].get("reason") != reason:
        problems.append(f"the rejected picture {rejected} was left out as "
                        f"{rejected_rows[0].get('reason')!r}, not {reason!r}")
    for row in excluded:
        if not isinstance(row, dict) or not str(row.get("reason") or "").strip():
            name = row.get("path") if isinstance(row, dict) else row
            problems.append(f"a left-out picture has no reason ({name})")
    if "quiet" in expect and manifest.get("quiet") != expect.get("quiet"):
        problems.append(f"subjects with no pictures are {manifest.get('quiet')!r}, "
                        f"not {expect.get('quiet')!r}")
    measurements = {"entries": len(entries), "excluded": len(excluded)}
    if folder is not None and isinstance(raw_entries, list):
        missing = []
        for row in entries:
            if not isinstance(row, dict):
                continue
            for key in ("file", "caption_file", "mask"):
                rel = row.get(key)
                if not rel or not (Path(folder) / str(rel)).is_file():
                    missing.append(str(rel or key))
        if missing:
            problems.append("the dataset is missing " + ", ".join(missing))
        else:
            measurements["files"] = len(entries) * 3
    return _out("fail" if problems else "pass", measurements, problems, DATASET_NOT_PROVEN)


GENERIC_NOT_PROVEN = [GENERIC]
