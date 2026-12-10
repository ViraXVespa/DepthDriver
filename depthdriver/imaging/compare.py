"""Compare pictures: pixel diff and heat map, source/target overlay and overlap, side by side, motion."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ._mask import foreground_mask, region_boxes, runs_of


def delta_map(a: Image.Image, b: Image.Image) -> np.ndarray:
    """Per-pixel largest channel difference of two same-size pictures (RGBA). H x W int32."""
    xa = np.asarray(a.convert("RGBA")).astype(np.int32)
    xb = np.asarray(b.convert("RGBA")).astype(np.int32)
    return np.abs(xa - xb).max(axis=2)


def _delta(a, b, ignore):
    delta = delta_map(a, b)
    for l, t, r, bt in ignore or []:
        delta[max(0, int(t)):int(bt) + 1, max(0, int(l)):int(r) + 1] = 0
    return delta


def diff(a: Image.Image, b: Image.Image, tol: int = 0, ignore: list | None = None, merge: int = 8, limit: int = 12) -> dict:
    """Pixel diff. `ignore` is a list of (left, top, right, bottom) rectangles in pixels that never count.

    Returns status (same / changed / size), changed_px, ratio (share of pixels), max_delta, mean_delta,
    score (1.0 = identical), bbox of everything that changed, and regions (the biggest changed areas).
    """
    if a.size != b.size:
        return {"status": "size", "size_a": list(a.size), "size_b": list(b.size), "changed_px": 0, "ratio": 1.0, "score": 0.0}
    delta = _delta(a, b, ignore)
    mask = delta > tol
    n = int(mask.sum())
    res = {"status": "changed" if n else "same", "changed_px": n, "ratio": round(n / mask.size, 6),
           "max_delta": int(delta.max()), "mean_delta": round(float(delta.mean()), 4),
           "score": round(1.0 - float(delta.mean()) / 255.0, 6), "bbox": None, "regions": []}
    if n:
        ys, xs = np.nonzero(mask)
        res["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        res["regions"] = [list(r) for r in region_boxes(mask, merge, limit)]
    return res


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")


def list_pictures(folder, pattern: str = "*", recursive: bool = False) -> dict[str, Path]:
    """{relative name: path} of the pictures in a folder (case-sensitive names, forward slashes), sorted."""
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"not a folder: {folder}")
    it = root.rglob(pattern) if recursive else root.glob(pattern)
    return {p.relative_to(root).as_posix(): p for p in sorted(it) if p.is_file() and p.suffix.lower() in IMAGE_EXTS}


def diff_folders(folder_a, folder_b, tol: int = 0, ignore: list | None = None, pattern: str = "*", recursive: bool = False,
                 max_ratio: float | None = None, heatmap_dir=None, strict: bool = False) -> dict:
    """Diff two folders of pictures, pairing files by name (the same relative path in each).

    `ignore` boxes are (left, top, right, bottom) pixel boxes applied to every pair. Returns `files` (one row per pair:
    name, status, changed_px, ratio, max_delta, bbox), `only_a`, `only_b` (names with no partner), `counts`, and `fail`
    (true when a pair differs in size, a changed pair is over `max_ratio`, or, with `strict`, a name has no partner).
    With `heatmap_dir` every changed pair gets `<name>-heatmap.png` there."""
    from .imgio import load, save
    la, lb = list_pictures(folder_a, pattern, recursive), list_pictures(folder_b, pattern, recursive)
    names = sorted(set(la) & set(lb))
    rows, counts, fail = [], {"same": 0, "changed": 0, "size": 0}, False
    for name in names:
        ia, ib = load(la[name]), load(lb[name])
        res = diff(ia, ib, tol, ignore)
        row = {"name": name, **{k: res[k] for k in ("status", "changed_px", "ratio", "max_delta", "bbox") if k in res}}
        if res["status"] == "size":
            row.update(size_a=res["size_a"], size_b=res["size_b"])
            fail = True
        elif res["status"] == "changed":
            if max_ratio is not None and res["ratio"] > max_ratio:
                row["over_limit"] = True
                fail = True
            if heatmap_dir:
                target = Path(heatmap_dir) / (Path(name).with_suffix("").as_posix() + "-heatmap.png")
                save(heatmap(ia, ib, tol, ignore, boxes_on=True), target)
                row["heatmap"] = str(target)
        counts[res["status"]] += 1
        rows.append(row)
    only_a, only_b = sorted(set(la) - set(lb)), sorted(set(lb) - set(la))
    if strict and (only_a or only_b):
        fail = True
    return {"folders": [str(folder_a), str(folder_b)], "paired": len(names), "counts": {**counts, "only_a": len(only_a), "only_b": len(only_b)},
            "files": rows, "only_a": only_a, "only_b": only_b, "fail": fail}


def heatmap(a: Image.Image, b: Image.Image, tol: int = 0, ignore: list | None = None, boxes_on: bool = False,
            gradient: bool = True) -> Image.Image:
    """`a` dimmed, with changed pixels in red. With `gradient` a bigger difference is a brighter, hotter colour
    (dark red, red, orange, yellow); without it every changed pixel is the same red. `boxes_on` outlines the
    changed regions in yellow."""
    xa = np.asarray(a.convert("RGB"))
    delta = _delta(a, b, ignore)
    mask = delta > tol
    vis = (xa * 0.35).astype(np.uint8)
    if gradient and mask.any():
        t = np.clip(delta[mask].astype(np.float32) / 255.0, 0, 1)
        stops = [0.0, 0.25, 0.6, 1.0]
        ramp = [(120, 0, 0), (255, 40, 40), (255, 150, 0), (255, 255, 0)]
        vis[mask] = np.stack([np.interp(t, stops, [c[k] for c in ramp]) for k in range(3)], axis=-1).astype(np.uint8)
    else:
        vis[mask] = (255, 40, 40)
    out = Image.fromarray(vis, "RGB")
    if boxes_on:
        d = ImageDraw.Draw(out)
        for r in region_boxes(mask):
            d.rectangle((r[0] - 1, r[1] - 1, r[2], r[3]), outline=(255, 220, 0))
    return out


def onion(a: Image.Image, b: Image.Image, opacity: float = 0.5) -> Image.Image:
    """Two same-size pictures blended (onion skin): `b` over `a` at `opacity`."""
    if a.size != b.size:
        raise ValueError(f"onion needs same-size pictures ({a.width}x{a.height} and {b.width}x{b.height})")
    return Image.blend(a.convert("RGBA"), b.convert("RGBA"), float(opacity))


def place(base: Image.Image, ref: Image.Image, opacity: float = 1.0, scale: float = 1.0, anchor_ref=(0.0, 0.0),
          anchor_base=(0.0, 0.0), flip_x: bool = False, nearest: bool = True) -> dict:
    """Source/target overlay: scale `ref`, land its `anchor_ref` pixel on `anchor_base` of `base`, and blend it over the
    whole picture at `opacity` (its own alpha counts; full strength unless the caller asks for less). Returns {"image", "left", "top", "scaled"} where scaled is the
    placed reference as an RGBA array. Scaling is nearest by default (exact pixels); pass nearest=False for smooth."""
    if scale <= 0:
        raise ValueError("scale must be above 0")
    if not 0 < opacity <= 1:
        raise ValueError("opacity is above 0 and up to 1")
    r = ref.convert("RGBA")
    if flip_x:
        r = r.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    sw, sh = max(1, int(round(r.width * scale))), max(1, int(round(r.height * scale)))
    scaled = r.resize((sw, sh), Image.Resampling.NEAREST if nearest else Image.Resampling.LANCZOS)
    sx, sy = sw / r.width, sh / r.height
    left = int(round(anchor_base[0] - (anchor_ref[0] + 0.5) * sx))
    top = int(round(anchor_base[1] - (anchor_ref[1] + 0.5) * sy))
    base_arr = np.array(base.convert("RGBA"), dtype=np.uint8)
    over = np.asarray(scaled)
    height, width = base_arr.shape[:2]
    x0, y0 = max(0, left), max(0, top)
    x1, y1 = min(width, left + sw), min(height, top + sh)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the reference lands outside the picture")
    src = over[y0 - top:y1 - top, x0 - left:x1 - left]
    alpha = ((src[:, :, 3].astype(np.float32) * float(opacity)) / 255.0)[:, :, None]
    dest = base_arr[y0:y1, x0:x1, :3].astype(np.float32)
    base_arr[y0:y1, x0:x1, :3] = (dest * (1.0 - alpha) + src[:, :, :3].astype(np.float32) * alpha).clip(0, 255).astype(np.uint8)
    return {"image": Image.fromarray(base_arr, "RGBA"), "left": left, "top": top, "scaled": over}


def edge_rows(base: Image.Image, scaled: np.ndarray, left: int, top: int, step: int = 8, tol: int = 8, bg=None, fg=None) -> list[dict]:
    """Where the placed reference and the base picture's subject start and end on every `step`-th row:
    [{"y", "ref": [[x0, x1], ...], "base": [[x0, x1], ...]}]. Read it to see which side of the subject is wider."""
    if step < 1:
        raise ValueError("step is a positive row interval")
    arr = np.asarray(base.convert("RGBA"))
    height, width = arr.shape[:2]
    ref_mask = np.zeros((height, width), dtype=bool)
    over_a = scaled[:, :, 3] >= 128
    h, w = over_a.shape
    x0, y0 = max(0, left), max(0, top)
    x1, y1 = min(width, left + w), min(height, top + h)
    ref_mask[y0:y1, x0:x1] = over_a[y0 - top:y1 - top, x0 - left:x1 - left]
    base_mask = foreground_mask(arr, tol, bg, fg)
    both = ref_mask | base_mask
    if not both.any():
        return []
    ys = np.where(both.any(axis=1))[0]
    rows = list(range(int(ys.min()), int(ys.max()) + 1, step))
    if rows[-1] != int(ys.max()):
        rows.append(int(ys.max()))
    return [{"y": y, "ref": [list(r) for r in runs_of(ref_mask[y])], "base": [list(r) for r in runs_of(base_mask[y])]} for y in rows]


def _normalise(mask: np.ndarray, height: int) -> np.ndarray:
    ys, xs = np.nonzero(mask)
    if len(ys) == 0:
        raise ValueError("a picture has no subject (nothing opaque)")
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    wide = max(1, int(round(crop.shape[1] * height / crop.shape[0])))
    img = Image.fromarray(crop.astype(np.uint8) * 255, "L").resize((wide, height), Image.Resampling.NEAREST)
    return np.asarray(img) > 0


def overlap(source: Image.Image, target: Image.Image, height: int = 200, alpha_min: int = 128, align: str = "bbox",
            colors=((255, 0, 0), (0, 255, 0), (255, 255, 0))) -> dict:
    """Source/target silhouette overlap: both subjects are cropped to their box, scaled to one `height` (so a bigger
    canvas is not a bigger subject) and centred; then compared.

    Returns iou (1.0 = same shape), source_only, target_only and both (pixel counts), width_ratio (target / source), and
    "image": source only in colors[0] (red), target only in colors[1] (green), both in colors[2] (yellow), on black.
    align: "bbox" lines the boxes up (default), "none" keeps each subject where it is on a shared canvas (use when
    both pictures are already placed and the same size).
    """
    sm = np.asarray(source.convert("RGBA"))[..., 3] >= alpha_min
    tm = np.asarray(target.convert("RGBA"))[..., 3] >= alpha_min
    if align == "none":
        if sm.shape != tm.shape:
            raise ValueError("align=none needs same-size pictures")
        a, b = sm, tm
    elif align == "bbox":
        a, b = _normalise(sm, height), _normalise(tm, height)
        wide = max(a.shape[1], b.shape[1])

        def centred(m):
            out = np.zeros((height, wide), dtype=bool)
            x = (wide - m.shape[1]) // 2
            out[:, x:x + m.shape[1]] = m
            return out
        a, b = centred(a), centred(b)
    else:
        raise ValueError("align is 'bbox' or 'none'")
    both, only_a, only_b = a & b, a & ~b, b & ~a
    union = int((a | b).sum())
    vis = np.zeros(a.shape + (3,), np.uint8)
    vis[only_a], vis[only_b], vis[both] = colors[0], colors[1], colors[2]
    wa = int(np.flatnonzero(a.any(axis=0)).size)
    wb = int(np.flatnonzero(b.any(axis=0)).size)
    return {"iou": round(int(both.sum()) / union, 4) if union else 1.0, "source_only": int(only_a.sum()),
            "target_only": int(only_b.sum()), "both": int(both.sum()),
            "width_ratio": round(wb / wa, 4) if wa else None, "image": Image.fromarray(vis, "RGB")}


def checker(size: tuple[int, int], sq: int = 8) -> Image.Image:
    """Grey checkerboard (transparency backdrop)."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    v = np.where(((xx // sq) + (yy // sq)) % 2 == 0, 90, 130).astype(np.uint8)
    return Image.fromarray(np.dstack([v, v, v]), "RGB")


def montage(images: list, labels: list | None = None, cols: int | None = None, gap: int = 8, bg=(32, 32, 32),
            cell: tuple[int, int] | None = None) -> Image.Image:
    """Pictures in a grid with a caption above each (side by side, before and after). Cells share one size (the biggest
    picture, or `cell`); smaller pictures sit top-left on a checkerboard so transparency shows."""
    n = len(images)
    if n == 0:
        raise ValueError("a montage needs at least one picture")
    cols = cols or n
    rows = -(-n // cols)
    cw = cell[0] if cell else max(i.width for i in images)
    ch = cell[1] if cell else max(i.height for i in images)
    cap = 14 if labels else 0
    sheet = Image.new("RGB", (cols * cw + (cols + 1) * gap, rows * (ch + cap) + (rows + 1) * gap), bg)
    d = ImageDraw.Draw(sheet)
    for i, im in enumerate(images):
        x, y = gap + (i % cols) * (cw + gap), gap + (i // cols) * (ch + cap + gap)
        if labels:
            d.text((x, y), str(labels[i])[:max(1, cw // 6)], fill=(230, 230, 230))
        rgba = im.convert("RGBA")
        if rgba.size != (cw, ch):
            rgba.thumbnail((cw, ch), Image.Resampling.NEAREST)
        sheet.paste(checker(rgba.size), (x, y + cap))
        sheet.paste(rgba, (x, y + cap), rgba)
    return sheet


def grid_shape(n: int, w: int, h: int, aspect: float = 16 / 9) -> tuple[int, int]:
    """(columns, rows) for `n` cells of w x h so the sheet comes out close to `aspect` (wide)."""
    cols = max(1, min(n, round(((n * w * h * aspect) ** 0.5) / max(1, w))))
    return cols, -(-n // cols)


def compose_group(images: list, labels: list | None = None, max_side: int = 1920, cols: int | None = None,
                  cell: str | tuple[int, int] = "smallest", gap: int = 8) -> Image.Image:
    """One review sheet for a group of pictures (the frames of one area, the views of one subject). Each picture is
    fitted into one cell size ("smallest" picture, "largest" picture, or (w, h)); the columns follow the cell shape
    unless `cols` is given; then the long side is brought within `max_side` (0 keeps full size)."""
    if not images:
        raise ValueError("compose_group needs at least one picture")
    if isinstance(cell, str):
        if cell not in ("smallest", "largest"):
            raise ValueError("cell is smallest, largest or (w, h)")
        pick = min if cell == "smallest" else max
        cell = (pick(im.width for im in images), pick(im.height for im in images))
    if labels is not None and len(labels) != len(images):
        raise ValueError("give one label per picture, or none")
    cols = cols or grid_shape(len(images), cell[0], cell[1])[0]
    sheet = montage([im.copy() for im in images], labels, cols=cols, cell=cell, gap=gap)
    long_side = max(sheet.size)
    if max_side and long_side > max_side:
        k = max_side / long_side
        sheet = sheet.resize((max(1, round(sheet.width * k)), max(1, round(sheet.height * k))), Image.Resampling.NEAREST)
    return sheet


def motion(frames: list, tol: int = 8) -> dict:
    """How much changes between consecutive frames (same size): changed share per step, the box of the change, and
    how many steps are completely still."""
    rows = []
    for i in range(1, len(frames)):
        m = delta_map(frames[i - 1], frames[i]) > tol
        ys, xs = np.nonzero(m)
        rows.append({"frame": i, "changed_pct": round(100.0 * float(m.mean()), 3),
                     "bbox": [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None})
    pcts = [r["changed_pct"] for r in rows]
    return {"frames": len(frames), "rows": rows, "static": sum(p == 0 for p in pcts), "max_pct": max(pcts, default=0.0),
            "mean_pct": round(sum(pcts) / max(1, len(pcts)), 3)}
