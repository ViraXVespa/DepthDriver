"""Wang and blob tile sheets for Godot 4: packing painted tiles into an atlas and writing the TileSet .tres.

The tile logic itself — which tiles a kind needs, the mask tables, the peering bits, and the .tres text —
lives in exactly one place, `depthdriver.imaging.wang`; this module is the Godot export surface over it
(pack a dict of painted tiles, write the sheet and the resource). The two used to be parallel copies and
diverged once already (issue #1393: the imaging writer's .tres omitted tile_size), so nothing here
re-implements the shared tables or the writer.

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

from depthdriver.imaging import wang

KINDS = wang.KINDS
LAYOUT = wang.LAYOUT
MODE = wang.TERRAIN_MODE  # Godot terrain_set mode
CORNER_BITS = wang.CORNER_BITS
SIDE_BITS = wang.SIDE_BITS
BLOB_CORNERS = wang.BLOB_CORNERS


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"tile kind is one of {', '.join(KINDS)}, not {kind!r}")
    return kind


def blob_masks() -> list[int]:
    """The 47 distinct blob masks: a corner bit counts only when both neighbouring sides are set."""
    return wang.blob_masks()


def masks(kind: str) -> list[int]:
    """Every tile a kind needs, in sheet order."""
    _kind(kind)
    return wang.masks(kind)


def peering(kind: str, mask: int) -> list[tuple[str, int]]:
    """Godot terrain peering bits for one tile: (bit name, terrain 0 or 1)."""
    _kind(kind)
    return wang.peering(kind, mask)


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


def tres(kind: str, *, texture: str, size: int, first: str, second: str,
         colors: tuple[str, str] = ("Color(0.35, 0.48, 0.32, 1)", "Color(0.55, 0.42, 0.24, 1)")) -> str:
    """A Godot 4 TileSet resource for a packed sheet. `texture` is the res:// path of the sheet.
    The text itself is written by the one builder, `imaging.wang.terrain_tileset`."""
    _kind(kind)
    return wang.terrain_tileset(kind, texture, size, first, second, colors=colors)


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
