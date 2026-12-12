"""Godot TileSet export for Wang / blob sheets: mask tables, peering bits, packing, the .tres text."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.export.godot import tileset as T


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


if __name__ == "__main__":
    unittest.main()
