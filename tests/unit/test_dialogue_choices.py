"""Authored dialogue decisions (issue #313, docs/design/dialogue-choices.md).

The npc type's dialog step carries two tables beside `lines`: `decisions`
(the points where the player decides) and `options` (the alternatives a
decision offers, with a skill check, a consequence tag and an icon as
optional extras). An option's wording rides its row in a `text` column,
authored like a line's — issue #432's amendment to the design: the
original build carried no wording, so the derived option text key the
game files strings under (`subject.<id>.dialog.<decision>.<option>`)
had no lawful source in the export. These tests pin the template's shape, the write-time
refusals the table machinery already gives, the `dd check` validation of
the authored shape, and the export carrying the tables exactly as
authored — in the subject document's dialog section and in data.json.
The vocabulary is decision / option / picked; no table or field here is
named with the word the settlement retired.
"""
from __future__ import annotations

import unittest

from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import (check_value, dialog_problems, export_data,
                              export_problems, write_data_export)
from tests.helpers import GameCase, RootCase, cleanup, template_game


LINES = [
    {"key": "pitch", "text": "The guild needs delvers. Interested?", "once": False, "when": ""},
    {"key": "thanks", "text": "Knew I could count on you.", "once": False, "when": ""},
]
DECISIONS = [
    {"id": "join-the-guild", "after": "pitch", "when": "guild-recruiting"},
]
OPTIONS = [
    {"decision": "join-the-guild", "id": "yes", "text": "Count me in.",
     "check": {"what": "persuasion", "threshold": 12},
     "consequence": "guild-bound", "icon": "guild-mark"},
    {"decision": "join-the-guild", "id": "not-yet"},
    {"decision": "join-the-guild", "id": "never", "text": "Never. Not for any price.",
     "when": "heard-the-rumour"},
]
DIALOG = {"lines": LINES, "decisions": DECISIONS, "options": OPTIONS}


def filled_store(root, dialog=None) -> Store:
    """A store holding one npc with authored dialog and its icon subject."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("ui", "Guild Mark", "guild-mark")
    store.create("npc", "Mara", "mara")
    doc = store.load("mara")
    doc["sections"]["dialog"]["data"] = dialog if dialog is not None else dict(DIALOG)
    store.save(doc)
    return store


def dialog_field(game, key):
    step = next(s for s in game.types["npc"]["steps"] if s["id"] == "dialog")
    return next(f for f in step["fields"] if f.get("key") == key)


class TemplateShape(RootCase):
    def setUp(self):
        self.root = template_game("Decisions")
        self.game = load_game(self.root)

    def test_template_loads_clean(self):
        self.assertEqual(self.game.problems, [])
        self.assertIn("npc", self.game.types)

    def test_dialog_step_declares_the_tables(self):
        step = next(s for s in self.game.types["npc"]["steps"] if s["id"] == "dialog")
        keys = [f.get("key") for f in step["fields"] if f.get("key")]
        self.assertEqual(keys[:3], ["lines", "decisions", "options"])
        self.assertNotIn("choices", keys)

    def test_decisions_columns(self):
        field = dialog_field(self.game, "decisions")
        self.assertEqual(field["kind"], "table")
        self.assertEqual([c["key"] for c in field["columns"]], ["id", "after", "when"])

    def test_options_columns_and_extras(self):
        field = dialog_field(self.game, "options")
        self.assertEqual(field["kind"], "table")
        self.assertEqual([c["key"] for c in field["columns"]],
                         ["decision", "id", "text", "when", "check", "consequence", "icon"])
        by_key = {c["key"]: c for c in field["columns"]}
        self.assertEqual(by_key["text"]["kind"], "text")
        self.assertEqual(by_key["check"]["kind"], "group")
        self.assertEqual([f["key"] for f in by_key["check"]["fields"]], ["what", "threshold"])
        self.assertEqual(by_key["check"]["fields"][1]["kind"], "number")
        self.assertEqual(by_key["icon"]["kind"], "subject")
        self.assertEqual(by_key["icon"]["of"], ["ui"])


class WriteTime(RootCase):
    """The table machinery's own refusals, against the shipped columns."""

    def setUp(self):
        self.root = template_game("Decisions")
        self.game = load_game(self.root)

    def test_well_formed_rows_pass(self):
        check_value(dialog_field(self.game, "decisions"), DECISIONS, "decisions")
        check_value(dialog_field(self.game, "options"), OPTIONS, "options")

    def test_unknown_column_refused(self):
        bad = [dict(OPTIONS[0], wording="Join us.")]
        with self.assertRaisesRegex(ValueError, "no column 'wording'"):
            check_value(dialog_field(self.game, "options"), bad, "options")

    def test_check_threshold_must_be_a_number(self):
        bad = [{"decision": "join-the-guild", "id": "yes",
                "check": {"what": "persuasion", "threshold": "high"}}]
        with self.assertRaisesRegex(ValueError, "want a number"):
            check_value(dialog_field(self.game, "options"), bad, "options")

    def test_wording_must_be_words(self):
        bad = [{"decision": "join-the-guild", "id": "yes", "text": 42}]
        with self.assertRaisesRegex(ValueError, "want words"):
            check_value(dialog_field(self.game, "options"), bad, "options")


class Validation(RootCase):
    """dialog_problems: the dd check sweep over the authored shape."""

    def setUp(self):
        self.root = template_game("Decisions")

    def problems(self, dialog):
        return dialog_problems(filled_store(self.root, dialog))

    def test_clean_dialog_has_no_problems(self):
        self.assertEqual(self.problems(dict(DIALOG)), [])

    def test_no_tables_no_problems(self):
        self.assertEqual(self.problems({"lines": LINES}), [])

    def test_duplicate_decision_id(self):
        dialog = dict(DIALOG, decisions=DECISIONS + [dict(DECISIONS[0])])
        self.assertTrue(any("listed twice" in p and "join-the-guild" in p
                            for p in self.problems(dialog)))

    def test_duplicate_option_id_within_a_decision(self):
        dialog = dict(DIALOG, options=OPTIONS + [{"decision": "join-the-guild", "id": "yes"}])
        self.assertTrue(any("listed twice" in p and "'yes'" in p
                            for p in self.problems(dialog)))

    def test_same_option_id_under_another_decision_is_fine(self):
        dialog = dict(
            DIALOG,
            decisions=DECISIONS + [{"id": "take-the-loaf", "after": "thanks", "when": ""}],
            options=OPTIONS + [{"decision": "take-the-loaf", "id": "yes"},
                               {"decision": "take-the-loaf", "id": "leave-it"}])
        self.assertEqual(self.problems(dialog), [])

    def test_option_naming_no_declared_decision(self):
        dialog = dict(DIALOG, options=OPTIONS + [{"decision": "rob-the-guild", "id": "yes"}])
        self.assertTrue(any("rob-the-guild" in p and "does not declare" in p
                            for p in self.problems(dialog)))

    def test_option_without_a_decision(self):
        dialog = dict(DIALOG, options=OPTIONS + [{"id": "stray"}])
        self.assertTrue(any("does not say which decision" in p
                            for p in self.problems(dialog)))

    def test_decision_with_one_option(self):
        dialog = dict(DIALOG, options=OPTIONS[:1])
        self.assertTrue(any("only one option" in p for p in self.problems(dialog)))

    def test_decision_with_no_options(self):
        dialog = dict(DIALOG, options=[])
        self.assertTrue(any("offers no options" in p for p in self.problems(dialog)))

    def test_after_naming_no_line(self):
        dialog = dict(DIALOG, decisions=[{"id": "join-the-guild", "after": "the-pitch", "when": ""}])
        self.assertTrue(any("after line 'the-pitch'" in p for p in self.problems(dialog)))

    def test_malformed_decision_id(self):
        dialog = dict(DIALOG,
                      decisions=[{"id": "Join The Guild", "after": "", "when": ""}],
                      options=[])
        self.assertTrue(any("malformed" in p for p in self.problems(dialog)))

    def test_empty_option_id(self):
        dialog = dict(DIALOG, options=[{"decision": "join-the-guild", "id": ""},
                                       {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("has no id" in p for p in self.problems(dialog)))

    def test_tables_of_the_wrong_shape(self):
        dialog = dict(DIALOG, decisions={"id": "join-the-guild"})
        self.assertTrue(any("decisions must be a list of rows" in p
                            for p in self.problems(dialog)))

    def test_check_without_threshold(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "check": {"what": "persuasion"}},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("threshold must be a number" in p
                            for p in self.problems(dialog)))

    def test_check_without_what(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "check": {"threshold": 12}},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("does not say what is checked" in p
                            for p in self.problems(dialog)))

    def test_check_not_a_marker(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "check": "persuasion 12"},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("must name what is checked and a threshold" in p
                            for p in self.problems(dialog)))

    def test_consequence_tag_malformed(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "consequence": "A big deal!"},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("consequence tag" in p and "malformed" in p
                            for p in self.problems(dialog)))

    def test_wording_that_is_a_number(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "text": 42},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("its text is not words" in p and "'yes'" in p
                            for p in self.problems(dialog)))

    def test_wording_that_is_a_list(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "text": ["Count", "me", "in."]},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("its text is not words" in p and "'yes'" in p
                            for p in self.problems(dialog)))

    def test_icon_naming_no_subject(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "icon": "missing-mark"},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("names no UI subject" in p for p in self.problems(dialog)))

    def test_icon_naming_a_non_ui_subject(self):
        dialog = dict(DIALOG, options=[
            {"decision": "join-the-guild", "id": "yes", "icon": "mara"},
            {"decision": "join-the-guild", "id": "no"}])
        self.assertTrue(any("names no UI subject" in p for p in self.problems(dialog)))

    def test_problems_name_the_subject(self):
        dialog = dict(DIALOG, options=[])
        self.assertTrue(all(p.startswith("npc/mara: dialog: ")
                            for p in self.problems(dialog)))

    def test_run_check_reports_dialog_problems(self):
        filled_store(self.root, dict(DIALOG, options=[]))
        result = run_check(load_game(self.root), "test")
        self.assertTrue(any("dialog:" in p and "offers no options" in p
                            for p in result["problems"]))

    def test_run_check_clean_of_dialog_problems(self):
        filled_store(self.root)
        result = run_check(load_game(self.root), "test")
        self.assertFalse(any("dialog:" in p for p in result["problems"]))


class FacetDialog(GameCase):
    """A dialog facet (the hero shape) carrying the tables is judged too,
    and data.json carries its tables as authored."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")

    def fill(self, dialog):
        doc = self.store.load("hero")
        doc["facets"]["dialog"] = dialog
        self.store.save(doc)

    def test_facet_tables_are_validated(self):
        self.fill({"lines": LINES, "decisions": DECISIONS, "options": OPTIONS[:1]})
        problems = dialog_problems(self.store)
        self.assertTrue(any(p.startswith("hero/hero: dialog: ") and "only one option" in p
                            for p in problems))

    def test_data_export_carries_facet_tables(self):
        self.fill(dict(DIALOG))
        doc = export_data(self.store)
        hero = next(s for s in doc["subjects"] if s["id"] == "hero")
        self.assertEqual(hero["facets"]["dialog"]["decisions"], DECISIONS)
        self.assertEqual(hero["facets"]["dialog"]["options"], OPTIONS)


class ExportPins(unittest.TestCase):
    """The subject export carries the tables inside the dialog section
    exactly as authored; the lifted `dialog` key stays the lines list."""

    def run_export(self, backend):
        root = template_game("Decisions", backend)
        try:
            store = filled_store(root)
            return store.export("mara")
        finally:
            cleanup(root)

    def test_export_on_sqlite(self):
        self.check_export(self.run_export("sqlite"))

    def test_export_on_files(self):
        self.check_export(self.run_export("files"))

    def check_export(self, exported):
        data = exported["sections"]["dialog"]["data"]
        self.assertEqual(data["decisions"], DECISIONS)
        self.assertEqual(data["options"], OPTIONS)
        self.assertEqual(exported["dialog"], LINES)

    def test_option_wording_rides_the_export(self):
        # The game's ingest derives an option's string key as
        # subject.<subject>.dialog.<decision>.<option> and files under
        # it the wording the export carries on the option's row (issue
        # #432). The row must therefore carry its wording beside the
        # two ids the key derives from; an option with no wording
        # authored yet rides without one.
        exported = self.run_export("sqlite")
        rows = {(r["decision"], r["id"]): r
                for r in exported["sections"]["dialog"]["data"]["options"]}
        self.assertEqual(rows[("join-the-guild", "yes")]["text"], "Count me in.")
        self.assertNotIn("text", rows[("join-the-guild", "not-yet")])


class DecisionNameIndex(RootCase):
    """Issue #1911: data.json carries a decision-name index — each
    authoring subject under its type/id, with its decision ids and
    their option ids in authored order — so a game's condition checker
    can confirm a picked target exists in the one document it loads.
    The tables themselves stay in the subject document, and dd check's
    staleness read covers the index."""

    def setUp(self):
        self.root = template_game("Decisions")
        self.store = filled_store(self.root)

    def test_the_export_carries_the_index(self):
        doc = export_data(self.store)
        self.assertEqual(doc["decisions"],
                         {"npc/mara": {"join-the-guild": ["yes", "not-yet", "never"]}})
        _path, written = write_data_export(self.store)
        self.assertEqual(written["decisions"], doc["decisions"])
        self.assertEqual(export_problems(self.store), [])

    def test_a_subject_with_no_decisions_is_absent(self):
        doc = export_data(self.store)
        self.assertNotIn("ui/guild-mark", doc["decisions"])

    def test_renaming_an_option_makes_the_export_stale(self):
        write_data_export(self.store)
        self.assertEqual(export_problems(self.store), [])
        doc = self.store.load("mara")
        doc["sections"]["dialog"]["data"]["options"][0]["id"] = "gladly"
        self.store.save(doc)
        self.assertEqual(export_problems(self.store),
                         ["the data export is out of date: run dd data export"])
        write_data_export(self.store)
        self.assertEqual(export_problems(self.store), [])
        self.assertEqual(export_data(self.store)["decisions"],
                         {"npc/mara": {"join-the-guild": ["gladly", "not-yet", "never"]}})

    def test_editing_option_text_leaves_the_export_current(self):
        # The tables' wording rides the subject document, not data.json:
        # rewording an option changes nothing the data export carries.
        write_data_export(self.store)
        doc = self.store.load("mara")
        doc["sections"]["dialog"]["data"]["options"][0]["text"] = "Gladly, and twice over."
        self.store.save(doc)
        self.assertEqual(export_problems(self.store), [])


if __name__ == "__main__":
    unittest.main()
