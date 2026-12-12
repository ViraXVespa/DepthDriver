"""Split out of smoke/cases.py (issue #961): the op cases — their scenarios and purposes, and the builder that derives a case from an op declaration."""
from __future__ import annotations

from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.smoke import fixtures, judgeid
from depthdriver.smoke.casecore import (SEED, Case, _file_hash, _hash)

# What each op case tests, in plain words — the grid fixtures carry the
# detail (fixtures.GRIDS); these say what the planted grid proves.
_OP_SCENARIO = {
    "layout-connect": ("A layout grid with one-cell gaps between filled cells — vertical, "
                       "horizontal and diagonal. The gaps are bridged, and nothing else "
                       "in the grid changes."),
    "layout-grow": ("A layout grid where one empty cell has three filled neighbours and "
                    "another a filled opposite pair: those two fill. Cells with two "
                    "adjacent or one filled neighbour stay empty, and a solid block is "
                    "untouched."),
    "layout-retract": ("A layout with a solid body and one-cell-wide spurs pointing "
                       "east, north and south: the spurs retract tip-first and the body "
                       "is untouched."),
    "layout-smooth": ("A layout with a lone cell, a one-cell hole, a notch and a tip: "
                      "the lone cell and the tip are removed, the hole and the notch "
                      "are filled, and nothing else changes."),
    "layout-sprinkle": ("A layout with isolated filled cells, run from the recorded seed: "
                        "two new cells land beside a planted cell and one lands alone in "
                        "open field, exactly as the seed deals them, and the rest of "
                        "the field stays empty."),
    "layout-cleanup": ("One planted layout run through the whole cleanup recipe — "
                       "connect, sprinkle, grow, smooth, retract in sequence under one "
                       "shared seed. Every stage changes the grid: connect bridges a "
                       "gap, sprinkle's fills give grow two cells no earlier stage "
                       "could take, smooth squares the connected column and marches "
                       "its notch fills along the spur's flanks, and retract prunes "
                       "the dead ends left behind, the spur's tip among them."),
    "marching-squares": ("A point grid whose sixteen 2x2 neighbourhoods are exactly the "
                         "sixteen marching-squares masks, each once: every tile comes "
                         "back as the mask of its corners, and the wang TileSet file "
                         "is written."),
}

# What each op case proves, in plain words — by brick id, or by op id
# for the brickless case. (The op's `about` described the op for all
# its brick cases alike; each brick's case proves its own brick's
# distinctive behaviour, which is the statement its reviewer needs.)
_OP_PURPOSE = {
    "layout-connect": ("This case proves the connect brick bridges one-cell gaps — "
                       "vertical, horizontal and diagonal — in the planted layout, "
                       "and changes nothing else in the grid."),
    "layout-grow": ("This case proves the grow brick fills exactly the cells its "
                    "neighbour rules name — the cell with three filled neighbours "
                    "and the one with a filled opposite pair — and leaves every "
                    "other cell as planted."),
    "layout-retract": ("This case proves the retract brick prunes one-cell-wide "
                       "spurs tip-first — east, north and south — and leaves the "
                       "solid body they pointed from untouched."),
    "layout-smooth": ("This case proves the smooth brick removes the lone cell "
                      "and the tip, fills the one-cell hole and the notch, and "
                      "changes nothing else in the planted layout."),
    "layout-sprinkle": ("This case proves the sprinkle brick deals exactly the "
                        "cells the recorded seed deals — two beside a planted "
                        "cell, one alone in open field — and leaves the rest of "
                        "the field empty."),
    "layout-cleanup": ("This case proves the cleanup recipe's stages each do work "
                       "in sequence under one shared seed — connect, sprinkle, "
                       "grow, smooth, retract — the pass-through failure a "
                       "single-brick case cannot see, where one stage silently "
                       "hands the next an unchanged grid."),
    "marching-squares": ("This case proves the marching-squares dressing reads "
                         "every one of the sixteen 2x2 neighbourhoods in the "
                         "planted point grid back as its own mask, each once, "
                         "and writes the wang TileSet file."),
}


def _op_case(decl: dict) -> Case:
    """One declared op case: a programmatic op run on a planted grid and
    judged by exact grid equality (verdicts.judge_grid). The op is looked
    up in the registry — a declaration naming no op, or a layout-rules
    declaration naming no brick, is refused here in plain words rather
    than failing obscurely at run time."""
    from depthdriver.catalog import bricks as bricks_mod
    from depthdriver.ops.core import builtin_ops

    op_id = str(decl["op"])
    op = builtin_ops().get(op_id)
    if op is None:
        raise ValueError(f"smoke op case: no op called {op_id!r} in the registry")
    brick_id = str(decl["brick"]) if decl.get("brick") else None
    seed = int(decl.get("seed") or SEED)
    planted, expect = fixtures.grid_fixture(str(decl["grid"]))
    brick_part = None
    if op_id == "layout-rules":
        if not brick_id:
            raise ValueError("smoke op case: a layout-rules case names the brick it runs "
                             "(brick: in smoke.yaml)")
        # The in-repo brick the case tests: resolved with a root that has
        # no game bricks of its own, so the shipped brick is the one found
        # wherever derivation runs — the brick-file analog of the action
        # cases' template hashes.
        doc = bricks_mod.resolve_brick(PKG_DIR, brick_id)
        rules_name = str(doc.get("rules") or "rules.yaml")
        brick_part = {"id": brick_id, "version": doc.get("version"),
                      "brick_file": _file_hash(Path(str(doc["_path"]))),
                      "rules_file": _file_hash(Path(str(doc["_dir"])) / rules_name)}
        label = f"{doc.get('label', brick_id)} (layout brick, via the layout-rules op)"
        settings = {"brick": brick_id, "seed": seed, "cell": 16}
        case_id = f"op:{op_id}@{brick_id}"
        scenario = _OP_SCENARIO.get(brick_id, "")
    elif op_id == "marching-squares":
        label = f"{op.label} (op)"
        settings = {"second_color": "#e6e6e6", "size": 32}
        case_id = f"op:{op_id}"
        scenario = _OP_SCENARIO.get(op_id, "")
    else:
        raise ValueError(f"smoke op case: the op-case footing covers layout-rules and "
                         f"marching-squares, not {op_id!r} — a case for another op "
                         "needs its planted material and judge settled first")
    run = {"op": op_id, "brick": brick_id, "grid": str(decl["grid"]), "seed": seed,
           "settings": settings, "planted": planted, "expect": expect}
    # The op's registry row, fingerprinted by the parts that change what a
    # run does — a setting's name, kind, default and choices, the workflow
    # and action rows' idiom; the label and help prose are display and stay
    # out. The skip stays out too, the other kinds' rule (issue #339).
    op_part = {"id": op.id,
               "params": [{"name": p.name, "kind": p.kind, "default": p.default,
                           "choices": list(p.choices)} for p in op.params]}
    payload = {"decl": {k: v for k, v in decl.items() if k != "skip"},
               "op": op_part, "brick": brick_part, "run": run, "judge": judgeid.part("grid")}
    return Case(id=case_id, kind="op", label=label, workflows=(), models=(),
                judge="grid", color=False, run=run,
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload, scenario=scenario,
                purpose=_OP_PURPOSE.get(brick_id or op_id) or op.about or "")
