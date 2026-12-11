"""Figure keying (issue #1110): the keyer proven on the failure
shapes it exists for, transcribed as drawn fixtures — a black coat
on a near-black plum ground whose pixels sit inside the ground's
keying distance (the production fragment: coat, trousers and boots
dropped, 46% of the figure, invisible to every numeric check that
ran), a held prop resting on the set dressing it shares a colour
with, and a deliberately fragmented extraction the completeness
read must fail. A check that has never been seen failing on the
defect it names is unproven, so every case here has its broken
twin beside it.
"""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import figurekey, key

PLUM = (24, 6, 22)          # the strike key's ground
COAT = (10, 8, 10)          # near-black, low saturation: within the ground's distance
SKIN = (210, 180, 150)
STEEL = (140, 145, 155)     # low saturation, mid value: the anvil class
GOLD = (212, 175, 55)
GROUND2 = (30, 30, 34)

# the coat's separating spec: low saturation AND low value — the plum
# ground is dark too, but saturated, so the two split on saturation
COAT_SPEC = {"sat": [0, 0.35], "val": [0, 0.12]}

# steel has no class of its own in the colour idiom; production's read
# of it was low saturation, mid value — the window says the same
STEEL_SPEC = {"sat": [0, 0.25], "val": [0.4, 0.8]}


def strike_figure(size=240):
    """A coated figure on the plum ground: skin head, black coat,
    black trousers and boots — the lower two thirds wear colours
    inside the ground's Manhattan distance (55)."""
    im = Image.new("RGB", (size, size), PLUM)
    d = ImageDraw.Draw(im)
    d.ellipse([100, 18, 140, 58], fill=SKIN)                 # head
    d.rectangle([88, 58, 152, 140], fill=COAT)               # coat
    d.rectangle([96, 140, 116, 210], fill=COAT)              # trousers
    d.rectangle([124, 140, 144, 210], fill=COAT)
    d.rectangle([92, 210, 120, 222], fill=COAT)              # boots
    d.rectangle([120, 210, 148, 222], fill=COAT)
    return im


class KeyFigureTests(unittest.TestCase):
    def test_flat_route_fragments_the_coat(self):
        """The baseline this step replaces: the flat distance keyer
        keeps the skin and eats the coat's interior."""
        im = strike_figure()
        out, _ = key.key_simple(im, PLUM, tol=40.0, soft=40.0)
        alpha = np.asarray(out)[:, :, 3] >= 128
        coat = figurekey.protect_mask(im, COAT_SPEC)
        kept = float((alpha & coat).sum()) / float(coat.sum())
        self.assertLess(kept, 0.6, "the flat keyer should lose most of the coat")

    def test_protected_keying_extracts_the_whole_figure(self):
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertEqual(stats["completeness"]["measurements"]["protected_coverage"], 1.0)
        self.assertEqual(stats["dropped_components"], [])
        lm = stats["completeness"]["measurements"]["landmarks"]
        self.assertEqual(lm["crown"], 18)
        self.assertEqual(lm["sole"], 222)
        self.assertEqual(sprite.size, (152 - 88 + 1, 222 - 18 + 1))

    def test_stray_mass_is_dropped_and_reported(self):
        im = strike_figure()
        d = ImageDraw.Draw(im)
        d.rectangle([10, 10, 22, 22], fill=SKIN)             # a floater, not the figure
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"], stats["message"])
        self.assertEqual(len(stats["dropped_components"]), 1)
        self.assertEqual(stats["dropped_components"][0]["px"], 13 * 13)

    def test_protecting_the_ground_itself_fails_loudly(self):
        """A spec that matches the ground colour protects the ground
        everywhere (the markergate black class covers the plum
        ground's value): the extraction must refuse, not return the
        whole frame wearing a pass."""
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, "black")
        self.assertFalse(stats["ok"])
        self.assertTrue(stats["ground_protected"])
        self.assertIn("itself matches the protected spec", stats["message"])

    def test_completeness_read_fails_a_fragment(self):
        """The #42c lesson as a test: take the whole extraction, cut
        everything below the hip away, and the read must fail —
        naming the lost protected rows — where a bare pixel count
        would have passed it."""
        im = strike_figure()
        sprite, stats = figurekey.key_figure(im, PLUM, COAT_SPEC)
        self.assertTrue(stats["ok"])
        frag = Image.new("RGBA", im.size, (0, 0, 0, 0))
        full = Image.new("RGBA", im.size, (0, 0, 0, 0))
        box = stats["box"]
        full.paste(sprite, (box[0], box[1]), sprite)
        frag.paste(full.crop((0, 0, im.size[0], 140)))       # coat top only
        check = figurekey.check_extraction(im, frag, COAT_SPEC)
        self.assertFalse(check["ok"])
        joined = " ".join(check["problems"])
        self.assertIn("lower part is missing", joined)
        self.assertLess(check["measurements"]["protected_coverage"], 0.98)

    def test_completeness_read_fails_a_squat_silhouette(self):
        """No protected colours declared: the landmark leg alone
        must still refuse a silhouette with no legs."""
        im = Image.new("RGB", (120, 120), PLUM)
        d = ImageDraw.Draw(im)
        d.rectangle([30, 10, 90, 60], fill=SKIN)             # a bust, no legs
        sprite = Image.new("RGBA", (120, 120), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sprite)
        sd.rectangle([30, 10, 90, 60], fill=SKIN + (255,))
        check = figurekey.check_extraction(im, sprite)
        self.assertFalse(check["ok"])
        self.assertIn("segment", " ".join(check["problems"]))


class PaintOutTests(unittest.TestCase):
    def scene(self):
        """A steel block on the floor (set dressing), a steel hammer
        head resting on it (one component with the block — same
        colour touching itself), and a gold prop standing apart."""
        im = Image.new("RGB", (240, 240), GROUND2)
        d = ImageDraw.Draw(im)
        d.rectangle([60, 170, 200, 230], fill=STEEL)         # the block
        d.rectangle([110, 130, 160, 172], fill=STEEL)        # the hammer head, resting on it
        d.rectangle([15, 180, 45, 225], fill=GOLD)           # a held prop, apart
        return im

    def test_tabletop_rule_saves_the_resting_prop(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=100, min_h=40,
                                         grounded=0.9, keep_above_surface=True)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[150, 135]), STEEL, "the hammer head survives")
        self.assertEqual(tuple(arr[210, 130]), GROUND2, "the block is painted out")
        comp = stats["components"][0]
        self.assertEqual(comp["action"], "painted")
        self.assertGreater(comp["restored_px"], 0)
        self.assertEqual(comp["surface_row"], 170)

    def test_without_the_rule_the_prop_is_swallowed(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=100, min_h=40, grounded=0.9)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[150, 135]), GROUND2, "head painted with the block")

    def test_keep_colours_are_never_painted(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, [STEEL_SPEC, "gold"], keep="gold",
                                         min_w=20, min_h=20)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[200, 30]), GOLD, "the gold prop is kept")
        kept = [c for c in stats["components"] if c["action"] == "kept"]
        self.assertTrue(any("keep colours cover" in c["reason"] for c in kept))

    def test_size_gates_keep_small_masses(self):
        im = self.scene()
        out, stats = figurekey.paint_out(im, STEEL_SPEC, min_w=500, min_h=500)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[210, 130]), STEEL, "under the gates: untouched")
        self.assertEqual(stats["painted_px"], 0)


class CompositeBackTests(unittest.TestCase):
    def test_only_the_silhouette_comes_from_the_edit(self):
        src = Image.new("RGB", (120, 120), (40, 40, 90))
        d = ImageDraw.Draw(src)
        d.rectangle([45, 30, 75, 110], fill=COAT)            # the figure, in the source
        ed = src.copy()
        e = ImageDraw.Draw(ed)
        e.rectangle([20, 20, 100, 115], fill=(200, 60, 60))  # the repaint: wrong bg…
        e.rectangle([48, 28, 72, 110], fill=COAT)            # …and the figure redrawn, shifted
        out, stats = figurekey.composite_back(src, ed, (20, 20, 100, 115), COAT_SPEC)
        arr = np.asarray(out)
        self.assertEqual(tuple(arr[60, 60]), COAT)           # the edit's figure kept
        self.assertEqual(tuple(arr[60, 30]), (40, 40, 90),   # the box's bg restored…
                         )
        self.assertEqual(tuple(arr[60, 90]), (40, 40, 90))
        self.assertGreater(stats["restored_px"], stats["kept_px"])


if __name__ == "__main__":
    unittest.main()
