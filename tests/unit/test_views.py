"""Matched views from a recipe and the 2x2 turnaround sheet (drivers/views.py)."""
import unittest

from PIL import Image

from depthdriver.drivers import views as V

RECIPE = {"prompt": "A round robot. A glowing chest.", "negative": "extra arms, pointing pose, blurry",
          "views": {"front": {"prompt": "Front view."},
                    "left": {"prompt": "Side view.", "negative_drop": ["pointing pose"], "negative_add": ["stick arm"], "pose": "Arms out."},
                    "back": {"prompt": "Back view.", "replace": {"A glowing chest.": "The chest is hidden."}, "seed": 7}},
          "sheet": {"cells": {"front": "Top-left cell, the front.", "back": "Top-right cell, the back."},
                    "pictures": {"front": "the clothed front"}, "redraw": "Redraw each view."}}


class Views(unittest.TestCase):
    def test_rows(self):
        rows = {r["slot"]: r for r in V.view_rows(RECIPE)}
        self.assertEqual(list(rows), ["front", "left", "back"])
        self.assertTrue(rows["front"]["prompt"].startswith("Front view. A round robot."))
        self.assertIn("The chest is hidden.", rows["back"]["prompt"])
        self.assertNotIn("glowing", rows["back"]["prompt"])
        self.assertEqual(rows["left"]["negative"], "extra arms, blurry, stick arm")
        self.assertEqual(rows["back"]["seed"], 7)
        self.assertEqual(rows["front"]["seed"], 21)
        with self.assertRaises(ValueError):
            V.view_rows({"views": {"top": {"prompt": "x"}}})
        with self.assertRaises(ValueError):
            V.view_rows({})

    def test_sheet(self):
        self.assertEqual(V.sheet_box("right", 1024), (512, 512, 1024, 1024))
        im = Image.new("RGB", (64, 64))
        im.paste((255, 0, 0), (32, 0, 64, 32))
        cells = V.split_sheet(im)
        self.assertEqual(cells["back"].getpixel((0, 0)), (255, 0, 0))
        text = V.sheet_prompt(RECIPE, 1)
        self.assertIn("Top-right cell, the back.", text)
        self.assertIn("Picture 1 is the clothed front.", text)
        self.assertIn("Redraw each view.", text)
        with self.assertRaises(ValueError):
            V.sheet_prompt(RECIPE, 5)


if __name__ == "__main__":
    unittest.main()
