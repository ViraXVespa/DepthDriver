"""The pool-sheet pattern check (issue #2400): a pattern standing in
one view of a subject's sheets and in no other is a candidate; a
consistent sheet is silent. The synthetic sheets are drawn at sheet
scale with the recorded defect's own shape — a plaid crosshatch on the
front view's red garment, the same garment solid (with an ordinary
shading patch) in the side and back views — because this test is the
acceptance's sole proof: it must catch a planted cross-view pattern
discrepancy and stay silent on a consistent sheet."""
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data.refs import add_ref
from depthdriver.data.sheetcheck import sheet_pattern_candidates
from tests.helpers import GameCase

BG = (18, 18, 18)
CAP = (25, 71, 114)
HAIR = (237, 171, 84)
SKIN = (252, 215, 179)
SHIRT = (242, 237, 230)
RED = (190, 35, 28)
SHADE = (150, 28, 22)
LINE = (100, 20, 16)
LEGS = (27, 81, 131)

PANEL_W, PANEL_H, GAP = 260, 640, 40


def draw_figure(plaid: bool) -> Image.Image:
    """One view of the figure: the red garment is plaid or solid."""
    im = Image.new("RGB", (PANEL_W, PANEL_H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([80, 20, 180, 120], fill=CAP)            # cap
    d.rectangle([70, 120, 190, 300], fill=HAIR)          # hair
    d.rectangle([95, 150, 165, 280], fill=SKIN)          # face
    d.rectangle([75, 300, 185, 400], fill=SHIRT)         # shirt
    d.rectangle([60, 400, 200, 560], fill=RED)           # the garment
    d.rectangle([60, 400, 92, 560], fill=SHADE)          # its shading patch
    d.rectangle([70, 560, 120, 630], fill=LEGS)          # legs
    d.rectangle([140, 560, 190, 630], fill=LEGS)
    if plaid:
        # The crosshatch: dark red lines both diagonal ways over the
        # garment's right-hand tail (x 120-200, y 460-560).
        for off in range(-560, 640, 18):
            d.line([120 + off, 460, 120 + off + 100, 560], fill=LINE, width=2)
            d.line([120 + off, 560, 120 + off + 100, 460], fill=LINE, width=2)
    return im


def sheet(plaid_front: bool) -> Image.Image:
    """A three-view sheet: front, side, back panels in a row."""
    im = Image.new("RGB", (PANEL_W * 3 + GAP * 2, PANEL_H), BG)
    for n, plaid in enumerate((plaid_front, False, False)):
        im.paste(draw_figure(plaid), (n * (PANEL_W + GAP), 0))
    return im


class SheetPatterns(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir(exist_ok=True)

    def give(self, name: str, im: Image.Image, family=None, slot=None) -> Path:
        path = self.outside / name
        im.save(path)
        add_ref(self.store, "hero", "hero", path, family, slot)
        return path

    def test_a_plaid_front_on_a_multi_view_sheet_is_the_one_candidate(self):
        self.give("hero-sheet.png", sheet(True), "identity", "front")
        report = sheet_pattern_candidates(self.store, "hero")
        self.assertEqual(len(report["candidates"]), 1, report["candidates"])
        cand = report["candidates"][0]
        self.assertEqual(cand["subject"], "hero/hero")
        self.assertEqual(cand["sheet"], "identity")
        self.assertEqual(cand["file"], "hero-sheet.png")
        self.assertEqual(cand["view"], "front")
        self.assertIn("red", cand["region"])
        self.assertIn("front", cand["variance"])

    def test_a_plaid_front_across_single_view_files_is_caught(self):
        self.give("hero-front.png", draw_figure(True), "identity", "front")
        self.give("hero-side.png", draw_figure(False), "identity", "side")
        self.give("hero-back.png", draw_figure(False), "identity", "back")
        report = sheet_pattern_candidates(self.store, "hero")
        self.assertEqual(len(report["candidates"]), 1, report["candidates"])
        self.assertEqual(report["candidates"][0]["view"], "front")

    def test_a_consistent_sheet_is_silent(self):
        self.give("hero-sheet.png", sheet(False), "identity", "front")
        report = sheet_pattern_candidates(self.store, "hero")
        self.assertEqual(report["candidates"], [])
        self.assertEqual(report["subjects"], 1)
        self.assertEqual(report["pictures"], 3)

    def test_the_read_edits_nothing(self):
        self.give("hero-sheet.png", sheet(True), "identity", "front")
        doc_before = self.store.load_raw("hero")
        entry = doc_before["refs"]["pool"][0]
        from depthdriver.data.refs import _abs
        picture = _abs(self.store, entry["path"])
        bytes_before = picture.read_bytes()
        sheet_pattern_candidates(self.store, "hero")
        self.assertEqual(self.store.load_raw("hero"), doc_before)
        self.assertEqual(picture.read_bytes(), bytes_before)


if __name__ == "__main__":
    unittest.main()
