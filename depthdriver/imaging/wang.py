"""Wang and blob tile sets: which tiles a set needs, the mask of each tile, a composed sheet, a tile-engine terrain file.

A set blends two materials where they meet. A tile is described by a bit mask:

  wang-corner-16   4 bits, one per corner of the tile (1 top-left, 2 top-right, 4 bottom-right, 8 bottom-left): 16 tiles
  wang-edge-16     4 bits, one per side (1 top, 2 right, 4 bottom, 8 left): 16 tiles
  blob-47          the 4 sides plus 4 corners (16 top-right, 32 bottom-right, 64 bottom-left, 128 top-left); a corner
                   counts only when both of its sides are set, which leaves 47 distinct tiles
  seamless         one tile, no mask

A set bit means "the second material is here". ``tile_mask`` draws that as a grey picture (white = second material),
which is also what a masked-edit workflow takes as its mask input; ``compose`` blends two material pictures with the
masks without any model; ``sheet`` packs the tiles into an atlas; ``terrain_tileset`` writes the matching Godot 4
TileSet text. Nothing here is specific to one game: sizes, materials and paths are parameters.
"""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter

from .resize import scale_to

KINDS = ("seamless", "wang-corner-16", "wang-edge-16", "blob-47")
LAYOUT = {"seamless": (1, 1), "wang-corner-16": (16, 4), "wang-edge-16": (16, 4), "blob-47": (47, 8)}  # (tiles, columns)
TERRAIN_MODE = {"seamless": 2, "wang-corner-16": 1, "wang-edge-16": 2, "blob-47": 0}  # Godot terrain_set mode

CORNER_BITS = ((1, "top_left_corner"), (2, "top_right_corner"), (4, "bottom_right_corner"), (8, "bottom_left_corner"))
SIDE_BITS = ((1, "top_side"), (2, "right_side"), (4, "bottom_side"), (8, "left_side"))
BLOB_CORNERS = ((16, "top_right_corner"), (32, "bottom_right_corner"), (64, "bottom_left_corner"), (128, "top_left_corner"))


def check_kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"kind is one of: {', '.join(KINDS)}")
    return kind


def blob_masks() -> list[int]:
    """The 47 distinct blob masks: a corner bit only counts when both neighbouring side bits are set."""
    found: set[int] = set()
    for mask in range(256):
        n, e, s, w = mask & 1, mask & 2, mask & 4, mask & 8
        keep = mask & 15
        keep |= mask & 16 if n and e else 0
        keep |= mask & 32 if s and e else 0
        keep |= mask & 64 if s and w else 0
        keep |= mask & 128 if n and w else 0
        found.add(keep)
    return sorted(found)


def masks(kind: str) -> list[int]:
    """The masks of a set, in tile order."""
    check_kind(kind)
    count = LAYOUT[kind][0]
    if count == 16:
        return list(range(16))
    if count == 47:
        return blob_masks()
    return [0]


def peering(kind: str, mask: int) -> list[tuple[str, int]]:
    """(neighbour name, 0 or 1) for a tile: the terrain peering bits a tile engine needs."""
    check_kind(kind)
    if kind == "wang-corner-16":
        return [(n, 1 if mask & b else 0) for b, n in CORNER_BITS]
    if kind == "wang-edge-16":
        return [(n, 1 if mask & b else 0) for b, n in SIDE_BITS]
    if kind == "blob-47":
        return [(n, 1 if mask & b else 0) for b, n in SIDE_BITS] + [(n, 1 if mask & b else 0) for b, n in BLOB_CORNERS]
    return []


def tile_mask(size: int, kind: str, mask: int, feather: float = 0.0) -> Image.Image:
    """The mask of one tile as a grey ``L`` picture: white where the second material shows. `feather` blurs the border
    between the materials by that many px (0 keeps hard edges). Edge and blob tiles show the second material in the
    middle third and along each set side; corner tiles in each set quarter."""
    check_kind(kind)
    if size < 3:
        raise ValueError("size must be at least 3")
    im = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(im)
    half, third = size // 2, max(1, size // 3)
    if kind == "wang-corner-16":
        for bit, box in ((1, (0, 0, half, half)), (2, (half, 0, size, half)), (4, (half, half, size, size)), (8, (0, half, half, size))):
            if mask & bit:
                d.rectangle(box, fill=255)
    elif kind in ("wang-edge-16", "blob-47"):
        if mask:
            d.rectangle((third, third, size - third, size - third), fill=255)
        for bit, box in ((1, (third, 0, size - third, third)), (2, (size - third, third, size, size - third)),
                         (4, (third, size - third, size - third, size)), (8, (0, third, third, size - third))):
            if mask & bit:
                d.rectangle(box, fill=255)
        if kind == "blob-47":
            for bit, box in ((16, (size - third, 0, size, third)), (32, (size - third, size - third, size, size)),
                             (64, (0, size - third, third, size)), (128, (0, 0, third, third))):
                if mask & bit:
                    d.rectangle(box, fill=255)
    return im.filter(ImageFilter.GaussianBlur(feather)) if feather > 0 else im


def _material(src, size: int) -> Image.Image:
    if isinstance(src, Image.Image):
        return scale_to(src, (size, size), "area") if src.size != (size, size) else src.convert("RGBA")
    return Image.new("RGBA", (size, size), tuple(src) + (255,) if len(src) == 3 else tuple(src))


def tile(size: int, kind: str, mask: int, first, second, feather: float = 0.0) -> Image.Image:
    """One tile: `second` over `first` through the tile's mask. A material is a picture (scaled to `size`) or an RGB colour."""
    return Image.composite(_material(second, size), _material(first, size), tile_mask(size, kind, mask, feather))


def sheet(size: int, kind: str, first, second, feather: float = 0.0, columns: int | None = None) -> tuple[Image.Image, list[dict]]:
    """The whole set packed into an atlas, tiles left to right and top to bottom. Returns (atlas, [{index, mask, x, y}])."""
    check_kind(kind)
    ms = masks(kind)
    cols = columns or LAYOUT[kind][1]
    rows = -(-len(ms) // cols)
    atlas = Image.new("RGBA", (cols * size, rows * size), (0, 0, 0, 0))
    rows_out = []
    for i, m in enumerate(ms):
        x, y = (i % cols) * size, (i // cols) * size
        atlas.paste(tile(size, kind, m, first, second, feather), (x, y))
        rows_out.append({"index": i, "mask": m, "x": x, "y": y})
    return atlas, rows_out


def mask_sheet(size: int, kind: str, feather: float = 0.0, columns: int | None = None) -> Image.Image:
    """The masks of a set packed like `sheet` (grey, white = second material), for a masked-edit workflow."""
    check_kind(kind)
    ms = masks(kind)
    cols = columns or LAYOUT[kind][1]
    rows = -(-len(ms) // cols)
    atlas = Image.new("L", (cols * size, rows * size), 0)
    for i, m in enumerate(ms):
        atlas.paste(tile_mask(size, kind, m, feather), ((i % cols) * size, (i // cols) * size))
    return atlas


def _preview_masks(kind: str, cells: int) -> list[list[int]]:
    """The mask of every cell of the preview map: a fixed pattern of the second material,
    each cell's mask read the way a tile engine would pick it, so the joins are real joins."""
    grid = [[((x * 3 + y * 5) % 7) < 3 for x in range(cells + 1)] for y in range(cells + 1)]
    allowed = set(masks(kind))
    rows = []
    for y in range(cells):
        row = []
        for x in range(cells):
            if kind == "wang-corner-16":
                m = (1 if grid[y][x] else 0) | (2 if grid[y][x + 1] else 0) | (4 if grid[y + 1][x + 1] else 0) | (8 if grid[y + 1][x] else 0)
            elif kind == "seamless":
                m = 0
            else:
                here = grid[y][x]
                n = y > 0 and grid[y - 1][x]
                e = x < cells - 1 and grid[y][x + 1]
                s = y < cells - 1 and grid[y + 1][x]
                w = x > 0 and grid[y][x - 1]
                m = (1 if here and n else 0) | (2 if here and e else 0) | (4 if here and s else 0) | (8 if here and w else 0)
                if kind == "blob-47" and here:
                    m |= (16 if n and e else 0) | (32 if s and e else 0) | (64 if s and w else 0) | (128 if n and w else 0)
            row.append(m if m in allowed else 0)
        rows.append(row)
    return rows


def preview(kind: str, first, second, cells: int = 6, cell: int = 32, feather: float = 0.0) -> Image.Image:
    """A small map made of the set's tiles, so a person sees whether the tiles join: a fixed pattern of the second material."""
    check_kind(kind)
    out = Image.new("RGBA", (cells * cell, cells * cell), (0, 0, 0, 0))
    for y, row in enumerate(_preview_masks(kind, cells)):
        for x, m in enumerate(row):
            out.paste(tile(cell, kind, m, first, second, feather), (x * cell, y * cell))
    return out


def preview_tiles(kind: str, tiles: dict[int, Image.Image], cells: int = 6, cell: int = 32) -> Image.Image:
    """The preview map pasted from tiles already made (a mask -> tile dict, as a masked-edit
    run set produces), each scaled to the cell. Every tile the map needs must be present."""
    check_kind(kind)
    out = Image.new("RGBA", (cells * cell, cells * cell), (0, 0, 0, 0))
    for y, row in enumerate(_preview_masks(kind, cells)):
        for x, m in enumerate(row):
            if m not in tiles:
                raise ValueError(f"{kind} preview needs the tile for mask {m}")
            out.paste(_material(tiles[m], cell), (x * cell, y * cell))
    return out


def _godot_quote(value: str) -> str:
    """One double-quoted Godot string. A quote, backslash or newline in a
    name must not break the .tres line it is written into."""
    text = (str(value).replace("\\", "\\\\").replace('"', '\\"')
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))
    return f'"{text}"'


def terrain_tileset(kind: str, texture_res_path: str, size: int, first: str, second: str, columns: int | None = None,
                    colors: tuple[str, str] = ("Color(0.35, 0.48, 0.32, 1)", "Color(0.55, 0.42, 0.24, 1)")) -> str:
    """Godot 4 TileSet text for the atlas made by `sheet`: one terrain set with the peering bits of every tile.
    `texture_res_path` is where the atlas will be inside the game project (``res://...``). This is the one TileSet
    writer — the Godot export surface (`export.godot.tileset`) writes through it too, so the routes cannot drift.
    The resource carries `tile_size`: without it Godot loads the set at its 16x16 default, whatever `size` the
    atlas was built at."""
    check_kind(kind)
    ms = masks(kind)
    cols = columns or LAYOUT[kind][1]
    lines = ['[gd_resource type="TileSet" format=3]', "",
             f'[ext_resource type="Texture2D" path="{texture_res_path}" id="1_sheet"]', "",
             '[sub_resource type="TileSetAtlasSource" id="TileSetAtlasSource_dd"]',
             'texture = ExtResource("1_sheet")', f"texture_region_size = Vector2i({size}, {size})"]
    for i, m in enumerate(ms):
        c, r = i % cols, i // cols
        lines += [f"{c}:{r}/0 = 0", f"{c}:{r}/0/terrain_set = 0", f"{c}:{r}/0/terrain = {1 if m else 0}"]
        lines += [f"{c}:{r}/0/terrains_peering_bit/{n} = {v}" for n, v in peering(kind, m)]
    lines += ["", "[resource]", f"tile_size = Vector2i({size}, {size})",
              'sources/0 = SubResource("TileSetAtlasSource_dd")', f"terrain_set_0/mode = {TERRAIN_MODE[kind]}",
              f"terrain_set_0/terrain_0/name = {_godot_quote(first)}", f"terrain_set_0/terrain_0/color = {colors[0]}",
              f"terrain_set_0/terrain_1/name = {_godot_quote(second)}", f"terrain_set_0/terrain_1/color = {colors[1]}", ""]
    return "\n".join(lines)
