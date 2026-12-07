"""Exhaustive seam proof for wang / blob tile sets: a checker, not a generator.

Adapted from the seam-proof approach in agent-sprite-forge's
`scripts/autotile_build.py` (see `_NOTICE`): tiles assembled from the atlas
are compared pixel by pixel against an INDEPENDENT global render, over every
neighbourhood the set admits, and the differences are reported as seam
pixels versus interior pixels, so a failure says where it fails in plain
words.

The two renders share no code path:

* the assembled render slices tiles out of the atlas (or takes the tile
  pictures it is given) and pastes them side by side;
* the global render (`global_render`) never touches a tile: it paints the
  whole neighbourhood canvas in one pass from global coordinates, deciding
  each pixel's material from the mask of the cell it lies in — a pixel is
  the second material when any of the tile geometry's region boxes covering
  it (centre, sides, corners) has its bit set — computed as coordinate
  arithmetic over the whole canvas: no per-tile mask pictures, no
  ImageDraw, no pasting. A tile whose edge pixels are wrong, an atlas sliced at the wrong
  offset, or a tile that does not match its own mask all show up as a
  difference between the two renders.

Adaptation to DepthDriver's tile model, flagged as a judgment call: the
reference tiles read a ring around themselves (look-ups cross tile edges),
so its proof enumerates occupancy windows around the compared cells.
DepthDriver tiles are context-free pictures keyed by mask — a tile's pixels
cannot depend on neighbours beyond the peering bits its mask already
encodes — so the exhaustive cases here are the distinct assemblies the
peering rules admit: every tile on its own, every compatible pair side by
side (east and south, from `wfc.wang_compat`), and every compatible 2 x 2
block (where four tiles meet at a corner). Every seam in any larger map
lies inside one of those pairs, and every corner junction inside one of
those blocks, so the proof covers every seam and junction the set admits;
it is exhaustive over those assemblies, never a sample. The counts stay
bounded at wang-16 / blob-47 scale (blob-47, the largest: 47 singles,
491 + 491 pairs, 21,799 blocks).

The plateau property is checked alongside: an edge's pixels should depend
only on that edge's own signature — for corner tiles its two corners, for
edge tiles its one side, for blob tiles its side and two corners. Tiles
that share an edge signature must have pixel-identical edge lines; if two
differ, some tile's edge is reading more than its edge, and the proof
names the tiles.

The proof is exact, so it is for hard-edged sets (feather 0): a feathered
set blurs across the region boxes and will not match the global render —
that is the proof doing its job, said plainly in the result.
Nothing here is specific to one game: kinds, sizes and materials are
parameters, and every fixture in the tests is synthetic.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from depthdriver.core.notproven import SEAM_PROOF_NOT_PROVEN, not_proven

from . import wang, wfc

_NOTICE = ("Seam-proof approach adapted from agent-sprite-forge by 0x0funky "
           "(https://github.com/0x0funky/agent-sprite-forge, scripts/autotile_build.py), "
           "MIT License, Copyright (c) 2026 0x0funky. Permission is hereby granted, free of charge, "
           "to any person obtaining a copy of this software and associated documentation files "
           "(the \"Software\"), to deal in the Software without restriction, subject to the "
           "conditions of the MIT License.")

# Region boxes of one tile: (x0, x1, y0, y1, bit) with inclusive ends, bit
# None meaning "the second material whenever the mask is not 0". A pixel is
# the second material when any box covering it has its bit set — the tile
# geometry only ever adds the second material, never erases it.
def _boxes(kind: str, size: int) -> list[tuple[int, int, int, int, int | None]]:
    if kind == "wang-corner-16":
        half = size // 2
        return [(0, half, 0, half, 1), (half, size, 0, half, 2),
                (half, size, half, size, 4), (0, half, half, size, 8)]
    third = max(1, size // 3)
    edge = size - third
    boxes: list[tuple[int, int, int, int, int | None]] = [
        (third, edge, third, edge, None),
        (third, edge, 0, third, 1), (edge, size, third, edge, 2),
        (third, edge, edge, size, 4), (0, third, third, edge, 8)]
    if kind == "blob-47":
        boxes += [(edge, size, 0, third, 16), (edge, size, edge, size, 32),
                  (0, third, edge, size, 64), (0, third, 0, third, 128)]
    return boxes


def global_render(kind: str, grid, size: int, first, second) -> Image.Image:
    """The independent render of one neighbourhood: a grid of masks painted
    in one pass from global coordinates. `first` / `second` are materials as
    in `wang.tile` (a picture or an RGB colour). No tile is sliced or pasted."""
    wang.check_kind(kind)
    if size < 3:
        raise ValueError("size must be at least 3")
    masks = np.asarray(grid, dtype=np.int64)
    if masks.ndim != 2 or not masks.size:
        raise ValueError("the neighbourhood must be a grid of masks with at least one tile")
    out = _global_arrays(kind, masks[None], size, wang._material(first, size), wang._material(second, size))
    return Image.fromarray(out[0], "RGBA")


def _global_arrays(kind: str, grids: np.ndarray, size: int,
                   first_im: Image.Image, second_im: Image.Image) -> np.ndarray:
    """Batched global renders: grids (B, h, w) of masks -> (B, h*size, w*size, 4).

    Each pixel's material is decided from global coordinates alone: the mask
    of the cell it lies in and where it sits inside that cell."""
    batch, rows, cols = grids.shape
    height, width = rows * size, cols * size
    gy, gx = np.mgrid[0:height, 0:width]
    ly, lx = gy % size, gx % size
    cell_masks = grids[:, gy // size, gx // size]                     # (B, H, W)
    second_here = np.zeros((batch, height, width), dtype=bool)
    for x0, x1, y0, y1, bit in _boxes(kind, size):
        region = (lx >= x0) & (lx <= x1) & (ly >= y0) & (ly <= y1)
        if not region.any():
            continue
        # the tile geometry only ever adds the second material (a region box
        # whose bit is unset draws nothing, it does not erase a neighbour box)
        values = cell_masks[:, region] != 0 if bit is None else (cell_masks[:, region] & bit) != 0
        second_here[:, region] |= values
    first_px = np.asarray(first_im, dtype=np.uint8)
    second_px = np.asarray(second_im, dtype=np.uint8)
    return np.where(second_here[..., None], second_px[ly, lx], first_px[ly, lx]).astype(np.uint8)


def tiles_from_sheet(atlas: Image.Image, kind: str, size: int,
                     columns: int | None = None) -> dict[int, Image.Image]:
    """The tiles of a set sliced from its atlas sheet, in `wang.sheet` order."""
    wang.check_kind(kind)
    cols = columns or wang.LAYOUT[kind][1]
    tiles: dict[int, Image.Image] = {}
    sheet = atlas.convert("RGBA")
    for i, m in enumerate(wang.masks(kind)):
        x, y = (i % cols) * size, (i // cols) * size
        if x + size > sheet.width or y + size > sheet.height:
            raise ValueError(f"the atlas is too small for tile {i} (mask {m}) at size {size}: "
                             f"it is {sheet.width}x{sheet.height}")
        tiles[m] = sheet.crop((x, y, x + size, y + size))
    return tiles


def neighbourhoods(kind: str, masks_list: list[int]) -> dict[str, list[tuple[tuple[int, ...], ...]]]:
    """Every distinct assembly the peering rules admit, by shape: each tile on
    its own, every compatible east pair and south pair, and every compatible
    2 x 2 block. Compatibility comes from the peering signatures, through
    `wfc.wang_compat` — the same derivation `wfc.check_layout` checks with."""
    wang.check_kind(kind)
    compat = wfc.wang_compat(kind, masks_list)
    index = {m: i for i, m in enumerate(masks_list)}
    cases: dict[str, list] = {"single tile": [((m,),) for m in masks_list]}
    cases["east pair"] = [((a, b),) for a in masks_list for b in masks_list
                          if index[b] in compat[1][index[a]]]
    cases["south pair"] = [((a,), (b,)) for a in masks_list for b in masks_list
                           if index[b] in compat[2][index[a]]]
    blocks = []
    for a in masks_list:
        for b in masks_list:
            if index[b] not in compat[1][index[a]]:
                continue
            for c in masks_list:
                if index[c] not in compat[2][index[a]]:
                    continue
                for d in masks_list:
                    if index[d] in compat[1][index[c]] and index[d] in compat[2][index[b]]:
                        blocks.append(((a, b), (c, d)))
    cases["2x2 block"] = blocks
    return cases


# The bits an edge line's pixels may depend on (its signature), per kind and
# side: corner edges read their two corners, edge tiles their one side, blob
# edges their side and its two corners. Seamless tiles have no edges to prove.
_EDGE_BITS = {
    "wang-corner-16": {"top": (1, 2), "bottom": (8, 4), "left": (1, 8), "right": (2, 4)},
    "wang-edge-16": {"top": (1,), "bottom": (4,), "left": (8,), "right": (2,)},
    "blob-47": {"top": (128, 1, 16), "bottom": (64, 4, 32), "left": (128, 8, 64), "right": (16, 2, 32)},
}
_EDGE_WORDS = {"wang-corner-16": "its two corners", "wang-edge-16": "its side",
               "blob-47": "its side and two corners"}


def _edge_line(tile: np.ndarray, side: str) -> np.ndarray:
    if side == "top":
        return tile[0]
    if side == "bottom":
        return tile[-1]
    if side == "left":
        return tile[:, 0]
    return tile[:, -1]


def plateau_check(kind: str, tiles: dict[int, Image.Image]) -> dict:
    """The plateau property, from the tiles alone: tiles sharing an edge
    signature must have pixel-identical lines along that edge."""
    if kind not in _EDGE_BITS:
        return {"checked": 0, "errors": 0, "ok": True, "failures": []}
    arrays = {m: np.asarray(im.convert("RGBA")) for m, im in tiles.items()}
    checked = errors = 0
    failures: list[str] = []
    for side, bits in _EDGE_BITS[kind].items():
        groups: dict[tuple, list[int]] = {}
        for m in sorted(arrays):
            groups.setdefault(tuple(1 if m & b else 0 for b in bits), []).append(m)
        for signature, members in sorted(groups.items()):
            checked += 1
            first = members[0]
            for other in members[1:]:
                if not np.array_equal(_edge_line(arrays[first], side), _edge_line(arrays[other], side)):
                    errors += 1
                    if len(failures) < 5:
                        failures.append(
                            f"the {side} edges of tiles {first} and {other} differ, but both edges have the "
                            f"same signature ({', '.join(str(b) for b in signature)}) — an edge should depend "
                            f"only on {_EDGE_WORDS[kind]}")
                    break
    return {"checked": checked, "errors": errors, "ok": errors == 0, "failures": failures}


def _assemble(tile_arrays: np.ndarray, grids: np.ndarray) -> np.ndarray:
    """Batched assembly: grids (B, h, w) of tile indices -> (B, h*s, w*s, 4),
    pasting the given tile pictures side by side (array slicing, no resampling)."""
    batch, rows, cols = grids.shape
    size = tile_arrays.shape[1]
    cells = tile_arrays[grids]                                       # (B, h, w, s, s, 4)
    return cells.transpose(0, 1, 3, 2, 4, 5).reshape(batch, rows * size, cols * size, 4)


def prove_tiles(kind: str, tiles: dict[int, Image.Image], first, second) -> dict:
    """The exhaustive seam proof of one set, from its tile pictures.

    Returns the Verify-shaped result {ok, fail, checked, message} — `checked`
    is the number of neighbourhoods compared — plus the seam-versus-interior
    metrics, the per-shape counts, the plateau sub-result and the first few
    failures in plain words. A set that is missing tiles, or whose tiles are
    not all one size, fails in plain words instead of raising."""
    wang.check_kind(kind)
    wanted = wang.masks(kind)
    missing = [m for m in wanted if m not in tiles]
    if missing:
        return {"ok": False, "fail": True, "checked": 0, "kind": kind,
                "notProven": not_proven(SEAM_PROOF_NOT_PROVEN),
                "message": f"this set is missing {len(missing)} tile{'s' if len(missing) != 1 else ''} "
                           f"(mask{'s' if len(missing) != 1 else ''} {', '.join(str(m) for m in missing)}), "
                           "so there is nothing complete to prove"}
    sizes = {tiles[m].size for m in wanted}
    if len(sizes) != 1 or sizes.pop()[0] != tiles[wanted[0]].height:
        return {"ok": False, "fail": True, "checked": 0, "kind": kind,
                "notProven": not_proven(SEAM_PROOF_NOT_PROVEN),
                "message": "the tiles are not all the same square size, so they cannot be assembled"}
    size = tiles[wanted[0]].width
    if size < 3:
        return {"ok": False, "fail": True, "checked": 0, "kind": kind,
                "notProven": not_proven(SEAM_PROOF_NOT_PROVEN),
                "message": "tiles must be at least 3 px square to have an edge and an interior to prove"}
    order = {m: i for i, m in enumerate(wanted)}
    tile_arrays = np.stack([np.asarray(tiles[m].convert("RGBA"), dtype=np.uint8) for m in wanted])
    first_im, second_im = wang._material(first, size), wang._material(second, size)
    plateau = plateau_check(kind, tiles)

    cases = neighbourhoods(kind, wanted)
    checked = seam_errors = interior_errors = failed = pixels = 0
    failures: list[str] = list(plateau["failures"])
    shape_counts: dict[str, dict] = {}
    for shape, grids_list in cases.items():
        grids = np.array([[[order[m] for m in row] for row in grid] for grid in grids_list], dtype=np.int64)
        rows, cols = grids.shape[1], grids.shape[2]
        seam_template = np.zeros((rows * size, cols * size), dtype=bool)
        seam_template[size - 1::size, :] = True
        seam_template[:, size - 1::size] = True
        seam_template[0::size, :] = True
        seam_template[:, 0::size] = True
        shape_failed = shape_seam = shape_interior = 0
        chunk = max(1, 2_000_000 // max(1, rows * cols * size * size))
        for start in range(0, len(grids), chunk):
            part = grids[start:start + chunk]
            assembled = _assemble(tile_arrays, part)
            expected = _global_arrays(kind, np.asarray(wanted, dtype=np.int64)[part],
                                      size, first_im, second_im)
            bad = (assembled != expected).any(axis=-1)            # (B, H, W)
            shape_seam += int((bad & seam_template).sum())
            shape_interior += int((bad & ~seam_template).sum())
            bad_rows = np.nonzero(bad.any(axis=(1, 2)))[0]
            shape_failed += len(bad_rows)
            for b in bad_rows:
                if len(failures) >= 5:
                    break
                y, x = (int(v) for v in np.argwhere(bad[b])[0])
                grid = grids_list[start + int(b)]
                names = " / ".join(", ".join(str(m) for m in row) for row in grid)
                where = "at the seams" if seam_template[y, x] else "inside a tile"
                failures.append(f"{shape} (tiles {names}): {int(bad[b].sum())} pixel"
                                f"{'s' if int(bad[b].sum()) != 1 else ''} differ from the global render, "
                                f"first {where} at x {x}, y {y}")
        checked += len(grids_list)
        pixels += len(grids_list) * rows * cols * size * size
        failed += shape_failed
        seam_errors += shape_seam
        interior_errors += shape_interior
        shape_counts[shape] = {"neighbourhoods": len(grids_list), "failed": shape_failed,
                               "seam_errors": shape_seam, "interior_errors": shape_interior}
    errors = seam_errors + interior_errors
    ok = errors == 0 and plateau["ok"]
    if ok:
        message = (f"every neighbourhood this set admits tiles exactly: {checked} neighbourhoods assembled "
                   f"from the tiles match the independent global render pixel for pixel "
                   f"({pixels} pixels compared), and every edge depends only on {_EDGE_WORDS.get(kind, 'itself')}"
                   if kind in _EDGE_WORDS else
                   f"the set's one tile matches the independent global render pixel for pixel "
                   f"({pixels} pixels compared over {checked} neighbourhoods)")
    else:
        parts = [f"this tile set does not tile exactly: {failed} of {checked} neighbourhoods differ from "
                 f"the independent global render"]
        if errors:
            if interior_errors == 0:
                parts.append(f"all {errors} wrong pixels sit at tile seams, none inside a tile — "
                             "the tiles disagree where they meet")
            elif seam_errors == 0:
                parts.append(f"all {errors} wrong pixels sit inside tiles, none at the seams — "
                             "the tiles join cleanly but a tile's own picture is wrong")
            else:
                parts.append(f"{seam_errors} wrong pixels sit at tile seams and {interior_errors} inside tiles")
        if not plateau["ok"]:
            parts.append(f"{plateau['errors']} edge signature{'s' if plateau['errors'] != 1 else ''} "
                         "do not hold the plateau property (an edge should depend only on "
                         f"{_EDGE_WORDS.get(kind, 'itself')})")
        message = "; ".join(parts)
    return {"ok": ok, "fail": not ok, "checked": checked, "kind": kind, "tiles": len(wanted),
            "size": size, "pixels_compared": pixels, "neighbourhoods_failed": failed,
            "seam_errors": seam_errors, "interior_errors": interior_errors,
            "shapes": shape_counts, "plateau": plateau, "failures": failures[:5],
            "notProven": not_proven(SEAM_PROOF_NOT_PROVEN),
            "message": message}


def prove_sheet(atlas: Image.Image, kind: str, size: int, first, second,
                columns: int | None = None) -> dict:
    """The exhaustive seam proof of the set in an atlas sheet (`wang.sheet`
    order): the tiles are sliced from the sheet, then proved as `prove_tiles`."""
    tiles = tiles_from_sheet(atlas, kind, size, columns)
    return prove_tiles(kind, tiles, first, second)
