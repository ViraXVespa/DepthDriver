"""Dedicated tests for the mask helpers and the keep-interior shrink.

``_mask.py`` is pure (OpenCV optional). ``_band.py`` needs OpenCV and is
skipped without it. Geometry is asserted; band widths are not pinned to
floats (issue #953).
"""
import unittest

import numpy as np
from PIL import Image

from depthdriver.imaging import HAVE_CV2
from depthdriver.imaging import _band, _mask

needs_cv = unittest.skipUnless(HAVE_CV2, "OpenCV extra not installed")


def _bool(*rows):
    return np.array(rows, dtype=bool)


class MaskGeometry(unittest.TestCase):
    def test_dilate_radius_zero_is_a_bool_copy(self):
        mask = _bool([0, 1, 0], [0, 0, 0])
        for radius in (0, -2):
            got = _mask.dilate(mask, radius)
            self.assertEqual(got.dtype, np.dtype(bool))
            self.assertTrue(np.array_equal(got, mask))

    def test_dilate_one_pixel_by_one_is_a_square(self):
        mask = np.zeros((5, 5), dtype=bool)
        mask[2, 2] = True
        got = _mask.dilate(mask, 1)
        self.assertTrue(got[1:4, 1:4].all())
        self.assertEqual(int(got.sum()), 9)
        self.assertFalse(got[0].any())
        self.assertFalse(got[:, 0].any())

    def test_erode_radius_zero_is_a_bool_copy(self):
        mask = _bool([0, 1, 1], [0, 1, 0])
        got = _mask.erode(mask, 0)
        self.assertEqual(got.dtype, np.dtype(bool))
        self.assertTrue(np.array_equal(got, mask))

    def test_erode_one_of_a_block_leaves_the_centre(self):
        mask = np.zeros((5, 5), dtype=bool)
        mask[1:4, 1:4] = True
        got = _mask.erode(mask, 1)
        self.assertTrue(got[2, 2])
        self.assertEqual(int(got.sum()), 1)
        speck = np.zeros((5, 5), dtype=bool)
        speck[2, 2] = True
        self.assertFalse(_mask.erode(speck, 1).any())

    def test_components_count_area_and_border_touch(self):
        empty = np.zeros((3, 3), dtype=bool)
        count, labels, areas, touch = _mask.components(empty)
        self.assertEqual(count, 0)
        self.assertEqual(labels.shape, (3, 3))
        self.assertEqual(labels.dtype, np.dtype(np.int32))
        self.assertEqual(touch, set())

        apart = np.zeros((5, 5), dtype=bool)
        apart[0, 0] = True
        apart[4, 4] = True
        count, _labels, areas, touch = _mask.components(apart)
        self.assertEqual(count, 2)
        self.assertEqual(sorted(areas[1:]), [1, 1])
        self.assertEqual(len(touch), 2)

        diagonal = np.zeros((4, 4), dtype=bool)
        diagonal[1, 1] = True
        diagonal[2, 2] = True
        count, _labels, areas, touch = _mask.components(diagonal)
        self.assertEqual(count, 1)
        self.assertEqual(max(areas), 2)
        self.assertEqual(touch, set())

        island = np.zeros((5, 5), dtype=bool)
        island[0, 2] = True
        island[2, 2] = True
        count, _labels, areas, touch = _mask.components(island)
        self.assertEqual(count, 2)
        self.assertEqual(len(touch), 1)
        self.assertEqual(sorted(areas[1:]), [1, 1])

    def test_flood_border_keeps_only_the_border_component(self):
        mask = np.zeros((5, 5), dtype=bool)
        mask[0, 0] = True
        mask[1, 1] = True
        mask[3, 3] = True
        got = _mask.flood_border(mask)
        self.assertEqual(got.dtype, np.dtype(bool))
        self.assertTrue(got[0, 0])
        self.assertTrue(got[1, 1])
        self.assertFalse(got[3, 3])
        self.assertFalse(_mask.flood_border(np.zeros((3, 3), dtype=bool)).any())

    def test_region_boxes_are_biggest_first_and_can_merge(self):
        self.assertEqual(_mask.region_boxes(np.zeros((4, 4), dtype=bool)), [])
        one = np.zeros((6, 6), dtype=bool)
        one[3, 2] = True
        self.assertEqual(_mask.region_boxes(one, merge=0), [(2, 3, 3, 4)])

        mask = np.zeros((10, 10), dtype=bool)
        mask[0:2, 0:2] = True
        mask[5, 5] = True
        mask[8:10, 7:10] = True
        boxes = _mask.region_boxes(mask, merge=0)
        self.assertEqual(boxes[0], (7, 8, 10, 10))
        self.assertIn((0, 0, 2, 2), boxes)
        self.assertIn((5, 5, 6, 6), boxes)
        self.assertEqual(len(_mask.region_boxes(mask, merge=0, min_area=4)), 2)
        self.assertEqual(_mask.region_boxes(mask, merge=0, limit=1), [(7, 8, 10, 10)])

        pair = np.zeros((10, 10), dtype=bool)
        pair[2, 2] = True
        pair[2, 6] = True
        self.assertEqual(len(_mask.region_boxes(pair, merge=0)), 2)
        self.assertEqual(len(_mask.region_boxes(pair, merge=1)), 2)
        self.assertEqual(_mask.region_boxes(pair, merge=2), [(2, 2, 7, 3)])

    def test_foreground_mask_uses_alpha_then_colours(self):
        arr = np.zeros((2, 2, 4), dtype=np.uint8)
        arr[0, 0] = (10, 20, 30, 255)
        arr[0, 1] = (10, 20, 30, 10)
        arr[1, 0] = (255, 0, 0, 200)
        arr[1, 1] = (0, 0, 0, 128)
        got = _mask.foreground_mask(arr)
        self.assertTrue(got[0, 0] and got[1, 0] and got[1, 1])
        self.assertFalse(got[0, 1])
        strict = _mask.foreground_mask(arr, alpha_min=129)
        self.assertFalse(strict[1, 1])
        self.assertTrue(strict[0, 0])

        plate = np.zeros((2, 2, 4), dtype=np.uint8)
        plate[:, :, 3] = 255
        plate[0, 0, :3] = (100, 100, 100)
        plate[0, 1, :3] = (102, 100, 100)
        plate[1, 0, :3] = (110, 100, 100)
        plate[1, 1, :3] = (0, 255, 0)
        keyed = _mask.foreground_mask(plate, tol=2, bg=(100, 100, 100))
        self.assertFalse(keyed[0, 0] or keyed[0, 1])
        self.assertTrue(keyed[1, 0] and keyed[1, 1])
        only = _mask.foreground_mask(plate, tol=2, fg=(0, 255, 0))
        self.assertTrue(only[1, 1])
        self.assertFalse(only[0, 0] or only[1, 0])

        rgb = np.zeros((1, 2, 3), dtype=np.uint8)
        rgb[0, 1] = (9, 9, 9)
        self.assertTrue(_mask.foreground_mask(rgb).all())

    def test_runs_of_are_inclusive(self):
        self.assertEqual(_mask.runs_of(np.array([0, 0, 1, 1, 0, 1])), [(2, 3), (5, 5)])
        self.assertEqual(_mask.runs_of(np.array([1, 1, 1])), [(0, 2)])
        self.assertEqual(_mask.runs_of(np.array([0, 0])), [])
        self.assertEqual(_mask.runs_of(np.array([1, 0, 1])), [(0, 0), (2, 2)])


@needs_cv
class KeepInterior(unittest.TestCase):
    def test_band_constants_are_the_documented_walk(self):
        self.assertEqual((_band.BASE, _band.STEP, _band.MAXW), (2, 6.0, 24))

    def test_a_flat_rect_keeps_its_centre_and_drops_the_rim(self):
        alpha = np.zeros((32, 32), np.uint8)
        alpha[4:28, 4:28] = 255
        rgb = np.zeros((32, 32, 3), np.uint8)
        rgb[4:28, 4:28] = (180, 40, 40)
        interior, band = _band.band_info(alpha, rgb)
        self.assertEqual(interior.shape, alpha.shape)
        self.assertEqual(band.shape, alpha.shape)
        self.assertEqual(interior.dtype, np.dtype(bool))
        self.assertFalse((interior & (alpha != 255)).any())
        self.assertTrue(interior[16, 16])
        self.assertFalse(interior[4, 16])
        self.assertEqual(float(band[0, 0]), 0.0)
        self.assertGreater(float(band[16, 16]), 0.0)

    def test_no_opaque_pixels_means_no_interior(self):
        alpha = np.zeros((8, 8), np.uint8)
        rgb = np.zeros((8, 8, 3), np.uint8)
        interior, band = _band.band_info(alpha, rgb)
        self.assertFalse(interior.any())
        self.assertEqual(float(band.max()), 0.0)
        alpha[4, 4] = 255
        interior, _band_widths = _band.band_info(alpha, rgb)
        self.assertFalse(interior.any())

    def test_shrink_returns_the_asked_size_and_keeps_interior_pixels(self):
        # A fully opaque canvas has no zero for the distance transform, so the
        # band collapses. A checker on a transparent margin is the real shape:
        # the area average goes purple, and the interior must stay a source pixel.
        arr = np.zeros((64, 64, 4), np.uint8)
        arr[16:48, 16:48, 3] = 255
        block = arr[16:48, 16:48]
        block[0::2, 0::2, 0] = 255
        block[1::2, 1::2, 0] = 255
        block[0::2, 1::2, 2] = 255
        block[1::2, 0::2, 2] = 255
        image = Image.fromarray(arr, "RGBA")

        def box_down(im, size):
            return im.resize(size, Image.Resampling.BOX)

        out = _band.shrink_keep_interior(image, (32, 32), box_down)
        self.assertEqual(out.size, (32, 32))
        self.assertEqual(out.mode, "RGBA")
        got = np.asarray(out)
        boxed = np.asarray(box_down(image, (32, 32)))
        centre = got[16, 16]
        self.assertEqual(int(centre[3]), 255)
        self.assertIn(int(centre[0]), (0, 255))
        self.assertIn(int(centre[2]), (0, 255))
        self.assertNotEqual(int(centre[0]), int(centre[2]))
        self.assertGreater(int(boxed[16, 16, 0]), 40)
        self.assertLess(int(boxed[16, 16, 0]), 200)
        self.assertNotEqual(int(centre[0]), int(boxed[16, 16, 0]))


if __name__ == "__main__":
    unittest.main()
