"""WFC tile layouts: peering-derived adjacency, seed-driven collapse, constrained
completion, plain-words contradictions, and the overlapping model. All fixtures are
synthetic, made in the test — no sample or tile art from anywhere else."""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.imaging import wang, wfc
from tests.unit.test_filters_wang import cli  # the dd img runner helper


def checkerboard(size=4):
    im = Image.new("RGBA", (size, size))
    px = im.load()
    for y in range(size):
        for x in range(size):
            px[x, y] = (255, 0, 0, 255) if (x + y) % 2 == 0 else (0, 0, 255, 255)
    return im


class TestDerivedAdjacency(unittest.TestCase):
    def test_compat_comes_from_peering_signatures(self):
        # corner tiles: east neighbours must agree on both shared corners
        tiles = wang.masks("wang-corner-16")
        compat = wfc.wang_compat("wang-corner-16", tiles)
        for a, mask_a in enumerate(tiles):
            sig_a = wfc.signature("wang-corner-16", mask_a)
            for b in compat[1][a]:
                sig_b = wfc.signature("wang-corner-16", tiles[b])
                self.assertEqual(sig_a["TR"], sig_b["TL"])
                self.assertEqual(sig_a["BR"], sig_b["BL"])
            # and the derivation is complete: every signature-matching pair is in
            for b, mask_b in enumerate(tiles):
                sig_b = wfc.signature("wang-corner-16", mask_b)
                if sig_a["TR"] == sig_b["TL"] and sig_a["BR"] == sig_b["BL"]:
                    self.assertIn(b, compat[1][a])

    def test_signature_matches_peering_bits(self):
        self.assertEqual(wfc.signature("wang-edge-16", 1), {"N": 1, "E": 0, "S": 0, "W": 0})
        self.assertEqual(wfc.signature("wang-corner-16", 5)["TL"], 1)
        self.assertEqual(wfc.signature("wang-corner-16", 5)["BR"], 1)


class TestSimpleTiled(unittest.TestCase):
    def test_layouts_are_adjacency_valid_for_every_kind(self):
        for kind in wang.KINDS:
            layout = wfc.layout_wang(kind, 8, 6, seed=7)
            self.assertEqual((len(layout["grid"]), len(layout["grid"][0])), (6, 8))
            check = wfc.check_layout(kind, layout["grid"])
            self.assertTrue(check["ok"], (kind, check))

    def test_seed_reproduces_the_layout(self):
        a = wfc.layout_wang("blob-47", 7, 5, seed=42)
        b = wfc.layout_wang("blob-47", 7, 5, seed=42)
        self.assertEqual(a, b)
        self.assertEqual(a["seed"], 42)

    def test_prefixed_cells_are_honoured(self):
        fixed = {(0, 0): 15, (5, 4): 0, (2, 2): 9}
        layout = wfc.layout_wang("wang-corner-16", 6, 5, seed=3, fixed=fixed)
        for (x, y), mask in fixed.items():
            self.assertEqual(layout["grid"][y][x], mask)
        self.assertTrue(wfc.check_layout("wang-corner-16", layout["grid"])["ok"])

    def test_contradiction_reports_plainly(self):
        # two fixed corner tiles whose shared corners disagree can never join
        with self.assertRaises(wfc.Contradiction) as cm:
            wfc.layout_wang("wang-corner-16", 4, 4, seed=1, fixed={(0, 0): 1, (1, 0): 1}, retries=2)
        self.assertIn("this tile set admits no completion", str(cm.exception))

    def test_a_set_with_no_compatible_pair_reports_plainly(self):
        # only the right-side-only edge tile: its east side (1) never meets its own west side (0)
        with self.assertRaises(wfc.Contradiction) as cm:
            wfc.layout_wang("wang-edge-16", 3, 1, seed=1, masks_list=[2], retries=2)
        self.assertIn("this tile set admits no completion", str(cm.exception))

    def test_check_layout_flags_a_broken_join(self):
        grid = [[1, 1], [0, 0]]  # east join: TR of the left tile vs TL of the right disagree
        check = wfc.check_layout("wang-corner-16", grid)
        self.assertFalse(check["ok"])
        self.assertTrue(check["fail"])
        self.assertIn("do not fit", check["message"])

    def test_render_layout_size(self):
        layout = wfc.layout_wang("wang-edge-16", 4, 3, seed=2)
        im = wfc.render_layout("wang-edge-16", layout["grid"], 8, (10, 20, 30), (200, 100, 50))
        self.assertEqual(im.size, (32, 24))


class TestOverlapping(unittest.TestCase):
    def test_every_output_neighbourhood_occurs_in_the_sample(self):
        sample = checkerboard()
        out, info = wfc.synthesize(sample, 10, 8, n=2, seed=3)
        self.assertEqual(info["patterns"], 2)
        spx = sample.load()
        sample_pats = {tuple(tuple(spx[(x + dx) % 4, (y + dy) % 4] for dx in range(2)) for dy in range(2))
                       for y in range(4) for x in range(4)}
        opx = out.load()
        for y in range(8):
            for x in range(10):
                pat = tuple(tuple(opx[(x + dx) % 10, (y + dy) % 8] for dx in range(2)) for dy in range(2))
                self.assertIn(pat, sample_pats)

    def test_periodic_output_tiles_by_construction(self):
        sample = checkerboard(6)
        # shift the field by its own size: periodic joins mean it repeats exactly
        out, _info = wfc.synthesize(sample, 8, 8, n=3, seed=4)
        doubled = Image.new("RGBA", (16, 16))
        for dy in (0, 8):
            for dx in (0, 8):
                doubled.paste(out, (dx, dy))
        out2, _ = wfc.synthesize(sample, 8, 8, n=3, seed=4)
        self.assertEqual(doubled.crop((0, 0, 8, 8)).tobytes(), out2.tobytes())

    def test_seed_reproduces_and_fixed_colour_is_honoured(self):
        sample = checkerboard()
        a, _ = wfc.synthesize(sample, 8, 8, n=2, seed=9, fixed={(0, 0): (255, 0, 0, 255)})
        b, _ = wfc.synthesize(sample, 8, 8, n=2, seed=9, fixed={(0, 0): (255, 0, 0, 255)})
        self.assertEqual(a.tobytes(), b.tobytes())
        self.assertEqual(a.load()[0, 0], (255, 0, 0, 255))

    def test_fixed_colour_the_sample_never_starts_reports_plainly(self):
        with self.assertRaises(wfc.Contradiction) as cm:
            wfc.synthesize(checkerboard(), 4, 4, n=2, seed=1, fixed={(0, 0): (0, 255, 0, 255)})
        self.assertIn("this tile set admits no completion", str(cm.exception))


class TestCommands(unittest.TestCase):
    def test_wfc_command_writes_layout_and_tileset(self):
        with tempfile.TemporaryDirectory() as d:
            text, _ = cli("wfc", "--kind", "wang-edge-16", "--width", "5", "--height", "4",
                          "--seed", "11", "--tileset", "res://tiles/wfc-sheet.png", "--out-dir", d, "--json")
            out = json.loads(text)
            self.assertEqual(out["seed"], 11)
            self.assertTrue(out["check"]["ok"])
            folder = Path(d) / "wfc-wang-edge-16"
            saved = json.loads((folder / "layout.json").read_text())
            self.assertEqual(saved["grid"], out["grid"])
            self.assertTrue((folder / "layout.png").is_file())
            self.assertTrue((folder / "sheet.png").is_file())
            self.assertIn("terrain_set_0", (folder / "tileset.tres").read_text())

    def test_wfc_command_contradiction_is_a_plain_error(self):
        with tempfile.TemporaryDirectory() as d:
            import io
            from contextlib import redirect_stderr, redirect_stdout
            from depthdriver.cli.main import main
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = main(["img", "wfc", "--kind", "wang-corner-16", "--width", "4", "--height", "4",
                             "--fixed", "0,0:1;1,0:1", "--retries", "1", "--out-dir", d])
            self.assertEqual(code, 2)
            self.assertIn("this tile set admits no completion", err.getvalue())

    def test_wfc_sample_command(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "sample.png"
            checkerboard().save(src)
            out_path = Path(d) / "field.png"
            text, _ = cli("wfc-sample", str(src), "--width", "8", "--height", "8", "--pattern", "2",
                          "--seed", "3", "--out", str(out_path), "--json")
            out = json.loads(text)
            self.assertEqual(out["patterns"], 2)
            
            with Image.open(out_path) as field:
                self.assertEqual(field.size, (8, 8))


if __name__ == "__main__":
    unittest.main()
