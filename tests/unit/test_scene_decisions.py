"""Scene-native decision points (issue #331, docs/design/dialogue-choices.md,
"Decisions in story scenes").

The story-scene type's script step carries two tables beside `beats`:
`decisions` (the points in the scene where the player decides) and
`options` (the alternatives a decision offers, with the dialog extras).
A beat naming a decision IS that decision point — a scene decision has
no `after`, its position is the beat — and a branch is a run of beats
whose `when` names a condition on what was picked. These tests pin the
template's shape, the write-time refusals the table machinery already
gives, the `dd check` validation (the dialog list widened to the script
section, plus the scene rules over the beats), the round trip on both
storage backends, a `picked` leaf resolving a scene decision through
the one index, and the export carrying the tables exactly as authored.
The vocabulary is decision / option / picked; no table or field here is
named with the word the settlement retired.
"""
from __future__ import annotations

import unittest

from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import (check_value, dialog_decisions, dialog_problems,
                              export_data, export_problems,
                              subject_reference_problems)
from depthdriver.data.progression import progression_problems
from depthdriver.data import write_data_export
from depthdriver.config.schema import validate as validate_schema
from tests.helpers import RootCase, cleanup, template_game


PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": ["guild-receptionist"], "player": "over-shoulder", "framing": "close two-shot"},
]
BEATS = [
    {"panel": "bins", "speaker": "", "player": False,
     "lines": ["scene.bins.1"], "decision": "", "when": "", "variant": ""},
    {"panel": "caught", "speaker": "", "player": False,
     "lines": [], "decision": "caught", "when": "", "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.run.1"], "decision": "", "when": "ran-from-the-bins", "variant": ""},
    {"panel": "caught", "speaker": "guild-receptionist", "player": False,
     "lines": ["scene.stay.1"], "decision": "", "when": "stayed-at-the-bins", "variant": ""},
]
DECISIONS = [
    {"id": "caught", "when": ""},
]
OPTIONS = [
    {"decision": "caught", "id": "run", "text": "Run for it."},
    {"decision": "caught", "id": "stay-quiet",
     "check": {"what": "nerve", "threshold": 10},
     "consequence": "bold", "icon": "guild-mark"},
]
SCRIPT = {"beats": BEATS, "decisions": DECISIONS, "options": OPTIONS}


def filled_store(root, script=None) -> Store:
    """A store holding one story scene with an authored script, its
    speaker, and the icon subject its option names."""
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("ui", "Guild Mark", "guild-mark")
    store.create("npc", "Guild Receptionist", "guild-receptionist")
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    doc["sections"]["panels"]["data"] = {"panels": PANELS}
    doc["sections"]["script"]["data"] = script if script is not None else dict(SCRIPT)
    store.save(doc)
    return store


def script_field(game, key):
    step = next(s for s in game.types["story-scene"]["steps"] if s["id"] == "script")
    return next(f for f in step["fields"] if f.get("key") == key)


class TemplateShape(RootCase):
    def setUp(self):
        self.root = template_game("Scene decisions")
        self.game = load_game(self.root)

    def test_template_loads_clean(self):
        self.assertEqual(self.game.problems, [])
        self.assertIn("story-scene", self.game.types)

    def test_script_step_declares_the_tables(self):
        step = next(s for s in self.game.types["story-scene"]["steps"] if s["id"] == "script")
        keys = [f.get("key") for f in step["fields"] if f.get("key")]
        self.assertEqual(keys[:3], ["beats", "decisions", "options"])
        self.assertNotIn("choices", keys)

    def test_decisions_columns_have_no_after(self):
        field = script_field(self.game, "decisions")
        self.assertEqual(field["kind"], "table")
        self.assertEqual([c["key"] for c in field["columns"]], ["id", "when"])

    def test_options_columns_and_extras(self):
        field = script_field(self.game, "options")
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

    def test_beats_carry_the_decision_and_when_columns(self):
        beats = script_field(self.game, "beats")
        by_key = {c["key"]: c for c in beats["columns"]}
        self.assertEqual(by_key["decision"]["kind"], "text")
        self.assertEqual(by_key["when"]["kind"], "text")


class WriteTime(RootCase):
    """The table machinery's own refusals, against the shipped columns."""

    def setUp(self):
        self.root = template_game("Scene decisions")
        self.game = load_game(self.root)

    def test_well_formed_rows_pass(self):
        check_value(script_field(self.game, "decisions"), DECISIONS, "decisions")
        check_value(script_field(self.game, "options"), OPTIONS, "options")
        check_value(script_field(self.game, "beats"), BEATS, "beats")

    def test_a_scene_decision_has_no_after_column(self):
        bad = [dict(DECISIONS[0], after="bins")]
        with self.assertRaisesRegex(ValueError, "no column 'after'"):
            check_value(script_field(self.game, "decisions"), bad, "decisions")

    def test_unknown_beat_column_refused(self):
        bad = [dict(BEATS[0], jump="stay-quiet")]
        with self.assertRaisesRegex(ValueError, "no column 'jump'"):
            check_value(script_field(self.game, "beats"), bad, "beats")


class Validation(RootCase):
    """dialog_problems over a scene's script: the dialog list widened,
    plus the scene rules over the beats."""

    def setUp(self):
        self.root = template_game("Scene decisions")

    def problems(self, script):
        return dialog_problems(filled_store(self.root, script))

    def test_clean_scene_has_no_problems(self):
        self.assertEqual(self.problems(dict(SCRIPT)), [])

    def test_no_tables_no_problems(self):
        self.assertEqual(self.problems({"beats": [
            {"panel": "bins", "speaker": "", "player": False,
             "lines": ["scene.bins.1"], "decision": "", "when": "", "variant": ""}]}), [])

    def test_duplicate_decision_id(self):
        script = dict(SCRIPT, decisions=DECISIONS + [dict(DECISIONS[0])])
        self.assertTrue(any("listed twice" in p and "caught" in p
                            for p in self.problems(script)))

    def test_option_naming_no_declared_decision(self):
        script = dict(SCRIPT, options=OPTIONS + [{"decision": "ambushed", "id": "run"}])
        self.assertTrue(any("ambushed" in p and "this scene does not declare" in p
                            for p in self.problems(script)))

    def test_decision_with_one_option(self):
        script = dict(SCRIPT, options=OPTIONS[:1])
        self.assertTrue(any("only one option" in p for p in self.problems(script)))

    def test_decision_with_no_options(self):
        script = dict(SCRIPT, options=[])
        self.assertTrue(any("offers no options" in p for p in self.problems(script)))

    def test_malformed_decision_id(self):
        script = dict(SCRIPT,
                      decisions=[{"id": "Caught Out", "when": ""}],
                      options=[])
        self.assertTrue(any("malformed" in p for p in self.problems(script)))

    def test_a_scene_decision_carrying_an_after(self):
        script = dict(SCRIPT, decisions=[{"id": "caught", "after": "bins", "when": ""}])
        self.assertTrue(any("takes no after" in p for p in self.problems(script)))

    def test_check_without_threshold(self):
        script = dict(SCRIPT, options=[
            {"decision": "caught", "id": "run", "check": {"what": "nerve"}},
            {"decision": "caught", "id": "stay-quiet"}])
        self.assertTrue(any("threshold must be a number" in p
                            for p in self.problems(script)))

    def test_consequence_tag_malformed(self):
        script = dict(SCRIPT, options=[
            {"decision": "caught", "id": "run", "consequence": "A big deal!"},
            {"decision": "caught", "id": "stay-quiet"}])
        self.assertTrue(any("consequence tag" in p and "malformed" in p
                            for p in self.problems(script)))

    def test_wording_that_is_not_words(self):
        # The dialog list widened to the script section judges a scene
        # option's wording shape too (issue #432's amendment).
        script = dict(SCRIPT, options=[
            {"decision": "caught", "id": "run", "text": 42},
            {"decision": "caught", "id": "stay-quiet"}])
        self.assertTrue(any("its text is not words" in p and "'run'" in p
                            for p in self.problems(script)))

    def test_icon_naming_no_subject(self):
        script = dict(SCRIPT, options=[
            {"decision": "caught", "id": "run", "icon": "missing-mark"},
            {"decision": "caught", "id": "stay-quiet"}])
        self.assertTrue(any("names no UI subject" in p for p in self.problems(script)))

    def test_icon_is_reported_once(self):
        # The icon is dialog_problems' to report; the subject-reference
        # sweep does not walk the decisions/options tables, so a bad icon
        # is not reported twice — while the beats' speaker, on the same
        # step, is still the sweep's to judge.
        script = dict(SCRIPT, options=[
            {"decision": "caught", "id": "run", "icon": "missing-mark"},
            {"decision": "caught", "id": "stay-quiet"}])
        store = filled_store(self.root, script)
        self.assertTrue(any("names no UI subject" in p for p in dialog_problems(store)))
        self.assertFalse(any("missing-mark" in p
                             for p in subject_reference_problems(store)))
        bad_speaker = dict(SCRIPT, beats=[
            dict(BEATS[0], speaker="no-such-person")] + BEATS[1:])
        doc = store.load("caught-at-the-bins")
        doc["sections"]["script"]["data"] = bad_speaker
        store.save(doc)
        self.assertTrue(any("no-such-person" in p
                            for p in subject_reference_problems(store)))

    def test_beat_naming_no_declared_decision(self):
        script = dict(SCRIPT, beats=BEATS + [
            {"panel": "caught", "speaker": "", "player": False, "lines": [],
             "decision": "ambushed", "when": "", "variant": ""}])
        self.assertTrue(any("beat 5 names decision 'ambushed'" in p
                            and "does not declare" in p
                            for p in self.problems(script)))

    def test_beat_naming_a_decision_with_no_tables_at_all(self):
        script = {"beats": [
            {"panel": "bins", "speaker": "", "player": False, "lines": [],
             "decision": "caught", "when": "", "variant": ""}]}
        self.assertTrue(any("beat 1 names decision 'caught'" in p
                            and "does not declare" in p
                            for p in self.problems(script)))

    def test_decision_named_by_no_beat(self):
        script = dict(SCRIPT, beats=[b for b in BEATS if not b["decision"]])
        self.assertTrue(any("decision 'caught' is named by no beat" in p
                            for p in self.problems(script)))

    def test_decision_named_by_two_beats(self):
        script = dict(SCRIPT, beats=BEATS + [
            {"panel": "bins", "speaker": "", "player": False, "lines": [],
             "decision": "caught", "when": "", "variant": ""}])
        self.assertTrue(any("decision 'caught' is named by beats 2 and 5" in p
                            for p in self.problems(script)))

    def test_decision_beat_carrying_lines(self):
        script = dict(SCRIPT, beats=[
            BEATS[0],
            dict(BEATS[1], lines=["scene.caught.1"]),
            BEATS[2], BEATS[3]])
        self.assertTrue(any("beat 2 names decision 'caught' and also carries lines" in p
                            for p in self.problems(script)))

    def test_problems_name_the_subject(self):
        script = dict(SCRIPT, options=[])
        self.assertTrue(all(p.startswith("story-scene/caught-at-the-bins: script: ")
                            for p in self.problems(script)))

    def test_run_check_reports_scene_problems(self):
        filled_store(self.root, dict(SCRIPT, options=[]))
        result = run_check(load_game(self.root), "test")
        self.assertTrue(any("script:" in p and "offers no options" in p
                            for p in result["problems"]))

    def test_run_check_clean_of_scene_problems(self):
        filled_store(self.root)
        result = run_check(load_game(self.root), "test")
        self.assertFalse(any("script:" in p for p in result["problems"]))


class RoundTrip(unittest.TestCase):
    """The authored script survives the store on both backends, and the
    decision index reads the scene's tables."""

    def check_backend(self, backend):
        root = template_game("Scene decisions", backend)
        try:
            store = filled_store(root)
            doc = store.load("caught-at-the-bins")
            self.assertEqual(doc["sections"]["script"]["data"], SCRIPT)
            self.assertEqual(dialog_decisions(store),
                             {("story-scene", "caught-at-the-bins"):
                              {"caught": ["run", "stay-quiet"]}})
        finally:
            cleanup(root)

    def test_round_trip_on_sqlite(self):
        self.check_backend("sqlite")

    def test_round_trip_on_files(self):
        self.check_backend("files")


PICKED_PROGRESSION = """schema: dd.progression/1
flags: []
conditions:
- id: ran-from-the-bins
  picked: {subject: story-scene/caught-at-the-bins, decision: caught, option: run}
- id: stayed-at-the-bins
  picked: {subject: story-scene/caught-at-the-bins, decision: caught, option: stay-quiet}
"""


class PickedLeaf(RootCase):
    """A picked leaf naming a scene subject resolves through the same
    index as a dialog pick — one leaf, no second dialect."""

    def setUp(self):
        self.root = template_game("Scene decisions")
        self.store = filled_store(self.root)
        self.rewrite(PICKED_PROGRESSION)

    def rewrite(self, text):
        (self.root / "depthdriver" / "progression.yaml").write_text(text, encoding="utf-8")

    def test_check_is_quiet_and_the_export_carries_the_leaf(self):
        self.assertEqual(progression_problems(self.store), [])
        _path, doc = write_data_export(self.store)
        self.assertEqual(validate_schema(doc, "data-export", "data export"), [])
        by_id = {c["id"]: c for c in doc["conditions"]}
        self.assertEqual(by_id["ran-from-the-bins"]["picked"],
                         {"subject": "story-scene/caught-at-the-bins",
                          "decision": "caught", "option": "run"})

    def test_a_dangling_option_is_refused(self):
        self.rewrite(PICKED_PROGRESSION.replace("option: run", "option: maybe"))
        problems = progression_problems(self.store)
        self.assertTrue(any("offers no option 'maybe'" in p for p in problems), problems)

    def test_a_dangling_decision_is_refused(self):
        self.rewrite(PICKED_PROGRESSION.replace("decision: caught, option: run",
                                                "decision: ambushed, option: run"))
        problems = progression_problems(self.store)
        self.assertTrue(any("declares no decision 'ambushed'" in p
                            for p in problems), problems)

    def test_a_scene_without_decisions_is_refused(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["script"]["data"] = {"beats": BEATS}
        self.store.save(doc)
        problems = progression_problems(self.store)
        self.assertTrue(any("declares no decisions" in p for p in problems), problems)


class DecisionNameIndex(RootCase):
    """Issue #1911: a scene's decisions join data.json's decision-name
    index like a dialog's — the scene under its type/id, its decision
    ids with their option ids — while its script stays in the subject
    document. The staleness read covers the scene's names too."""

    def setUp(self):
        self.root = template_game("Scene decisions")
        self.store = filled_store(self.root)

    def test_the_export_indexes_the_scene(self):
        doc = export_data(self.store)
        self.assertEqual(doc["decisions"],
                         {"story-scene/caught-at-the-bins":
                          {"caught": ["run", "stay-quiet"]}})
        _path, written = write_data_export(self.store)
        self.assertEqual(validate_schema(written, "data-export", "data export"), [])
        self.assertEqual(export_problems(self.store), [])

    def test_renaming_a_scene_option_makes_the_export_stale(self):
        write_data_export(self.store)
        self.assertEqual(export_problems(self.store), [])
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["script"]["data"]["options"][0]["id"] = "bolt"
        self.store.save(doc)
        self.assertEqual(export_problems(self.store),
                         ["the data export is out of date: run dd data export"])


class ExportPins(unittest.TestCase):
    """The subject export carries the tables inside the script section
    exactly as authored; a scene declaring no decisions exports its
    script without them. No lifted key is added for the tables."""

    def run_export(self, backend, script=None):
        root = template_game("Scene decisions", backend)
        try:
            store = filled_store(root, script)
            return store.export("caught-at-the-bins")
        finally:
            cleanup(root)

    def check_export(self, exported):
        data = exported["sections"]["script"]["data"]
        self.assertEqual(data["decisions"], DECISIONS)
        self.assertEqual(data["options"], OPTIONS)
        self.assertEqual(data["beats"], BEATS)

    def test_export_on_sqlite(self):
        self.check_export(self.run_export("sqlite"))

    def test_export_on_files(self):
        self.check_export(self.run_export("files"))

    def test_export_without_decisions(self):
        script = {"beats": [
            {"panel": "bins", "speaker": "", "player": False,
             "lines": ["scene.bins.1"], "decision": "", "when": "", "variant": ""}]}
        for backend in ("sqlite", "files"):
            exported = self.run_export(backend, script)
            data = exported["sections"]["script"]["data"]
            self.assertNotIn("decisions", data)
            self.assertNotIn("options", data)
            self.assertEqual(data["beats"], script["beats"])

    def test_data_export_shape_unchanged(self):
        # data.json carries facets, links, pair records and the progression
        # definitions: the tables ride the subject document, not a new key.
        root = template_game("Scene decisions")
        try:
            store = filled_store(root)
            doc = export_data(store)
            scene = next(s for s in doc["subjects"] if s["id"] == "caught-at-the-bins")
            self.assertEqual(set(scene), {"id", "type", "name", "facets", "links", "pair_records"})
        finally:
            cleanup(root)


if __name__ == "__main__":
    unittest.main()
