"""Dedicated tests for imaging.marching (issue #954).

A painted point grid dresses into wang-corner tiles. The neighbourhood
table is generated from the six authored shapes, and a lookup that
misses is a plain-words error.
"""
import unittest
from unittest.mock import patch

from depthdriver.imaging import marching, wfc


def grid(rows):
    return [[1 if ch == "#" else 0 for ch in row] for row in rows]


class Table(unittest.TestCase):
    def test_six_authored_shapes_cover_every_neighbourhood(self):
        self.assertEqual(len(marching.BASE_TABLE), 6)
        self.assertEqual(len(marching.TABLE), 16)
        self.assertEqual(sorted(marching.TABLE), list(range(16)))
        self.assertEqual(marching.expand_table(), marching.TABLE)
        for mask in range(16):
            self.assertEqual(marching.TABLE[mask], mask)

    def test_rotating_a_corner_walks_the_square(self):
        self.assertEqual(marching._rotate_corners(("TL",)), ("TR",))
        self.assertEqual(marching._rotate_corners(("TL", "TR")), ("TR", "BR"))
        self.assertEqual(marching._rotate_corners(()), ())
        self.assertEqual(marching._mask_of(("TL", "BR")), 5)

    def test_a_wrong_tile_and_a_short_table_are_refused(self):
        with self.assertRaisesRegex(ValueError, "corner mask"):
            marching.expand_table(base=((("TL",), 3),))
        with self.assertRaisesRegex(ValueError, "1 of the 16"):
            marching.expand_table(base=(((), 0),))

    def test_two_entries_in_one_rotation_orbit_agree(self):
        # ("TL",) and ("TR",) are rotations of each other, so authoring both
        # reaches the same neighbourhoods — and necessarily dresses them
        # identically, because the corner-mask check leaves no other tile.
        base = (((), 0), (("TL",), 1), (("TR",), 2), (("TL", "TR"), 3),
                (("TL", "BR"), 5), (("TL", "TR", "BR"), 7), (("TL", "TR", "BR", "BL"), 15))
        table = marching.expand_table(base=base)
        self.assertEqual(table, {mask: mask for mask in range(16)})


class Dress(unittest.TestCase):
    def test_each_neighbourhood_dresses_to_its_own_mask(self):
        for mask in range(16):
            points = [[mask & 1, (mask >> 1) & 1], [(mask >> 3) & 1, (mask >> 2) & 1]]
            self.assertEqual(marching.dress(points), [[mask]], mask)
        # Any truthy point counts as the second material.
        self.assertEqual(marching.dress([[2, 0], [0, 0]]), [[1]])

    def test_a_region_map_is_one_cell_smaller_and_agrees_at_the_joins(self):
        dressed = marching.dress(grid(["##..", "##..", ".##.", ".##."]))
        self.assertEqual((len(dressed), len(dressed[0])), (3, 3))
        self.assertEqual(dressed[0], [15, 9, 0])
        check = wfc.check_layout("wang-corner-16", dressed)
        self.assertTrue(check["ok"], check)

    def test_ragged_too_small_and_unknown_neighbourhoods_are_refused(self):
        with self.assertRaisesRegex(ValueError, "at least 2 rows"):
            marching.dress([[1]])
        with self.assertRaisesRegex(ValueError, "same length"):
            marching.dress([[1, 0], [1]])
        with patch.dict(marching.TABLE, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "no dressed tile"):
                marching.dress([[1, 0], [0, 0]])


class CellsAndTileset(unittest.TestCase):
    def test_cells_extend_to_points_and_dress_at_the_same_size(self):
        cells = [[1, 0], [0, 1]]
        self.assertEqual(marching.points_from_cells(cells), [[1, 0, 0], [0, 1, 1], [0, 1, 1]])
        dressed = marching.dress_cells(grid(["#..", ".#.", "..#"]))
        self.assertEqual((len(dressed), len(dressed[0])), (3, 3))
        with self.assertRaisesRegex(ValueError, "non-empty"):
            marching.points_from_cells([])
        with self.assertRaisesRegex(ValueError, "same length"):
            marching.points_from_cells([[1, 0], [1]])

    def test_the_tileset_export_names_the_two_materials(self):
        text = marching.tileset_for([[0, 15], [3, 5]], "res://atlas.png", 16, "grass", "dirt")
        self.assertIn('[gd_resource type="TileSet" format=3]', text)
        self.assertIn('path="res://atlas.png"', text)
        self.assertIn('terrain_set_0/terrain_0/name = "grass"', text)
        self.assertIn('terrain_set_0/terrain_1/name = "dirt"', text)
        self.assertIn("terrain_set_0/mode = 1", text)
        quoted = marching.tileset_for([[0, 15], [3, 5]], "res://atlas.png", 16, 'say "hi"', "dirt\nmud")
        self.assertIn('terrain_set_0/terrain_0/name = "say \\"hi\\""', quoted)
        self.assertIn('terrain_set_0/terrain_1/name = "dirt\\nmud"', quoted)


if __name__ == "__main__":
    unittest.main()
