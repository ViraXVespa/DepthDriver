"""Built-in image tools: the non-generative steps of a pipeline (crop, stack, compare, key, palette, ...).

Pictures made by models come from ComfyUI workflows; everything here only measures, cuts, stacks and cleans
pictures that already exist. Each module is small and works on Pillow images (``PIL.Image``) and numpy arrays, so
a pipeline step can call it directly, and every tool is also on the command line as ``dd img <tool>``.

    from depthdriver.imaging import crop, stack, compare, key, palette

Modules
    imgio      load and save, colours and boxes from text
    color      colour distance, Lab, hue, contrast ratio, background colours
    crop       bounding box, trim, pad, fit onto a canvas, flip, split into cells
    clean      keep the main mass of a cut-out, clear specks
    resize     scale up and down without fringes, hard-edge rules for alpha
    palette    dominant colours, quantize, snap to a palette
    normal     sprite normal maps from the picture itself (silhouette pillow + shading relief)
    stack      layer stacking (restack), sheets, frame alignment
    compare    pixel diff, heat map, source/target overlay and overlap, montage, motion
    key        chroma key (any key colour), plate repaint
    ocr        read text with Tesseract and rate how readable it is (optional external program)
    look       facts about a picture: describe, probe, regions and layout, contrast, zoom
    tile       seamless tiles and seam checks
    pixelgrid  find and use the grid of art drawn on a coarse grid
    gridfix    recover the real grid of fake pixel art and rebuild it at its native size
    sequence   frame sequences: temporal palette hysteresis and colour lock
    cv         OpenCV checks: template find, edges, sharpness (optional extra)

Dependencies: Pillow and numpy. OpenCV is an optional extra, ``pip install "depthdriver[cv]"``; the few tools
that need it say so and nothing else changes. ``ocr`` needs the external Tesseract program, also optional. No tool assumes an art style: sizes, palettes and key colours are
parameters (a style pack can supply them).
"""
from __future__ import annotations

try:  # optional extra
    import cv2  # type: ignore
    HAVE_CV2 = True
except ImportError:  # pragma: no cover - exercised by a test that hides cv2
    cv2 = None  # type: ignore
    HAVE_CV2 = False

INSTALL_CV = 'pip install "depthdriver[cv]"'


class NeedsOpenCV(RuntimeError):
    """A tool that needs the optional OpenCV extra ran without it."""


INSTALL_TESSERACT = ("install Tesseract (`apt install tesseract-ocr`, `brew install tesseract`, the UB-Mannheim build on Windows, "
                     "or `micromamba install -c conda-forge tesseract`), or set DD_TESSERACT to the tesseract program")


class NeedsTesseract(RuntimeError):
    """The OCR tool ran without the optional external Tesseract program."""


def need_cv(what: str):
    """Return the cv2 module, or raise NeedsOpenCV with the install command."""
    if cv2 is None:
        raise NeedsOpenCV(f"{what} needs OpenCV, which is an optional extra. Install it with: {INSTALL_CV}")
    return cv2
