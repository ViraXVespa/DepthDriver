"""Matched views from a recipe and the 2x2 turnaround sheet (drivers/views.py)."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver import yamlio
from depthdriver.config.schema import validate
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

    def test_missing_prompt_and_negative_stay_empty(self):
        # Issue #1881: a recipe without the optional prompt/negative keys
        # must not send the word "None" to the generator, and an explicit
        # seed of 0 (the caller's or the view's own) is a real seed.
        rows = V.view_rows({"views": {"front": {"prompt": "front view"}}})
        self.assertEqual(rows[0]["prompt"], "front view")
        self.assertEqual(rows[0]["negative"], "")
        rows = V.view_rows({"prompt": "a hero", "views": {"front": {"prompt": "f", "seed": 0}}})
        self.assertEqual(rows[0]["seed"], 0)
        self.assertEqual(rows[0]["negative"], "")
        rows = V.view_rows(RECIPE, seeds={"front": 0})
        self.assertEqual({r["slot"]: r for r in rows}["front"]["seed"], 0)

    def test_five_set_rows(self):
        # Issue #925: the five-view set adds the three-quarter slot after
        # the front; it composes like any other view (own words first,
        # replace and negative rules apply) and carries its own seed.
        recipe = {"prompt": "A round robot. A glowing chest.", "negative": "blurry",
                  "view_set": "five",
                  "views": {"front": {"prompt": "Front view."},
                            "three-quarter": {"prompt": "Three-quarter view.",
                                              "replace": {"A glowing chest.": "The chest catches the light."}},
                            "left": {"prompt": "Side view."},
                            "right": {"prompt": "Other side view."},
                            "back": {"prompt": "Back view.", "seed": 7}}}
        rows = V.view_rows(recipe)
        self.assertEqual([r["slot"] for r in rows],
                         ["front", "three-quarter", "left", "right", "back"])
        by_slot = {r["slot"]: r for r in rows}
        self.assertTrue(by_slot["three-quarter"]["prompt"].startswith("Three-quarter view."))
        self.assertIn("The chest catches the light.", by_slot["three-quarter"]["prompt"])
        self.assertEqual(by_slot["three-quarter"]["seed"], 26)
        self.assertEqual(by_slot["back"]["seed"], 7)
        self.assertEqual(V.view_rows(recipe, seeds={"three-quarter": 99})[1]["seed"], 99)

    def test_three_quarter_needs_the_five_set(self):
        # Under the default four set the slot is refused, with the way
        # out named — the option is the recipe's to take, not a mandate.
        recipe = {"prompt": "A round robot.",
                  "views": {"front": {"prompt": "Front view."},
                            "three-quarter": {"prompt": "Three-quarter view."}}}
        with self.assertRaises(ValueError) as caught:
            V.view_rows(recipe)
        self.assertIn("five", str(caught.exception))
        self.assertIn("view_set", str(caught.exception))

    def test_unknown_view_set_refused(self):
        recipe = {"prompt": "A round robot.", "view_set": "six",
                  "views": {"front": {"prompt": "Front view."}}}
        with self.assertRaises(ValueError):
            V.view_rows(recipe)

    def test_view_set_round_trips_through_a_recipe_file(self):
        # The option lives in the recipe file: it survives the YAML
        # round trip the loader reads, validates against the recipe
        # schema, and a set the schema does not know is refused there.
        recipe = {"schema": "dd.recipe/1", "prompt": "A round robot.",
                  "view_set": "five",
                  "views": {"front": {"prompt": "Front view."},
                            "three-quarter": {"prompt": "Three-quarter view."}}}
        self.assertEqual(validate(recipe, "recipe", "round-trip"), [])
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "body.yaml"
            path.write_text(yamlio.dumps(recipe), encoding="utf-8")
            loaded = yamlio.load(path)
        self.assertEqual(loaded["view_set"], "five")
        self.assertEqual([r["slot"] for r in V.view_rows(loaded)],
                         ["front", "three-quarter"])
        bad = dict(recipe, view_set="six")
        self.assertTrue(validate(bad, "recipe", "round-trip"))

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
