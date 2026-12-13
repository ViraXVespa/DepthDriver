"""Sprite anchors (issue #1114): the points staging needs, read from
the sprite itself — proven on drawn fixtures whose hands, props and
lines sit where the test put them, and on the absent cases: an anchor
a picture cannot support must be reported absent with its reason,
never invented. The line anchors are keyreg's read reused, so the
fixtures assert them equal to `keyreg.landmarks` on the same picture,
not to a second derivation."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import anchors, keyreg
from depthdriver.ops import chains, core

BG = (24, 18, 32)
SKIN = (200, 160, 120)      # the "tan" colour class
COAT = (90, 40, 110)
DARK = (50, 50, 60)
STEEL = (150, 160, 170)     # the "silver" colour class
TAN_PLATE = (176, 138, 96)      # a plate inside the "tan" window
SILVER_PLATE = (168, 168, 168)  # a plate inside the "silver" window


def _figure(*, hand=True, prop=True, size=400, bg=BG):
    """A standing figure: skin head, coat torso, dark legs, and —
    unless told otherwise — a skin hand out to the right of the body
    holding a steel prop whose head block sits beyond it."""
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    d.rectangle([175, 60, 225, 120], fill=SKIN)          # head
    d.rectangle([150, 120, 250, 300], fill=COAT)         # torso
    d.rectangle([150, 300, 195, 360], fill=DARK)         # legs
    d.rectangle([205, 300, 250, 360], fill=DARK)
    if hand:
        d.rectangle([260, 180, 290, 215], fill=SKIN)     # hand, outside the torso
    if prop:
        d.rectangle([240, 190, 345, 205], fill=STEEL)    # the held bar
        d.rectangle([320, 175, 360, 225], fill=STEEL)    # its head, beyond the hand
    return im


class LineAnchors(unittest.TestCase):
    def test_line_anchors_are_keyregs_read(self):
        im = _figure()
        read = anchors.sprite_anchors(im)
        row = keyreg.landmarks(im.convert("RGBA"))
        for name in ("crown", "shoulder", "hip", "sole"):
            self.assertEqual(read["anchors"][name]["y"], row[name], name)
        self.assertEqual(read["anchors"]["sole"]["x"], row["sole_cx"])

    def test_empty_picture_reads_every_anchor_absent(self):
        im = Image.new("RGB", (120, 120), (0, 0, 0))
        read = anchors.sprite_anchors(im, skin="tan", prop="silver")
        self.assertIsNone(read["landmarks"])
        for point in read["anchors"].values():
            self.assertIn("absent", point)
            self.assertIn("no silhouette", point["absent"])


class GripAndContact(unittest.TestCase):
    def test_grip_is_the_hand_mass_outside_the_torso(self):
        read = anchors.sprite_anchors(_figure(), skin="tan", prop="silver")
        grip = read["anchors"]["grip"]
        self.assertNotIn("absent", grip)
        self.assertTrue(260 <= grip["x"] <= 290, grip)
        self.assertTrue(180 <= grip["y"] <= 215, grip)
        self.assertIn("px", grip["basis"])

    def test_the_face_is_not_a_grip(self):
        # The head's skin sits inside the torso's span; with no hand
        # planted outside it, the grip must read absent, not "the face".
        read = anchors.sprite_anchors(_figure(hand=False), skin="tan")
        self.assertIn("absent", read["anchors"]["grip"])

    def test_contact_is_the_prop_mass_beyond_the_torso(self):
        read = anchors.sprite_anchors(_figure(), skin="tan", prop="silver")
        contact = read["anchors"]["contact"]
        self.assertNotIn("absent", contact)
        self.assertTrue(320 <= contact["x"] <= 360, contact)
        self.assertTrue(175 <= contact["y"] <= 225, contact)

    def test_no_prop_planted_reads_contact_absent(self):
        read = anchors.sprite_anchors(_figure(prop=False), skin="tan", prop="silver")
        self.assertIn("absent", read["anchors"]["contact"])

    def test_unnamed_colours_read_absent_with_the_reason(self):
        read = anchors.sprite_anchors(_figure())
        self.assertIn("no hand colour was named", read["anchors"]["grip"]["absent"])
        self.assertIn("no prop colour was named", read["anchors"]["contact"]["absent"])


class PlateBackgrounds(unittest.TestCase):
    """A plate wearing the hand or prop colour (issue #1705): the
    plate is the silhouette's background, so its mass is background
    however much of it there is — the colour reads stand on the
    silhouette, and a background mass never publishes as a figure
    point. These are the fixtures the original set could not catch
    the failure with: its background matched neither colour."""

    def test_grip_is_the_figure_hand_not_the_tan_plate(self):
        read = anchors.sprite_anchors(_figure(bg=TAN_PLATE), skin="tan",
                                      prop="silver")
        grip = read["anchors"]["grip"]
        self.assertNotIn("absent", grip)
        self.assertTrue(260 <= grip["x"] <= 290, grip)
        self.assertTrue(180 <= grip["y"] <= 215, grip)

    def test_a_tan_plate_alone_is_not_a_grip(self):
        # No hand planted: before the fix the plate itself published
        # as the grip (a 60,000 px "hand" at the plate's centroid).
        read = anchors.sprite_anchors(_figure(bg=TAN_PLATE, hand=False),
                                      skin="tan", prop="silver")
        self.assertIn("absent", read["anchors"]["grip"])

    def test_contact_is_the_figure_prop_not_the_silver_plate(self):
        read = anchors.sprite_anchors(_figure(bg=SILVER_PLATE), skin="tan",
                                      prop="silver")
        contact = read["anchors"]["contact"]
        self.assertNotIn("absent", contact)
        self.assertTrue(320 <= contact["x"] <= 360, contact)
        self.assertTrue(175 <= contact["y"] <= 225, contact)

    def test_a_silver_plate_alone_is_not_a_contact(self):
        read = anchors.sprite_anchors(_figure(bg=SILVER_PLATE, prop=False),
                                      skin="tan", prop="silver")
        self.assertIn("absent", read["anchors"]["contact"])


class Report(unittest.TestCase):
    def test_report_shape_and_counts(self):
        report = anchors.anchors_report([_figure(), _figure()], skin="tan",
                                        prop="silver")
        self.assertTrue(report["ok"])
        self.assertEqual(len(report["keys"]), 2)
        self.assertIn("grip point on 2", report["message"])
        self.assertTrue(report["notProven"])

    def test_report_fails_on_a_picture_with_no_figure(self):
        blank = Image.new("RGB", (120, 120), (0, 0, 0))
        report = anchors.anchors_report([_figure(), blank], skin="tan")
        self.assertFalse(report["ok"])
        self.assertIn("key(s) 2", report["message"])


class RegistryEntries(unittest.TestCase):
    def test_picture_entry_carries_file_keep_fields_and_anchors(self):
        entry = anchors.picture_entry("keys/strike.png", _figure(), skin="tan",
                                      prop="silver", status="approved",
                                      pose="strike")
        self.assertEqual(entry["file"], "keys/strike.png")
        self.assertEqual(entry["status"], "approved")
        self.assertEqual(entry["pose"], "strike")
        self.assertIn("sole", entry["anchors"])
        self.assertNotIn("absent", entry["anchors"]["grip"])

    def test_with_anchors_preserves_the_entry_and_replaces_its_anchors(self):
        entry = {"file": "keys/heft.png", "status": "proposed",
                 "provenance": "fill run 3", "anchors": {"stale": True}}
        out = anchors.with_anchors(entry, _figure(), skin="tan")
        self.assertEqual(out["status"], "proposed")
        self.assertEqual(out["provenance"], "fill run 3")
        self.assertNotIn("stale", out["anchors"])
        self.assertIn("sole", out["anchors"])
        self.assertEqual(entry["anchors"], {"stale": True})  # the caller's row is not mutated


class AnchorsOpVerdict(unittest.TestCase):
    """The anchors op fails the chain when a sprite has no silhouette to
    read, including when several sprites are passed together (issue #1322)."""

    def _run(self, images):
        op = core.builtin_ops()["anchors"]
        return chains.run_op(op, images, core.Context())

    def test_one_sprite_with_no_silhouette_fails(self):
        blank = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        result = self._run([blank])
        self.assertFalse(result.ok)
        self.assertNotIn("sprites", result.data)

    def test_a_readable_sprite_passes(self):
        result = self._run([_figure()])
        self.assertTrue(result.ok)
        self.assertIn("anchors", result.data)

    def test_a_set_fails_when_any_sprite_has_no_silhouette(self):
        blank = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        result = self._run([_figure(), blank])
        self.assertFalse(result.ok)
        self.assertEqual(len(result.data["sprites"]), 2)
        self.assertIn("1 of 2", result.data["message"])

    def test_a_set_of_readable_sprites_passes(self):
        result = self._run([_figure(), _figure()])
        self.assertTrue(result.ok)
        self.assertEqual(len(result.data["sprites"]), 2)
        self.assertIn("2 of 2", result.data["message"])


if __name__ == "__main__":
    unittest.main()
