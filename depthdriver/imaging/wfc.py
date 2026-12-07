"""WaveFunctionCollapse tile layouts: fill a grid with tiles that fit, from a seed.

Clean-room implementation of the WFC algorithm from its description (see
`_NOTICE`): a solver that keeps, for every cell, the set of tiles still
possible there, repeatedly picks the lowest-entropy cell (fewest possibilities
left, ties broken by the seeded random source), collapses it to one tile
weighted by how often that tile occurs, and propagates the bans that choice
forces on the neighbours. There is no backtracking: a contradiction — a cell
with no tile left — fails the run, and the caller retries with the next
recorded seed. After the bounded retries are used up, the contradiction is
reported in plain words ("this tile set admits no completion"), never as a
silently broken layout.

Two models sit on the one solver:

* Simple-tiled (`layout_wang`): the tiles are the wang / blob masks of
  `imaging.wang`, and the adjacency (propagator) is *derived* from each
  tile's peering-bit signature — two tiles may sit side by side exactly when
  the peering values they share at the join agree. No neighbour list is
  hand-authored. The finished layout renders through the existing wang
  tiles and feeds the existing TileSet export. Cells the caller pre-fixes
  are pre-observed: everything incompatible is banned around them and
  propagation fills the rest (constrained completion).
* Overlapping (`synthesize`): patterns are the N x N neighbourhoods of one
  small sample picture, adjacency is derived by checking that overlapping
  regions agree pixel for pixel, and the output is the top-left pixel of the
  pattern chosen at each cell — so every N x N neighbourhood of the output
  occurs in the sample. With periodic output the joins wrap, so the field
  tiles by construction.

Symmetry note: the reference model expands a tile into its rotations and
reflections from a declared symmetry type (X/I/L/T/F). DepthDriver's wang
sets already enumerate every mask — every rotation/reflection of a mask is
another mask in the set, with its peering signature computed from the mask
itself — so the expansion is already present in the data model and there is
no separate symmetry table to maintain here.

Nothing here is specific to one game: kinds, sizes, materials and seeds are
parameters, and every fixture in the tests is synthetic.
"""
from __future__ import annotations

import random

from PIL import Image

from depthdriver.core.notproven import LAYOUT_NOT_PROVEN, not_proven

from . import wang

_NOTICE = ("Clean-room implementation of the WaveFunctionCollapse algorithm, "
           "after WaveFunctionCollapse by Maxim Gumin (https://github.com/mxgmn/WaveFunctionCollapse), "
           "MIT License, Copyright (c) 2016 Maxim Gumin. Permission is hereby granted, free of charge, "
           "to any person obtaining a copy of this software and associated documentation files "
           "(the \"Software\"), to deal in the Software without restriction, subject to the "
           "conditions of the MIT License. The reference repository's bundled sample pictures and "
           "tile art are not part of that software grant and are not used here.")

NO_COMPLETION = "this tile set admits no completion"

# Directions: 0 north, 1 east, 2 south, 3 west.
DIRS = ((0, -1), (1, 0), (0, 1), (-1, 0))
OPPOSITE = (2, 3, 0, 1)


class Contradiction(ValueError):
    """A grid that no choice of the given tiles can fill, said in plain words."""


# ------------------------------------------------------------------ the solver

def _propagate(wave: list[set[int]], compat: list[list[set[int]]], width: int, height: int,
               periodic: bool, banned: list[tuple[int, int]]) -> None:
    """Ban whatever `banned` (cell index, tile) removals make impossible next door.

    A tile survives in a neighbour cell only while at least one tile left in
    this cell can sit between them in that direction. Raises Contradiction
    when a cell runs out of tiles."""
    stack = list(banned)
    while stack:
        cell, _tile = stack.pop()
        if not wave[cell]:
            raise Contradiction(NO_COMPLETION)
        x, y = cell % width, cell // width
        for d in range(4):
            dx, dy = DIRS[d]
            nx, ny = x + dx, y + dy
            if periodic:
                nx, ny = nx % width, ny % height
            elif not (0 <= nx < width and 0 <= ny < height):
                continue
            ncell = ny * width + nx
            if ncell == cell:
                continue
            od = OPPOSITE[d]
            for t in list(wave[ncell]):
                if compat[od][t].isdisjoint(wave[cell]):
                    wave[ncell].discard(t)
                    stack.append((ncell, t))
                    if not wave[ncell]:
                        raise Contradiction(NO_COMPLETION)


def _run(width: int, height: int, compat, weights, rng: random.Random,
         fixed: dict[int, set[int]] | None, periodic: bool) -> list[int]:
    n = len(weights)
    wave: list[set[int]] = [set(range(n)) for _ in range(width * height)]
    # opening sweep: a tile with no possible neighbour on a side it must join
    # is impossible before anything is observed (the counters start at zero
    # support there), so ban those up front and let propagation cascade
    opening: list[tuple[int, int]] = []
    for cell in range(width * height):
        x, y = cell % width, cell // width
        for d in range(4):
            dx, dy = DIRS[d]
            nx, ny = x + dx, y + dy
            if periodic:
                nx, ny = nx % width, ny % height
            elif not (0 <= nx < width and 0 <= ny < height):
                continue
            ncell = ny * width + nx
            if ncell == cell:
                continue
            for t in list(wave[cell]):
                if compat[d][t].isdisjoint(wave[ncell]) and (cell, t) not in opening:
                    opening.append((cell, t))
    for cell, t in opening:
        wave[cell].discard(t)
    if opening:
        _propagate(wave, compat, width, height, periodic, opening)
    if fixed:
        banned: list[tuple[int, int]] = []
        for cell, allowed in fixed.items():
            if not allowed or not allowed.issubset(wave[cell]):
                raise Contradiction(NO_COMPLETION)
            for t in list(wave[cell]):
                if t not in allowed:
                    wave[cell].discard(t)
                    banned.append((cell, t))
        _propagate(wave, compat, width, height, periodic, banned)
    while True:
        # lowest entropy first: fewest tiles left, counting only unobserved cells
        best, best_count = [], None
        for i, cell in enumerate(wave):
            c = len(cell)
            if c == 0:
                raise Contradiction(NO_COMPLETION)
            if c > 1 and (best_count is None or c < best_count):
                best, best_count = [i], c
            elif c == best_count:
                best.append(i)
        if best_count is None:
            return [next(iter(cell)) for cell in wave]
        cell = rng.choice(best)
        options = sorted(wave[cell])
        pick = rng.choices(options, weights=[weights[t] for t in options], k=1)[0]
        banned = [(cell, t) for t in options if t != pick]
        wave[cell] = {pick}
        _propagate(wave, compat, width, height, periodic, banned)


def solve(width: int, height: int, compat, weights, *, seed: int = 0,
          fixed: dict[int, set[int]] | None = None, periodic: bool = False,
          retries: int = 5) -> tuple[list[list[int]], int, int]:
    """Collapse a width x height grid of tile ids. Returns (grid, seed used, attempts).

    `compat[d][t]` is the set of tile ids that may sit in direction `d` from
    tile `t`; `weights[t]` is tile `t`'s collapse weight. `fixed` maps a flat
    cell index (y * width + x) to the tile ids allowed there (a single id
    pre-observes the cell). Tries seeds seed, seed+1, ... up to `retries`
    times, with no backtracking inside a run; raises Contradiction in plain
    words when every recorded seed fails."""
    if width < 1 or height < 1:
        raise ValueError("the grid must be at least 1x1")
    if retries < 1:
        raise ValueError("retries must be at least 1")
    for attempt in range(retries):
        used = int(seed) + attempt
        try:
            flat = _run(width, height, compat, weights, random.Random(used), fixed, periodic)
        except Contradiction:
            continue
        return [flat[y * width:(y + 1) * width] for y in range(height)], used, attempt + 1
    raise Contradiction(f"{NO_COMPLETION}: no layout fits a {width}x{height} grid "
                         f"after trying {retries} recorded seed{'s' if retries != 1 else ''} "
                         f"starting at {seed} — try different fixed cells, a bigger grid, or more tiles")


# ------------------------------------------------------------------ simple-tiled model (wang tiles)

_PEERING_KEYS = {"top_left_corner": "TL", "top_right_corner": "TR", "bottom_right_corner": "BR",
                 "bottom_left_corner": "BL", "top_side": "N", "right_side": "E",
                 "bottom_side": "S", "left_side": "W"}

# The peering values two neighbours share at a join, per direction of the neighbour:
# east joins read (mine, theirs); south joins likewise. North/west are the same joins reversed.
_SHARED = {  # kind family -> {direction: [(my key, their key), ...]}
    "corner": {1: (("TR", "TL"), ("BR", "BL")), 2: (("BL", "TL"), ("BR", "TR"))},
    "edge": {1: (("E", "W"),), 2: (("S", "N"),)},
    "blob": {1: (("E", "W"), ("TR", "TL"), ("BR", "BL")), 2: (("S", "N"), ("BL", "TL"), ("BR", "TR"))},
}


def signature(kind: str, mask: int) -> dict[str, int]:
    """A tile's peering signature, from the existing wang peering bits: {TL, TR, BR, BL}
    for corner tiles, {N, E, S, W} for edge tiles, both for blob tiles."""
    return {_PEERING_KEYS[name]: value for name, value in wang.peering(kind, mask)}


def _family(kind: str) -> str:
    return {"wang-corner-16": "corner", "wang-edge-16": "edge", "blob-47": "blob"}[kind]


def wang_compat(kind: str, masks_list: list[int]) -> list[list[set[int]]]:
    """The propagator for a wang kind, derived from the tiles' peering signatures:
    tile b may sit in direction d from tile a exactly when every peering value the
    two share at that join agrees. Generated from the signatures, never hand-listed."""
    wang.check_kind(kind)
    if kind == "seamless":
        return [[{0}] for _ in range(4)]
    sigs = [signature(kind, m) for m in masks_list]
    shared = _SHARED[_family(kind)]
    compat: list[list[set[int]]] = [[set() for _ in masks_list] for _ in range(4)]
    for d, pairs in shared.items():
        for a in range(len(masks_list)):
            for b in range(len(masks_list)):
                if all(sigs[a][mine] == sigs[b][theirs] for mine, theirs in pairs):
                    compat[d][a].add(b)
                    compat[OPPOSITE[d]][b].add(a)
    return compat


def layout_wang(kind: str, width: int, height: int, *, seed: int = 0,
                fixed: dict[tuple[int, int], int] | None = None, periodic: bool = False,
                retries: int = 5, masks_list: list[int] | None = None) -> dict:
    """A seed-driven layout of wang tiles: {kind, width, height, seed, attempts, grid}.

    `grid` is rows of tile masks. `fixed` maps (x, y) to the mask that cell is
    pre-fixed to; propagation fills the rest or the run contradicts. `masks_list`
    restricts the set to those masks (default: the kind's whole set). Raises
    Contradiction in plain words when no completion exists within the retries."""
    wang.check_kind(kind)
    tiles = list(masks_list) if masks_list is not None else wang.masks(kind)
    if not tiles:
        raise ValueError("the tile set is empty")
    index = {m: i for i, m in enumerate(tiles)}
    fixed_ids: dict[int, set[int]] = {}
    for (x, y), m in (fixed or {}).items():
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"fixed cell {x},{y} is outside a {width}x{height} grid")
        if m not in index:
            raise ValueError(f"fixed mask {m} is not one of this set's tiles")
        fixed_ids[y * width + x] = {index[m]}
    compat = wang_compat(kind, tiles)
    grid, used, attempts = solve(width, height, compat, [1] * len(tiles), seed=seed,
                                 fixed=fixed_ids, periodic=periodic, retries=retries)
    return {"kind": kind, "width": width, "height": height, "seed": used, "attempts": attempts,
            "grid": [[tiles[t] for t in row] for row in grid]}


def check_layout(kind: str, grid: list[list[int]]) -> dict:
    """Check a layout's joins against the peering signatures — the Verify-shaped
    result: {ok, fail, checked, message} in plain words. A layout whose joins
    do not fit is a failed check, never a quiet pass."""
    wang.check_kind(kind)
    height = len(grid)
    width = len(grid[0]) if height else 0
    tiles = wang.masks(kind)
    compat = wang_compat(kind, tiles)
    index = {m: i for i, m in enumerate(tiles)}
    bad = 0
    checked = 0
    for y in range(height):
        for x in range(width):
            if grid[y][x] not in index:
                return {"ok": False, "fail": True, "checked": checked,
                        "notProven": not_proven(LAYOUT_NOT_PROVEN),
                        "message": f"mask {grid[y][x]} at {x},{y} is not one of this set's tiles"}
            for d in (1, 2):
                dx, dy = DIRS[d]
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height:
                    checked += 1
                    if index[grid[ny][nx]] not in compat[d][index[grid[y][x]]]:
                        bad += 1
    if bad:
        return {"ok": False, "fail": True, "checked": checked,
                "notProven": not_proven(LAYOUT_NOT_PROVEN),
                "message": f"this layout has {bad} join{'s' if bad != 1 else ''} that do not fit — "
                           "neighbouring tiles disagree at the shared edge"}
    return {"ok": True, "fail": False, "checked": checked,
            "notProven": not_proven(LAYOUT_NOT_PROVEN),
            "message": "every join in this layout fits"}


def render_layout(kind: str, grid: list[list[int]], size: int, first, second, feather: float = 0.0) -> Image.Image:
    """The layout as a picture, composed from the existing wang tiles."""
    height = len(grid)
    width = len(grid[0]) if height else 0
    out = Image.new("RGBA", (width * size, height * size), (0, 0, 0, 0))
    for y in range(height):
        for x in range(width):
            out.paste(wang.tile(size, kind, grid[y][x], first, second, feather), (x * size, y * size))
    return out


# ------------------------------------------------------------------ overlapping model

def patterns_of(im: Image.Image, n: int, *, wrap: bool = True) -> tuple[list, list[int]]:
    """The distinct N x N patterns of a sample picture, with their counts.

    A pattern is a tuple of rows, each a tuple of RGBA pixels. With `wrap` the
    window wraps around the sample's edges, so edge neighbourhoods count too."""
    if n < 1:
        raise ValueError("pattern size must be at least 1")
    px = im.convert("RGBA")
    w, h = px.size
    if min(w, h) < n and not wrap:
        raise ValueError("the sample is smaller than the pattern size")
    data = px.load()
    found: dict = {}
    order: list = []
    xs = range(w) if wrap else range(w - n + 1)
    ys = range(h) if wrap else range(h - n + 1)
    for y in ys:
        for x in xs:
            pat = tuple(tuple(data[(x + dx) % w, (y + dy) % h] for dx in range(n)) for dy in range(n))
            if pat not in found:
                found[pat] = 0
                order.append(pat)
            found[pat] += 1
    return order, [found[p] for p in order]


def _pattern_compat(patterns: list, n: int) -> list[list[set[int]]]:
    compat: list[list[set[int]]] = [[set() for _ in patterns] for _ in range(4)]
    for a, pa in enumerate(patterns):
        for b, pb in enumerate(patterns):
            if all(pa[r][1:] == pb[r][:n - 1] for r in range(n)):       # b east of a
                compat[1][a].add(b)
                compat[3][b].add(a)
            if pa[1:] == pb[:n - 1]:                                     # b south of a
                compat[2][a].add(b)
                compat[0][b].add(a)
    return compat


def synthesize(im: Image.Image, width: int, height: int, *, n: int = 3, seed: int = 0,
               periodic: bool = True, retries: int = 5,
               fixed: dict[tuple[int, int], tuple] | None = None) -> tuple[Image.Image, dict]:
    """A larger field locally like the sample: (picture, report).

    Every N x N neighbourhood of the output occurs in the sample; with
    `periodic` (the default) the output wraps, so it tiles by construction.
    `fixed` maps (x, y) to the RGBA colour that cell is pre-fixed to — only
    patterns starting with that colour may land there, and propagation fills
    the rest. The report carries the pattern count, the seed used and the
    attempts it took, so the field is reproducible from the recorded seed.
    Raises Contradiction in plain words when the sample admits no completion."""
    patterns, weights = patterns_of(im, n)
    compat = _pattern_compat(patterns, n)
    fixed_ids: dict[int, set[int]] = {}
    for (x, y), colour in (fixed or {}).items():
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError(f"fixed cell {x},{y} is outside a {width}x{height} grid")
        allowed = {i for i, p in enumerate(patterns) if p[0][0] == tuple(colour)}
        if not allowed:
            raise Contradiction(f"{NO_COMPLETION}: no pattern in the sample starts "
                                f"with the fixed colour at {x},{y}")
        fixed_ids[y * width + x] = allowed
    grid, used, attempts = solve(width, height, compat, weights, seed=seed,
                                 fixed=fixed_ids, periodic=periodic, retries=retries)
    out = Image.new("RGBA", (width, height))
    data = out.load()
    for y in range(height):
        for x in range(width):
            data[x, y] = patterns[grid[y][x]][0][0]
    return out, {"patterns": len(patterns), "seed": used, "attempts": attempts,
                 "width": width, "height": height, "pattern_size": n, "periodic": periodic}
