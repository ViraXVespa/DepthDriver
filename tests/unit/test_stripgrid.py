"""The strip grid check (issue #1014): a frames strip is measured
against the even grid the flatanim handler slices by, before slicing is
trusted. Every check proven on a planted defect and on a clean strip —
the off-grid fixtures carry the geometry of the two live strips the
issue measured (seed 6401: figures off the grid with a spurious extra;
seed 7501: five bursts for six frames at ~295px spacing), drawn as
plain blocks, since the check reads content mass, not likeness."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import stripgrid

BLACK = (0, 0, 0)
BURST = (240, 120, 20)
FIGURE = (220, 220, 230)


def _strip(boxes, size=(1536, 256), bg=BLACK, fill=BURST, alpha=False):
    """A strip with one solid block per (x0, x1) box, standing on the
    strip's lower half the way a drawn figure stands in its frame."""
    im = Image.new("RGBA" if alpha else "RGB", size, (0, 0, 0, 0) if alpha else bg)
    d = ImageDraw.Draw(im)
    for x0, x1 in boxes:
        d.rectangle([x0, size[1] // 4, x1 - 1, size[1] - 20], fill=fill + ((255,) if alpha else ()))
    return im


def _on_grid(count=6, width=1536, height=256, inset=30):
    cell = width // count
    return _strip([(i * cell + inset, (i + 1) * cell - inset) for i in range(count)],
                  size=(width, height))


class StripGridCheck(unittest.TestCase):
    def test_an_on_grid_opaque_strip_passes(self):
        res = stripgrid.check_strip_grid(_on_grid(), 6)
        self.assertTrue(res["ok"], res["message"])
        self.assertFalse(res["fail"])
        self.assertEqual(res["cell"], 256)
        self.assertEqual(len(res["groups"]), 6)
        self.assertEqual(res["problems"], [])
        self.assertTrue(res["notProven"])

    def test_an_on_grid_alpha_strip_passes(self):
        # The handler's native case: figures on a clear ground, read by
        # their alpha. Boxes inset 8px in 128px cells, the test fake's
        # geometry in test_studio's StripComfy.
        cell = 128
        boxes = [(i * cell + 8, (i + 1) * cell - 8) for i in range(6)]
        res = stripgrid.check_strip_grid(_strip(boxes, size=(768, 128), alpha=True), 6)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual([ (g["x0"], g["x1"]) for g in res["groups"]], boxes)

    def test_five_bursts_for_six_frames_fails_on_count(self):
        # The seed-7501 geometry: bursts at ~295px spacing on a 256px grid.
        boxes = [(93, 223), (386, 521), (681, 816), (976, 1112), (1274, 1407)]
        res = stripgrid.check_strip_grid(_strip(boxes), 6)
        self.assertTrue(res["fail"], res)
        self.assertIn("count", res["problems"])
        self.assertIn("5 figure group", res["message"])
        self.assertIn("6 frames asked", res["message"])
        self.assertEqual(len(res["groups"]), 5)

    def test_an_extra_figure_fails_on_count(self):
        # The seed-6401 shape: seven content masses for six frames.
        boxes = [(111, 147), (177, 329), (355, 532), (605, 741),
                 (781, 968), (1015, 1156), (1242, 1455)]
        res = stripgrid.check_strip_grid(_strip(boxes, fill=FIGURE), 6)
        self.assertTrue(res["fail"], res)
        self.assertIn("count", res["problems"])
        self.assertIn("7 figure group", res["message"])

    def test_a_figure_straddling_its_cell_fails_on_placement(self):
        # Six figures, but the second is drawn across the x=256 boundary.
        boxes = [(10, 190), (210, 300), (520, 700), (800, 1000),
                 (1050, 1250), (1300, 1500)]
        res = stripgrid.check_strip_grid(_strip(boxes), 6)
        self.assertTrue(res["fail"], res)
        self.assertEqual(res["problems"], ["placement"])
        self.assertIn("figure 2", res["message"])
        self.assertIn("x 210-300", res["message"])
        self.assertIn("x 256-512", res["message"])

    def test_figures_shifted_off_the_grid_fail(self):
        # Every figure drawn 150px right of its cell's left edge: each
        # one leans over its cell's right-hand boundary.
        cell = 256
        boxes = [(i * cell + 150, i * cell + 290) for i in range(6)]
        res = stripgrid.check_strip_grid(_strip(boxes), 6)
        self.assertTrue(res["fail"], res)
        self.assertIn("placement", res["problems"])

    def test_a_small_wobble_still_passes(self):
        # Figures unevenly placed but inside their cells (one leaning
        # 10px past where its centre would be, none crossing an edge
        # beyond the tolerance): the grid still holds.
        boxes = [(20, 240), (266, 500), (522, 762), (778, 1014),
                 (1034, 1270), (1290, 1526)]
        res = stripgrid.check_strip_grid(_strip(boxes), 6)
        self.assertTrue(res["ok"], res["message"])

    def test_an_empty_strip_fails(self):
        res = stripgrid.check_strip_grid(Image.new("RGB", (1536, 256), BLACK), 6)
        self.assertTrue(res["fail"], res)
        self.assertEqual(res["problems"], ["empty"])

    def test_a_width_that_does_not_divide_fails(self):
        res = stripgrid.check_strip_grid(_on_grid(width=1535), 6)
        self.assertTrue(res["fail"], res)
        self.assertEqual(res["problems"], ["width"])
        self.assertIn("1535", res["message"])

    def test_a_satellite_fleck_is_not_a_figure(self):
        # A small detached fleck beside the first figure (the sparks
        # strips carry one per burst) is dust, not a seventh frame.
        im = _on_grid()
        d = ImageDraw.Draw(im)
        d.rectangle([2, 40, 13, 51], fill=BURST)
        res = stripgrid.check_strip_grid(im, 6)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(len(res["groups"]), 6)

    def test_a_gap_inside_a_figure_is_bridged(self):
        # One figure drawn as two masses 10px apart (a hat over a dark
        # band) is one group, not two.
        boxes = [(30, 100), (110, 226), (286, 482), (542, 738),
                 (798, 994), (1054, 1250), (1310, 1506)]
        res = stripgrid.check_strip_grid(_strip(boxes), 6)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(len(res["groups"]), 6)

    def test_one_frame_asked(self):
        res = stripgrid.check_strip_grid(_strip([(400, 1100)]), 1)
        self.assertTrue(res["ok"], res["message"])

    def test_no_frames_asked_is_refused(self):
        with self.assertRaises(ValueError):
            stripgrid.check_strip_grid(_on_grid(), 0)


if __name__ == "__main__":
    unittest.main()
