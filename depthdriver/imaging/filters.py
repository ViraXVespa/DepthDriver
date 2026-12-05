"""Picture filters, mainly for preparing a picture before a vision-language (VL) review: edge maps, outlines,
silhouettes, contrast and threshold views, so a model can be asked about shape and structure separately from colour.

Every filter takes a picture and returns an RGB picture, and works with Pillow and numpy only (OpenCV is not needed, so
the same picture comes out on every machine). Transparent areas are first laid on `bg` (a flat colour), so a cut-out's
outline is an edge too.

Edge filters (canny, sobel, scharr, prewitt, laplacian, dog) share a few look options:

  lines      "dark" (dark lines on white; the default, reads like a line drawing) or "light" (white on black)
  thicken    grow the lines by this many pixels so they survive a downscale before the model sees them
  overlay    0 to 1: how strongly to draw the lines (in `color`) over the original instead of on blank paper

``PARAMS`` lists every filter's parameters with defaults and help; ``apply(im, name, **params)`` runs one by name; the
presets a recipe or a game's ``style/filters.yaml`` can name are chains of these (see depthdriver.ops).
"""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from ._mask import dilate, erode
from .imgio import parse_color

SOBEL3 = (np.array([[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]], np.float32))
SOBEL5 = np.array([[-1, -2, 0, 2, 1], [-4, -8, 0, 8, 4], [-6, -12, 0, 12, 6], [-4, -8, 0, 8, 4], [-1, -2, 0, 2, 1]], np.float32)
SCHARR = np.array([[-3, 0, 3], [-10, 0, 10], [-3, 0, 3]], np.float32)
PREWITT = np.array([[-1, 0, 1], [-1, 0, 1], [-1, 0, 1]], np.float32)
KERNELS = {"sobel": {3: SOBEL3, 5: SOBEL5}, "scharr": {3: SCHARR}, "prewitt": {3: PREWITT}}

_LOOK = [
    ("lines", "choice", "dark", "dark lines on white, or light lines on black", ["dark", "light"]),
    ("thicken", "int", 0, "grow the lines by this many pixels", None),
    ("overlay", "float", 0.0, "0 draws the lines on blank paper; up to 1 draws them over the original", None),
    ("color", "color", "#ff2020", "line colour when overlay is above 0", None),
    ("bg", "color", "#808080", "colour laid under transparent areas before filtering", None),
]

# name -> (about, [(param, kind, default, help, choices)])
PARAMS: dict[str, tuple[str, list]] = {
    "canny": ("Canny edges: smooth, find gradients, thin them, keep strong chains", [
        ("sigma", "float", 1.0, "smoothing before the gradient (0 = none); larger ignores fine texture", None),
        ("low", "float", 50.0, "weak edge limit (gradient size); chains need a strong edge to survive", None),
        ("high", "float", 150.0, "strong edge limit", None),
        ("l2", "bool", False, "measure the gradient as a vector length instead of |x|+|y|", None)] + _LOOK),
    "sobel": ("Sobel gradient edges", [
        ("ksize", "choice", 3, "kernel size", [3, 5]),
        ("dir", "choice", "both", "which direction of change to show", ["both", "x", "y"]),
        ("gain", "float", 1.0, "brightness multiplier on the edge strength", None),
        ("threshold", "float", 0.0, "above 0: black or white only, white where the edge strength passes this (0-255)", None),
        ("sigma", "float", 0.0, "smoothing before the gradient", None)] + _LOOK),
    "scharr": ("Scharr gradient edges (a sharper 3x3 Sobel)", [
        ("dir", "choice", "both", "which direction of change to show", ["both", "x", "y"]),
        ("gain", "float", 1.0, "brightness multiplier on the edge strength", None),
        ("threshold", "float", 0.0, "above 0: black or white only", None),
        ("sigma", "float", 0.0, "smoothing before the gradient", None)] + _LOOK),
    "prewitt": ("Prewitt gradient edges (a plain 3x3 gradient)", [
        ("dir", "choice", "both", "which direction of change to show", ["both", "x", "y"]),
        ("gain", "float", 1.0, "brightness multiplier on the edge strength", None),
        ("threshold", "float", 0.0, "above 0: black or white only", None),
        ("sigma", "float", 0.0, "smoothing before the gradient", None)] + _LOOK),
    "laplacian": ("Laplacian edges (second derivative; with sigma above 0 a Laplacian of Gaussian)", [
        ("ksize", "choice", 3, "1 = 4 neighbours, 3 = 8 neighbours", [1, 3]),
        ("sigma", "float", 0.0, "smoothing first (Laplacian of Gaussian)", None),
        ("gain", "float", 4.0, "brightness multiplier on the edge strength", None),
        ("threshold", "float", 0.0, "above 0: black or white only", None)] + _LOOK),
    "dog": ("Difference of Gaussians: edges at one scale, a band-pass outline", [
        ("sigma1", "float", 1.0, "the fine blur", None),
        ("sigma2", "float", 2.0, "the coarse blur (above sigma1)", None),
        ("gain", "float", 8.0, "brightness multiplier on the edge strength", None),
        ("threshold", "float", 0.0, "above 0: black or white only", None)] + _LOOK),
    "threshold": ("Black and white by brightness (or by local brightness)", [
        ("level", "float", 128.0, "brightness 0-255 that splits black from white; -1 picks it automatically (Otsu)", None),
        ("window", "int", 0, "above 0: compare each pixel with the average of this many pixels around it (adaptive)", None),
        ("offset", "float", 5.0, "adaptive only: how much darker than its surroundings counts as black", None),
        ("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "blur": ("Gaussian blur", [("sigma", "float", 2.0, "blur size in pixels", None)]),
    "unsharp": ("Sharpen with an unsharp mask", [
        ("sigma", "float", 1.5, "the size of detail to sharpen", None), ("amount", "float", 1.0, "strength", None)]),
    "gray": ("Greyscale, so colour cannot distract", [("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "invert": ("Invert the colours", [("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "equalize": ("Spread the brightness evenly (shows faint detail)", [
        ("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "contrast": ("Stretch the brightness range", [
        ("clip", "float", 1.0, "percent of the darkest and lightest pixels to ignore", None),
        ("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "posterize": ("Cut each colour channel to a few levels", [
        ("levels", "int", 4, "levels per channel (2 to 16)", None), ("bg", "color", "#808080", "colour laid under transparent areas first", None)]),
    "silhouette": ("The shape only: opaque pixels as one colour on another", [
        ("alpha_min", "int", 128, "alpha that counts as solid", None), ("fg", "color", "#000000", "colour of the shape", None),
        ("bg", "color", "#ffffff", "colour behind it", None)]),
    "outline": ("Only the outline of the opaque shape", [
        ("alpha_min", "int", 128, "alpha that counts as solid", None), ("width", "int", 2, "line width in pixels", None)] + _LOOK[:1] + _LOOK[2:4]),
    "flat": ("Lay the picture on a flat colour (removes transparency)", [("bg", "color", "#ffffff", "the colour", None)]),
}


def _param_defaults(name: str) -> dict:
    return {p[0]: p[2] for p in PARAMS[name][1]}


def settle(name: str, params: dict | None) -> dict:
    """The filter's defaults with `params` laid over them. Unknown names are an error, so a typo in a recipe is not silent."""
    if name not in PARAMS:
        raise ValueError(f"no filter called {name!r}; filters: {', '.join(PARAMS)}")
    out = _param_defaults(name)
    for k, v in (params or {}).items():
        if k not in out:
            raise ValueError(f"filter {name} has no setting {k!r}; settings: {', '.join(out)}")
        out[k] = v
    for p in PARAMS[name][1]:
        if p[1] == "choice" and out[p[0]] not in p[4]:
            raise ValueError(f"{name}: {p[0]} is one of {', '.join(str(c) for c in p[4])}")
    return out


# ---------------------------------------------------------------- numpy helpers

def _flat(im: Image.Image, bg) -> Image.Image:
    rgba = im.convert("RGBA")
    base = Image.new("RGBA", rgba.size, tuple(parse_color(bg)) + (255,))
    base.alpha_composite(rgba)
    return base.convert("RGB")


def _luma(rgb: Image.Image) -> np.ndarray:
    a = np.asarray(rgb, np.float32)
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def _correlate(a: np.ndarray, k: np.ndarray) -> np.ndarray:
    r = k.shape[0] // 2
    p = np.pad(a, r, mode="reflect")
    h, w = a.shape
    out = np.zeros_like(a)
    for dy in range(k.shape[0]):
        for dx in range(k.shape[1]):
            if k[dy, dx]:
                out += k[dy, dx] * p[dy:dy + h, dx:dx + w]
    return out


def gaussian(a: np.ndarray, sigma: float) -> np.ndarray:
    """Separable Gaussian blur of a 2-D float array (edges reflect)."""
    if sigma <= 0:
        return a
    r = max(1, int(np.ceil(3 * sigma)))
    x = np.arange(-r, r + 1, dtype=np.float32)
    k = np.exp(-(x * x) / (2 * sigma * sigma))
    k /= k.sum()
    h, w = a.shape
    p = np.pad(a, ((0, 0), (r, r)), mode="reflect")
    tmp = sum(k[i] * p[:, i:i + w] for i in range(2 * r + 1))
    p = np.pad(tmp, ((r, r), (0, 0)), mode="reflect")
    return sum(k[i] * p[i:i + h, :] for i in range(2 * r + 1))


def _gradients(g: np.ndarray, kernel: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return _correlate(g, kernel), _correlate(g, kernel.T)


def _look(strength: np.ndarray, src: Image.Image, lines: str, thicken: int, overlay: float, color) -> Image.Image:
    """Turn an edge strength map (0-255 float, or bool) into the picture the filter returns."""
    s = np.asarray(strength)
    if s.dtype == bool:
        s = s.astype(np.float32) * 255
    s = np.clip(s, 0, 255).astype(np.uint8)
    if thicken > 0:
        s = (dilate(s > 127, thicken).astype(np.uint8) * 255) if set(np.unique(s)) <= {0, 255} else np.asarray(
            Image.fromarray(s, "L").filter(ImageFilter.MaxFilter(2 * thicken + 1)))
    a = s.astype(np.float32) / 255.0
    if overlay > 0:
        base = np.asarray(src, np.float32)
        col = np.array(parse_color(color), np.float32)
        out = base * (1 - overlay * a[..., None]) + col * (overlay * a[..., None])
    else:
        paper, ink = (255.0, 0.0) if lines == "dark" else (0.0, 255.0)
        v = paper + (ink - paper) * a
        out = np.dstack([v, v, v])
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def _binary(strength: np.ndarray, threshold: float) -> np.ndarray:
    return (strength >= threshold) if threshold > 0 else strength


# ---------------------------------------------------------------- filters

def canny(im: Image.Image, **kw) -> Image.Image:
    p = settle("canny", kw)
    src = _flat(im, p["bg"])
    g = gaussian(_luma(src), p["sigma"])
    gx, gy = _gradients(g, SOBEL3)
    mag = np.hypot(gx, gy) if p["l2"] else np.abs(gx) + np.abs(gy)
    ang = np.degrees(np.arctan2(gy, gx)) % 180.0
    binn = np.select([ang < 22.5, ang < 67.5, ang < 112.5, ang < 157.5], [0, 1, 2, 3], 0)
    pad = np.pad(mag, 1)
    h, w = mag.shape
    nbr = {0: ((0, 1), (0, -1)), 1: ((1, 1), (-1, -1)), 2: ((1, 0), (-1, 0)), 3: ((1, -1), (-1, 1))}
    keep = np.zeros(mag.shape, bool)
    for b, (n1, n2) in nbr.items():
        a1 = pad[1 + n1[0]:1 + n1[0] + h, 1 + n1[1]:1 + n1[1] + w]
        a2 = pad[1 + n2[0]:1 + n2[0] + h, 1 + n2[1]:1 + n2[1] + w]
        keep |= (binn == b) & (mag >= a1) & (mag >= a2)
    strong = keep & (mag >= p["high"])
    weak = keep & (mag >= p["low"])
    edges = strong.copy()
    for _ in range(1024):  # grow strong chains through weak pixels
        grown = dilate(edges, 1) & weak
        if (grown == edges).all():
            break
        edges = grown | edges
    return _look(edges, src, p["lines"], p["thicken"], p["overlay"], p["color"])


def _gradient_filter(name: str, im: Image.Image, **kw) -> Image.Image:
    p = settle(name, kw)
    src = _flat(im, p["bg"])
    g = gaussian(_luma(src), p["sigma"])
    kernel = KERNELS[name][int(p.get("ksize", 3))]
    gx, gy = _gradients(g, kernel)
    norm = float(np.abs(kernel).sum()) / 2.0  # so a full black-to-white step is about 255 for every kernel
    gx, gy = gx / norm, gy / norm
    mag = {"x": np.abs(gx), "y": np.abs(gy)}.get(p["dir"], np.hypot(gx, gy))
    strength = _binary(np.clip(mag * p["gain"], 0, 255), p["threshold"])
    return _look(strength, src, p["lines"], p["thicken"], p["overlay"], p["color"])


def sobel(im: Image.Image, **kw) -> Image.Image:
    return _gradient_filter("sobel", im, **kw)


def scharr(im: Image.Image, **kw) -> Image.Image:
    return _gradient_filter("scharr", im, **kw)


def prewitt(im: Image.Image, **kw) -> Image.Image:
    return _gradient_filter("prewitt", im, **kw)


def laplacian(im: Image.Image, **kw) -> Image.Image:
    p = settle("laplacian", kw)
    src = _flat(im, p["bg"])
    g = gaussian(_luma(src), p["sigma"])
    k = np.array([[0, 1, 0], [1, -4, 1], [0, 1, 0]], np.float32) if int(p["ksize"]) == 1 else np.array([[1, 1, 1], [1, -8, 1], [1, 1, 1]], np.float32)
    strength = _binary(np.clip(np.abs(_correlate(g, k)) * p["gain"], 0, 255), p["threshold"])
    return _look(strength, src, p["lines"], p["thicken"], p["overlay"], p["color"])


def dog(im: Image.Image, **kw) -> Image.Image:
    p = settle("dog", kw)
    if p["sigma2"] <= p["sigma1"]:
        raise ValueError("dog: sigma2 must be larger than sigma1")
    src = _flat(im, p["bg"])
    g = _luma(src)
    strength = _binary(np.clip(np.abs(gaussian(g, p["sigma1"]) - gaussian(g, p["sigma2"])) * p["gain"], 0, 255), p["threshold"])
    return _look(strength, src, p["lines"], p["thicken"], p["overlay"], p["color"])


def threshold(im: Image.Image, **kw) -> Image.Image:
    p = settle("threshold", kw)
    g = _luma(_flat(im, p["bg"]))
    if p["window"] > 0:
        r = max(1, int(p["window"]) // 2)
        local = np.asarray(Image.fromarray(np.clip(g, 0, 255).astype(np.uint8), "L").filter(ImageFilter.BoxBlur(r)), np.float32)
        white = g > local - p["offset"]
    else:
        level = p["level"]
        if level < 0:  # Otsu
            hist, _ = np.histogram(g, bins=256, range=(0, 256))
            total, sum_all = g.size, float((np.arange(256) * hist).sum())
            wb = sb = 0.0
            best, level = -1.0, 128
            for t in range(256):
                wb += hist[t]
                if wb == 0 or wb == total:
                    continue
                sb += t * hist[t]
                between = wb * (total - wb) * (sb / wb - (sum_all - sb) / (total - wb)) ** 2
                if between > best:
                    best, level = between, t
        white = g > level
    v = np.where(white, 255, 0).astype(np.uint8)
    return Image.fromarray(np.dstack([v, v, v]), "RGB")


def blur(im: Image.Image, sigma: float = 2.0) -> Image.Image:
    return _flat(im, "#808080").filter(ImageFilter.GaussianBlur(sigma))


def unsharp(im: Image.Image, sigma: float = 1.5, amount: float = 1.0) -> Image.Image:
    return _flat(im, "#808080").filter(ImageFilter.UnsharpMask(radius=sigma, percent=int(amount * 100), threshold=0))


def gray(im: Image.Image, bg="#808080") -> Image.Image:
    return ImageOps.grayscale(_flat(im, bg)).convert("RGB")


def invert(im: Image.Image, bg="#808080") -> Image.Image:
    return ImageOps.invert(_flat(im, bg))


def equalize(im: Image.Image, bg="#808080") -> Image.Image:
    return ImageOps.equalize(_flat(im, bg))


def contrast(im: Image.Image, clip: float = 1.0, bg="#808080") -> Image.Image:
    return ImageOps.autocontrast(_flat(im, bg), cutoff=clip)


def posterize(im: Image.Image, levels: int = 4, bg="#808080") -> Image.Image:
    if not 2 <= levels <= 16:
        raise ValueError("levels is 2 to 16")
    a = np.asarray(_flat(im, bg), np.float32)
    q = np.round(a / 255.0 * (levels - 1)) / (levels - 1) * 255.0
    return Image.fromarray(q.astype(np.uint8), "RGB")


def silhouette(im: Image.Image, alpha_min: int = 128, fg="#000000", bg="#ffffff") -> Image.Image:
    solid = np.asarray(im.convert("RGBA"))[..., 3] >= alpha_min
    out = np.empty(solid.shape + (3,), np.uint8)
    out[:] = parse_color(bg)
    out[solid] = parse_color(fg)
    return Image.fromarray(out, "RGB")


def outline(im: Image.Image, alpha_min: int = 128, width: int = 2, lines: str = "dark", overlay: float = 0.0, color="#ff2020") -> Image.Image:
    solid = np.asarray(im.convert("RGBA"))[..., 3] >= alpha_min
    edge = solid & ~erode(solid, max(1, width))  # the inner band of the shape, `width` px wide
    return _look(edge, _flat(im, "#ffffff"), lines, 0, overlay, color)


def flat(im: Image.Image, bg="#ffffff") -> Image.Image:
    return _flat(im, bg)


def coerce(name: str, settings: dict) -> dict:
    """Settings given as text (``{"low": "30", "lines": "light"}``) turned into the numbers, booleans and choices the filter
    takes. Unknown settings and bad values are a ValueError that names the setting."""
    kinds = {p[0]: p for p in PARAMS[name][1]} if name in PARAMS else {}
    if name not in PARAMS:
        raise ValueError(f"no filter called {name!r}; filters: {', '.join(PARAMS)}")
    out = {}
    for k, v in settings.items():
        if k not in kinds:
            raise ValueError(f"filter {name} has no setting {k!r}; settings: {', '.join(kinds)}")
        kind, choices = kinds[k][1], kinds[k][4]
        try:
            if kind == "int":
                out[k] = int(float(v))
            elif kind == "float":
                out[k] = float(v)
            elif kind == "bool":
                out[k] = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")
            elif kind == "choice":
                match = next((c for c in choices if str(c) == str(v)), None)
                if match is None:
                    raise ValueError(f"one of {', '.join(str(c) for c in choices)}")
                out[k] = match
            else:
                out[k] = v
        except ValueError as e:
            raise ValueError(f"{name}: setting {k} should be {e}" if "one of" in str(e) else f"{name}: setting {k} is not a {kind}: {v!r}") from None
    return out


FILTERS = {n: globals()[n] for n in PARAMS}


def apply(im: Image.Image, name: str, **params) -> Image.Image:
    """Run one filter by name with the given settings (anything left out takes its default)."""
    settle(name, params)  # one clear error for a misspelt setting
    return FILTERS[name](im, **params)
