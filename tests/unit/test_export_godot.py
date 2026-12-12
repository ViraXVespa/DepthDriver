"""Godot TileSet export for Wang / blob sheets: mask tables, peering bits, packing, the .tres text."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.export.godot import tileset as T
from depthdriver.imaging import wang


class Masks(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(len(T.masks("wang-corner-16")), 16)
        self.assertEqual(len(T.masks("wang-edge-16")), 16)
        self.assertEqual(len(T.masks("blob-47")), 47)
        self.assertEqual(T.masks("seamless"), [0])
        with self.assertRaises(ValueError):
            T.masks("hex")

    def test_blob_corner_needs_both_sides(self):
        for m in T.blob_masks():
            if m & 16:
                self.assertTrue(m & 1 and m & 2)
            if m & 128:
                self.assertTrue(m & 1 and m & 8)

    def test_peering(self):
        self.assertEqual(dict(T.peering("wang-corner-16", 5)),
                         {"top_left_corner": 1, "top_right_corner": 0, "bottom_right_corner": 1, "bottom_left_corner": 0})
        self.assertEqual(len(T.peering("blob-47", 255)), 8)

class Write(unittest.TestCase):
    def test_write_without_tres_writes_the_sheet_alone(self):
        tiles = {m: Image.new("RGBA", (16, 16), (m * 10 % 255, 0, 0, 255)) for m in T.masks("wang-corner-16")}
        with tempfile.TemporaryDirectory() as tmp:
            doc = T.write("wang-corner-16", tiles, Path(tmp), "grass-dirt", res_folder="res://tiles/",
                          first="grass", second="dirt", with_tres=False)
            self.assertTrue((Path(tmp) / doc["sheet"]).is_file())
            self.assertNotIn("tileset", doc)
            self.assertEqual(list(Path(tmp).glob("*.tres")), [])

    def test_pack_and_tres(self):
        tiles = {m: Image.new("RGBA", (16, 16), (m * 10 % 255, 0, 0, 255)) for m in T.masks("wang-corner-16")}
        with tempfile.TemporaryDirectory() as tmp:
            doc = T.write("wang-corner-16", tiles, Path(tmp), "grass-dirt", res_folder="res://tiles/", first="grass", second="dirt")
            sheet = Image.open(Path(tmp) / doc["sheet"])
            self.assertEqual(sheet.size, (64, 64))
            self.assertEqual(sheet.getpixel((16, 0))[0], 10)
            text = (Path(tmp) / doc["tileset"]).read_text()
        self.assertIn('path="res://tiles/grass-dirt-sheet.png"', text)
        self.assertIn("terrain_set_0/mode = 1", text)
        self.assertIn("3:3/0/terrains_peering_bit/bottom_left_corner = 1", text)
        self.assertIn('terrain_set_0/terrain_1/name = "dirt"', text)
        quoted = T.tres("wang-corner-16", texture="res://atlas.png", size=16,
                        first='say "hi"', second="dirt\nmud")
        self.assertIn('terrain_set_0/terrain_0/name = "say \\"hi\\""', quoted)
        self.assertIn('terrain_set_0/terrain_1/name = "dirt\\nmud"', quoted)

    def test_missing_tile_fails(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            T.pack("wang-edge-16", {0: Image.new("RGBA", (8, 8))})


class ParityWithImagingWang(unittest.TestCase):
    """Issue #1393: the export surface and imaging.wang used to be two parallel copies of the
    same logic, and they diverged (the imaging .tres omitted tile_size). The shared logic now
    lives in imaging.wang and this module delegates; these tests pin the two public surfaces
    together so a future re-fork — a second copy of a table, a mask list, or the .tres
    builder — fails the suite instead of shipping a silent desync."""

    def test_tables_agree(self):
        self.assertEqual(T.KINDS, wang.KINDS)
        self.assertEqual(T.LAYOUT, wang.LAYOUT)
        self.assertEqual(T.MODE, wang.TERRAIN_MODE)
        self.assertEqual(T.CORNER_BITS, wang.CORNER_BITS)
        self.assertEqual(T.SIDE_BITS, wang.SIDE_BITS)
        self.assertEqual(T.BLOB_CORNERS, wang.BLOB_CORNERS)

    def test_masks_and_peering_agree(self):
        self.assertEqual(T.blob_masks(), wang.blob_masks())
        for kind in wang.KINDS:
            self.assertEqual(T.masks(kind), wang.masks(kind), kind)
            for m in wang.masks(kind):
                self.assertEqual(T.peering(kind, m), wang.peering(kind, m), (kind, m))

    def test_tres_text_is_the_one_writer(self):
        # Full-text parity at a non-16 size, default and custom terrain colors: both public
        # entry points must produce the one builder's output, tile_size included.
        for kind in wang.KINDS:
            self.assertEqual(T.tres(kind, texture="res://tiles/sheet.png", size=32, first="grass", second="dirt"),
                             wang.terrain_tileset(kind, "res://tiles/sheet.png", 32, "grass", "dirt"), kind)
            colors = ("Color(1, 0, 0, 1)", "Color(0, 0, 1, 1)")
            self.assertEqual(T.tres(kind, texture="res://t.png", size=24, first="a", second="b", colors=colors),
                             wang.terrain_tileset(kind, "res://t.png", 24, "a", "b", colors=colors), kind)


if __name__ == "__main__":
    unittest.main()
