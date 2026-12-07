"""Rewrite-rule cleanup passes over a tile-index grid, MarkovJunior-style.

Idioms adapted from MarkovJunior by Maxim Gumin
(https://github.com/mxgmn/MarkovJunior), MIT License, Copyright (c) 2022
Maxim Gumin — see `_NOTICE`. This is not a port of its C# interpreter: it is
a small DepthDriver engine for one part of the idiom — same-size pattern
replacement rules over a 2D grid, authored as data, composed in sequence —
plus the cleanup vocabulary the thank-you-repos audit (2026-12-06, §3)
picked out: grow, retract dead ends, connect components, smooth, and a
probability sprinkle, sequenced the way the reference recipe sequences
them (layout -> connectivity pass -> extra loops -> dead-end retraction).

Rules are data, never hardcoded passes. A rule set is a YAML document
(schema `dd.rewrite-rules/1`):

    symbols: {".": 0, "#": 1}      # pattern characters -> grid symbols
    passes:
    - mode: all                    # all: every match; one: one match, picked by the seed
      repeats: 1                   # run this pass this many times in a row
      probability: 1.0             # default chance a match is applied
      symmetry: rotations          # none | rotations | all (rotations + reflections)
      rules:
      - in:  ["?0?", "?0#", "?0?"] # rows of pattern characters; ? matches anything
        out: ["???", "?1?", "???"] # ? in the output keeps the cell as it was
        probability: 0.5           # optional per-rule override

A brick (docs/design/bricks.md) carries its rule set next to its
`brick.yaml` in a `rules:` file, so the shipped cleanup bricks under
`bricks/` are authored definitions in the brick system's own format —
versioned, includable via `include:`, listed by the brick list tooling —
and this module is the pipeline-op code those bricks declare in
`requires.ops` (bricks are data; code lives in ops, per bricks.md §1.1).
A pass in one rule set may also name another brick (`{brick: layout-grow}`),
which is how the worked example chain (`layout-cleanup`) composes the
vocabulary into the reference recipe shape.

Symmetry: a rule set declares its expansion under `symmetry:` — `rotations`
(the four rotations) or `all` (rotations and reflections, the full square
symmetry group) — and the engine expands each authored rule into its
distinct variants before running. That declaration is a DepthDriver
addition in the rule-set file: the brick file format itself
(`dd.bricks/1`, bricks.md §1.2) has no symmetry field, so symmetry lives
with the rules it expands, not in the brick record.

Everything is deterministic per recorded seed: the seeded random source
drives `one`-mode picks and every probability roll, in scan order, so the
same grid, rule sets and seed always give the same result — the seed
conventions of `imaging.wfc`.
"""
from __future__ import annotations

import random
from pathlib import Path

from depthdriver import yamlio

_NOTICE = ("Rewrite-rule idioms adapted from MarkovJunior by Maxim Gumin "
           "(https://github.com/mxgmn/MarkovJunior), MIT License, Copyright (c) 2022 Maxim Gumin. "
           "Permission is hereby granted, free of charge, to any person obtaining a copy of this "
           "software and associated documentation files (the \"Software\"), to deal in the Software "
           "without restriction, subject to the conditions of the MIT License. The interpreter is "
           "not ported and no model files are copied: the rule sets here are DepthDriver's own, "
           "authored from the idioms.")

SCHEMA = "dd.rewrite-rules/1"
WILDCARD = "?"
SYMMETRIES = ("none", "rotations", "all")

Grid = list[list[int]]


# ------------------------------------------------------------------ rule data

def _pattern(rows, symbols: dict, *, is_out: bool) -> tuple:
    """One pattern as a tuple of rows of symbols; `?` is None (any / keep)."""
    if not isinstance(rows, (list, tuple)) or not rows or not all(isinstance(r, str) for r in rows):
        raise ValueError("a rule pattern is a list of text rows, for example ['?0?', '?0#', '?0?']")
    width = len(rows[0])
    if width == 0 or any(len(r) != width for r in rows):
        raise ValueError("a rule pattern's rows must all be the same, non-zero length")
    out = []
    for row in rows:
        line = []
        for ch in row:
            if ch == WILDCARD:
                line.append(None)
            elif ch in symbols:
                line.append(symbols[ch])
            else:
                raise ValueError(f"pattern character {ch!r} has no symbol in this rule set's symbols table")
        out.append(tuple(line))
    return tuple(out)


def parse_rules(doc: object) -> dict:
    """Validate one rule-set document and return it normalized:
    {id, symbols, passes: [{mode, repeats, probability, symmetry, rules:
    [{in, out, probability}]}]} with patterns as symbol tuples."""
    if not isinstance(doc, dict):
        raise ValueError("a rule set must be a mapping with schema dd.rewrite-rules/1")
    if doc.get("schema") not in (None, SCHEMA):
        raise ValueError(f"unknown rule-set schema {doc.get('schema')!r} (want {SCHEMA})")
    symbols = doc.get("symbols")
    if not isinstance(symbols, dict) or not symbols:
        raise ValueError("a rule set names its pattern characters in a symbols table, "
                         "for example {'.': 0, '#': 1}")
    symbols = {str(k): v for k, v in symbols.items()}
    if WILDCARD in symbols:
        raise ValueError(f"{WILDCARD!r} is reserved: it matches anything in a pattern and keeps the cell in an output")
    passes = []
    for raw in doc.get("passes") or []:
        if not isinstance(raw, dict):
            raise ValueError("each pass of a rule set is a mapping")
        if "brick" in raw:
            passes.append({"brick": str(raw["brick"])})
            continue
        mode = raw.get("mode", "all")
        if mode not in ("all", "one"):
            raise ValueError(f"a pass mode is 'all' or 'one', not {mode!r}")
        symmetry = raw.get("symmetry", "none")
        if symmetry not in SYMMETRIES:
            raise ValueError(f"a pass symmetry is one of: {', '.join(SYMMETRIES)} — not {symmetry!r}")
        rules = []
        for rule in raw.get("rules") or []:
            if not isinstance(rule, dict) or "in" not in rule or "out" not in rule:
                raise ValueError("each rule is a mapping with in: and out: patterns")
            pin = _pattern(rule["in"], symbols, is_out=False)
            pout = _pattern(rule["out"], symbols, is_out=True)
            if len(pin) != len(pout) or len(pin[0]) != len(pout[0]):
                raise ValueError("a rule's in: and out: patterns must be the same size "
                                 "(rewrite rules replace a pattern with one of the same size)")
            prob = rule.get("probability", raw.get("probability", 1.0))
            if not isinstance(prob, (int, float)) or not 0.0 <= float(prob) <= 1.0:
                raise ValueError("a rule probability is a number from 0 to 1")
            rules.append({"in": pin, "out": pout, "probability": float(prob)})
        if not rules:
            raise ValueError("a pass needs at least one rule (or names another brick)")
        repeats = raw.get("repeats", 1)
        if not isinstance(repeats, int) or repeats < 1:
            raise ValueError("a pass repeats is a whole number of at least 1")
        passes.append({"mode": mode, "repeats": repeats, "symmetry": symmetry, "rules": rules})
    if not passes:
        raise ValueError("a rule set needs at least one pass")
    return {"id": doc.get("id"), "symbols": symbols, "passes": passes}


def load_rules(path: str | Path) -> dict:
    """Load and validate one rule-set file from disk."""
    return parse_rules(yamlio.load(Path(path)))


# ------------------------------------------------------------------ symmetry

def _rotate(pattern: tuple) -> tuple:
    """A pattern turned 90 degrees clockwise."""
    return tuple(tuple(pattern[len(pattern) - 1 - x][y] for x in range(len(pattern)))
                 for y in range(len(pattern[0])))


def _reflect(pattern: tuple) -> tuple:
    """A pattern mirrored left-right."""
    return tuple(tuple(reversed(row)) for row in pattern)


def expand_rule(rule: dict, symmetry: str) -> list[dict]:
    """A rule under its declared symmetry: the distinct variants of the
    (in, out) pair under rotations, or rotations and reflections. The
    authored rule is always the first variant."""
    variants: list[dict] = []
    seen: set = set()

    def add(pin, pout):
        if (pin, pout) not in seen:
            seen.add((pin, pout))
            variants.append({"in": pin, "out": pout, "probability": rule["probability"]})

    add(rule["in"], rule["out"])
    if symmetry in ("rotations", "all"):
        pin, pout = rule["in"], rule["out"]
        for _ in range(3):
            pin, pout = _rotate(pin), _rotate(pout)
            add(pin, pout)
        if symmetry == "all":
            pin, pout = _reflect(rule["in"]), _reflect(rule["out"])
            add(pin, pout)
            for _ in range(3):
                pin, pout = _rotate(pin), _rotate(pout)
                add(pin, pout)
    return variants


# ------------------------------------------------------------------ the engine

def _check_grid(grid) -> Grid:
    if not isinstance(grid, (list, tuple)) or not grid or not grid[0]:
        raise ValueError("a grid is a non-empty list of rows of tile indexes")
    width = len(grid[0])
    if any(len(row) != width for row in grid):
        raise ValueError("every row of a grid is the same length")
    return [list(row) for row in grid]


def _matches(grid: Grid, pattern: tuple, x: int, y: int) -> bool:
    for dy, row in enumerate(pattern):
        for dx, want in enumerate(row):
            if want is not None and grid[y + dy][x + dx] != want:
                return False
    return True


def _apply(grid: Grid, rule: dict, x: int, y: int, written: set) -> int:
    """Write one rule's output at (x, y); `?` keeps the cell. Returns cells changed."""
    changed = 0
    for dy, row in enumerate(rule["out"]):
        for dx, value in enumerate(row):
            if value is None:
                continue
            cell = (x + dx, y + dy)
            if grid[cell[1]][cell[0]] != value:
                grid[cell[1]][cell[0]] = value
                changed += 1
            written.add(cell)
    return changed


def _run_pass(grid: Grid, variants: list[dict], mode: str, rng: random.Random) -> int:
    height, width = len(grid), len(grid[0])
    if mode == "one":
        found = []
        for rule in variants:
            ph, pw = len(rule["in"]), len(rule["in"][0])
            for y in range(height - ph + 1):
                for x in range(width - pw + 1):
                    if _matches(grid, rule["in"], x, y):
                        found.append((rule, x, y))
        if not found:
            return 0
        rule, x, y = rng.choice(found)
        if rng.random() >= rule["probability"]:
            return 0
        return _apply(grid, rule, x, y, set())
    changed = 0
    written: set = set()
    for rule in variants:
        ph, pw = len(rule["in"]), len(rule["in"][0])
        for y in range(height - ph + 1):
            for x in range(width - pw + 1):
                cells = {(x + dx, y + dy) for dy in range(ph) for dx in range(pw)}
                if cells & written:
                    continue  # one pass never rewrites a cell it already wrote
                if not _matches(grid, rule["in"], x, y):
                    continue
                if rng.random() >= rule["probability"]:
                    written |= cells
                    continue
                changed += _apply(grid, rule, x, y, written)
    return changed


def apply_rules(grid, ruleset: dict, *, seed: int = 0, game_root=None, _rng=None) -> tuple[Grid, dict]:
    """Run one parsed rule set over a grid. Returns (new grid, report).

    The input grid is not changed. The report counts the cells each pass
    changed, so a pass that did nothing says so. Passes that name another
    brick run that brick's rule set at that point in the sequence, with the
    same seeded random source, so a composed chain is reproducible from
    the one recorded seed."""
    out = _check_grid(grid)
    rng = _rng if _rng is not None else random.Random(int(seed))
    report = {"seed": int(seed), "passes": []}
    for entry in ruleset["passes"]:
        if "brick" in entry:
            sub_grid, sub = apply_brick(out, entry["brick"], seed=int(seed), game_root=game_root, _rng=rng)
            out = sub_grid
            report["passes"].append({"brick": entry["brick"], "changed": sub["changed"]})
            continue
        variants: list[dict] = []
        for rule in entry["rules"]:
            variants.extend(expand_rule(rule, entry["symmetry"]))
        changed = 0
        for _ in range(entry["repeats"]):
            changed += _run_pass(out, variants, entry["mode"], rng)
        report["passes"].append({"mode": entry["mode"], "symmetry": entry["symmetry"],
                                 "repeats": entry["repeats"], "rules": len(variants), "changed": changed})
    report["changed"] = sum(p["changed"] for p in report["passes"])
    return out, report


# ------------------------------------------------------------------ bricks

def brick_rules(brick_id: str, game_root=None) -> tuple[dict, dict]:
    """The rule set a shipped brick carries: (brick document, parsed rules).

    The brick is found through the brick registry (the game's own bricks
    first, then the in-repo ones), and its `rules:` file — named in the
    brick file, defaulting to `rules.yaml` beside it — is loaded as data."""
    from depthdriver.catalog import bricks as bricks_mod

    brick = bricks_mod.resolve_brick(game_root or Path("."), brick_id)
    name = brick.get("rules") or "rules.yaml"
    path = Path(brick["_dir"]) / str(name)
    if not path.is_file():
        raise ValueError(f"brick {brick_id!r} names rules file {name!r}, which is not beside its brick.yaml")
    return brick, load_rules(path)


def apply_brick(grid, brick_id: str, *, seed: int = 0, game_root=None, _rng=None) -> tuple[Grid, dict]:
    """Run one brick's rule set over a grid: (new grid, report with the
    brick's id and version, the seed, and the cells changed)."""
    brick, ruleset = brick_rules(brick_id, game_root)
    # a composed chain shares one seeded source across all of its bricks
    out, report = apply_rules(grid, ruleset, seed=seed, game_root=game_root, _rng=_rng)
    report.update({"brick": brick.get("id"), "version": brick.get("version")})
    return out, report


def cleanup_layout(grid, *, seed: int = 0, game_root=None) -> tuple[Grid, dict]:
    """The worked example chain: the `layout-cleanup` brick, which composes
    the cleanup vocabulary in the reference recipe's shape over a layout
    grid (connectivity, extra loops, growth, smoothing, dead-end
    retraction). Returns (new grid, report)."""
    return apply_brick(grid, "layout-cleanup", seed=seed, game_root=game_root)


# ------------------------------------------------------------------ picture <-> grid

def grid_from_picture(im, filled=(255, 255, 255)) -> Grid:
    """A painted region map as a binary grid: 1 where a pixel is the filled
    colour, 0 elsewhere. The picture is read at its own size, one cell per
    pixel — paint the region map at layout size."""
    px = im.convert("RGB")
    data = px.load()
    return [[1 if data[x, y] == tuple(filled) else 0 for x in range(px.width)] for y in range(px.height)]


def grid_to_picture(grid, first=(70, 70, 70), second=(230, 230, 230), cell: int = 1):
    """A binary grid as a picture: symbol 1 in the second colour, anything
    else in the first, each cell `cell` px square."""
    from PIL import Image

    grid = _check_grid(grid)
    out = Image.new("RGB", (len(grid[0]) * cell, len(grid) * cell), tuple(first))
    data = out.load()
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            if value == 1:
                for dy in range(cell):
                    for dx in range(cell):
                        data[x * cell + dx, y * cell + dy] = tuple(second)
    return out
