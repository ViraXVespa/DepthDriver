"""The pose-frame ask keeps the ground plain (issue #3091)."""
import unittest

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
        self.assertEqual(poseframes.plain_negative(avoid), avoid)
