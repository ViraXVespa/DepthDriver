"""Story scenes: sound cues have a home (issue #2543).

A scene declares its cues once — the sounds brick's table on the
panels step, each cue named with its class and what it sounds
like — and its beats place them by name, the way beats place
dialogue keys. Three surfaces are pinned here: the film compile
carries each panel's resolved cues on its segment as data beside
its lines and names an undeclared cue in the plan's notes;
`dd check` judges a cue name declared twice and a beat naming a
cue the scene does not declare, and does not judge a declared cue
no beat names; and the type itself carries the brick, the `sound`
action and the beats table's `cues` column, with the export lift
carrying the panels section's sounds into the contract's `audio`.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

import yaml
from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store, pack_contract
from depthdriver.data import dialog_problems
from depthdriver.style import film as film_comp
from tests.helpers import REPO, RootCase, template_game

PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot",
     "clip": True},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": [], "player": "over-shoulder", "framing": "close two-shot",
     "clip": True},
]
SOUNDS = [
    {"cue": "door-slam", "class": "impact",
     "describe": "a heavy door slamming", "recorded": False},
    {"cue": "low-strings", "describe": "strings swelling under the scene",
     "recorded": False},
]
BEATS = [
    {"panel": "caught", "speaker": "", "player": False,
     "lines": [], "cues": ["door-slam"]},
    {"panel": "", "speaker": "", "player": False,
     "lines": [], "cues": ["low-strings"]},
    {"panel": "bins", "speaker": "", "player": False,
     "lines": [], "cues": ["not-declared"]},
]


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (200, 40, 40)).save(path)
    return path


def filled_store(root, panels=None, beats=None, sounds=None) -> Store:
    game = load_game(root)
    store = Store(game, Layout.real(game))
    store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
    doc = store.load("caught-at-the-bins")
    panel_data = {"panels": PANELS if panels is None else panels}
    if sounds is not None:
        panel_data["sounds"] = sounds
    doc["sections"]["panels"]["data"] = panel_data
    doc["sections"]["script"]["data"] = {
        "beats": BEATS if beats is None else beats}
    store.save(doc)
    return store


class FilmCarriage(RootCase):
    """The compile resolves a filmed panel's beat-named cues
    against the scene's declared sounds and carries them on the
    segment as data; a name the scene does not declare is named
    in the plan's notes and carried nowhere."""

    def setUp(self):
        self.root = template_game("Scene sound cues")
        self.store = filled_store(self.root, sounds=SOUNDS)
        self.game = load_game(self.root)
        for panel in ("bins", "caught"):
            rel = f"wip/panels/{panel}.png"
            path = _png(self.root / rel)
            os.utime(path, (1000.0, 1000.0))
            doc = self.store.load("caught-at-the-bins")
            picreg.add_picture(doc, {"file": rel, "state": "approved",
                                     "step": "panels", "panel": panel})
            self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")

    def test_a_segment_carries_its_panels_resolved_cues(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        seg = next(s for s in plan["segments"] if s["panel"] == "caught")
        self.assertEqual(seg["cues"], [
            {"cue": "door-slam", "beat": 1, "class": "impact",
             "describe": "a heavy door slamming"},
            {"cue": "low-strings", "beat": 2,
             "describe": "strings swelling under the scene"},
        ])

    def test_an_undeclared_cue_is_named_in_the_notes_and_not_carried(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        seg = next(s for s in plan["segments"] if s["panel"] == "bins")
        self.assertEqual(seg["cues"], [])
        notes = " ".join(plan["notes"])
        self.assertIn("beat 3 names cue 'not-declared'", notes)
        self.assertIn("does not declare", notes)

    def test_panel_cues_reads_the_newline_form(self):
        doc = {"sections": {
            "panels": {"data": {"sounds": SOUNDS}},
            "script": {"data": {"beats": [
                {"panel": "caught", "cues": "door-slam\nlow-strings"}]}}}}
        cues, notes = film_comp.panel_cues(doc, "panels", "caught")
        self.assertEqual([c["cue"] for c in cues],
                         ["door-slam", "low-strings"])
        self.assertEqual(notes, [])


class CheckJudgement(RootCase):
    def setUp(self):
        self.root = template_game("Scene cue checks")

    def problems(self, **kw):
        return dialog_problems(filled_store(self.root, **kw))

    def test_clean_scene_has_no_problems(self):
        self.assertEqual(self.problems(sounds=SOUNDS, beats=BEATS[:2]), [])

    def test_a_cue_name_declared_twice(self):
        problems = self.problems(sounds=SOUNDS + [dict(SOUNDS[0])])
        self.assertTrue(any("cue 'door-slam' is listed twice" in p
                            and p.startswith(
                                "story-scene/caught-at-the-bins: panels: ")
                            for p in problems), problems)

    def test_a_beat_naming_an_undeclared_cue(self):
        problems = self.problems(sounds=SOUNDS)
        self.assertTrue(any("beat 3 names cue 'not-declared'" in p
                            and "does not declare" in p
                            and ": script: " in p
                            for p in problems), problems)

    def test_an_undeclared_cue_with_no_sounds_table_at_all(self):
        problems = self.problems()
        self.assertTrue(any("names cue 'door-slam'" in p
                            for p in problems), problems)

    def test_a_declared_cue_no_beat_names_is_not_a_problem(self):
        sounds = SOUNDS + [{"cue": "distant-bell", "class": "general",
                            "describe": "a bell far off", "recorded": True}]
        beats = [dict(b, cues=[]) for b in BEATS]
        self.assertEqual(self.problems(sounds=sounds, beats=beats), [])


class TypeAndExportShape(unittest.TestCase):
    """The type declares the home, and the export lift — which
    already carries any section's sounds into the contract's
    `audio` — carries the scene's declared cues under their
    section's name, with their class's fields stated."""

    def type_doc(self):
        path = (REPO / "depthdriver" / "templates" / "project" / "depthdriver"
                / "types" / "story-scene.yaml")
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    def test_the_panels_step_carries_the_sounds_brick_and_sound_action(self):
        doc = self.type_doc()
        step = next(s for s in doc["steps"] if s["id"] == "panels")
        self.assertIn({"use": "sounds"}, step["fields"])
        self.assertIn("sound", step["actions"])

    def test_the_beats_table_carries_a_cues_column(self):
        doc = self.type_doc()
        step = next(s for s in doc["steps"] if s["id"] == "script")
        beats = next(f for f in step["fields"] if f["key"] == "beats")
        cues = next(c for c in beats["columns"] if c["key"] == "cues")
        self.assertEqual(cues["kind"], "list")

    def test_the_export_lifts_the_scenes_declared_cues_as_audio(self):
        doc = {"sections": {"panels": {"data": {"sounds": SOUNDS}}}}
        exported = {"frames": {}, "sheets": [], "paperdoll": [], "rules": [],
                    "dialog": [], "audio": [], "stats": {}}
        pack_contract(doc, exported, ["panels"])
        by_cue = {row["cue"]: row for row in exported["audio"]}
        self.assertEqual(set(by_cue), {"door-slam", "low-strings"})
        self.assertEqual(by_cue["door-slam"]["section"], "panels")
        self.assertEqual(by_cue["door-slam"]["class"], "impact")
        self.assertEqual(by_cue["low-strings"]["class"], "general")


TIMED_PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot",
     "clip": True, "seconds": 5.0},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": [], "player": "over-shoulder", "framing": "close two-shot",
     "clip": True, "seconds": 2.5},
]
TIMED_SOUNDS = [
    {"cue": "scene-bed", "class": "bed",
     "describe": "low strings and rain, under the whole film", "recorded": False},
    {"cue": "door-slam", "class": "impact",
     "describe": "a heavy door slamming", "recorded": False},
]
TIMED_BEATS = [
    {"panel": "bins", "speaker": "", "player": False,
     "lines": [], "cues": ["scene-bed"]},
    {"panel": "caught", "speaker": "", "player": False,
     "lines": [], "cues": ["door-slam"]},
]


class CueSheet(RootCase):
    """Issue #2840: the scene's cue sheet — every placed cue resolved
    as data, at its beat's timestamp in the film, the bed standing
    apart as the bed. Before it, the declared cues reached no packet:
    authored, retrievable, and inert."""

    def setUp(self):
        self.root = template_game("Cue sheet")
        self.store = filled_store(self.root, panels=TIMED_PANELS,
                                  beats=TIMED_BEATS, sounds=TIMED_SOUNDS)
        self.doc = self.store.load("caught-at-the-bins")

    def test_the_sheet_places_each_cue_at_its_beats_timestamp(self):
        sheet = film_comp.scene_cue_sheet(self.doc, "panels")
        self.assertEqual(sheet["notes"], [])
        self.assertEqual([c["cue"] for c in sheet["bed"]], ["scene-bed"])
        self.assertEqual(sheet["bed"][0]["at"], 0.0)
        slam = sheet["cues"][0]
        self.assertEqual(slam["cue"], "door-slam")
        self.assertEqual(slam["class"], "impact")
        self.assertEqual(slam["panel"], "caught")
        self.assertEqual(slam["at"], 5.0)  # after the first panel's 5 s

    def test_the_sheet_carries_the_classs_stated_fields(self):
        sheet = film_comp.scene_cue_sheet(self.doc, "panels")
        bed = sheet["bed"][0]
        self.assertEqual(bed["stated"]["seconds"], {"min": 1.0, "max": 900.0})
        self.assertEqual(bed["stated"]["loudness_lufs"], -12.0)

    def test_an_undeclared_cue_is_named_and_carried_nowhere(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["script"]["data"] = {"beats": BEATS}
        sheet = film_comp.scene_cue_sheet(doc, "panels")
        named = [c["cue"] for c in sheet["cues"]] + [c["cue"] for c in sheet["bed"]]
        self.assertNotIn("not-declared", named)
        self.assertTrue(any("not-declared" in n for n in sheet["notes"]))

    def test_a_panel_without_a_length_leaves_its_cues_untimed_not_invented(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["panels"] = PANELS
        sheet = film_comp.scene_cue_sheet(doc, "panels")
        slam = next(c for c in sheet["cues"] if c["cue"] == "door-slam")
        self.assertIsNone(slam["at"])
        self.assertTrue(any("states no length" in n for n in sheet["notes"]))

    def test_the_sheet_carries_its_timelines_span(self):
        # Issue #3202: the span is the packet's declared length — the
        # sum the compile already walks to time the cues (5.0 + 2.5).
        sheet = film_comp.scene_cue_sheet(self.doc, "panels")
        self.assertEqual(sheet["seconds"], 7.5)

    def test_a_length_less_panel_leaves_the_span_unstated_not_invented(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"]["panels"] = PANELS
        sheet = film_comp.scene_cue_sheet(doc, "panels")
        self.assertIsNone(sheet["seconds"])


DECLARED_PANELS = [
    {"id": "open", "description": "The village at dusk, held wide.",
     "cast": [], "player": "absent",
     "framing": "wide establishing shot · 5 s · locked"},
    {"id": "held", "description": "The empty street, still standing.",
     "cast": [], "player": "absent",
     "framing": "held wide · 2.5 s · static"},
    {"id": "close", "description": "The receptionist, arms folded.",
     "cast": [], "player": "absent",
     "framing": "close two-shot · 1.5 s · the camera pushes in"},
]
DECLARED_BEATS = [
    {"panel": "open", "speaker": "", "player": False,
     "lines": [], "cues": ["scene-bed"]},
    {"panel": "close", "speaker": "", "player": False,
     "lines": [], "cues": ["door-slam"]},
]


def _sheet(panels, beats=DECLARED_BEATS, sounds=TIMED_SOUNDS):
    doc = {"sections": {
        "panels": {"data": {"panels": panels, "sounds": sounds}},
        "script": {"data": {"beats": beats}}}}
    return film_comp.scene_cue_sheet(doc, "panels")


class CueSheetDeclaredTimeline(unittest.TestCase):
    """Issue #3116: the sheet's timeline is the scene's declared
    timeline. A panel row that states no `seconds` field still
    states its length where its framing declares one — a whole
    segment that is exactly a number of seconds — and every panel
    occupies its span in the timeline, clip-asking or not, so a
    cue standing past an unfilmed panel is timed across the gap.
    Before this, such a scene compiled with every `at` null: the
    lengths stood in the rows, in the framing's own segment, and
    the compile read neither them nor the panels that asked for
    no clip."""

    def test_lengths_declared_in_the_framing_time_the_sheet(self):
        sheet = _sheet(DECLARED_PANELS)
        self.assertEqual(sheet["notes"], [])
        self.assertEqual(sheet["bed"][0]["at"], 0.0)
        slam = sheet["cues"][0]
        self.assertEqual(slam["cue"], "door-slam")
        # 5 s of "open" and 2.5 s of the unfilmed, cue-less "held"
        # stand before it: the gap is in the timeline, not out of it.
        self.assertEqual(slam["at"], 7.5)

    def test_the_seconds_field_stands_over_the_framing(self):
        panels = [dict(DECLARED_PANELS[0], seconds=3.0),
                  DECLARED_PANELS[2]]
        beats = [{"panel": "close", "speaker": "", "player": False,
                  "lines": [], "cues": ["door-slam"]}]
        sheet = _sheet(panels, beats=beats)
        self.assertEqual(sheet["cues"][0]["at"], 3.0)

    def test_a_framing_declaring_two_lengths_declares_none(self):
        panels = [dict(DECLARED_PANELS[0],
                       framing="wide · 2 s · turning · 3 s · static"),
                  DECLARED_PANELS[2]]
        beats = [{"panel": "close", "speaker": "", "player": False,
                  "lines": [], "cues": ["door-slam"]}]
        sheet = _sheet(panels, beats=beats)
        self.assertIsNone(sheet["cues"][0]["at"])
        self.assertTrue(any("panel open states no length" in n
                            for n in sheet["notes"]), sheet["notes"])

    def test_a_zero_length_segment_declares_none(self):
        panels = [dict(DECLARED_PANELS[0],
                       framing="wide establishing shot · 0 s · locked"),
                  DECLARED_PANELS[2]]
        beats = [{"panel": "close", "speaker": "", "player": False,
                  "lines": [], "cues": ["door-slam"]}]
        sheet = _sheet(panels, beats=beats)
        self.assertIsNone(sheet["cues"][0]["at"])

    def test_framing_seconds_reads_the_segment_whole(self):
        row = {"framing": "face close-up · 1.5 s · static"}
        self.assertEqual(film_comp.framing_seconds(row), 1.5)
        # Prose that merely ends in s, or carries the number inside
        # a longer segment, declares nothing.
        self.assertIsNone(film_comp.framing_seconds(
            {"framing": "behind glass, the street holds"}))
        self.assertIsNone(film_comp.framing_seconds(
            {"framing": "a 1.5 s push-in, held"}))
        self.assertIsNone(film_comp.framing_seconds({}))
        self.assertIsNone(film_comp.framing_seconds({"framing": None}))


class AudioPacketComposition(RootCase):
    """Issue #2840: a bare audio plan on a scene step composes its
    packet from the scene's declared cues — the bed's declaration and
    each placed cue at its timestamp — not from the step's picture
    words; and the packet states plainly when the game's declared
    route holds no audio capability."""

    def setUp(self):
        self.root = template_game("Audio packet composition")
        self.store = filled_store(self.root, panels=TIMED_PANELS,
                                  beats=TIMED_BEATS, sounds=TIMED_SOUNDS)
        self.game = self.store.game

    def _plan(self):
        from depthdriver.config.host import load_host
        from depthdriver.drivers import run as R

        doc = self.store.load("caught-at-the-bins")
        fields = doc["sections"]["panels"]["data"]
        return R.plan(self.game, "audio", type_id="story-scene", step="panels",
                      subject="caught-at-the-bins", fields=fields,
                      store=self.store, host=load_host())

    def test_the_packet_composes_from_the_declared_cues(self):
        p = self._plan()
        self.assertIn("scene-bed", p.composed["prompt"])
        self.assertIn("low strings and rain, under the whole film", p.composed["prompt"])
        self.assertIn("door-slam", p.composed["prompt"])
        self.assertIn("At 5.0 s", p.composed["prompt"])
        self.assertNotIn("refuse bins", p.composed["prompt"])  # no picture words
        sheet = p.composed["cues"]
        self.assertEqual([c["cue"] for c in sheet["bed"]], ["scene-bed"])
        self.assertEqual([c["cue"] for c in sheet["cues"]], ["door-slam"])

    def test_the_packet_states_when_no_audio_capability_stands_behind_it(self):
        from depthdriver.mcp.server import Server, _prompt_packet
        from depthdriver.studio.backend import Backend as StudioBackend

        server = Server(StudioBackend(self.game))
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools",
                      "capabilities": ["text-to-image", "image-to-video"]}}
        packet = _prompt_packet(server, "story-scene", "caught-at-the-bins",
                                "panels", "audio")
        self.assertEqual(packet["capability"]["backend"], "agent")
        self.assertEqual(packet["capability"]["missing"], ["audio"])
        self.assertIn("does not hold", packet["capability"]["note"])
        self.assertIn("cues", packet)  # the design still reaches the packet

    def test_the_packet_is_silent_when_the_route_holds_audio(self):
        from depthdriver.mcp.server import Server, _prompt_packet
        from depthdriver.studio.backend import Backend as StudioBackend

        server = Server(StudioBackend(self.game))
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools", "capabilities": ["audio"]}}
        packet = _prompt_packet(server, "story-scene", "caught-at-the-bins",
                                "panels", "audio")
        self.assertNotIn("capability", packet)

    def test_the_declared_length_reaches_the_job_request(self):
        # Issue #3202: the plan takes the sheet's span as its seconds,
        # so the step request a backend receives states the length the
        # packet declares — before this it carried null and the graph's
        # saved default rendered in silence.
        from depthdriver.drivers import backends as B

        p = self._plan()
        self.assertEqual(p.used.get("seconds"), 7.5)
        request = B.request_from_plan(p, type_id="story-scene", step="panels",
                                      subject="caught-at-the-bins")
        self.assertEqual(request["seconds"], 7.5)
        self.assertEqual(request["settings"]["seconds"], 7.5)

    def test_a_callers_stated_seconds_stand_over_the_sheets(self):
        from depthdriver.config.host import load_host
        from depthdriver.drivers import run as R

        doc = self.store.load("caught-at-the-bins")
        fields = doc["sections"]["panels"]["data"]
        p = R.plan(self.game, "audio", type_id="story-scene", step="panels",
                   subject="caught-at-the-bins", fields=fields,
                   store=self.store, host=load_host(), seconds=3.0)
        self.assertEqual(p.used.get("seconds"), 3.0)

    def test_the_leg_shape_a_75_3_second_declared_timeline(self):
        # The specimen Attempt 7's sound leg priced (F-A7-07): panels
        # declaring 75.3 s in sum — the request carries 75.3, read from
        # the request itself, not from a render.
        from depthdriver.config.host import load_host
        from depthdriver.drivers import backends as B
        from depthdriver.drivers import run as R

        panels = [dict(TIMED_PANELS[0], seconds=40.0),
                  dict(TIMED_PANELS[1], seconds=35.3)]
        store = filled_store(template_game("Audio packet 75.3 specimen"),
                             panels=panels, beats=TIMED_BEATS,
                             sounds=TIMED_SOUNDS)
        doc = store.load("caught-at-the-bins")
        fields = doc["sections"]["panels"]["data"]
        p = R.plan(store.game, "audio", type_id="story-scene", step="panels",
                   subject="caught-at-the-bins", fields=fields,
                   store=store, host=load_host())
        request = B.request_from_plan(p, type_id="story-scene", step="panels",
                                      subject="caught-at-the-bins")
        self.assertEqual(request["seconds"], 75.3)

    def test_a_callers_own_ask_still_travels_alone(self):
        from depthdriver.config.host import load_host
        from depthdriver.drivers import run as R

        doc = self.store.load("caught-at-the-bins")
        fields = doc["sections"]["panels"]["data"]
        p = R.plan(self.game, "audio", type_id="story-scene", step="panels",
                   subject="caught-at-the-bins", fields=fields,
                   store=self.store, host=load_host(),
                   adjust="A short wooden door creak.")
        self.assertEqual(p.composed["prompt"], "A short wooden door creak.")
        self.assertNotIn("cues", p.composed)


if __name__ == "__main__":
    unittest.main()
