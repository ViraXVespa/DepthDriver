"""Ingesting outside art: the grid slicing and provenance in depthdriver/ingest.py,
and the studio path built on them (see TestIngestStudio below)."""
import unittest

from PIL import Image

from depthdriver import ingest


def _sheet(cols=4, rows=2, cell=16):
    """A drawn sheet whose every cell is a distinct flat colour, so a slice can
    be checked against the cell it must have come from."""
    im = Image.new("RGBA", (cols * cell, rows * cell), (0, 0, 0, 0))
    px = im.load()
    for i in range(cols * rows):
        colour = (10 + i * 20, 30 + i * 15, 200 - i * 10, 255)
        for x in range((i % cols) * cell, (i % cols + 1) * cell):
            for y in range((i // cols) * cell, (i // cols + 1) * cell):
                px[x, y] = colour
    return im


def _centre(frame):
    return frame.load()[frame.width // 2, frame.height // 2]


class TestSliceGrid(unittest.TestCase):
    def test_slices_in_row_major_order(self):
        out = ingest.slice_grid(_sheet(), 4, 2)
        self.assertEqual(len(out["frames"]), 8)
        self.assertEqual(out["cell"], (16, 16))
        self.assertEqual(out["skipped"], 0)
        for i, frame in enumerate(out["frames"]):
            self.assertEqual(_centre(frame), (10 + i * 20, 30 + i * 15, 200 - i * 10, 255),
                             f"frame {i} is not cell {i}")

    def test_a_single_cell_is_the_whole_picture(self):
        im = _sheet(1, 1, 32)
        out = ingest.slice_grid(im, 1, 1)
        self.assertEqual(len(out["frames"]), 1)
        self.assertEqual(out["frames"][0].size, (32, 32))

    def test_trailing_empty_cells_are_left_out_and_counted(self):
        im = _sheet()
        px = im.load()
        for i in (6, 7):  # clear the last two cells: a part-empty final row
            for x in range((i % 4) * 16, (i % 4 + 1) * 16):
                for y in range(16, 32):
                    px[x, y] = (0, 0, 0, 0)
        out = ingest.slice_grid(im, 4, 2)
        self.assertEqual(len(out["frames"]), 6)
        self.assertEqual(out["skipped"], 2)

    def test_an_empty_cell_in_the_middle_is_kept(self):
        im = _sheet()
        px = im.load()
        for x in range(16, 32):  # cell 1 only
            for y in range(0, 16):
                px[x, y] = (0, 0, 0, 0)
        out = ingest.slice_grid(im, 4, 2)
        self.assertEqual(len(out["frames"]), 8)
        self.assertEqual(out["skipped"], 0)

    def test_a_sheet_of_nothing_is_refused(self):
        with self.assertRaisesRegex(ValueError, "every cell"):
            ingest.slice_grid(Image.new("RGBA", (32, 32), (0, 0, 0, 0)), 2, 2)

    def test_a_sheet_that_does_not_divide_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "does not divide"):
            ingest.slice_grid(Image.new("RGBA", (130, 32), (1, 2, 3, 255)), 4, 2)

    def test_bad_grids_are_refused(self):
        im = _sheet()
        for cols, rows in ((0, 2), (4, 0), (-1, 2), (65, 1), (2.5, 2), (True, 2)):
            with self.assertRaises(ValueError, msg=f"grid {cols}x{rows}"):
                ingest.slice_grid(im, cols, rows)


class TestProvenance(unittest.TestCase):
    def test_the_record_names_the_file_grid_and_frame(self):
        prov = ingest.provenance("walk-sheet.png", 4, 2, 3)
        self.assertEqual(prov, {"file": "walk-sheet.png", "grid": [4, 2], "frame": 3})
        self.assertIn("walk-sheet.png", ingest.provenance_words(prov))
        self.assertIn("frame 4", ingest.provenance_words(prov))

    def test_a_whole_picture_has_no_frame(self):
        prov = ingest.provenance("portrait.png", 1, 1, None)
        self.assertEqual(ingest.provenance_words(prov), "brought in from portrait.png")


if __name__ == "__main__":
    unittest.main()
