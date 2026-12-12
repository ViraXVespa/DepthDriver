"""The built-in ops: every image tool as a named pipeline op, plus the filters, the tile-set masks and the mesh check.

Each op is a small adapter: it reads its settings, calls the module in depthdriver.imaging (or .mesh), and returns a
picture, facts, or both. The same op is on the command line as `dd img <tool>` (the `cli` field says which). Settings
default so that an op with none given does something sensible; nothing here assumes an art style.
"""
from __future__ import annotations

from PIL import Image

from depthdriver.imaging import imgio

from .core import Op, OpError, OpResult, Param as P, register

EDGE_SIDES = ("top", "center", "bottom")


def op(id, label, about, group, params=(), takes="picture", makes="picture", needs=(), cli=None):
    def deco(fn):
        register(Op(id, label, about, group, fn, tuple(params), takes, makes, tuple(needs), cli=cli if cli is not None else f"dd img {id}"))
        return fn
    return deco


def _box(text, im):
    if text is None:
        raise OpError("a box is needed (X,Y,W,H)")
    return imgio.parse_box(text, im.size)


def _load(path) -> Image.Image:
    return imgio.load(path)


# ---------------------------------------------------------------- cut and fit
G = "Cut and fit"


@op("trim", "Trim margins", "Cut away empty margins (clear pixels, or a background colour).", G, [
    P("pad", "int", 0, "margin to leave around the subject, px"), P("alpha_min", "int", 1, "alpha that counts as content"),
    P("bg", "color", None, "trim a flat background of this colour instead of clear pixels"), P("tol", "int", 0, "colour tolerance for bg")])
def _trim(ctx, im, pad, alpha_min, bg, tol):
    from depthdriver.imaging import crop
    return crop.trim(im, pad, alpha_min, bg, tol)


@op("crop", "Crop", "Cut out a box.", G, [P("box", "box", required=True, help="X,Y,W,H in px (or fractions)"), P("pad", "int", 0, "grow the box by this many px")])
def _crop(ctx, im, box, pad):
    from depthdriver.imaging import crop
    return crop.crop(im, _box(box, im), pad)


@op("pad", "Pad", "Add margins, or place the picture on a bigger canvas.", G, [
    P("all", "int", 0, "margin on every side"), P("left", "int"), P("top", "int"), P("right", "int"), P("bottom", "int"),
    P("to", "size", None, "or: a canvas size to place the picture on"),
    P("anchor", "choice", "center", "where it sits on that canvas", ("center", "top", "bottom", "left", "right", "top-left", "top-right", "bottom-left", "bottom-right")),
    P("color", "color", None, "margin colour (default clear)")])
def _pad(ctx, im, to, anchor, color, **m):
    from depthdriver.imaging import crop
    col = tuple(color) + (255,) if color else (0, 0, 0, 0)
    if to:
        return crop.pad_to(im, to, anchor, col)
    every = m["all"] or 0
    pick = lambda k: m[k] if m[k] is not None else every  # noqa: E731
    return crop.pad(im, pick("left"), pick("top"), pick("right"), pick("bottom"), col)


@op("fit", "Fit to a canvas", "Scale the subject to fit a canvas, centred or standing on the bottom edge.", G, [
    P("size", "size", required=True, help="canvas size: WxH, a number, or canvas / source from the game's [export]"),
    P("margin", "int", 0, "px of space around the subject"), P("anchor", "choice", "center", "vertical placement", EDGE_SIDES),
    P("alpha_min", "int", 24, "alpha that counts as the subject")])
def _fit(ctx, im, size, margin, anchor, alpha_min):
    from depthdriver.imaging import crop
    return crop.fit(im, size, margin, anchor, alpha_min)


@op("fit-like", "Fit like a reference", "Place a cut-out on a canvas exactly like a reference picture: its size, body size and position.", G, [
    P("like", "path", required=True, help="the reference picture"),
    P("method", "choice", "area", "how to scale", ("area", "nearest", "detail", "keep-interior")),
    P("v_align", "choice", "bottom", "line the bodies up by this edge", EDGE_SIDES),
    P("h_align", "choice", "center", "line the bodies up by this edge", ("left", "center", "right")),
    P("alpha_min", "int", 128, "alpha that counts as the body")], cli="dd img fit-like")
def _fit_like(ctx, im, like, method, v_align, h_align, alpha_min):
    from depthdriver.imaging import crop
    return crop.fit_like(im, _load(like), alpha_min, method, None, v_align, h_align)


@op("despeckle", "Despeckle", "Keep the main mass of a cut-out, or clear masses smaller than min_area.", G, [
    P("min_area", "int", 0, "clear every separate mass under this many px (0 = keep only the largest mass)"), P("alpha_min", "int", 128, "alpha that counts as solid")])
def _despeckle(ctx, im, min_area, alpha_min):
    from depthdriver.imaging import clean
    if min_area:
        out, n = clean.drop_specks(im, min_area, alpha_min)
        return out, {"specks_removed": n}
    return clean.keep_largest(im, alpha_min)


@op("flip", "Flip", "Mirror a picture.", G, [P("horizontal", "bool", True, "left-right (false: top-bottom)")])
def _flip(ctx, im, horizontal):
    from depthdriver.imaging import crop
    return crop.flip(im, horizontal)


@op("scale", "Scale", "Resize with a named method (smooth, exact pixels, thin-line safe).", G, [
    P("size", "size", None, "the new size: WxH, a number, canvas or source"), P("factor", "float", None, "or a multiplier"),
    P("method", "choice", "area", "how to resample", ("area", "nearest", "detail", "keep-interior")),
    P("alpha", "choice", None, "an edge rule for transparency afterwards", ("soft", "crisp", "hard"))])
def _scale(ctx, im, size, factor, method, alpha):
    from depthdriver.imaging import resize
    if size is None and not factor:
        raise OpError("scale: give size or factor")
    if size is None:
        size = (max(1, round(im.width * factor)), max(1, round(im.height * factor)))
    return resize.scale_to(im, size, method, alpha)


@op("alpha", "Alpha edge rule", "Make transparency soft, crisp (no half-clear fringe) or hard (fully on or off).", G, [
    P("policy", "choice", "crisp", "the rule", ("soft", "crisp", "hard"))])
def _alpha(ctx, im, policy):
    from depthdriver.imaging import resize
    return resize.alpha_policy(im, policy)


# ---------------------------------------------------------------- colour
G = "Colour"


@op("snap", "Snap to a palette", "Repaint to a palette (default: the game's [style] palette), or reduce to N colours.", G, [
    P("palette", "palette", None, "'#rrggbb,...', a palette file, or a list; default: the game's [style] palette"),
    P("colors", "int", 0, "instead: reduce to this many colours"), P("space", "choice", "lab", "how colours are compared", ("lab", "rgb"))])
def _snap(ctx, im, palette, colors, space):
    from depthdriver.imaging import palette as pal
    if colors:
        return pal.quantize(im, colors)
    spec = palette or ctx.palette
    if not spec:
        raise OpError("snap: give palette or colors (or set [style] palette in the game)")
    return pal.snap(im, pal.load_palette(spec if not isinstance(spec, str) or "," in spec or "#" in spec else ctx.path(spec)), space)


@op("normal-map", "Make a normal map", "Make a normal map from the picture itself: a rounded pillow from its silhouette plus relief from its shading, so 2D lights can shade it. No model is used.", G, [
    P("strength", "float", 2.0, "how steep the slopes read (0 makes a flat map)"),
    P("pillow", "float", 1.0, "how much the silhouette's rounded pillow counts (0 = none)"),
    P("relief", "float", 1.0, "how much the picture's own shading counts (0 = none)")])
def _normal_map(ctx, im, strength, pillow, relief):
    from depthdriver.imaging import normal
    return normal.normal_map(im, strength, pillow, relief)


@op("height-map", "Make a height map", "Make a height map from the picture itself: the same silhouette pillow plus shading relief the normal map is built from, as a grey picture. No model is used.", G, [
    P("pillow", "float", 1.0, "how much the silhouette's rounded pillow counts (0 = none)"),
    P("relief", "float", 1.0, "how much the picture's own shading counts (0 = none)")], cli="dd img material-maps")
def _height_map(ctx, im, pillow, relief):
    from depthdriver.imaging import material
    return material.height_map(im, pillow, relief)


@op("roughness-map", "Make a roughness map", "Make a roughness map from the picture itself: matte at the base roughness, polished where the art shows bright washed-out highlights. White in the map is rough, black is polished. No model is used.", G, [
    P("base", "float", 0.85, "the matte roughness most of the picture keeps (0 to 1)"),
    P("gloss", "float", 1.0, "how far a highlight's roughness falls (0 = everything stays at base)")], cli="dd img material-maps")
def _roughness_map(ctx, im, base, gloss):
    from depthdriver.imaging import material
    return material.roughness_map(im, base, gloss)


@op("emissive-map", "Make an emissive map", "Make an emissive map from the picture itself: pixels near the chosen colour glow with it, or with no colour chosen the picture's own brightest pixels glow with their own colour. Black where nothing glows. No model is used.", G, [
    P("color", "color", None, "the colour that glows (default: the picture's own brightest pixels)"),
    P("strength", "float", 1.0, "how strong the glow is"),
    P("threshold", "float", 0.75, "with no colour chosen: how bright a pixel must be to glow (0 to 1)")], cli="dd img material-maps")
def _emissive_map(ctx, im, color, strength, threshold):
    from depthdriver.imaging import material
    return material.emissive_map(im, color, strength, threshold)


@op("unfake", "Recover the real pixel grid", "Rebuild fake pixel art (off-grid, drifting, anti-aliased or JPEG-damaged) at its true native size: the real cell grid is detected, then each cell is rebuilt from the original pixels. No model is used.", G, [
    P("colors", "int", 0, "structure colours for the rebuild (0 = pick from the picture; clamped to 16-48)")])
def _unfake(ctx, im, colors):
    from depthdriver.imaging import gridfix
    out, info = gridfix.recover(im, colors)
    return out, {k: info[k] for k in ("cols", "rows", "step_x", "step_y", "decided", "confidence")}


@op("guide-check", "Check a drawing against its guide", "Fit a generated frame back onto its guide render and score the agreement (silhouette overlap, box and centre agreement, where the disagreement is). A failure asks for a redraw — the drawing is never warped to fit. No model is used.", G, [
    P("guide", "path", None, "the guide render the picture was drawn over")], makes="data", cli="dd img guide-check")
def _guide_check(ctx, im, guide):
    from depthdriver.imaging import guidecheck
    if not guide:
        raise OpError("guide-check: give guide (the guide render picture)")
    return guidecheck.check_guide(_load(guide), im)


@op("majority-vote", "Downscale by majority vote", "Shrink flat art by majority vote: each output cell takes the majority colour of its supersampled source block, never a blend or an average, so every output colour is a colour the source already used. No model is used.", G, [
    P("to", "int", None, "output width in cells (the height follows the picture's shape)"),
    P("block", "int", 8, "or: source pixels per cell (the flat finish supersamples 8 by 8)")], cli="dd img majority-vote")
def _majority_vote(ctx, im, to, block):
    from depthdriver.imaging import flatfinish
    return flatfinish.majority_downscale(im, to=to, block=block)


@op("clean-lone", "Clean lone pixels", "Repaint lone pixels (surrounded by one other colour) with that colour, sparing high-contrast pixels in worked spots, which are detail; a lone pixel interrupting a flat field is repainted whatever its contrast. No model is used.", G, [
    P("spare_contrast", "float", 90.0, "weighted-RGB distance at or over which a lone pixel in a worked spot is spared as detail")], cli="dd img clean-lone")
def _clean_lone(ctx, im, spare_contrast):
    from depthdriver.imaging import flatfinish
    out, n = flatfinish.clean_lone_pixels(im, spare_contrast=spare_contrast)
    return out, {"cleaned": n}


@op("derived-outline", "Add a derived outline", "Draw the outline ring in a colour derived from the picture itself (its dominant saturated hue, made very dark), never a fixed black. No model is used.", G, [], cli="dd img outline")
def _outline(ctx, im):
    from depthdriver.imaging import flatfinish
    return flatfinish.apply_outline(im)


@op("shade-steps", "Shade steps", "Emit one darker and one lighter step per colour the picture uses (for lighting and hit-flash versions of map art), and pass on the lighter-step picture. No model is used.", G, [
    P("amount", "float", 0.25, "how far each step moves toward black or white (0 to 1)")], cli="dd img shade-steps")
def _shade_steps(ctx, im, amount):
    from depthdriver.imaging import flatfinish
    steps = flatfinish.shade_steps(im, amount=amount)
    return flatfinish.shade_picture(im, amount=amount, which="lighter"), {"shades": steps, "colors": len(steps)}


@op("palette", "Palette facts", "Dominant colours and how many colours are used.", G, [P("colors", "int", 6, "how many dominant colours to list")], makes="data")
def _palette(ctx, im, colors):
    from depthdriver.imaging import palette as pal
    return {"colors_used": pal.count_colors(im), "dominant": [{"color": imgio.hex_of(c), "percent": p} for c, p in pal.dominant(im, colors)]}


@op("colour-fix", "Correct a sprite's locked colours", "Move a generated sprite's locked colours onto their canon: each failing colour assignment's selected pixels are rotated by their measured hue delta, shifted by their saturation delta and scaled by their value ratio — scoped to the assignment's own colour window, the production hand-remap as an operation — and the corrected picture is re-gated, so it carries its post-correction verdicts as facts. An assignment whose colour is absent is reported uncorrected, never invented. The assignment list is data: the colours setting is the list as JSON (the same shape a subject record carries). No model is used.", G, [
    P("colours", "text", required=True, help="the locked colour assignments as JSON: [{name, select, canon, band?}, ...]")], takes="pictures", cli="dd img colour-fix")
def _colour_fix(ctx, ims, colours):
    import json as _json
    from depthdriver.imaging import colourgate
    try:
        cols = colourgate.load_spec(_json.loads(colours))
        fixed = [colourgate.correct_colours(im, cols) for im in ims]
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    out = [im for im, _report in fixed]
    reports = [report for _im, report in fixed]
    if len(reports) == 1:
        return OpResult(out, reports[0], reports[0]["ok"])
    ok = all(r["ok"] for r in reports)
    return OpResult(out, {"ok": ok, "fail": not ok,
                          "message": (f"{sum(r['ok'] for r in reports)} of "
                                      f"{len(reports)} sprite(s) land every "
                                      "locked colour after correction."),
                          "sprites": reports,
                          "notProven": reports[0]["notProven"]}, ok)


# ---------------------------------------------------------------- key and tiles
G = "Key and tiles"


@op("key", "Chroma key", "Remove a flat coloured background (any colour; found on the border when not given).", G, [
    P("colour", "color", None, "the background colour (default: detected)"), P("method", "choice", "auto", "keyer", ("auto", "simple", "staged")),
    P("tol", "float", None, "how far from the colour counts as background"), P("soft", "float", None, "edge softness")])
def _key(ctx, im, colour, method, tol, soft):
    from depthdriver.imaging import key
    kw = {k: v for k, v in (("tol", tol), ("soft", soft)) if v is not None}
    out, stats = key.key(im, colour, method, **kw)
    return out, {k: v for k, v in stats.items() if isinstance(v, (int, float, str, bool, type(None), list, tuple))}


@op("plate", "Repaint the background", "Repaint a flat background as one exact colour.", G, [
    P("colour", "color", None, "the current background (default: detected)"), P("to", "color", "#ff00ff", "the colour to repaint it as"), P("tol", "float", 24.0, "tolerance")])
def _plate(ctx, im, colour, to, tol):
    from depthdriver.imaging import key
    return key.remap_plate(im, colour, to, tol)


@op("key-figure", "Key a figure by its palette", "Key a figure off a ground by the figure's own protected colours: colours the caller declares (the protect setting, as JSON — a class name, a list of names, an HSV window, or an exact RGB colour with a tolerance) are figure even where they match the ground exactly, the silhouette is closed and the exterior flooded from the border, and every extraction carries a completeness read — protected coverage, the kept mass's protected-colour composition, crown/sole extent against the protected colours, landmark plausibility — whose verdict rides in the facts: a fragment extraction fails in plain words with the numbers. With the enclose setting, the enclosure route runs instead: the declared colours are locators for a figure standing in scenery that wears its own colours — dark pixels enclosed in the region the locators trace are figure, the same colours outside stay ground, and where no enclosure can be established the route refuses by name rather than keying the scenery. For a flat saturated plate the figure shares no colour with, the chroma key is the simpler tool.", G, [
    P("ground", "color", None, "the ground colour (default: the corners' median)"),
    P("protect", "text", None, "the figure's colours as JSON (default: none declared)"),
    P("tol", "float", 55.0, "Manhattan distance from the ground above which a pixel seeds as not-ground"),
    P("enclose", "bool", False, "the enclosure route: the protect colours locate the figure instead of discriminating it from the ground"),
    P("dark_ceiling", "int", 46, "enclosure route: a pixel is dark when its brightest channel is at most this (0-255)")], cli="dd img key-figure")
def _key_figure(ctx, im, ground, protect, tol, enclose, dark_ceiling):
    import json as _json
    from depthdriver.imaging import figurekey
    try:
        spec = _json.loads(protect) if protect else ()
        out, stats = figurekey.key_figure(im, ground, spec, tol=float(tol),
                                          enclose=bool(enclose),
                                          dark_ceiling=int(dark_ceiling))
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    return out, stats


@op("paint-out", "Paint set dressing out", "Paint set dressing out of a raw generated frame: masses of the remove colours (JSON, the key-figure colour idiom) that pass the size gates and sit on the ground are repainted with the ground colour, under a keep list — a mass the keep colours cover is never painted (a held prop, not dressing), and with keep_above_surface a prop resting on a removed mass (one component, the same colour touching itself) is restored above the mass's widest (tabletop) row instead of being swallowed with it. The facts report every mass found, with what was done and why.", G, [
    P("remove", "text", required=True, help="the dressing's colours as JSON"),
    P("keep", "text", None, "the held prop's colours as JSON (default: none declared)"),
    P("ground", "color", None, "the colour to paint with (default: the corners' median)"),
    P("min_w", "int", 0, "only paint masses at least this wide, px"),
    P("min_h", "int", 0, "only paint masses at least this tall, px"),
    P("grounded", "float", 0.0, "only paint masses whose bottom sits at or below this share of the frame height"),
    P("keep_above_surface", "bool", False, "restore a resting prop above the painted mass's tabletop row")], cli="dd img paint-out")
def _paint_out(ctx, im, remove, keep, ground, min_w, min_h, grounded, keep_above_surface):
    import json as _json
    from depthdriver.imaging import figurekey
    try:
        out, stats = figurekey.paint_out(im, _json.loads(remove),
                                         _json.loads(keep) if keep else (),
                                         ground, min_w=int(min_w), min_h=int(min_h),
                                         grounded=float(grounded),
                                         keep_above_surface=bool(keep_above_surface))
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    return out, stats


@op("composite-back", "Composite an edit back", "The inpaint seam remedy: inside the box, keep only the intended silhouette from the second picture (the keep colours' masses touching the box's bottom edge) and restore every other pixel from the first — a repainted background inside the box is never quite the source's colour, and this keeps the edit's subject with the source's everything else, byte-exact outside the silhouette. Takes two pictures: the source, then the edit.", G, [
    P("box", "text", required=True, help="the repainted box as JSON [l, t, r, b] in px"),
    P("keep", "text", required=True, help="the intended silhouette's colours as JSON")], takes="pictures", cli="dd img composite-back")
def _composite_back(ctx, ims, box, keep):
    import json as _json
    from depthdriver.imaging import figurekey
    if len(ims) != 2:
        raise OpError("composite-back takes two pictures: the source, then the edit")
    try:
        out, stats = figurekey.composite_back(ims[0], ims[1], _json.loads(box), _json.loads(keep))
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    return out, stats


@op("seamless", "Make seamless", "Make a picture tile without a visible seam.", G, [P("blend", "int", 10, "width of the cross-faded band, px")])
def _seamless(ctx, im, blend):
    from depthdriver.imaging import tile
    out = tile.make_seamless(im, blend)
    return out, {"before": tile.seam_score(im), "after": tile.seam_score(out)}


@op("seams", "Check the seam", "Check how visible the seam is when a picture repeats.", G, makes="data")
def _seams(ctx, im):
    from depthdriver.imaging import tile
    res = tile.seam_score(im)
    res["fail"] = res["verdict"] == "seam"
    return res


@op("wang-masks", "Tile set masks", "The mask pictures of a Wang or blob tile set (white = second material), packed in one sheet.", G, [
    P("kind", "choice", "wang-corner-16", "the set", ("seamless", "wang-corner-16", "wang-edge-16", "blob-47")),
    P("size", "int", 64, "tile size, px"), P("feather", "float", 0.0, "blur the border between materials by this many px")],
    takes="none", cli="dd img wang --masks-only")
def _wang_masks(ctx, _none, kind, size, feather):
    from depthdriver.imaging import wang
    return wang.mask_sheet(size, kind, feather), {"kind": kind, "tiles": len(wang.masks(kind)), "masks": wang.masks(kind)}


@op("wang-sheet", "Tile set sheet", "Compose a Wang or blob tile set from two materials (the picture is the first material).", G, [
    P("kind", "choice", "wang-corner-16", "the set", ("seamless", "wang-corner-16", "wang-edge-16", "blob-47")),
    P("second", "path", None, "the second material: a picture file (or give second_color)"), P("second_color", "color", None, "the second material as a flat colour"),
    P("size", "int", 64, "tile size, px"), P("feather", "float", 0.0, "blur the border between materials by this many px")], cli="dd img wang")
def _wang_sheet(ctx, im, kind, second, second_color, size, feather):
    from depthdriver.imaging import wang
    if not second and not second_color:
        raise OpError("wang-sheet: give second (a picture) or second_color")
    atlas, rows = wang.sheet(size, kind, im, _load(second) if second else second_color, feather)
    return atlas, {"kind": kind, "tiles": len(rows)}


@op("wfc-layout", "Tile layout from a seed", "Collapse a grid of Wang or blob tiles that all fit: adjacency comes from the tiles' peering bits, the layout is reproducible from its recorded seed, and a set with no completion is refused in plain words. The picture is the first material.", G, [
    P("kind", "choice", "wang-corner-16", "the set", ("seamless", "wang-corner-16", "wang-edge-16", "blob-47")),
    P("second", "path", None, "the second material: a picture file (or give second_color)"), P("second_color", "color", None, "the second material as a flat colour"),
    P("width", "int", 12, "layout width, tiles"), P("height", "int", 9, "layout height, tiles"),
    P("seed", "int", 1, "the recorded seed the layout is collapsed from"),
    P("size", "int", 32, "tile size, px"), P("feather", "float", 0.0, "blur the border between materials by this many px")], cli="dd img wfc")
def _wfc_layout(ctx, im, kind, second, second_color, width, height, seed, size, feather):
    from depthdriver.imaging import wfc
    if not second and not second_color:
        raise OpError("wfc-layout: give second (a picture) or second_color")
    try:
        layout = wfc.layout_wang(kind, width, height, seed=seed)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    out = wfc.render_layout(kind, layout["grid"], size, im, _load(second) if second else second_color, feather)
    return out, {"kind": kind, "seed": layout["seed"], "attempts": layout["attempts"], "grid": layout["grid"]}


@op("layout-rules", "Clean up a layout with rewrite rules", "Run one of the layout cleanup bricks (grow, retract, connect, smooth, sprinkle, or the whole cleanup recipe) over this painted region map: white cells are filled, everything else is empty, one pixel is one cell. The rules are the brick's authored data, expanded under their declared symmetry, and the result is reproducible from its recorded seed.", G, [
    P("brick", "choice", "layout-cleanup", "the cleanup brick to run", ("layout-grow", "layout-retract", "layout-connect", "layout-smooth", "layout-sprinkle", "layout-cleanup")),
    P("seed", "int", 1, "the recorded seed the pass is run from"),
    P("cell", "int", 16, "cell size, px, for the cleaned map picture")], cli="dd img rewrite")
def _layout_rules(ctx, im, brick, seed, cell):
    from depthdriver.imaging import rewrite
    try:
        grid, report = rewrite.apply_brick(rewrite.grid_from_picture(im), brick, seed=seed)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return rewrite.grid_to_picture(grid, cell=cell), {**report, "grid": grid}


@op("marching-squares", "Dress a region map into tiles", "Dress this painted region map (white = second material, one pixel per tile corner) into wang-corner tiles by the marching-squares table: each 2x2 neighbourhood of corners becomes the tile of exactly those corners, and the dressed layout feeds the wang TileSet export. The picture is the first material.", G, [
    P("second", "path", None, "the second material: a picture file (or give second_color)"), P("second_color", "color", None, "the second material as a flat colour"),
    P("size", "int", 32, "tile size, px"), P("feather", "float", 0.0, "blur the border between materials by this many px")], cli="dd img marching")
def _marching_squares(ctx, im, second, second_color, size, feather):
    from depthdriver.imaging import marching, rewrite, wfc
    if not second and not second_color:
        raise OpError("marching-squares: give second (a picture) or second_color")
    points = rewrite.grid_from_picture(im)
    try:
        grid = marching.dress(points)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    out = wfc.render_layout("wang-corner-16", grid, size, im, _load(second) if second else second_color, feather)
    return out, {"kind": "wang-corner-16", "grid": grid}


@op("wfc-sample", "Grow a field from a sample", "Grow a larger field from this sample picture: every pattern-sized neighbourhood of the result occurs in the sample, and periodic output tiles by construction. Reproducible from its recorded seed; a sample with no completion is refused in plain words.", G, [
    P("width", "int", 24, "output width, cells"), P("height", "int", 24, "output height, cells"),
    P("pattern", "int", 3, "pattern size"), P("seed", "int", 1, "the recorded seed the field is collapsed from"),
    P("periodic", "bool", True, "wrap the output's edges so it tiles")], cli="dd img wfc-sample")
def _wfc_sample(ctx, im, width, height, pattern, seed, periodic):
    from depthdriver.imaging import wfc
    try:
        out, info = wfc.synthesize(im, width, height, n=pattern, seed=seed, periodic=periodic)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return out, info


# ---------------------------------------------------------------- checks (facts about a picture; the picture passes on)
G = "Checks"


@op("info", "Describe", "Size, content box, margins and dominant colours.", G, [P("colors", "int", 6, "dominant colours to list")], makes="data")
def _info(ctx, im, colors):
    from depthdriver.imaging import look
    return look.describe(im, colors)


@op("text-contrast", "Text contrast", "WCAG contrast of text against its background in a box.", G, [
    P("box", "box", required=True, help="X,Y,W,H of the text"), P("large", "bool", False, "large text needs 3:1 instead of 4.5:1")],
    makes="data", cli="dd img contrast")
def _contrast(ctx, im, box, large):
    from depthdriver.imaging import look
    res = look.contrast(im, _box(box, im), large)
    res["fail"] = not res["pass"]
    return res


@op("overlap", "Silhouette overlap", "Compare the shape of the picture with a target: overlap score and a red/green/yellow picture.", G, [
    P("target", "path", required=True, help="the picture to compare with"), P("min_iou", "float", None, "fail below this overlap (0 to 1)"),
    P("height", "int", 200, "scale both subjects to this height first"), P("alpha_min", "int", 128, "alpha that counts as solid"),
    P("align", "choice", "bbox", "line up the subject boxes, or keep positions", ("bbox", "none")), P("as_picture", "bool", False, "pass on the overlap picture instead of the original")],
    makes="data")
def _overlap(ctx, im, target, min_iou, height, alpha_min, align, as_picture):
    from depthdriver.imaging import compare
    res = compare.overlap(im, _load(target), height, alpha_min, align)
    pic = res.pop("image")
    failed = min_iou is not None and res["iou"] < min_iou
    if as_picture:
        return OpResult([pic], res, not failed)
    res["fail"] = failed
    return res


@op("diff", "Diff against a picture", "Count and locate changed pixels against another picture (or a folder's file of the same name).", G, [
    P("against", "path", required=True, help="the picture to compare with"), P("tol", "int", 0, "difference that still counts as the same"),
    P("max_ratio", "float", None, "fail when more than this share of pixels changed"), P("ignore", "box", None, "a box that never counts")], makes="data")
def _diff(ctx, im, against, tol, max_ratio, ignore):
    from depthdriver.imaging import compare
    other = _load(against)
    res = compare.diff(im, other, tol, [_box(ignore, im)] if ignore else None)
    res["fail"] = res["status"] == "size" or (max_ratio is not None and res["ratio"] > max_ratio)
    return res


@op("ocr", "Read text", "Read the text in a picture (Tesseract) and rate how readable it is.", G, [
    P("box", "box", None, "read only this region"), P("expect", "text", None, "text known to be drawn; adds a match score"),
    P("min_conf", "float", 70.0, "fail under this mean confidence"), P("psm", "int", 6, "Tesseract page mode (6 block, 7 one line)"), P("lang", "text", "eng", "Tesseract language")],
    makes="data", needs=("tesseract",))
def _ocr(ctx, im, box, expect, min_conf, psm, lang):
    from depthdriver.imaging import ocr
    r = ocr.analyse(im, tuple(int(v) for v in _box(box, im)) if box else None, expect or "", psm, lang)
    r["fail"] = r["read"] == "fail" or r["conf"] < min_conf
    return r


@op("rim", "Check for a colour fringe", "Check a cut-out for a leftover fringe of a hue (OpenCV).", G, [
    P("hue", "float", required=True, help="hue in degrees (0-360) of the old background"), P("hue_tol", "float", 40.0, "how far from that hue still counts")],
    makes="data", needs=("opencv",))
def _rim(ctx, im, hue, hue_tol):
    from depthdriver.imaging import cv
    res = cv.rim_tint(im, hue, hue_tol)
    res.pop("mask", None)
    res["fail"] = res["verdict"] == "check"
    return res


@op("edge-density", "Edge density", "How much of the picture is edges (OpenCV).", G, [], makes="data", needs=("opencv",), cli="dd img edges")
def _edge_density(ctx, im):
    from depthdriver.imaging import cv
    return cv.edges(im)


@op("sharpness", "Sharpness", "How sharp the picture is (OpenCV).", G, [], makes="data", needs=("opencv",))
def _sharpness(ctx, im):
    from depthdriver.imaging import cv
    return cv.sharpness(im)


@op("glb-check", "Check a 3D model", "Decide whether a .glb mesh is one body: no gaps, big enough, not fragmented.", G, [
    P("up", "choice", "y", "the height axis", ("x", "y", "z")), P("bands", "int", 10, "height bands; an empty one is a gap"),
    P("min_span", "float", 0.0, "least height in model units"), P("min_verts", "int", 1, "fewest vertices"), P("min_share", "float", 0.6, "share the biggest piece must hold")],
    takes="file", makes="data", cli="dd mesh check")
def _glb(ctx, path, up, bands, min_span, min_verts, min_share):
    from depthdriver.mesh import glb
    rep = glb.check(path, up=up, bands=bands, min_span=min_span, min_verts=min_verts, min_share=min_share)
    rep["fail"] = not rep["ok"]
    return rep


def _colour_spec_param(text):
    """A colour spec from an op parameter, in the shapes dd img's
    colour-spec flags take: JSON (a class name, a list of names, an
    HSV window, an exact colour) or a bare comma-separated list of
    class names. Empty means no spec was given."""
    import json as _json
    text = (text or "").strip()
    if not text:
        return None
    if text.startswith(("{", "[")):
        return _json.loads(text)
    names = [n.strip() for n in text.split(",") if n.strip()]
    return names[0] if len(names) == 1 else names


@op("anim-qa", "Check animation frames", "Deterministic QA over a strip of animation frames: foot-slide (ground-contact jumps), loop seam, palette and accent drift against the first frame, neighbour agreement, stray islands, collage grids, and gameplay-scale readability at 64 and 128 px. The picture is one horizontal strip; frames says how many frames it slices into. No model is used.", G, [
    P("frames", "int", 4, "how many frames the strip holds"),
    P("loop", "bool", False, "the clip loops — gate the last-frame-to-first wrap as well"),
    P("scene", "bool", False, "the frames are composited scenes, not a lone figure — island and drift measurements are reported, not gated"),
    P("figure", "text", "", "the figure's protected colours (class names or a JSON spec, as key-figure's --protect): each frame's figure mask is derived from them and the checks read the figure only")], makes="data", cli="dd img anim-qa")
def _anim_qa(ctx, im, frames, loop, scene, figure):
    from depthdriver.imaging import animqa
    try:
        sliced = animqa.split_strip(im, int(frames))
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return animqa.check_animation(sliced, loop=bool(loop), scene=bool(scene),
                                  figure_protect=_colour_spec_param(figure))


def _keyreg_features(feature_colors, feature_name, feature_landmark, feature_tolerance):
    """The feature params as a keyreg feature list, or None when no
    feature colour was named (the silhouette alone is read)."""
    from depthdriver.imaging import keyreg
    if not feature_colors:
        return None
    return [keyreg.feature(feature_name or "feature",
                           [c for c in str(feature_colors).split(";") if c.strip()],
                           landmark=feature_landmark or "shoulder",
                           tolerance=int(feature_tolerance or 0))]


_FEATURE_PARAMS = [
    P("feature_colors", "text", "", "colours marking a landmark feature, joined by ';' — R,G,B triples (a subject's skin tones, say) or colour class names (bone, grey, magenta, ...) for drawings whose tones drift from the measured ones (empty = read the silhouette only)"),
    P("feature_name", "text", "feature", "the feature's name, carried in the landmark table's provenance"),
    P("feature_landmark", "text", "shoulder", "which line the feature's band edge reads: shoulder or hip"),
    P("feature_tolerance", "int", 0, "how far a pixel's colour may sit from a named colour, per channel (0 = exact)")]


@op("proportions", "Check proportion stability", "Measure a character's pose keys against one skeleton: per-key landmarks (crown, shoulder, hip, sole) read from each key's silhouette — or from caller-named feature colours (a subject's skin tones) whose band edge is the line — the spread of the figure's frame share and segment shares across the set as generated, and — the decisive gate — the post-registration residuals: every key re-measured after warping onto the master and compared with it, so a set whose shapes still wander after registration fails in plain words with the residual numbers. Every shoulder and hip line carries its provenance, and a line that is only a fallback estimate is named as one. No model is used.", G, [
    P("master", "int", 0, "which key is the master skeleton (0 = the first)"),
    P("band", "float", 0.0, "the proportion band as a share (0 = the default, 0.03)")] + _FEATURE_PARAMS, takes="pictures", makes="data", cli="dd img proportions")
def _proportions(ctx, ims, master, band, feature_colors, feature_name,
                 feature_landmark, feature_tolerance):
    from depthdriver.imaging import keyreg
    try:
        return keyreg.proportions_report(
            ims, master=int(master), max_spread=float(band) or None,
            features=_keyreg_features(feature_colors, feature_name,
                                      feature_landmark, feature_tolerance))
    except ValueError as exc:
        raise OpError(str(exc)) from None


@op("key-reg", "Register keys to one skeleton", "Warp a character's pose keys onto the master key's skeleton: landmarks (crown, shoulder, hip, sole) are read from each key's silhouette — or from caller-named feature colours (a subject's skin tones) whose band edge is the line — each key is scaled to the master's height and warped segment by segment onto the master's landmark rows. The facts carry the per-key landmark table before and after and the proportion check's verdicts on both sets — registration aligns proportions; a key whose shapes still wander after it is named by the check, not certified by the warp. No model is used.", G, [
    P("master", "int", 0, "which key is the master skeleton (0 = the first)")] + _FEATURE_PARAMS, takes="pictures", cli="dd img key-reg")
def _key_reg(ctx, ims, master, feature_colors, feature_name,
             feature_landmark, feature_tolerance):
    from depthdriver.imaging import keyreg
    try:
        out, report = keyreg.register_keys(
            ims, master=int(master),
            features=_keyreg_features(feature_colors, feature_name,
                                      feature_landmark, feature_tolerance))
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return OpResult(list(out), report)


@op("faces", "Check face hold", "Measure whether a character's pose keys hold the master key's face: per key, the face zone's feature layout (features that stand off the face's ground colour, matched by position), its palette distance and its thumbnail distance from the master's face — and a copy gate that fails a key whose face is the master's pixels pasted at the same place, because a pasted face is not a drawn one. A set whose faces drift fails in plain words with the numbers. No model is used.", G, [
    P("master", "int", 0, "which key carries the face to hold (0 = the first)")], takes="pictures", makes="data", cli="dd img faces")
def _faces(ctx, ims, master):
    from depthdriver.imaging import facereg
    try:
        return facereg.faces_report(ims, master=int(master))
    except ValueError as exc:
        raise OpError(str(exc)) from None


@op("prop-set", "Gate a prop set", "Measure the separate sprites of one tracked object (a weapon's pieces) against the set's declared spec, given as JSON in the spec setting: one entry per piece in the pictures' order — name, colour anchor, optional accent colour with its minimum share, expected share of the set's total area, station along the assembled object. Each piece's silhouette and colour are measured (against its own anchor and every other piece's, so swapped colours fail), every pair of silhouettes must clear a shape-distance floor, and each piece's area share must land inside its band. The gate a generated prop set answers to after generate + snap, in a recipe chain or under tune. No model is used.", G, [
    P("spec", "text", "", "the set's declaration as JSON: {\"pieces\": [{name, colour, accent?, accent_min?, area_share, station}, ...]}"),
    P("anchor_min", "float", 0.0, "floor for a piece's share of pixels near its declared colour (0 = the default, 0.50)"),
    P("shape_min", "float", 0.0, "floor for pairwise silhouette distance (0 = the default, 0.25)"),
    P("area_band", "float", 0.0, "band for a piece's share of the set's area (0 = the default, 0.10)")], takes="pictures", makes="data", cli="dd img prop-set")
def _prop_set(ctx, ims, spec, anchor_min, shape_min, area_band):
    import json
    from depthdriver.imaging import propset
    try:
        declared = json.loads(spec) if spec else {}
    except ValueError as exc:
        raise OpError(f"the prop-set spec is not JSON: {exc}") from None
    try:
        return propset.prop_set_report(ims, declared,
                                       anchor_min=float(anchor_min) or None,
                                       shape_min=float(shape_min) or None,
                                       area_band=float(area_band) or None)
    except ValueError as exc:
        raise OpError(str(exc)) from None
@op("pose-variant", "Check a pose variant", "Gate the second picture against the first (its master key) as a pose variant of the same character: the figure's proportions through the key registration gate, and — when the prop's colours are named — the held prop's scale: its head width, head height and length as ratios of the figure's height on both pictures, each deviation from the master's gated. The edit route's redraws lose prop scale silently (a head drawn at 1.76x the master's ratio passed as a pose); this check names it with both numbers. Generation itself is the dd img pose-variant loop's, not a chain step's. No model is used.", G, [
    P("prop_name", "text", "", "the held prop's name, for the report's words"),
    P("prop_head", "text", "", "the prop head's colours, comma-joined #rrggbb (several shades ;-joined)"),
    P("prop_handle", "text", "", "the prop handle's colours, comma-joined #rrggbb (several shades ;-joined)"),
    P("prop_tol", "int", 0, "colour tolerance for the prop's classes (0 = the default, 48)"),
    P("band", "float", 0.0, "the proportion band as a share (0 = the default, 0.03)"),
    P("prop_band", "float", 0.0, "the prop band as a share of the master's ratio (0 = the default, 0.20)")], takes="pictures", makes="data", cli="dd img pose-variant")
def _pose_variant(ctx, ims, prop_name, prop_head, prop_handle, prop_tol, band, prop_band):
    from depthdriver.imaging import posevar
    from depthdriver.imaging.cli import _rgb_arg

    def colours(text):
        return [_rgb_arg(part) for part in str(text or "").split(";") if part.strip()]

    prop = None
    if str(prop_head or "").strip():
        prop = {"name": prop_name or "prop", "head": colours(prop_head),
                "handle": colours(prop_handle) or None, "tol": int(prop_tol) or 0}
    if len(ims) < 2:
        raise OpError("pose-variant takes the master key and the variant, in that order")
    try:
        return posevar.variant_report(ims[0], ims[1], prop=prop,
                                      band=float(band) or None,
                                      prop_band=float(prop_band) or None)
    except ValueError as exc:
        raise OpError(str(exc)) from None
@op("markers", "Gate a sprite against its locked markers", "Check a generated subject sprite against its subject's locked markers — the features that must read, in priority order — at the size it will be staged: the sprite is rendered at the staged size first (never measured at generation size), then each marker is measured in its region of the figure — colour shares, colour masses sized as shares of the figure, horizontal banding — and every verdict carries its measured basis, the first failing marker named in the declared order. The marker list is data: the markers setting is the list as JSON (the same shape a subject record carries). No model is used.", G, [
    P("markers", "text", required=True, help="the locked marker list as JSON: [{name, region, probes}, ...] in priority order"),
    P("staged", "size", None, "the size the sprite will be staged at (default: the picture's own size)")], takes="pictures", makes="data", cli="dd img markers")
def _markers(ctx, ims, markers, staged):
    import json as _json
    from depthdriver.imaging import markergate
    try:
        marks = markergate.load_spec(_json.loads(markers))
        reports = [markergate.markers_report(im, marks, staged=staged) for im in ims]
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    if len(reports) == 1:
        return reports[0]
    ok = all(r["ok"] for r in reports)
    return {"ok": ok, "fail": not ok,
            "message": (f"{sum(r['ok'] for r in reports)} of {len(reports)} sprite(s) "
                        "carry every declared marker at the staged size."),
            "sprites": reports,
            "notProven": reports[0]["notProven"]}


@op("style", "Gate a picture against its locked style profile", "Check a generated picture against a locked style profile — the grid the art must survive, the palette cap, the locked palette — on the picture as generated, before any finish touches it (never measured after the finish, which homogenises drifted and faithful art into one apparent style): effective colours against the cap, the share of the figure that does not survive the finish's own majority vote onto the locked grid, and the share off the locked palette, every verdict with its measured basis. The profile is data: the style setting is the profile as JSON (the same shape a subject record carries, or one derived by dd img style-profile). In a chain after a generate step — and under tune — this is the gate that makes drift a failed generation instead of a finished claim. No model is used.", G, [
    P("style", "text", required=True, help="the locked style profile as JSON: {grid: [w, h], palette_cap: n, palette: [...], ...}")], takes="pictures", makes="data", cli="dd img style")
def _style(ctx, ims, style):
    import json as _json
    from depthdriver.imaging import stylegate
    try:
        prof = stylegate.load_spec(_json.loads(style))
        reports = [stylegate.style_report(im, prof) for im in ims]
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    if len(reports) == 1:
        return reports[0]
    ok = all(r["ok"] for r in reports)
    return {"ok": ok, "fail": not ok,
            "message": (f"{sum(r['ok'] for r in reports)} of {len(reports)} picture(s) "
                        "hold the locked style as generated."),
            "sprites": reports,
            "notProven": reports[0]["notProven"]}


@op("colours", "Gate a sprite's locked colours", "Check a generated sprite against its subject's locked colour assignments — named features with the canon colour each must wear: the median hue (circular, around canon), saturation and value of each assignment's selected pixels are measured against canon, and a delta outside the assignment's stated band fails it in plain words with both numbers; a locked colour not present to measure fails as absent. The assignment list is data: the colours setting is the list as JSON (the same shape a subject record carries). The correction is the colour-fix op. No model is used.", G, [
    P("colours", "text", required=True, help="the locked colour assignments as JSON: [{name, select, canon, band?}, ...]")], takes="pictures", makes="data", cli="dd img colours")
def _colours(ctx, ims, colours):
    import json as _json
    from depthdriver.imaging import colourgate
    try:
        cols = colourgate.load_spec(_json.loads(colours))
        reports = [colourgate.colours_report(im, cols) for im in ims]
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    if len(reports) == 1:
        return reports[0]
    ok = all(r["ok"] for r in reports)
    return {"ok": ok, "fail": not ok,
            "message": (f"{sum(r['ok'] for r in reports)} of {len(reports)} sprite(s) "
                        "land every locked colour inside its band."),
            "sprites": reports,
            "notProven": reports[0]["notProven"]}


@op("anchors", "Read a sprite's staging anchors", "Read the named points staging needs from a generated sprite itself: the crown, shoulder, hip and sole lines from its key-registration landmarks (the same read the proportion check uses, never re-derived), and — where the caller names the colours — a grip point (the hand colour's largest mass outside the torso's span at the hip line) and a contact point (the held prop colour's largest mass outside that span, on the grip's side). An anchor the picture cannot support is reported absent with the reason in plain words, never invented. The colours are data: the skin and prop settings are colour specs as JSON (a class name, a list of names, or an HSV window), in the marker gate's colour idiom. The facts carry each sprite's anchors — the object a picture-registry entry carries beside its file. No model is used.", G, [
    P("skin", "text", None, "the figure's hand colour as JSON, for the grip point (default: unnamed — the grip reads absent)"),
    P("prop", "text", None, "the held prop's colour as JSON, for the contact point (default: unnamed — the contact reads absent)")], takes="pictures", makes="data", cli="dd img anchors")
def _anchors(ctx, ims, skin, prop):
    import json as _json
    from depthdriver.core.notproven import ANCHORS_NOT_PROVEN, not_proven
    from depthdriver.imaging import anchors
    try:
        skin_spec = _json.loads(skin) if skin else None
        prop_spec = _json.loads(prop) if prop else None
        reports = [anchors.sprite_anchors(im, skin=skin_spec, prop=prop_spec)
                   for im in ims]
    except (ValueError, TypeError) as exc:
        raise OpError(str(exc)) from None
    # A sprite's line anchors were read when its silhouette yielded landmarks.
    # Grip and contact stay data on the sprite (present or absent with a
    # reason); they are not the gate. A missing silhouette is.
    def _read(report: dict) -> bool:
        return report.get("landmarks") is not None

    if len(reports) == 1:
        ok = _read(reports[0])
        return {**reports[0], "ok": ok, "fail": not ok,
                "notProven": not_proven(ANCHORS_NOT_PROVEN)}
    ok = all(_read(r) for r in reports)
    return {"ok": ok, "fail": not ok,
            "message": (f"{sum(_read(r) for r in reports)} of {len(reports)} sprite(s) "
                        "had line anchors read from the silhouette."),
            "sprites": reports,
            "notProven": not_proven(ANCHORS_NOT_PROVEN)}


# ---------------------------------------------------------------- frames and sheets (many pictures)
G = "Stack and frames"


@op("stack", "Stack layers", "Stack layers, bottom to top, into one picture.", G, [
    P("size", "size", None, "canvas size (default: the biggest layer)")], takes="pictures")
def _stack(ctx, ims, size):
    from depthdriver.imaging import stack
    return stack.restack(ims, None, size)


@op("sheet", "Pack a sheet", "Pack frames into one sheet.", G, [
    P("cols", "int", None, "columns (default: one row)"), P("cell", "size", None, "cell size (default: the biggest frame)"), P("gap", "int", 0, "px between cells")],
    takes="pictures")
def _sheet(ctx, ims, cols, cell, gap):
    from depthdriver.imaging import stack
    sheet, meta = stack.pack_sheet(ims, cols, cell, gap)
    return sheet, {k: v for k, v in meta.items() if k != "outputs"}


@op("split", "Split a sheet", "Cut a sheet into frames.", G, [
    P("cols", "int", required=True, help="columns"), P("rows", "int", 1, "rows"), P("cell", "size", None, "cell size"), P("gap", "int", 0, "px between cells"),
    P("count", "int", None, "keep only this many frames")])
def _split(ctx, im, cols, rows, cell, gap, count):
    from depthdriver.imaging import stack
    return list(stack.unpack_sheet(im, cols, rows, cell, gap, count))


@op("align", "Align frames", "Line frames up on a baseline or centre so a loop does not wobble. The result carries the measurement's basis per frame; a frame that cannot be measured (opaque, or no silhouette) is named in the problems and left where it was, and when nothing can be measured the op fails instead of passing zeros on.", G, [
    P("mode", "choice", "baseline", "what to hold still", ("baseline", "top", "center-x", "mass-x")), P("alpha_min", "int", 8, "alpha that counts as content")],
    takes="pictures")
def _align(ctx, ims, mode, alpha_min):
    from depthdriver.imaging import stack
    out, report = stack.align(ims, mode, None, alpha_min)
    if not any(b["measured"] for b in report["frames"]):
        raise OpError(f"align: {report['message']} — " + "; ".join(report["problems"]))
    return OpResult(list(out), {"shifts": report["shifts"], "basis": report["frames"], "target": report["target"],
                                "problems": report["problems"], "message": report["message"]})


@op("snap-seq", "Snap frames to a palette, steady over time", "Quantize a whole frame sequence to one shared palette with temporal hysteresis: a pixel keeps the previous frame's palette colour while its colour stays within a small OKLab margin of the best match, so colours at a palette boundary stop flickering. Loop mode seeds the first frame from the last, so a looping clip does not pop where it wraps. No model is used.", G, [
    P("palette", "palette", None, "'#rrggbb,...', a palette file, or a list; default: the game's [style] palette"),
    P("colors", "int", 0, "instead: learn a shared palette of this many colours from the frames themselves"),
    P("margin", "float", 0.02, "OKLab margin: keep the previous colour while it is this close to the best match"),
    P("mode", "choice", "loop", "how the sequence runs", ("loop", "once", "pingpong")),
    P("alpha_min", "int", 128, "alpha that counts as opaque")], takes="pictures", cli="dd img snap-seq")
def _snap_seq(ctx, ims, palette, colors, margin, mode, alpha_min):
    from depthdriver.imaging import palette as pal
    from depthdriver.imaging import sequence as seq
    try:
        if colors:
            cols = seq.build_shared_palette(ims, colors)
        else:
            spec = palette or ctx.palette
            if not spec:
                raise OpError("snap-seq: give palette or colors (or set [style] palette in the game)")
            cols = pal.load_palette(spec if not isinstance(spec, str) or "," in spec or "#" in spec else ctx.path(spec))
        out, stats = seq.snap_sequence(ims, cols, margin=margin, mode=mode, alpha_min=alpha_min)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return OpResult(list(out), stats)


@op("colour-lock", "Lock the colours of frames", "Remove only the chroma drift between frames (video-model frames drift in hue and saturation): the reference colours are learned in height bands, each frame's local chroma offset from its band's colours is removed, and lightness is never changed. The reference is the first frame unless a master picture is given. No model is used.", G, [
    P("master", "path", None, "the reference picture (default: the first frame)"),
    P("strength", "float", 1.0, "how much of the drift to remove (0 to 1)"),
    P("colors", "int", 12, "reference colours learned per height band")], takes="pictures", cli="dd img colour-lock")
def _colour_lock(ctx, ims, master, strength, colors):
    from depthdriver.imaging import sequence as seq
    try:
        out, stats = seq.colour_lock(ims, _load(master) if master else None, strength=strength, per_band=colors)
    except ValueError as exc:
        raise OpError(str(exc)) from None
    return OpResult(list(out), stats)


@op("group", "Review sheet", "One review sheet for a group of pictures, fitted to one cell size.", G, [
    P("cols", "int", None, "columns (default: a wide sheet)"), P("cell", "text", "smallest", "cell size: smallest, largest or WxH"), P("max_side", "int", 1920, "long side limit, px (0 = full size)")],
    takes="pictures")
def _group(ctx, ims, cols, cell, max_side):
    from depthdriver.imaging import compare
    c = cell if cell in ("smallest", "largest") else imgio.parse_size(cell)
    return compare.compose_group(ims, None, max_side, cols, c)


@op("montage", "Montage", "Pictures side by side.", G, [P("cols", "int", None, "columns"), P("gap", "int", 8, "px between pictures")], takes="pictures")
def _montage(ctx, ims, cols, gap):
    from depthdriver.imaging import compare
    return compare.montage(ims, None, cols, gap)


# ---------------------------------------------------------------- filters (preparing a picture for a vision-model review)

def _register_filters() -> None:
    from depthdriver.imaging import filters

    for name, (about, params) in filters.PARAMS.items():
        spec = tuple(P(p[0], {"choice": "choice"}.get(p[1], p[1]), p[2], p[3], tuple(p[4] or ()), False) for p in params)

        def make(fname):
            def run(ctx, im, **settings):
                return filters.apply(im, fname, **{k: v for k, v in settings.items() if v is not None})
            return run

        register(Op(name, name.replace("-", " ").capitalize(), about + ".", "Filters for reviews", make(name), spec, cli=f"dd img filter {name}"))


_register_filters()
