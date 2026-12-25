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
     "lines": ["scene.caught.1"], "decision": "", "when": "", "variant": ""},
    {"panel": "", "speaker": "", "player": True,
     "lines": ["scene.reply.1"], "decision": "", "when": "", "variant": ""},
]
VARIANTS = [{"name": "with-bread", "when": "has_bread", "panels": ["bins", "caught"]}]


def filled_store(root, panels=None, beats=None, variants=None,
                 environments=None, placements=None, props=None,
                 parts=None, forms=None, entities=None,
                 animations=None, details=None, lettering=None,
                 fills=None, locks=None) -> Store:
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    panel_data = {"panels": PANELS if panels is None else panels}
    if environments is not None:
        panel_data["environments"] = environments
    if placements is not None:
        panel_data["placements"] = placements
    if props is not None:
        panel_data["props"] = props
    if parts is not None:
        panel_data["parts"] = parts
    if forms is not None:
        panel_data["forms"] = forms
    if entities is not None:
        panel_data["entities"] = entities
    if animations is not None:
        panel_data["animations"] = animations
    if details is not None:
        panel_data["details"] = details
    if lettering is not None:
        panel_data["lettering"] = lettering
    if fills is not None:
        panel_data["fills"] = fills
    if locks is not None:
        panel_data["locks"] = locks
    doc["sections"]["panels"]["data"] = panel_data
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


class TransitionGraph(RootCase):
    """A panel row's authored transition into it (issue #2544) is
    judged the way its camera values are: a kind outside the
    vocabulary, a length standing on a kind that takes none, and a
    dissolve or fade with no length the join leg can read are each
    a problem in plain words."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        # A fresh root per call: several cases in one test each build
        # their own scene, and a subject id stands once per game.
        root = template_game(f"Scene transitions {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_authored_transitions_in_the_vocabulary_are_clean(self):
        panels = [PANELS[0],
                  dict(PANELS[1], transition="dissolve",
                       transition_seconds=0.5)]
        self.assertEqual(self.problems(panels=panels), [])
        panels = [dict(PANELS[0], transition="match"),
                  dict(PANELS[1], transition="fade", transition_seconds=1)]
        self.assertEqual(self.problems(panels=panels), [])
        panels = [dict(PANELS[0], transition="cut"), PANELS[1]]
        self.assertEqual(self.problems(panels=panels), [])

    def test_a_transition_outside_the_vocabulary_is_a_problem(self):
        panels = [PANELS[0], dict(PANELS[1], transition="swirl")]
        problems = self.problems(panels=panels)
        self.assertTrue(any("panel 'caught' names transition 'swirl'" in p
                            and "transition vocabulary does not hold" in p
                            for p in problems), problems)

    def test_a_length_on_a_kind_that_takes_none_is_a_problem(self):
        for kind in ("cut", "match"):
            panels = [PANELS[0], dict(PANELS[1], transition=kind,
                                      transition_seconds=0.5)]
            problems = self.problems(panels=panels)
            self.assertTrue(any(f"transition {kind!r} takes no length" in p
                                for p in problems), (kind, problems))

    def test_a_dissolve_or_fade_with_no_length_is_a_problem(self):
        for kind in ("dissolve", "fade"):
            panels = [PANELS[0], dict(PANELS[1], transition=kind)]
            problems = self.problems(panels=panels)
            self.assertTrue(any(f"names transition {kind!r} with no length"
                                in p for p in problems), (kind, problems))

    def test_a_transition_length_that_is_no_number_is_a_problem(self):
        for bad in ("soon", 0, -1):
            panels = [PANELS[0], dict(PANELS[1], transition="dissolve",
                                      transition_seconds=bad)]
            problems = self.problems(panels=panels)
            self.assertTrue(any("is not a number of seconds more than none"
                                in p for p in problems), (bad, problems))

    def test_a_length_with_no_transition_names_nothing(self):
        panels = [PANELS[0], dict(PANELS[1], transition_seconds=0.5)]
        problems = self.problems(panels=panels)
        self.assertTrue(any("names a transition length" in p
                            and "no transition" in p
                            for p in problems), problems)


class ReferenceGraph(RootCase):
    """A panel row's reference to another row (issue #2566) is
    judged like the rest of the panel graph: the source must be a
    panel the scene declares, a row cannot stand as itself, the
    chain of references cannot circle, and a stated difference with
    no source names nothing."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene references {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_reference_to_a_declared_panel_is_clean(self):
        panels = [PANELS[0],
                  dict(PANELS[1], same_as="bins",
                       changes="the figure has gone; the bins stand "
                               "as they were")]
        self.assertEqual(self.problems(panels=panels), [])

    def test_a_reference_chain_is_clean(self):
        panels = [PANELS[0],
                  dict(PANELS[1], same_as="bins"),
                  {"id": "offer", "same_as": "caught",
                   "changes": "her arms are unfolded now"}]
        self.assertEqual(self.problems(panels=panels), [])

    def test_a_reference_to_an_undeclared_panel_is_a_problem(self):
        panels = [PANELS[0], dict(PANELS[1], same_as="doorway")]
        problems = self.problems(panels=panels)
        self.assertTrue(any("panel 'caught' stands as 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_row_cannot_stand_as_itself(self):
        panels = [PANELS[0], dict(PANELS[1], same_as="caught")]
        problems = self.problems(panels=panels)
        self.assertTrue(any("panel 'caught' stands as itself" in p
                            for p in problems), problems)

    def test_a_reference_circle_is_a_problem(self):
        panels = [dict(PANELS[0], same_as="caught"),
                  dict(PANELS[1], same_as="bins")]
        problems = self.problems(panels=panels)
        self.assertTrue(any("circle" in p and "'bins'" in p
                            for p in problems), problems)

    def test_a_difference_with_no_source_names_nothing(self):
        panels = [PANELS[0], dict(PANELS[1],
                                  changes="the light has changed")]
        problems = self.problems(panels=panels)
        self.assertTrue(any("states what changes" in p
                            and "names no panel it stands as" in p
                            for p in problems), problems)


PROPS = [
    {"panel": "bins", "prop": "cards", "count": 21,
     "position": "spread across the table"},
    {"panel": "caught", "prop": "cards", "count": 18},
]


class PropGraph(RootCase):
    """The scene's prop states (issue #2565) are judged like its
    placements: a state row's panel must be declared, its prop
    named, one panel setting one prop once, and a count a whole
    number, none or more."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene props {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_well_formed_prop_states_are_clean(self):
        self.assertEqual(self.problems(props=PROPS), [])

    def test_a_prop_state_on_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(
            props=[{"panel": "doorway", "prop": "cards", "count": 3}])
        self.assertTrue(any("a prop state names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_prop_state_with_no_panel_is_a_problem(self):
        problems = self.problems(props=[{"prop": "cards", "count": 3}])
        self.assertTrue(any("a prop state names no panel" in p
                            for p in problems), problems)

    def test_a_prop_state_with_no_prop_is_a_problem(self):
        problems = self.problems(props=[{"panel": "bins", "count": 3}])
        self.assertTrue(any("names no prop" in p for p in problems),
                        problems)

    def test_one_panel_setting_one_prop_twice_is_a_problem(self):
        problems = self.problems(props=PROPS + [
            {"panel": "bins", "prop": "cards", "count": 24}])
        self.assertTrue(any("panel 'bins' sets the state of 'cards' "
                            "twice" in p for p in problems), problems)

    def test_a_count_that_is_no_whole_number_is_a_problem(self):
        for bad in ("several", -1, 2.5):
            problems = self.problems(props=[
                {"panel": "bins", "prop": "cards", "count": bad}])
            self.assertTrue(any("count" in p and "whole number" in p
                                for p in problems), (bad, problems))


PARTS = [
    {"panel": "bins", "name": "monitor", "kind": "inset",
     "description": "The same room from the monitor's camera.",
     "framing": "tight on the door", "register": "security footage"},
    {"panel": "caught", "name": "hands", "kind": "cut",
     "description": "Her hands, flat on the table."},
]


class PartGraph(RootCase):
    """A panel's sub-compositions (issues #2562, #2563) are judged
    like its other authored structure: a part's panel declared, its
    name named and unique on its panel, and its kind in the
    vocabulary — an inset inside the frame, or a cut inside the
    shot."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene parts {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_well_formed_parts_are_clean(self):
        self.assertEqual(self.problems(parts=PARTS), [])

    def test_a_part_on_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(parts=[
            {"panel": "doorway", "name": "monitor", "kind": "inset"}])
        self.assertTrue(any("a panel part names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_part_with_no_panel_is_a_problem(self):
        problems = self.problems(parts=[{"name": "monitor",
                                         "kind": "inset"}])
        self.assertTrue(any("a panel part names no panel" in p
                            for p in problems), problems)

    def test_a_part_with_no_name_is_a_problem(self):
        problems = self.problems(parts=[{"panel": "bins",
                                          "kind": "inset"}])
        self.assertTrue(any("names no name" in p for p in problems),
                        problems)

    def test_two_parts_of_one_panel_sharing_a_name_is_a_problem(self):
        problems = self.problems(parts=PARTS + [
            {"panel": "bins", "name": "monitor", "kind": "cut"}])
        self.assertTrue(any("panel 'bins' holds two parts named "
                            "'monitor'" in p for p in problems), problems)

    def test_a_kind_outside_the_vocabulary_is_a_problem(self):
        problems = self.problems(parts=[
            {"panel": "bins", "name": "monitor", "kind": "overlay"}])
        self.assertTrue(any("names kind 'overlay'" in p
                            and "part vocabulary does not hold" in p
                            for p in problems), problems)


class FormGraph(RootCase):
    """A panel's per-subject form naming (issue #2568) is judged
    like its placements: the panel declared, the subject in that
    panel's cast, the form named, and one form per subject on a
    panel."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene forms {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_well_formed_form_row_is_clean(self):
        self.assertEqual(self.problems(forms=[
            {"panel": "caught", "subject": "guild-receptionist",
             "form": "reference design"}]), [])

    def test_a_form_on_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(forms=[
            {"panel": "doorway", "subject": "guild-receptionist",
             "form": "reference design"}])
        self.assertTrue(any("a form naming names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_form_for_a_subject_outside_the_cast_is_a_problem(self):
        problems = self.problems(forms=[
            {"panel": "bins", "subject": "guild-receptionist",
             "form": "reference design"}])
        self.assertTrue(any("not in that panel's cast" in p
                            for p in problems), problems)

    def test_a_form_row_with_no_form_named_is_a_problem(self):
        problems = self.problems(forms=[
            {"panel": "caught", "subject": "guild-receptionist"}])
        self.assertTrue(any("names no form" in p for p in problems),
                        problems)

    def test_two_forms_for_one_subject_on_one_panel_is_a_problem(self):
        problems = self.problems(forms=[
            {"panel": "caught", "subject": "guild-receptionist",
             "form": "reference design"},
            {"panel": "caught", "subject": "guild-receptionist",
             "form": "riding-hood"}])
        self.assertTrue(any("two forms" in p for p in problems),
                        problems)


ENTITIES = [
    {"name": "the blue van",
     "description": "A battered blue van, its left headlight "
                    "hanging loose.",
     "panels": ["bins", "caught"]},
]


class EntityGraph(RootCase):
    """The scene's panel-local entities (issue #2569) are judged
    like its other declared things: names unique, a description
    standing, and every panel an entity names declared — an entity
    standing in no panel is declared for nothing."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene entities {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_well_formed_entity_is_clean(self):
        self.assertEqual(self.problems(entities=ENTITIES), [])

    def test_an_entity_naming_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(entities=[
            dict(ENTITIES[0], panels=["bins", "doorway"])])
        self.assertTrue(any("'the blue van' names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_two_entities_sharing_a_name_is_a_problem(self):
        problems = self.problems(entities=ENTITIES + [
            dict(ENTITIES[0], panels=["bins"])])
        self.assertTrue(any("two entities named 'the blue van'" in p
                            for p in problems), problems)

    def test_an_entity_with_no_description_is_a_problem(self):
        problems = self.problems(entities=[
            {"name": "the blue van", "panels": ["bins"]}])
        self.assertTrue(any("carries no description" in p
                            for p in problems), problems)

    def test_an_entity_standing_in_no_panel_is_a_problem(self):
        problems = self.problems(entities=[
            {"name": "the blue van",
             "description": "A battered blue van."}])
        self.assertTrue(any("stands in no panel" in p
                            for p in problems), problems)


ANIMATIONS = [
    {"panel": "bins", "element": "the counter", "layer": "detail",
     "shape": "steps", "from": "0", "to": "9", "at": "second 2"},
    {"panel": "caught", "element": "her grin", "layer": "subject",
     "shape": "ramp", "from": "closed", "to": "wide"},
    {"panel": "caught", "element": "the room", "layer": "frame",
     "shape": "hold"},
]


class AnimationGraph(RootCase):
    """A panel's authored animation (issues #2579, #2567) is judged
    like the scene's other declarations: its panel declared, its
    element named and animated once on that panel, its layer and
    shape in their vocabularies — and a change stating both of its
    ends, the in-place change's whole form, while a hold states
    neither and is judged on neither."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene animations {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_well_formed_animations_are_clean(self):
        self.assertEqual(self.problems(animations=ANIMATIONS), [])

    def test_an_animation_on_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "doorway", "element": "the counter",
             "shape": "hold"}])
        self.assertTrue(any("an animation names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_an_animation_with_no_element_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "bins", "shape": "hold"}])
        self.assertTrue(any("names no element" in p
                            for p in problems), problems)

    def test_one_element_animated_twice_on_a_panel_is_a_problem(self):
        problems = self.problems(animations=ANIMATIONS + [
            {"panel": "bins", "element": "the counter",
             "shape": "hold"}])
        self.assertTrue(any("panel 'bins' animates 'the counter' "
                            "twice" in p for p in problems), problems)

    def test_a_layer_outside_the_vocabulary_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "bins", "element": "the counter",
             "layer": "props", "shape": "hold"}])
        self.assertTrue(any("names layer 'props'" in p
                            for p in problems), problems)

    def test_a_shape_outside_the_vocabulary_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "bins", "element": "the counter",
             "shape": "spin"}])
        self.assertTrue(any("names shape 'spin'" in p
                            for p in problems), problems)

    def test_a_moving_shape_without_its_ends_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "bins", "element": "her face", "shape": "ramp"}])
        self.assertTrue(any("takes the shape 'ramp' but states no "
                            "ends" in p for p in problems), problems)

    def test_one_end_without_the_other_is_a_problem(self):
        problems = self.problems(animations=[
            {"panel": "bins", "element": "her face", "from": "pale"}])
        self.assertTrue(any("states one end of its change without "
                            "the other" in p for p in problems),
                        problems)


DETAILS = [
    {"name": "caption face",
     "words": "Captions in the house face, low in the frame."},
    {"name": "caption face",
     "words": "Captions in the house face, burned white for the "
              "night panels.",
     "panels": ["caught"]},
    {"name": "film border",
     "words": "A film-strip border on the long edges.",
     "panels": ["bins"]},
]


class DetailGraph(RootCase):
    """The scene's standing detail objects (issue #2581) are judged
    like its other declarations: a name and its words standing, a
    name standing once at each scope — the scene-wide row and a
    panel-named row of the same name are the declaration and its
    override, not a duplication — and every panel a row names
    declared."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene details {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_well_formed_details_are_clean(self):
        self.assertEqual(self.problems(details=DETAILS), [])

    def test_a_detail_with_no_name_is_a_problem(self):
        problems = self.problems(details=[{"words": "A border."}])
        self.assertTrue(any("a scene detail names no name" in p
                            for p in problems), problems)

    def test_a_detail_with_no_words_is_a_problem(self):
        problems = self.problems(details=[{"name": "film border"}])
        self.assertTrue(any("states no words" in p
                            for p in problems), problems)

    def test_a_name_twice_over_the_whole_scene_is_a_problem(self):
        problems = self.problems(details=DETAILS + [
            {"name": "caption face", "words": "A third standing."}])
        self.assertTrue(any("stands twice over the whole scene" in p
                            for p in problems), problems)

    def test_a_name_twice_over_one_panel_is_a_problem(self):
        problems = self.problems(details=DETAILS + [
            {"name": "film border", "words": "A second border.",
             "panels": ["bins"]}])
        self.assertTrue(any("stands twice over panel 'bins'" in p
                            for p in problems), problems)

    def test_a_detail_naming_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(details=[
            {"name": "film border", "words": "A border.",
             "panels": ["doorway"]}])
        self.assertTrue(any("names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)


LOCKS = [
    {"layer": "frame", "lock": "polished-chibi"},
    {"layer": "frame", "lock": "watercolor wash", "at": "caught"},
    {"layer": "subject", "lock": "muted anime", "at": "caught"},
    {"layer": "detail", "lock": "caption house"},
]


class LockGraph(RootCase):
    """The scene's lock schedule (issue #2554) is judged like its
    other declarations: the layer in its vocabulary, the lock's
    name standing, a switch's panel declared, one home lock per
    layer, and one switch per layer at any one panel."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene locks {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_well_formed_schedule_is_clean(self):
        self.assertEqual(self.problems(locks=LOCKS), [])

    def test_a_layer_outside_the_vocabulary_is_a_problem(self):
        problems = self.problems(locks=[
            {"layer": "backdrop", "lock": "polished-chibi"}])
        self.assertTrue(any("names layer 'backdrop'" in p
                            and "is not one of" in p
                            for p in problems), problems)

    def test_a_row_naming_no_lock_is_a_problem(self):
        problems = self.problems(locks=[{"layer": "frame"}])
        self.assertTrue(any("names no lock" in p for p in problems),
                        problems)

    def test_a_switch_at_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(locks=[
            {"layer": "frame", "lock": "watercolor wash",
             "at": "doorway"}])
        self.assertTrue(any("switches at panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_second_home_lock_for_a_layer_is_a_problem(self):
        problems = self.problems(locks=LOCKS + [
            {"layer": "frame", "lock": "rough painterly"}])
        self.assertTrue(any("second home lock for the frame layer" in p
                            for p in problems), problems)

    def test_a_home_lock_on_another_layer_is_clean(self):
        # LOCKS already carries home locks on the frame and detail
        # layers: a home stands once per layer, not once per scene.
        self.assertEqual(self.problems(locks=LOCKS), [])

    def test_two_switches_at_one_panel_on_one_layer_is_a_problem(self):
        problems = self.problems(locks=LOCKS + [
            {"layer": "frame", "lock": "neon line art", "at": "caught"}])
        self.assertTrue(any("where another switch already stands" in p
                            for p in problems), problems)

    def test_switches_at_one_panel_on_two_layers_are_clean(self):
        # LOCKS switches the frame and subject layers both at
        # "caught": a switch stands once per layer at a panel.
        self.assertEqual(self.problems(locks=LOCKS), [])


ENVIRONMENTS = [
    {"id": "village", "description": "A cobbled village green at dawn.",
     "art": "village-green", "horizon": 0.4, "depth_scale": 0.5},
]
LAYER_PANELS = [
    dict(PANELS[0], environment="village"),
    PANELS[1],
]
PLACEMENTS = [
    {"panel": "caught", "subject": "guild-receptionist", "x": 0.8,
     "y": 0.5, "depth": "foreground", "height": 0.6, "scale": 2},
]



LETTERING = [
    {"panel": "bins", "key": "count", "text": "3",
     "face": "a condensed grotesque", "weight": "black",
     "placement": "centred", "scale": 2, "hold": 1.5,
     "enter": "type-on", "exit": "fade"},
    {"panel": "bins", "key": "word", "text": "DAWN"},
    {"panel": "caught", "key": "word", "text": "CAUGHT"},
]


class LetteringGraph(RootCase):
    """A panel's lettering (issue #2553) is judged like the scene's
    other declarations: its panel declared, its key standing once
    on its panel, its text standing, its entry and exit forms in
    their vocabularies, its scale and hold as numbers more than
    none."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene lettering {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_well_formed_lettering_is_clean(self):
        self.assertEqual(self.problems(lettering=LETTERING), [])

    def test_lettering_with_no_panel_is_a_problem(self):
        problems = self.problems(lettering=[{"key": "word", "text": "X"}])
        self.assertTrue(any("names no panel" in p for p in problems),
                        problems)

    def test_lettering_naming_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(lettering=[
            {"panel": "doorway", "key": "word", "text": "X"}])
        self.assertTrue(any("names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_lettering_with_no_key_is_a_problem(self):
        problems = self.problems(lettering=[
            {"panel": "bins", "text": "X"}])
        self.assertTrue(any("names no key" in p for p in problems),
                        problems)

    def test_a_key_twice_on_one_panel_is_a_problem(self):
        problems = self.problems(lettering=LETTERING + [
            {"panel": "bins", "key": "word", "text": "DUSK"}])
        self.assertTrue(any("stands twice on panel 'bins'" in p
                            for p in problems), problems)

    def test_the_same_key_on_another_panel_is_clean(self):
        # LETTERING already carries key "word" on both bins and
        # caught: a key stands once per panel, not once per scene.
        self.assertEqual(self.problems(lettering=LETTERING), [])

    def test_lettering_with_no_text_is_a_problem(self):
        problems = self.problems(lettering=[
            {"panel": "bins", "key": "word"}])
        self.assertTrue(any("states no text" in p for p in problems),
                        problems)

    def test_an_entry_form_outside_the_vocabulary_is_a_problem(self):
        problems = self.problems(lettering=[
            {"panel": "bins", "key": "word", "text": "X",
             "enter": "explode"}])
        self.assertTrue(any("names enter 'explode'" in p
                            and "lettering vocabulary does not hold" in p
                            for p in problems), problems)

    def test_a_hold_of_none_is_a_problem(self):
        problems = self.problems(lettering=[
            {"panel": "bins", "key": "word", "text": "X", "hold": 0}])
        self.assertTrue(any("names hold 0" in p for p in problems),
                        problems)


FILLS = [{"panel": "bins",
          "latitude": "shadows and background detail"}]


class FillGraph(RootCase):
    """A panel's generative fill declaration (issue #2584) is
    judged like the scene's other declarations: its panel
    declared, its latitude standing, one declaration per panel."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene fills {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_well_formed_fill_is_clean(self):
        self.assertEqual(self.problems(fills=FILLS), [])

    def test_a_fill_naming_an_undeclared_panel_is_a_problem(self):
        problems = self.problems(fills=[
            {"panel": "doorway", "latitude": "shadows"}])
        self.assertTrue(any("names panel 'doorway'" in p
                            and "does not declare" in p
                            for p in problems), problems)

    def test_a_fill_with_no_latitude_is_a_problem(self):
        problems = self.problems(fills=[{"panel": "bins"}])
        self.assertTrue(any("states no latitude" in p
                            for p in problems), problems)

    def test_a_panel_declared_twice_is_a_problem(self):
        problems = self.problems(fills=FILLS + [
            {"panel": "bins", "latitude": "texture"}])
        self.assertTrue(any("stands twice" in p for p in problems),
                        problems)


ENVIRONMENTS = [
    {"id": "village", "description": "A cobbled village green at dawn.",
     "art": "village-green", "horizon": 0.4, "depth_scale": 0.5},
]
LAYER_PANELS = [
    dict(PANELS[0], environment="village"),
    PANELS[1],
]
PLACEMENTS = [
    {"panel": "caught", "subject": "guild-receptionist", "x": 0.8,
     "y": 0.5, "depth": "foreground", "height": 0.6, "scale": 2},
]


class EnvironmentGraph(RootCase):
    """The environment declaration is judged like the panel graph
    (issues #2580, #2582, #2564): ids unique, a panel's environment
    declared, the perspective data in range."""

    def setUp(self):
        self.root = template_game("Scene environments")

    def problems(self, **kw):
        kw.setdefault("panels", LAYER_PANELS)
        kw.setdefault("environments", ENVIRONMENTS)
        return dialog_problems(filled_store(self.root, **kw))

    def test_a_declared_environment_and_its_panels_are_clean(self):
        self.assertEqual(self.problems(), [])

    def test_no_environments_no_problems(self):
        self.assertEqual(self.problems(panels=PANELS, environments=[]), [])

    def test_duplicate_environment_id(self):
        problems = self.problems(environments=ENVIRONMENTS * 2)
        self.assertTrue(any("environment 'village' is listed twice" in p
                            for p in problems), problems)

    def test_environment_with_no_id(self):
        problems = self.problems(
            environments=[{"description": "Nowhere in particular."}])
        self.assertTrue(any("an environment has no id" in p
                            for p in problems), problems)

    def test_panel_naming_an_undeclared_environment(self):
        problems = self.problems(environments=[])
        self.assertTrue(any("panel 'bins' names environment 'village', "
                            "which this scene does not declare" in p
                            for p in problems), problems)

    def test_horizon_outside_its_range(self):
        problems = self.problems(
            environments=[dict(ENVIRONMENTS[0], horizon=1.4)])
        self.assertTrue(any("names horizon" in p and "0 to 1" in p
                            for p in problems), problems)

    def test_depth_scale_outside_its_range(self):
        problems = self.problems(
            environments=[dict(ENVIRONMENTS[0], depth_scale=-0.2)])
        self.assertTrue(any("names depth_scale" in p for p in problems),
                        problems)


class PlacementGraph(RootCase):
    """The placement table is judged the same way: its panel declared,
    its subject in that panel's cast (a vacated placement excepted),
    its depth in the vocabulary, its numbers in range."""

    def setUp(self):
        self.root = template_game("Scene placements")

    def problems(self, **kw):
        kw.setdefault("placements", PLACEMENTS)
        return dialog_problems(filled_store(self.root, **kw))

    def test_a_well_formed_placement_is_clean(self):
        self.assertEqual(self.problems(), [])

    def test_placement_naming_an_undeclared_panel(self):
        problems = self.problems(
            placements=[dict(PLACEMENTS[0], panel="nowhere")])
        self.assertTrue(any("names panel 'nowhere', which this scene "
                            "does not declare" in p for p in problems),
                        problems)

    def test_placement_with_no_panel(self):
        problems = self.problems(placements=[{"subject": "x"}])
        self.assertTrue(any("a placement names no panel" in p
                            for p in problems), problems)

    def test_placement_subject_outside_the_panels_cast(self):
        problems = self.problems(
            placements=[dict(PLACEMENTS[0], subject="watcher")])
        self.assertTrue(any("names 'watcher', who is not in that "
                            "panel's cast" in p for p in problems), problems)

    def test_a_vacated_placement_may_name_a_subject_outside_the_cast(self):
        rows = [dict(PLACEMENTS[0], subject="watcher", vacated=True)]
        self.assertEqual(self.problems(placements=rows), [])

    def test_depth_outside_the_vocabulary(self):
        problems = self.problems(
            placements=[dict(PLACEMENTS[0], depth="upstage")])
        self.assertTrue(any("names depth 'upstage'" in p
                            and "foreground, midground, background" in p
                            for p in problems), problems)

    def test_position_outside_its_range(self):
        problems = self.problems(placements=[dict(PLACEMENTS[0], x=1.2)])
        self.assertTrue(any("names x" in p and "0 to 1" in p
                            for p in problems), problems)

    def test_height_must_be_positive(self):
        problems = self.problems(placements=[dict(PLACEMENTS[0], height=0)])
        self.assertTrue(any("names height" in p and "above 0" in p
                            for p in problems), problems)

    def test_scale_must_be_positive(self):
        problems = self.problems(placements=[dict(PLACEMENTS[0], scale=0)])
        self.assertTrue(any("names scale" in p and "above 0" in p
                            for p in problems), problems)


def noted_panels(bins_action=None, caught_action=None):
    rows = [dict(PANELS[0]), dict(PANELS[1])]
    if bins_action is not None:
        rows[0]["action"] = bins_action
    if caught_action is not None:
        rows[1]["action"] = caught_action
    return rows


class NotationLaw(RootCase):
    """The scene-level notation law (issue #2623) judges a scene's
    panels together: a beat stated as an action in two panels, a
    held prop changing hands undeclared, and a placed prop's look
    changing with no action moving it — each named with its
    panels. The standing specimens are the clean forms of the
    same scenes."""

    def setUp(self):
        self.roots = []

    def tearDown(self):
        for root in self.roots:
            cleanup(root)
        super().tearDown()

    def problems(self, **kw):
        root = template_game(f"Scene law {len(self.roots) + 1}")
        self.roots.append(root)
        self.root = root
        return dialog_problems(filled_store(root, **kw))

    def test_a_clean_scene_reads_clean(self):
        self.assertEqual(self.problems(panels=noted_panels(
            "prop token: a brass token\n"
            "receptionist: holds out the token "
            "[with: @token in her right hand]",
            "prop token: a brass token\n"
            "receptionist: holds out her hand "
            "[with: @token in her right hand]")), [])

    def test_a_beat_stated_as_an_action_in_two_panels_is_named(self):
        problems = self.problems(panels=noted_panels(
            "receptionist: holds out the token",
            "receptionist: holds out the token"))
        self.assertTrue(any("stands as an action in panels 'bins' "
                            "and 'caught'" in p and "plays twice" in p
                            for p in problems), problems)

    def test_a_prop_changing_hands_undeclared_is_named(self):
        problems = self.problems(panels=noted_panels(
            "prop token: a brass token\n"
            "receptionist: holds the token "
            "[with: @token in her right hand]",
            "prop token: a brass token\n"
            "keeper: holds the token "
            "[with: @token in his left hand]"))
        self.assertTrue(any("prop 'token'" in p
                            and "no handoff spelled" in p
                            and "'bins'" in p and "'caught'" in p
                            for p in problems), problems)

    def test_a_handoff_spelled_in_ends_stands_clean(self):
        self.assertEqual(self.problems(panels=noted_panels(
            "prop token: a brass token\n"
            "receptionist: holds the token "
            "[with: @token in her right hand]",
            "prop token: a brass token\n"
            "keeper: takes the token "
            "[with: @token in his left hand] "
            "[ends: the token passed across the table]")), [])

    def test_a_placed_prop_moved_without_an_action_is_named(self):
        problems = self.problems(panels=noted_panels(
            "prop token: a brass token on the table",
            "prop token: a brass token in the keeper's pocket"))
        self.assertTrue(any("prop 'token'" in p
                            and "moves only through an action" in p
                            for p in problems), problems)

    def test_a_placed_prop_moved_by_an_action_stands_clean(self):
        self.assertEqual(self.problems(panels=noted_panels(
            "prop token: a brass token on the table",
            "prop token: a brass token in the keeper's pocket\n"
            "keeper: pockets the token [with: @token]")), [])

    def test_broken_notation_is_the_per_panel_checks_alone(self):
        problems = self.problems(panels=noted_panels(
            "receptionist: holds out the token",
            "this is not a notation step at all: [bogus"))
        self.assertFalse(any("plays twice" in p for p in problems),
                         problems)
        self.assertFalse(any("no handoff spelled" in p
                             for p in problems), problems)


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
