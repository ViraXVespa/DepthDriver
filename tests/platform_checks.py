"""Checks only the platform sweep runs (design/platform_cases.yaml).

Each class asks whether one platform-shaped behaviour works on the
machine running it. The unit selection does not load this module.
"""
import os
import unittest

from depthdriver.glyphs import _font
from depthdriver.smoke.watch import _process_start


class GlyphFont(unittest.TestCase):
    def test_glyph_text_is_drawn_at_its_size(self):
        self.assertEqual(getattr(_font(120, True), "size", None), 120)


class WatchLock(unittest.TestCase):
    def test_the_watch_lock_reads_a_process_start(self):
        self.assertIsNotNone(_process_start(os.getpid()))
