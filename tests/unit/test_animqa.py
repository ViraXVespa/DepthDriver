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
