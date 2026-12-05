"""Facts about a picture, as plain data: size and content, pixel probes, colour counts, rows of subject runs, element
regions with layout checks, text contrast, a coordinate grid and zoom. Every function returns data a person or an agent
can read; nothing here judges art."""
from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw

from . import compare
from ._mask import foreground_mask, region_boxes, runs_of
from .color import contrast_ratio, delta_e, background_refs
from .crop import bbox
from .imgio import hex_of
from .palette import dominant
from .resize import scale_nearest


def describe(im: Image.Image, n_colors: int = 6) -> dict:
    """Size, how much is opaque, the content box and margins, and the dominant colours."""
    rgba = im.convert("RGBA")
    a = np.asarray(rgba)[..., 3]
    box = bbox(rgba)
    w, h = rgba.size
    return {"size": [w, h], "mode": im.mode, "alpha_pct": round(100.0 * float((a > 0).mean()), 1),
            "partial_alpha_pct": round(100.0 * float(((a > 0) & (a < 255)).mean()), 2), "box": list(box) if box else None,
            "margins": {"left": box[0], "top": box[1], "right": w - box[2], "bottom": h - box[3]} if box else None,
            "palette": [{"color": hex_of(c), "percent": p} for c, p in dominant(rgba, n_colors)]}


def probe(im: Image.Image, points: list[tuple[int, int]]) -> list[dict]:
    """RGBA and hex at each (x, y). A point outside the picture is an error."""
    rgba = im.convert("RGBA")
    out = []
    for x, y in points:
        if not (0 <= x < rgba.width and 0 <= y < rgba.height):
            raise ValueError(f"point {x},{y} is outside the {rgba.width}x{rgba.height} picture")
        r, g, b, a = rgba.getpixel((x, y))
        out.append({"x": x, "y": y, "rgba": [r, g, b, a], "hex": hex_of((r, g, b))})
    return out


def count_matching(im: Image.Image, near=None, tol: int = 8, dark: int | None = None, box=None) -> dict:
    """Count pixels within `tol` of colour `near`, or whose R, G and B are all <= `dark`, inside `box`
    (left, top, right, bottom). Returns count and the bounding box in picture pixels."""
    arr = np.asarray(im.convert("RGBA"))
    l, t, r, b = box or (0, 0, im.width, im.height)
    sub = arr[t:b, l:r]
    if near is not None:
        mask = np.abs(sub[:, :, :3].astype(int) - np.array(near)).max(axis=2) <= tol
    elif dark is not None:
        mask = (sub[:, :, :3] <= dark).all(axis=2)
    else:
        raise ValueError("give a colour (near) or a darkness limit (dark)")
    n = int(mask.sum())
    if not n:
        return {"count": 0, "bbox": None}
    ys, xs = np.nonzero(mask)
    return {"count": n, "bbox": [int(xs.min() + l), int(ys.min() + t), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]}


def spans(im: Image.Image, step: int = 8, tol: int = 8, bg=None, fg=None, box=None) -> dict:
    """The subject row by row: its overall box, then every `step`-th row's runs of subject pixels with the colour at each
    run's centre. Subject = opaque pixels, minus `bg` colour (within tol), keeping only `fg` colour when given."""
    if step < 1:
        raise ValueError("step is a positive row interval")
    arr = np.asarray(im.convert("RGBA"))
    l, t, r, b = box or (0, 0, im.width, im.height)
    sub = arr[t:b, l:r]
    mask = foreground_mask(sub, tol, bg, fg)
    if not mask.any():
        return {"figure": None, "rows": []}
    ys, xs = np.nonzero(mask)
    y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
    rows_i = list(range(y0, y1 + 1, step))
    if rows_i[-1] != y1:
        rows_i.append(y1)
    rows = []
    for y in rows_i:
        runs = []
        for s, e in runs_of(mask[y]):
            px = sub[y, (s + e) // 2, :3]
            runs.append({"x": s + l, "to": e + l, "width": e - s + 1, "color": hex_of(px)})
        rows.append({"y": y + t, "runs": runs})
    return {"figure": {"x": x0 + l, "y": y0 + t, "width": x1 - x0 + 1, "height": y1 - y0 + 1}, "rows": rows}


def content_mask(im: Image.Image, thresh: float = 18.0) -> np.ndarray:
    """True where something is drawn: alpha > 0 on a transparent picture, else colour distance from the border colour."""
    rgba = np.asarray(im.convert("RGBA"))
    if (rgba[..., 3] < 255).any():
        return rgba[..., 3] > 0
    rgb = np.ascontiguousarray(rgba[..., :3])
    return delta_e(rgb, background_refs(rgb, k=1)) > thresh


def regions(im: Image.Image, merge: int = 6, min_area: int = 12, mask: np.ndarray | None = None) -> list[tuple[int, int, int, int]]:
    """Element boxes (left, top, right, bottom), nearby ones merged within `merge` px, in reading order."""
    m = content_mask(im) if mask is None else mask
    bx = region_boxes(m, merge=merge, limit=400, min_area=min_area)
    return sorted(bx, key=lambda b: (b[1] // max(4, merge * 2), b[0]))


def _nested(a, b) -> bool:
    return (a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]) or (b[0] <= a[0] and b[1] <= a[1] and b[2] >= a[2] and b[3] >= a[3])


def _inter(a, b) -> int:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def layout(boxes: list, size: tuple[int, int], safe: float = 0.05, tol: int = 3) -> dict:
    """Layout facts for element boxes on a screen of `size`: off-screen, touching the edge, outside the safe margin
    (`safe` of each side), overlaps (a box fully inside another is not an overlap), near-misses in alignment (edges 1 to
    `tol` px apart), and the gaps between neighbours."""
    w, h = size
    sx, sy = int(w * safe), int(h * safe)
    res = {"count": len(boxes), "offscreen": [], "clipped": [], "outside_safe": [], "overlaps": [], "near_aligned": [], "gaps": {}}
    for i, b in enumerate(boxes):
        if b[0] < 0 or b[1] < 0 or b[2] > w or b[3] > h:
            res["offscreen"].append(i)
        elif b[0] == 0 or b[1] == 0 or b[2] == w or b[3] == h:
            res["clipped"].append(i)
        if b[0] < sx or b[1] < sy or b[2] > w - sx or b[3] > h - sy:
            res["outside_safe"].append(i)
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            ov = _inter(boxes[i], boxes[j])
            if ov and not _nested(boxes[i], boxes[j]):
                res["overlaps"].append([i, j, ov])
    for name, idx in (("left", 0), ("top", 1), ("right", 2), ("bottom", 3)):
        vals = sorted((boxes[i][idx], i) for i in range(len(boxes)))
        for (v1, i1), (v2, i2) in zip(vals, vals[1:]):
            if 0 < v2 - v1 <= tol:
                res["near_aligned"].append([name, i1, i2, v2 - v1])
    for axis, name in ((0, "horizontal"), (1, "vertical")):
        gaps = []
        order = sorted(range(len(boxes)), key=lambda i: boxes[i][axis])
        for a_i, b_i in zip(order, order[1:]):
            a, b = boxes[a_i], boxes[b_i]
            cross = min(a[3 - axis], b[3 - axis]) - max(a[1 - axis], b[1 - axis])
            g = b[axis] - a[axis + 2]
            if cross > 0 and g >= 0:
                gaps.append(g)
        if gaps:
            res["gaps"][name] = {"values": gaps[:20], "min": min(gaps), "max": max(gaps), "spread": max(gaps) - min(gaps)}
    return res


def annotate(im: Image.Image, boxes: list, res: dict | None = None) -> Image.Image:
    """Boxes numbered on a copy: green fine, red off-screen or clipped, orange overlapping."""
    out = im.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    bad = set(res["offscreen"] + res["clipped"]) if res else set()
    ov = {k for t in res["overlaps"] for k in t[:2]} if res else set()
    for i, b in enumerate(boxes):
        col = (255, 60, 60) if i in bad else (255, 160, 0) if i in ov else (0, 220, 90)
        d.rectangle((b[0], b[1], b[2] - 1, b[3] - 1), outline=col)
        d.text((b[0] + 2, b[1] + 1), str(i), fill=col)
    return out


def contrast(im: Image.Image, box: tuple, large: bool = False) -> dict:
    """WCAG contrast of the two dominant colours in a box (text on its background): the most common colour is the
    background; the colour furthest from it with a real share is the text. Needs 4.5:1 (3:1 for large text)."""
    crop = np.asarray(im.convert("RGB").crop(box))
    px = crop.reshape(-1, 3)
    q = (px >> 3).astype(np.int32)
    key = q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2]
    vals, cnt = np.unique(key, return_counts=True)
    bg = tuple(int(v) for v in px[key == vals[cnt.argmax()]].mean(axis=0).round())
    need = 3.0 if large else 4.5
    d = delta_e(px.reshape(1, -1, 3), [bg])[0]
    far = d >= 25
    if far.sum() < max(3, 0.01 * len(px)):
        return {"box": list(box), "bg": hex_of(bg), "fg": None, "ratio": 1.0, "need": need, "pass": False, "note": "no distinct foreground"}
    fg = tuple(int(v) for v in px[far][d[far] >= np.percentile(d[far], 70)].mean(axis=0).round())
    r = contrast_ratio(fg, bg)
    return {"box": list(box), "bg": hex_of(bg), "fg": hex_of(fg), "ratio": round(r, 2), "need": need, "pass": bool(r >= need)}


def grid_overlay(im: Image.Image, step: int = 100, color=(255, 255, 0)) -> Image.Image:
    """The picture with a labeled coordinate grid every `step` px, to read positions off it."""
    out = im.convert("RGB").copy()
    d = ImageDraw.Draw(out, "RGBA")
    for x in range(0, out.width, step):
        d.line((x, 0, x, out.height), fill=tuple(color) + (110,))
        d.text((x + 2, 2), str(x), fill=tuple(color) + (255,))
    for y in range(0, out.height, step):
        d.line((0, y, out.width, y), fill=tuple(color) + (110,))
        d.text((2, y + 2), str(y), fill=tuple(color) + (255,))
    return out


def zoom(im: Image.Image, box: tuple, factor: int = 4, label: bool = True) -> Image.Image:
    """A box cut out and enlarged with nearest neighbour (exact pixels) on a checkerboard."""
    crop = im.convert("RGBA").crop(box)
    big = scale_nearest(crop, factor)
    out = Image.new("RGB", big.size, (0, 0, 0))
    out.paste(compare.checker(big.size), (0, 0))
    out.paste(big, (0, 0), big)
    if label:
        ImageDraw.Draw(out).text((2, 2), f"{box[0]},{box[1]} x{factor}", fill=(255, 255, 0))
    return out
