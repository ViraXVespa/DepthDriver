"""Portable character reference sheets (issue #1015): compose, lock, verify.

The sheet is composed from a subject's own pictures, registered on its
record with its provenance, and a locked sheet is never silently
changed: recomposing writes a new version beside it, and verify names
any drift between a sheet, its file and its sources.
"""
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import set_field
from depthdriver.data.sheet import compose_sheet, lock_sheet, unlock_sheet, verify_sheet
from tests.helpers import GameCase


def _picture(root: Path, rel: str, colour: tuple[int, int, int]) -> str:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (300, 420), colour).save(path)
    return rel


class Sheets(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.front = _picture(self.game.content, "pictures/hero-front.png", (200, 60, 60))
        self.side = _picture(self.game.content, "pictures/hero-side.png", (60, 200, 60))
        self.detail = _picture(self.game.content, "pictures/hero-sword.png", (60, 60, 200))
        set_field(self.store, "hero", "hero", "sections.pictures.pictures", [
            {"file": self.front, "status": "approved", "pose": "front"},
            {"file": self.side, "status": "approved", "pose": "side"},
            {"file": self.detail, "status": "pending", "pose": "sword detail"},
        ])

    def test_compose_registers_a_sheet_with_its_provenance(self):
        row = compose_sheet(self.store, "hero", "hero",
                            {"details": [self.detail], "height": "5 ft 8 in"}, by="Vira")
        self.assertEqual(row["file"], "pictures/hero-sheet-v1.png")
        self.assertTrue((self.game.content / row["file"]).is_file())
        sheet = row["sheet"]
        self.assertEqual(sheet["version"], 1)
        self.assertEqual(sheet["by"], "Vira")
        self.assertIsNone(sheet["locked"])
        roles = {s["role"] for s in sheet["sources"]}
        self.assertEqual(roles, {"view:front", "view:side", "detail"})
        self.assertEqual(verify_sheet(self.store, "hero", "hero"), [])
        doc = self.store.load("hero")
        registered = [r for r in doc["sections"]["pictures"]["data"]["pictures"]
                      if r.get("file") == row["file"]]
        self.assertEqual(len(registered), 1, "the sheet is a first-class registry entry")

    def test_compose_needs_a_view(self):
        self.store.create("slime", "Green Slime", "green-slime")
        with self.assertRaisesRegex(ValueError, "at least one view"):
            compose_sheet(self.store, "slime", "green-slime", {})

    def test_a_locked_sheet_is_never_overwritten(self):
        first = compose_sheet(self.store, "hero", "hero", {})
        lock_sheet(self.store, "hero", "hero", by="Vira")
        second = compose_sheet(self.store, "hero", "hero", {})
        self.assertEqual(second["sheet"]["version"], 2)
        self.assertNotEqual(first["file"], second["file"])
        doc = self.store.load("hero")
        sheets = [r for r in doc["sections"]["pictures"]["data"]["pictures"] if r.get("sheet")]
        self.assertEqual(len(sheets), 2, "the locked v1 stands beside the new v2")
        locked = [r for r in sheets if r["sheet"]["locked"]]
        self.assertEqual(len(locked), 1)
        self.assertEqual(locked[0]["sheet"]["locked"]["by"], "Vira")
        self.assertEqual(verify_sheet(self.store, "hero", "hero"), [])

    def test_relocking_is_deliberate(self):
        compose_sheet(self.store, "hero", "hero", {})
        with self.assertRaisesRegex(ValueError, "not locked"):
            unlock_sheet(self.store, "hero", "hero")
        lock_sheet(self.store, "hero", "hero", by="Vira")
        with self.assertRaisesRegex(ValueError, "already locked"):
            lock_sheet(self.store, "hero", "hero", by="Vira")
        unlock_sheet(self.store, "hero", "hero")
        row = compose_sheet(self.store, "hero", "hero", {})
        self.assertEqual(row["sheet"]["version"], 2,
                         "once unlocked, a recompose replaces in place as the next version")

    def test_verify_names_drift_in_the_file_and_in_a_source(self):
        row = compose_sheet(self.store, "hero", "hero", {})
        lock_sheet(self.store, "hero", "hero", by="Vira")
        _picture(self.game.content, self.front, (10, 10, 10))
        problems = verify_sheet(self.store, "hero", "hero")
        self.assertTrue(any("source picture has changed" in p for p in problems), problems)
        Image.new("RGB", (40, 40), (1, 2, 3)).save(self.game.content / row["file"])
        problems = verify_sheet(self.store, "hero", "hero")
        self.assertTrue(any("sheet file has changed" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
