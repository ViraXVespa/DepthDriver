"""Exhaustive seam proof: synthetic sets that tile perfectly pass; a set with
a broken edge fails with the failure at the seams; a set with a damaged
interior fails as an interior failure, not a seam one. All fixtures are
synthetic, made in the test."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.imaging import seamproof, wang
from tests.unit.test_filters_wang import cli  # the dd img runner helper

FIRST, SECOND = (90, 120, 80), (140, 105, 60)
SIZE = 8


def make_tiles(kind, size=SIZE, first=FIRST, second=SECOND):
    return {m: wang.tile(size, kind, m, first, second) for m in wang.masks(kind)}


def mutate(tiles, mask, xy, colour=(255, 0, 0, 255)):
    im = tiles[mask].copy()
    im.putpixel(xy, colour)
    tiles[mask] = im
    return tiles


class TestPerfectSetsPass(unittest.TestCase):
    def test_every_kind_passes(self):
        for kind in wang.KINDS:
            res = seamproof.prove_tiles(kind, make_tiles(kind), FIRST, SECOND)
            self.assertTrue(res["ok"], (kind, res["message"]))
            self.assertFalse(res["fail"])
            self.assertEqual(res["seam_errors"], 0)
            self.assertEqual(res["interior_errors"], 0)
            self.assertTrue(res["plateau"]["ok"])

    def test_checked_counts_every_admitted_neighbourhood(self):
        # the enumeration is the proof: singles + east pairs + south pairs + 2x2 blocks
        for kind in wang.KINDS:
            cases = seamproof.neighbourhoods(kind, wang.masks(kind))
            res = seamproof.prove_tiles(kind, make_tiles(kind), FIRST, SECOND)
            self.assertEqual(res["checked"], sum(len(v) for v in cases.values()), kind)
            self.assertEqual(res["shapes"]["2x2 block"]["neighbourhoods"], len(cases["2x2 block"]))
        corner = seamproof.neighbourhoods("wang-corner-16", wang.masks("wang-corner-16"))
        self.assertEqual(len(corner["2x2 block"]), 512)   # every 3x3 corner lattice
        self.assertEqual(len(corner["east pair"]), 64)

    def test_textured_materials_pass(self):
        rng = np.random.default_rng(7)
        tex = [Image.fromarray(rng.integers(0, 255, (16, 16, 4), dtype=np.uint8), "RGBA")
               for _ in range(2)]
        tiles = {m: wang.tile(SIZE, "blob-47", m, tex[0], tex[1]) for m in wang.masks("blob-47")}
        res = seamproof.prove_tiles("blob-47", tiles, tex[0], tex[1])
        self.assertTrue(res["ok"], res["message"])

    def test_global_render_matches_no_tile_code_path(self):
        # the global render of a whole neighbourhood, painted from global
        # coordinates, equals the tiles pasted together — for a perfect set
        grid = [[5, 10], [3, 12]]
        expected = seamproof.global_render("wang-corner-16", grid, SIZE, FIRST, SECOND)
        tiles = make_tiles("wang-corner-16")
        assembled = Image.new("RGBA", (2 * SIZE, 2 * SIZE))
        for y, row in enumerate(grid):
            for x, m in enumerate(row):
                assembled.paste(tiles[m], (x * SIZE, y * SIZE))
        self.assertEqual(expected.tobytes(), assembled.tobytes())

    def test_sheet_proof(self):
        atlas, _rows = wang.sheet(SIZE, "wang-edge-16", FIRST, SECOND)
        res = seamproof.prove_sheet(atlas, "wang-edge-16", SIZE, FIRST, SECOND)
        self.assertTrue(res["ok"], res["message"])


class TestBrokenSetsFailWhereTheyBreak(unittest.TestCase):
    def test_broken_edge_fails_at_the_seams(self):
        tiles = make_tiles("wang-corner-16")
        mutate(tiles, 5, (SIZE - 1, 3))          # right edge of tile 5
        mutate(tiles, 5, (SIZE - 1, 4))
        res = seamproof.prove_tiles("wang-corner-16", tiles, FIRST, SECOND)
        self.assertFalse(res["ok"])
        self.assertTrue(res["fail"])
        self.assertGreater(res["seam_errors"], 0)
        self.assertEqual(res["interior_errors"], 0)
        self.assertIn("at tile seams", res["message"])
        self.assertIn("global render", " ".join(res["failures"]))

    def test_broken_corner_fails_at_the_seams(self):
        tiles = make_tiles("blob-47")
        mutate(tiles, 255 if 255 in tiles else wang.masks("blob-47")[-1], (0, 0))
        res = seamproof.prove_tiles("blob-47", tiles, FIRST, SECOND)
        self.assertFalse(res["ok"])
        self.assertGreater(res["seam_errors"], 0)
        self.assertEqual(res["interior_errors"], 0)

    def test_damaged_interior_is_reported_as_interior_not_seam(self):
        tiles = make_tiles("wang-corner-16")
        mutate(tiles, 5, (3, 3))                  # well inside tile 5
        res = seamproof.prove_tiles("wang-corner-16", tiles, FIRST, SECOND)
        self.assertFalse(res["ok"])
        self.assertGreater(res["interior_errors"], 0)
        self.assertEqual(res["seam_errors"], 0)
        self.assertIn("inside tiles", res["message"])
        self.assertIn("none at the seams", res["message"])

    def test_missing_tile_fails_in_plain_words(self):
        tiles = make_tiles("wang-edge-16")
        del tiles[7]
        res = seamproof.prove_tiles("wang-edge-16", tiles, FIRST, SECOND)
        self.assertFalse(res["ok"])
        self.assertIn("missing", res["message"])
        self.assertIn("7", res["message"])

class TestPlateauProperty(unittest.TestCase):
    def test_perfect_sets_hold_the_plateau_property(self):
        for kind in ("wang-corner-16", "wang-edge-16", "blob-47"):
            plateau = seamproof.plateau_check(kind, make_tiles(kind))
            self.assertTrue(plateau["ok"], (kind, plateau["failures"]))
            self.assertGreater(plateau["checked"], 0)

    def test_an_edge_that_depends_on_more_than_its_corners_fails(self):
        tiles = make_tiles("wang-corner-16")
        # tiles 0 and 2 share their left corners (TL 0, BL 0): repainting
        # tile 2's left edge line must break the plateau property for the
        # left-edge group with signature (0, 0), which also holds tile 0.
        arr = np.array(tiles[2])
        arr[:, 0] = (255, 0, 0, 255)
        tiles[2] = Image.fromarray(arr, "RGBA")
        plateau = seamproof.plateau_check("wang-corner-16", tiles)
        self.assertFalse(plateau["ok"])
        joined = " ".join(plateau["failures"])
        self.assertIn("left edges of tiles 0 and 2", joined)
        self.assertIn("only on its two corners", joined)


class TestCommand(unittest.TestCase):
    def test_seam_proof_command_passes_a_good_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            atlas, _rows = wang.sheet(SIZE, "wang-corner-16", FIRST, SECOND)
            src = Path(d) / "sheet.png"
            atlas.save(src)
            text, _ = cli("seam-proof", str(src), "--kind", "wang-corner-16", "--size", str(SIZE), "--json")
            out = json.loads(text)
            self.assertTrue(out["ok"])
            self.assertEqual(out["checked"], 656)

    def test_seam_proof_command_fails_a_broken_sheet(self):
        with tempfile.TemporaryDirectory() as d:
            atlas, _rows = wang.sheet(SIZE, "wang-corner-16", FIRST, SECOND)
            atlas.putpixel((SIZE - 1, 3), (255, 0, 0, 255))   # tile 0's right edge
            src = Path(d) / "sheet.png"
            atlas.save(src)
            import io
            from contextlib import redirect_stderr, redirect_stdout
            from depthdriver.cli.main import main
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = main(["img", "seam-proof", str(src), "--kind", "wang-corner-16",
                             "--size", str(SIZE), "--json"])
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
