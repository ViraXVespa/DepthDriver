"""Dedicated tests for imaging.ocr (issue #954).

Tesseract is not required. The child process is faked, and the rating,
contrast and x-height maths are exercised on arrays built here.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from depthdriver.imaging import NeedsTesseract
from depthdriver.imaging import ocr


def _tsv(*rows: tuple) -> bytes:
    header = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\t"
              "left\ttop\twidth\theight\tconf\ttext\n")
    lines = [header]
    for left, top, width, height, conf, text in rows:
        lines.append(f"5\t1\t1\t1\t1\t1\t{left}\t{top}\t{width}\t{height}\t{conf}\t{text}\n")
    return "".join(lines).encode()


def _completed(stdout: bytes, code: int = 0) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=["tesseract"], returncode=code, stdout=stdout, stderr=b"nope")


class Binary(unittest.TestCase):
    def test_a_missing_program_is_named_and_have_tesseract_is_false(self):
        with patch.dict(os.environ, {"DD_TESSERACT": ""}, clear=False), \
                patch("depthdriver.imaging.ocr.shutil.which", return_value=None):
            with self.assertRaises(NeedsTesseract) as cm:
                ocr.tesseract_exe()
            self.assertIn("Tesseract", str(cm.exception))
            self.assertFalse(ocr.have_tesseract())

    def test_a_named_program_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "tesseract.exe"
            exe.write_bytes(b"")
            with patch.dict(os.environ, {"DD_TESSERACT": str(exe)}):
                self.assertEqual(ocr.tesseract_exe(), str(exe))
                self.assertTrue(ocr.have_tesseract())


class Words(unittest.TestCase):
    def _read(self, im, stdout, code=0, boom=None):
        def run(*_a, **_k):
            if boom:
                raise boom
            return _completed(stdout, code)

        with patch("depthdriver.imaging.ocr.tesseract_exe", return_value="tesseract"), \
                patch("depthdriver.imaging.ocr.subprocess.run", side_effect=run) as called:
            words = ocr.read_words(im)
        return words, called

    def test_words_are_read_and_a_short_picture_is_scaled(self):
        im = Image.new("RGB", (32, 32), "white")
        words, called = self._read(im, _tsv(
            (11, 5, 8, 6, "90.5", "Cat"),
            (0, 0, 1, 1, "-1", "skip"),
            (1, 1, 1, 1, "80", "  "),
            (2, 2, 1, 1, "nope", "Bad"),
        ))
        self.assertEqual(words, [{"text": "Cat", "conf": 90.5, "left": 5, "top": 2, "width": 4, "height": 3}])
        env = called.call_args.kwargs["env"]
        self.assertEqual(env["OMP_THREAD_LIMIT"], "1")
        self.assertIn("tsv", called.call_args.args[0])

    def test_a_tall_picture_keeps_the_reported_box(self):
        im = Image.new("RGB", (8, 200), "white")
        words, _called = self._read(im, _tsv((4, 6, 10, 12, "70", "Go")))
        self.assertEqual(words[0]["left"], 4)
        self.assertEqual(words[0]["height"], 12)

    def test_a_timeout_and_a_failed_exit_are_plain_errors(self):
        im = Image.new("RGB", (8, 8), "white")
        with self.assertRaisesRegex(RuntimeError, "timed out"):
            self._read(im, b"", boom=subprocess.TimeoutExpired(cmd="tesseract", timeout=60))
        with self.assertRaisesRegex(RuntimeError, "exited 3"):
            self._read(im, b"", code=3)


class Rating(unittest.TestCase):
    def test_contrast_against_the_ring(self):
        arr = np.full((40, 40, 4), 255, np.uint8)
        arr[10:20, 10:30, :3] = 0
        words = [{"left": 10, "top": 10, "width": 20, "height": 10}]
        self.assertGreater(ocr.text_contrast(arr, words), 15)
        self.assertEqual(ocr.text_contrast(arr, []), 1.0)
        full = [{"left": 0, "top": 0, "width": 40, "height": 40}]
        self.assertEqual(ocr.text_contrast(arr, full), 1.0)

    def test_x_height_scales_to_the_reference_and_treats_capitals(self):
        self.assertEqual(ocr.x_height([], 100), 0.0)
        lower = [{"text": "cat", "height": 20}]
        upper = [{"text": "CAT", "height": 20}]
        digits = [{"text": "12", "height": 20}]
        self.assertEqual(ocr.x_height(lower, 100), 118.8)   # 20 * 0.55 * 1080/100
        self.assertEqual(ocr.x_height(upper, 100), 151.2)   # capitals use 0.7
        self.assertEqual(ocr.x_height(digits, 100), 151.2)

    def test_rate_counts_misses(self):
        self.assertEqual(ocr.rate(90, 12, 7, 0), "fail")
        self.assertEqual(ocr.rate(90, 12, 7, 2), "ok")
        self.assertEqual(ocr.rate(50, 12, 7, 2), "weak")
        self.assertEqual(ocr.rate(50, 1, 7, 2), "fail")
        self.assertEqual(ocr.rate(90, 12, 7, 2, match=0.5), "fail")  # a missed phrase counts twice
        self.assertEqual(ocr.rate(90, 12, 7, 2, match=0.5, limits={"match": 0.4}), "ok")


class Analyse(unittest.TestCase):
    def test_a_picture_is_rated_and_a_phrase_is_matched(self):
        im = Image.new("RGBA", (40, 100), (255, 255, 255, 255))
        for x in range(4, 24):
            for y in range(4, 16):
                im.putpixel((x, y), (0, 0, 0, 255))
        words = [{"text": "Hello", "conf": 92.0, "left": 4, "top": 4, "width": 20, "height": 12}]
        with patch("depthdriver.imaging.ocr.read_words", return_value=words):
            good = ocr.analyse(im, expect="Hello")
            off = ocr.analyse(im, expect="goodbye now")
        self.assertEqual(good["text"], "Hello")
        self.assertEqual(good["words"], 1)
        self.assertEqual(good["conf"], 92.0)
        self.assertEqual(good["xh"], 71.3)  # 12 * 0.55 * 1080/100, full picture height
        self.assertGreater(good["contrast"], 4.5)
        self.assertEqual(good["match"], 1.0)
        self.assertEqual(good["read"], "ok")
        self.assertIsNone(good["box"])
        self.assertLess(off["match"], 0.8)
        self.assertEqual(off["read"], "fail")

    def test_a_box_is_cropped_and_one_outside_is_refused(self):
        im = Image.new("RGB", (40, 30), "white")
        seen = []

        def fake(cropped, _psm, _lang):
            seen.append(cropped.size)
            return []

        with patch("depthdriver.imaging.ocr.read_words", side_effect=fake):
            out = ocr.analyse(im, box=(2, 3, 10, 8))
        self.assertEqual(seen, [(10, 8)])
        self.assertEqual(out["box"], [2, 3, 10, 8])
        self.assertEqual(out["read"], "fail")
        self.assertEqual(out["xh"], 0.0)
        with self.assertRaisesRegex(ValueError, "outside"):
            ocr.analyse(im, box=(30, 0, 20, 10))

    def test_read_opens_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sign.png"
            Image.new("RGB", (8, 8), "white").save(path)
            with patch("depthdriver.imaging.ocr.read_words", return_value=[]) as words:
                out = ocr.read(path, expect="")
            self.assertEqual(words.call_args.args[0].size, (8, 8))
            self.assertIsNone(out["match"])
            self.assertEqual(out["read"], "fail")


if __name__ == "__main__":
    unittest.main()
