"""Rewrite-rule cleanup bricks + the marching-squares map step: authored
pattern-replacement rules over a tile-index grid, composed as bricks, and a
data-driven neighbourhood table dressing a region map for the TileSet
export. All fixtures are synthetic, made in the test."""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.catalog import bricks as bricks_mod
from depthdriver.imaging import marching, rewrite, wang, wfc
from tests.unit.test_filters_wang import cli  # the dd img runner helper


def grid(rows):
    return [[1 if ch == "#" else 0 for ch in row] for row in rows]


def show(g):
    return ["".join("#" if c else "." for c in row) for row in g]


class TestRuleData(unittest.TestCase):
    def test_rules_are_data_and_same_size_is_enforced(self):
        doc = {"schema": "dd.rewrite-rules/1", "symbols": {".": 0, "#": 1},
               "passes": [{"rules": [{"in": ["#."], "out": ["##"]}]}]}
        rules = rewrite.parse_rules(doc)
        out, report = rewrite.apply_rules([[1, 0]], rules, seed=1)
        self.assertEqual(out, [[1, 1]])
        self.assertEqual(report["changed"], 1)
        bad = {"symbols": {".": 0, "#": 1},
               "passes": [{"rules": [{"in": ["#."], "out": ["#"]}]}]}
        with self.assertRaisesRegex(ValueError, "same size"):
            rewrite.parse_rules(bad)

    def test_unknown_symbol_and_schema_refused_plainly(self):
        with self.assertRaisesRegex(ValueError, "no symbol"):
            rewrite.parse_rules({"symbols": {".": 0},
                                 "passes": [{"rules": [{"in": ["x"], "out": ["x"]}]}]})
        with self.assertRaisesRegex(ValueError, "unknown rule-set schema"):
            rewrite.parse_rules({"schema": "dd.nope/1", "symbols": {".": 0}, "passes": []})

    def test_wildcard_matches_anything_and_keeps_in_output(self):
        doc = {"symbols": {".": 0, "#": 1, "x": 7},
               "passes": [{"rules": [{"in": ["?."], "out": ["?#"]}]}]}
        out, _ = rewrite.apply_rules([[7, 0]], rewrite.parse_rules(doc), seed=1)
        self.assertEqual(out, [[7, 1]])  # the 7 survived under the output wildcard

    def test_probability_one_and_zero(self):
        doc = {"symbols": {".": 0, "#": 1},
               "passes": [{"rules": [{"in": ["."], "out": ["#"], "probability": 1.0}]}]}
        out, _ = rewrite.apply_rules([[0, 0]], rewrite.parse_rules(doc), seed=3)
        self.assertEqual(out, [[1, 1]])
        doc["passes"][0]["rules"][0]["probability"] = 0.0
        out, _ = rewrite.apply_rules([[0, 0]], rewrite.parse_rules(doc), seed=3)
        self.assertEqual(out, [[0, 0]])

    def test_symmetry_expansion(self):
        rule = {"in": ((None, 1, None), (0, None, None)), "out": ((None, None, None), (None, 1, None)),
                "probability": 1.0}
        self.assertEqual(len(rewrite.expand_rule(rule, "none")), 1)
        rotations = rewrite.expand_rule(rule, "rotations")
        self.assertEqual(len(rotations), 4)
        self.assertEqual(len(rewrite.expand_rule(rule, "all")), 8)  # reflections add distinct variants here
        corner = {"in": ((1, 1, None), (1, 0, None), (None, None, None)),
                  "out": ((None, None, None), (None, 1, None), (None, None, None)), "probability": 1.0}
        self.assertEqual(len(rewrite.expand_rule(corner, "all")), 4)  # an L-corner's reflections are its rotations

    def test_the_input_grid_is_not_changed(self):
        g = grid(["#.", ".."])
        rewrite.apply_brick(g, "layout-connect", seed=1)
        self.assertEqual(g, grid(["#.", ".."]))


class TestCleanupBricks(unittest.TestCase):
    def test_the_bricks_are_listed_by_the_registry(self):
        found = bricks_mod.list_bricks(Path("."))
        ids = {b["id"] for b in found["bricks"]}
        self.assertTrue({"layout-grow", "layout-retract", "layout-connect", "layout-smooth",
                         "layout-sprinkle", "layout-cleanup"} <= ids, ids)
        self.assertEqual(found["broken"], [])
        for row in found["bricks"]:
            if row["id"].startswith("layout-"):
                self.assertEqual(row["version"], "1.0.0")
                self.assertEqual(row["source"], "builtin")

    def test_retract_shortens_a_spur_to_its_block(self):
        g = grid(["###.....", "#######.", "###.....", "........"])
        out, report = rewrite.apply_brick(g, "layout-retract", seed=1)
        self.assertEqual(show(out), ["###.....", "###.....", "###.....", "........"])
        self.assertEqual(report["brick"], "layout-retract")

    def test_connect_joins_two_components(self):
        g = grid([".....", ".#.#.", "....."])
        out, _ = rewrite.apply_brick(g, "layout-connect", seed=1)
        self.assertEqual(show(out), [".....", ".###.", "....."])
        # and a vertical gap, by the same authored rule under rotation
        g = grid([".#.", "...", ".#."])
        out, _ = rewrite.apply_brick(g, "layout-connect", seed=1)
        self.assertEqual(show(out), [".#.", ".#.", ".#."])

    def test_grow_fills_a_pocket(self):
        g = grid([".....", "..#..", ".#.#.", "..#..", "....."])
        out, _ = rewrite.apply_brick(g, "layout-grow", seed=1)
        self.assertEqual(out[2][2], 1)

    def test_smooth_removes_lone_cells_and_fills_holes(self):
        g = grid(["###..", "#.#..", "###..", ".....", "..#..", "....."])
        out, _ = rewrite.apply_brick(g, "layout-smooth", seed=1)
        self.assertEqual(show(out), ["###..", "###..", "###..", ".....", ".....", "....."])

    def test_sprinkle_is_seed_reproducible_and_only_adds(self):
        g = grid([".........."] * 5 + [".....#...."] + [".........."] * 4)
        a, ra = rewrite.apply_brick(g, "layout-sprinkle", seed=7)
        b, _ = rewrite.apply_brick(g, "layout-sprinkle", seed=7)
        self.assertEqual(a, b)
        self.assertEqual(ra["seed"], 7)
        for y in range(10):
            for x in range(10):
                if g[y][x]:
                    self.assertEqual(a[y][x], 1)  # sprinkle never removes

    def test_example_chain_runs_the_recipe_over_a_wfc_layout(self):
        layout = wfc.layout_wang("wang-corner-16", 10, 8, seed=3)
        binary = [[1 if m else 0 for m in row] for row in layout["grid"]]
        out, report = rewrite.cleanup_layout(binary, seed=5)
        self.assertEqual(report["brick"], "layout-cleanup")
        self.assertEqual([p["brick"] for p in report["passes"]],
                         ["layout-connect", "layout-sprinkle", "layout-grow",
                          "layout-smooth", "layout-retract"])
        dressed = marching.dress_cells(out)
        self.assertEqual((len(dressed), len(dressed[0])), (8, 10))
        check = wfc.check_layout("wang-corner-16", dressed)
        self.assertTrue(check["ok"], check)


class TestBrickInclude(unittest.TestCase):
    def test_a_type_can_include_a_cleanup_brick(self):
        from depthdriver.config.load import load_game
        from tests.helpers import cleanup, fresh_game
        root = fresh_game()
        try:
            (root / "depthdriver" / "types" / "mapper.yaml").write_text(
                "schema: dd.type/1\nid: mapper\nlabel: Mapper\nsteps:\n"
                "- id: details\n  fields:\n  - {key: note, label: Note, kind: text}\n"
                "- include: layout-cleanup@1\n  as: tidy\n",
                encoding="utf-8")
            game = load_game(root)
            self.assertEqual(game.problems, [], game.problems)
            self.assertEqual(game.steps("mapper"), ["details", "tidy.cleanup"])
            self.assertEqual(game.step_spec("mapper", "tidy.cleanup")["brick"], "layout-cleanup@1.0.0")
        finally:
            cleanup(root)


class TestMarchingSquares(unittest.TestCase):
    def test_the_table_covers_all_16_neighbourhoods(self):
        self.assertEqual(len(marching.TABLE), 16)
        self.assertEqual(sorted(marching.TABLE), list(range(16)))
        for mask in range(16):
            points = [[mask & 1, (mask >> 1) & 1], [(mask >> 3) & 1, (mask >> 2) & 1]]
            self.assertEqual(marching.dress(points), [[mask]], mask)

    def test_the_table_is_expanded_from_the_authored_entries(self):
        self.assertEqual(len(marching.BASE_TABLE), 6)
        self.assertEqual(marching.expand_table(), marching.TABLE)
        with self.assertRaisesRegex(ValueError, "not that neighbourhood's corner mask"):
            marching.expand_table(base=((("TL",), 3),))

    def test_dressing_feeds_the_tileset_export(self):
        points = grid(["##..", "##..", ".##.", ".##."])
        dressed = marching.dress(points)
        self.assertEqual((len(dressed), len(dressed[0])), (3, 3))
        self.assertTrue(wfc.check_layout("wang-corner-16", dressed)["ok"])
        text = marching.tileset_for(dressed, "res://sheet.png", 32, "first", "second")
        self.assertIn('[gd_resource type="TileSet" format=3]', text)
        self.assertIn("terrain_set_0/mode = 1", text)  # wang-corner mode, from the wang export
        atlas, rows = wang.sheet(16, "wang-corner-16", (90, 120, 80), (140, 105, 60))
        self.assertEqual(len(rows), 16)

    def test_dress_cells_keeps_the_size(self):
        cells = grid(["#..", ".#.", "..#"])
        dressed = marching.dress_cells(cells)
        self.assertEqual((len(dressed), len(dressed[0])), (3, 3))

    def test_too_small_a_map_is_refused_plainly(self):
        with self.assertRaisesRegex(ValueError, "at least 2 rows"):
            marching.dress([[1]])


class TestToolsAndOps(unittest.TestCase):
    def test_dd_img_rewrite_and_marching(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "map.png"
            im = Image.new("RGB", (5, 3), (0, 0, 0))
            for x in (1, 3):
                im.putpixel((x, 1), (255, 255, 255))
            im.save(src)
            text, _ = cli("rewrite", str(src), "--brick", "layout-connect", "--seed", "2",
                          "--out", str(Path(tmp) / "clean.png"), "--json")
            res = json.loads(text)
            self.assertEqual(res["grid"][1], [0, 1, 1, 1, 0])
            text, _ = cli("marching", str(src), "--out", str(Path(tmp) / "dressed.png"), "--json")
            res = json.loads(text)
            self.assertEqual(res["kind"], "wang-corner-16")
            self.assertTrue(res["check"]["ok"])

    def test_a_refused_map_is_a_failed_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "dot.png"
            Image.new("RGB", (1, 1), (0, 0, 0)).save(src)
            text, err = cli("marching", str(src), "--json", expect=1)
            res = json.loads(text)
            self.assertFalse(res["ok"])
            self.assertIn("at least 2", res["message"])
            self.assertNotIn("Traceback", err)
            from unittest.mock import patch
            with patch("depthdriver.imaging.rewrite.apply_brick",
                       side_effect=ValueError("the brick cannot run on this map")):
                text, err = cli("rewrite", str(src), "--brick", "layout-connect", "--json", expect=1)
            res = json.loads(text)
            self.assertFalse(res["ok"])
            self.assertIn("cannot run", res["message"])
            self.assertNotIn("Traceback", err)

    def test_the_ops_are_registered(self):
        from depthdriver.ops.core import builtin_ops
        ops = builtin_ops()
        self.assertIn("layout-rules", ops)
        self.assertIn("marching-squares", ops)


if __name__ == "__main__":
    unittest.main()
