"""The pose-frame ask keeps the ground plain (issue #3091)."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import poseframes


class PlainGroundAsk(unittest.TestCase):
    def test_a_plain_background_ask_gains_the_ground_sentence(self):
        asked = poseframes.plain_prompt("walking stride, plain background")
        self.assertIn("plain background", asked)
        self.assertIn(poseframes.PLAIN_GROUND, asked)

    def test_the_ground_sentence_is_not_repeated(self):
        once = poseframes.plain_prompt(poseframes.PLAIN_GROUND)
        self.assertEqual(once, poseframes.PLAIN_GROUND)
        self.assertEqual(poseframes.plain_prompt(once), once)

    def test_the_avoid_list_names_the_room(self):
        avoid = poseframes.plain_negative("blurry")
        self.assertTrue(avoid.startswith("blurry, "))
        self.assertIn("room", avoid)
        self.assertIn("columns", avoid)
        self.assertIn("scarf", avoid)
        self.assertEqual(poseframes.plain_negative(avoid), avoid)
        kept = poseframes.plain_negative(None, "a blue scarf and brown boots")
        self.assertNotIn("scarf", kept)
        self.assertIn("cape", kept)

    def test_the_mask_places_the_figure_on_plain_ground(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame = Image.new("RGB", (32, 32), (20, 80, 20))
            for x in range(10, 22):
                for y in range(6, 28):
                    frame.putpixel((x, y), (200, 40, 40))
            frame_path = root / "frame.png"
            frame.save(frame_path)
            mask = Image.new("L", (32, 32), 0)
            for x in range(10, 22):
                for y in range(6, 28):
                    mask.putpixel((x, y), 255)
            mask_path = root / "mask.png"
            mask.save(mask_path)
            out = poseframes.composite_plain(frame_path, mask_path, root / "plain.png")
            with Image.open(out) as placed:
                self.assertEqual(placed.getpixel((1, 1)), poseframes.PLAIN_RGB)
                self.assertEqual(placed.getpixel((16, 16)), (200, 40, 40))
