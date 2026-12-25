"""The store-owned picture registry (#1951).

A subject's pictures and their standing used to live in two registries
that knew nothing about each other — the Studio's `studio.stills` /
`studio.approvals` block, which the export read, and the agents'
`sections.pictures.pictures`, which it never did. These tests hold the
unification:

- the registry is one record, keyed by a stable picture id, written
  through depthdriver/core/pictures.py;
- a record written before the registry existed is folded into it as
  the store loads or saves it — studio stills and approvals and the
  pictures section's rows all land, the old homes are removed, and
  nothing either registry carried is dropped;
- an approval recorded on the agent side stands in the one registry,
  where the export's readers look.
"""
from __future__ import annotations

import copy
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


class PictureRegistry(unittest.TestCase):
    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))

    def tearDown(self):
        cleanup(self.root)

    def test_blank_carries_an_empty_registry(self):
        blank = self.store.blank("npc", "mara", "Mara")
        self.assertEqual(blank["pictures"], {})
        self.assertEqual(schema_validate(blank, "subject"), [])

    def test_registration_mints_a_stable_id_and_stamps_the_subject(self):
        doc = self.store.create("npc", "Mara", "mara")
        entry = pictures.record_picture(doc, {"file": "wip/gen/mara-a.png", "cmd": "generate"})
        self.assertTrue(entry["id"])
        self.assertEqual(entry["subject"], "mara")
        self.assertEqual(entry["state"], "pending")
        again = pictures.record_picture(doc, {"file": "wip/gen/mara-a.png", "cmd": "generate"})
        self.assertIs(again, entry, "re-registering the same file must not mint a second entry")
        self.assertEqual(len(pictures.registry(doc)), 1)

    def test_judging_moves_the_standing_and_refuses_unknown_words(self):
        doc = self.store.create("npc", "Mara", "mara")
        entry = pictures.record_picture(doc, {"file": "wip/gen/mara-a.png"})
        pictures.judge(doc, entry, "approved", view="front", step="body",
                       kept="subjects/npc/mara/mara-a.png")
        self.assertEqual(pictures.approved(doc), [entry])
        self.assertEqual(pictures.picture_file(entry), "subjects/npc/mara/mara-a.png")
        with self.assertRaises(ValueError):
            pictures.judge(doc, entry, "fine")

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

    def test_agent_and_studio_approvals_are_one_standing(self):
        """The issue's evidence standard: a picture approved from the
        agent surface and a picture approved from the Studio carry the
        same standing in the export and in the Studio's stills list —
        there is one registry, and both surfaces write it."""
        from PIL import Image

        from depthdriver.data import get as data_get
        from depthdriver.data import set_field
        from depthdriver.studio.server import make_api

        doc = self.store.create("npc", "Mara", "mara")
        doc["sections"]["views"] = {"data": {
            "views": [{"id": "outside", "role": "exterior"},
                      {"id": "hall", "role": "interior"}],
            "entries": []}}
        self.store.save(doc, propagate=False)
        wip = self.root / "depthdriver" / "wip" / "gen"
        wip.mkdir(parents=True, exist_ok=True)
        for name in ("mara-outside.png", "mara-hall.png"):
            Image.new("RGB", (8, 8), (200, 60, 60)).save(wip / name)
        # The agent surface approves the outside picture.
        set_field(self.store, "npc", "mara", "pictures",
                  [{"file": "depthdriver/wip/gen/mara-outside.png",
                    "state": "approved", "view_for": "outside"}])
        # The Studio approves the hall picture (registered first, the
        # way the job that made it registers through the same module).
        doc = self.store.load("mara")
        pictures.record_picture(doc, {"file": "depthdriver/wip/gen/mara-hall.png",
                                      "view_for": "hall"})
        self.store.save(doc, propagate=False)
        api = make_api(self.game, False)
        code, out = api.handle("POST", "/api/studio/subjects/mara/stills",
                               {"path": "depthdriver/wip/gen/mara-hall.png",
                                "state": "approved"})
        self.assertEqual(code, 200, out)
        # The export reads both approvals.
        exported = self.store.export("mara")
        by_view = {v["id"]: v.get("picture") for v in exported["views"]["views"]}
        self.assertEqual(by_view, {"outside": "mara-outside.png", "hall": "mara-hall.png"})
        # The Studio's stills list reads both approvals.
        code, show = api.handle("GET", "/api/studio/subjects/mara", {})
        self.assertEqual(code, 200, show)
        states = {s["path"]: s["state"] for s in show["stills"]}
        self.assertEqual(states["depthdriver/wip/gen/mara-outside.png"], "approved")
        self.assertEqual(states["depthdriver/wip/gen/mara-hall.png"], "approved")
        # And the agent surface reads the Studio's approval back.
        back = data_get(self.store, "npc", "mara")
        standings = {e["file"]: e["state"] for e in back["pictures"].values()}
        self.assertEqual(standings, {"depthdriver/wip/gen/mara-outside.png": "approved",
                                     "depthdriver/wip/gen/mara-hall.png": "approved"})

    def test_template_copy_starts_with_no_pictures(self):
        doc = self.store.create("npc", "Mara", "mara")
        pictures.record_picture(doc, {"file": "wip/gen/mara-a.png"})
        self.store.save(doc, propagate=False)
        copy_doc = self.store.create("npc", "Mara Two", "mara-two", template="mara")
        self.assertEqual(pictures.registry(copy_doc), {})


if __name__ == "__main__":
    unittest.main()
