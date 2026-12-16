"""Verify-against-guide: synthetic guide/frame pairs, the never-warp rule,
the practice-mode loop, and the catalog scaffolding for guide-redraw."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.core import catalog
from depthdriver.imaging import guidecheck


def _figure(size=128, limb_dy=0, shift=(0, 0)):
    """A simple figure silhouette on transparency: head, torso, two legs,
    and one arm (the 'limb' the failure case displaces)."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ox, oy = shift
    d.ellipse([54 + ox, 8 + oy, 74 + ox, 28 + oy], fill=(200, 160, 120, 255))          # head
    d.rectangle([48 + ox, 28 + oy, 80 + ox, 84 + oy], fill=(200, 160, 120, 255))        # torso
    d.rectangle([50 + ox, 84 + oy, 60 + ox, 120 + oy], fill=(200, 160, 120, 255))       # leg
    d.rectangle([68 + ox, 84 + oy, 78 + ox, 120 + oy], fill=(200, 160, 120, 255))       # leg
    d.rectangle([80 + ox, 32 + limb_dy + oy, 124 + ox, 46 + limb_dy + oy],
                fill=(200, 160, 120, 255))                                             # arm
    return im


def _plate(size=200, bg=(200, 60, 140), corner=None):
    """A block figure on an opaque plate; `corner` shades the
    corner patch away from the plate's colour."""
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    d.rectangle([70, 40, 130, 180], fill=(30, 24, 36))
    if corner is not None:
        d.rectangle([0, 0, 2, 2], fill=corner)
    return im


class SilhouetteBasis(unittest.TestCase):
    """The silhouette's basis (issue #1141): a plate read stands on
    its corner pixel only while the border ring agrees with it."""

    def test_a_flat_plate_is_corner_referenced(self):
        mask, basis = guidecheck.silhouette(_plate())
        self.assertEqual(basis["kind"], "plate")
        self.assertEqual(basis["background"], [200, 60, 140])
        self.assertTrue(mask[100, 100])    # the figure
        self.assertFalse(mask[10, 10])     # the plate
        self.assertAlmostEqual(basis["mask_share"], 0.21, delta=0.02)

    def test_an_atypical_corner_falls_back_to_the_ring(self):
        # The corner patch sits 170 summed channels from the plate's
        # colour: referenced to that pixel, the whole background
        # counts as figure and the mask is the frame.
        mask, basis = guidecheck.silhouette(_plate(corner=(120, 30, 80)))
        self.assertEqual(basis["kind"], "plate-ring")
        self.assertEqual(basis["background"], [200, 60, 140])
        self.assertTrue(mask[100, 100])
        self.assertFalse(mask[10, 10])
        self.assertFalse(mask[1, 1])       # the shaded corner is background too
        self.assertAlmostEqual(basis["mask_share"], 0.21, delta=0.02)

    def test_a_wide_palette_border_keeps_the_corner_read(self):
        # No plate background exists to reference: the border spans
        # two distant colours, so the ring read is declined and the
        # corner read stands — a full-bleed texture must not be
        # erased by a "background" invented from its own median.
        im = Image.new("RGB", (200, 200), (200, 60, 140))
        d = ImageDraw.Draw(im)
        for y in range(0, 200, 16):
            for x in range(0, 200, 16):
                if (x // 16 + y // 16) % 2:
                    d.rectangle([x, y, x + 15, y + 15], fill=(120, 30, 80))
        d.rectangle([70, 40, 130, 180], fill=(30, 24, 36))
        mask, basis = guidecheck.silhouette(im)
        self.assertEqual(basis["kind"], "plate")
        self.assertTrue(mask[100, 100])
        self.assertGreater(basis["mask_share"], 0.4)

    def test_transparency_is_the_basis_where_present(self):
        mask, basis = guidecheck.silhouette(_figure())
        self.assertEqual(basis["kind"], "alpha")
        self.assertIsNone(basis["background"])
        self.assertTrue(mask[18, 64])
        self.assertFalse(mask[4, 4])


def _circle(size, box):
    """A filled circle on transparency, at the given canvas and box."""
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse(box, fill=(200, 160, 120, 255))
    return im


class CheckGuide(unittest.TestCase):
    def test_matching_frame_passes(self):
        res = guidecheck.check_guide(_figure(), _figure())
        self.assertTrue(res["ok"], res["message"])
        self.assertFalse(res["fail"])
        self.assertEqual(res["next"], "keep")
        self.assertGreaterEqual(res["iou"], 0.99)
        self.assertTrue(res["notProven"])

    def test_small_placement_offset_is_fitted_not_failed(self):
        res = guidecheck.check_guide(_figure(), _figure(shift=(4, 2)))
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(res["fit"], {"dx": -4, "dy": -2, "warped": False})

    def test_displaced_limb_fails_and_localizes(self):
        res = guidecheck.check_guide(_figure(), _figure(limb_dy=34))
        self.assertTrue(res["fail"], res["message"])
        self.assertFalse(res["ok"])
        self.assertIn("right", res["worst_region"])
        self.assertIn(res["worst_region"], res["message"])

    def test_failure_path_is_redraw_never_warp(self):
        res = guidecheck.check_guide(_figure(), _figure(limb_dy=40))
        self.assertEqual(res["next"], "redraw")
        self.assertFalse(res["fit"]["warped"])
        self.assertIn("do not warp", res["message"])
        # The flow offers exactly two outcomes for a drawing: keep or redraw.
        self.assertIn(guidecheck.check_guide(_figure(), _figure())["next"], ("keep", "redraw"))

    def test_better_of_keeps_the_better_drawing(self):
        idx, kept, _other = guidecheck.better_of(_figure(), _figure(limb_dy=40), _figure())
        self.assertEqual(idx, 1)
        self.assertTrue(kept["ok"])

    def test_better_of_an_empty_drawing_loses_without_crashing(self):
        blank = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        idx, kept, other = guidecheck.better_of(_figure(), blank, _figure())
        self.assertEqual(idx, 1)
        self.assertTrue(kept["ok"])
        self.assertTrue(other["fail"])
        idx, kept, other = guidecheck.better_of(_figure(), _figure(), blank)
        self.assertEqual(idx, 0)
        self.assertTrue(kept["ok"])
        self.assertTrue(other["fail"])
        idx, kept, other = guidecheck.better_of(_figure(), blank, blank)
        self.assertEqual(idx, 0)
        self.assertTrue(kept["fail"])
        self.assertTrue(other["fail"])
        # An empty guide is the same failure for both drawings.
        guidecheck.better_of(blank, _figure(), _figure())

    def test_empty_frame_fails_in_plain_words(self):
        res = guidecheck.check_guide(_figure(), Image.new("RGBA", (128, 128), (0, 0, 0, 0)))
        self.assertTrue(res["fail"])
        self.assertIn("empty", res["message"])

    def test_a_different_aspect_is_refused_unmeasured(self):
        # Issue #1916's repro: the identical circle on a wider canvas.
        # It used to be squeezed into an ellipse, scored at 50% overlap
        # and reported with warped: False — a canvas problem read as a
        # pose problem. Now the mismatch is named, with both sizes, and
        # nothing is measured.
        guide = _circle((256, 256), [64, 64, 192, 192])
        frame = _circle((512, 256), [192, 64, 320, 192])
        res = guidecheck.check_guide(guide, frame)
        self.assertTrue(res["fail"])
        self.assertFalse(res["ok"])
        self.assertEqual(res["next"], "redraw")
        self.assertIn("512×256", res["message"])
        self.assertIn("256×256", res["message"])
        self.assertIn("squeeze", res["message"])
        self.assertNotIn("iou", res)
        self.assertNotIn("fit", res)

    def test_same_aspect_at_another_size_is_scaled_not_squeezed(self):
        # The same drawing at twice the size: a uniform scale onto the
        # guide's canvas, scored as itself, with the scale in the fit.
        guide = _circle((256, 256), [64, 64, 192, 192])
        frame = _circle((512, 512), [128, 128, 384, 384])
        res = guidecheck.check_guide(guide, frame)
        self.assertTrue(res["ok"], res["message"])
        self.assertGreaterEqual(res["iou"], 0.99)
        self.assertFalse(res["fit"]["warped"])
        self.assertEqual(res["fit"]["scale"], 0.5)

    def test_aspect_within_a_pixel_of_rounding_is_measured(self):
        # One pixel wider than the guide: within rounding of the same
        # aspect, so the frame is scaled and scored, not refused.
        guide = _circle((256, 256), [64, 64, 192, 192])
        frame = _circle((257, 256), [64, 64, 193, 192])
        res = guidecheck.check_guide(guide, frame)
        self.assertIn("iou", res)
        self.assertGreater(res["iou"], 0.95)
        self.assertFalse(res["fit"]["warped"])
        self.assertEqual(res["fit"]["scale"], round(256 / 257, 4))

    def test_better_of_a_wrong_aspect_drawing_loses(self):
        # A refused frame carries no score, so in the keep-the-better
        # ordering it loses to any drawing that was scored (#1311),
        # whichever seat it sits in.
        guide = _circle((256, 256), [64, 64, 192, 192])
        wide = _circle((512, 256), [192, 64, 320, 192])
        idx, kept, _other = guidecheck.better_of(guide, wide, guide)
        self.assertEqual(idx, 1)
        self.assertTrue(kept["ok"])
        idx, kept, _other = guidecheck.better_of(guide, guide, wide)
        self.assertEqual(idx, 0)
        self.assertTrue(kept["ok"])


class _Job:
    id = "testjob123456"
    step = "art"

    def emit(self, *args):
        pass

    def sleep(self, _seconds):
        pass


class PracticeLoop(unittest.TestCase):
    def test_sim_guide_redraw_runs_the_real_checker(self):
        from tests.unit.test_studio import cleanup, fresh_game, load_game

        from depthdriver.studio.sim import SimBackend

        root = fresh_game()
        try:
            backend = SimBackend(load_game(root))
            fn = backend.body_for("guide-redraw", "hero", {"facing": "down"})
            res = fn(_Job())
            self.assertTrue(res["ok"])
            self.assertTrue(res["simulated"])
            # The verify step is the real checker over the faked pictures:
            # the faked redraw keeps its guide, so it is kept, not redrawn.
            self.assertTrue(res["verify"]["ok"], res["verify"]["message"])
            self.assertEqual(res["next"], "keep")
            self.assertTrue(res["verify"]["notProven"])
        finally:
            cleanup(root)


class Scaffolding(unittest.TestCase):
    def test_workflow_entry_is_built_and_declares_its_inputs(self):
        rows = {w["id"]: w for w in catalog.workflows()}
        w = rows["guide-redraw"]
        self.assertEqual(w["file"], "frames/guide-redraw.json")
        declared = set(catalog.dd_inputs())
        for inp in w["inputs"]:
            self.assertIn(inp.split(":", 1)[1], declared, inp)

    def test_action_is_wired(self):
        action = catalog.actions()["guide-redraw"]
        self.assertTrue(action["wired"])
        self.assertEqual(action["workflow_kind"], "frames")
