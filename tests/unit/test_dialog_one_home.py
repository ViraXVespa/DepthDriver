"""One home per fact (issue #1952): the Dialog step is the single home
for dialog lines, and the markers section is the single home for a
record's marker list.

The starter npc type used to declare dialog lines twice — a `dialog`
facet and the Dialog step — and the two exports each carried a
different one: `export_data` (data.json) carried the facet copy while
`Store.export` lifted the step's lines. The owner ruling of
2026-12-13 settled the home: the step, whose approvals and gates the
lines keep. The starter types no longer declare the facet; data.json
lifts the step's lines the same way the per-subject export does; and
`dd check` reports a record still holding the fact in a retired home
(dialog in an undeclared facet, markers in a facet or at top level),
so the data is moved, never silently dropped.
"""
import unittest

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import (dialog_problems, export_data, marker_home_problems,
                              set_field)
from depthdriver.imaging.markergate import markers_from_subject, validate_markers
from tests.helpers import GameCase, cleanup, template_game

CAST = ["character", "npc", "boss", "enemy", "sub-boss"]
STEP_LINES = [{"key": "hello", "text": "Hi from the step", "once": False, "when": ""}]
FACET_LINES = [{"key": "hello", "text": "Hi from the facet", "once": False, "when": ""}]
MARKERS_A = [{"name": "eye", "probes": [{"kind": "share", "colour": [255, 0, 0]}]}]
MARKERS_B = [{"name": "mouth", "probes": [{"kind": "blob", "colour": [0, 0, 255]}]}]


class StarterDeclarations(unittest.TestCase):
    """The starter cast declares each fact in exactly one home."""

    def setUp(self):
        self.root = template_game("T")
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_no_cast_type_declares_a_dialog_facet(self):
        self.assertEqual(self.game.problems, [])
        for t in CAST:
            self.assertNotIn("dialog", self.game.facets(t), t)
            self.assertEqual(self.game.facets(t), ["lore", "tags"], t)

    def test_every_cast_type_declares_the_dialog_step_with_a_lines_table(self):
        for t in CAST:
            self.assertIn("dialog", self.game.steps(t), t)
            spec = self.game.step_spec(t, "dialog")
            lines = next(f for f in spec["fields"] if f["key"] == "lines")
            self.assertEqual(lines["kind"], "table", t)
            self.assertEqual([c["key"] for c in lines["columns"]],
                             ["key", "text", "once", "when"], t)

    def test_blank_cast_records_start_without_a_dialog_facet(self):
        store = Store(self.game, Layout.real(self.game))
        for t in CAST:
            sid = f"test-{t}"
            store.create(t, f"Test {t}", sid)
            self.assertEqual(store.load(sid)["facets"], {"lore": {}, "tags": []}, t)


class OneHomeWrites(unittest.TestCase):
    """Writes land in the one home, through the shared data layer."""

    def setUp(self):
        self.root = template_game("T")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("npc", "Wren", "wren")

    def tearDown(self):
        cleanup(self.root)

    def test_the_step_path_writes_the_home(self):
        doc = set_field(self.store, "npc", "wren", "sections.dialog.lines", STEP_LINES)
        self.assertEqual(doc["sections"]["dialog"]["data"]["lines"], STEP_LINES)
        self.assertNotIn("dialog", doc["facets"])

    def test_the_retired_facet_path_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            set_field(self.store, "npc", "wren", "dialog.lines", FACET_LINES)
        self.assertIn("no facet 'dialog'", str(caught.exception))
        doc = self.store.load("wren")
        self.assertNotIn("dialog", doc["facets"])


class TwoHomesSeeded(unittest.TestCase):
    """A record written before the ruling, holding both homes."""

    def setUp(self):
        self.root = template_game("T")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("npc", "Wren", "wren")

    def tearDown(self):
        cleanup(self.root)

    def seed(self, facet_lines=None, step_lines=None):
        doc = self.store.load("wren")
        if facet_lines is not None:
            doc["facets"]["dialog"] = {"lines": facet_lines}
        if step_lines is not None:
            doc["sections"]["dialog"]["data"]["lines"] = step_lines
        self.store.save(doc)

    def test_check_reports_two_homes_with_different_values(self):
        self.seed(facet_lines=FACET_LINES, step_lines=STEP_LINES)
        problems = [p for p in dialog_problems(self.store) if "retired home" in p]
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].startswith("npc/wren: dialog:"))
        self.assertIn("differ from the step's", problems[0])

    def test_check_reports_a_facet_only_record(self):
        self.seed(facet_lines=FACET_LINES)
        problems = [p for p in dialog_problems(self.store) if "retired home" in p]
        self.assertEqual(len(problems), 1)
        self.assertNotIn("differ", problems[0])

    def test_check_reports_equal_lines_as_a_copy_to_remove(self):
        self.seed(facet_lines=STEP_LINES, step_lines=STEP_LINES)
        problems = [p for p in dialog_problems(self.store) if "retired home" in p]
        self.assertEqual(len(problems), 1)
        self.assertIn("already holds the same lines", problems[0])

    def test_both_exports_carry_the_step_lines(self):
        self.seed(facet_lines=FACET_LINES, step_lines=STEP_LINES)
        doc = export_data(self.store)
        wren = next(s for s in doc["subjects"] if s["id"] == "wren")
        self.assertEqual(wren["dialog"], STEP_LINES)
        self.assertNotIn("dialog", wren["facets"])
        exported = self.store.export("wren")
        self.assertEqual(exported["dialog"], STEP_LINES)
        self.assertEqual(wren["dialog"], exported["dialog"])

    def test_a_facet_only_record_exports_no_lines(self):
        # The facet's lines are not carried anywhere; the record is
        # reported by the check above, never silently dropped.
        self.seed(facet_lines=FACET_LINES)
        doc = export_data(self.store)
        wren = next(s for s in doc["subjects"] if s["id"] == "wren")
        self.assertNotIn("dialog", wren)
        self.assertNotIn("dialog", wren["facets"])
        self.assertEqual(self.store.export("wren")["dialog"], [])


class FacetTypeKeepsItsHome(GameCase):
    """A custom type that declares its dialog as a facet (the hero
    shape) keeps that home: no retired-home problem, and data.json
    carries its facet as authored."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        doc = self.store.load("hero")
        doc["facets"]["dialog"] = {"lines": FACET_LINES}
        self.store.save(doc)

    def test_no_home_problem_for_a_declared_facet(self):
        problems = dialog_problems(self.store)
        self.assertFalse(any("retired home" in p or "two homes" in p
                             for p in problems))

    def test_data_export_carries_the_facet(self):
        doc = export_data(self.store)
        hero = next(s for s in doc["subjects"] if s["id"] == "hero")
        self.assertEqual(hero["facets"]["dialog"]["lines"], FACET_LINES)


class MarkerHomes(unittest.TestCase):
    """The markers section is the marker list's one home."""

    def setUp(self):
        self.root = template_game("T")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("npc", "Wren", "wren")

    def tearDown(self):
        cleanup(self.root)

    def seed(self, section=None, facet=None, top=None):
        doc = self.store.load("wren")
        if section is not None:
            doc["sections"]["markers"] = {"data": {"markers": section}}
        if facet is not None:
            doc["facets"]["markers"] = facet
        if top is not None:
            doc["markers"] = top
        self.store.save(doc)
        return self.store.load("wren")

    def test_section_only_is_clean(self):
        doc = self.seed(section=MARKERS_A)
        self.assertEqual(marker_home_problems(self.store), [])
        self.assertEqual(markers_from_subject(doc), validate_markers(MARKERS_A))

    def test_facet_only_is_reported_and_still_read(self):
        doc = self.seed(facet=MARKERS_A)
        problems = marker_home_problems(self.store)
        self.assertEqual(len(problems), 1)
        self.assertIn("markers facet", problems[0])
        self.assertIn("retired home", problems[0])
        # Not silently dropped: the gate still reads the list while
        # the section is absent.
        self.assertEqual(markers_from_subject(doc), validate_markers(MARKERS_A))

    def test_section_and_facet_differing_is_reported(self):
        doc = self.seed(section=MARKERS_A, facet=MARKERS_B)
        problems = marker_home_problems(self.store)
        self.assertEqual(len(problems), 1)
        self.assertIn("differ from the section's list", problems[0])
        # The section is the home the gate reads.
        self.assertEqual(markers_from_subject(doc), validate_markers(MARKERS_A))

    def test_two_retired_homes_differing_is_reported(self):
        self.seed(facet=MARKERS_A, top=MARKERS_B)
        problems = marker_home_problems(self.store)
        self.assertEqual(len(problems), 1)
        self.assertIn("two retired homes", problems[0])


if __name__ == "__main__":
    unittest.main()
