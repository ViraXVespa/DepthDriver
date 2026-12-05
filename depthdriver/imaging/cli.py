"""``dd img <tool>``: the image tools on the command line.

Every tool reads pictures, prints a short plain result (or JSON with --json, for agents and scripts), and writes any new
picture under ./dd-img-out/ unless --out says where. Exit codes: 0 done, 1 a check failed (a diff over its limit, low
contrast, a visible seam), 2 a bad argument or unreadable picture, 3 the tool needs the optional OpenCV extra.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import NeedsOpenCV
from . import imgio
from .imgio import hex_of, parse_box, parse_color, parse_point, parse_size

OUT_DIR = "dd-img-out"


class Fail(Exception):
    """A check failed; the result is still printed. Exit code 1."""


def _out(args, src, tool: str, suffix: str = ".png") -> Path:
    if getattr(args, "out", None):
        return Path(args.out)
    stem = Path(src).stem if src else tool
    return Path(OUT_DIR) / f"{stem}-{tool}{suffix}"


def _save(im, path: Path) -> str:
    return str(imgio.save(im, path))


def _boxes(items, size=None):
    return [parse_box(t, size) for t in items or []]


# ------------------------------------------------------------------ look

def t_info(a):
    from . import look
    return look.describe(imgio.load(a.image), a.colors)


def t_probe(a):
    from . import look
    return {"points": look.probe(imgio.load(a.image), [tuple(int(v) for v in parse_point(p)) for p in a.points])}


def t_count(a):
    from . import look
    im = imgio.load(a.image)
    box = parse_box(a.box, im.size) if a.box else None
    return look.count_matching(im, near=parse_color(a.near) if a.near else None, tol=a.tol, dark=a.dark, box=box)


def t_spans(a):
    from . import look
    im = imgio.load(a.image)
    return look.spans(im, a.step, a.tol, parse_color(a.bg) if a.bg else None, parse_color(a.fg) if a.fg else None,
                      parse_box(a.box, im.size) if a.box else None)


def t_regions(a):
    from . import look
    im = imgio.load(a.image)
    boxes = look.regions(im, a.merge, a.min_area)
    res = look.layout(boxes, im.size, a.safe)
    out = {"boxes": [list(b) for b in boxes], **res}
    if a.out or a.annotate:
        out["outputs"] = [_save(look.annotate(im, boxes, res), _out(a, a.image, "regions"))]
    return out


def t_contrast(a):
    from . import look
    im = imgio.load(a.image)
    res = look.contrast(im, parse_box(a.box, im.size), a.large)
    if not res["pass"]:
        res["fail"] = True
    return res


def t_gridlines(a):
    from . import look
    return {"outputs": [_save(look.grid_overlay(imgio.load(a.image), a.step), _out(a, a.image, "gridlines"))]}


# ------------------------------------------------------------------ crop, pad, fit, scale

def t_crop(a):
    from . import crop, look
    im = imgio.load(a.image)
    box = parse_box(a.box, im.size)
    out = crop.crop(im, box, a.pad)
    if a.zoom > 1:
        out = look.zoom(im, box, a.zoom, label=False).convert("RGBA") if a.checker else out.resize((out.width * a.zoom, out.height * a.zoom), 0)
    return {"box": list(box), "size": list(out.size), "outputs": [_save(out, _out(a, a.image, "crop"))]}


def t_trim(a):
    from . import crop
    im = imgio.load(a.image)
    out = crop.trim(im, a.pad, a.alpha_min, parse_color(a.bg) if a.bg else None, a.tol)
    return {"before": list(im.size), "after": list(out.size), "outputs": [_save(out, _out(a, a.image, "trim"))]}


def t_pad(a):
    from . import crop
    im = imgio.load(a.image)
    color = parse_color(a.color) + (255,) if a.color else (0, 0, 0, 0)
    if a.to:
        out = crop.pad_to(im, parse_size(a.to), a.anchor, color)
    else:
        every = a.all or 0
        out = crop.pad(im, a.left if a.left is not None else every, a.top if a.top is not None else every,
                       a.right if a.right is not None else every, a.bottom if a.bottom is not None else every, color)
    return {"before": list(im.size), "after": list(out.size), "outputs": [_save(out, _out(a, a.image, "pad"))]}


def t_fit(a):
    from . import crop
    im = imgio.load(a.image)
    out = crop.fit(im, parse_size(a.size), a.margin, a.anchor, a.alpha_min)
    return {"before": list(im.size), "after": list(out.size), "outputs": [_save(out, _out(a, a.image, "fit"))]}


def t_despeckle(a):
    from . import clean
    im = imgio.load(a.image)
    if a.min_area:
        out, n = clean.drop_specks(im, a.min_area, a.alpha_min)
        res = {"specks_removed": n}
    else:
        out, res = clean.keep_largest(im, a.alpha_min), {"kept": "largest mass"}
    res["outputs"] = [_save(out, _out(a, a.image, "despeckle"))]
    return res


def t_flip(a):
    from . import crop
    return {"outputs": [_save(crop.flip(imgio.load(a.image), not a.vertical), _out(a, a.image, "flip"))]}


def t_scale(a):
    from . import resize
    im = imgio.load(a.image)
    if a.size:
        size = parse_size(a.size)
    elif a.factor:
        size = (max(1, round(im.width * a.factor)), max(1, round(im.height * a.factor)))
    elif a.max:
        s = a.max / max(im.size)
        size = (max(1, round(im.width * s)), max(1, round(im.height * s))) if s < 1 else im.size
    else:
        raise ValueError("give --size, --factor or --max")
    out = resize.scale_to(im, size, a.method, a.alpha)
    return {"before": list(im.size), "after": list(out.size), "method": a.method, "outputs": [_save(out, _out(a, a.image, "scale"))]}


def t_alpha(a):
    from . import resize
    return {"outputs": [_save(resize.alpha_policy(imgio.load(a.image), a.policy), _out(a, a.image, "alpha"))]}


# ------------------------------------------------------------------ palette

def t_palette(a):
    from . import palette
    im = imgio.load(a.image)
    return {"colors_used": palette.count_colors(im), "dominant": [{"color": hex_of(c), "percent": p} for c, p in palette.dominant(im, a.colors)]}


def t_snap(a):
    from . import palette
    im = imgio.load(a.image)
    if a.quantize:
        out = palette.quantize(im, a.quantize)
        used = palette.count_colors(out)
    else:
        spec = a.palette or a.palette_file
        if not spec:
            raise ValueError("give --palette '#rrggbb,...', --palette-file FILE or --quantize N")
        cols = palette.load_palette(spec)
        out = palette.snap(im, cols, a.space)
        used = len(cols)
    return {"palette_size": used, "outputs": [_save(out, _out(a, a.image, "snap"))]}


# ------------------------------------------------------------------ compare

def _pair(a):
    return imgio.load(a.a), imgio.load(a.b)


def t_diff(a):
    from . import compare
    ia, ib = _pair(a)
    ign = _boxes(a.ignore, ia.size)
    res = compare.diff(ia, ib, a.tol, ign)
    if res["status"] == "changed" and a.heatmap:
        res["outputs"] = [_save(compare.heatmap(ia, ib, a.tol, ign, boxes_on=True), Path(a.heatmap))]
    if res["status"] == "size" or (a.max_ratio is not None and res["ratio"] > a.max_ratio):
        res["fail"] = True
    return res


def t_heatmap(a):
    from . import compare
    ia, ib = _pair(a)
    if ia.size != ib.size:
        raise ValueError(f"pictures differ in size ({ia.width}x{ia.height} and {ib.width}x{ib.height})")
    ign = _boxes(a.ignore, ia.size)
    res = compare.diff(ia, ib, a.tol, ign)
    res["outputs"] = [_save(compare.heatmap(ia, ib, a.tol, ign, boxes_on=a.boxes, gradient=not a.flat), _out(a, a.b, "heatmap"))]
    return res


def t_overlay(a):
    from . import compare
    base, ref = imgio.load(a.base), imgio.load(a.ref)
    placed = compare.place(base, ref, a.opacity, a.scale, parse_point(a.anchor_ref), parse_point(a.anchor_base), a.flip_x, not a.smooth)
    res = {"scale": a.scale, "opacity": a.opacity, "left": placed["left"], "top": placed["top"],
           "size": [placed["scaled"].shape[1], placed["scaled"].shape[0]]}
    if a.rows:
        res["rows"] = compare.edge_rows(base, placed["scaled"], placed["left"], placed["top"], a.step, a.tol)
    res["outputs"] = [_save(placed["image"], _out(a, a.base, "overlay"))]
    return res


def t_overlap(a):
    from . import compare
    src, tgt = imgio.load(a.source), imgio.load(a.target)
    res = compare.overlap(src, tgt, a.height, a.alpha_min, a.align)
    img = res.pop("image")
    res["outputs"] = [_save(img, _out(a, a.target, "overlap"))]
    if a.min_iou is not None and res["iou"] < a.min_iou:
        res["fail"] = True
    return res


def t_onion(a):
    from . import compare
    ia, ib = _pair(a)
    return {"outputs": [_save(compare.onion(ia, ib, a.opacity), _out(a, a.a, "onion"))]}


def t_montage(a):
    from . import compare
    ims = [imgio.load(p) for p in a.images]
    labels = a.labels.split(",") if a.labels else [Path(p).stem for p in a.images]
    out = compare.montage(ims, labels, a.cols, a.gap, cell=parse_size(a.cell) if a.cell else None)
    return {"count": len(ims), "size": list(out.size), "outputs": [_save(out, _out(a, a.images[0], "montage"))]}


def t_motion(a):
    from . import compare
    return compare.motion([imgio.load(p) for p in a.images], a.tol)


# ------------------------------------------------------------------ stack, sheets, frames

def t_stack(a):
    from . import stack
    layers = [imgio.load(p) for p in a.layers]
    offsets = [tuple(int(v) for v in parse_point(o)) for o in a.offset] if a.offset else None
    if offsets and len(offsets) != len(layers):
        raise ValueError(f"{len(layers)} layers need {len(layers)} --offset values (one each, bottom to top)")
    out = stack.restack(layers, offsets, parse_size(a.size) if a.size else None)
    return {"layers": len(layers), "size": list(out.size), "outputs": [_save(out, _out(a, a.layers[0], "stack"))]}


def t_sheet(a):
    from . import stack
    frames = [imgio.load(p) for p in a.frames]
    sheet, meta = stack.pack_sheet(frames, a.cols, parse_size(a.cell) if a.cell else None, a.gap, parse_color(a.bg) + (255,) if a.bg else (0, 0, 0, 0))
    meta["outputs"] = [_save(sheet, _out(a, a.frames[0], "sheet"))]
    return meta


def t_split(a):
    from . import stack
    sheet = imgio.load(a.sheet)
    rows = a.rows or 1
    frames = stack.unpack_sheet(sheet, a.cols, rows, parse_size(a.cell) if a.cell else None, a.gap, a.count)
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / f"{Path(a.sheet).stem}-frames"
    outs = [_save(f, d / f"{Path(a.sheet).stem}-{i:02d}.png") for i, f in enumerate(frames)]
    return {"frames": len(frames), "cell": list(frames[0].size), "outputs": outs}


def t_align(a):
    from . import stack
    frames = [imgio.load(p) for p in a.frames]
    ref = imgio.load(a.ref) if a.ref else None
    out, shifts = stack.align(frames, a.mode, ref, a.alpha_min)
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / "aligned"
    outs = [_save(f, d / Path(p).name) for f, p in zip(out, a.frames)]
    return {"mode": a.mode, "shifts": shifts, "outputs": outs}


# ------------------------------------------------------------------ key, tiles

def t_key(a):
    from . import key
    im = imgio.load(a.image)
    kw = {"tol": a.tol, "soft": a.soft, "band": a.band, "hue": a.hue, "debug": a.debug_dir, "name": Path(a.image).stem}
    kw = {k: v for k, v in kw.items() if v is not None}
    out, stats = key.key(im, parse_color(a.colour) if a.colour else None, a.method, **kw)
    stats["outputs"] = [_save(out, _out(a, a.image, "keyed"))]
    if stats.get("colour") is None and stats.get("plate", 1) is None:
        stats["note"] = "no plate found on the border; the picture is unchanged"
    return stats


def t_plate(a):
    from . import key
    im = imgio.load(a.image)
    out = key.remap_plate(im, parse_color(a.colour) if a.colour else None, parse_color(a.to), a.tol)
    return {"to": hex_of(parse_color(a.to)), "outputs": [_save(out, _out(a, a.image, "plate"))]}


def t_seamless(a):
    from . import tile
    im = imgio.load(a.image)
    out = tile.make_seamless(im, a.blend)
    res = {"before": tile.seam_score(im), "after": tile.seam_score(out)}
    outs = [_save(out, _out(a, a.image, "seamless"))]
    if a.preview:
        outs.append(_save(tile.tiled(out, 2, 2), Path(a.preview)))
    res["outputs"] = outs
    return res


def t_seams(a):
    from . import tile
    res = tile.seam_score(imgio.load(a.image))
    if res["verdict"] == "seam":
        res["fail"] = True
    return res


def t_pixelgrid(a):
    from . import pixelgrid
    im = imgio.load(a.image)
    res = pixelgrid.detect_pitch(im)
    if not a.detect_only:
        g = pixelgrid.detect(im, a.seed)
        res["cells"] = [len(g["x"][2]) - 1, len(g["y"][2]) - 1]
        outs = []
        if a.sample:
            small = pixelgrid.sample(im, g)
            outs.append(_save(small, Path(a.sample)))
            if a.fill:
                outs.append(_save(pixelgrid.fill(small, g, im.size), Path(a.fill)))
        res["outputs"] = outs
    return res


# ------------------------------------------------------------------ OpenCV

def t_find(a):
    from . import cv
    return {"matches": cv.find(imgio.load(a.image), imgio.load(a.template), a.threshold, a.limit)}


def t_edges(a):
    from . import cv
    return cv.edges(imgio.load(a.image))


def t_sharpness(a):
    from . import cv
    return cv.sharpness(imgio.load(a.image))


def t_rim(a):
    from . import cv
    res = cv.rim_tint(imgio.load(a.image), a.hue, a.hue_tol)
    res.pop("mask")
    if res["verdict"] == "check":
        res["fail"] = True
    return res


# ------------------------------------------------------------------ registry

def _a(p, *flags, **kw):
    p.add_argument(*flags, **kw)


def _image(p, name="image"):
    p.add_argument(name, help="a picture file")


def _out_flag(p):
    p.add_argument("--out", help=f"where to write the new picture (default {OUT_DIR}/NAME-TOOL.png)")


TOOLS: list[tuple[str, str, str, callable, callable]] = []  # (group, name, help, setup, run)


def tool(group: str, name: str, help: str, run, setup=None):
    TOOLS.append((group, name, help, setup or (lambda p: None), run))


def _setup_info(p):
    _image(p); _a(p, "--colors", type=int, default=6, help="how many dominant colours to list (default 6)")


def _setup_probe(p):
    _image(p); _a(p, "points", nargs="+", metavar="X,Y", help="pixels to read, origin top left")


def _setup_count(p):
    _image(p); _a(p, "--near", metavar="COLOR", help="count pixels within --tol of this colour (#rrggbb)")
    _a(p, "--tol", type=int, default=8, help="colour tolerance, per channel (default 8)")
    _a(p, "--dark", type=int, help="count pixels whose R, G and B are all at most this")
    _a(p, "--box", metavar="X,Y,W,H", help="only look inside this box")


def _setup_spans(p):
    _image(p); _a(p, "--step", type=int, default=8, help="row interval (default 8)")
    _a(p, "--tol", type=int, default=8); _a(p, "--bg", metavar="COLOR", help="ignore pixels near this colour")
    _a(p, "--fg", metavar="COLOR", help="keep only pixels near this colour"); _a(p, "--box", metavar="X,Y,W,H")


def _setup_regions(p):
    _image(p); _a(p, "--merge", type=int, default=6, help="join elements closer than this many px (default 6)")
    _a(p, "--min-area", type=int, default=12); _a(p, "--safe", type=float, default=0.05, help="safe margin as a share of each side")
    _a(p, "--annotate", action="store_true", help="also write the numbered picture"); _out_flag(p)


def _setup_contrast(p):
    _image(p); _a(p, "--box", required=True, metavar="X,Y,W,H", help="the text and its background"); _a(p, "--large", action="store_true", help="large text needs 3:1 instead of 4.5:1")


def _setup_grid(p):
    _image(p); _a(p, "--step", type=int, default=100); _out_flag(p)


def _setup_crop(p):
    _image(p); _a(p, "--box", required=True, metavar="X,Y,W,H"); _a(p, "--pad", type=int, default=0, help="grow the box by this many px")
    _a(p, "--zoom", type=int, default=1, help="enlarge by this whole number (nearest neighbour, exact pixels)")
    _a(p, "--checker", action="store_true", help="with --zoom, show transparency on a checkerboard"); _out_flag(p)


def _setup_trim(p):
    _image(p); _a(p, "--pad", type=int, default=0, help="keep this many px of margin")
    _a(p, "--alpha-min", type=int, default=1, help="alpha that counts as content (default 1)")
    _a(p, "--bg", metavar="COLOR", help="trim a flat background colour instead of transparency"); _a(p, "--tol", type=int, default=0); _out_flag(p)


def _setup_pad(p):
    _image(p); _a(p, "--all", type=int, help="margin on every side")
    for s in ("left", "top", "right", "bottom"):
        _a(p, f"--{s}", type=int, help=f"{s} margin (overrides --all)")
    _a(p, "--to", metavar="WxH", help="instead: place the picture, unscaled, on a canvas of this size")
    _a(p, "--anchor", choices=["center", "top", "bottom"], default="center"); _a(p, "--color", metavar="COLOR", help="margin colour (default transparent)"); _out_flag(p)


def _setup_fit(p):
    _image(p); _a(p, "--size", required=True, metavar="WxH", help="canvas size, e.g. 128 or 128x192")
    _a(p, "--margin", type=int, default=0); _a(p, "--anchor", choices=["center", "top", "bottom"], default="center")
    _a(p, "--alpha-min", type=int, default=24, help="faint pixels below this alpha do not count as the subject"); _out_flag(p)


def _setup_despeckle(p):
    _image(p); _a(p, "--min-area", type=int, help="clear every separate mass smaller than this many px (default: keep only the largest mass)")
    _a(p, "--alpha-min", type=int, default=128, help="alpha that counts as solid (default 128)"); _out_flag(p)


def _setup_flip(p):
    _image(p); _a(p, "--vertical", action="store_true", help="flip top to bottom instead of left to right"); _out_flag(p)


def _setup_scale(p):
    _image(p); g = p.add_mutually_exclusive_group()
    g.add_argument("--size", metavar="WxH"); g.add_argument("--factor", type=float); g.add_argument("--max", type=int, help="longest side at most this")
    _a(p, "--method", choices=["area", "nearest", "detail", "keep-interior"], default="area",
       help="area (smooth, no fringes), nearest (exact pixels), detail (keeps thin lines), keep-interior (needs OpenCV)")
    _a(p, "--alpha", choices=["soft", "crisp", "hard"], help="then apply an edge rule to alpha"); _out_flag(p)


def _setup_alpha(p):
    _image(p); _a(p, "--policy", choices=["soft", "crisp", "hard"], default="crisp"); _out_flag(p)


def _setup_palette(p):
    _image(p); _a(p, "--colors", type=int, default=8)


def _setup_snap(p):
    _image(p); _a(p, "--palette", metavar="COLORS", help="'#1a1c2c,#5d275d,...'"); _a(p, "--palette-file", metavar="FILE", help="a .hex or .txt file, one colour per line")
    _a(p, "--quantize", type=int, metavar="N", help="instead: reduce to N colours chosen from the picture")
    _a(p, "--space", choices=["lab", "rgb"], default="lab", help="how closeness is measured"); _out_flag(p)


def _setup_diff(p):
    p.add_argument("a", help="before"); p.add_argument("b", help="after")
    _a(p, "--tol", type=int, default=0, help="per-channel difference that still counts as the same")
    _a(p, "--ignore", action="append", metavar="X,Y,W,H", help="a box that never counts (repeatable)")
    _a(p, "--max-ratio", type=float, help="exit 1 when more than this share of pixels changed")
    _a(p, "--heatmap", metavar="PNG", help="also write the heat map here")


def _setup_heatmap(p):
    p.add_argument("a", help="before"); p.add_argument("b", help="after")
    _a(p, "--tol", type=int, default=0); _a(p, "--ignore", action="append", metavar="X,Y,W,H")
    _a(p, "--boxes", action="store_true", help="outline the changed regions"); _a(p, "--flat", action="store_true", help="one red instead of a hot gradient"); _out_flag(p)


def _setup_overlay(p):
    p.add_argument("base", help="the picture to draw on (the target)"); p.add_argument("ref", help="the picture laid over it (the source)")
    _a(p, "--anchor-ref", required=True, metavar="X,Y", help="a pixel on the source that lands on --anchor-base")
    _a(p, "--anchor-base", required=True, metavar="X,Y", help="the pixel on the base that receives it")
    _a(p, "--scale", type=float, default=1.0, help="scale the source first"); _a(p, "--opacity", type=float, default=0.5)
    _a(p, "--flip-x", action="store_true", help="mirror the source first"); _a(p, "--smooth", action="store_true", help="smooth scaling instead of exact pixels")
    _a(p, "--rows", action="store_true", help="also list where each subject starts and ends, row by row")
    _a(p, "--step", type=int, default=8); _a(p, "--tol", type=int, default=8); _out_flag(p)


def _setup_overlap(p):
    p.add_argument("source"); p.add_argument("target")
    _a(p, "--height", type=int, default=200, help="both subjects are scaled to this height before comparing")
    _a(p, "--alpha-min", type=int, default=128); _a(p, "--align", choices=["bbox", "none"], default="bbox")
    _a(p, "--min-iou", type=float, help="exit 1 when the shapes overlap less than this (0-1)"); _out_flag(p)


def _setup_onion(p):
    p.add_argument("a"); p.add_argument("b"); _a(p, "--opacity", type=float, default=0.5); _out_flag(p)


def _setup_montage(p):
    p.add_argument("images", nargs="+"); _a(p, "--labels", help="comma-separated captions (default: file names)")
    _a(p, "--cols", type=int); _a(p, "--gap", type=int, default=8); _a(p, "--cell", metavar="WxH"); _out_flag(p)


def _setup_motion(p):
    p.add_argument("images", nargs="+", help="frames in order, all the same size"); _a(p, "--tol", type=int, default=8)


def _setup_stack(p):
    p.add_argument("layers", nargs="+", help="bottom layer first"); _a(p, "--size", metavar="WxH", help="canvas size, when layers differ in size")
    _a(p, "--offset", action="append", metavar="X,Y", help="where each layer goes (repeat once per layer, with --size)"); _out_flag(p)


def _setup_sheet(p):
    p.add_argument("frames", nargs="+"); _a(p, "--cols", type=int, help="frames per row (default: all in one row)")
    _a(p, "--cell", metavar="WxH"); _a(p, "--gap", type=int, default=0); _a(p, "--bg", metavar="COLOR"); _out_flag(p)


def _setup_split(p):
    p.add_argument("sheet"); _a(p, "--cols", type=int, required=True); _a(p, "--rows", type=int, default=1)
    _a(p, "--cell", metavar="WxH"); _a(p, "--gap", type=int, default=0); _a(p, "--count", type=int, help="keep only the first N cells")
    _a(p, "--out-dir")


def _setup_align(p):
    p.add_argument("frames", nargs="+"); _a(p, "--mode", choices=["baseline", "top", "center-x", "mass-x"], default="baseline")
    _a(p, "--ref", help="line everything up with this picture"); _a(p, "--alpha-min", type=int, default=8); _a(p, "--out-dir")


def _setup_key(p):
    _image(p); _a(p, "--colour", "--color", dest="colour", metavar="COLOR", help="the background colour to remove (default: found on the border)")
    _a(p, "--method", choices=["auto", "simple", "staged"], default="auto", help="staged needs OpenCV; auto uses it when installed")
    _a(p, "--tol", type=float, help="simple: colour distance that is fully clear"); _a(p, "--soft", type=float, help="simple: width of the soft edge")
    _a(p, "--band", type=int, help="staged: edge band width in px"); _a(p, "--hue", type=float, help="look for a background near this hue (degrees)")
    _a(p, "--debug-dir", help="staged: write the plate, trimap and alpha pictures here"); _out_flag(p)


def _setup_plate(p):
    _image(p); _a(p, "--colour", "--color", dest="colour", metavar="COLOR"); _a(p, "--to", default="#FF00FF", metavar="COLOR", help="the exact colour to repaint it as")
    _a(p, "--tol", type=float, default=24.0); _out_flag(p)


def _setup_seamless(p):
    _image(p); _a(p, "--blend", type=int, default=10, help="cross-fade band around the seam, px"); _a(p, "--preview", metavar="PNG", help="also write a 2x2 tiled preview"); _out_flag(p)


def _setup_pixelgrid(p):
    _image(p); _a(p, "--seed", type=float, help="the cell size, if you know it")
    _a(p, "--detect-only", action="store_true", help="only report the uniform cell size")
    _a(p, "--sample", metavar="PNG", help="write one pixel per cell"); _a(p, "--fill", metavar="PNG", help="with --sample: write it back at full size on the found cells")


def _setup_find(p):
    _image(p); p.add_argument("template", help="the picture to look for"); _a(p, "--threshold", type=float, default=0.9); _a(p, "--limit", type=int, default=8)


def _setup_rim(p):
    _image(p); _a(p, "--hue", type=float, required=True, help="the removed background's hue in degrees (magenta 300, green 120, blue 220)")
    _a(p, "--hue-tol", type=float, default=40.0)


tool("Look at a picture", "info", "size, content box, margins, dominant colours", t_info, _setup_info)
tool("Look at a picture", "probe", "the colour at given pixels", t_probe, _setup_probe)
tool("Look at a picture", "count", "count pixels near a colour or darker than a limit", t_count, _setup_count)
tool("Look at a picture", "spans", "the subject row by row: runs of pixels and their colours", t_spans, _setup_spans)
tool("Look at a picture", "regions", "find the elements on a screen and check layout (edges, overlaps, gaps)", t_regions, _setup_regions)
tool("Look at a picture", "contrast", "text contrast ratio in a box (WCAG)", t_contrast, _setup_contrast)
tool("Look at a picture", "gridlines", "draw a labeled coordinate grid over a picture", t_gridlines, _setup_grid)
tool("Cut and fit", "crop", "cut out a box, optionally enlarged", t_crop, _setup_crop)
tool("Cut and fit", "trim", "cut away empty margins", t_trim, _setup_trim)
tool("Cut and fit", "pad", "add margins or place a picture on a bigger canvas", t_pad, _setup_pad)
tool("Cut and fit", "fit", "scale the subject to fit a canvas, centred or standing on the bottom edge", t_fit, _setup_fit)
tool("Cut and fit", "despeckle", "keep only the main mass of a cut-out, or clear small specks", t_despeckle, _setup_despeckle)
tool("Cut and fit", "flip", "mirror a picture", t_flip, _setup_flip)
tool("Cut and fit", "scale", "resize with a named method (smooth, exact pixels, thin-line safe)", t_scale, _setup_scale)
tool("Cut and fit", "alpha", "apply a soft, crisp or hard edge rule to transparency", t_alpha, _setup_alpha)
tool("Colour", "palette", "dominant colours and how many colours are used", t_palette, _setup_palette)
tool("Colour", "snap", "repaint to a palette, or reduce to N colours", t_snap, _setup_snap)
tool("Compare", "diff", "count and locate changed pixels between two pictures", t_diff, _setup_diff)
tool("Compare", "heatmap", "a heat map of what changed between two pictures", t_heatmap, _setup_heatmap)
tool("Compare", "overlay", "lay a source picture over a target at a scale and anchor point", t_overlay, _setup_overlay)
tool("Compare", "overlap", "compare two silhouettes: shape overlap score and a red/green/yellow picture", t_overlap, _setup_overlap)
tool("Compare", "onion", "blend two same-size pictures (onion skin)", t_onion, _setup_onion)
tool("Compare", "montage", "pictures side by side with captions", t_montage, _setup_montage)
tool("Compare", "motion", "how much changes from frame to frame", t_motion, _setup_motion)
tool("Stack and frames", "stack", "stack layers into one picture", t_stack, _setup_stack)
tool("Stack and frames", "sheet", "pack frames into a sheet", t_sheet, _setup_sheet)
tool("Stack and frames", "split", "cut a sheet into frames", t_split, _setup_split)
tool("Stack and frames", "align", "line frames up on a baseline or centre so a loop does not wobble", t_align, _setup_align)
tool("Key and tiles", "key", "remove a flat coloured background (chroma key, any colour)", t_key, _setup_key)
tool("Key and tiles", "plate", "repaint a flat background as one exact colour", t_plate, _setup_plate)
tool("Key and tiles", "seamless", "make a picture tile without a seam", t_seamless, _setup_seamless)
tool("Key and tiles", "seams", "check how visible the seam is when a picture repeats", t_seams, lambda p: _image(p))
tool("Key and tiles", "pixelgrid", "find the cell grid of art made of cells; read or clean it", t_pixelgrid, _setup_pixelgrid)
tool("OpenCV checks (optional extra)", "find", "find where a small picture appears in a bigger one", t_find, _setup_find)
tool("OpenCV checks (optional extra)", "edges", "edge density", t_edges, lambda p: _image(p))
tool("OpenCV checks (optional extra)", "sharpness", "how sharp a picture is", t_sharpness, lambda p: _image(p))
tool("OpenCV checks (optional extra)", "rim", "check a cut-out for a leftover coloured fringe", t_rim, _setup_rim)


def render_text(res: dict) -> str:
    lines = []
    for k, v in res.items():
        if k in ("outputs", "fail", "ok"):
            continue
        if isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(",", ":"))
        lines.append(f"{k}: {v}")
    for o in res.get("outputs", []):
        lines.append(f"wrote {o}")
    return "\n".join(lines)


def _epilog() -> str:
    groups: dict[str, list] = {}
    for g, n, h, _s, _r in TOOLS:
        groups.setdefault(g, []).append((n, h))
    out = ["tools:"]
    for g, items in groups.items():
        out.append(f"\n  {g}")
        out += [f"    {n:10} {h}" for n, h in items]
    out.append("\nEvery tool takes --json for machine-readable output. Run `dd img TOOL --help` for its options.")
    return "\n".join(out)


def add_parser(sub) -> None:
    p = sub.add_parser("img", help="image tools: crop, stack, compare, key, palette, ... (dd img --help)",
                       description="Image tools for the non-generative steps of a pipeline.", epilog=_epilog(),
                       formatter_class=argparse.RawDescriptionHelpFormatter)
    isub = p.add_subparsers(dest="tool", metavar="TOOL", title=None)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="print the result as JSON")
    for _g, name, help_, setup, run in TOOLS:
        s = isub.add_parser(name, description=help_[0].upper() + help_[1:] + ".", parents=[common])
        setup(s)
        s.set_defaults(img_run=run)
    p.set_defaults(fn=_main)


def _main(args) -> int:
    run = getattr(args, "img_run", None)
    if run is None:
        print(_epilog())
        return 0
    as_json = bool(getattr(args, "json", False))
    try:
        res = run(args)
        failed = bool(res.pop("fail", False))
        if as_json:
            print(json.dumps({"ok": not failed, "tool": args.tool, **res}, indent=2))
        else:
            print(render_text(res))
            if failed:
                print("FAILED the check", file=sys.stderr)
        return 1 if failed else 0
    except NeedsOpenCV as e:
        msg, code, kind = str(e), 3, "needs_opencv"
    except (ValueError, OSError, KeyError) as e:
        msg, code, kind = str(e) or e.__class__.__name__, 2, "bad_input"
    except Exception as e:  # unreadable or corrupt picture, bad image mode, ...
        if e.__class__.__module__.startswith("PIL"):
            msg, code, kind = f"cannot read the picture: {e}", 2, "bad_input"
        else:
            raise
    if as_json:
        print(json.dumps({"ok": False, "tool": args.tool, "error": kind, "message": msg}, indent=2))
    else:
        print(f"error: {msg}", file=sys.stderr)
    return code
