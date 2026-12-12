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

from depthdriver.core.notproven import ANIM_QA_NOT_PROVEN, GENERIC, not_proven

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
# must hold at least this share of the vertices the faces use — the same
# line mesh/glb.analyse draws (its min_share default). A body with a
# small detached speck above the line passes, the way the checker reads
# it; a mesh split into comparable pieces fails.
ONE_BODY_MIN_SHARE = 0.6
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
AUDIO_NOT_PROVEN = [
    "Whether the sound matches what was asked, or sounds any good — this check proves a sound file came back, nothing about its content, so the case is unjudged by design.",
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
CHECK_NOT_PROVEN = [
    "Whether the subject actually looks right — the check measures the silhouette's ratios against the gates the case declared, and nothing else.",
]
MESH_CHECK_NOT_PROVEN = [
    "Whether the model looks like the subject it belongs to — the check proves the file is one clean piece of the right height and, when the subject lists measures, inside them, and nothing else.",
]
REPORT_NOT_PROVEN = [
    "Whether a rigger is actually installed and ready on this machine, and whether a rig the build produced is any good — the report says what it measured itself, and a blocked report is the action working as designed; the case proves the action runs and reports, not what it reports.",
]
TUNE_NOT_PROVEN = [
    "Whether the loop can fix a picture that fails — the case tunes a picture drawn to pass, so a healthy loop passes it on the first review; the fixing is the benchmarks' tune task's measure, not this case's.",
]
REVIEWED_NOT_PROVEN = [
    "Whether the model's answers are right — the case proves the check job runs through the studio and the model answers the checklist for a real picture; the answers' correctness is the review workflow case's and a person's business, not this case's.",
]
DESCRIBE_NOT_PROVEN = [
    "Whether the description is accurate — the case proves the describe job runs and stores what the model said about the picture; no machine check grades the words against the picture.",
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
    cases._action_expect), never the run's own report: a run that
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


def judge_shades(before: Path, after: Path, *, steps: dict) -> dict:
    """A shade-steps repaint: the output is the input repainted by the
    case's expected step table — every colour the picture uses moved to
    the lighter step the case declares for it (see cases._action_expect,
    derived from the fixture), pixel for pixel, alpha untouched. The
    run's own reported table is never consulted: a repaint that merges
    two colours into one step differs from the expected repaint exactly
    where the merger happened, however honestly the run reports it. The
    old judge read its expectations off the run's result and so could
    not see a merger at all — the six-band ramp that came back as four
    visible bands machine-passed (VL-miss ledger entry 31, issue
    #1073)."""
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


def judge_check(result: dict, *, image: Path, gates: dict) -> dict:
    """A check action's verdict (proportion): the judge measures the
    picture the case fed itself — with the proportion measure code,
    against the gates the case declares — and holds the handler's
    report to its own reading. The reported ratios must be the
    picture's ratios, and the picture must pass the case's gates on the
    judge's reading, not only on the handler's say-so: the old judge
    recorded whatever the handler reported and passed unconditionally,
    so a check that measured a different picture, or none, certified
    itself (issue #1073). The handler's own ok stays a gate in
    _action_verdict; this is the second, independent one."""
    from depthdriver.drivers import proportion

    try:
        mine = proportion.measure_image(image, gates)
    except (OSError, ValueError) as exc:
        return _out("fail", {}, [f"the picture the case fed cannot be measured "
                                 f"by the judge ({exc})"], CHECK_NOT_PROVEN)
    measurements = {k: mine[k] for k in ("head_ratio", "thigh_ratio", "calf_ratio", "aspect_ratio")
                    if isinstance(mine.get(k), (int, float))}
    problems = []
    for key, value in measurements.items():
        reported = result.get(key)
        if not isinstance(reported, (int, float)):
            problems.append(f"the check reports no {key} — the picture measures {value}")
        elif abs(float(reported) - float(value)) > 0.002:
            problems.append(f"the check reports {key} {reported} but the picture "
                            f"measures {value}")
    if not mine.get("ok"):
        problems.append(f"the picture fails the case's own gates on the judge's "
                        f"reading: {mine.get('reason') or 'no reason recorded'}")
    return _out("fail" if problems else "pass", measurements, problems, CHECK_NOT_PROVEN)


def judge_mesh_check(result: dict) -> dict:
    """The mesh check action's verdict: the handler's own ok is the gate
    (a model that is not one clean piece, or is out of its measures,
    reports not-ok and _action_verdict fails it before this is called),
    so a pass here records the checker's numbers — pieces, the largest
    piece's share, the vertex count."""
    measurements = {k: result[k] for k in ("verts", "share", "pieces")
                    if isinstance(result.get(k), (int, float))}
    return _out("pass", measurements, [], MESH_CHECK_NOT_PROVEN)


def judge_report(result: dict) -> dict:
    """The rig action's verdict: the action reports — the external-rigger
    probe, and the built-in build when a body was there to rig — and a
    completed report passes, a blocked rigger included: both legs are
    findings delivered the same way, never errors. But a report must
    ANSWER, and answer consistently (issue #1073 — the old judge passed
    every completed report unconditionally, a bare stub included):

    - The probe's status must agree with its own rigger facts, by the
      probe's own rule — ready exactly when a rigger can run (Make-It-
      Animatable with its bones file, or SkinTokens) — and the facts
      must be there to agree with: a report with no status has not
      answered the probe's question at all.
    - The build leg must name a state the action can be in. A claimed
      build (status "pass") must carry the measurements a build cannot
      lack — the weights method, a vertex coverage with nothing left
      unweighted (the rig bridge refuses a build whose weights do not
      cover, so a pass with uncovered vertices contradicts it), and
      the motion proof — and the blend it registered. "No body" and
      "no subject" are honest states and pass as what they are.

    The verdict records what each leg said, the way it always has."""
    measurements = {"status": str(result.get("status") or "")}
    for k in ("mia", "skin", "bones"):
        if isinstance(result.get(k), bool):
            measurements[k] = result[k]
    problems = []
    status = measurements["status"]
    if status not in ("ready", "blocked"):
        problems.append(f"the report does not answer whether an external rigger can "
                        f"run — its status reads {status!r}, not the probe's 'ready' "
                        "or 'blocked'")
    else:
        facts = {k: result.get(k) for k in ("mia", "skin", "bones")}
        if not all(isinstance(v, bool) for v in facts.values()):
            problems.append("the report names a probe status but not the rigger facts "
                            "it rests on (mia, skin, bones)")
        else:
            can_run = (facts["mia"] and facts["bones"]) or facts["skin"]
            if (status == "ready") != can_run:
                problems.append(f"the probe calls this machine {status!r} but its own "
                                f"facts say otherwise (mia {facts['mia']}, skin "
                                f"{facts['skin']}, bones {facts['bones']})")
    build = result.get("build")
    if not isinstance(build, dict) or not build.get("status"):
        problems.append("the report does not answer the build question — it carries "
                        "no build state (a built rig, or the honest 'no body' / "
                        "'no subject')")
    else:
        measurements["build"] = str(build["status"])
        if build.get("weights"):
            measurements["weights"] = str(build["weights"])
        coverage = build.get("coverage") or {}
        if isinstance(coverage.get("unweighted"), int):
            measurements["unweighted"] = coverage["unweighted"]
        motion = build.get("motion") or {}
        if isinstance(motion.get("max"), (int, float)):
            measurements["motion_max"] = motion["max"]
        if build["status"] == "pass":
            if not build.get("weights"):
                problems.append("the report claims a build but names no weights method")
            verts = coverage.get("verts")
            unweighted = coverage.get("unweighted")
            if not isinstance(verts, int) or verts <= 0:
                problems.append("the report claims a build but its coverage counts "
                                "no vertices")
            elif not isinstance(unweighted, int):
                problems.append("the report claims a build but its coverage does not "
                                "say how many vertices were left unweighted")
            elif unweighted != 0:
                problems.append(f"the report claims a build but {unweighted} of {verts} "
                                "vertices were left unweighted — the rig bridge refuses "
                                "a build whose weights do not cover")
            if not isinstance(motion.get("max"), (int, float)):
                problems.append("the report claims a build but carries no motion proof")
            if not build.get("blend"):
                problems.append("the report claims a build but registered no blend")
        elif build["status"] not in ("no body", "no subject"):
            problems.append(f"the build leg names a state the rig action never "
                            f"reports: {build['status']!r}")
    return _out("fail" if problems else "pass", measurements, problems, REPORT_NOT_PROVEN)


def judge_tune(result: dict) -> dict:
    """The tune action's verdict: the handler's ok is the gate — it is
    true only when the loop's own reading ended in a pass — so a pass
    here records how the loop ended and how many edits it took."""
    measurements = {"status": str(result.get("status") or ""),
                    "turns": int(result.get("turns") or 0)}
    return _out("pass", measurements, [], TUNE_NOT_PROVEN)


def judge_reviewed(result: dict) -> dict:
    """The picture check action's verdict: the handler's ok is the
    gate — it is true only when the checklist review itself passed —
    so a pass here records that the review ran and was answered."""
    measurements = {"verdict": str(result.get("verdict") or ""),
                    "failed": len(result.get("failed") or [])}
    return _out("pass", measurements, [], REVIEWED_NOT_PROVEN)


def judge_describe(result: dict) -> dict:
    """The reference action's verdict: a description came back from the
    model and was stored on the subject's record. The handler raises
    when no description can be read, so an ok result always carries
    one; an empty one here would mean the record was written wrong."""
    description = str(result.get("description") or "").strip()
    if not description:
        return _out("fail", {}, ["the run stored no description"], DESCRIBE_NOT_PROVEN)
    measurements = {"description_chars": len(description),
                    "body_notes": len(result.get("base") or []),
                    "traits": len(result.get("traits") or [])}
    return _out("pass", measurements, [], DESCRIBE_NOT_PROVEN)


def judge_export(path: Path) -> dict:
    """An export: the document the send wrote exists, parses, and is the
    game's export shape — it names the subject it exports and carries
    its areas list."""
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


def judge_audio(path: Path) -> dict:
    """Sound: the file exists and carries bytes. Nothing judges the content
    yet, so the verdict is unjudged — recorded, visible, never counted as covered."""
    if not Path(path).is_file():
        return _out("fail", {}, [f"no sound was saved at {Path(path).name}"], AUDIO_NOT_PROVEN)
    size = Path(path).stat().st_size
    if size < 512:
        return _out("fail", {"bytes": size}, [f"the saved sound is only {size} bytes — it saved a stub, not a sound"], AUDIO_NOT_PROVEN)
    return _out("unjudged", {"bytes": size}, [], AUDIO_NOT_PROVEN)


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


def judge_grid(got, expect, *, planted=None) -> dict:
    """Exact grid equality, for the op cases: the layout bricks and the
    marching-squares dressing are deterministic from their recorded seed,
    so the honest bar is cell for cell against the grid the case's
    definition records — no tolerance, no sampling. A mismatch names the
    differing cells in plain words, first few by coordinate, so a failure
    reads as a finding about the rules, not a score."""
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
    if not differing:
        return _out("pass", measurements, [], GRID_NOT_PROVEN)
    named = ", ".join(f"({x}, {y}) is {g}, expected {e}" for x, y, g, e in differing[:6])
    more = f", and {len(differing) - 6} more" if len(differing) > 6 else ""
    return _out("fail", measurements,
                [f"{len(differing)} cell{'s' if len(differing) != 1 else ''} differ "
                 f"from the expected grid: {named}{more}"],
                GRID_NOT_PROVEN)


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
