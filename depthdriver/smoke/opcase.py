"""Split out of smoke/cases.py (issue #961): the op cases — their scenarios and purposes, and the builder that derives a case from an op declaration."""
from __future__ import annotations

from pathlib import Path

from depthdriver import PKG_DIR
from depthdriver.smoke import fixtures, judgeid
from depthdriver.smoke.casecore import (SEED, Case, _file_hash, _hash)

# What each op case tests, in plain words — the fixtures carry the
# detail (fixtures.GRIDS, fixtures.PICTURES); these say what the
# planted material proves.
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
    "colour-lock": ("Two identical frames — a clear field with one solid colour block — "
                    "locked against the first frame as the reference: both frames come "
                    "back pixel for pixel as planted, every block pixel is matched, "
                    "and the reported shift is zero."),
    "crop": ("A 4x3 picture of twelve distinct colours, cropped to the declared 2x2 "
             "box at (1, 0): exactly those four cells come back, in order."),
    "diff": ("A 3x2 picture compared against a planted second picture differing in "
             "exactly one cell — red for yellow at (2, 1) — at tolerance zero: the "
             "report names that one changed pixel, its box, and the exact "
             "difference figures."),
    "flip": ("A 3x2 picture of six distinct colours flipped horizontally: every row "
             "comes back reversed, and nothing else changes."),
    "group": ("Two 2x2 pictures fitted into one review sheet at two columns on the "
              "sheet ground: both pictures sit whole in their cells, in order, at "
              "the sheet's gap spacing."),
    "info": ("A 4x2 picture — four red cells, two blue, one black, one clear: the "
             "description reports the size, the share of cells carrying any alpha, "
             "the content box, and the three colours with their exact shares of "
             "the drawn cells."),
    "key": ("A green plate picture with a red block, keyed on the plate colour by "
            "the simple keyer at zero tolerance with no soft edge: the plate goes "
            "fully clear, the block stays, and the clear and opaque counts are "
            "exact."),
    "montage": ("Two 2x2 pictures laid side by side with a one-pixel gap on the "
                 "montage ground: both pictures sit whole, in order, with the gap "
                 "between them and around them."),
    "ocr": ("The word HI planted as block letters at reading size, read as a single "
            "word with the word expected: the read text is HI, one word, a full "
            "match, rated ok."),
    "pad": ("A 2x2 picture padded one cell on the left and the top in blue: the "
            "planted cells sit at the new corner, and the grown bands are the "
            "declared colour."),
    "palette": ("A 4x4 picture in three colours with exact shares — half dark red, "
                "a quarter blue, a quarter green: the dominant-colours report "
                "names the three colours with those shares."),
    "plate": ("A green plate ring around a blue middle, repainted to magenta: the "
              "border-connected plate takes the new colour exactly, and the "
              "middle is untouched."),
    "rim": ("A solid block of a faint red tint — over the check's tint floor, under "
            "its leftover floor — on a clear field, read for red rim bleed: every "
            "rim pixel reads tinted, the interior reads the same, no strong "
            "leftover pixels remain, and the verdict is clean."),
    "sharpness": ("A 4x4 picture, left half black and right half white: the "
                  "sharpness measure is the exact Laplacian variance of that edge."),
    "snap-seq": ("Two identical 2x2 frames whose every pixel is already one of the "
                 "two declared palette colours, snapped as a loop: both frames "
                 "come back pixel for pixel, and no pixel flips."),
    "split": ("A 4x2 sheet of eight distinct colours split into two columns: the "
              "two 2x2 cells come back in order, each cell's colours exact."),
    "wfc-sample": ("A 4x4 checkerboard of two colours, sampled at 6x6 from the "
                   "recorded seed with 2x2 patterns: the sample is the "
                   "checkerboard continued, cell for cell."),
    "anim-qa": ("A strip of four identical frames — a clear field with one solid "
                "block — sliced and checked as an animation: the frames hold "
                "together, and the check reports ok over four frames."),
    "guide-check": ("A framed silhouette checked against a guide file that is the "
                    "planted picture itself: the overlap, the box agreement and "
                    "the centre agreement are all exact, and the check reports ok."),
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
    "colour-lock": ("This case proves the colour-lock op runs through the registry "
                    "and holds conforming frames exactly: locked against their own "
                    "reference, the frames come back pixel for pixel, with zero "
                    "measured shift and every block pixel matched."),
    "crop": ("This case proves the crop op returns exactly the declared box's "
             "cells through the registry — the window's position and size, not "
             "a plausible sub-picture."),
    "diff": ("This case proves the diff op's report through the registry: the one "
             "planted difference is the one reported change, with its box and "
             "figures exact."),
    "flip": ("This case proves the flip op mirrors the planted picture "
             "horizontally, cell for cell, through the registry."),
    "group": ("This case proves the group op composes its review sheet through "
              "the registry: both planted pictures fitted whole into their cells, "
              "in order, on the sheet ground."),
    "info": ("This case proves the info op describes the planted picture exactly "
             "through the registry — size, alpha share, content box and colour "
             "shares as planted."),
    "key": ("This case proves the key op's simple keyer through the registry: the "
            "declared plate colour goes fully clear at zero tolerance, the "
            "subject stays, and the counts are the planted ones."),
    "montage": ("This case proves the montage op lays the planted pictures side "
                "by side through the registry, at the declared gap, whole and "
                "in order."),
    "ocr": ("This case proves the ocr op runs through the registry and reads the "
            "planted word: the text, the word count and the match are the "
            "planted ones, and the read rates ok. (The case runs where "
            "tesseract is installed.)"),
    "pad": ("This case proves the pad op grows the canvas by the declared amounts "
            "in the declared colour through the registry, the planted picture "
            "unmoved inside it."),
    "palette": ("This case proves the palette op reports the planted picture's "
                "dominant colours through the registry, with the exact shares "
                "the planting deals."),
    "plate": ("This case proves the plate op repaints exactly the "
              "border-connected plate through the registry, to the declared "
              "colour, and leaves the middle alone."),
    "rim": ("This case proves the rim op measures a tinted cut-out through the "
            "registry: the rim and interior tint shares read as planted, no "
            "leftover is reported, and the verdict is clean."),
    "sharpness": ("This case proves the sharpness op runs through the registry "
                  "and measures the planted edge: the reported variance is the "
                  "edge's exact figure. (The case runs where OpenCV is "
                  "installed.)"),
    "snap-seq": ("This case proves the snap-seq op holds a conforming sequence "
                 "exactly through the registry: frames already on the declared "
                 "palette come back pixel for pixel, with no flips for the "
                 "hysteresis to answer for."),
    "split": ("This case proves the split op cuts the planted sheet into its "
              "declared cells through the registry, in order, colours exact."),
    "wfc-sample": ("This case proves the wfc-sample op generates from the "
                   "planted sample through the registry: from the recorded "
                   "seed, the checkerboard continues exactly, and the run's "
                   "facts are the declared ones."),
    "anim-qa": ("This case proves the anim-qa op's registry path: the wrapper "
                "slices the planted strip and the animation check reports the "
                "four identical frames ok — the path the anim judge, which "
                "calls the imaging module directly, never proves."),
    "guide-check": ("This case proves the guide-check op's registry path: the "
                    "wrapper loads the declared guide file and the check "
                    "reports exact agreement — the path the guide judge, which "
                    "calls the imaging module directly, never proves."),
}


def _op_case(decl: dict) -> Case:
    """One declared op case: a programmatic op run on planted material —
    a grid, judged by exact grid equality (verdicts.judge_grid), or a
    picture fixture (issue #1078), judged by exact outcome equality
    (verdicts.judge_op). The op is looked up in the registry — a
    declaration naming no op, or a layout-rules declaration naming no
    brick, is refused here in plain words rather than failing obscurely
    at run time."""
    from depthdriver.catalog import bricks as bricks_mod
    from depthdriver.ops.core import builtin_ops

    op_id = str(decl["op"])
    op = builtin_ops().get(op_id)
    if op is None:
        raise ValueError(f"smoke op case: no op called {op_id!r} in the registry")
    brick_id = str(decl["brick"]) if decl.get("brick") else None
    seed = int(decl.get("seed") or SEED)
    brick_part = None
    judge_key = "grid"
    run = None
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
    elif decl.get("fixture"):
        fixture_name = str(decl["fixture"])
        fixture = fixtures.picture_fixture(fixture_name)
        settings = dict(decl.get("settings") or {})
        # A path setting names planted material with an @marker — the
        # fixture's own picture (@planted) or one of its auxiliary
        # pictures (@other for the diff case). A marker naming nothing
        # the fixture plants is refused here, not at run time.
        aux = {k for k, v in fixture.items()
               if k not in ("planted", "frames", "expect", "scale")
               and isinstance(v, tuple)}
        for value in settings.values():
            if isinstance(value, str) and value.startswith("@"):
                name = value[1:]
                if name != "planted" and name not in aux:
                    raise ValueError(
                        f"smoke op case: the {op_id} case's settings name "
                        f"@{name}, but fixture {fixture_name!r} plants no "
                        f"picture under that name")
        label = f"{op.label} (op)"
        case_id = f"op:{op_id}"
        scenario = _OP_SCENARIO.get(op_id, "")
        if not scenario:
            raise ValueError(
                f"smoke op case: the {op_id} case has no scenario written "
                f"(_OP_SCENARIO in opcase.py) — a case whose scenario is "
                f"blank proves nothing a reader can check")
        run = {"op": op_id, "brick": None, "fixture": fixture_name,
               "settings": settings,
               "planted": {k: v for k, v in fixture.items() if k != "expect"},
               "expect": fixture["expect"]}
        judge_key = "op"
    else:
        raise ValueError(f"smoke op case: the op-case footing covers layout-rules, "
                         f"marching-squares and the picture fixtures, not {op_id!r} "
                         f"— a case for another op needs its planted material "
                         f"and judge settled first")
    if run is None:
        planted, expect = fixtures.grid_fixture(str(decl["grid"]))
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
               "op": op_part, "brick": brick_part, "run": run,
               "judge": judgeid.part(judge_key)}
    return Case(id=case_id, kind="op", label=label, workflows=(), models=(),
                judge=judge_key, color=False, run=run,
                skip=(str(decl["skip"]) if decl.get("skip") else None),
                fingerprint=_hash(payload), parts=payload, scenario=scenario,
                purpose=_OP_PURPOSE.get(brick_id or op_id) or op.about or "")
