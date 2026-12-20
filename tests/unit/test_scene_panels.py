"""Story scenes: the panel graph is validated by `dd check` (issue #2120).

`dd check` judged a scene's decision graph and its speakers, but never
its panels — the scene's visual spine. Duplicate panel ids, a beat
naming a panel no panel row declares, and a variant set naming an
undeclared panel all passed clean, and the first surface to learn
about them was the game at runtime. These tests pin the panel-graph
checks in dialog_problems: panel ids unique within the scene, and
every panel named by a beat or a variant set declared — including on
a scene that carries no decisions at all.
"""
from __future__ import annotations

import unittest

from depthdriver.config.load import load_game
from depthdriver.core.check import run_check
from depthdriver.core.store import Layout, Store
from depthdriver.data import dialog_problems
from depthdriver.data import _scene_panel_problems
from tests.helpers import RootCase, template_game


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
     "lines": ["scene.caught.1"], "decision": "", "when": "", "variant": ""},
    {"panel": "", "speaker": "", "player": True,
     "lines": ["scene.reply.1"], "decision": "", "when": "", "variant": ""},
]
VARIANTS = [{"name": "with-bread", "when": "has_bread", "panels": ["bins", "caught"]}]


def filled_store(root, panels=None, beats=None, variants=None) -> Store:
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    doc["sections"]["panels"]["data"] = {
        "panels": PANELS if panels is None else panels}
    doc["sections"]["script"]["data"] = {
        "beats": BEATS if beats is None else beats}
    doc["sections"]["variants"]["data"] = {
        "variants": VARIANTS if variants is None else variants}
    store.save(doc)
    return store


class PanelGraph(RootCase):
    def setUp(self):
        self.root = template_game("Scene panels")

    def problems(self, **kw):
        return dialog_problems(filled_store(self.root, **kw))

    def test_clean_scene_has_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_duplicate_panel_id(self):
        problems = self.problems(panels=PANELS + [dict(PANELS[0])])
        self.assertTrue(any("panel 'bins' is listed twice" in p
                            and p.startswith(
                                "story-scene/caught-at-the-bins: panels: ")
                            for p in problems), problems)

    def test_panel_row_with_no_id(self):
        problems = self.problems(panels=PANELS + [{"description": "No id."}])
        self.assertTrue(any("a panel has no id" in p for p in problems),
                        problems)

    def test_beat_naming_an_undeclared_panel(self):
        beats = BEATS + [{"panel": "nowhere", "speaker": "", "player": False,
                          "lines": [], "decision": "", "when": "",
                          "variant": ""}]
        problems = self.problems(beats=beats)
        self.assertTrue(any("beat 4 names panel 'nowhere'" in p
                            and "does not declare" in p
                            and ": script: " in p
                            for p in problems), problems)

    def test_beat_panel_judged_without_any_decisions(self):
        # The reproduction's scene carried no decision tables; the panel
        # check must not hide behind the decision gate.
        beats = [{"panel": "nowhere", "speaker": "", "player": False,
                  "lines": ["scene.nowhere.1"]}]
        problems = self.problems(beats=beats)
        self.assertTrue(any("names panel 'nowhere'" in p for p in problems),
                        problems)

    def test_blank_beat_panel_names_nothing(self):
        beats = [{"panel": "", "speaker": "", "player": False,
                  "lines": ["scene.hold.1"]}]
        self.assertEqual(self.problems(beats=beats), [])

    def test_variant_set_naming_an_undeclared_panel(self):
        variants = [{"name": "with-bread", "when": "has_bread",
                     "panels": ["bins", "ghost-panel"]}]
        problems = self.problems(variants=variants)
        self.assertTrue(any("variant set 'with-bread' names panel "
                            "'ghost-panel'" in p
                            and "does not declare" in p
                            and ": variants: " in p
                            for p in problems), problems)

    def test_variant_set_with_no_panels_table_at_all(self):
        problems = self.problems(panels=[])
        self.assertTrue(any("names panel 'bins'" in p for p in problems),
                        problems)

    def test_camera_value_outside_the_vocabulary_is_a_problem(self):
        panels = [dict(PANELS[0], shot_size="enormous"), PANELS[1]]
        problems = self.problems(panels=panels)
        self.assertTrue(any("panel 'bins' names shot_size 'enormous'" in p
                            and "camera vocabulary does not hold" in p
                            and ": panels: " in p
                            for p in problems), problems)

    def test_camera_values_in_the_vocabulary_are_clean(self):
        panels = [dict(PANELS[0], shot_size="wide", angle="low",
                       camera_move="push-in", camera_speed="slow"),
                  PANELS[1]]
        self.assertEqual(self.problems(panels=panels), [])

    def test_run_check_reports_panel_problems(self):
        filled_store(self.root, panels=PANELS + [dict(PANELS[1])])
        result = run_check(load_game(self.root), "test")
        self.assertTrue(any("panel 'caught' is listed twice" in p
                            for p in result["problems"]), result["problems"])


class PanelGraphShapes(unittest.TestCase):
    """The helper's own shapes, read straight off a record dict."""

    def test_variant_panels_as_one_per_line_string(self):
        doc = {"sections": {
            "panels": {"data": {"panels": [{"id": "bins"}]}},
            "variants": {"data": {"variants": [
                {"name": "v", "panels": "bins\nghost-panel\n"}]}},
        }}
        problems = _scene_panel_problems(doc)
        self.assertTrue(any("ghost-panel" in p for _w, p in problems),
                        problems)
        self.assertFalse(any("'bins'" in p and "does not declare" in p
                             for _w, p in problems), problems)

    def test_no_sections_no_problems(self):
        self.assertEqual(_scene_panel_problems({}), [])
        self.assertEqual(_scene_panel_problems({"sections": {}}), [])


if __name__ == "__main__":
    unittest.main()
