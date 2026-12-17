"""Deterministic animation QA: every check proven on a planted defect and
on a clean clip — a check that has never been seen failing on a defect it
names is unproven. The fixtures are drawn figures whose parts move,
recolour, detach and subdivide under the test's control."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import animqa

BG = (210, 210, 205)
SKIN = (200, 160, 120)
NAVY = (40, 50, 120)
RED = (205, 35, 35)
BLUE = (40, 80, 220)
GREEN = (30, 160, 60)
DARK = (60, 60, 60)
BLACK = (20, 20, 20)


def _figure(size=128, arm_dy=0, foot_dx=0, scarf=RED, torso=NAVY, shift=(0, 0)):
    """A standing figure on a plain ground: skin head and arm, navy torso,
    a red scarf (the accent, ~9% of the figure), dark legs, black feet at
    a fixed ground line. The knobs plant the defects: arm_dy poses the
    arm, foot_dx drags the feet sideways, scarf/torso recolour the design,
    shift moves the whole figure."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    ox, oy = shift
    s = size / 128
    def box(x0, y0, x1, y1):
        return [round((x0 + ox) * s), round((y0 + oy) * s), round((x1 + ox) * s), round((y1 + oy) * s)]
    d.ellipse(box(54, 6, 74, 26), fill=SKIN)                       # head
    d.rectangle(box(48, 26, 80, 70), fill=torso)                   # torso
    d.rectangle(box(48, 26, 80, 36), fill=scarf)                   # scarf (accent)
    d.rectangle(box(80, 30 + arm_dy, 118, 42 + arm_dy), fill=SKIN)  # arm
    d.rectangle(box(50, 70, 60, 106), fill=DARK)                   # leg
    d.rectangle(box(68, 70, 78, 106), fill=DARK)                   # leg
    d.rectangle(box(48 + foot_dx, 106, 62 + foot_dx, 112), fill=BLACK)  # foot
    d.rectangle(box(66 + foot_dx, 106, 80 + foot_dx, 112), fill=BLACK)  # foot
    return im


def _clip(**kw):
    """The clean 4-frame clip: the same figure, the arm swinging, nothing
    else changing."""
    return [_figure(arm_dy=dy, **kw) for dy in (0, 6, 12, 6)]


def _scene(size=128, arm_dy=0, foot_dx=0, grown=False):
    """A composited scene: the figure among set pieces — an anvil block, a
    bench block and a lamp, each a silhouette component in its own right.
    `grown` plants an intended transformation: a green growth swallows the
    scarf (the accent) and the legs, wearing colours the first frame never
    used, without moving the silhouette."""
    im = _figure(size=size, arm_dy=arm_dy, foot_dx=foot_dx)
    d = ImageDraw.Draw(im)
    s = size / 128

    def box(x0, y0, x1, y1):
        return [round(x0 * s), round(y0 * s), round(x1 * s), round(y1 * s)]

    d.rectangle(box(6, 84, 34, 106), fill=DARK)    # anvil block
    d.rectangle(box(6, 56, 30, 68), fill=DARK)     # bench block
    d.rectangle(box(8, 6, 20, 18), fill=DARK)      # lamp
    if grown:
        d.rectangle(box(48, 26, 80, 50), fill=GREEN)   # the growth covers the scarf
        d.rectangle(box(50, 70, 60, 106), fill=GREEN)  # and recolours the legs
        d.rectangle(box(68, 70, 78, 106), fill=GREEN)
    return im


def _scene_clip(**kw):
    """The scene across 4 frames: the arm swings, then the growth moment
    lands and stays — an intended transformation, not a defect."""
    return [_scene(arm_dy=0, **kw), _scene(arm_dy=6, **kw),
            _scene(arm_dy=12, grown=True, **kw), _scene(arm_dy=6, grown=True, **kw)]


SKY = (198, 214, 232)
LEAF = (34, 139, 34)
LEAF2 = (85, 160, 60)
BARK = (110, 82, 50)


def _canary_shapes(d, fill, arm_dy=0):
    """The canary figure's shapes, drawn through `fill` (part -> colour)
    so the same outline draws the coloured figure and its white mask."""
    d.ellipse([36, 58, 56, 78], fill=fill("skin"))                    # head
    d.rectangle([30, 78, 62, 122], fill=fill("torso"))                # torso
    d.rectangle([30, 78, 62, 88], fill=fill("accent"))                # scarf
    d.rectangle([62, 82 + arm_dy, 100, 94 + arm_dy], fill=fill("skin"))  # arm
    d.rectangle([32, 122, 42, 158], fill=fill("legs"))                # leg
    d.rectangle([50, 122, 60, 158], fill=fill("legs"))                # leg
    d.rectangle([30, 158, 44, 168], fill=fill("feet"))                # foot
    d.rectangle([48, 158, 62, 168], fill=fill("feet"))                # foot


_CANARY_COLOURS = {"skin": SKIN, "torso": NAVY, "accent": RED,
                   "legs": DARK, "feet": BLACK}


def _canary_frame(arm_dy=0):
    """A composited scene crop in the canary strip's shape (findings
    #4/#41): the figure at the left; set pieces — foliage crowns, a
    branch, a bench, a lamp — each its own silhouette component, each
    smaller than the figure, together ~260% of the figure's mass."""
    im = Image.new("RGB", (320, 180), SKY)
    d = ImageDraw.Draw(im)
    d.ellipse([124, 8, 186, 50], fill=LEAF)
    d.ellipse([206, 10, 268, 54], fill=LEAF2)
    d.ellipse([244, 66, 300, 100], fill=LEAF)
    d.rectangle([140, 110, 214, 118], fill=BARK)    # branch
    d.rectangle([244, 136, 308, 168], fill=BARK)    # bench
    d.rectangle([286, 116, 298, 128], fill=BARK)    # lamp
    _canary_shapes(d, _CANARY_COLOURS.get, arm_dy)
    return im


def _canary_mask(arm_dy=0):
    im = Image.new("RGB", (320, 180), BLACK)
    d = ImageDraw.Draw(im)
    _canary_shapes(d, lambda part: (255, 255, 255), arm_dy)
    return im


def _canary_clip():
    dys = (0, 4, 8, 4)
    return ([_canary_frame(dy) for dy in dys], [_canary_mask(dy) for dy in dys])


def _figure_protect():
    """The test figures' colours as exact protected specs (the figure
    keyer's shapes), for deriving masks from the palette."""
    return [{"rgb": list(c), "tol": 0} for c in (SKIN, NAVY, RED, DARK, BLACK)]


class FootSlide(unittest.TestCase):
    def test_planted_feet_pass(self):
        res = animqa.check_foot_slide(_clip())
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["max_contact_drift_px"], 0.0)

    def test_dragged_feet_fail(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6),
                  _figure(arm_dy=12, foot_dx=14), _figure(arm_dy=6, foot_dx=14)]
        res = animqa.check_foot_slide(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("ground contact jumps" in p for p in res["problems"]), res["problems"])
        self.assertGreater(res["measurements"]["max_contact_drift_px"], 10)

    def test_no_contact_is_unmeasured_not_failed(self):
        blank = [Image.new("RGB", (128, 128), BG)] * 2
        res = animqa.check_foot_slide(blank)
        self.assertTrue(res["ok"])
        self.assertEqual(res["measurements"]["contact_steps"], 0)
        self.assertIn("no frame pair", res["note"])


class LoopSeam(unittest.TestCase):
    def test_smooth_loop_passes(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=12), _figure(arm_dy=0), _figure(arm_dy=12)]
        res = animqa.check_loop_seam(frames, loop=True)
        self.assertTrue(res["ok"], res["problems"])

    def test_popping_loop_fails(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=12), _figure(arm_dy=0),
                  _figure(arm_dy=12, shift=(40, 0))]
        res = animqa.check_loop_seam(frames, loop=True)
        self.assertFalse(res["ok"])
        self.assertTrue(any("loop pops" in p for p in res["problems"]), res["problems"])

    def test_undeclared_loop_is_measured_not_gated(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=12, shift=(40, 0))]
        res = animqa.check_loop_seam(frames, loop=False)
        self.assertTrue(res["ok"])
        self.assertGreater(res["measurements"]["wrap_change"], 0.3)
        self.assertIn("not declared a loop", res["note"])


class Drift(unittest.TestCase):
    def test_clean_clip_passes(self):
        res = animqa.check_drift(_clip())
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["accent_colour"], "red")
        self.assertGreater(res["measurements"]["accent_retention"], 0.9)

    def test_accent_loss_fails(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6),
                  _figure(arm_dy=12, scarf=BLUE), _figure(arm_dy=6, scarf=BLUE)]
        res = animqa.check_drift(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("accent colour" in p for p in res["problems"]), res["problems"])
        self.assertLess(res["measurements"]["accent_retention"], 0.4)

    def test_palette_drift_fails(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6),
                  _figure(arm_dy=12, torso=GREEN), _figure(arm_dy=6, torso=GREEN)]
        res = animqa.check_drift(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("never used" in p for p in res["problems"]), res["problems"])
        self.assertGreater(max(res["measurements"]["off_palette_shares"]), 0.3)

    def test_replaced_frame_fails_neighbour_agreement(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6), _figure(shift=(70, 0)), _figure(arm_dy=6)]
        res = animqa.check_drift(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("share only" in p for p in res["problems"]), res["problems"])


class Islands(unittest.TestCase):
    def test_clean_figure_passes(self):
        res = animqa.check_islands(_clip())
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["max_island_share"], 0.0)

    def test_stray_blobs_fail(self):
        frames = _clip()
        d = ImageDraw.Draw(frames[1])
        for x, y in ((6, 6), (110, 20), (14, 100)):
            d.rectangle([x, y, x + 7, y + 7], fill=DARK)
        res = animqa.check_islands(frames)
        self.assertFalse(res["ok"])
        self.assertTrue(any("stray piece" in p for p in res["problems"]), res["problems"])
        self.assertEqual(res["measurements"]["frames"][1]["islands"], 3)


class Collage(unittest.TestCase):
    def _sheet(self, size=128):
        """A 2x2 contact sheet: a mini figure per quadrant, background
        gaps on the centre lines."""
        im = Image.new("RGB", (size, size), BG)
        cell = size // 2
        mini = _figure(size=cell).resize((round(cell * 0.72), round(cell * 0.72)))
        for r in range(2):
            for c in range(2):
                im.paste(mini, (c * cell + 8, r * cell + 8))
        return im

    def test_contact_sheet_fails(self):
        res = animqa.check_collage([self._sheet()])
        self.assertFalse(res["ok"])
        self.assertTrue(any("grid of pictures" in p for p in res["problems"]), res["problems"])
        self.assertEqual(res["measurements"]["grids"], ["2x2"])

    def test_single_figure_passes(self):
        res = animqa.check_collage(_clip())
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["grids"], [None] * 4)

    def _strip_frames(self, strip=8, frames=4):
        """The narrow-frame trigger shape: a strip picture sliced into
        frames — at 8px across 4 frames, 2px-wide frames whose left
        column is one uniform colour and whose right column is the
        ground, so every grid candidate's seams read clean until the
        largest candidate's last seam lands outside the frame."""
        im = Image.new("RGB", (strip, strip), BG)
        d = ImageDraw.Draw(im)
        w = strip // frames
        d.rectangle([0, 0, w - 1, strip - 1], fill=NAVY)
        return [im.crop((i * w, 0, (i + 1) * w, strip)) for i in range(frames)]

    def test_narrow_frames_are_named_not_a_crash(self):
        """2px-wide frames (the strip shape above) used to raise
        IndexError out of check_collage — the (4,4) candidate indexed
        rgb[:, 2] on a 2-wide frame — with a Mean-of-empty-slice
        warning in the same pass. Now the verdict names the shape and
        what cannot be judged, and no warning fires."""
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            res = animqa.check_collage(self._strip_frames())
        self.assertFalse(res["ok"])
        self.assertEqual(res["measurements"]["grids"], [None] * 4)
        self.assertEqual(len(res["problems"]), 4)
        for p in res["problems"]:
            self.assertIn("too narrow to read for a collage grid", p)
            self.assertIn("2 by 8", p)

    def test_short_and_single_pixel_frames_are_named(self):
        """The refusal covers either dimension under the grid: a wide
        but 2px-tall frame, and a 1x1 frame, are named the same way."""
        import warnings
        wide_short = Image.new("RGB", (64, 2), BG)
        single = Image.new("RGB", (1, 1), BG)
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            res = animqa.check_collage([wide_short])
            one = animqa.check_collage([single])
        self.assertFalse(res["ok"])
        self.assertEqual(res["measurements"]["grids"], [None])
        self.assertIn("64 by 2", res["problems"][0])
        self.assertIn("too narrow to read for a collage grid", res["problems"][0])
        self.assertFalse(one["ok"])
        self.assertIn("1 by 1", one["problems"][0])
        self.assertIn("too narrow to read for a collage grid", one["problems"][0])

    def test_boundary_frames_are_judged_not_refused(self):
        """At the boundary — 4px in the short dimension — the frame is
        read for a grid exactly as before: a plain ground with a small
        centred mark is no grid and draws no problem."""
        at = Image.new("RGB", (4, 4), BG)
        d = ImageDraw.Draw(at)
        d.rectangle([1, 1, 2, 2], fill=NAVY)
        wide = Image.new("RGB", (64, 4), BG)
        d = ImageDraw.Draw(wide)
        d.rectangle([8, 0, 23, 3], fill=NAVY)
        res = animqa.check_collage([at])
        wide_res = animqa.check_collage([wide])
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["grids"], [None])
        self.assertTrue(wide_res["ok"], wide_res["problems"])
        self.assertEqual(wide_res["measurements"]["grids"], [None])

    def test_animation_verdict_on_narrow_frames(self):
        """Through the aggregate, the narrow frames return the verdict
        dict the module promises any input — the collage problem named
        in the message — instead of the raw IndexError escaping."""
        res = animqa.check_animation(self._strip_frames())
        self.assertFalse(res["ok"])
        self.assertTrue(res["fail"])
        self.assertIn("too narrow to read for a collage grid", res["message"])
        self.assertTrue(res["checks"]["collage"]["problems"])


class Readability(unittest.TestCase):
    def test_bold_figure_survives(self):
        frames = [_figure(size=256, arm_dy=0), _figure(size=256, arm_dy=12)]
        res = animqa.check_readability(frames)
        self.assertTrue(res["ok"], res["problems"])
        for size in ("64", "128"):
            for ratio in res["measurements"]["sizes"][size]["contrast_ratios"]:
                self.assertGreater(ratio, 0.5)

    def test_fine_texture_turns_to_mush(self):
        """A figure whose detail is fine dark striping on a mid ground:
        plenty of native internal contrast, but the stripes average into
        the ground at game size and the figure goes flat."""
        size = 256
        im = Image.new("RGB", (size, size), (235, 235, 232))
        d = ImageDraw.Draw(im)
        d.rectangle([64, 32, 192, 224], fill=(170, 170, 170))
        for x in range(64, 192, 4):
            d.rectangle([x, 32, x + 1, 224], fill=(60, 60, 60))
        res = animqa.check_readability([im])
        self.assertFalse(res["ok"])
        self.assertTrue(any("contrast falls" in p and "64px" in p for p in res["problems"]),
                        res["problems"])


class WholeCheck(unittest.TestCase):
    def test_clean_clip_passes_with_the_verify_shape(self):
        res = animqa.check_animation(_clip())
        self.assertTrue(res["ok"], res["message"])
        self.assertFalse(res["fail"])
        self.assertEqual(res["frames"], 4)
        self.assertEqual(set(res["checks"]),
                         {"foot_slide", "loop_seam", "drift", "islands", "collage", "readability"})
        self.assertTrue(res["notProven"])
        self.assertIn("hold together", res["message"])

    def test_defective_clip_fails_and_names_the_defects(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6),
                  _figure(arm_dy=12, foot_dx=14, scarf=BLUE), _figure(arm_dy=6, foot_dx=14)]
        res = animqa.check_animation(frames)
        self.assertTrue(res["fail"])
        self.assertIn("ground contact jumps", res["message"])
        self.assertIn("accent colour", res["message"])

    def test_declared_loop_gates_the_wrap(self):
        # The last frame floats 30px up: the wrap back to the first frame
        # is the one big change in the clip. Sideways contact is unmoved,
        # so only the loop gate can catch it — and only when declared.
        frames = [_figure(arm_dy=0), _figure(arm_dy=4), _figure(arm_dy=0),
                  _figure(arm_dy=4, shift=(0, -30))]
        self.assertTrue(animqa.check_animation(frames)["ok"])
        self.assertTrue(animqa.check_animation(frames, loop=True)["fail"])

    def test_mismatched_frames_are_refused(self):
        with self.assertRaises(ValueError):
            animqa.check_animation([_figure(), _figure(size=64)])


class SceneMode(unittest.TestCase):
    """The #864 field finding: on composited scene crops the island check
    counts set pieces as strays and the drift check flags intended
    transformations, so the gate could never go green on a scene. Scene
    configuration keeps every measurement and stops gating exactly those
    two premises; the lone-figure defaults are untouched."""

    def test_scene_cannot_pass_under_lone_figure_defaults(self):
        res = animqa.check_animation(_scene_clip())
        self.assertTrue(res["fail"])
        self.assertTrue(any("stray piece" in p for p in res["checks"]["islands"]["problems"]),
                        res["checks"]["islands"]["problems"])
        self.assertTrue(any("accent colour" in p for p in res["checks"]["drift"]["problems"]),
                        res["checks"]["drift"]["problems"])
        self.assertTrue(any("never used" in p for p in res["checks"]["drift"]["problems"]),
                        res["checks"]["drift"]["problems"])

    def test_scene_passes_with_scene_configuration_and_measurements_kept(self):
        res = animqa.check_animation(_scene_clip(), scene=True)
        self.assertTrue(res["ok"], res["message"])
        self.assertIn("measured, not gated", res["message"])
        islands = res["checks"]["islands"]["measurements"]
        self.assertFalse(islands["gated"])
        self.assertGreater(islands["max_island_share"], animqa.ISLAND_MAX_SHARE)
        drift = res["checks"]["drift"]["measurements"]
        self.assertFalse(drift["accent_gated"])
        self.assertFalse(drift["off_palette_gated"])
        self.assertLess(drift["accent_retention"], animqa.ACCENT_MIN_RETENTION)
        self.assertGreater(max(drift["off_palette_shares"]), animqa.OFF_PALETTE_MAX)

    def test_scene_configuration_keeps_the_other_gates_armed(self):
        frames = _scene_clip()
        frames[2] = _scene(arm_dy=12, grown=True, foot_dx=14)
        frames[3] = _scene(arm_dy=6, grown=True, foot_dx=14)
        res = animqa.check_animation(frames, scene=True)
        self.assertTrue(res["fail"])
        self.assertTrue(any("ground contact jumps" in p
                            for p in res["checks"]["foot_slide"]["problems"]),
                        res["checks"]["foot_slide"]["problems"])

    def test_clean_clip_still_passes_in_scene_mode(self):
        self.assertTrue(animqa.check_animation(_clip(), scene=True)["ok"])

    def test_per_check_gates_are_independent(self):
        frames = _scene_clip()
        drift = animqa.check_drift(frames, gate_accent=False)
        self.assertFalse(any("accent colour" in p for p in drift["problems"]))
        self.assertTrue(any("never used" in p for p in drift["problems"]),
                        drift["problems"])
        self.assertLess(drift["measurements"]["accent_retention"],
                        animqa.ACCENT_MIN_RETENTION)
        self.assertIn("measured, not gated", drift["note"])
        islands = animqa.check_islands(frames, gate=False)
        self.assertTrue(islands["ok"])
        self.assertGreater(islands["measurements"]["max_island_share"],
                           animqa.ISLAND_MAX_SHARE)
        self.assertTrue(animqa.check_islands(frames, max_share=0.5)["ok"])
        self.assertFalse(animqa.check_islands(frames, max_share=0.1)["ok"])

    def test_lone_figure_stray_still_fails_under_defaults(self):
        frames = _clip()
        d = ImageDraw.Draw(frames[1])
        for x, y in ((6, 6), (110, 20), (14, 100)):
            d.rectangle([x, y, x + 7, y + 7], fill=DARK)
        res = animqa.check_animation(frames)
        self.assertTrue(res["fail"])
        self.assertTrue(any("stray piece" in p for p in res["checks"]["islands"]["problems"]))
        self.assertTrue(res["checks"]["islands"]["measurements"]["gated"])
        self.assertTrue(res["checks"]["drift"]["measurements"]["accent_gated"])


class FigureMasked(unittest.TestCase):
    """Issue #1137: the aggregate over whole-frame mass grades the set
    as if it were the figure — on the canary strip the island counts
    ran 186–353% of the figure. The masked mode reads the figure only;
    scene-shaped frames with no mask available get a named refusal
    instead of a whole-frame verdict; a lone figure is untouched."""

    def test_canary_set_mass_sits_in_the_findings_band(self):
        frames, _ = _canary_clip()
        share = animqa.check_islands(frames)["measurements"]["max_island_share"]
        self.assertGreaterEqual(share, 1.86)
        self.assertLessEqual(share, 3.53)

    def test_scene_shaped_frames_are_refused_a_whole_frame_verdict(self):
        frames, _ = _canary_clip()
        res = animqa.check_animation(frames)
        self.assertTrue(res["refused"])
        self.assertFalse(res["ok"])
        self.assertTrue(res["fail"])
        self.assertIn("refuses a lone-figure verdict", res["message"])
        self.assertIn("figure_masks", res["message"])
        self.assertIn("scene=True", res["message"])
        # the per-check measurements are published as measured
        islands = res["checks"]["islands"]["measurements"]
        self.assertGreaterEqual(islands["max_island_share"], 1.86)

    def test_masked_aggregate_reads_the_figure_only(self):
        frames, masks = _canary_clip()
        res = animqa.check_animation(frames, figure_masks=masks)
        self.assertTrue(res["ok"], res["message"])
        self.assertTrue(res["figure_masked"])
        self.assertIn("read over the figure only", res["message"])
        islands = res["checks"]["islands"]["measurements"]
        self.assertEqual(islands["max_island_share"], 0.0)
        self.assertTrue(islands["figure_masked"])
        drift = res["checks"]["drift"]["measurements"]
        self.assertEqual(drift["off_palette_shares"], [0.0] * 4)
        self.assertTrue(all(s > 0.85 for s in drift["step_ious"]))
        self.assertTrue(drift["figure_masked"])
        for name in ("foot_slide", "loop_seam", "readability"):
            self.assertTrue(res["checks"][name]["measurements"]["figure_masked"],
                            name)

    def test_masks_derived_from_the_figures_protected_colours(self):
        frames, _ = _canary_clip()
        res = animqa.check_animation(frames, figure_protect=_figure_protect())
        self.assertTrue(res["ok"], res["message"])
        self.assertTrue(res["figure_masked"])
        self.assertEqual(res["checks"]["islands"]["measurements"]["max_island_share"],
                         0.0)

    def test_scene_declaration_measures_instead_of_refusing(self):
        frames, _ = _canary_clip()
        res = animqa.check_animation(frames, scene=True)
        self.assertNotIn("refused", res)
        self.assertTrue(res["ok"], res["message"])
        self.assertIn("measured, not gated", res["message"])

    def test_masked_mode_keeps_the_gates_armed(self):
        frames = [_figure(arm_dy=0), _figure(arm_dy=6),
                  _figure(arm_dy=12, foot_dx=14), _figure(arm_dy=6, foot_dx=14)]
        res = animqa.check_animation(frames, figure_protect=_figure_protect())
        self.assertTrue(res["fail"])
        self.assertIn("ground contact jumps", res["message"])

    def test_a_detached_piece_inside_the_mask_still_fails(self):
        frames, masks = _canary_clip()
        d = ImageDraw.Draw(frames[1])
        d.rectangle([36, 20, 48, 32], fill=SKIN)  # a piece of the figure, detached
        dm = ImageDraw.Draw(masks[1])
        dm.rectangle([36, 20, 48, 32], fill=(255, 255, 255))
        res = animqa.check_animation(frames, figure_masks=masks)
        self.assertTrue(res["fail"])
        self.assertTrue(any("stray piece" in p
                            for p in res["checks"]["islands"]["problems"]))

    def test_bad_masks_are_refused_in_plain_words(self):
        frames, masks = _canary_clip()
        with self.assertRaises(ValueError):
            animqa.check_animation(frames, figure_masks=masks[:2])
        with self.assertRaises(ValueError):
            animqa.check_animation(
                frames, figure_masks=[Image.new("RGB", (320, 180), BLACK)] * 4)
        with self.assertRaises(ValueError):
            animqa.check_animation(
                frames, figure_masks=[Image.new("RGB", (64, 64), (255, 255, 255))] * 4)
        with self.assertRaises(ValueError):
            animqa.check_animation(frames, figure_masks=masks, figure_protect="red")
        with self.assertRaises(ValueError):
            animqa.check_animation(frames, figure_protect=[{"rgb": [1, 2, 3], "tol": 0}])

    def test_lone_figure_verdict_is_the_golden(self):
        """Byte-identical means these exact measurements and this exact
        message — the values origin/main produced for the clean clip
        before the masked mode existed."""
        res = animqa.check_animation(_clip())
        self.assertTrue(res["ok"])
        self.assertNotIn("refused", res)
        self.assertNotIn("figure_masked", res)
        self.assertEqual(res["message"],
                         "The 4 frame(s) hold together: no contact jumps, palette "
                         "drift within bounds (worst off-palette share 0%), no stray "
                         "islands, no grid frames, and the figure survives at game size.")
        self.assertEqual(res["checks"]["drift"]["measurements"],
                         {"palette_colours": 5,
                          "off_palette_shares": [0.0, 0.0, 0.0, 0.0],
                          "accent_colour": "red", "accent_retention": 0.9996,
                          "accent_shares": [0.1078, 0.1097, 0.11, 0.1097],
                          "step_ious": [0.8708, 0.8708, 0.8708],
                          "accent_gated": True, "off_palette_gated": True})
        self.assertEqual(res["checks"]["foot_slide"]["measurements"],
                         {"contact_steps": 6, "max_contact_drift_px": 0.0,
                          "contact_drifts_px": [0.0] * 6, "slide_cap_px": 7.7})
        self.assertEqual(res["checks"]["islands"]["measurements"],
                         {"frames": [{"islands": 0, "island_share": 0.0}] * 4,
                          "max_island_share": 0.0, "island_cap_share": 0.03,
                          "gated": True})
        self.assertEqual(res["checks"]["loop_seam"]["measurements"],
                         {"step_changes": [0.1292] * 3, "wrap_change": 0.1292,
                          "median_step_change": 0.1292})
        self.assertEqual(res["checks"]["collage"]["measurements"],
                         {"grids": [None] * 4})
        self.assertEqual(res["checks"]["readability"]["measurements"],
                         {"sizes": {"64": {"share_ratios": [1.0736] * 4,
                                           "contrast_ratios": [0.9968] * 4},
                                    "128": {"share_ratios": [1.0] * 4,
                                            "contrast_ratios": [1.0] * 4}}})


class CliSurface(unittest.TestCase):
    """dd img anim-qa carries the masked mode through its own parser:
    --figure-mask per frame, --figure-protect as a spec."""

    def _run_cli(self, argv):
        import argparse

        from depthdriver.imaging.cli import add_parser
        parser = argparse.ArgumentParser()
        add_parser(parser.add_subparsers())
        args = parser.parse_args(argv)
        return args.img_run(args)

    def test_cli_refusal_mask_and_protect(self):
        import json
        import tempfile
        from pathlib import Path

        frames, masks = _canary_clip()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            argv = ["img", "anim-qa"]
            for i, (f, m) in enumerate(zip(frames, masks)):
                f.save(td / f"f{i}.png")
                m.save(td / f"m{i}.png")
                argv.append(str(td / f"f{i}.png"))
            refused = self._run_cli(argv)
            self.assertTrue(refused["refused"])
            masked = self._run_cli(
                argv + [flag for i in range(4)
                        for flag in ("--figure-mask", str(td / f"m{i}.png"))])
            self.assertTrue(masked["ok"], masked["message"])
            derived = self._run_cli(argv + ["--figure-protect",
                                            json.dumps(_figure_protect())])
            self.assertTrue(derived["ok"], derived["message"])


class OpSurface(unittest.TestCase):
    """The checker is reachable where checkers live: the anim-qa op
    (makes=data) over a strip picture, failing as a check on a defective
    strip and refusing a strip that does not slice."""

    def _strip(self, frames):
        strip = Image.new("RGB", (128 * len(frames), 128), BG)
        for i, frame in enumerate(frames):
            strip.paste(frame, (i * 128, 0))
        return strip

    def test_op_registered_and_verdicts_flow(self):
        from depthdriver.ops import chains, core

        op = core.builtin_ops()["anim-qa"]
        self.assertEqual(op.makes, "data")
        good = chains.run_op(op, [self._strip(_clip())], core.Context(), {"frames": 4})
        self.assertTrue(good.ok, good.data.get("message"))
        bad = chains.run_op(op, [self._strip([_figure(arm_dy=0), _figure(arm_dy=6, foot_dx=14),
                                              _figure(arm_dy=12, foot_dx=14), _figure(arm_dy=6)])],
                            core.Context(), {"frames": 4})
        self.assertFalse(bad.ok)
        self.assertIn("ground contact jumps", bad.data["message"])
        with self.assertRaises(core.OpError):
            chains.run_op(op, [self._strip(_clip())], core.Context(), {"frames": 3})

    def test_op_scene_mode_measures_a_scene_strip(self):
        from depthdriver.ops import chains, core

        op = core.builtin_ops()["anim-qa"]
        strip = self._strip(_scene_clip())
        gated = chains.run_op(op, [strip], core.Context(), {"frames": 4})
        self.assertFalse(gated.ok)
        scene = chains.run_op(op, [strip], core.Context(), {"frames": 4, "scene": True})
        self.assertTrue(scene.ok, scene.data.get("message"))
        self.assertIn("measured, not gated", scene.data["message"])

    def test_op_figure_parameter_derives_the_masks(self):
        """The canary strip as one picture: unconfigured, the op's
        verdict is the refusal; with the figure's colours named, the
        derived masks let it read the figure only and pass."""
        import json

        from depthdriver.ops import chains, core

        op = core.builtin_ops()["anim-qa"]
        frames, _ = _canary_clip()
        strip = Image.new("RGB", (320 * len(frames), 180), SKY)
        for i, frame in enumerate(frames):
            strip.paste(frame, (i * 320, 0))
        refused = chains.run_op(op, [strip], core.Context(), {"frames": 4})
        self.assertFalse(refused.ok)
        self.assertTrue(refused.data["refused"])
        masked = chains.run_op(op, [strip], core.Context(),
                               {"frames": 4, "figure": json.dumps(_figure_protect())})
        self.assertTrue(masked.ok, masked.data.get("message"))
        self.assertTrue(masked.data["figure_masked"])


class SplitStrip(unittest.TestCase):
    def test_strip_slices_into_frames(self):
        strip = Image.new("RGB", (512, 256), BG)
        for i, frame in enumerate(_clip()):
            strip.paste(frame.resize((128, 256)), (i * 128, 0))
        frames = animqa.split_strip(strip, 4)
        self.assertEqual(len(frames), 4)
        self.assertEqual(frames[0].size, (128, 256))

    def test_uneven_strip_is_refused(self):
        with self.assertRaises(ValueError):
            animqa.split_strip(Image.new("RGB", (510, 256), BG), 4)


if __name__ == "__main__":
    unittest.main()
