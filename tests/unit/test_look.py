"""Dedicated tests for imaging.look (issue #954).

The module reports facts about a picture. These tests cover each public
function, including the refusals and the empty cases, on pictures built
here.
"""
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import look


def solid(size, colour) -> Image.Image:
    if len(colour) == 3:
        colour = colour + (255,)
    return Image.new("RGBA", size, colour)


class Describe(unittest.TestCase):
    def test_an_opaque_patch_on_a_clear_picture(self):
        im = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
        im.paste(solid((6, 4), (200, 100, 50)), (4, 3))
        d = look.describe(im)
        self.assertEqual(d["size"], [20, 10])
        self.assertEqual(d["mode"], "RGBA")
        self.assertEqual(d["box"], [4, 3, 10, 7])
        self.assertEqual(d["margins"], {"left": 4, "top": 3, "right": 10, "bottom": 3})
        self.assertEqual(d["alpha_pct"], 12.0)  # 24 of 200
        self.assertEqual(d["palette"][0]["color"], "#C86432")

    def test_a_fully_clear_picture_has_no_box(self):
        d = look.describe(Image.new("RGBA", (8, 6), (0, 0, 0, 0)))
        self.assertIsNone(d["box"])
        self.assertIsNone(d["margins"])
        self.assertEqual(d["alpha_pct"], 0.0)
        self.assertEqual(d["partial_alpha_pct"], 0.0)

    def test_partial_alpha_is_counted_and_the_source_mode_is_kept(self):
        im = Image.new("RGBA", (10, 10), (255, 0, 0, 255))
        im.putpixel((0, 0), (255, 0, 0, 128))
        d = look.describe(im)
        self.assertEqual(d["alpha_pct"], 100.0)
        self.assertEqual(d["partial_alpha_pct"], 1.0)
        self.assertEqual(look.describe(Image.new("RGB", (4, 4), (1, 2, 3)))["mode"], "RGB")


class ProbeAndCount(unittest.TestCase):
    def test_probe_reads_each_point_and_refuses_one_outside(self):
        im = solid((6, 4), (10, 20, 30))
        im.putpixel((1, 2), (200, 100, 50, 255))
        got = look.probe(im, [(1, 2), (0, 0)])
        self.assertEqual(got[0], {"x": 1, "y": 2, "rgba": [200, 100, 50, 255], "hex": "#C86432"})
        self.assertEqual(got[1]["rgba"], [10, 20, 30, 255])
        with self.assertRaisesRegex(ValueError, "outside"):
            look.probe(im, [(6, 0)])

    def test_count_near_dark_and_a_box(self):
        im = solid((10, 10), (0, 0, 0))
        im.paste(solid((2, 2), (200, 100, 50)), (1, 1))
        im.putpixel((8, 8), (200, 100, 50, 255))
        self.assertEqual(look.count_matching(im, near=(200, 100, 50), tol=2),
                         {"count": 5, "bbox": [1, 1, 8, 8]})
        self.assertEqual(look.count_matching(im, near=(200, 100, 50), tol=2, box=(0, 0, 4, 4)),
                         {"count": 4, "bbox": [1, 1, 2, 2]})
        self.assertEqual(look.count_matching(im, dark=0)["count"], 100 - 5)
        self.assertEqual(look.count_matching(im, near=(255, 0, 255)), {"count": 0, "bbox": None})
        with self.assertRaisesRegex(ValueError, "colour"):
            look.count_matching(im)


class SpansAndMask(unittest.TestCase):
    def test_spans_name_the_subject_rows(self):
        im = solid((12, 8), (255, 255, 255))
        for x in range(1, 4):
            im.putpixel((x, 2), (200, 0, 0, 255))
        for x in range(6, 9):
            im.putpixel((x, 2), (0, 0, 200, 255))
        red = look.spans(im, step=4, bg=(255, 255, 255), fg=(200, 0, 0), tol=0)
        self.assertEqual(red["figure"], {"x": 1, "y": 2, "width": 3, "height": 1})
        self.assertEqual(red["rows"], [{"y": 2, "runs": [{"x": 1, "to": 3, "width": 3, "color": "#C80000"}]}])
        both = look.spans(im, step=4, bg=(255, 255, 255), tol=0)
        self.assertEqual([run["color"] for run in both["rows"][0]["runs"]], ["#C80000", "#0000C8"])

    def test_spans_refuse_a_bad_step_and_an_empty_subject(self):
        im = solid((4, 4), (255, 255, 255))
        with self.assertRaisesRegex(ValueError, "positive"):
            look.spans(im, step=0)
        self.assertEqual(look.spans(im, bg=(255, 255, 255)), {"figure": None, "rows": []})
        clear = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        self.assertEqual(look.spans(clear), {"figure": None, "rows": []})

    def test_content_mask_uses_alpha_or_the_border_colour(self):
        clear = Image.new("RGBA", (12, 12), (0, 0, 0, 0))
        clear.paste(solid((4, 4), (255, 0, 0)), (4, 4))
        alpha = look.content_mask(clear)
        self.assertTrue(alpha[4:8, 4:8].all())
        self.assertFalse(alpha[0, 0])
        opaque = Image.new("RGB", (24, 24), (255, 255, 255))
        for x in range(8, 16):
            for y in range(8, 16):
                opaque.putpixel((x, y), (0, 0, 0))
        drawn = look.content_mask(opaque)
        self.assertTrue(drawn[8:16, 8:16].all())
        self.assertFalse(drawn[0, 0])


class RegionsAndLayout(unittest.TestCase):
    def test_regions_follow_a_mask_and_drop_specks(self):
        im = Image.new("RGB", (30, 20), (0, 0, 0))
        mask = np.zeros((20, 30), bool)
        mask[2:8, 3:9] = True
        mask[2:4, 20:22] = True  # 4 px, under the area floor
        boxes = look.regions(im, merge=0, min_area=12, mask=mask)
        self.assertEqual(boxes, [(3, 2, 9, 8)])

    def test_layout_names_edges_overlaps_alignment_and_gaps(self):
        size = (100, 100)
        boxes = [
            (0, 0, 8, 8),            # clipped to the edge, outside the safe margin
            (-4, 90, -1, 98),        # off the picture, clear of the others
            (20, 20, 40, 40),
            (24, 24, 32, 32),        # nested: not an overlap
            (36, 36, 50, 50),        # overlaps the third box
            (70, 22, 80, 30),        # top edge 2 px from the third box
            (20, 60, 40, 70),        # below the overlapping box, with a shared column
        ]
        res = look.layout(boxes, size, safe=0.1, tol=3)
        self.assertEqual(res["count"], 7)
        self.assertEqual(res["offscreen"], [1])
        self.assertEqual(res["clipped"], [0])
        self.assertIn(0, res["outside_safe"])
        self.assertIn(1, res["outside_safe"])
        self.assertNotIn(2, res["outside_safe"])
        self.assertEqual(res["overlaps"], [[2, 4, 16]])
        self.assertIn(["top", 2, 5, 2], res["near_aligned"])
        self.assertEqual(res["gaps"]["vertical"]["values"], [10])

    def test_annotate_colours_the_three_states(self):
        # Re-scoped under issue #859 (design-lock item 5): this test
        # used to pin the annotate palette's exact RGB values. The
        # palette is the overlay's current look, not its behaviour —
        # a palette redesign must not red the suite. The behaviour is
        # that the three states are told apart at a glance: each state
        # drawn, in a colour of its own, over the untouched ground.
        im = solid((40, 30), (255, 255, 255))
        boxes = [(2, 2, 10, 10), (20, 2, 30, 12), (24, 6, 34, 16), (0, 16, 10, 26)]
        res = look.layout(boxes, im.size)
        out = look.annotate(im, boxes, res)
        self.assertEqual(out.size, im.size)
        fine = out.getpixel((2, 4))          # fine
        overlapping = out.getpixel((24, 8))  # overlapping
        clipped = out.getpixel((0, 18))      # clipped
        ground = (255, 255, 255)
        for colour in (fine, overlapping, clipped):
            self.assertNotEqual(colour, ground)  # every state is drawn
        self.assertEqual(len({fine, overlapping, clipped}), 3)  # each its own


class ContrastGridZoom(unittest.TestCase):
    def test_contrast_of_text_on_its_background(self):
        im = solid((40, 20), (255, 255, 255))
        for x in range(5, 31):
            for y in range(5, 13):
                im.putpixel((x, y), (0, 0, 0, 255))
        r = look.contrast(im, (0, 0, 40, 20))
        self.assertEqual(r["bg"], "#FFFFFF")
        self.assertEqual(r["fg"], "#000000")
        self.assertGreater(r["ratio"], 15)
        self.assertEqual(r["need"], 4.5)
        self.assertTrue(r["pass"])
        large = look.contrast(im, (0, 0, 40, 20), large=True)
        self.assertEqual(large["need"], 3.0)
        self.assertTrue(large["pass"])
        flat = look.contrast(solid((20, 20), (255, 255, 255)), (0, 0, 20, 20))
        self.assertFalse(flat["pass"])
        self.assertIsNone(flat["fg"])
        self.assertEqual(flat["note"], "no distinct foreground")
        close = solid((40, 20), (120, 120, 120))
        for x in range(5, 31):
            for y in range(5, 13):
                close.putpixel((x, y), (130, 130, 130, 255))
        self.assertFalse(look.contrast(close, (0, 0, 40, 20))["pass"])

    def test_grid_draws_the_lines_and_zoom_keeps_exact_pixels(self):
        grid = look.grid_overlay(Image.new("RGB", (100, 100), (0, 0, 0)), step=50)
        self.assertEqual(grid.size, (100, 100))
        self.assertNotEqual(grid.getpixel((50, 80)), (0, 0, 0))
        self.assertEqual(grid.getpixel((80, 80)), (0, 0, 0))
        im = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        im.putpixel((1, 1), (255, 0, 0, 255))
        quiet = look.zoom(im, (1, 1, 2, 2), 4, label=False)
        self.assertEqual(quiet.size, (4, 4))
        self.assertEqual(quiet.mode, "RGB")
        self.assertTrue(all(quiet.getpixel((x, y)) == (255, 0, 0) for x in range(4) for y in range(4)))
        labelled = look.zoom(im, (1, 1, 2, 2), 4, label=True)
        self.assertEqual(labelled.size, (4, 4))
        self.assertEqual(labelled.mode, "RGB")


if __name__ == "__main__":
    unittest.main()
