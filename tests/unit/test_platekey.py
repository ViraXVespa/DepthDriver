"""The plate keying pass (issue #3081): a plate cropped from a cast
sheet stands keyed clean at registration — no white wedge between
the figure's legs, no crop bar, no edge halo — the way a plate
generated on a saturated ground stands. The pass is judged on the
sheet crop's own shape: a white ground the composite-time keyer
cannot key (it is not saturated), furniture the figure keyer's
keep rule holds (a thin bar clears its floor, and the closing
seals the wedge's mouth), and white the figure itself wears (a
shirt is figure, a wedge is ground, and only the border tells
them apart)."""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.imaging import platekey

BAR = (22, 20, 57)
MAGENTA = (255, 0, 255)


def sheet_crop(fused_bar: bool = False) -> Image.Image:
    """A tight crop from a white cast sheet: one continuous inked
    figure — head, torso in a white shirt, two legs with the sheet's
    white between them, two shoes with white between them at the
    bottom edge — and the sheet's rule bar above the head, standing
    off it (the crop caught a strip of ground under the rule) or
    fused to the frame's top edge (the crop was cut tight)."""
    im = Image.new("RGB", (120, 220), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    top = 0 if fused_bar else 2
    dr.rectangle([0, top, 119, top + 3], fill=BAR)
    head_top = 4 if fused_bar else 14
    dr.ellipse([45, head_top, 75, head_top + 34], fill=(240, 200, 160))
    dr.rectangle([38, head_top + 30, 82, 110], outline=(40, 60, 160), width=5)
    dr.rectangle([43, head_top + 35, 77, 105], fill=(255, 255, 255))
    dr.rectangle([40, 108, 56, 196], fill=(40, 60, 160))
    dr.rectangle([64, 108, 80, 196], fill=(40, 60, 160))
    dr.rectangle([38, 194, 57, 214], fill=(20, 20, 20))
    dr.rectangle([63, 194, 82, 214], fill=(20, 20, 20))
    return im


def opaque_colours(im: Image.Image) -> np.ndarray:
    a = np.asarray(im.convert("RGBA")).astype(int)
    return a[a[..., 3] > 0][:, :3]


class PlateKey(unittest.TestCase):

    def test_a_sheet_crop_keys_clean(self):
        out, account = platekey.key_plate(sheet_crop())
        self.assertEqual(account["form"], "keyed")
        self.assertTrue(account["changed"])
        colours = opaque_colours(out)
        bar = (np.abs(colours - np.array(BAR)).sum(axis=1) < 30)
        self.assertEqual(int(bar.sum()), 0, "the crop bar stands in the plate")
        self.assertTrue(account["dropped"], "the bar is not named in the account")
        # The wedge: the point between the legs reads as the cleared
        # ground (magenta), not as standing white.
        box, margin = account["box"], account["margin"]
        a = np.asarray(out)
        wedge = a[150 - box[1] + margin, 60 - box[0] + margin]
        self.assertEqual(tuple(wedge[:3]), MAGENTA)
        self.assertEqual(int(wedge[3]), 255)
        # The shirt: enclosed white is the figure's own, standing.
        shirt = a[78 - box[1] + margin, 60 - box[0] + margin]
        self.assertEqual(tuple(shirt[:3]), (255, 255, 255))
        self.assertEqual(int(shirt[3]), 255)
        self.assertGreater(account["ground_cleared_in_figure_span_px"], 0)

    def test_a_bar_fused_to_the_frame_edge_is_a_crop_seam(self):
        out, account = platekey.key_plate(sheet_crop(fused_bar=True))
        self.assertEqual(account["form"], "keyed")
        self.assertTrue(account["crop_seams"], "the fused bar is not named a seam")
        colours = opaque_colours(out)
        bar = (np.abs(colours - np.array(BAR)).sum(axis=1) < 30)
        self.assertEqual(int(bar.sum()), 0)

    def test_a_saturated_ground_plate_stands_as_filed(self):
        im = Image.new("RGB", (100, 160), MAGENTA)
        dr = ImageDraw.Draw(im)
        dr.ellipse([35, 10, 65, 40], fill=(240, 200, 160))
        dr.rectangle([30, 40, 70, 100], fill=(40, 60, 160))
        dr.rectangle([34, 100, 47, 140], fill=(40, 60, 160))
        dr.rectangle([53, 100, 66, 140], fill=(40, 60, 160))
        out, account = platekey.key_plate(im)
        self.assertEqual(account["form"], "clean")
        self.assertFalse(account["changed"])
        self.assertTrue(np.array_equal(np.asarray(out.convert("RGB")),
                                       np.asarray(im)))

    def test_a_picture_with_no_flat_ground_stands_unkeyed(self):
        px = np.zeros((100, 100, 3), dtype=np.uint8)
        for y in range(100):
            px[y, :, :] = (100 + y, 150 + y // 2, 220) if y < 60 else (80, 140 + y - 60, 60)
        im = Image.fromarray(px)
        ImageDraw.Draw(im).rectangle([30, 35, 70, 65], fill=(200, 60, 40))
        out, account = platekey.key_plate(im)
        self.assertEqual(account["form"], "unkeyed")
        self.assertFalse(account["changed"])
        self.assertIs(out, im)

    def test_an_alpha_plate_is_audited_for_detached_masses(self):
        im = Image.new("RGBA", (80, 120), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.ellipse([25, 10, 55, 40], fill=(240, 200, 160, 255))
        dr.rectangle([20, 40, 60, 110], fill=(40, 60, 160, 255))
        dr.rectangle([66, 90, 76, 100], fill=BAR + (255,))  # a stray blob
        out, account = platekey.key_plate(im)
        self.assertEqual(account["form"], "audited")
        self.assertTrue(account["changed"])
        self.assertEqual(len(account["dropped"]), 1)
        a = np.asarray(out)
        self.assertEqual(int((a[90:101, 66:77, 3] > 0).sum()), 0)

    def test_a_hand_keyed_plates_own_keying_stands(self):
        # The audit drops what is detached; what the filer's keying
        # joined to the figure — here an enclosed white shirt read as
        # figure — is the filer's standing, not the pass's to undo.
        im = Image.new("RGBA", (80, 120), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        dr.rectangle([20, 10, 60, 110], outline=(40, 60, 160, 255), width=4)
        dr.rectangle([24, 14, 56, 60], fill=(255, 255, 255, 255))
        out, account = platekey.key_plate(im)
        self.assertEqual(account["form"], "audited")
        self.assertFalse(account["changed"])
        self.assertIs(out, im)


if __name__ == "__main__":
    unittest.main()
