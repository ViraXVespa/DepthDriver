"""The store-owned picture registry (#1951): the legacy fold, split
out of test_pictures_registry.py (DD #2023).

A record written before the registry existed is folded into it as the
store loads or saves it — studio stills and approvals and the pictures
section's rows all land, the old homes are removed, and nothing either
registry carried is dropped; conflicting standings merge by the latest
stamp.
"""
from __future__ import annotations

import unittest

from depthdriver.config.load import load_game
from depthdriver.config.schema import validate as schema_validate
from depthdriver.core import pictures
from depthdriver.core.store import Layout, Store
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "project"


def template_game():
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Registry"),
                   encoding="utf-8")
    return root


class PictureRegistryLegacy(unittest.TestCase):
    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def tearDown(self):
        cleanup(self.root)

    def legacy_doc(self) -> dict:
        doc = self.store.blank("npc", "mara", "Mara")
        doc.pop("pictures")
        doc["studio"] = {
            "schema": "dd.studio/1",
            "stills": [{"path": "wip/gen/mara-a.png", "cmd": "generate", "job": "j1",
                        "at": "2026-12-01T00:00:00+00:00", "simulated": False, "step": "body"},
                       {"path": "wip/gen/mara-b.png", "cmd": "generate", "job": "j2",
                        "at": "2026-12-01T01:00:00+00:00", "simulated": False}],
            "approvals": {"wip/gen/mara-a.png": {"state": "approved", "view": "front",
                                                 "step": "body", "kept": "subjects/npc/mara/mara-a.png",
                                                 "at": "2026-12-02T00:00:00+00:00"}},
            "history": [{"job": "j1", "cmd": "generate", "at": "2026-12-01T00:00:00+00:00",
                         "status": "done"}],
            "steps": {"body": {"done_at": "2026-12-02T00:00:00+00:00"}},
            "overrides": {},
        }
        doc["sections"]["pictures"] = {"data": {"pictures": [
            {"file": "pictures/mara-sheet-v1.png", "status": "approved",
             "pose": "reference-sheet", "sheet": {"version": 1}},
            {"file": "wip/gen/mara-b.png", "status": "approved", "pose": "standing"},
        ]}}
        return doc

    def test_legacy_record_folds_into_the_registry_on_load(self):
        doc = self.legacy_doc()
        self.store.backend.write(doc)
        loaded = self.store.load("mara")
        reg = pictures.registry(loaded)
        self.assertEqual(len(reg), 3, "every legacy picture lands: two stills, one sheet row")
        by_file = {e["file"]: e for e in reg.values()}
        studio_pic = by_file["wip/gen/mara-a.png"]
        self.assertEqual(studio_pic["state"], "approved")
        self.assertEqual(studio_pic["kept"], "subjects/npc/mara/mara-a.png")
        self.assertEqual(studio_pic["view"], "front")
        self.assertEqual(studio_pic["subject"], "mara")
        # The agent side's approval of the same file the studio never judged:
        # the merged entry carries the approval and the agent row's own keys.
        merged = by_file["wip/gen/mara-b.png"]
        self.assertEqual(merged["state"], "approved")
        self.assertEqual(merged["pose"], "standing")
        self.assertEqual(merged["cmd"], "generate")
        sheet = by_file["pictures/mara-sheet-v1.png"]
        self.assertEqual(sheet["state"], "approved")
        self.assertEqual(sheet["sheet"], {"version": 1})
        # The old homes are gone; the studio block's other business stays.
        self.assertNotIn("stills", loaded["studio"])
        self.assertNotIn("approvals", loaded["studio"])
        self.assertIn("steps", loaded["studio"])
        self.assertNotIn("pictures", loaded["sections"])
        self.assertEqual(schema_validate(loaded, "subject"), [])
        # And the fold persists on save.
        self.store.save(loaded, propagate=False)
        raw = self.store.load_raw("mara")
        self.assertEqual(len(pictures.registry(raw)), 3)
        self.assertNotIn("stills", raw["studio"])

    def test_conflicting_standings_merge_by_the_latest_stamp(self):
        doc = self.legacy_doc()
        # The studio rejected the file later than the agent side approved it.
        doc["studio"]["approvals"]["wip/gen/mara-b.png"] = {
            "state": "rejected", "at": "2026-12-03T00:00:00+00:00"}
        doc["sections"]["pictures"]["data"]["pictures"][1]["at"] = "2026-12-01T02:00:00+00:00"
        self.store.backend.write(doc)
        loaded = self.store.load("mara")
        merged = pictures.find_by_file(loaded, "wip/gen/mara-b.png")
        self.assertEqual(merged["state"], "rejected")


if __name__ == "__main__":
    unittest.main()
