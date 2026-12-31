"""``dd img <tool>``: the image tools on the command line.

Every tool reads pictures, prints a short plain result (or JSON with --json, for agents and scripts), and writes any new
picture under ./dd-img-out/ unless --out says where. Exit codes: 0 done, 1 a check failed (a diff over its limit, low
contrast, a visible seam), 2 a bad argument or unreadable picture, 3 the tool needs the optional OpenCV extra.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from depthdriver.cli.runner import run_tool
from depthdriver.clip import NeedsFFmpeg

from . import NeedsOpenCV, NeedsTesseract
from . import imgio
from .imgio import hex_of, parse_box, parse_color, parse_point, parse_size

OUT_DIR = "dd-img-out"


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


def t_classes(a):
    from . import census
    frames = [imgio.load(p) for p in a.images]
    box = parse_box(a.box, frames[0].size) if a.box else None
    return census.track(frames, [Path(p).name for p in a.images], sat=a.sat, steel_spread=a.steel_spread,
                        alpha_min=a.alpha_min, box=box)


def t_census(a):
    from . import census
    im = imgio.load(a.image)
    stations = []
    for spec in a.station:
        name, sep, boxspec = spec.partition("=")
        if not sep or not name.strip():
            raise ValueError(f"not a station: {spec!r} (write NAME=X,Y,W,H)")
        stations.append((name.strip(), parse_box(boxspec, im.size)))
    return census.census(im, stations, bright=a.bright, differ_tol=a.differ_tol)


def _patch_parts(a, size):
    if not a.parts:
        return None
    try:
        raw = json.loads(Path(a.parts).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise ValueError(f"the parts file does not read: {e}") from None
    if not isinstance(raw, dict):
        raise ValueError("the parts file is a JSON object naming each part's box as x,y,w,h")
    from . import regionpatch
    from_record = regionpatch.parts_from_record(raw)
    if from_record is not None:
        raw = from_record
    parts = {}
    for name, spec in raw.items():
        vals = [int(v) for v in str(spec).replace(" ", "").split(",")] if isinstance(spec, str) else [int(v) for v in spec]
        parse_box(",".join(str(v) for v in vals), size)  # judged against the canvas here, in plain words
        parts[name] = vals
    return parts


def _line_region_arg(text, size, parts):
    from . import regionpatch
    kind, sep, spec = text.partition("=")
    if not sep or kind not in ("box", "cell", "part"):
        raise ValueError(f"a region is written box=.., cell=.. or part=.. — got {text!r}")
    if kind == "part":
        parsed = {"part": spec}
    else:
        try:
            parsed = {kind: [int(v) for v in spec.replace("x", ",").split(",")]}
        except ValueError:
            raise ValueError(f"a {kind} is four whole numbers — got {spec!r}") from None
    return regionpatch.region_box(parsed, size, parts), parsed


def _patch_stack(a):
    import sys

    from . import regionpatch
    path = Path(a.stack)

    def read_stack():
        try:
            return regionpatch.load_stack(path.read_text(encoding="utf-8"))
        except OSError:
            raise ValueError(f"no stack record stands at {path} — --add creates one") from None

    def write_stack(stack):
        path.write_text(json.dumps(stack, indent=2) + "\n", encoding="utf-8")
        return {"stack": str(path),
                "patches": [{"id": e["patch"]["id"], "enabled": e["enabled"]} for e in stack["patches"]]}

    if a.add:
        if a.patch:
            patch = regionpatch.parse_line(a.patch)
        elif a.patch_file:
            patch = regionpatch.parse_record(Path(a.patch_file).read_text(encoding="utf-8"))
        elif a.patch_stdin:
            patch = regionpatch.parse_record(sys.stdin.read())
        else:
            raise ValueError("--add names the patch it adds: --patch LINE, --patch-file FILE or --patch-stdin")
        stack = read_stack() if path.exists() else regionpatch.new_stack()
        return write_stack(regionpatch.stack_add(stack, patch))
    stack = read_stack()
    if a.disable:
        return write_stack(regionpatch.stack_set_enabled(stack, a.disable, False))
    if a.enable:
        return write_stack(regionpatch.stack_set_enabled(stack, a.enable, True))
    if a.revert:
        return write_stack(regionpatch.stack_remove(stack, a.revert))
    im = imgio.load(a.image)
    parts = _patch_parts(a, im.size)
    out, records = regionpatch.apply_stack(im, stack, parts)
    return {"stack": str(path), "applied": records,
            "outputs": [_save(out, _out(a, a.image, "patch"))]}


def t_patch(a):
    import sys

    from . import regionpatch
    if getattr(a, "stack", None):
        return _patch_stack(a)
    im = imgio.load(a.image)
    parts = _patch_parts(a, im.size)
    if a.verify:
        if not a.region:
            raise ValueError("verify names its declared region: --region box=.., cell=.. or part=..")
        box, spec = _line_region_arg(a.region, im.size, parts)
        counts = regionpatch.verify_pair(imgio.load(a.verify), im, box)
        return {"region": spec, **counts, "fail": counts["changed_outside"] > 0}
    if a.region and not (a.patch or a.patch_file or a.patch_stdin):
        box, spec = _line_region_arg(a.region, im.size, parts)
        return {"region": spec, "box": list(box), "expect": regionpatch.region_hash(im, box)}
    if a.patch:
        patch = regionpatch.parse_line(a.patch)
    elif a.patch_file:
        patch = regionpatch.parse_record(Path(a.patch_file).read_text(encoding="utf-8"))
    elif a.patch_stdin:
        patch = regionpatch.parse_record(sys.stdin.read())
    else:
        raise ValueError("name what to do: --patch LINE, --patch-file FILE, --patch-stdin, "
                         "--region REGION (read a region's hash), or --verify BEFORE with --region")
    out, record = regionpatch.apply_patch(im, patch, parts)
    return {**record, "outputs": [_save(out, _out(a, a.image, "patch"))]}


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


def t_ocr(a):
    from . import ocr
    limits = {"conf": a.ok_conf, "xh": a.ok_xh, "contrast": a.ok_contrast, "match": a.ok_match}
    rows, bad = [], False
    for path in a.images:
        im = imgio.load(path)
        box = tuple(int(v) for v in parse_box(a.box, im.size)) if a.box else None
        r = ocr.analyse(im, box, a.expect or "", a.psm, a.lang, a.ref_height, limits)
        r["image"] = path
        bad = bad or r["read"] == "fail" or r["conf"] < a.min_conf
        rows.append(r)
    return {"results": rows, "worst": min((r["read"] for r in rows), key=["fail", "weak", "ok"].index), **({"fail": True} if bad else {})}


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


def t_fit_like(a):
    from . import crop
    im = imgio.load(a.image)
    if a.like:
        ref = imgio.load(a.like)
    elif a.geometry:
        v = [int(float(x)) for x in a.geometry.split(",")]
        if len(v) not in (2, 6):
            raise ValueError("--geometry is W,H or W,H,LEFT,TOP,RIGHT,BOTTOM")
        ref = ((v[0], v[1]), tuple(v[2:]) if len(v) == 6 else None)
    else:
        raise ValueError("give --like PICTURE or --geometry W,H,LEFT,TOP,RIGHT,BOTTOM")
    grid = None
    if a.grid:
        g = [float(x) for x in a.grid.split(",")]
        grid = (g[0], g[1] if len(g) > 1 else 0.0, g[2] if len(g) > 2 else 0.0)
    out = crop.fit_like(im, ref, a.alpha_min, a.method, grid, a.v_align, a.h_align)
    size, box = crop.geometry(out, a.alpha_min)
    return {"size": list(size), "body_box": list(box) if box else None, "reference": {"size": list(crop.geometry(ref, a.alpha_min)[0]),
            "body_box": list(crop.geometry(ref, a.alpha_min)[1] or [])}, "outputs": [_save(out, _out(a, a.image, "fit-like"))]}


def t_group(a):
    from . import compare
    ims = [imgio.load(p) for p in a.images]
    labels = [Path(p).stem for p in a.images] if a.names else ([s.strip() for s in a.labels.split(",")] if a.labels else None)
    cell = parse_size(a.cell) if a.cell not in ("smallest", "largest") else a.cell
    sheet = compare.compose_group(ims, labels, a.max_side, a.cols, cell)
    return {"count": len(ims), "size": list(sheet.size), "outputs": [_save(sheet, _out(a, a.images[0], "group"))]}


def _material(text):
    """A picture file, or a colour."""
    if text is None:
        return None
    if Path(text).is_file():
        return imgio.load(text)
    return parse_color(text)


def t_wang(a):
    from . import wang
    kind = wang.check_kind(a.kind)
    out_dir = Path(a.out_dir or OUT_DIR) / f"wang-{kind}"
    first, second = _material(a.first) or (90, 120, 80), _material(a.second) or (140, 105, 60)
    ms = wang.masks(kind)
    res = {"kind": kind, "tiles": len(ms), "size": a.size, "masks": ms}
    outs = [_save(wang.mask_sheet(a.size, kind, a.feather), out_dir / "masks.png")]
    if not a.masks_only:
        atlas, rows = wang.sheet(a.size, kind, first, second, a.feather)
        outs += [_save(atlas, out_dir / "sheet.png"), _save(wang.preview(kind, first, second, feather=a.feather), out_dir / "preview.png")]
        res["atlas"] = rows
    if a.each:
        for i, m in enumerate(ms):
            outs.append(_save(wang.tile_mask(a.size, kind, m, a.feather), out_dir / "masks" / f"mask-{i:02d}.png"))
    if a.tileset:
        text = wang.terrain_tileset(kind, a.tileset, a.size, a.name_first, a.name_second)
        tres = out_dir / "tileset.tres"
        tres.parent.mkdir(parents=True, exist_ok=True)
        tres.write_text(text, encoding="utf-8")
        outs.append(str(tres))
    res["outputs"] = outs
    return res


def _fixed_masks(text):
    """'x,y:mask;...' -> {(x, y): mask} for --fixed."""
    fixed = {}
    for item in (text or "").split(";"):
        item = item.strip()
        if not item:
            continue
        try:
            xy, mask = item.split(":")
            x, y = xy.split(",")
            fixed[(int(x), int(y))] = int(mask)
        except ValueError:
            raise ValueError("--fixed is X,Y:MASK;X,Y:MASK (for example 0,0:15;3,2:0)") from None
    return fixed


def _fixed_colors(text):
    """'x,y:#rrggbb;...' -> {(x, y): (r, g, b, 255)} for --fixed."""
    fixed = {}
    for item in (text or "").split(";"):
        item = item.strip()
        if not item:
            continue
        try:
            xy, color = item.split(":", 1)
            x, y = xy.split(",")
            fixed[(int(x), int(y))] = tuple(parse_color(color)) + (255,)
        except ValueError:
            raise ValueError("--fixed is X,Y:#rrggbb;X,Y:#rrggbb (for example 0,0:#ff0000)") from None
    return fixed


def t_wfc(a):
    import json

    from . import wang, wfc
    kind = wang.check_kind(a.kind)
    out_dir = Path(a.out_dir or OUT_DIR) / f"wfc-{kind}"
    layout = wfc.layout_wang(kind, a.width, a.height, seed=a.seed, fixed=_fixed_masks(a.fixed),
                             periodic=a.periodic, retries=a.retries)
    first, second = _material(a.first) or (90, 120, 80), _material(a.second) or (140, 105, 60)
    outs = [_save(wfc.render_layout(kind, layout["grid"], a.size, first, second, a.feather), out_dir / "layout.png")]
    out_dir.mkdir(parents=True, exist_ok=True)
    layout_path = out_dir / "layout.json"
    layout_path.write_text(json.dumps(layout, indent=2), encoding="utf-8")
    outs.append(str(layout_path))
    res = {**layout, "check": wfc.check_layout(kind, layout["grid"])}
    if a.tileset:
        atlas, _rows = wang.sheet(a.size, kind, first, second, a.feather)
        outs.append(_save(atlas, out_dir / "sheet.png"))
        tres = out_dir / "tileset.tres"
        tres.write_text(wang.terrain_tileset(kind, a.tileset, a.size, a.name_first, a.name_second), encoding="utf-8")
        outs.append(str(tres))
    res["outputs"] = outs
    return res


def t_wfc_sample(a):
    from . import wfc
    im = imgio.load(a.image)
    out, info = wfc.synthesize(im, a.width, a.height, n=a.pattern, seed=a.seed,
                               periodic=not a.not_periodic, retries=a.retries, fixed=_fixed_colors(a.fixed))
    return {**info, "outputs": [_save(out, _out(a, a.image, "wfc-sample"))]}


def t_rewrite(a):
    from . import rewrite
    im = imgio.load(a.image)
    try:
        grid, report = rewrite.apply_brick(rewrite.grid_from_picture(im), a.brick, seed=a.seed)
    except ValueError as exc:
        return {"fail": True, "message": str(exc)}
    out = rewrite.grid_to_picture(grid, cell=a.cell)
    return {**report, "grid": grid, "outputs": [_save(out, _out(a, a.image, "rewrite"))]}


def t_marching(a):
    from . import marching, rewrite
    im = imgio.load(a.image)
    points = rewrite.grid_from_picture(im)
    try:
        grid = marching.dress(points)
    except ValueError as exc:
        return {"fail": True, "message": str(exc)}
    first, second = _material(a.first) or (90, 120, 80), _material(a.second) or (140, 105, 60)
    from . import wfc
    outs = [_save(wfc.render_layout("wang-corner-16", grid, a.size, first, second, a.feather),
                  _out(a, a.image, "marching"))]
    res = {"kind": "wang-corner-16", "grid": grid, "check": wfc.check_layout("wang-corner-16", grid)}
    if a.tileset:
        out_dir = Path(a.out or _out(a, a.image, "marching")).parent
        tres = out_dir / "tileset.tres"
        tres.write_text(marching.tileset_for(grid, a.tileset, a.size, a.name_first, a.name_second), encoding="utf-8")
        outs.append(str(tres))
    res["outputs"] = outs
    return res


def t_seam_proof(a):
    from . import seamproof, wang
    kind = wang.check_kind(a.kind)
    first, second = _material(a.first) or (90, 120, 80), _material(a.second) or (140, 105, 60)
    res = seamproof.prove_sheet(imgio.load(a.image), kind, a.size, first, second, a.cols)
    if not res["ok"]:
        res["fail"] = True
    return res


def t_guide_check(a):
    from . import guidecheck
    if not a.guide:
        raise ValueError("give --guide (the guide render the picture was drawn over)")
    return guidecheck.check_guide(imgio.load(a.guide), imgio.load(a.image))


def _setup_guide_check(p):
    _image(p, "image")
    _a(p, "--guide", help="the guide render the picture was drawn over")


def t_anim_qa(a):
    from . import animqa
    masks = [imgio.load(p) for p in a.figure_mask] if a.figure_mask else None
    return animqa.check_animation([imgio.load(p) for p in a.images], loop=a.loop,
                                  scene=a.scene, figure_masks=masks,
                                  figure_protect=_colour_spec_arg(a.figure_protect))


def _setup_anim_qa(p):
    p.add_argument("images", nargs="+", help="the animation's frames in order, all the same size")
    _a(p, "--loop", action="store_true", help="the clip loops — gate the last-frame-to-first wrap as well")
    _a(p, "--scene", action="store_true", help="the frames are composited scenes, not a lone figure — island and drift measurements are reported, not gated")
    _a(p, "--figure-mask", action="append", metavar="PATH",
       help="a figure mask image (the figure white on black), one per frame in order — the checks read the figure only (repeat the flag per frame)")
    _a(p, "--figure-protect", metavar="SPEC",
       help="the figure's protected colours (class names or a JSON spec, as key-figure's --protect): each frame's figure mask is derived from them and the checks read the figure only")


def _features(a):
    """The --feature-* flags as a keyreg feature list, or None when no
    feature colour was named (the silhouette alone is read)."""
    from . import keyreg
    if not a.feature_color:
        return None
    return [keyreg.feature(a.feature_name, a.feature_color,
                           landmark=a.feature_landmark,
                           tolerance=a.feature_tolerance)]


def _feature_args(p):
    _a(p, "--feature-color", action="append", default=[], metavar="R,G,B|CLASS",
       help="a colour that marks a landmark feature — a subject's skin tones, say, "
            "as an R,G,B triple or a colour class name (bone, grey, magenta, ...). "
            "A bare triple also matches the HSV window it derives for itself, so "
            "one definition reads the measured picture and drawings whose tones "
            "drifted from it (repeatable; the feature's band edge in the head "
            "zone reads the line)")
    _a(p, "--feature-name", default="feature",
       help="the feature's name, carried in the table's provenance (default feature)")
    _a(p, "--feature-landmark", default="shoulder", choices=["shoulder", "hip"],
       help="which line the feature's band edge reads (default shoulder)")
    _a(p, "--feature-tolerance", type=int, default=0,
       help="how far a pixel's colour may sit from a named colour, per channel "
            "(default 0, exact)")


def t_stage_qa(a):
    from . import stageqa
    colour = parse_color(a.track) if a.track else None
    return stageqa.check_stage([imgio.load(p) for p in a.images], floor_y=a.floor_y,
                               station_x=a.station_x, height_share=a.height_share,
                               track_colour=colour, ratio_max=a.ratio_max,
                               sample_step=a.sample_step, top_share=a.top_share)


def _setup_stage_qa(p):
    p.add_argument("images", nargs="+", help="the staged (composited) frames in order, all the same size")
    _a(p, "--floor-y", type=float, help="the declared floor line (sole row) every frame's soles must sit on")
    _a(p, "--station-x", type=float, help="the declared station: the feet-centroid x every frame must hold")
    _a(p, "--height-share", type=float, help="the declared figure height as a share of the frame's height (0-1)")
    _a(p, "--track", metavar="COLOR", help="track an object by its colour class (#rrggbb; the production ingot gold is #f09600) and read its path shape")
    _a(p, "--ratio-max", type=float, help="with --track: the path's ry/rx ratio may not exceed this (a tight oblong reads well under 1.0)")
    _a(p, "--sample-step", type=int, default=1, help="with --track: measure every Nth frame (default 1)")
    _a(p, "--top-share", type=float, help="with --track: search only the top share of the frame's rows (0-1)")


def t_style(a):
    import json as _json
    from . import stylegate
    with open(a.style, encoding="utf-8") as fh:
        prof = stylegate.load_spec(_json.load(fh))
    return stylegate.style_report(imgio.load(a.image), prof)


def _setup_style(p):
    p.add_argument("image", help="the generated picture to gate, as generated (before any finish)")
    _a(p, "--style", required=True,
       help="JSON file holding the locked style profile: a {grid, palette_cap, ...} spec, or a subject record carrying one")


def t_style_profile(a):
    from . import stylegate
    grid = parse_size(a.grid)
    bands = {}
    if a.max_detail_loss:
        bands["max_detail_loss"] = a.max_detail_loss
    if a.max_off_palette:
        bands["max_off_palette"] = a.max_off_palette
    report = stylegate.profile_report([imgio.load(p) for p in a.images], grid=grid,
                                      palette_cap=a.cap or None,
                                      ref_share=a.ref_share or stylegate.DEFAULT_REF_SHARE,
                                      **bands)
    if a.out:
        import json as _json
        with open(a.out, "w", encoding="utf-8") as fh:
            _json.dump(report["profile"], fh, indent=1)
        report["written"] = a.out
    return report


def _setup_style_profile(p):
    p.add_argument("images", nargs="+", help="the reference frames the style is derived from")
    _a(p, "--grid", required=True, help="the locked grid the art must survive, WxH in cells (e.g. 256x144)")
    _a(p, "--cap", type=int, default=0, help="the palette cap (default: the most effective colours any reference uses)")
    _a(p, "--ref-share", type=float, default=0.0,
       help="a colour must cover this share of its own frame to enter the derived palette (default 0.005)")
    _a(p, "--max-detail-loss", type=float, default=0.0, help="the detail-loss band as a share (default 0.20)")
    _a(p, "--max-off-palette", type=float, default=0.0, help="the off-palette band as a share (default 0.10)")
    _a(p, "--out", help="also write the derived profile to this JSON file, ready to gate with dd img style")


def t_proportions(a):
    from . import keyreg
    return keyreg.proportions_report([imgio.load(p) for p in a.images], master=a.master,
                                     max_spread=a.band if a.band else None,
                                     features=_features(a))


def _setup_proportions(p):
    p.add_argument("images", nargs="+", help="the character's pose keys in order, all the same size")
    _a(p, "--master", type=int, default=0, help="which key is the master skeleton (default 0, the first)")
    _a(p, "--band", type=float, default=0.0, help="the proportion band as a share (0 = the default, 0.03)")
    _feature_args(p)


def t_markers(a):
    import json as _json
    from . import markergate
    with open(a.markers, encoding="utf-8") as fh:
        marks = markergate.load_spec(_json.load(fh))
    staged = parse_size(a.staged) if a.staged else None
    return markergate.markers_report(imgio.load(a.image), marks, staged=staged)


def _setup_markers(p):
    p.add_argument("image", help="the generated sprite to gate")
    _a(p, "--markers", required=True,
       help="JSON file holding the marker list: a {markers: [...]} spec, or a subject record carrying one")
    _a(p, "--staged", help="the size the sprite will be staged at, WxH (default: the picture's own size)")


def t_colours(a):
    import json as _json
    from . import colourgate
    with open(a.colours, encoding="utf-8") as fh:
        cols = colourgate.load_spec(_json.load(fh))
    return colourgate.colours_report(imgio.load(a.image), cols)


def _setup_colours(p):
    p.add_argument("image", help="the generated sprite to gate")
    _a(p, "--colours", required=True,
       help="JSON file holding the locked colour assignments: a {colours: [...]} spec, or a subject record carrying one")


def t_colour_fix(a):
    import json as _json
    from . import colourgate
    with open(a.colours, encoding="utf-8") as fh:
        cols = colourgate.load_spec(_json.load(fh))
    out, report = colourgate.correct_colours(imgio.load(a.image), cols)
    return {**report, "outputs": [_save(out, _out(a, a.image, "colour-fix"))]}


def _setup_colour_fix(p):
    p.add_argument("image", help="the generated sprite to correct")
    _a(p, "--colours", required=True,
       help="JSON file holding the locked colour assignments: a {colours: [...]} spec, or a subject record carrying one")
    _out_flag(p)


def _colour_spec_arg(text):
    """A colour spec from the command line: JSON (a class name, a
    list of names, or an HSV window) or a bare comma-separated list
    of class names."""
    import json as _json
    if text is None:
        return None
    text = text.strip()
    if text.startswith(("{", "[")):
        return _json.loads(text)
    names = [name.strip() for name in text.split(",") if name.strip()]
    return names[0] if len(names) == 1 else names


def t_anchors(a):
    from . import anchors
    frames = [imgio.load(p) for p in a.images]
    report = anchors.anchors_report(frames, skin=_colour_spec_arg(a.skin),
                                    prop=_colour_spec_arg(a.prop))
    for key, path in zip(report["keys"], a.images):
        key["file"] = path
    return report


def _setup_anchors(p):
    p.add_argument("images", nargs="+", help="the sprite(s) to read anchors from")
    _a(p, "--skin", help="the figure's hand colour, for the grip point: a colour "
                         "class name (or several, comma-separated) or a JSON "
                         "HSV window {hue, sat, val}")
    _a(p, "--prop", help="the held prop's colour, for the contact point: a colour "
                         "class name (or several, comma-separated) or a JSON "
                         "HSV window {hue, sat, val}")


def t_key_reg(a):
    from . import keyreg
    frames = [imgio.load(p) for p in a.images]
    out, report = keyreg.register_keys(frames, master=a.master, features=_features(a))
    return {**report, "outputs": _seq_outs(a, a.images, out)}


def _setup_key_reg(p):
    p.add_argument("images", nargs="+", help="the character's pose keys in order, all the same size")
    _a(p, "--master", type=int, default=0, help="which key is the master skeleton (default 0, the first)")
    _a(p, "--out-dir", help=f"folder for the registered keys (default ./{OUT_DIR}/sequence)")
    _feature_args(p)


def t_prop_set(a):
    import json
    from . import propset
    try:
        spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"the spec file {a.spec} could not be read as JSON: {exc}") from None
    assembled = imgio.load(a.assembled) if a.assembled else None
    return propset.prop_set_report([imgio.load(p) for p in a.images], spec,
                                   assembled=assembled,
                                   anchor_min=a.anchor_min or None,
                                   shape_min=a.shape_min or None,
                                   area_band=a.area_band or None,
                                   station_band=a.station_band or None)


def _setup_prop_set(p):
    p.add_argument("images", nargs="+", help="the set's piece sprites, in the spec's order")
    _a(p, "--spec", required=True, help="JSON file declaring the set: one entry per piece "
                                        "(name, colour anchor, optional accent, area_share, station)")
    _a(p, "--assembled", help="a picture of the whole object the pieces compose — gates "
                              "the stations along its long axis as well")
    _a(p, "--anchor-min", type=float, default=0.0, help="floor for a piece's share of pixels near its declared colour (0 = the default, 0.50)")
    _a(p, "--shape-min", type=float, default=0.0, help="floor for pairwise silhouette distance (0 = the default, 0.25)")
    _a(p, "--area-band", type=float, default=0.0, help="band for a piece's share of the set's area (0 = the default, 0.10)")
    _a(p, "--station-band", type=float, default=0.0, help="band for a station in the assembled whole (0 = the default, 0.12)")


def t_faces(a):
    from . import facereg
    return facereg.faces_report([imgio.load(p) for p in a.images], master=a.master)


def _setup_faces(p):
    p.add_argument("images", nargs="+", help="the character's pose keys in order, all the same size")
    _a(p, "--master", type=int, default=0, help="which key carries the face to hold (default 0, the first)")


def t_face_crop(a):
    from . import facereg
    crop = facereg.face_crop(imgio.load(a.image))
    if crop is None:
        return {"ok": False, "fail": True,
                "message": "no face could be read in the picture — "
                           "the crop is the face reference a pose variant is drawn under"}
    out = imgio.save(crop, a.out or f"{OUT_DIR}/face-crop.png")
    return {"ok": True, "outputs": [str(out)],
            "message": "the face zone, cropped to be used as a generation reference"}


def _setup_face_crop(p):
    p.add_argument("image", help="a key of the subject whose face is the reference")
    p.add_argument("--out", help=f"where to write the crop (default {OUT_DIR}/face-crop.png)")


def _rgb_arg(text):
    """One prop colour as an (r, g, b) tuple: '#rrggbb' or 'r,g,b'."""
    text = str(text).strip()
    if text.startswith("#"):
        text = text[1:]
        if len(text) != 6:
            raise ValueError(f"colour {text!r}: use #rrggbb or r,g,b")
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    parts = [int(p) for p in text.split(",")]
    if len(parts) != 3 or any(not 0 <= v <= 255 for v in parts):
        raise ValueError(f"colour {text!r}: use #rrggbb or r,g,b")
    return tuple(parts)


def _prop_from_args(a, master):
    """The prop naming from the CLI flags, or None when no prop
    colours were given (the check then gates proportions only)."""
    head = [_rgb_arg(t) for t in a.prop_head or []]
    for point in a.prop_sample or []:
        x, _, y = str(point).partition(",")
        head.append(tuple(master.convert("RGB").getpixel((int(x), int(y)))))
    if not head:
        return None
    return {"name": a.prop_name or "prop", "head": head,
            "handle": [_rgb_arg(t) for t in a.prop_handle or []] or None,
            "tol": a.prop_tol or 0}


def t_pose_variant(a):
    from . import posevar
    master = imgio.load(a.images[0])
    prop = _prop_from_args(a, master)
    band = a.band if a.band else None
    prop_band = a.prop_band if a.prop_band else None
    if a.ask:
        from depthdriver.config.find import find_game
        from depthdriver.config.load import load_game
        root, _how = find_game(a.game)
        game = load_game(root)
        if a.dry_run:
            return {"dry_run": True,
                    **posevar.edit_plan(game, a.images[0], a.ask,
                                        workflow=a.workflow, seed=a.seed)}
        out_dir = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / "pose-variant"
        gen = posevar.edit_generator(game, a.images[0], workflow=a.workflow,
                                     seed=a.seed, dest=out_dir)
        plan = posevar.edit_plan(game, a.images[0], a.ask,
                                 workflow=a.workflow, seed=a.seed)
        res = posevar.pose_variant(master, a.ask, gen, tries=a.tries, prop=prop,
                                   band=band, prop_band=prop_band)
        saved = _save(res["image"], _out(a, a.images[0], "pose-variant"))
        recorded, problem = _record_pose_variant(a, plan, res)
        out = {"ok": res["ok"], "fail": not res["ok"], "chosen": res["chosen"],
               "attempts": res["attempts"], "outputs": [saved],
               "notProven": res["notProven"], "recorded": recorded}
        if problem:
            out["accounting_problem"] = problem
        return out
    if len(a.images) < 2:
        raise ValueError("give a variant picture to check, or --ask to generate one")
    return posevar.variant_report(master, imgio.load(a.images[1]), prop=prop,
                                  band=band, prop_band=prop_band)


def _record_pose_variant(a, plan, res):
    """Generation accounting (issue #1111): every attempt of the loop
    lands in the ledger against the gates that judged it, so the route's
    true success rate exists — and against the subject the run names
    (--subject, issue #1709), so the per-subject rate exists too; a run
    that names no subject records none, and the report's subject window
    honestly excludes it. Returns (recorded, problem): a recording
    failure never eats a finished generation — the count is 0 and the
    problem is named in the result instead."""
    from depthdriver.smoke import genacct

    route = plan.get("workflow") or a.workflow or "edit"
    rows = [{"outcomes": genacct.posevar_outcomes(att["check"]),
             "seed": None if a.seed is None else a.seed + att["attempt"] - 1,
             "picked": att["attempt"] == res["chosen"]}
            for att in res["attempts"]]
    try:
        genacct.record_spread(route, a.ask, rows,
                              subject=getattr(a, "subject", None))
    except Exception as exc:  # the ledger refused; the generation stands
        return 0, f"the run's attempts could not be recorded: {exc}"
    return len(rows), None


def _setup_pose_variant(p):
    p.add_argument("images", nargs="+",
                   help="the master key, then the variant to check (or only the master, with --ask)")
    _a(p, "--ask", help="generate the variant: the pose ask for the edit route (needs --game)")
    _a(p, "--project", "--game", dest="game", help="the project store the edit route runs against (with --ask)")
    _a(p, "--subject", help="the subject the variant belongs to (type/id), recorded in the "
                            "generation accounting so its success rate can be measured")
    _a(p, "--workflow", help="catalog id of the edit workflow (default: the game's pick)")
    _a(p, "--seed", type=int, help="first attempt's seed; later attempts count up from it")
    _a(p, "--tries", type=int, default=3, help="attempts before the loop returns its closest (default 3)")
    _a(p, "--dry-run", action="store_true",
       help="with --ask: compose the edit plan and print it; contacts nothing")
    _a(p, "--out-dir", help=f"folder for the attempts (default ./{OUT_DIR}/pose-variant)")
    _a(p, "--prop-name", help="the held prop's name, for the report's words (default 'prop')")
    _a(p, "--prop-head", action="append",
       help="a colour of the prop's head (#rrggbb or r,g,b; repeat for its shades)")
    _a(p, "--prop-handle", action="append",
       help="a colour of the prop's handle (#rrggbb or r,g,b; repeat for its shades)")
    _a(p, "--prop-sample", action="append",
       help="sample the master at X,Y as a head colour (repeat for more points)")
    _a(p, "--prop-tol", type=int, default=0,
       help="colour tolerance for the prop's classes (0 = the default, 48)")
    _a(p, "--band", type=float, default=0.0, help="the proportion band as a share (0 = the default, 0.03)")
    _a(p, "--prop-band", type=float, default=0.0,
       help="the prop band as a share of the master's ratio (0 = the default, 0.20)")


def t_filter(a):
    from . import filters
    if a.list:
        return {"filters": {n: {"about": about, "settings": {p[0]: p[2] for p in ps}} for n, (about, ps) in filters.PARAMS.items()}}
    if not a.name or not a.image:
        raise ValueError("give a filter name and a picture, or --list")
    given = {}
    for item in a.set or []:
        if "=" not in item:
            raise ValueError("--set is NAME=VALUE")
        k, v = item.split("=", 1)
        given[k.strip()] = v.strip()
    settings = filters.coerce(a.name, given)
    out = filters.apply(imgio.load(a.image), a.name, **settings)
    return {"filter": a.name, "settings": filters.settle(a.name, settings), "outputs": [_save(out, _out(a, a.image, a.name))]}


def _render(tool: str, res: dict) -> str | None:
    """Plain text for `filter --list` (the other tools print key: value lines)."""
    if tool == "filter" and "filters" in res:
        return "\n".join(f"{n}: {f['about']}\n    " + ", ".join(f"{k}={v}" for k, v in f["settings"].items()) for n, f in res["filters"].items())
    return None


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


def t_rotate(a):
    from . import crop
    im = imgio.load(a.image)
    out = crop.rotate(im, a.angle, a.method, a.canvas, parse_color(a.bg) if a.bg else None)
    exact = a.angle % 90 == 0
    return {"before": list(im.size), "after": list(out.size), "angle": a.angle % 360, "direction": "clockwise",
            "method": "exact" if exact else a.method, "canvas": a.canvas,
            "outputs": [_save(out, _out(a, a.image, "rotate"))]}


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


def t_ladder(a):
    from . import palette
    plain = imgio.load(a.plain)
    fin = imgio.load(a.finished)
    if a.palette or a.palette_file:
        cols = palette.load_palette(a.palette or a.palette_file)
    else:
        cols = palette.shared_palette([fin, plain])
    ts = [float(x) for x in a.ts.split(",")] if a.ts else list(palette.LADDER_TS)
    out = palette.state_ladder(fin, plain, ts, cols)
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / "ladder"
    stem = Path(a.finished).stem
    outputs = [_save(im, d / f"{stem}-state{i}.png") for i, im in enumerate(out)]
    return {"ts": ts, "palette_size": len(cols), "outputs": outputs}


def t_hue_band(a):
    import numpy as np

    from . import palette
    im = imgio.load(a.image)
    out = palette.rotate_hue_band(im, a.lo, a.hi, a.shift, a.sat_min, a.val_min)
    moved = int((np.asarray(out)[..., :3] != np.asarray(im.convert("RGBA"))[..., :3]).any(-1).sum())
    return {"moved_px": moved, "band": [a.lo, a.hi], "shift": a.shift,
            "outputs": [_save(out, _out(a, a.image, "hue-band"))]}


def t_treat(a):
    import numpy as np

    from . import treat as treat_mod
    im = imgio.load(a.image)
    if a.kind == "rotate":
        out = treat_mod.treat_image(im, a.kind, seed=a.seed, degrees=a.degrees)
    else:
        if a.strength is None:
            raise ValueError(f"the {a.kind} treatment takes a strength — "
                             f"name one with --strength (0 to 1); only a "
                             f"rotate reads no strength, turning by --degrees")
        out = treat_mod.treat_image(im, a.kind, a.strength, seed=a.seed, look=a.look or "")
    before = np.asarray(im.convert("RGBA"))[..., :3]
    after = np.asarray(out.convert("RGBA"))[..., :3]
    # A right-angle rotate swaps the frame's sides, so the two do
    # not stand pixel against pixel; the whole turned frame moved.
    moved = int((after != before).any(-1).sum()) if after.shape == before.shape \
        else int(after[..., 0].size)
    # The result names its output by the absolute path it landed at
    # (issue #2718): the default output folder is relative to the
    # caller's working directory, and a relative name sends the
    # caller hunting for a file the tool already knows where it put.
    result = {"moved_px": moved, "kind": a.kind, "seed": a.seed,
              "outputs": [str(Path(_save(out, _out(a, a.image, "treat"))).resolve())]}
    if a.kind == "rotate":
        result["degrees"] = a.degrees
    else:
        result["strength"] = a.strength
    return result


def _seq_outs(a, frames_in, out):
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / "sequence"
    return [_save(f, d / Path(p).name) for f, p in zip(out, frames_in)]


def t_snap_seq(a):
    from . import palette, sequence
    frames = [imgio.load(p) for p in a.frames]
    if a.colors:
        cols = sequence.build_shared_palette(frames, a.colors)
    else:
        spec = a.palette or a.palette_file
        if not spec:
            raise ValueError("give --palette '#rrggbb,...', --palette-file FILE or --colors N")
        cols = palette.load_palette(spec)
    out, stats = sequence.snap_sequence(frames, cols, margin=a.margin, mode=a.mode, alpha_min=a.alpha_min)
    return {**stats, "palette": palette.hexes(cols), "outputs": _seq_outs(a, a.frames, out)}


def t_colour_lock(a):
    from . import sequence
    frames = [imgio.load(p) for p in a.frames]
    master = imgio.load(a.master) if a.master else None
    out, stats = sequence.colour_lock(frames, master, strength=a.strength, per_band=a.colors)
    return {**stats, "outputs": _seq_outs(a, a.frames, out)}


def t_normal_map(a):
    from . import normal
    im = imgio.load(a.image)
    out = normal.normal_map(im, a.strength, a.pillow, a.relief)
    return {"size": list(out.size), "outputs": [_save(out, _out(a, a.image, "normal"))]}


def t_material_maps(a):
    from . import material
    im = imgio.load(a.image)
    color = parse_color(a.emissive_color) if a.emissive_color else None
    kw = {"base": a.base, "gloss": a.gloss, "emissive_color": color, "emissive_strength": a.emissive_strength}
    maps = material.material_maps(im, **kw)
    maps["lit"] = material.lit_preview(im, strength=a.strength, **kw)
    base = Path(a.out) if a.out else Path(OUT_DIR) / f"{Path(a.image).stem}-material"
    if base.suffix.lower() == ".png":
        base = base.with_suffix("")
    outs = [_save(maps[role], base.with_name(f"{base.name}-{role}.png"))
            for role in ("height", "roughness", "emissive", "lit")]
    return {"size": list(im.size), "outputs": outs}


def t_unfake(a):
    from . import gridfix
    im = imgio.load(a.image)
    if a.detect_only:
        return gridfix.detect(im)
    out, info = gridfix.recover(im, a.colors)
    return {**info, "size": list(out.size), "outputs": [_save(out, _out(a, a.image, "unfake"))]}


def t_majority_vote(a):
    from . import flatfinish
    im = imgio.load(a.image)
    out = flatfinish.majority_downscale(im, to=a.to, block=a.block)
    return {"size": list(out.size), "outputs": [_save(out, _out(a, a.image, "majority"))]}


def t_clean_lone(a):
    from . import flatfinish
    im = imgio.load(a.image)
    out, n = flatfinish.clean_lone_pixels(im, spare_contrast=a.spare_contrast)
    return {"cleaned": n, "outputs": [_save(out, _out(a, a.image, "clean-lone"))]}


def t_outline(a):
    from . import flatfinish
    im = imgio.load(a.image)
    out, info = flatfinish.apply_outline(im)
    return {**info, "outputs": [_save(out, _out(a, a.image, "outline"))]}


def t_shade_steps(a):
    from . import flatfinish
    im = imgio.load(a.image)
    steps = flatfinish.shade_steps(im, amount=a.amount)
    out = flatfinish.shade_picture(im, amount=a.amount, which=a.which)
    return {"shades": steps, "colors": len(steps), "outputs": [_save(out, _out(a, a.image, f"shade-{a.which}"))]}


# ------------------------------------------------------------------ compare

def _pair(a):
    return imgio.load(a.a), imgio.load(a.b)


def _diff_folders(a):
    from . import compare
    ign = []
    for t in a.ignore or []:
        box = parse_box(t)
        ign.append(box)
    res = compare.diff_folders(a.a, a.b, a.tol, ign, a.pattern, a.recursive, a.max_ratio, a.heatmap, a.strict)
    res["fail"] = bool(res["fail"])
    return res


def t_diff(a):
    from . import compare
    da, db = Path(a.a).is_dir(), Path(a.b).is_dir()
    if da != db:
        raise ValueError("give two pictures or two folders, not one of each")
    if da:
        return _diff_folders(a)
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
    out, report = stack.align(frames, a.mode, ref, a.alpha_min)
    if not any(b["measured"] for b in report["frames"]):
        raise ValueError(f"align: {report['message']} — " + "; ".join(report["problems"]))
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / "aligned"
    outs = [_save(f, d / Path(p).name) for f, p in zip(out, a.frames)]
    return {"mode": a.mode, "shifts": report["shifts"], "basis": report["frames"], "target": report["target"],
            "problems": report["problems"], "message": report["message"], "outputs": outs}


def t_smear(a):
    from . import smear
    sprite = imgio.load(a.sprite)
    base = imgio.load(a.base) if a.base else None
    direction = 1 if a.dir == "cw" else -1
    if a.frames < 1:
        raise ValueError("give --frames of at least 1")
    thick_lo, thick_hi = (float(v) for v in parse_point(a.thickness))
    frames, report = [], None
    for k in range(a.frames):
        out, report = smear.smear_frame(
            sprite, parse_point(a.center) if a.center else None, parse_point(a.radii),
            a.angle + direction * a.advance * k, direction=direction, trail=a.trail,
            slices=a.slices, alpha_lo=a.alpha_lo, alpha_hi=a.alpha_hi, exponent=a.exponent,
            thick_lo=thick_lo, thick_hi=thick_hi,
            colour=parse_color(a.colour) if a.colour else None,
            ghosts=a.ghosts, ghost_step=a.ghost_step, ghost_alpha=a.ghost_alpha,
            ghost_falloff=a.ghost_falloff, base=base,
            size=parse_size(a.size) if a.size else None)
        frames.append(out)
    if a.frames > 1:
        d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / f"{Path(a.sprite).stem}-smear"
        outs = [_save(f, d / f"{Path(a.sprite).stem}-smear-{k:02d}.png") for k, f in enumerate(frames)]
        return {"frames": len(frames), **report, "outputs": outs}
    return {**report, "outputs": [_save(frames[0], _out(a, a.sprite, "smear"))]}


def t_grow(a):
    from . import grow
    base = imgio.load(a.base)
    structure = imgio.load(a.structure)
    if a.frames < 1:
        raise ValueError("give --frames of at least 1")
    frames, report = [], None
    for k in range(a.frames):
        t = k / (a.frames - 1) if a.frames > 1 else a.t
        out, report = grow.grow_frame(
            base, structure, at=parse_point(a.at) if a.at else (0.0, 0.0),
            seam=parse_point(a.seam) if a.seam else None, t=t, mode=a.mode,
            from_scale=a.from_scale, direction=a.direction, easing=a.easing,
            glow_peak=a.glow, glow_floor=a.glow_floor, glow_size=a.glow_size,
            glow_colour=parse_color(a.glow_colour) if a.glow_colour else None,
            glow_at=parse_point(a.glow_at) if a.glow_at else None)
        frames.append(out)
    if a.frames > 1:
        d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / f"{Path(a.structure).stem}-grow"
        outs = [_save(f, d / f"{Path(a.structure).stem}-grow-{k:02d}.png") for k, f in enumerate(frames)]
        return {"frames": len(frames), **report, "outputs": outs}
    return {**report, "outputs": [_save(frames[0], _out(a, a.structure, "grow"))]}


def _tween_keys(text):
    """The --keys spec: `FRAME: prop=value, prop=value; FRAME: ...` becomes
    the key mappings tween_frame takes (its own validation speaks for the rest)."""
    keys = []
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        head, sep, rest = chunk.partition(":")
        if not sep:
            raise ValueError(f"not a keyframe: {chunk!r} (write FRAME: prop=value, prop=value)")
        try:
            frame = int(head.strip())
        except ValueError:
            raise ValueError(f"a keyframe's frame must be a whole number (got {head.strip()!r})") from None
        key = {"frame": frame}
        for pair in rest.split(","):
            name, sep, raw = pair.partition("=")
            name = name.strip()
            if not sep or not name:
                raise ValueError(f"not a property setting: {pair.strip()!r} (write prop=value)")
            if name in key:
                raise ValueError(f"{name} is set twice in the keyframe at frame {frame}")
            try:
                key[name] = float(raw)
            except ValueError:
                raise ValueError(f"a property's value must be a number (got {raw.strip()!r})") from None
        keys.append(key)
    if not keys:
        raise ValueError("no keyframes in the spec — write FRAME: prop=value; FRAME: prop=value")
    return keys


def _tween_easing(text):
    """The --easing spec: one curve name for every property, or
    `prop=name, prop=name` for one curve per property."""
    from . import tween
    text = text.strip()
    if "=" not in text:
        if text not in tween.EASINGS:
            raise ValueError(f"easing must be one of {', '.join(tween.EASINGS)} (got {text!r})")
        return text
    curves = {}
    for pair in text.split(","):
        name, sep, curve = pair.partition("=")
        if not sep:
            raise ValueError(f"not an easing setting: {pair.strip()!r} (write prop=name)")
        curves[name.strip()] = curve.strip()
    return curves  # tween_frame names a bad property or curve, in its own words


def t_tween(a):
    from . import tween
    layer = imgio.load(a.layer)
    base = imgio.load(a.base) if a.base else None
    keys = _tween_keys(a.keys)
    kw = {"anchor": parse_point(a.anchor) if a.anchor else None,
          "easing": _tween_easing(a.easing), "move": a.move, "bob": a.bob,
          "base": base, "size": parse_size(a.size) if a.size else None}
    if a.frame is not None:
        out, report = tween.tween_frame(layer, keys, a.frame, **kw)
        return {**report, "warnings": _tween_warnings(layer, keys, kw, base),
                "outputs": [_save(out, _out(a, a.layer, "tween"))]}
    first, last = keys[0]["frame"], keys[-1]["frame"]
    travel = tween.prepare_tween(layer, keys, anchor=kw["anchor"],
                                 easing=kw["easing"], move=kw["move"], bob=kw["bob"])
    frames, report = [], None
    for f in range(first, last + 1):
        out, report = travel.frame(f, base=base, size=kw["size"])
        frames.append((f, out))
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / f"{Path(a.layer).stem}-tween"
    outs = [_save(im, d / f"{Path(a.layer).stem}-tween-{f:02d}.png") for f, im in frames]
    return {"frames": len(frames), "from": first, "to": last, **report,
            "warnings": _tween_warnings(layer, keys, kw, base), "outputs": outs}


def _tween_warnings(layer, keys, kw, base):
    """The off-frame placement warnings for the op's result (issue
    #2559): the keys' placements read against the frame the tween
    draws on — the base's size, or the size the caller named."""
    from . import tween
    size = base.size if base is not None else kw["size"]
    return tween.placement_warnings(layer, keys, size, anchor=kw["anchor"],
                                    easing=kw["easing"], move=kw["move"],
                                    bob=kw["bob"])


def _assemble_layers(spec_path, entries):
    """The spec's layer entries with their pictures loaded: the paths
    a spec names are read from the spec file's own folder."""
    base = Path(spec_path).parent
    layers = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("every layer in the spec must be an object")
        layer = dict(entry)
        if "images" in layer:
            layer["image"] = [imgio.load(base / p) for p in layer.pop("images")]
        elif "image" in layer:
            layer["image"] = imgio.load(base / layer["image"])
        layers.append(layer)
    return layers


def _refuse_oversize_spec(spec_path, entries, frames_n, size):
    """Refuse a spec whose one-shot load estimate passes the ceiling,
    before any picture is decoded (issue #2535): the pictures' sizes
    are read from their headers only, and the estimate is the spec's
    own declarations — its frame count, its canvas (the bottom
    layer's picture, when the spec names no size) and every distinct
    picture it names."""
    from PIL import Image

    from . import assemble
    base = Path(spec_path).parent
    sizes, bottom = [], None
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        paths = entry.get("images") or ([entry["image"]] if "image" in entry else [])
        for p in paths:
            with Image.open(base / p) as im:
                sizes.append(im.size)
                if bottom is None:
                    bottom = im.size
    canvas = size if size is not None else bottom
    if canvas is None:
        return  # no picture to measure: the load check in the assembly refuses it
    estimate = assemble.spec_load(sizes, frames_n, canvas)
    if estimate > assemble.MAX_ONE_SHOT_BYTES:
        raise ValueError(
            f"this spec asks img assemble to hold about {estimate / (1 << 30):.1f} GiB at once "
            f"— {frames_n} frames over {len(entries)} layers on a {canvas[0]}x{canvas[1]} canvas — "
            f"past the one-shot ceiling of {assemble.MAX_ONE_SHOT_BYTES // (1 << 30)} GiB, so the op "
            "refuses before loading rather than dying under the load. Assemble each panel's segment "
            "on its own (one layer, its frames), then join the segment clips with dd clip join")


def t_assemble(a):
    from . import assemble
    try:
        spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    except OSError as e:
        raise ValueError(f"cannot read the assembly spec {a.spec}: {e}") from None
    except json.JSONDecodeError as e:
        raise ValueError(f"the assembly spec {a.spec} is not JSON: {e}") from None
    if not isinstance(spec, dict) or not isinstance(spec.get("layers"), list):
        raise ValueError("the assembly spec must be a JSON object with a layers list")
    if a.frames_only and a.clip_only:
        raise ValueError("--frames-only and --clip-only name opposite halves of the assembly — give one, or neither for both")
    frames_n = a.frames if a.frames is not None else spec.get("frames")
    if frames_n is None:
        raise ValueError("give --frames, or a frames count in the spec")
    size = parse_size(a.size) if a.size else (tuple(spec["size"]) if spec.get("size") else None)
    _refuse_oversize_spec(a.spec, spec["layers"], int(frames_n), size)
    layers = _assemble_layers(a.spec, spec["layers"])
    fps = a.fps if a.fps is not None else int(spec.get("fps", 12))
    frames, report = assemble.assemble_frames(layers, int(frames_n), size=size,
                                              fit=a.fit, tolerance=a.tolerance)
    stem = Path(a.spec).stem
    if a.clip_only:
        clip_path = Path(a.out) if a.out else Path(OUT_DIR) / f"{stem}-assemble.mp4"
        return {**report, "outputs": [str(clip_path)], "fail": not report["ok"],
                "clip": assemble.encode_clip(frames, clip_path, fps=fps)}
    d = Path(a.out_dir) if a.out_dir else Path(OUT_DIR) / f"{stem}-assemble"
    outs = [_save(f, d / f"{stem}-assemble-{k:02d}.png") for k, f in enumerate(frames)]
    result = {**report, "outputs": outs, "fail": not report["ok"]}
    if not a.frames_only:
        clip_path = Path(a.out) if a.out else Path(OUT_DIR) / f"{stem}-assemble.mp4"
        result["clip"] = assemble.encode_clip(frames, clip_path, fps=fps)
        result["outputs"] = outs + [str(clip_path)]
    return result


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
    out, report = key.remap_plate(im, parse_color(a.colour) if a.colour else None, parse_color(a.to), a.tol)
    stats = {"to": hex_of(parse_color(a.to)), **report,
             "outputs": [_save(out, _out(a, a.image, "plate"))]}
    if report["repainted"] == 0:
        stats["note"] = ("no plate found on the border; the picture is unchanged"
                         if report["plate"] is None else
                         "nothing on the border stood within tolerance of the plate colour; "
                         "the picture is unchanged")
    return stats


def t_key_figure(a):
    from . import figurekey
    im = imgio.load(a.image)
    out, stats = figurekey.key_figure(im, parse_color(a.ground) if a.ground else None,
                                      _colour_spec_arg(a.protect), tol=a.tol,
                                      keep_share=a.keep_share,
                                      enclose=a.enclose, dark_ceiling=a.dark_ceiling)
    stats["outputs"] = [_save(out, _out(a, a.image, "figure"))]
    return stats


def _setup_key_figure(p):
    _image(p)
    _a(p, "--ground", metavar="COLOR", help="the ground colour (default: the corners' median)")
    _a(p, "--protect", help="the figure's colours, protected from the key: class names "
                            "(comma-separated) or a JSON spec — a class name, a list of names, "
                            "an HSV window {hue, sat, val}, or an exact colour "
                            "{\"rgb\": [r, g, b], \"tol\": t}; a JSON list mixes specs")
    _a(p, "--tol", type=float, default=55.0,
       help="Manhattan distance from the ground above which a pixel seeds as not-ground")
    _a(p, "--keep-share", type=float, default=0.02,
       help="components at least this share of the largest component's size are kept")
    _a(p, "--enclose", action="store_true",
       help="the enclosure route: the --protect colours are locators, not discriminators — "
            "for a figure standing in scenery wearing its own colours; dark pixels enclosed "
            "in the region the locators trace are figure, the same colours outside stay "
            "ground, and where no enclosure can be established the route refuses by name")
    _a(p, "--dark-ceiling", type=int, default=46,
       help="enclosure route: a pixel is dark when its brightest channel is at most this (0-255)")
    _out_flag(p)


def t_paint_out(a):
    from . import figurekey
    im = imgio.load(a.image)
    out, stats = figurekey.paint_out(im, _colour_spec_arg(a.remove), _colour_spec_arg(a.keep),
                                     parse_color(a.ground) if a.ground else None,
                                     min_w=a.min_w, min_h=a.min_h, grounded=a.grounded,
                                     keep_above_surface=a.keep_above_surface,
                                     surface_min=a.surface_min)
    stats["outputs"] = [_save(out, _out(a, a.image, "painted"))]
    return stats


def _setup_paint_out(p):
    _image(p)
    _a(p, "--remove", required=True,
       help="the set dressing's colours: class names (comma-separated) or a JSON spec "
            "(see key-figure's --protect for the shapes)")
    _a(p, "--keep", help="colours that are never painted (the held prop's): same shapes as --remove")
    _a(p, "--ground", metavar="COLOR", help="the colour to paint with (default: the corners' median)")
    _a(p, "--min-w", type=int, default=0, help="only paint masses at least this wide, px")
    _a(p, "--min-h", type=int, default=0, help="only paint masses at least this tall, px")
    _a(p, "--grounded", type=float, default=0.0,
       help="only paint masses whose bottom sits at or below this share of the frame height")
    _a(p, "--keep-above-surface", action="store_true",
       help="a prop resting on a painted mass is restored above the mass's tabletop row")
    _a(p, "--surface-min", type=int, help="the tabletop row's minimum run, px (default: half the mass's width)")
    _out_flag(p)


def t_composite_back(a):
    from . import figurekey
    box = tuple(int(x) for x in a.box.split(","))
    if len(box) != 4:
        raise ValueError("--box is l,t,r,b")
    out, stats = figurekey.composite_back(imgio.load(a.source), imgio.load(a.image), box,
                                          _colour_spec_arg(a.keep))
    stats["outputs"] = [_save(out, _out(a, a.image, "composited"))]
    return stats


def _setup_composite_back(p):
    p.add_argument("source", help="the original picture, before the repaint")
    _image(p)
    _a(p, "--box", required=True, help="the repainted box, l,t,r,b in px")
    _a(p, "--keep", required=True,
       help="the intended silhouette's colours: class names (comma-separated) or a JSON spec "
            "(see key-figure's --protect for the shapes)")
    _out_flag(p)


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


def _setup_classes(p):
    p.add_argument("images", nargs="+", help="the frames, in timeline order")
    _a(p, "--sat", type=int, default=40, help="channel spread a gold or plum pixel must clear (default 40)")
    _a(p, "--steel-spread", type=int, default=20, help="channel spread at or under which a cool-ordered pixel is steel (default 20)")
    _a(p, "--alpha-min", type=int, default=1, help="alpha that counts as the object (default 1)")
    _a(p, "--box", metavar="X,Y,W,H", help="only look inside this box (read from the first frame)")


def _setup_patch(p):
    _image(p)
    _a(p, "--patch", metavar="LINE", help="the patch in the line form: region:box=1x2x30x40;fill:color=ff2040 (quote-free by design; see design/region-patches.md)")
    _a(p, "--patch-file", metavar="FILE", help="the patch in the structured (JSON) form, read from a file")
    _a(p, "--patch-stdin", action="store_true", help="the patch in the structured (JSON) form, read from stdin — the route for content a shell would mangle")
    _a(p, "--parts", metavar="FILE", help="the parts part= addressing resolves against: a JSON object naming each part's box as x,y,w,h, or a record carrying the parts — a subject record's parts section, or a cutout record")
    _a(p, "--stack", metavar="FILE", help="a patch stack record (the state-set form): with --add, --disable, --enable or --revert it edits the stack; alone, it renders the stack onto the picture")
    _a(p, "--add", action="store_true", help="with --stack: add the patch named by --patch/--patch-file/--patch-stdin to the stack, enabled")
    _a(p, "--disable", metavar="ID", help="with --stack: disable the named patch — it stays in the stack and is skipped at render")
    _a(p, "--enable", metavar="ID", help="with --stack: re-enable the named patch")
    _a(p, "--revert", metavar="ID", help="with --stack: revert the named patch — take it out of the stack")
    _a(p, "--region", metavar="REGION", help="a region (box=.., cell=.., part=..): with no patch, print its hash for an expect: precondition; with --verify, the declared region judged")
    _a(p, "--verify", metavar="BEFORE", help="judge this picture (after) against BEFORE under --region: the changed-inside / changed-outside counts; fails when a pixel outside changed")
    _out_flag(p)


def _setup_census(p):
    _image(p)
    _a(p, "--station", action="append", required=True, metavar="NAME=X,Y,W,H",
       help="a named seat window; repeat for each station")
    _a(p, "--bright", type=float, default=40.0, help="luminance a pixel must clear to count as the piece, not the stage (default 40)")
    _a(p, "--differ-tol", type=float, default=0.065,
       help="chromatic distance at which two station colours read as different (default 0.065)")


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


def _setup_ocr(p):
    p.add_argument("images", nargs="+", help="one or more pictures")
    _a(p, "--box", help="read only this region, X,Y,W,H in pixels (or fractions)")
    _a(p, "--expect", help="text known to be drawn; adds a match ratio and fails the read under --ok-match")
    _a(p, "--min-conf", type=float, default=70.0, help="the check fails when mean confidence is under this (default 70)")
    _a(p, "--psm", type=int, default=6, choices=[3, 4, 6, 7, 8, 11, 13], help="Tesseract page mode: 6 block (default), 7 one line, 11 sparse text")
    _a(p, "--lang", default="eng", help="Tesseract language (default eng)")
    _a(p, "--ref-height", type=int, default=1080, help="report glyph height as if the picture were this many rows tall (default 1080)")
    _a(p, "--ok-conf", type=float, default=80.0, help="confidence for a clean read (default 80)")
    _a(p, "--ok-xh", type=float, default=9.0, help="x-height in px at --ref-height for a clean read (default 9)")
    _a(p, "--ok-contrast", type=float, default=4.5, help="text contrast ratio for a clean read (default 4.5)")
    _a(p, "--ok-match", type=float, default=0.8, help="match ratio with --expect for a clean read (default 0.8)")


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


def _setup_fit_like(p):
    _image(p)
    _a(p, "--like", help="the picture to match: same canvas size, body size and position")
    _a(p, "--geometry", help="instead of --like, a recorded W,H,LEFT,TOP,RIGHT,BOTTOM (the box is the reference body)")
    _a(p, "--method", default="area", choices=["area", "nearest", "detail", "keep-interior"], help="how to scale (default area)")
    _a(p, "--v-align", default="bottom", choices=["top", "center", "bottom"], help="line up the bodies by top, centre or bottom edge (default bottom)")
    _a(p, "--h-align", default="center", choices=["left", "center", "right"], help="line up the bodies by left, centre or right edge (default center)")
    _a(p, "--grid", help="PITCH[,X,Y] cell grid of art built on cells; a matching pitch sets the scale so cells stay whole")
    _a(p, "--alpha-min", type=int, default=128, help="alpha that counts as solid body (default 128)")
    _out_flag(p)


def _setup_group(p):
    p.add_argument("images", nargs="+", help="the pictures, in order")
    _a(p, "--labels", help="captions, comma separated, one per picture")
    _a(p, "--names", action="store_true", help="caption each picture with its file name")
    _a(p, "--cell", default="smallest", help="cell size: smallest, largest or WxH (default smallest)")
    _a(p, "--cols", type=int, help="columns (default: a wide sheet)")
    _a(p, "--max-side", type=int, default=1920, help="shrink so the long side is at most this (0 keeps full size; default 1920)")
    _out_flag(p)


def _setup_wang(p):
    _a(p, "--kind", default="wang-corner-16", choices=["seamless", "wang-corner-16", "wang-edge-16", "blob-47"], help="the set (default wang-corner-16)")
    _a(p, "--size", type=int, default=64, help="tile size in px (default 64)")
    _a(p, "--from", dest="first", help="the first material: a picture or a colour (default a placeholder colour)")
    _a(p, "--to", dest="second", help="the second material: a picture or a colour (default a placeholder colour)")
    _a(p, "--feather", type=float, default=0.0, help="blur the border between the materials by this many px (default 0, hard edge)")
    _a(p, "--masks-only", action="store_true", help="write only the mask sheet (white = second material), e.g. for a masked-edit workflow")
    _a(p, "--each", action="store_true", help="also write every mask as its own picture")
    _a(p, "--tileset", metavar="RES_PATH", help="also write a Godot 4 TileSet for the atlas; RES_PATH is where the sheet will be in the project (res://...)")
    _a(p, "--name-first", default="first", help="terrain name of the first material in the TileSet")
    _a(p, "--name-second", default="second", help="terrain name of the second material in the TileSet")
    _a(p, "--out-dir", help=f"folder for the results (default ./{OUT_DIR}/wang-KIND)")


def _setup_wfc(p):
    _a(p, "--kind", default="wang-corner-16", choices=["seamless", "wang-corner-16", "wang-edge-16", "blob-47"], help="the set (default wang-corner-16)")
    _a(p, "--width", type=int, default=12, help="layout width in tiles (default 12)")
    _a(p, "--height", type=int, default=9, help="layout height in tiles (default 9)")
    _a(p, "--seed", type=int, default=1, help="the recorded seed the layout is collapsed from (default 1)")
    _a(p, "--retries", type=int, default=5, help="how many recorded seeds to try before reporting no completion (default 5)")
    _a(p, "--fixed", help="cells fixed before collapsing: X,Y:MASK;X,Y:MASK")
    _a(p, "--periodic", action="store_true", help="the layout wraps at its edges")
    _a(p, "--size", type=int, default=32, help="tile size in px for the layout picture (default 32)")
    _a(p, "--from", dest="first", help="the first material: a picture or a colour (default a placeholder colour)")
    _a(p, "--to", dest="second", help="the second material: a picture or a colour (default a placeholder colour)")
    _a(p, "--feather", type=float, default=0.0, help="blur the border between the materials by this many px (default 0, hard edge)")
    _a(p, "--tileset", metavar="RES_PATH", help="also write the set's sheet and a Godot 4 TileSet for it; RES_PATH is where the sheet will be in the project (res://...)")
    _a(p, "--name-first", default="first", help="terrain name of the first material in the TileSet")
    _a(p, "--name-second", default="second", help="terrain name of the second material in the TileSet")
    _a(p, "--out-dir", help=f"folder for the results (default ./{OUT_DIR}/wfc-KIND)")


def _setup_wfc_sample(p):
    _image(p)
    _a(p, "--width", type=int, default=24, help="output width in cells (default 24)")
    _a(p, "--height", type=int, default=24, help="output height in cells (default 24)")
    _a(p, "--pattern", type=int, default=3, help="pattern size: every pattern-by-pattern neighbourhood of the output occurs in the sample (default 3)")
    _a(p, "--seed", type=int, default=1, help="the recorded seed the field is collapsed from (default 1)")
    _a(p, "--retries", type=int, default=5, help="how many recorded seeds to try before reporting no completion (default 5)")
    _a(p, "--fixed", help="cells fixed before collapsing: X,Y:#rrggbb;X,Y:#rrggbb")
    _a(p, "--not-periodic", action="store_true", help="do not wrap the output's edges (periodic output tiles by construction)")
    _out_flag(p)


def _setup_rewrite(p):
    _image(p)
    _a(p, "--brick", default="layout-cleanup", choices=["layout-grow", "layout-retract", "layout-connect", "layout-smooth", "layout-sprinkle", "layout-cleanup"], help="the cleanup brick to run (default layout-cleanup, the whole recipe)")
    _a(p, "--seed", type=int, default=1, help="the recorded seed the pass is run from (default 1)")
    _a(p, "--cell", type=int, default=16, help="cell size, px, for the cleaned map picture (default 16)")
    _out_flag(p)


def _setup_marching(p):
    _image(p)
    _a(p, "--size", type=int, default=32, help="tile size in px for the dressed layout picture (default 32)")
    _a(p, "--from", dest="first", help="the first material: a picture or a colour (default a placeholder colour)")
    _a(p, "--to", dest="second", help="the second material: a picture or a colour (default a placeholder colour)")
    _a(p, "--feather", type=float, default=0.0, help="blur the border between materials by this many px (default 0, hard edge)")
    _a(p, "--tileset", metavar="RES_PATH", help="also write a Godot 4 TileSet for the dressed tiles; RES_PATH is where the sheet will be in the project (res://...)")
    _a(p, "--name-first", default="first", help="terrain name of the first material in the TileSet")
    _a(p, "--name-second", default="second", help="terrain name of the second material in the TileSet")
    _out_flag(p)


def _setup_seam_proof(p):
    _image(p, "image")
    _a(p, "--kind", default="wang-corner-16", choices=["seamless", "wang-corner-16", "wang-edge-16", "blob-47"], help="the set in the atlas (default wang-corner-16)")
    _a(p, "--size", type=int, default=64, help="tile size in px in the atlas (default 64)")
    _a(p, "--cols", type=int, help="tiles per row in the atlas (default: the set's usual sheet layout)")
    _a(p, "--from", dest="first", help="the first material: a picture or a colour (default a placeholder colour)")
    _a(p, "--to", dest="second", help="the second material: a picture or a colour (default a placeholder colour)")


def _setup_filter(p):
    p.add_argument("name", nargs="?", help="the filter (see --list): canny, sobel, scharr, prewitt, laplacian, dog, threshold, blur, ...")
    p.add_argument("image", nargs="?", help="a picture file")
    _a(p, "--set", action="append", metavar="NAME=VALUE", help="a setting, for example --set low=30 (repeatable)")
    _a(p, "--list", action="store_true", help="list the filters with their settings and defaults")
    _out_flag(p)


def _setup_despeckle(p):
    _image(p); _a(p, "--min-area", type=int, help="clear every separate mass smaller than this many px (default: keep only the largest mass)")
    _a(p, "--alpha-min", type=int, default=128, help="alpha that counts as solid (default 128)"); _out_flag(p)


def _setup_flip(p):
    _image(p); _a(p, "--vertical", action="store_true", help="flip top to bottom instead of left to right"); _out_flag(p)


def _setup_rotate(p):
    _image(p)
    _a(p, "--angle", type=float, required=True, help="degrees to turn, clockwise (90 turns a vertical piece horizontal; right angles are exact, no pixel blended or lost)")
    _a(p, "--method", choices=["nearest", "bilinear", "bicubic"], default="nearest",
       help="how other angles resample: nearest keeps exact pixels (default, the pixel-art choice), bilinear and bicubic blend")
    _a(p, "--canvas", choices=["expand", "keep"], default="expand",
       help="expand grows the canvas so the whole turned picture fits (default); keep holds the original size and loses what turns outside it")
    _a(p, "--bg", metavar="COLOR", help="paint the corners the turn exposes this colour, opaque (default: leave them transparent)")
    _out_flag(p)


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


def _setup_ladder(p):
    p.add_argument("plain", help="the plain (start) state")
    p.add_argument("finished", help="the finished (end) state, the same size")
    _a(p, "--ts", metavar="LIST", help="comma-separated ladder steps (default 0,0.3,0.55,0.8,1)")
    _a(p, "--palette", metavar="COLORS", help="'#1a1c2c,#5d275d,...' (default: the palette the two states share)")
    _a(p, "--palette-file", metavar="FILE", help="a .hex or .txt file, one colour per line")
    _a(p, "--out-dir", help=f"folder for the states (default ./{OUT_DIR}/ladder)")


def _setup_hue_band(p):
    _image(p)
    _a(p, "--lo", type=float, required=True, help="the band's low hue, degrees 0-360 (above --hi wraps the band through red)")
    _a(p, "--hi", type=float, required=True, help="the band's high hue, degrees 0-360")
    _a(p, "--shift", type=float, required=True, help="degrees to rotate the band's hues by (may be negative)")
    _a(p, "--sat-min", type=float, default=0.43, help="only pixels at least this saturated move (default 0.43)")
    _a(p, "--val-min", type=float, default=0.33, help="only pixels at least this bright move (default 0.33)")
    _out_flag(p)


def _setup_treat(p):
    from .treat import POST_KINDS

    _image(p)
    _a(p, "--kind", required=True, choices=list(POST_KINDS), help="the post treatment to apply (issue #2550)")
    _a(p, "--strength", type=float, help="the treatment's strength, 0 to 1 (every kind but rotate names one)")
    _a(p, "--degrees", type=float, default=0.0, help="the turn a rotate names, in degrees clockwise (default 0)")
    _a(p, "--seed", type=int, default=0, help="the seed for the seeded kinds (grain, glitch); the same seed repeats exactly (default 0)")
    _a(p, "--look", help="the tint a color-grade or monochrome names (cool, warm, sepia, faded, magenta; default cool)")
    _out_flag(p)


def _setup_unfake(p):
    _image(p); _a(p, "--colors", type=int, default=0, help="structure colours for the rebuild (0 = pick from the picture; clamped to 16-48)")
    _a(p, "--detect-only", action="store_true", help="only report the grid that would be recovered"); _out_flag(p)


def _setup_snap_seq(p):
    p.add_argument("frames", nargs="+", help="the frames, in order, all the same size")
    _a(p, "--palette", metavar="COLORS", help="'#1a1c2c,#5d275d,...'"); _a(p, "--palette-file", metavar="FILE", help="a .hex or .txt file, one colour per line")
    _a(p, "--colors", type=int, default=0, help="instead: learn a shared palette of this many colours from the frames")
    _a(p, "--margin", type=float, default=0.02, help="OKLab margin: keep the previous frame's colour while it is this close to the best match (default 0.02)")
    _a(p, "--mode", choices=["loop", "once", "pingpong"], default="loop", help="loop seeds the first frame from the last (default loop)")
    _a(p, "--alpha-min", type=int, default=128, help="alpha that counts as opaque (default 128)")
    _a(p, "--out-dir", help=f"folder for the frames (default ./{OUT_DIR}/sequence)")


def _setup_colour_lock(p):
    p.add_argument("frames", nargs="+", help="the frames, in order, all the same size")
    _a(p, "--master", help="the reference picture (default: the first frame)")
    _a(p, "--strength", type=float, default=1.0, help="how much of the chroma drift to remove, 0 to 1 (default 1)")
    _a(p, "--colors", type=int, default=12, help="reference colours learned per height band (default 12)")
    _a(p, "--out-dir", help=f"folder for the frames (default ./{OUT_DIR}/sequence)")


def _setup_majority_vote(p):
    _image(p); _a(p, "--to", type=int, help="output width in cells (the height follows the picture's shape)")
    _a(p, "--block", type=int, default=8, help="source pixels per cell when --to is not given (default 8, the flat finish supersample)"); _out_flag(p)


def _setup_clean_lone(p):
    _image(p); _a(p, "--spare-contrast", type=float, default=90.0, help="weighted-RGB distance at or over which a lone pixel in a worked spot is spared as detail (default 90)"); _out_flag(p)


def _setup_outline(p):
    _image(p); _out_flag(p)


def _setup_shade_steps(p):
    _image(p); _a(p, "--amount", type=float, default=0.25, help="how far each step moves toward black or white (default 0.25)")
    _a(p, "--which", choices=["darker", "lighter"], default="lighter", help="which step picture to write (default lighter, the hit-flash version)"); _out_flag(p)


def _setup_normal_map(p):
    _image(p); _a(p, "--strength", type=float, default=2.0, help="how steep the slopes read (0 makes a flat map)")
    _a(p, "--pillow", type=float, default=1.0, help="how much the silhouette's rounded pillow counts (0 = none)")
    _a(p, "--relief", type=float, default=1.0, help="how much the picture's own shading counts (0 = none)"); _out_flag(p)


def _setup_material_maps(p):
    _image(p); _a(p, "--base", type=float, default=0.85, help="the matte roughness most of the picture keeps (0 to 1)")
    _a(p, "--gloss", type=float, default=1.0, help="how far a highlight's roughness falls (0 = everything stays at base)")
    _a(p, "--emissive-color", default=None, help="the colour that glows, e.g. #ff3c00 (default: the picture's own brightest pixels)")
    _a(p, "--emissive-strength", type=float, default=1.0, help="how strong the glow is")
    _a(p, "--strength", type=float, default=2.0, help="normal-map strength for the lit preview's slopes")
    p.add_argument("--out", default=None, help="output file stem: writes <stem>-height.png, -roughness.png, -emissive.png and -lit.png")


def _setup_diff(p):
    p.add_argument("a", help="before: a picture, or a folder of pictures")
    p.add_argument("b", help="after: a picture, or a folder (files are paired by name)")
    _a(p, "--tol", type=int, default=0, help="per-channel difference that still counts as the same")
    _a(p, "--ignore", action="append", metavar="X,Y,W,H", help="a box that never counts (repeatable; in folder mode pixels, applied to every pair)")
    _a(p, "--max-ratio", type=float, help="exit 1 when more than this share of pixels changed (in a folder: in any pair)")
    _a(p, "--heatmap", metavar="PNG_OR_FOLDER", help="also write the heat map here (a folder in folder mode: one per changed pair)")
    _a(p, "--pattern", default="*", help="folder mode: only names matching this glob (default *)")
    _a(p, "--recursive", action="store_true", help="folder mode: include subfolders (paired by relative path)")
    _a(p, "--strict", action="store_true", help="folder mode: also exit 1 when a name has no partner in the other folder")


def _setup_heatmap(p):
    p.add_argument("a", help="before"); p.add_argument("b", help="after")
    _a(p, "--tol", type=int, default=0); _a(p, "--ignore", action="append", metavar="X,Y,W,H")
    _a(p, "--boxes", action="store_true", help="outline the changed regions"); _a(p, "--flat", action="store_true", help="one red instead of a hot gradient"); _out_flag(p)


def _setup_overlay(p):
    p.add_argument("base", help="the picture to draw on (the target)"); p.add_argument("ref", help="the picture laid over it (the source)")
    _a(p, "--anchor-ref", required=True, metavar="X,Y", help="a pixel on the source that lands on --anchor-base")
    _a(p, "--anchor-base", required=True, metavar="X,Y", help="the pixel on the base that receives it")
    _a(p, "--scale", type=float, default=1.0, help="scale the source first"); _a(p, "--opacity", type=float, default=1.0, help="blend strength of the source (default 1: laid on at full strength; below 1 ghosts it into the base)")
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


def _setup_smear(p):
    _image(p, "sprite")
    _a(p, "--radii", required=True, metavar="RX,RY", help="the ellipse the sprite travels, in pixels")
    _a(p, "--center", metavar="X,Y", help="the ellipse centre on the frame (default: the frame's centre)")
    _a(p, "--angle", type=float, default=0.0, help="where the sprite sits on the path now, in degrees (0 at 3 o'clock, growing clockwise; default 0)")
    _a(p, "--dir", choices=["cw", "ccw"], default="ccw", help="which way the sprite travels (default ccw, the spin the tool was proven on); the smear trails the other way")
    _a(p, "--trail", type=float, default=144.0, help="how much of the path the wake covers, in degrees (default 144, the trailing 40 percent)")
    _a(p, "--slices", type=int, default=36, help="graduated slices the band is drawn in (default 36)")
    _a(p, "--alpha-lo", type=int, default=30, help="the band's alpha at its tail (default 30)"); _a(p, "--alpha-hi", type=int, default=255, help="the band's alpha at the sprite (default 255)")
    _a(p, "--exponent", type=float, default=1.6, help="how the alpha grows toward the sprite (default 1.6)")
    _a(p, "--thickness", default="9,32", metavar="LO,HI", help="the band's thickness at tail and at the sprite, in pixels (default 9,32)")
    _a(p, "--colour", "--color", dest="colour", metavar="COLOR", help="the band's colour (default: the sprite's own dominant colour)")
    _a(p, "--ghosts", type=int, default=3, help="ghost copies of the sprite at earlier phases (default 3, 0 for none)")
    _a(p, "--ghost-step", type=float, default=20.0, help="degrees of path between ghosts (default 20)")
    _a(p, "--ghost-alpha", type=float, default=0.32, help="the nearest ghost's strength, as a share of the sprite's alpha (default 0.32)")
    _a(p, "--ghost-falloff", type=float, default=0.5, help="each farther ghost keeps this share of the previous one's strength (default 0.5)")
    _a(p, "--base", metavar="PNG", help="a frame to draw the smear over (its size becomes the frame's)")
    _a(p, "--size", metavar="WxH", help="the frame's size (default: fitted to the ellipse, the band and the sprite)")
    _a(p, "--frames", type=int, default=1, help="frames to write, the head advancing --advance degrees a frame in the travel direction (default 1)")
    _a(p, "--advance", type=float, default=6.0, help="degrees the head moves per frame with --frames (default 6)")
    _a(p, "--out-dir", help="with --frames: the folder frames land in"); _out_flag(p)


def _setup_grow(p):
    _image(p, "base")
    _a(p, "--structure", required=True, metavar="PNG", help="the grown structure, drawn over the base as it grows")
    _a(p, "--at", metavar="X,Y", help="where the structure's top left lands on the base (default 0,0)")
    _a(p, "--seam", metavar="X,Y", help="the point of the structure that stays registered as it grows, in structure pixels (default: the base centre in scale mode, the join edge in reveal mode)")
    _a(p, "--mode", choices=["scale", "reveal"], default="scale", help="scale: the structure swells in from the seam; reveal: a front sweeps out from the seam and uncovers it (default scale)")
    _a(p, "--from", dest="from_scale", type=float, default=0.18, help="scale mode: the scale the growth starts from (default 0.18, the production's swell start; its cap pop used 0.25)")
    _a(p, "--direction", choices=["left", "right", "up", "down"], default="left", help="reveal mode: which way the front sweeps from the seam (default left, the production's haft reveal)")
    _a(p, "--easing", choices=["linear", "smooth", "in", "out"], default="smooth", help="how progress maps to growth (default smooth, the production's curve)")
    _a(p, "--frames", type=int, default=1, help="frames to write, running the growth from its start to its completion (default 1, drawn at --t)")
    _a(p, "--t", type=float, default=0.5, help="with one frame: where in the growth to draw it, 0 to 1 (default 0.5)")
    _a(p, "--glow", type=float, default=0.8, help="the glow's strength at mid-growth (default 0.8, the production's peak)")
    _a(p, "--glow-floor", type=float, default=0.35, help="the glow's strength at the growth's ends (default 0.35; --glow 0 with --glow-floor 0 for no glow)")
    _a(p, "--glow-size", type=int, help="the glow disc's size in pixels (default: three quarters of the structure's larger side)")
    _a(p, "--glow-colour", "--glow-color", dest="glow_colour", metavar="COLOR", help="the glow's colour (default: the structure's own dominant colour)")
    _a(p, "--glow-at", metavar="X,Y", help="scale mode: the structure point the glow rides, in structure pixels (default: the opaque point farthest from the seam — the growth's tip)")
    _a(p, "--out-dir", help="with --frames: the folder frames land in"); _out_flag(p)


def _setup_tween(p):
    _image(p, "layer")
    _a(p, "--keys", required=True, metavar="SPEC", help="the keyframes: FRAME: prop=value, prop=value; FRAME: ... — properties x, y, scale, lean, each keyed at least twice (example: 0: x=0, y=0, scale=1; 24: x=200, y=0, lean=20, scale=2)")
    _a(p, "--anchor", metavar="X,Y", help="the point of the layer the position keys place and scale and lean turn about, in layer pixels (default: the layer's centre)")
    _a(p, "--easing", default="smooth", help="the curve every property travels: linear, smooth, in or out (default smooth, the production's curve); or one per property, as x=smooth, lean=in")
    _a(p, "--move", choices=["lerp", "bob"], default="lerp", help="how the layer travels between keyed positions: lerp straight, or bob — arcing up between keyed positions and landing on each (default lerp)")
    _a(p, "--bob", type=float, default=10.0, help="with --move bob: how high the arc rises, in pixels (default 10, the production's step-bob)")
    _a(p, "--size", metavar="WxH", help="the frame's size (default: the base's size, when a base is given)")
    _a(p, "--base", metavar="PNG", help="a frame to draw the tween over (its size becomes the frame's)")
    _a(p, "--frame", type=int, help="write only this frame (default: every frame from the first key to the last)")
    _a(p, "--out-dir", help="with a run of frames: the folder frames land in"); _out_flag(p)


def _setup_assemble(p):
    p.add_argument("spec", help="the assembly spec (JSON): size, frames, fps and the layer stack — each layer names its picture or pictures (paths read from the spec's own folder), its place (one point, or a table keyed by frame), the anchors it declares, and the attachment it makes")
    _a(p, "--frames", type=int, help="how many frames to assemble (default: the spec's frames)")
    _a(p, "--fps", type=int, help="the clip's frame rate (default: the spec's fps, or 12)")
    _a(p, "--size", metavar="WxH", help="the canvas size (default: the spec's size, or the bottom layer's size)")
    _a(p, "--fit", choices=["clip", "strict"], default="clip", help="clip: a layer may reach past the canvas and is cut at its edge; strict: a layer that does not fit the canvas refuses the assembly (default clip)")
    _a(p, "--tolerance", type=float, default=1.0, help="how far apart an attachment's two anchors may sit, in pixels, before the report names it (default 1)")
    _a(p, "--frames-only", action="store_true", help="write the frames only, no clip (the clip encode needs ffmpeg)")
    _a(p, "--clip-only", action="store_true", help="write the clip only, no frame set — the frames stay in memory on their way to the encode")
    _a(p, "--out-dir", help="the folder the frames land in")
    _a(p, "--out", help=f"where to write the clip (default {OUT_DIR}/SPEC-assemble.mp4)")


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


tool("Look at a picture", "info", "size, content box, margins, dominant colours. Not for colours alone, use palette", t_info, _setup_info)
tool("Look at a picture", "probe", "the colour of a pixel at given coordinates", t_probe, _setup_probe)
tool("Look at a picture", "count", "count pixels near a colour or darker than a limit. Not for the colour at one pixel, use probe", t_count, _setup_count)
tool("Look at a picture", "spans", "the subject row by row: runs of pixels and their colours", t_spans, _setup_spans)
tool("Look at a picture", "regions", "find the elements on a screen and check layout (edges, overlaps, gaps)", t_regions, _setup_regions)
tool("Look at a picture", "contrast", "text contrast ratio in a box (WCAG)", t_contrast, _setup_contrast)
tool("Look at a picture", "ocr", "read the text in a picture and rate how readable it is (needs Tesseract)", t_ocr, _setup_ocr)
tool("Look at a picture", "filter", "edge maps, outlines and other filtered views, for preparing a picture before a vision-model review", t_filter, _setup_filter)
tool("Look at a picture", "gridlines", "draw a labeled coordinate grid over a picture. Not for reading the colour at a pixel, use probe", t_gridlines, _setup_grid)
tool("Cut and fit", "crop", "cut out a box, optionally enlarged", t_crop, _setup_crop)
tool("Cut and fit", "trim", "cut away empty margins", t_trim, _setup_trim)
tool("Cut and fit", "pad", "add margins or place a picture on a bigger canvas", t_pad, _setup_pad)
tool("Cut and fit", "fit", "scale the subject to fit a canvas, centred or standing on the bottom edge. Not for matching a reference picture, use fit-like", t_fit, _setup_fit)
tool("Cut and fit", "fit-like", "place a cut-out on a canvas exactly like a reference picture (size, body size, position). Not for cutting out a box, use crop; not for resizing, use scale", t_fit_like, _setup_fit_like)
tool("Cut and fit", "despeckle", "keep only the main mass of a cut-out, or clear small specks", t_despeckle, _setup_despeckle)
tool("Cut and fit", "flip", "mirror a picture", t_flip, _setup_flip)
tool("Cut and fit", "rotate", "turn a picture by an angle in degrees, clockwise; right angles are exact", t_rotate, _setup_rotate)
tool("Cut and fit", "scale", "resize a picture to a size or by a factor, with a named method (smooth, exact pixels, thin-line safe)", t_scale, _setup_scale)
tool("Cut and fit", "alpha", "apply a soft, crisp or hard edge rule to transparency", t_alpha, _setup_alpha)
tool("Colour", "palette", "dominant colours and how many colours are used. Not for repainting to a palette, use snap", t_palette, _setup_palette)
tool("Colour", "snap", "repaint to a palette, or reduce to N colours. Not for listing colours, use palette; not for a frame sequence, use snap-seq", t_snap, _setup_snap)
tool("Colour", "ladder", "the stepped states between two graded states of one sprite — plain to finished — mixed at each t and snapped to the palette both states share, the two ends byte-identical to the inputs. Not for repainting one picture to a palette, use snap; not for a frame sequence, use snap-seq", t_ladder, _setup_ladder)
tool("Colour", "hue-band", "rotate one hue band of a picture by a stated number of degrees: the band's colours move with their shading kept, every other colour is byte-untouched. Not for repainting to a palette, use snap; not for correcting locked colours onto their canon, use colour-fix", t_hue_band, _setup_hue_band)
tool("Colour", "treat", "apply one deterministic post treatment to a picture (issue #2550): blur, chromatic-aberration, glitch, block-glitch, vignette, color-grade, monochrome, posterise, sketch, negative or grain, at a strength of 0 to 1, or rotate — the finished frame turned by a stated number of degrees clockwise, the one kind that reads no strength — a pure function of the picture, the kind, the strength and the seed, so the same treatment of the same picture is byte-identical. The result names its output by absolute path. The stills leg of a scene's authored treatments; a film take's treatments are applied by the film job itself. Not for repainting to a palette, use snap", t_treat, _setup_treat)
tool("Colour", "normal-map", "make a normal map from the picture itself (silhouette pillow plus shading relief)", t_normal_map, _setup_normal_map)
tool("Colour", "material-maps", "make the normal map's companions from the picture itself (height, roughness, emissive) plus a lit preview under a few point lights", t_material_maps, _setup_material_maps)
tool("Colour", "snap-seq", "quantize a frame sequence to one shared palette, holding each pixel's previous colour within an OKLab margin so it does not flicker", t_snap_seq, _setup_snap_seq)
tool("Colour", "colour-lock", "remove only the chroma drift between frames, banded by body height; lightness never changes", t_colour_lock, _setup_colour_lock)
tool("Colour", "colour-fix", "correct a generated sprite's locked colours onto their canon: each failing colour assignment's selected pixels are rotated by their measured hue delta, shifted by their saturation delta and moved by their value ratio — scoped to the assignment's own colour window — and the corrected sprite is re-gated and carries its post-correction verdicts. The assignment list is data, read from a spec file or a subject record carrying one. Not for measuring without correcting, use colours; not for repainting to a palette, use snap", t_colour_fix, _setup_colour_fix)
tool("Key and tiles", "unfake", "recover the real pixel grid of fake pixel art and rebuild it at its true native size", t_unfake, _setup_unfake)
tool("Colour", "majority-vote", "shrink flat art by majority vote: each output cell takes the majority colour of its source block, never a blend. Not for resizing in general, use scale", t_majority_vote, _setup_majority_vote)
tool("Colour", "clean-lone", "repaint lone pixels with the colour that surrounds them, sparing high-contrast pixels in worked spots; a lone pixel interrupting a flat field is repainted whatever its contrast. Not for removing specks on clear ground, use despeckle", t_clean_lone, _setup_clean_lone)
tool("Colour", "outline", "draw the outline ring in a colour derived from the picture's dominant saturated hue, made very dark. Not for edge maps for a review, use filter", t_outline, _setup_outline)
tool("Colour", "shade-steps", "one darker and one lighter step per colour used, for lighting and hit-flash versions of map art", t_shade_steps, _setup_shade_steps)
tool("Compare", "diff", "count and locate changed pixels between two pictures, or pair two folders by file name. Not for a heat map picture, use heatmap", t_diff, _setup_diff)
tool("Compare", "heatmap", "a heat map of what changed between two pictures. Not for counts only, use diff", t_heatmap, _setup_heatmap)
tool("Compare", "overlay", "lay a source picture over a target at a scale and anchor point", t_overlay, _setup_overlay)
tool("Compare", "overlap", "compare two silhouettes: shape overlap score and a red/green/yellow picture", t_overlap, _setup_overlap)
tool("Compare", "onion", "blend two same-size pictures (onion skin)", t_onion, _setup_onion)
tool("Compare", "group", "one review sheet for a group of pictures, fitted to one cell size. Not for pictures side by side with captions, use montage", t_group, _setup_group)
tool("Compare", "montage", "pictures side by side with captions. Not for fitting a group to one cell size, use group", t_montage, _setup_montage)
tool("Compare", "motion", "how much changes from frame to frame", t_motion, _setup_motion)
tool("Compare", "classes", "material-class fractions of a frame sequence, frame by frame: how much of the object is gold, steel, plum or other under the colour rules, so a morph's state is measured across its timeline. Not for counting pixels near one colour in one picture, use count", t_classes, _setup_classes)
tool("Compare", "census", "station census of a staged frame: the mean colour of the bright pixels in each named seat window, and whether the stations' colours differ (compared on chromaticity, so a dimmer fill of the same colour is the same colour). Not for a picture's dominant colours, use palette", t_census, _setup_census)
tool("Region patches", "patch", "apply a declared-region patch (fill, swap, copy, stamp inside one named region, atomically, with a counted audit), read a region's hash for a patch's expect precondition, or verify a before/after pair against a declared region. Not for an unscoped edit, use the op itself", t_patch, _setup_patch)
tool("Stack and frames", "stack", "stack layers into one picture", t_stack, _setup_stack)
tool("Stack and frames", "sheet", "pack frames into a sheet. Not for cutting a sheet into frames, use split", t_sheet, _setup_sheet)
tool("Stack and frames", "split", "cut a sheet into frames. Not for packing frames into a sheet, use sheet", t_split, _setup_split)
tool("Stack and frames", "align", "line frames up on a baseline or centre so a loop does not wobble. The anchor is read from each frame's alpha silhouette and the result carries the basis (anchor, silhouette pixels, residual per frame); a frame that cannot be measured — opaque, so its alpha holds no silhouette, or empty of silhouette — is named with its reason and left where it was, never reported as a measured zero, and when nothing can be measured the tool refuses instead of writing an aligned set", t_align, _setup_align)
tool("Stack and frames", "smear", "a motion smear for a sprite travelling an elliptical path: a filled band trailing it, graduated in alpha and thickness toward the sprite, in the sprite's own dominant colour, plus ghost copies of the sprite at earlier phases. Not for blending two frames, use onion; not for measuring frame-to-frame change, use motion", t_smear, _setup_smear)
tool("Stack and frames", "grow", "a growth moment for a sprite: a new structure swells in from its seam over a run of frames, or is revealed by a front sweeping out from the seam, under a glow in the structure's own dominant colour that peaks mid-growth and settles as the growth completes. Not for a trail behind a moving sprite, use smear; not for joining finished frames, use stack", t_grow, _setup_grow)
tool("Stack and frames", "tween", "the in-between frames of one sprite layer travelling between keyframes: its position, size and lean each follow their own keys on their own named easing curve, turning about the layer's anchor, and a bob move arcs it up between keyed positions and lands it on each. Not for a growth moment, use grow; not for a trail behind a moving sprite, use smear; not for joining finished frames, use stack", t_tween, _setup_tween)
tool("Stack and frames", "assemble", "assemble drawn layers into an animation and encode it to a clip: a stack of layers (background plate, character pose, held pieces, effects) composited frame by frame, each layer placed once or by a table of places keyed by frame, and a piece may attach to another layer's named anchor point — placed by the attachment, or measured against it when it states its own place, with every disagreement named. The stack is data, read from a spec file. Not for one layer's in-between frames, use tween; not for stacking layers into one still picture, use stack; not for joining finished clips, use dd clip join", t_assemble, _setup_assemble)
tool("Key and tiles", "key", "remove a flat coloured background (chroma key, any colour)", t_key, _setup_key)
tool("Key and tiles", "key-figure", "key a figure off a ground by the figure's own protected colours: colours the caller declares are figure even where they match the ground exactly (a black coat on a near-black ground; clothing within the ground's distance of a plum plate), the silhouette closed and the exterior flooded from the border, every dropped mass reported, and a completeness read (protected coverage, kept-mass composition, extent, landmarks) that fails a fragment in plain words. Not for a flat saturated plate the figure shares no colour with, use key", t_key_figure, _setup_key_figure)
tool("Key and tiles", "paint-out", "paint set dressing out of a raw generated frame by colour class and grounding, under a keep list: masses the keep colours cover are never painted, and with the tabletop rule a prop resting on the removed piece is restored above its widest row instead of being swallowed with it. Every mass found is reported with what was done and why. Not for keying the figure itself, use key-figure", t_paint_out, _setup_paint_out)
tool("Key and tiles", "composite-back", "restore a repainted region from the source except its intended silhouette: inside a box, only the keep colours' masses touching the box's bottom edge are taken from the edited picture and every other pixel comes from the source — the remedy for an inpaint seam and a repainted background that is not quite the source's colour. Not for painting dressing out of a raw frame, use paint-out", t_composite_back, _setup_composite_back)
tool("Key and tiles", "plate", "repaint a flat background as one exact colour. Not for listing a picture's colours, use palette", t_plate, _setup_plate)
tool("Key and tiles", "wang", "the tiles, masks and sheet of a Wang or blob tile set for two materials. Not for generating a layout of tiles, use wfc", t_wang, _setup_wang)
tool("Key and tiles", "wfc", "collapse a seed-driven layout of Wang or blob tiles that all fit, from their peering bits. There is no backtracking: a cell with no tile left fails that seed, and another recorded seed is tried. Not for making the tile set itself, use wang", t_wfc, _setup_wfc)
tool("Key and tiles", "wfc-sample", "grow a larger field from one sample picture, where every small neighbourhood occurs in the sample. There is no backtracking: a contradiction fails that seed, and another recorded seed is tried.", t_wfc_sample, _setup_wfc_sample)
tool("Key and tiles", "rewrite", "clean up a painted region map with a rewrite-rule brick (grow, retract, connect, smooth, sprinkle, or the whole cleanup recipe), reproducible from its recorded seed. Not for laying tiles out, use wfc; not for dressing a map into tiles, use marching", t_rewrite, _setup_rewrite)
tool("Key and tiles", "marching", "dress a painted region map into wang-corner tiles by the marching-squares table, ready for the TileSet export. Not for cleaning a layout up first, use rewrite; not for making the tile set itself, use wang", t_marching, _setup_marching)
tool("Compare", "guide-check", "fit a generated frame back onto its guide render and score the agreement (silhouette, box, centre, worst region); a failure asks for a redraw, never a warp. Not for checking a tile seam, use seams; not for proving a tile set, use seam-proof", t_guide_check, _setup_guide_check)
tool("Compare", "anim-qa", "deterministic QA over a set of animation frames: foot-slide, loop seam, palette and accent drift, stray islands, collage grids, and readability at game size (64/128 px). Not for raw frame-to-frame change counts, use motion; not for fitting a frame to its guide, use guide-check", t_anim_qa, _setup_anim_qa)
tool("Compare", "stage-qa", "staged-frame measures over composited frames: soles on a shared floor line, feet-centroid station, figure height as a share of the frame, and — with --track — a designated object's path shape (centroid track, extents, ry/rx ratio, dwell at the extremes). Not for sprite-set motion QA, use anim-qa; not for fitting a frame to its guide, use guide-check", t_stage_qa, _setup_stage_qa)
tool("Compare", "proportions", "proportion stability of a character's pose keys against one skeleton: per-key landmarks (crown, shoulder, hip, sole), the spread of the figure's frame share and segment shares as generated, and the post-registration residuals — the gate a warped set cannot pass on its anchors alone. Not for frame-to-frame motion QA, use anim-qa; not for warping the keys onto the master, use key-reg", t_proportions, _setup_proportions)
tool("Compare", "key-reg", "register a character's pose keys onto the master key's skeleton: landmarks read from each silhouette, each key warped segment by segment onto the master's rows, the landmark table published before and after with the proportion verdicts. Not for measuring stability without warping, use proportions", t_key_reg, _setup_key_reg)
tool("Compare", "faces", "face hold of a character's pose keys against the master key: per-key feature layout, palette and thumbnail distances from the master's face, and a copy gate — a key whose face is the master's pixels pasted fails as a copy, not a hold. Not for body proportions, use proportions; not for frame-to-frame motion QA, use anim-qa", t_faces, _setup_faces)
tool("Compare", "face-crop", "crop one key's face zone: the reference picture a pose variant is generated under, so the face is drawn fresh per pose instead of pasted. Not for measuring a set, use faces", t_face_crop, _setup_face_crop)
tool("Compare", "prop-set", "gate a prop set — the separate sprites of one tracked object (a weapon's pieces) — against its declared spec: each piece's silhouette and colour measured (its declared anchor, and every other piece's, so swapped colours fail), a declared accent's presence, every pair of silhouettes' shape distance, each piece's share of the set's area, and, with --assembled, the pieces' stations along the whole object's long axis. Not for one picture's own quality, use info/probe; not for a character's pose keys, use proportions", t_prop_set, _setup_prop_set)
tool("Compare", "pose-variant", "a pose variant of a subject, gated against its master key: check a candidate on the figure's proportions (the key registration gate) and the held prop's scale (its head and length as ratios of the figure's height, the failure the edit route shipped at 1.76x), or generate one with --ask — the edit route in a loop, each failed attempt's measured deviations fed into the retry's ask. Not for measuring a whole key set's stability, use proportions; not for warping a variant onto the master, use key-reg", t_pose_variant, _setup_pose_variant)
tool("Compare", "markers", "the marker gate: a generated subject sprite checked against its subject's locked markers (the features that must read, in priority order) at the size it will be staged — rendered at the staged size first, then each marker measured in its region of the figure (colour shares, colour masses, horizontal banding) with per-marker verdicts and their measured basis. The marker list is data, read from a spec file or a subject record carrying one. Not for proportion stability across a key set, use proportions; not for frame-to-frame motion QA, use anim-qa", t_markers, _setup_markers)
tool("Compare", "style", "the style gate: a generated picture checked against a locked style profile (the grid the art must survive, the palette cap, the locked palette) on the picture as generated, before any finish — effective colours against the cap, the share of the figure that does not survive the finish's own majority vote onto the locked grid, and the share off the locked palette, each failing in plain words with its numbers when a generation drifts toward detailed illustration. The profile is data, read from a spec file or a subject record carrying one. Not for checking a finished picture's palette snap, use snap; not for the finish itself, use flat-finish", t_style, _setup_style)
tool("Compare", "style-profile", "derive a locked style profile from reference frames: the palette the references actually use (a colour must cover a stated share of its own frame to count), a cap set to the most effective colours any reference uses, on the grid the caller names — plus the conditioning terms (the prompt and avoid words) the profile hands a generation ask, so a generation is conditioned by the same data it will be gated against. Not for gating a picture, use style", t_style_profile, _setup_style_profile)
tool("Compare", "colours", "the colour gate: a generated sprite checked against its subject's locked colour assignments — named features with the canon colour each must wear. Each assignment's selected pixels are measured (median hue read circularly around canon, saturation, value) and a delta outside the assignment's stated band fails it in plain words with both numbers; a locked colour not present to measure fails as absent. The assignment list is data, read from a spec file or a subject record carrying one. Not for repainting colours onto canon, use colour-fix; not for the features that must read, use markers", t_colours, _setup_colours)
tool("Compare", "anchors", "a generated sprite's staging anchors, read from the picture itself: the crown, shoulder, hip and sole lines from its key-registration landmarks (the same read the proportion gate uses), and — where the caller names the colours — a grip point (the hand colour's largest mass outside the torso's span) and a contact point (the held prop colour's largest mass beyond the torso, on the grip's side). An anchor the picture cannot support is reported absent with its reason, never invented; the read builds the anchors object a picture-registry entry carries. Not for proportion stability across a key set, use proportions; not for warping keys onto a master, use key-reg", t_anchors, _setup_anchors)
tool("Key and tiles", "seam-proof", "prove a Wang or blob tile set in an atlas tiles exactly: every neighbourhood the set admits, assembled from the atlas and compared pixel for pixel with an independent global render, with seam-versus-interior counts. One differing pixel fails the proof; there is no near-match. Not for checking one repeating picture's seam, use seams; not for making the tile set, use wang; not for laying tiles out, use wfc", t_seam_proof, _setup_seam_proof)
tool("Key and tiles", "seamless", "make a picture tile without a seam. Not for checking a seam, use seams", t_seamless, _setup_seamless)
tool("Key and tiles", "seams", "check how visible the seam is when a picture repeats. Not for fixing a seam, use seamless", t_seams, lambda p: _image(p))
tool("Key and tiles", "pixelgrid", "find the cell grid of art made of cells; read or clean it", t_pixelgrid, _setup_pixelgrid)
tool("OpenCV checks (optional extra)", "find", "find where a small picture appears in a bigger one", t_find, _setup_find)
tool("OpenCV checks (optional extra)", "edges", "edge density", t_edges, lambda p: _image(p))
tool("OpenCV checks (optional extra)", "sharpness", "how sharp a picture is", t_sharpness, lambda p: _image(p))
tool("OpenCV checks (optional extra)", "rim", "check a cut-out for a leftover coloured fringe", t_rim, _setup_rim)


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
    return run_tool(args, run, missing={NeedsOpenCV: "needs_opencv", NeedsTesseract: "needs_tesseract", NeedsFFmpeg: "needs_ffmpeg"}, bad_kinds=("PIL",), render=_render)
