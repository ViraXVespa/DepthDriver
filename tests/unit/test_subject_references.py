"""Generic subject columns judged by `dd check` (issue #335).

A field or table column of kind `subject` with an `of:` type list names
another subject — the supplier pattern the traits build (PR #329) uses:
a character's traits row names the customization or equipment supplying
a category. Field validation only ever checked the value's shape, so a
name pointing at no subject, or at one of the wrong type, passed
`dd check` and failed later. These tests pin the sweep that judges the
names as written: the traits arrangement as the proving case, the same
mechanism on a direct field and another type's table, and the negative
space — a subject column with no `of:` list is not judged, an empty
value names nobody, and dialog data stays `dialog_problems`' alone.
"""
from __future__ import annotations

import unittest

from depthdriver import yamlio
from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import dialog_problems, subject_reference_problems, write_data_export
from tests.helpers import REPO, cleanup, fresh_game

TEMPLATE = REPO / "depthdriver" / "templates" / "game"


def template_game() -> object:
    """A fresh copy of the shipped template game."""
    root = fresh_game(TEMPLATE)
    cfg = root / "depthdriver.toml"
    cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "References"),
                   encoding="utf-8")
    return root


def traits_row(subject: str) -> dict:
    return {"category": "nose", "control": "picker", "options": "Proof Nose",
            "subject": subject, "on": True, "x": 0.5, "y": 0.4}


class SubjectReferences(unittest.TestCase):
    def setUp(self):
        self.root = template_game()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("customization", "Proof Nose", "proof-nose")
        self.store.create("equipment", "Proof Boots", "proof-boots")
        self.store.create("item", "Proof Sword", "proof-sword")

    def tearDown(self):
        cleanup(self.root)

    def hero(self, rows: list[dict]) -> None:
        hero = self.store.create("character", "Proof Hero", "proof-hero")
        hero["sections"]["traits"]["data"] = {"categories": rows, "palette": []}
        self.store.save(hero)

    def problems(self) -> list[str]:
        return subject_reference_problems(self.store)

    # ---- the traits proving case -------------------------------------------

    def test_traits_supplier_must_exist(self):
        self.hero([traits_row("no-such-piece")])
        self.assertEqual(self.problems(), [
            "character/proof-hero: traits.categories row 1 subject: "
            "'no-such-piece' names no subject in this game"])

    def test_traits_supplier_must_be_one_of_the_of_types(self):
        self.hero([traits_row("proof-sword")])
        self.assertEqual(self.problems(), [
            "character/proof-hero: traits.categories row 1 subject: "
            "'proof-sword' is a item, not one of customization or equipment"])

    def test_traits_supplier_of_either_type_and_empty_are_fine(self):
        self.hero([traits_row("proof-nose"), traits_row("proof-boots"), traits_row("")])
        self.assertEqual(self.problems(), [])

    def test_run_check_reports_the_problem(self):
        self.hero([traits_row("no-such-piece")])
        write_data_export(self.store)
        result = run_check(self.game)
        self.assertIn("character/proof-hero: traits.categories row 1 subject: "
                      "'no-such-piece' names no subject in this game", result["problems"])
        self.assertFalse(result["ok"])

    # ---- the general mechanism, other shapes --------------------------------

    def test_direct_field_on_a_step(self):
        self.store.create("vfx", "Proof Sparkle", "proof-sparkle")
        shot = self.store.create("projectile", "Proof Shot", "proof-shot")
        shot["sections"]["motion"]["data"] = {"speed": 4, "range": 9, "trail": "proof-sparkle"}
        self.store.save(shot)
        self.assertEqual(self.problems(), [])
        shot["sections"]["motion"]["data"]["trail"] = "proof-sword"
        self.store.save(shot)
        self.assertEqual(self.problems(), [
            "projectile/proof-shot: motion.trail: 'proof-sword' is a item, not a vfx"])
        shot["sections"]["motion"]["data"]["hit"] = "gone"
        self.store.save(shot)
        self.assertEqual(self.problems(), [
            "projectile/proof-shot: motion.trail: 'proof-sword' is a item, not a vfx",
            "projectile/proof-shot: motion.hit: 'gone' names no subject in this game"])

    def test_table_column_on_another_type(self):
        self.store.create("npc", "Proof Guide", "proof-guide")
        self.store.create("decoration", "Proof Fern", "proof-fern")
        scene = self.store.create("story-scene", "Proof Scene", "proof-scene")
        scene["sections"]["script"]["data"] = {"beats": [{"speaker": "proof-guide"},
                                                          {"speaker": "proof-fern"}]}
        self.store.save(scene)
        self.assertEqual(self.problems(), [
            "story-scene/proof-scene: script.beats row 2 speaker: "
            "'proof-fern' is a decoration, not one of character or npc"])

    # ---- the negative space ---------------------------------------------------

    def test_subject_column_without_of_is_not_judged(self):
        path = self.root / "depthdriver" / "types" / "character.yaml"
        doc = yamlio.load(path)
        step = next(s for s in doc["steps"] if s["id"] == "traits")
        field = next(f for f in step["fields"] if f.get("key") == "categories")
        column = next(c for c in field["columns"] if c.get("key") == "subject")
        del column["of"]
        path.write_text(yamlio.dumps(doc), encoding="utf-8")
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        hero = store.create("character", "Proof Hero", "proof-hero")
        hero["sections"]["traits"]["data"] = {"categories": [traits_row("no-such-piece")],
                                              "palette": []}
        store.save(hero)
        self.assertEqual(subject_reference_problems(store), [])

    def test_dialog_icon_is_dialog_problems_alone(self):
        guide = self.store.create("npc", "Proof Guide", "proof-guide")
        guide["sections"]["dialog"]["data"] = {
            "lines": [{"key": "pitch", "text": "Interested?", "once": False, "when": ""}],
            "decisions": [{"id": "join", "after": "pitch", "when": ""}],
            "options": [{"decision": "join", "id": "yes", "icon": "no-such-mark"},
                        {"decision": "join", "id": "not-yet"}]}
        self.store.save(guide)
        self.assertEqual(self.problems(), [])
        self.assertTrue(any("icon 'no-such-mark' names no UI subject" in p
                            for p in dialog_problems(self.store)))


if __name__ == "__main__":
    unittest.main()
