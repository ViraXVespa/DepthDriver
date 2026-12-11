"""Read text in a picture with Tesseract and rate how readable it is, so a text question needs no vision model.

Tesseract is an optional external program (not a Python package): ``DD_TESSERACT`` names it, else PATH. Without it
``NeedsTesseract`` is raised with the install hint, and nothing else in DepthDriver changes.

Per picture or box: the words read, mean confidence, the glyph x-height (scaled to `ref_h` rows, default 1080, so the
number means the same for any screenshot size), the WCAG contrast of the text against the ring around it, and a rating:
ok (all limits met), weak (one missed) or fail (two or more, or nothing read). `expect` adds a fuzzy match ratio.
"""
from __future__ import annotations

import csv
import difflib
import io
import os
import shutil
import statistics
import subprocess

import numpy as np
from PIL import Image

from . import INSTALL_TESSERACT, NeedsTesseract
from .imgio import load

LIMITS = {"conf": 80.0, "xh": 9.0, "contrast": 4.5, "match": 0.8}


def tesseract_exe() -> str:
    given = os.environ.get("DD_TESSERACT", "")
    exe = given if given and (os.path.isfile(given) or shutil.which(given)) else shutil.which("tesseract")
    if not exe:
        raise NeedsTesseract(f"reading text needs Tesseract, which is an optional external program. To use it, {INSTALL_TESSERACT}.")
    return exe


def have_tesseract() -> bool:
    try:
        tesseract_exe()
        return True
    except NeedsTesseract:
        return False


def _lum(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(float) / 255.0
    c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def text_contrast(arr: np.ndarray, words: list[dict]) -> float:
    """WCAG ratio: the 5th or 95th luminance percentile inside the word boxes (whichever is further from the
    background) against the median of a 4 px ring around them."""
    if not words:
        return 1.0
    lum = _lum(arr[..., :3])
    h, w = lum.shape
    inner, ring = np.zeros(lum.shape, bool), np.zeros(lum.shape, bool)
    for wd in words:
        x0, y0, x1, y1 = wd["left"], wd["top"], wd["left"] + wd["width"], wd["top"] + wd["height"]
        ring[max(0, y0 - 4):min(h, y1 + 4), max(0, x0 - 4):min(w, x1 + 4)] = True
        inner[y0:y1, x0:x1] = True
    ring &= ~inner
    if not ring.any() or not inner.any():
        return 1.0
    bg = float(np.median(lum[ring]))
    vals = lum[inner]
    lo, hi = float(np.percentile(vals, 5)), float(np.percentile(vals, 95))
    fg = lo if abs(lo - bg) > abs(hi - bg) else hi
    return round((max(fg, bg) + 0.05) / (min(fg, bg) + 0.05), 2)


def x_height(words: list[dict], img_h: int, ref_h: int = 1080) -> float:
    """Median x-height in px scaled to a `ref_h`-row picture: 0.55 x the word box height (0.7 for capitals and digits)."""
    if not words:
        return 0.0
    hs = [wd["height"] * (0.7 if wd["text"].isupper() or not any(c.isalpha() for c in wd["text"]) else 0.55) for wd in words]
    return round(statistics.median(hs) * ref_h / max(1, img_h), 1)


def read_words(im: Image.Image, psm: int = 6, lang: str = "eng", exe: str | None = None) -> list[dict]:
    """Tesseract words (confidence 0 or more) with their boxes, for a PIL image. A short picture is read at 2x so thin
    fonts come through."""
    exe = exe or tesseract_exe()
    scale = 2 if im.height < 200 else 1
    src = im.convert("RGB")
    if scale > 1:
        src = src.resize((src.width * scale, src.height * scale), Image.LANCZOS)
    buf = io.BytesIO()
    src.save(buf, "PNG")
    # Default OpenMP threading makes Tesseract thrash: one ordinary frame
    # took ~115 s, past this 60 s timeout, while the same frame read in ~2 s
    # with the limit at 1 (issue #1044). The limit applies only to this
    # child. A caller who already set it keeps their own value.
    env = os.environ.copy()
    env.setdefault("OMP_THREAD_LIMIT", "1")
    try:
        p = subprocess.run([exe, "stdin", "stdout", "--psm", str(psm), "-l", lang, "tsv"],
                           input=buf.getvalue(), capture_output=True, timeout=60, env=env)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Tesseract timed out after 60 s") from exc
    if p.returncode:
        raise RuntimeError(f"Tesseract exited {p.returncode}: {p.stderr.decode('utf-8', 'replace')[:300]}")
    words = []
    for row in csv.DictReader(io.StringIO(p.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            continue
        text = (row.get("text") or "").strip()
        if conf < 0 or not text:
            continue
        words.append({"text": text, "conf": conf, **{k: int(int(row[k]) / scale) for k in ("left", "top", "width", "height")}})
    return words


def rate(conf: float, xh: float, con: float, n: int, match: float | None = None, limits: dict | None = None) -> str:
    lim = {**LIMITS, **(limits or {})}
    if not n:
        return "fail"
    miss = (conf < lim["conf"]) + (xh < lim["xh"]) + (con < lim["contrast"]) + (2 if match is not None and match < lim["match"] else 0)
    return "ok" if miss == 0 else "weak" if miss == 1 else "fail"


def analyse(im: Image.Image, box: tuple[int, int, int, int] | None = None, expect: str = "", psm: int = 6, lang: str = "eng",
            ref_h: int = 1080, limits: dict | None = None) -> dict:
    """Read one picture (or the pixel box X,Y,W,H of it) and rate it. Returns text, words, conf, xh, contrast, match, read."""
    im = im.convert("RGBA")
    full_h = im.height
    if box:
        x, y, w, h = box
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > im.width or y + h > im.height:
            raise ValueError(f"box {x},{y},{w},{h} is outside the {im.width}x{im.height} picture")
        im = im.crop((x, y, x + w, y + h))
    words = read_words(im, psm, lang)
    text = " ".join(w["text"] for w in words)
    conf = round(sum(w["conf"] for w in words) / len(words), 1) if words else 0.0
    xh = x_height(words, full_h, ref_h)
    con = text_contrast(np.asarray(im), words)
    match = None
    if expect:
        a, b = (expect.lower().split(), text.lower().split()) if len(expect.split()) > 1 else (expect.lower(), text.lower())
        match = round(difflib.SequenceMatcher(None, a, b).ratio(), 2)
    return {"box": list(box) if box else None, "text": text, "words": len(words), "conf": conf, "xh": xh, "ref_h": ref_h,
            "contrast": con, "match": match, "read": rate(conf, xh, con, len(words), match, limits)}


def read(path, **kw) -> dict:
    """analyse() on a file."""
    return analyse(load(path), **kw)
