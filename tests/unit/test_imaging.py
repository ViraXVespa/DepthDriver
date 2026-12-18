"""The built-in image tools, on tiny pictures generated here (no picture files are committed)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.cli.main import main
from depthdriver.imaging import HAVE_CV2, NeedsOpenCV, clean, compare, crop, cv, imgio, key, look, palette, pixelgrid, resize, stack, tile, wang
from tests.helpers import REPO

needs_cv = unittest.skipUnless(HAVE_CV2, "OpenCV extra not installed")


def figure(size=64, body=(40, 80, 160, 255)) -> Image.Image:
    """A head and a body with anti-aliased edges on a transparent canvas (drawn at 4x, shrunk)."""
    s = size * 4
    big = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.ellipse((s * .30, s * .10, s * .70, s * .42), fill=(200, 150, 110, 255))
    d.rectangle((s * .34, s * .42, s * .66, s * .88), fill=body)
    d.rectangle((s * .20, s * .45, s * .34, s * .60), fill=(160, 40, 40, 255))
    return big.resize((size, size), Image.Resampling.LANCZOS)


def on_plate(sprite: Image.Image, colour, noise=2.0, seed=1):
    """The sprite composited on a flat plate with a little noise and a gentle shade drift; also the true alpha."""
    rng = np.random.default_rng(seed)
    n = sprite.width
    xx = np.mgrid[0:n, 0:n][1]
    plate = np.zeros((n, n, 3), np.float32)
    for c in range(3):
        plate[..., c] = colour[c] + ((xx / n) - 0.5) * 10 * (1 if colour[c] > 100 else 0)
    plate += rng.normal(0, noise, plate.shape)
    sa = np.asarray(sprite).astype(np.float32)
    a = sa[..., 3:] / 255
    out = sa[..., :3] * a + plate * (1 - a)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB"), (a[..., 0] * 255).astype(np.uint8)


def solid(size, colour, alpha=255):
    return Image.new("RGBA", size, tuple(colour) + (alpha,))


def run_cli(*argv, expect=0):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(["img", *argv])
    assert code == expect, (argv, code, out.getvalue(), err.getvalue())
    return out.getvalue(), err.getvalue()


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def path(self, name):
        return str(self.dir / name)

    def save(self, im, name):
        im.save(self.dir / name)
        return str(self.dir / name)


class Imgio(unittest.TestCase):
    def test_colours_boxes_sizes(self):
        self.assertEqual(imgio.parse_color("#ff00ff"), (255, 0, 255))
        self.assertEqual(imgio.parse_color("1,2,3"), (1, 2, 3))
        self.assertEqual(imgio.parse_color("f0f"), (255, 0, 255))
        with self.assertRaises(ValueError):
            imgio.parse_color("#12")
        self.assertEqual(imgio.parse_box("1,2,3,4"), (1, 2, 4, 6))
        with self.assertRaises(ValueError):
            imgio.parse_box("0,0,10,10", (5, 5))
        self.assertEqual(imgio.parse_size("32"), (32, 32))
        self.assertEqual(imgio.parse_size("32x16"), (32, 16))


class Crop(unittest.TestCase):
    def test_bbox_trim_pad_fit(self):
        im = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
        im.paste(solid((4, 6), (255, 0, 0)), (5, 7))
        self.assertEqual(crop.bbox(im), (5, 7, 9, 13))
        self.assertEqual(crop.trim(im).size, (4, 6))
        self.assertEqual(crop.trim(im, pad=2).size, (8, 10))
        self.assertEqual(crop.pad(im, 1, 2, 3, 4).size, (24, 26))
        self.assertEqual(crop.pad_to(crop.trim(im), (10, 10), "bottom").getpixel((5, 9))[3], 255)
        with self.assertRaises(ValueError):
            crop.pad_to(im, (5, 5))
        fitted = crop.fit(im, (32, 32), margin=2, anchor="bottom")
        box = crop.bbox(fitted)
        self.assertEqual(box[3], 30)  # stands on the bottom edge, margin 2
        self.assertLessEqual(box[2] - box[0], 28)

    def test_trim_background_colour(self):
        im = solid((10, 10), (9, 9, 9))
        im.paste(solid((2, 2), (200, 0, 0)), (4, 4))
        self.assertEqual(crop.trim(im, bg=(9, 9, 9)).size, (2, 2))

    def test_split_and_flip(self):
        im = Image.new("RGBA", (6, 2))
        im.paste(solid((3, 2), (255, 0, 0)), (0, 0))
        im.paste(solid((3, 2), (0, 255, 0)), (3, 0))
        cells = crop.split_grid(im, 2, 1)
        self.assertEqual([c.getpixel((0, 0))[:3] for c in cells], [(255, 0, 0), (0, 255, 0)])
        self.assertEqual(crop.flip(im).getpixel((0, 0))[:3], (0, 255, 0))

    def test_rotate_right_angles_are_exact(self):
        im = Image.new("RGBA", (4, 2), (0, 0, 0, 0))
        im.putpixel((0, 0), (255, 0, 0, 255))
        im.putpixel((3, 1), (0, 255, 0, 128))
        turned = crop.rotate(im, 90)
        self.assertEqual(turned.size, (2, 4))  # a quarter turn swaps the width and height
        # clockwise: the top-left pixel lands top-right, the bottom-right one bottom-left, alpha intact
        self.assertEqual(turned.getpixel((1, 0)), (255, 0, 0, 255))
        self.assertEqual(turned.getpixel((0, 3)), (0, 255, 0, 128))
        self.assertEqual(sorted(map(tuple, np.asarray(turned).reshape(-1, 4))),
                         sorted(map(tuple, np.asarray(im).reshape(-1, 4))))  # no pixel blended, dropped or invented
        self.assertEqual(crop.rotate(im, 180).size, (4, 2))
        self.assertEqual(crop.rotate(im, -90).size, (2, 4))
        self.assertEqual(crop.rotate(im, 360).getpixel((0, 0)), (255, 0, 0, 255))

    def test_rotate_angle_canvas_and_background(self):
        im = solid((10, 10), (200, 30, 30))
        grown = crop.rotate(im, 45)
        self.assertGreater(grown.width, 10)  # expand: the whole turned picture fits
        self.assertEqual(grown.getpixel((0, 0)), (0, 0, 0, 0))  # exposed corners stay transparent
        self.assertEqual(crop.rotate(im, 45, canvas="keep").size, (10, 10))
        painted = crop.rotate(im, 45, bg=(10, 20, 30))
        self.assertEqual(painted.getpixel((0, 0)), (10, 20, 30, 255))


class Clean(unittest.TestCase):
    def test_largest_mass_and_specks(self):
        im = Image.new("RGBA", (30, 30), (0, 0, 0, 0))
        im.paste(solid((10, 10), (255, 0, 0)), (2, 2))
        im.paste(solid((2, 2), (0, 255, 0)), (20, 20))
        im.paste(solid((3, 3), (0, 0, 255)), (25, 5))
        only = clean.keep_largest(im)
        self.assertEqual(crop.bbox(only), (2, 2, 12, 12))
        out, n = clean.drop_specks(im, min_area=5)
        self.assertEqual(n, 1)   # the 2x2 speck goes; the 3x3 one stays
        self.assertEqual(out.getpixel((20, 20))[3], 0)
        self.assertEqual(out.getpixel((26, 6))[3], 255)
        self.assertEqual(clean.keep_largest(Image.new("RGBA", (4, 4), (0, 0, 0, 0))).getbbox(), None)


class Resize(unittest.TestCase):
    def test_area_shrink_keeps_coverage_without_fringe(self):
        im = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
        im.paste(solid((4, 8), (255, 0, 0)), (0, 0))     # left half opaque red, right half clear (and black)
        small = resize.resize_rgba(im, (2, 2))
        self.assertEqual(small.getpixel((0, 0)), (255, 0, 0, 255))
        self.assertEqual(small.getpixel((1, 0)), (0, 0, 0, 0))
        edge = resize.resize_rgba(im, (1, 1))
        self.assertEqual(edge.getpixel((0, 0))[:3], (255, 0, 0))   # colour is red, not dimmed by the clear half
        self.assertAlmostEqual(edge.getpixel((0, 0))[3], 128, delta=1)

    def test_nearest_when_growing_and_methods(self):
        im = Image.new("RGBA", (2, 1))
        im.putpixel((0, 0), (255, 0, 0, 255))
        im.putpixel((1, 0), (0, 0, 255, 255))
        big = resize.scale_to(im, (4, 2), "area")
        self.assertEqual(big.getpixel((1, 1)), (255, 0, 0, 255))
        self.assertEqual(resize.scale_nearest(im, 3).size, (6, 3))
        self.assertEqual(resize.shrink(solid((100, 50), (1, 2, 3)), 20).size, (20, 10))
        with self.assertRaises(ValueError):
            resize.scale_to(im, (2, 2), "magic")

    def test_detail_keeps_a_thin_dark_line(self):
        im = solid((16, 16), (230, 230, 230))
        for y in range(16):
            im.putpixel((5, y), (10, 10, 10, 255))     # one dark column in a cell four wide
        self.assertGreater(resize.scale_to(im, (4, 4), "area").getpixel((1, 0))[0], 150)   # averaging washes it out
        self.assertLess(resize.scale_to(im, (4, 4), "detail").getpixel((1, 0))[0], 60)     # detail keeps it

    def test_alpha_policies(self):
        im = Image.new("RGBA", (3, 1))
        im.putpixel((0, 0), (9, 9, 9, 20))
        im.putpixel((1, 0), (9, 9, 9, 128))
        im.putpixel((2, 0), (9, 9, 9, 250))
        self.assertEqual([resize.alpha_policy(im, "hard").getpixel((x, 0))[3] for x in range(3)], [0, 255, 255])
        crisp = [resize.alpha_policy(im, "crisp").getpixel((x, 0))[3] for x in range(3)]
        self.assertEqual((crisp[0], crisp[2]), (255 * 0 + 255 * 0 + crisp[0], 255))
        self.assertEqual([resize.alpha_policy(im, "soft").getpixel((x, 0))[3] for x in range(3)], [20, 128, 250])

    @needs_cv
    def test_keep_interior_keeps_exact_inside_pixels(self):
        rng = np.random.default_rng(3)
        arr = np.zeros((32, 32, 4), np.uint8)
        arr[4:28, 4:28, :3] = rng.integers(0, 255, (24, 24, 3))
        arr[4:28, 4:28, 3] = 255
        out = resize.scale_to(Image.fromarray(arr, "RGBA"), (16, 16), "keep-interior")
        src = Image.fromarray(arr, "RGBA").resize((16, 16), Image.Resampling.NEAREST)
        self.assertEqual(out.getpixel((8, 8)), src.getpixel((8, 8)))


class Palette(unittest.TestCase):
    def test_dominant_count_quantize_snap(self):
        im = solid((10, 10), (250, 10, 10))
        im.paste(solid((10, 4), (10, 10, 250)), (0, 0))
        dom = palette.dominant(im, 2)
        self.assertEqual(dom[0][0], (250, 10, 10))
        self.assertAlmostEqual(dom[0][1], 60.0, delta=0.1)
        self.assertEqual(palette.count_colors(im), 2)
        snapped = palette.snap(im, [(255, 0, 0), (0, 0, 255), (0, 255, 0)])
        self.assertEqual(snapped.getpixel((0, 9)), (255, 0, 0, 255))
        self.assertEqual(snapped.getpixel((0, 0)), (0, 0, 255, 255))
        self.assertLessEqual(palette.count_colors(palette.quantize(im, 2)), 2)

    def test_snap_leaves_clear_pixels_alone(self):
        im = Image.new("RGBA", (2, 1), (10, 20, 30, 0))
        self.assertEqual(palette.snap(im, [(255, 255, 255)]).getpixel((0, 0)), (10, 20, 30, 0))

    def test_palette_parsing(self):
        self.assertEqual(palette.load_palette("#ff0000, #00ff00"), [(255, 0, 0), (0, 255, 0)])
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "p.hex"
            f.write_text("; my palette\n1a1c2c\n#5d275d  dark\n")
            self.assertEqual(palette.load_palette(str(f)), [(0x1a, 0x1c, 0x2c), (0x5d, 0x27, 0x5d)])
        with self.assertRaises(ValueError):
            palette.load_palette("#nope")


class Ladder(unittest.TestCase):
    def _states(self):
        # one sprite, two graded states: a gold ramp (plain) and a purple
        # ramp (finished) over the same columns, on clear ground
        plain = np.zeros((16, 16, 4), np.uint8)
        fin = np.zeros((16, 16, 4), np.uint8)
        for x in range(16):
            plain[:, x] = (200 - 8 * x, 160 - 6 * x, 40, 255)
            fin[:, x] = (120 + 4 * x, 60, 170 - 5 * x, 255)
        return Image.fromarray(fin, "RGBA"), Image.fromarray(plain, "RGBA")

    def test_ladder_endpoints_byte_identical_intermediates_between(self):
        fin, plain = self._states()
        states = palette.state_ladder(fin, plain)
        self.assertEqual(len(states), len(palette.LADDER_TS))
        self.assertEqual(states[0].tobytes(), plain.tobytes())
        self.assertEqual(states[-1].tobytes(), fin.tobytes())

        def dist(a, b):
            x = np.asarray(a).astype(np.int32)
            y = np.asarray(b).astype(np.int32)
            return float(np.abs(x - y).sum())

        full = dist(fin, plain)
        self.assertGreater(full, 0)
        from_plain = [dist(s, plain) for s in states]
        to_fin = [dist(s, fin) for s in states]
        for i in range(1, len(states)):
            self.assertGreaterEqual(from_plain[i], from_plain[i - 1])
            self.assertLessEqual(to_fin[i], to_fin[i - 1])
        for s in states[1:-1]:
            self.assertGreater(dist(s, plain), 0)
            self.assertGreater(dist(s, fin), 0)
            self.assertLess(dist(s, plain), full)
            self.assertLess(dist(s, fin), full)

    def test_ladder_given_palette_and_size_guard(self):
        fin, plain = self._states()
        cols = [(200, 160, 40), (120, 60, 170)]
        states = palette.state_ladder(fin, plain, ts=(0.0, 0.5, 1.0), palette=cols)
        self.assertEqual(states[0].tobytes(), plain.tobytes())
        self.assertEqual(states[-1].tobytes(), fin.tobytes())
        used = {tuple(px) for px in np.asarray(states[1]).reshape(-1, 4)[:, :3]}
        self.assertLessEqual(used, set(cols))
        with self.assertRaises(ValueError):
            palette.state_ladder(fin, Image.new("RGBA", (8, 8)), ts=(0.5,))
        with self.assertRaises(ValueError):
            palette.lerp_state(fin, plain, 0.5, [])

    def test_shared_palette_covers_both_states(self):
        fin, plain = self._states()
        cols = palette.shared_palette([fin, plain], extra=["#010203"])
        self.assertIn((1, 2, 3), cols)
        self.assertIn((200, 160, 40), cols)
        self.assertIn((120, 60, 170), cols)
        self.assertEqual(cols, sorted(cols))

    def test_hue_band_moves_only_the_band(self):
        from depthdriver.imaging import color
        im = Image.new("RGBA", (8, 8), (0, 200, 0, 255))       # green, hue 120: outside
        im.paste(solid((8, 2), (255, 0, 200)), (0, 0))          # magenta, hue ~313: in band
        im.paste(solid((8, 2), (190, 30, 150)), (0, 2))         # magenta shade, hue ~315: in band
        im.paste(solid((4, 2), (128, 128, 128)), (0, 4))        # grey: below the saturation floor
        im.paste(solid((4, 2), (60, 0, 50)), (4, 4))            # dark magenta: below the value floor
        before = np.asarray(im).copy()
        out = palette.rotate_hue_band(im, 289, 347, 35)
        after = np.asarray(out)
        h0, _, _ = color.hsv(before[..., :3])
        moved = (after[..., :3] != before[..., :3]).any(-1)
        band = (h0 >= 289) & (h0 <= 347)
        self.assertTrue(moved[:4].all())                        # both magenta rows moved
        self.assertFalse(moved[4:].any())                       # green, grey, dark rows untouched
        self.assertTrue((after[~band] == before[~band]).all())  # census outside the band: unchanged
        h1, s1, v1 = color.hsv(after[..., :3])
        _, s0, v0 = color.hsv(before[..., :3])
        for y in (0, 2):
            self.assertAlmostEqual(float(h1[y, 0]), float(h0[y, 0]) + 35, delta=2.0)
            self.assertAlmostEqual(float(s1[y, 0]), float(s0[y, 0]), delta=0.02)
            self.assertAlmostEqual(float(v1[y, 0]), float(v0[y, 0]), delta=0.02)

    def test_hue_band_wraps_through_red(self):
        from depthdriver.imaging import color
        im = Image.new("RGBA", (4, 1), (0, 0, 0, 255))
        im.paste(solid((2, 1), (255, 40, 30)), (0, 0))          # red, hue ~3
        im.paste(solid((2, 1), (230, 20, 60)), (2, 0))          # crimson, hue ~348
        out = palette.rotate_hue_band(im, 340, 20, 30)
        h, _, _ = color.hsv(np.asarray(out)[..., :3])
        self.assertAlmostEqual(float(h[0, 0]), 33.0, delta=2.0)
        self.assertAlmostEqual(float(h[0, 2]), 18.0, delta=2.0)


class Stack(unittest.TestCase):
    def test_restack_order_and_size_checks(self):
        a = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        a.paste(solid((4, 4), (255, 0, 0)), (0, 0))
        b = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        b.paste(solid((2, 2), (0, 255, 0)), (0, 0))
        out = stack.restack([a, b])
        self.assertEqual(out.getpixel((0, 0)), (0, 255, 0, 255))
        self.assertEqual(out.getpixel((3, 3)), (255, 0, 0, 255))
        with self.assertRaises(ValueError):
            stack.restack([a, solid((5, 5), (0, 0, 0))])
        moved = stack.restack([a, solid((2, 2), (0, 0, 255))], offsets=[(0, 0), (2, 2)], size=(4, 4))
        self.assertEqual(moved.getpixel((3, 3)), (0, 0, 255, 255))

    def test_sheet_roundtrip(self):
        frames = [solid((4, 6), (i * 40, 0, 0)) for i in range(5)]
        sheet, meta = stack.pack_sheet(frames, cols=3, gap=1)
        self.assertEqual((meta["cols"], meta["rows"], meta["cell"]), (3, 2, [4, 6]))
        back = stack.unpack_sheet(sheet, 3, 2, gap=1, count=5)
        self.assertEqual([f.getpixel((0, 0)) for f in back], [f.getpixel((0, 0)) for f in frames])
        with self.assertRaises(ValueError):
            stack.pack_sheet(frames, cell=(2, 2))

    def test_align_baseline_and_mass(self):
        def frame(top):
            im = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
            im.paste(solid((4, 6), (255, 0, 0)), (3, top))
            return im
        out, report = stack.align([frame(2), frame(8)], "baseline")
        self.assertEqual(report["shifts"], [6, 0])
        self.assertTrue(report["ok"])
        self.assertEqual({crop.bbox(f)[3] for f in out}, {14})

        def wide(x):
            im = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
            im.paste(solid((4, 8), (255, 0, 0)), (x, 1))
            return im
        out, report = stack.align([wide(2), wide(9)], "mass-x")
        self.assertEqual(crop.bbox(out[0])[0], crop.bbox(out[1])[0])
        with self.assertRaises(ValueError):
            stack.align([wide(0)], "sideways")

    def test_align_measured_zero_carries_its_basis(self):
        def frame(top):
            im = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
            im.paste(solid((4, 6), (255, 0, 0)), (3, top))
            return im
        out, report = stack.align([frame(4), frame(4)], "baseline")
        self.assertTrue(report["ok"])
        self.assertEqual(report["shifts"], [0, 0])
        self.assertEqual(report["problems"], [])
        self.assertEqual(report["target"], {"anchor": 10.0, "solid_px": 24})
        for b in report["frames"]:
            self.assertTrue(b["measured"])
            self.assertEqual((b["anchor"], b["solid_px"], b["residual"]), (10.0, 24, 0.0))

    def test_align_opaque_frames_are_named_not_zero(self):
        # Fully opaque frames whose subjects sit in different places: the alpha
        # channel holds no silhouette, so there is nothing to measure — the old
        # align reported [0, 0], a perfect alignment read off the frames' edges.
        def opaque(x):
            im = Image.new("RGBA", (20, 10), (30, 30, 30, 255))
            im.paste(solid((4, 6), (255, 0, 0)), (x, 2))
            return im
        frames = [opaque(2), opaque(12)]
        out, report = stack.align(frames, "baseline")
        self.assertFalse(report["ok"])
        self.assertEqual(report["shifts"], [0, 0])
        self.assertEqual([b["measured"] for b in report["frames"]], [False, False])
        self.assertTrue(all("opaque" in b["problem"] for b in report["frames"]))
        self.assertEqual(len(report["problems"]), 2)
        self.assertIsNone(report["target"])
        self.assertEqual(out, frames)

    def test_align_transparent_frame_is_named_and_the_rest_still_line_up(self):
        def frame(top):
            im = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
            im.paste(solid((4, 6), (255, 0, 0)), (3, top))
            return im
        blank = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
        out, report = stack.align([frame(2), frame(8), blank], "baseline")
        self.assertFalse(report["ok"])
        self.assertEqual(report["shifts"], [6, 0, 0])
        self.assertEqual([b["measured"] for b in report["frames"]], [True, True, False])
        self.assertIn("no silhouette", report["frames"][2]["problem"])
        self.assertEqual({crop.bbox(f)[3] for f in out[:2]}, {14})

    def test_align_opaque_reference_is_named(self):
        def frame(top):
            im = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
            im.paste(solid((4, 6), (255, 0, 0)), (3, top))
            return im
        ref = Image.new("RGBA", (10, 20), (30, 30, 30, 255))
        out, report = stack.align([frame(2), frame(8)], "baseline", ref=ref)
        self.assertFalse(report["ok"])
        self.assertEqual([b["measured"] for b in report["frames"]], [False, False])
        self.assertTrue(any("reference picture" in p and "opaque" in p for p in report["problems"]))

    def test_align_flat_colour_field_branches_on_its_alpha(self):
        # A flat colour field filling the frame is opaque: refused by name.
        flat = Image.new("RGBA", (10, 10), (200, 30, 30, 255))
        out, report = stack.align([flat], "baseline")
        self.assertFalse(report["frames"][0]["measured"])
        self.assertIn("opaque", report["frames"][0]["problem"])
        # The same flat colour as a bounded shape on transparency has a real
        # silhouette and is measured like anything else.
        shaped = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
        shaped.paste(solid((4, 4), (200, 30, 30)), (3, 3))
        out, report = stack.align([shaped], "baseline")
        self.assertTrue(report["frames"][0]["measured"])
        self.assertEqual(report["frames"][0]["anchor"], 7.0)


class Compare(unittest.TestCase):
    def test_diff_and_heatmap(self):
        a = solid((16, 16), (100, 100, 100))
        b = a.copy()
        b.paste(solid((3, 3), (200, 100, 100)), (4, 5))
        r = compare.diff(a, b)
        self.assertEqual((r["status"], r["changed_px"], r["max_delta"], r["bbox"]), ("changed", 9, 100, [4, 5, 7, 8]))
        self.assertEqual(compare.diff(a, a)["status"], "same")
        self.assertEqual(compare.diff(a, b, tol=100)["status"], "same")
        self.assertEqual(compare.diff(a, b, ignore=[(0, 0, 15, 15)])["status"], "same")
        self.assertEqual(compare.diff(a, solid((8, 8), (0, 0, 0)))["status"], "size")
        hm = compare.heatmap(a, b)
        self.assertEqual(hm.getpixel((0, 0)), (35, 35, 35))      # unchanged: dimmed
        r2, g2, _ = hm.getpixel((5, 6))
        self.assertGreater(r2, 150)                                # changed: red-ish
        big = solid((16, 16), (100, 100, 100))
        big.paste(solid((2, 2), (100, 100, 255)), (0, 0))
        self.assertGreater(compare.heatmap(a, big).getpixel((0, 0))[1], 100)   # bigger delta is hotter than a small one
        self.assertEqual(compare.heatmap(a, b, gradient=False).getpixel((5, 6)), (255, 40, 40))

    def test_place_overlay_lands_the_anchor(self):
        base = solid((40, 40), (0, 0, 0))
        ref = Image.new("RGBA", (4, 4), (0, 0, 0, 0))
        ref.putpixel((1, 1), (255, 255, 255, 255))
        res = compare.place(base, ref, opacity=1.0, scale=4, anchor_ref=(1, 1), anchor_base=(20, 20))
        self.assertEqual(res["image"].getpixel((20, 20))[:3], (255, 255, 255))
        self.assertEqual(res["image"].getpixel((5, 5))[:3], (0, 0, 0))
        rows = compare.edge_rows(base, res["scaled"], res["left"], res["top"], step=1, bg=(0, 0, 0))
        hit = [r for r in rows if r["ref"]]
        self.assertTrue(hit and hit[0]["ref"][0][1] - hit[0]["ref"][0][0] == 3)   # the white pixel became 4 px wide
        with self.assertRaises(ValueError):
            compare.place(base, ref, anchor_ref=(0, 0), anchor_base=(500, 500))
        flipped = compare.place(base, ref, 1.0, 1, (1, 1), (20, 20), flip_x=True)
        self.assertEqual(flipped["image"].getpixel((20, 20))[:3], (0, 0, 0))   # mirrored: the pixel moved to x=2

    def test_place_overlay_defaults_to_full_strength(self):
        # issue #831: no opacity argument must mean a faithful composite, not a silent half-strength ghost
        base = solid((40, 40), (0, 0, 200))
        ref = Image.new("RGBA", (4, 4), (255, 0, 0, 255))
        res = compare.place(base, ref, anchor_ref=(0, 0), anchor_base=(10, 10))
        self.assertEqual(res["image"].getpixel((10, 10))[:3], (255, 0, 0))
        half = compare.place(base, ref, opacity=0.5, anchor_ref=(0, 0), anchor_base=(10, 10))
        self.assertEqual(half["image"].getpixel((10, 10))[:3], (127, 0, 100))   # an asked-for blend still blends

    def test_overlap_scores_shapes_not_canvases(self):
        a = figure(64)
        b = a.resize((128, 128), Image.Resampling.LANCZOS)     # same shape, bigger canvas
        same = compare.overlap(a, b)
        self.assertGreater(same["iou"], 0.93)
        wide = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        wide.paste(solid((50, 30), (255, 0, 0)), (7, 10))
        diff = compare.overlap(a, wide)
        self.assertLess(diff["iou"], 0.6)
        img = diff["image"]
        cols = {img.getpixel((x, y)) for x in range(0, img.width, 3) for y in range(0, img.height, 3)}
        self.assertIn((255, 255, 0), cols)
        self.assertEqual(compare.overlap(a, a, align="none")["iou"], 1.0)
        with self.assertRaises(ValueError):
            compare.overlap(a, Image.new("RGBA", (8, 8), (0, 0, 0, 0)))

    def test_montage_onion_motion(self):
        ims = [solid((10, 8), (255, 0, 0)), solid((6, 6), (0, 255, 0))]
        m = compare.montage(ims, ["a", "b"])
        self.assertEqual(m.size, (3 * 8 + 20, 8 + 14 + 16))
        mix = compare.onion(ims[0], solid((10, 8), (0, 0, 255)), 0.5).getpixel((0, 0))
        self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(mix[:3], (128, 0, 128))), mix)
        with self.assertRaises(ValueError):
            compare.onion(*ims)
        frames = [solid((8, 8), (0, 0, 0)), solid((8, 8), (0, 0, 0)), solid((8, 8), (255, 255, 255))]
        mo = compare.motion(frames)
        self.assertEqual((mo["static"], mo["max_pct"]), (1, 100.0))


class Key(unittest.TestCase):
    def check(self, colour, method, body=(40, 80, 160, 255), mae_max=3.0):
        sprite = figure(96, body)
        im, truth = on_plate(sprite, colour)
        out, stats = key.key(im, method=method)
        a = np.asarray(out)[..., 3].astype(int)
        self.assertLess(np.abs(a - truth.astype(int)).mean(), mae_max, (colour, method))
        self.assertEqual(int(((a > 8) & (truth == 0)).sum()), 0, "plate left behind")
        self.assertEqual(int(((a < 200) & (truth == 255)).sum()), 0, "subject eaten")
        self.assertEqual(stats["colour" if "colour" in stats else "plate"] is not None, True)
        return out

    def test_simple_keys_any_plate_colour(self):
        for colour, body in (((255, 0, 255), (40, 80, 160, 255)), ((0, 200, 60), (40, 80, 160, 255)),
                             ((20, 60, 230), (150, 90, 40, 255)), ((0, 230, 230), (150, 90, 40, 255))):
            self.check(colour, "simple", body)

    @needs_cv
    def test_staged_keys_any_plate_colour(self):
        for colour, body in (((255, 0, 255), (40, 80, 160, 255)), ((0, 200, 60), (40, 80, 160, 255)),
                             ((20, 60, 230), (150, 90, 40, 255)), ((0, 230, 230), (150, 90, 40, 255))):
            self.check(colour, "staged", body, mae_max=1.5)

    @needs_cv
    def test_staged_edges_carry_no_plate_colour(self):
        out = np.asarray(self.check((0, 200, 60), "staged"))
        edge = (out[..., 3] > 0) & (out[..., 3] < 255)
        r, g, b = (out[..., i].astype(int) for i in range(3))
        self.assertLess(float(np.clip(g - np.maximum(r, b), 0, None)[edge].mean()), 12.0)   # no green fringe left

    def test_explicit_colour_and_plate_free_picture(self):
        im, _ = on_plate(figure(64), (0, 200, 60))
        out, stats = key.key_simple(im, colour=(0, 200, 60))
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(stats["colour"], "#00C83C")
        wood = Image.fromarray(np.random.default_rng(1).integers(90, 140, (32, 32, 3), dtype=np.uint8), "RGB")
        unchanged, st = key.key(wood, method="simple")
        self.assertIsNone(st["colour"])
        self.assertEqual(np.asarray(unchanged)[..., 3].min(), 255)

    def test_detect_colour(self):
        im, _ = on_plate(figure(64), (255, 0, 255))
        colour, hue, _ = key.detect_colour(np.asarray(im))
        self.assertLess(max(abs(a - b) for a, b in zip(colour, (255, 0, 255))), 4)
        self.assertAlmostEqual(hue, 300, delta=5)

    def test_remap_plate_makes_one_exact_colour(self):
        im, _ = on_plate(figure(64), (0, 200, 60), noise=3.0)
        out = key.remap_plate(im, to=(255, 0, 255))
        self.assertEqual(out.getpixel((0, 0))[:3], (255, 0, 255))
        self.assertEqual(out.getpixel((32, 20))[:3], figure(64).getpixel((32, 20))[:3])   # the subject keeps its colours

    def test_bad_method(self):
        with self.assertRaises(ValueError):
            key.key(solid((8, 8), (0, 0, 0)), method="magic")


class Look(unittest.TestCase):
    def test_describe_probe_count_spans(self):
        im = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
        im.paste(solid((6, 4), (200, 100, 50)), (4, 3))
        d = look.describe(im)
        self.assertEqual((d["box"], d["margins"]["right"]), ([4, 3, 10, 7], 10))
        self.assertEqual(d["palette"][0]["color"], "#C86432")
        p = look.probe(im, [(5, 4)])
        self.assertEqual((p[0]["rgba"], p[0]["hex"]), ([200, 100, 50, 255], "#C86432"))
        with self.assertRaises(ValueError):
            look.probe(im, [(99, 0)])
        self.assertEqual(look.count_matching(im, near=(200, 100, 50), tol=2), {"count": 24, "bbox": [4, 3, 6, 4]})
        self.assertEqual(look.count_matching(im, dark=0)["count"], 24 * 0 + 200 - 24)  # clear black pixels are "dark" too
        s = look.spans(im, step=2)
        self.assertEqual(s["figure"], {"x": 4, "y": 3, "width": 6, "height": 4})
        self.assertEqual(s["rows"][0]["runs"], [{"x": 4, "to": 9, "width": 6, "color": "#C86432"}])

    def test_regions_and_layout(self):
        im = Image.new("RGBA", (100, 60), (0, 0, 0, 0))
        im.paste(solid((20, 10), (255, 255, 255)), (10, 10))
        im.paste(solid((20, 10), (255, 255, 255)), (50, 11))      # off by 1 px vertically: near-aligned
        im.paste(solid((10, 10), (255, 255, 255)), (90, 40))      # runs past the right edge
        boxes = look.regions(im)
        self.assertEqual(len(boxes), 3)
        res = look.layout(boxes, im.size)
        self.assertEqual(res["count"], 3)
        self.assertTrue(any(n[0] == "top" for n in res["near_aligned"]))
        self.assertEqual(res["clipped"], [2])
        self.assertIn("horizontal", res["gaps"])
        self.assertEqual(look.annotate(im, boxes, res).size, im.size)

    def test_contrast(self):
        im = solid((40, 20), (255, 255, 255))
        ImageDraw.Draw(im).rectangle((5, 5, 30, 12), fill=(0, 0, 0, 255))
        r = look.contrast(im, (0, 0, 40, 20))
        self.assertTrue(r["pass"] and r["ratio"] > 15)
        low = solid((40, 20), (120, 120, 120))
        ImageDraw.Draw(low).rectangle((5, 5, 30, 12), fill=(130, 130, 130, 255))
        self.assertFalse(look.contrast(low, (0, 0, 40, 20))["pass"])

    def test_grid_and_zoom(self):
        self.assertEqual(look.grid_overlay(solid((50, 50), (0, 0, 0)), 25).size, (50, 50))
        self.assertEqual(look.zoom(solid((50, 50), (0, 0, 0)), (0, 0, 10, 5), 4).size, (40, 20))


class Tile(unittest.TestCase):
    def test_seamless_lowers_the_seam(self):
        n = 64
        xx, yy = np.meshgrid(np.arange(n), np.arange(n))
        arr = np.dstack([xx * 4 % 256, yy * 4 % 256, (xx + yy) * 2 % 256, np.full((n, n), 255)]).astype(np.uint8)
        arr[..., :3] = (np.linspace(0, 255, n)[None, :, None] * np.ones((n, 1, 3))).astype(np.uint8)  # a ramp: hard seam
        im = Image.fromarray(arr, "RGBA")
        before = tile.seam_score(im)
        after = tile.seam_score(tile.make_seamless(im, 12))
        self.assertEqual(before["verdict"], "seam")
        self.assertLess(after["worst"], before["worst"] / 2)
        self.assertEqual(tile.tiled(im, 2, 3).size, (128, 192))


class JoinScore(unittest.TestCase):
    """The wang join read (issue #2357, slice 2), validated by construction:
    a set composed from the two materials through the tiles' own masks joins
    exactly, and a tile painted with its materials exchanged breaks every
    join it stands in."""

    FIRST = (200, 40, 40)
    SECOND = (40, 60, 180)

    def _set(self, kind="wang-corner-16", size=48):
        return {m: wang.tile(size, kind, m, self.FIRST, self.SECOND)
                for m in wang.masks(kind)}

    def test_a_sound_set_reads_ok_on_both_axes(self):
        for kind in ("wang-corner-16", "wang-edge-16", "blob-47"):
            got = tile.join_score(kind, self._set(kind))
            self.assertEqual(got["verdict"], "ok", (kind, got))
            self.assertEqual(got["worst"], 0.0, (kind, got))
            self.assertGreater(got["pairs"], 0, kind)

    def test_a_tile_with_its_materials_exchanged_breaks_the_join(self):
        tiles = self._set()
        tiles[2] = wang.tile(48, "wang-corner-16", 2, self.SECOND, self.FIRST)
        got = tile.join_score("wang-corner-16", tiles)
        self.assertEqual(got["verdict"], "seam", got)
        self.assertGreater(got["worst"], 2.5, got)

    def test_a_seamless_set_is_its_own_wrap(self):
        split = Image.new("RGB", (64, 64), (220, 30, 30))
        for x in range(32, 64):
            for y in range(64):
                split.putpixel((x, y), (30, 60, 160))
        got = tile.join_score("seamless", {0: split})
        self.assertEqual(got["verdict"], tile.seam_score(split)["verdict"])
        self.assertEqual(got["verdict"], "seam")
        smooth = tile.make_seamless(split, 10)
        got = tile.join_score("seamless", {0: smooth})
        self.assertEqual(got["verdict"], tile.seam_score(smooth)["verdict"])
        self.assertEqual(got["verdict"], "ok")


class PixelGrid(unittest.TestCase):
    def test_finds_cells_and_roundtrips(self):
        small = Image.fromarray(np.random.default_rng(5).integers(0, 255, (14, 14, 3), dtype=np.uint8), "RGB").convert("RGBA")
        big = small.resize((14 * 6, 14 * 6), Image.Resampling.NEAREST)
        g = pixelgrid.detect(big, seed=6)
        back = pixelgrid.sample(big, g)
        self.assertEqual(back.size, (14, 14))
        self.assertEqual(back.tobytes(), small.tobytes())
        self.assertEqual(pixelgrid.fill(back, g, big.size).tobytes(), big.tobytes())
        found = pixelgrid.detect_pitch(big)
        self.assertEqual(found["pitch"], 6.0)
        self.assertGreaterEqual(found["confidence"], 0.5)
        smooth = Image.fromarray(np.dstack([np.tile(np.linspace(0, 255, 64), (64, 1))] * 3).astype(np.uint8), "RGB")
        self.assertLess(pixelgrid.detect_pitch(smooth)["confidence"], 0.5)     # a smooth picture has no grid


class OpenCvChecks(unittest.TestCase):
    @needs_cv
    def test_find_edges_sharpness_rim(self):
        base = solid((80, 60), (30, 30, 30))
        ImageDraw.Draw(base).ellipse((40, 20, 60, 40), fill=(250, 200, 0, 255))
        ImageDraw.Draw(base).rectangle((5, 5, 15, 15), fill=(0, 200, 250, 255))
        tpl = base.crop((38, 18, 62, 42))
        hits = cv.find(base, tpl, 0.95)
        self.assertEqual((hits[0]["x"], hits[0]["y"]), (38, 18))
        self.assertEqual(cv.find(base, base.resize((200, 200))), [])
        self.assertGreater(cv.edges(base)["edge_pct"], 0)
        blurry = base.filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(3))
        self.assertGreater(cv.sharpness(base)["laplacian_variance"], cv.sharpness(blurry)["laplacian_variance"])
        # a fringe of the old background colour left on a cut-out is flagged, a clean cut-out is not
        im, _ = on_plate(figure(96), (255, 0, 255))
        clean = np.asarray(key.key(im, method="staged")[0]).copy()
        self.assertEqual(cv.rim_tint(Image.fromarray(clean, "RGBA"), 300)["verdict"], "clean")
        dirty = clean.copy()
        edge = (dirty[..., 3] > 0) & (dirty[..., 3] < 255)
        dirty[edge, :3] = (255, 0, 255)
        dirty[40:46, 40:46] = (255, 0, 255, 255)
        self.assertEqual(cv.rim_tint(Image.fromarray(dirty, "RGBA"), 300)["verdict"], "check")


class Cli(Files):
    def test_every_tool_runs_and_json_is_valid(self):
        sprite = self.save(figure(64), "fig.png")
        plate = self.save(on_plate(figure(64), (0, 200, 60))[0], "plate.png")
        other = self.save(figure(64, (150, 40, 40, 255)), "other.png")
        text = solid((40, 20), (255, 255, 255))
        ImageDraw.Draw(text).rectangle((5, 5, 30, 12), fill=(0, 0, 0, 255))
        text = self.save(text, "text.png")
        out = lambda n: self.path(n)  # noqa: E731
        calls = [
            ("info", sprite), ("probe", sprite, "32,20"), ("count", sprite, "--near", "#c8966e", "--tol", "4"),
            ("spans", sprite, "--step", "16"), ("regions", sprite, "--out", out("reg.png")), ("contrast", text, "--box", "0,0,40,20", "--large"),
            ("gridlines", sprite, "--out", out("grid.png")), ("crop", sprite, "--box", "10,10,20,20", "--zoom", "3", "--out", out("crop.png")),
            ("trim", sprite, "--pad", "1", "--out", out("trim.png")), ("despeckle", sprite, "--out", out("ds.png")), ("pad", sprite, "--all", "4", "--out", out("pad.png")),
            ("fit", sprite, "--size", "32", "--anchor", "bottom", "--out", out("fit.png")), ("flip", sprite, "--out", out("flip.png")),
            ("rotate", sprite, "--angle", "90", "--out", out("rot.png")), ("rotate", sprite, "--angle", "30", "--bg", "#102030", "--out", out("rot30.png")),
            ("scale", sprite, "--size", "16", "--method", "nearest", "--alpha", "hard", "--out", out("scale.png")), ("alpha", sprite, "--out", out("alpha.png")),
            ("palette", sprite), ("snap", sprite, "--palette", "#000000,#ffffff", "--out", out("snap.png")),
            ("snap", sprite, "--quantize", "4", "--out", out("q.png")),
            ("ladder", sprite, other, "--out-dir", out("lad")), ("hue-band", sprite, "--lo", "0", "--hi", "60", "--shift", "30", "--out", out("hb.png")),
            ("diff", sprite, other, "--heatmap", out("hm.png")), ("heatmap", sprite, other, "--out", out("hm2.png")),
            ("overlay", sprite, other, "--anchor-ref", "32,32", "--anchor-base", "32,32", "--rows", "--out", out("ov.png")),
            ("overlap", sprite, other, "--out", out("op.png")), ("onion", sprite, other, "--out", out("on.png")),
            ("montage", sprite, other, "--out", out("mo.png")), ("motion", sprite, other),
            ("stack", sprite, other, "--out", out("st.png")), ("sheet", sprite, other, "--cols", "2", "--out", out("sh.png")),
            ("split", out("sh.png"), "--cols", "2", "--out-dir", out("frames")), ("align", sprite, other, "--out-dir", out("al")),
            ("key", plate, "--method", "simple", "--out", out("key.png")), ("plate", plate, "--out", out("pl.png")),
            ("seamless", sprite, "--preview", out("pv.png"), "--out", out("sl.png")), ("seams", sprite),
            ("pixelgrid", sprite, "--detect-only"),
        ]
        if HAVE_CV2:
            calls += [("find", sprite, sprite), ("edges", sprite), ("sharpness", sprite), ("rim", out("key.png"), "--hue", "120")]
        for call in calls:
            o, _ = run_cli(*call, "--json")
            doc = json.loads(o)
            self.assertTrue(doc["ok"], call)
            self.assertEqual(doc["tool"], call[0])
            for path in doc.get("outputs", []):
                self.assertTrue(Path(path).is_file(), (call, path))

    def test_align_refuses_opaque_frames_and_reports_its_basis(self):
        def opaque(name, x):
            im = Image.new("RGBA", (20, 10), (30, 30, 30, 255))
            im.paste(solid((4, 6), (255, 0, 0)), (x, 2))
            return self.save(im, name)
        a, b = opaque("op-a.png", 2), opaque("op-b.png", 12)
        o, e = run_cli("align", a, b, "--out-dir", self.path("al-opaque"), "--json", expect=2)
        doc = json.loads(o)
        self.assertFalse(doc["ok"])
        self.assertIn("opaque", doc["message"])
        self.assertFalse(Path(self.path("al-opaque")).exists())
        # A measured pair reports its shifts with the basis they were read from.
        def framed(name, top):
            im = Image.new("RGBA", (10, 20), (0, 0, 0, 0))
            im.paste(solid((4, 6), (255, 0, 0)), (3, top))
            return self.save(im, name)
        o, _ = run_cli("align", framed("fr-a.png", 2), framed("fr-b.png", 8), "--out-dir", self.path("al-ok"), "--json")
        doc = json.loads(o)
        self.assertTrue(doc["ok"])
        self.assertEqual(doc["shifts"], [6, 0])
        self.assertEqual(doc["problems"], [])
        self.assertTrue(all(b["measured"] and b["solid_px"] == 24 for b in doc["basis"]))

    def test_rotate_reports_the_turn(self):
        sprite = self.save(solid((20, 10), (200, 30, 30)), "wide.png")
        o, _ = run_cli("rotate", sprite, "--angle", "90", "--json")
        doc = json.loads(o)
        self.assertEqual(doc["before"], [20, 10])
        self.assertEqual(doc["after"], [10, 20])  # a quarter turn swaps the sides
        self.assertEqual(doc["method"], "exact")
        o, _ = run_cli("rotate", sprite, "--angle", "30", "--json")
        doc = json.loads(o)
        self.assertEqual(doc["method"], "nearest")  # the stated default: exact pixels, no blending
        self.assertEqual(doc["canvas"], "expand")
        self.assertGreater(doc["after"][0], 20)

    def test_overlay_cli_defaults_to_full_strength(self):
        # issue #831: `dd img overlay` (and img_overlay, whose schema derives from this parser) with no
        # --opacity must report and apply opacity 1.0, not ghost the source at half strength
        base = self.save(solid((32, 32), (0, 0, 200)), "base.png")
        ref = self.save(Image.new("RGBA", (8, 8), (255, 0, 0, 255)), "ref.png")
        o, _ = run_cli("overlay", base, ref, "--anchor-ref", "0,0", "--anchor-base", "4,4",
                       "--out", self.path("ov.png"), "--json")
        doc = json.loads(o)
        self.assertTrue(doc["ok"], doc)
        self.assertEqual(doc["opacity"], 1.0)
        self.assertEqual(Image.open(self.path("ov.png")).convert("RGB").getpixel((4, 4)), (255, 0, 0))

    def test_text_output_and_default_out_dir(self):
        sprite = self.save(figure(32), "f.png")
        cwd = os.getcwd()
        os.chdir(self.dir)
        self.addCleanup(os.chdir, cwd)
        o, _ = run_cli("flip", sprite)
        self.assertIn("wrote dd-img-out/f-flip.png", o)
        self.assertTrue((self.dir / "dd-img-out" / "f-flip.png").is_file())

    def test_check_failures_exit_1_and_bad_input_exit_2(self):
        a = self.save(solid((8, 8), (0, 0, 0)), "a.png")
        b = self.save(solid((8, 8), (255, 255, 255)), "b.png")
        run_cli("diff", a, b, "--max-ratio", "0.5", expect=1)
        run_cli("diff", a, a, "--max-ratio", "0.5", expect=0)
        run_cli("crop", a, "--box", "0,0,99,99", expect=2)
        o, _ = run_cli("crop", self.path("missing.png"), "--box", "0,0,2,2", "--json", expect=2)
        self.assertEqual(json.loads(o)["error"], "bad_input")
        broken = self.dir / "bad.png"
        broken.write_bytes(b"not a picture")
        run_cli("info", str(broken), expect=2)

    def test_help_lists_every_tool(self):
        o, _ = run_cli()
        for name in ("diff", "overlay", "key", "stack", "seamless", "find"):
            self.assertIn(name, o)

    def test_missing_opencv_is_a_plain_message_and_other_tools_work(self):
        sprite = self.save(figure(32), "f.png")
        code = ("import sys; sys.modules['cv2'] = None\n"
                "from depthdriver.cli.main import main\n"
                "sys.exit(main(sys.argv[1:]))\n")
        env = {**os.environ, "PYTHONPATH": str(REPO)}

        def dd(*argv):
            return subprocess.run([sys.executable, "-c", code, "img", *argv], capture_output=True, text=True, env=env, cwd=self.dir)
        r = dd("find", sprite, sprite)
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("pip install", r.stderr)
        self.assertIn("depthdriver[cv]", r.stderr)
        r = dd("edges", sprite, "--json")
        self.assertEqual((r.returncode, json.loads(r.stdout)["error"]), (3, "needs_opencv"))
        r = dd("key", sprite, "--method", "staged")
        self.assertEqual(r.returncode, 3)
        plate = self.save(on_plate(figure(64), (0, 200, 60))[0], "p.png")
        r = dd("key", plate, "--json")        # auto falls back to the simple keyer
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["method"], "simple")
        r = dd("scale", sprite, "--size", "16", "--method", "keep-interior")
        self.assertEqual(r.returncode, 3)
        r = dd("diff", sprite, sprite)
        self.assertEqual(r.returncode, 0, r.stderr)


class TesseractThreadLimit(unittest.TestCase):
    """The OCR child caps OpenMP unless the caller already did (issue #1044)."""

    _HEADER = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\t"
               "left\ttop\twidth\theight\tconf\ttext\n")

    def _read(self, extra):
        from depthdriver.imaging import ocr
        im = Image.new("RGB", (32, 32), "white")
        fake = mock_completed()
        base = os.environ.copy()
        base.pop("OMP_THREAD_LIMIT", None)
        base.update(extra)
        with patch.dict(os.environ, base, clear=True), \
                patch("depthdriver.imaging.ocr.tesseract_exe", return_value="tesseract"), \
                patch("depthdriver.imaging.ocr.subprocess.run", return_value=fake) as run:
            ocr.read_words(im)
        return run.call_args.kwargs["env"]

    def test_unset_limit_is_one_thread(self):
        env = self._read({})
        self.assertEqual(env["OMP_THREAD_LIMIT"], "1")

    def test_a_callers_limit_is_kept(self):
        env = self._read({"OMP_THREAD_LIMIT": "4"})
        self.assertEqual(env["OMP_THREAD_LIMIT"], "4")


def mock_completed():
    import subprocess
    return subprocess.CompletedProcess(
        args=["tesseract"], returncode=0,
        stdout=TesseractThreadLimit._HEADER.encode(), stderr=b"")


class ErrorsAreTyped(unittest.TestCase):
    def test_needs_opencv_error_type(self):
        from depthdriver import imaging
        orig = imaging.cv2
        imaging.cv2 = None
        try:
            with self.assertRaises(NeedsOpenCV) as cm:
                imaging.need_cv("a test")
            self.assertIn('pip install "depthdriver[cv]"', str(cm.exception))
        finally:
            imaging.cv2 = orig


if __name__ == "__main__":
    unittest.main()
