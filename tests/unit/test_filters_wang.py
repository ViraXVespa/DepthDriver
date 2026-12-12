"""Review filters, Wang masks, fit_like, compose_group, folder diff and the OCR tool, on pictures drawn here."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from depthdriver.cli.main import main
from depthdriver.imaging import compare, crop, filters, wang
from depthdriver.imaging.ocr import have_tesseract
from tests.helpers import REPO

needs_tesseract = unittest.skipUnless(have_tesseract(), "Tesseract not installed")


def square(size=64, inner=(16, 16, 48, 48), fill=(240, 240, 240), bg=(20, 20, 20)) -> Image.Image:
    im = Image.new("RGB", (size, size), bg)
    ImageDraw.Draw(im).rectangle(inner, fill=fill)
    return im


def cutout(size=(40, 60), body=(10, 20, 30, 50)) -> Image.Image:
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle(body, fill=(200, 30, 30, 255))
    return im


def cli(*argv, expect=0, sub="img"):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main([sub, *argv])
    assert code == expect, (argv, code, out.getvalue(), err.getvalue())
    return out.getvalue(), err.getvalue()


class Filters(unittest.TestCase):
    def test_every_filter_runs_and_keeps_the_size(self):
        im = square()
        for name in filters.FILTERS:
            out = filters.apply(im, name)
            self.assertEqual(out.size, im.size, name)

    def test_canny_finds_the_edge_of_a_rectangle(self):
        out = np.asarray(filters.apply(square(), "canny").convert("L"))
        dark = out < 128
        self.assertGreater(dark.sum(), 100)
        self.assertFalse(dark[:6].any() or dark[-6:].any())       # no edge near the flat border
        self.assertFalse(dark[24:40, 24:40].any())                # none inside the flat square
        ys, xs = np.nonzero(dark)
        self.assertTrue(12 <= xs.min() <= 20 and 44 <= xs.max() <= 52)

    def test_lines_light_and_overlay_and_thicken(self):
        im = square()
        dark = np.asarray(filters.apply(im, "canny", lines="dark").convert("L"))
        light = np.asarray(filters.apply(im, "canny", lines="light").convert("L"))
        self.assertEqual(int((dark < 128).sum()), int((light > 128).sum()))
        thick = np.asarray(filters.apply(im, "canny", thicken=2).convert("L"))
        self.assertGreater(int((thick < 128).sum()), int((dark < 128).sum()))
        over = filters.apply(im, "canny", overlay=1.0, color="#00ff00")
        self.assertEqual(over.getpixel((32, 32))[:3], (240, 240, 240))   # the picture shows through away from the lines
        self.assertTrue(any(over.getpixel((x, 32))[:3] == (0, 255, 0) for x in range(10, 22)))

    def test_thresholds_change_how_much_is_found(self):
        rng = np.random.default_rng(3)
        noise = Image.fromarray((128 + rng.normal(0, 18, (64, 64, 3))).clip(0, 255).astype(np.uint8))
        few = (np.asarray(filters.apply(noise, "canny", low=80, high=200).convert("L")) < 128).sum()
        many = (np.asarray(filters.apply(noise, "canny", low=5, high=20).convert("L")) < 128).sum()
        self.assertGreater(many, few)
        smooth = (np.asarray(filters.apply(noise, "canny", sigma=3, low=80, high=200).convert("L")) < 128).sum()
        self.assertLessEqual(smooth, many)

    def test_other_edge_filters_see_the_same_rectangle(self):
        for name in ("sobel", "scharr", "prewitt", "laplacian", "dog"):
            a = np.asarray(filters.apply(square(), name).convert("L")) < 128
            self.assertGreater(a.sum(), 50, name)
            self.assertFalse(a[26:38, 26:38].any(), name)

    def test_transparency_is_laid_on_a_flat_colour(self):
        out = filters.apply(cutout(), "gray", bg="#ff0000")
        self.assertEqual(out.mode, "RGB")
        self.assertEqual(out.getpixel((1, 1))[0], out.getpixel((1, 1))[1])    # grey: the red plate became a grey too
        sil = filters.apply(cutout(), "silhouette")
        self.assertEqual(sil.convert("RGB").getpixel((15, 30)), (0, 0, 0))
        self.assertEqual(sil.convert("RGB").getpixel((1, 1)), (255, 255, 255))

    def test_settings_are_coerced_and_bad_ones_named(self):
        self.assertEqual(filters.coerce("canny", {"low": "20", "thicken": "1", "l2": "yes"}), {"low": 20.0, "thicken": 1, "l2": True})
        for name, bad in (("canny", {"nope": 1}), ("canny", {"lines": "red"}), ("canny", {"low": "abc"}), ("sobel", {"size": 4})):
            with self.assertRaises(ValueError, msg=(name, bad)):
                filters.coerce(name, bad)
        with self.assertRaises(ValueError):
            filters.apply(square(), "no-such-filter")

    def test_the_filter_command(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d, "s.png")
            square().save(src)
            o, _ = cli("filter", "canny", str(src), "--set", "low=20", "--set", "thicken=1", "--out", str(Path(d, "e.png")), "--json")
            self.assertTrue(Path(json.loads(o)["outputs"][0]).is_file())
            o, _ = cli("filter", "--list", "--json")
            self.assertIn("canny", json.dumps(json.loads(o)))
            cli("filter", "canny", str(src), "--set", "low=abc", expect=2)
            cli("filter", "canny", str(src), "--set", "novalue", expect=2)


class WangMasks(unittest.TestCase):
    def test_tile_counts_and_distinct_blob_masks(self):
        self.assertEqual([len(wang.masks(k)) for k in wang.KINDS], [1, 16, 16, 47])
        self.assertEqual(len(set(wang.blob_masks())), 47)
        with self.assertRaises(ValueError):
            wang.masks("hex")

    def test_mask_properties(self):
        size = 32
        none = np.asarray(wang.tile_mask(size, "wang-corner-16", 0).convert("L"))
        full = np.asarray(wang.tile_mask(size, "wang-corner-16", 15).convert("L"))
        self.assertEqual(int(none.max()), 0)
        self.assertEqual(int(full.min()), 255)
        tl = np.asarray(wang.tile_mask(size, "wang-corner-16", 1).convert("L"))      # top-left corner only
        self.assertEqual((tl[2, 2], tl[-3, -3]), (255, 0))
        top = np.asarray(wang.tile_mask(size, "wang-edge-16", 1).convert("L"))       # top edge only
        self.assertEqual((top[2, size // 2], top[-3, size // 2]), (255, 0))
        soft = np.asarray(wang.tile_mask(size, "wang-corner-16", 1, feather=0.3).convert("L"))
        self.assertTrue(((soft > 0) & (soft < 255)).any())

    def test_preview_tiles_pastes_the_made_tiles(self):
        tiles = {m: Image.new("RGBA", (16, 16), (m * 10 % 255, 0, 0, 255)) for m in wang.masks("wang-corner-16")}
        out = wang.preview_tiles("wang-corner-16", tiles, cells=4, cell=16)
        self.assertEqual(out.size, (64, 64))
        # The fixed pattern's first cell reads corners (set, clear, set, clear) = mask 5,
        # whose tile here is the flat (50, 0, 0) — the same cell the composed preview fills
        # with the second material's colour at its set corners.
        self.assertEqual(out.getpixel((8, 8)), (50, 0, 0, 255))
        with self.assertRaises(ValueError):
            wang.preview_tiles("wang-corner-16", {0: Image.new("RGBA", (16, 16))})

    def test_sheet_sizes_and_tileset_text(self):
        sheet = wang.mask_sheet(16, "blob-47")
        self.assertEqual(sheet.size, (8 * 16, 6 * 16))
        self.assertEqual(wang.mask_sheet(16, "wang-corner-16").size, (4 * 16, 4 * 16))
        img, rows = wang.sheet(16, "wang-edge-16", Image.new("RGB", (16, 16), (0, 200, 0)), Image.new("RGB", (16, 16), (200, 0, 0)))
        self.assertEqual(img.size, (64, 64))
        self.assertEqual(len(rows), 16)
        text = wang.terrain_tileset("blob-47", "res://tiles/sheet.png", 16, "grass", "dirt")
        self.assertIn('res://tiles/sheet.png', text)
        self.assertEqual(text.count("/0/terrain_set = 0"), 47)
        self.assertIn("terrains_peering_bit/top_left_corner", text)
        self.assertIn("terrain_set_0/mode = 0", text)

    def test_tileset_carries_tile_size_at_non_default_size(self):
        # Issue #1393: the writer used to omit tile_size, so a non-16 set loaded in Godot
        # at the 16x16 default and disagreed with its own atlas regions. The old test only
        # ever called it at size 16 — exactly the default — so the omission was invisible.
        text = wang.terrain_tileset("wang-corner-16", "res://tiles/sheet.png", 32, "grass", "dirt")
        self.assertIn("tile_size = Vector2i(32, 32)", text)
        self.assertIn("texture_region_size = Vector2i(32, 32)", text)

    def test_the_wang_command(self):
        with tempfile.TemporaryDirectory() as d:
            o, _ = cli("wang", "--kind", "blob-47", "--size", "16", "--out-dir", d, "--json")
            outs = json.loads(o)["outputs"]
            self.assertTrue(outs and all(Path(p).is_file() for p in outs))
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                main(["img", "wang", "--kind", "hex", "--out-dir", d])


class FitLikeAndGroup(unittest.TestCase):
    def test_fit_like_matches_a_reference_picture_and_a_recorded_geometry(self):
        ref = Image.new("RGBA", (64, 96), (0, 0, 0, 0))
        ImageDraw.Draw(ref).rectangle((20, 30, 61, 91), fill=(255, 255, 255, 255))      # a 42 x 62 body, feet at 92
        out = crop.fit_like(cutout(), ref)                                              # the cut-out's body is 21 x 31
        self.assertEqual(out.size, (64, 96))
        self.assertEqual(out.getbbox(), (20, 30, 62, 92))
        self.assertEqual(crop.geometry(ref), ((64, 96), (20, 30, 62, 92)))
        again = crop.fit_like(cutout(), crop.geometry(ref))
        self.assertEqual(list(again.getdata()), list(out.getdata()))
        top = crop.fit_like(cutout(), ref, v_align="top", h_align="left")
        self.assertEqual(top.getbbox()[:2], (20, 30))

    def test_compose_group_cells_and_labels(self):
        pics = [Image.new("RGB", (30, 20), "red"), Image.new("RGB", (60, 40), "green"), Image.new("RGB", (20, 20), "blue")]
        small = compare.compose_group(pics, cell="smallest", cols=3, gap=4, max_side=0)
        self.assertEqual(small.size, (3 * 20 + 4 * 4, 20 + 2 * 4))   # a gap between and around the cells
        big = compare.compose_group(pics, cell="largest", cols=2, gap=0, max_side=0)
        self.assertEqual(big.size, (120, 80))
        self.assertEqual(compare.compose_group(pics, cell=(10, 10), cols=3, gap=0, max_side=0).size, (30, 10))
        self.assertLessEqual(max(compare.compose_group(pics, cell="largest", max_side=50).size), 50)
        self.assertEqual(compare.compose_group(pics, labels=["a", "b", "c"], cell=(10, 10), cols=3, gap=0, max_side=0).width, 30)
        with self.assertRaises(ValueError):
            compare.compose_group([])


class FolderDiff(unittest.TestCase):
    def test_pairs_by_name_and_reports_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a"), Path(d, "b")
            (a / "sub").mkdir(parents=True)
            (b / "sub").mkdir(parents=True)
            base = square()
            base.save(a / "same.png")
            base.save(b / "same.png")
            base.save(a / "changed.png")
            square(inner=(16, 16, 48, 40)).save(b / "changed.png")
            base.save(a / "only_a.png")
            base.save(b / "only_b.png")
            base.save(a / "sub" / "deep.png")
            base.save(b / "sub" / "deep.png")
            res = compare.diff_folders(a, b)
            rows = {r["name"]: r for r in res["files"]}
            self.assertEqual(set(rows), {"same.png", "changed.png"})
            self.assertEqual(rows["same.png"]["changed_px"], 0)
            self.assertGreater(rows["changed.png"]["changed_px"], 0)
            self.assertEqual((res["only_a"], res["only_b"]), (["only_a.png"], ["only_b.png"]))
            self.assertFalse(res["fail"])
            self.assertTrue(compare.diff_folders(a, b, strict=True)["fail"])
            self.assertTrue(compare.diff_folders(a, b, max_ratio=0.0001)["fail"])
            self.assertEqual(len(compare.diff_folders(a, b, recursive=True)["files"]), 3)
            with self.assertRaises(ValueError):
                compare.diff_folders(a, Path(d, "nope"))

    def test_the_diff_command_takes_two_folders(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a"), Path(d, "b")
            a.mkdir(), b.mkdir()
            square().save(a / "x.png")
            square(inner=(10, 10, 20, 20)).save(b / "x.png")
            o, _ = cli("diff", str(a), str(b), "--heatmap", str(Path(d, "heat")), "--json")
            doc = json.loads(o)
            self.assertEqual(doc["counts"]["changed"], 1)
            self.assertTrue(any(Path(p).is_file() for p in doc.get("outputs", [])) or Path(d, "heat").is_dir())
            o, _ = cli("diff", str(a), str(b), "--max-ratio", "0.001", expect=1)
            cli("diff", str(a), str(a / "x.png"), expect=2)


class Ocr(unittest.TestCase):
    def words_picture(self, path: Path, colour="black") -> None:
        im = Image.new("RGB", (640, 160), "white")
        ImageDraw.Draw(im).text((20, 30), "HELLO WORLD", fill=colour, font=ImageFont.load_default(size=72))
        im.save(path)

    @needs_tesseract
    def test_reads_text_and_rates_it(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.png")
            self.words_picture(p)
            o, _ = cli("ocr", str(p), "--expect", "hello world", "--json")
            doc = json.loads(o)
            self.assertIn("HELLO", doc["results"][0]["text"].upper())
            self.assertEqual(doc["worst"], "ok")
            self.assertFalse(doc.get("fail"))
            cli("ocr", str(p), "--expect", "completely different", expect=1)

    @needs_tesseract
    def test_pale_text_is_not_readable(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.png")
            self.words_picture(p, colour=(240, 240, 240))
            o, _ = cli("ocr", str(p), "--json")
            row = json.loads(o)["results"][0]
            self.assertLess(row["contrast"], 3.0)
            self.assertNotEqual(row["read"], "ok")

    def test_missing_tesseract_is_a_plain_message(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "t.png")
            square().save(p)
            env = {**os.environ, "PYTHONPATH": str(REPO), "DD_TESSERACT": str(Path(d, "no-such-tesseract")), "PATH": d}
            code = "import sys\nfrom depthdriver.cli.main import main\nsys.exit(main(sys.argv[1:]))\n"
            r = subprocess.run([sys.executable, "-c", code, "img", "ocr", str(p), "--json"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            doc = json.loads(r.stdout)
            self.assertEqual(doc["error"], "needs_tesseract")
            self.assertIn("Tesseract", doc["message"])
            r = subprocess.run([sys.executable, "-c", code, "img", "ocr", str(p)], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 3)
            self.assertIn("tesseract", r.stderr.lower())


if __name__ == "__main__":
    unittest.main()
