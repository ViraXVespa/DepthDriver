"""Wang and blob tile sheets for Godot 4: which tiles a kind needs, packing them, and the TileSet .tres.

The tiles themselves come from a ComfyUI workflow (`wang-masked-edit`: two approved seamless materials and a
per-tile mask); this module only decides the tile list, packs the atlas and writes the terrain resource, which
is deterministic post-processing (docs/BUILD-SESSIONS.md).

Mask bits: wang-corner-16 uses 1 top-left, 2 top-right, 4 bottom-right, 8 bottom-left corner of the second
material. wang-edge-16 uses 1 top, 2 right, 4 bottom, 8 left side. blob-47 adds the corners 16 top-right,
32 bottom-right, 64 bottom-left, 128 top-left, each only when both sides next to it are set.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

KINDS = ("seamless", "wang-corner-16", "wang-edge-16", "blob-47")
LAYOUT = {"seamless": (1, 1), "wang-corner-16": (16, 4), "wang-edge-16": (16, 4), "blob-47": (47, 8)}  # count, columns
MODE = {"seamless": 2, "wang-corner-16": 1, "wang-edge-16": 2, "blob-47": 0}  # Godot terrain_set mode
CORNER_BITS = ((1, "top_left_corner"), (2, "top_right_corner"), (4, "bottom_right_corner"), (8, "bottom_left_corner"))
SIDE_BITS = ((1, "top_side"), (2, "right_side"), (4, "bottom_side"), (8, "left_side"))
BLOB_CORNERS = ((16, "top_right_corner"), (32, "bottom_right_corner"), (64, "bottom_left_corner"), (128, "top_left_corner"))


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"tile kind is one of {', '.join(KINDS)}, not {kind!r}")
    return kind


def blob_masks() -> list[int]:
    """The 47 distinct blob masks: a corner bit counts only when both neighbouring sides are set."""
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
    """Every tile a kind needs, in sheet order."""
    count = LAYOUT[_kind(kind)][0]
    return list(range(16)) if count == 16 else blob_masks() if count == 47 else [0]


def peering(kind: str, mask: int) -> list[tuple[str, int]]:
    """Godot terrain peering bits for one tile: (bit name, terrain 0 or 1)."""
    _kind(kind)
    if kind == "wang-corner-16":
        return [(name, 1 if mask & bit else 0) for bit, name in CORNER_BITS]
    if kind == "wang-edge-16":
        return [(name, 1 if mask & bit else 0) for bit, name in SIDE_BITS]
    if kind == "blob-47":
        return [(name, 1 if mask & bit else 0) for bit, name in SIDE_BITS + BLOB_CORNERS]
    return []


def pack(kind: str, tiles: dict[int, Image.Image]) -> Image.Image:
    """The atlas: one tile per mask in sheet order. Every tile must be present and the same square size."""
    order = masks(kind)
    missing = [m for m in order if m not in tiles]
    if missing:
        raise ValueError(f"{kind} is missing tiles for masks {missing[:8]}{'...' if len(missing) > 8 else ''}")
    size = tiles[order[0]].size
    if size[0] != size[1] or any(tiles[m].size != size for m in order):
        raise ValueError("every tile must be the same square size")
    columns = LAYOUT[kind][1]
    rows = (len(order) + columns - 1) // columns
    sheet = Image.new("RGBA", (columns * size[0], rows * size[0]), (0, 0, 0, 0))
    for i, m in enumerate(order):
        sheet.paste(tiles[m].convert("RGBA"), ((i % columns) * size[0], (i // columns) * size[0]))
    return sheet


def _godot_quote(value: str) -> str:
    """One double-quoted Godot string. A quote, backslash or newline in a
    material name must not break the .tres line it is written into."""
    text = (str(value).replace("\\", "\\\\").replace('"', '\\"')
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))
    return f'"{text}"'


def tres(kind: str, *, texture: str, size: int, first: str, second: str,
         colors: tuple[str, str] = ("Color(0.35, 0.48, 0.32, 1)", "Color(0.55, 0.42, 0.24, 1)")) -> str:
    """A Godot 4 TileSet resource for a packed sheet. `texture` is the res:// path of the sheet."""
    order = masks(kind)
    columns = LAYOUT[kind][1]
    lines = ['[gd_resource type="TileSet" load_steps=3 format=3]', "",
             f'[ext_resource type="Texture2D" path="{texture}" id="1_sheet"]', "",
             '[sub_resource type="TileSetAtlasSource" id="TileSetAtlasSource_dd"]',
             'texture = ExtResource("1_sheet")', f"texture_region_size = Vector2i({size}, {size})"]
    for i, mask in enumerate(order):
        c, r = i % columns, i // columns
        lines += [f"{c}:{r}/0 = 0", f"{c}:{r}/0/terrain_set = 0", f"{c}:{r}/0/terrain = {1 if mask else 0}"]
        lines += [f"{c}:{r}/0/terrains_peering_bit/{name} = {t}" for name, t in peering(kind, mask)]
    lines += ["", "[resource]", f"tile_size = Vector2i({size}, {size})", "terrain_set_0/mode = %d" % MODE[kind],
              f"terrain_set_0/terrain_0/name = {_godot_quote(first)}", f"terrain_set_0/terrain_0/color = {colors[0]}",
              f"terrain_set_0/terrain_1/name = {_godot_quote(second)}", f"terrain_set_0/terrain_1/color = {colors[1]}",
              'sources/0 = SubResource("TileSetAtlasSource_dd")', ""]
    return "\n".join(lines)


def write(kind: str, tiles: dict[int, Image.Image], folder: Path, name: str, *, res_folder: str,
          first: str, second: str, with_tres: bool = True) -> dict:
    """Pack and write <name>-sheet.png into folder, and <name>.tres beside it unless
    with_tres is false (a caller that wants the sheet alone). res_folder is folder's res:// path.
    The returned record names the sheet always, and the tileset only when one was written."""
    sheet = pack(kind, tiles)
    folder.mkdir(parents=True, exist_ok=True)
    sheet_path = folder / f"{name}-sheet.png"
    sheet.save(sheet_path)
    size = next(iter(tiles.values())).size[0]
    doc = {"kind": kind, "size": size, "columns": LAYOUT[kind][1], "tiles": [{"index": i, "mask": m} for i, m in enumerate(masks(kind))],
           "sheet": sheet_path.name}
    if with_tres:
        tres_path = folder / f"{name}.tres"
        tres_path.write_text(tres(kind, texture=f"{res_folder.rstrip('/')}/{sheet_path.name}", size=size,
                                  first=first, second=second), encoding="utf-8")
        doc["tileset"] = tres_path.name
    return doc
