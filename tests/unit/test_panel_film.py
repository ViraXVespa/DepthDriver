"""The panels step executes video (issue #2542): the film compile, the
count, the art-needs packets, and the studio job on the agent route.

A panel row asks for a clip beside its picture, and the step is not
finished until an approved clip stands against it. The compile
(style/film.py) is exercised by every film job and its plan is a
transient work order; what stands proven here is the durable side:
the finish counting over the registry, the agent route's takes
registered against their panels with their records, and the compile
naming the spoken lines it cannot resolve (issue #2545).
"""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.jobs import Job
from depthdriver.core.store import Layout, Store
from depthdriver.studio.backend import Backend
from depthdriver.style import film as film_comp
from depthdriver.style import locks as lock_mod
from depthdriver.style import panels as panel_comp
from tests.helpers import RootCase, template_game

SUMMARY = ("A stern guild receptionist, silver-streaked dark hair in a "
           "tight bun, green tabard.")
PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot",
     "clip": True, "camera_move": "push-in", "camera_speed": "slow"},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": ["guild-receptionist"], "player": "over-shoulder",
     "framing": "close two-shot", "clip": True},
    {"id": "offer", "description": "Hands taking the offered token and loaf.",
     "cast": [], "player": "hands", "framing": "detail close-up"},
]


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (200, 40, 40)).save(path)
    return path


class FilmCase(RootCase):
    """A template game holding one scene whose first two panel rows ask
    for clips, and the cast subject its middle panel names."""

    def setUp(self):
        self.root = template_game("Panel film")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("npc", "Guild Receptionist", "guild-receptionist")
        doc = self.store.load("guild-receptionist")
        doc["sections"]["details"]["data"] = {
            "summary": SUMMARY, "role": "quest giver", "stationary": True}
        self.store.save(doc)
        self.store.create("story-scene", "Caught at the Bins", "caught-at-the-bins")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {"panels": PANELS}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.backend = Backend(self.game)

    def approve_picture(self, panel: str, when: float = 1000.0) -> str:
        rel = f"wip/panels/{panel}.png"
        path = _png(self.root / rel)
        os.utime(path, (when, when))
        doc = self.store.load("caught-at-the-bins")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "panels", "panel": panel})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        return rel

    def approve_clip(self, panel: str) -> str:
        rel = f"wip/panels/{panel}.mp4"
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
        doc = self.store.load("caught-at-the-bins")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "panels", "panel": panel})
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        return rel

    def panels_row(self) -> dict:
        return next(r for r in self.backend.step_states(self.doc)
                    if r["id"] == "panels")


class Counting(FilmCase):
    def test_the_step_waits_on_its_panels_clips(self):
        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)
        row = self.panels_row()
        self.assertEqual(row["finish_blocker"], "no_panel_clips")
        self.assertEqual(row["finish_missing"], ["bins", "caught"])
        self.approve_clip("bins")
        row = self.panels_row()
        self.assertEqual(row["finish_blocker"], "no_panel_clips")
        self.assertEqual(row["finish_missing"], ["caught"])
        self.approve_clip("caught")
        row = self.panels_row()
        self.assertIsNone(row["finish_blocker"])
        self.assertEqual(row["finish_missing"], [])

    def test_a_panel_that_does_not_ask_needs_no_clip(self):
        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)
        self.approve_clip("bins")
        self.approve_clip("caught")
        row = self.panels_row()
        self.assertNotIn("offer", row["finish_missing"])


class AgentRouteJob(FilmCase):
    """The studio film job on a game that declares the agent route: each
    take waits on its own session, the answer files it against its
    panel, and the count moves."""

    def setUp(self):
        super().setUp()
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools",
                      "capabilities": ["image-to-video", "first-last-frame"]}}

    def test_the_job_films_each_asking_panel_and_registers_its_takes(self):
        import threading
        import time

        from depthdriver.drivers import backends as B

        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)
        body = self.backend.body_for("film", "caught-at-the-bins", {})
        job = Job("film", "caught-at-the-bins", {}, gpu=True, simulated=False)
        job.step = "panels"
        box = {}

        def go():
            try:
                box["result"] = body(job)
            except Exception as exc:  # surfaced by the assertions below
                box["error"] = exc

        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        runs = self.game.wip / "agent-runs"
        answered = set()
        deadline = time.time() + 60
        while thread.is_alive() and time.time() < deadline:
            if runs.is_dir():
                for folder in sorted(runs.iterdir()):
                    request_path = folder / B.REQUEST_FILE
                    if folder.name in answered or not request_path.is_file():
                        continue
                    if (folder / B.ANSWER_FILE).is_file():
                        continue
                    request = json.loads(request_path.read_text())
                    panel = request["panel"]
                    made = self.root / "wip" / f"made-{folder.name}.mp4"
                    made.parent.mkdir(parents=True, exist_ok=True)
                    made.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32)
                    B.write_answer(folder, [made], tool="test-tools",
                                   cost="0 credits", panel=panel)
                    answered.add(folder.name)
            time.sleep(0.05)
        thread.join(30)
        self.assertFalse(thread.is_alive(), "the film job never settled")
        self.assertNotIn("error", box, box.get("error"))
        result = box["result"]
        self.assertEqual([s["panel"] for s in result["segments"]], ["bins", "caught"])
        # Both frames fed where a next picture stands: the declared
        # route holds first-last-frame.
        self.assertEqual(result["segments"][0]["frames_fed"], 2)
        self.assertEqual(result["segments"][1]["frames_fed"], 2)
        self.assertTrue((self.game.wip / "gen" / "caught-at-the-bins-panels"
                         / "caught-at-the-bins-panels-film-plan.json").is_file())
        doc = self.store.load("caught-at-the-bins")
        clips = {e.get("panel"): e for e in picreg.registry(doc).values()
                 if e.get("step") == "panels" and str(e.get("file", "")).endswith(".mp4")}
        self.assertEqual(sorted(clips), ["bins", "caught"])
        for entry in clips.values():
            self.assertEqual(entry["route"], "agent")
            self.assertEqual(entry["tool"], "test-tools")
            self.assertEqual(entry["cost"], "0 credits")
            picreg.judge(doc, entry, "approved")
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        row = self.panels_row()
        self.assertIsNone(row["finish_blocker"])
        self.assertEqual(row["finish_missing"], [])

class LipSyncCompile(FilmCase):
    """Issue #2545: the compile resolves a filmed panel's spoken
    lines and carries their mouth tracks in the segment — the
    speaker's dialog lines by key, the tracks keyed to their beats,
    fitted to the segment's seconds when the compile carries any —
    and names every line it cannot resolve in the plan's notes."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("guild-receptionist")
        doc["sections"]["dialog"]["data"] = {"lines": [
            {"key": "warning", "text": "Put that back, right now."},
            {"key": "claim", "text": "The bins are mine, keeper."},
        ]}
        self.store.save(doc)
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["script"]["data"] = {"beats": [
            {"panel": "caught", "speaker": "guild-receptionist", "lines": ["warning"]},
            {"panel": "", "speaker": "guild-receptionist", "lines": ["claim"]},
            {"panel": "bins", "player": True, "lines": ["player-plea"]},
            {"panel": "bins", "speaker": "guild-receptionist", "lines": ["not-a-line"]},
        ]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        self.approve_picture("caught")

    def test_unresolvable_lines_are_named_in_the_plan_notes(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        notes = " ".join(plan["notes"])
        self.assertIn("player character", notes)
        self.assertIn("not-a-line", notes)

class AuthoredTiming(FilmCase):
    """Issues #2541 and #2540: a panel row's action and timing stand
    as authored data. The row's `action` field is the notation's
    home — its words composed into the clip's prompt, never into
    the still's packet. The row's length in seconds stands over
    the run's one length on its segment, and the panel's spoken
    lines fit to it. A beat's sync point rides the plan on its
    lines, as data naming what they land against."""

    ACTION = ("receptionist: holds out the token "
              "[ends: the token held out, waiting]")

    def setUp(self):
        super().setUp()
        doc = self.store.load("guild-receptionist")
        doc["sections"]["dialog"]["data"] = {"lines": [
            {"key": "warning", "text": "Put that back, right now."},
            {"key": "claim", "text": "The bins are mine, keeper."},
        ]}
        self.store.save(doc)
        doc = self.store.load("caught-at-the-bins")
        panels = [dict(r) for r in PANELS]
        panels[1]["seconds"] = 9
        panels[1]["action"] = self.ACTION
        doc["sections"]["panels"]["data"] = {"panels": panels}
        doc["sections"]["script"]["data"] = {"beats": [
            {"panel": "caught", "speaker": "guild-receptionist",
             "lines": ["warning"], "sync": "as the token changes hands"},
            {"panel": "", "speaker": "guild-receptionist",
             "lines": ["claim"]},
        ]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        self.approve_picture("caught")

    def caught_segment(self, plan):
        return next(s for s in plan["segments"] if s["panel"] == "caught")

    def test_the_rows_length_stands_over_the_runs(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels", seconds=3)
        by_panel = {s["panel"]: s for s in plan["segments"]}
        self.assertEqual(by_panel["caught"]["seconds"], 9)
        self.assertEqual(by_panel["bins"]["seconds"], 3)
        one = film_comp.compile_panel(self.game, self.store, self.doc,
                                      "panels", "caught", seconds=3)
        self.assertEqual(one["segments"][0]["seconds"], 9)

    def test_the_panels_lines_fit_to_its_authored_length(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        seg = self.caught_segment(plan)
        self.assertEqual(seg["seconds"], 9)
        self.assertTrue(seg["lines"])
        for line in seg["lines"]:
            self.assertEqual(line["track"]["fit"], "segment")
        total = sum(l["track"]["seconds"] for l in seg["lines"])
        self.assertAlmostEqual(total, 9, places=2)

    def test_a_beats_sync_point_rides_its_lines(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        seg = self.caught_segment(plan)
        by_key = {l["track"]["key"]: l for l in seg["lines"]}
        self.assertEqual(by_key["warning"]["sync"],
                         "as the token changes hands")
        self.assertNotIn("sync", by_key["claim"])

    def test_the_action_stands_in_the_clip_prompt_and_not_the_stills(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        seg = self.caught_segment(plan)
        self.assertIn("holds out the token", seg["prompt"])
        fields = self.doc["sections"]["panels"]["data"]
        row = next(r for r in fields["panels"] if r["id"] == "caught")
        still = panel_comp.panel_words(self.game, self.store, "caught",
                                       row, fields=fields)
        self.assertNotIn("holds out the token", still)


class AuthoredTransitions(FilmCase):
    """Issue #2544: a panel row's authored transition into it rides
    its segment as data — the kind and, where the kind takes one,
    its length in seconds — and the plan's boundaries are those
    transitions, in order, for the join leg to execute. The first
    filmed panel carries a cut: nothing stands before it to move
    from. A kind the vocabulary does not hold reads as a cut here;
    `dd check` is where it is named."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        panels = [dict(r) for r in PANELS]
        panels[2]["clip"] = True
        panels[1]["transition"] = "dissolve"
        panels[1]["transition_seconds"] = 0.5
        panels[2]["transition"] = "fade"
        panels[2]["transition_seconds"] = 1
        doc["sections"]["panels"]["data"] = {"panels": panels}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)

    def test_each_segment_carries_the_transition_into_it(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        by_panel = {s["panel"]: s for s in plan["segments"]}
        self.assertEqual(by_panel["bins"]["transition"],
                         {"kind": "cut", "seconds": None})
        self.assertEqual(by_panel["caught"]["transition"],
                         {"kind": "dissolve", "seconds": 0.5})
        self.assertEqual(by_panel["offer"]["transition"],
                         {"kind": "fade", "seconds": 1.0})

    def test_the_plans_boundaries_are_the_segments_transitions(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        self.assertEqual(film_comp.plan_boundaries(plan),
                         [{"kind": "dissolve", "seconds": 0.5},
                          {"kind": "fade", "seconds": 1.0}])

    def test_a_named_panels_segment_carries_its_own_rows_transition(self):
        one = film_comp.compile_panel(self.game, self.store, self.doc,
                                      "panels", "offer")
        self.assertEqual(one["segments"][0]["transition"],
                         {"kind": "fade", "seconds": 1.0})

    def test_row_transition_reads_tolerantly(self):
        self.assertEqual(film_comp.row_transition({}),
                         {"kind": "cut", "seconds": None})
        self.assertEqual(film_comp.row_transition(
            {"transition": "swirl", "transition_seconds": 2}),
            {"kind": "cut", "seconds": None})
        self.assertEqual(film_comp.row_transition(
            {"transition": "match"}), {"kind": "match", "seconds": None})
        self.assertEqual(film_comp.row_transition(
            {"transition": "dissolve", "transition_seconds": "0.5"}),
            {"kind": "dissolve", "seconds": 0.5})
        # A length standing on a cut is data the leg does not read;
        # the check names it, the compile reads the kind alone.
        self.assertEqual(film_comp.row_transition(
            {"transition": "cut", "transition_seconds": 2}),
            {"kind": "cut", "seconds": None})


class CrossPanelState(FilmCase):
    """Issues #2566, #2565: a panel row can stand as another row,
    composed by inheritance with its stated difference applied; and
    a scene's props carry state from panel to panel, the state
    riding each segment as data."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        panels = [dict(r) for r in PANELS]
        panels[2] = {"id": "offer", "same_as": "caught",
                     "changes": "Her arms are unfolded, and she is "
                                "smiling.",
                     "clip": True}
        doc["sections"]["panels"]["data"] = {
            "panels": panels,
            "props": [
                {"panel": "bins", "prop": "cards", "count": 21,
                 "position": "spread across the table"},
                {"panel": "offer", "prop": "cards", "count": 18},
            ]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)

    def test_the_referencing_panel_composes_by_inheritance(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        offer = next(s for s in plan["segments"]
                     if s["panel"] == "offer")
        # The source panel's own words stand in the segment...
        self.assertIn("The receptionist, arms folded, looking down",
                      offer["prompt"])
        self.assertIn(SUMMARY, offer["prompt"])
        # ...with the stated difference applied as its own sentence.
        self.assertIn("Her arms are unfolded, and she is smiling.",
                      offer["prompt"])

    def test_the_effective_row_inherits_and_the_rows_own_words_win(self):
        fields = self.doc["sections"]["panels"]["data"]
        row = panel_comp.panel_row(fields, "offer")
        eff = panel_comp.effective_row(fields, row)
        self.assertEqual(eff["description"],
                         "The receptionist, arms folded, looking down.")
        self.assertEqual(eff["cast"], ["guild-receptionist"])
        self.assertEqual(eff["framing"], "close two-shot")
        own = panel_comp.effective_row(
            fields, {"id": "offer", "same_as": "caught",
                     "description": "Her hands, open on the table."})
        self.assertEqual(own["description"],
                         "Her hands, open on the table.")
        plain = panel_comp.effective_row(fields, PANELS[0])
        self.assertEqual(plain["description"], PANELS[0]["description"])

    def test_prop_state_rides_each_segment_as_data(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        by_panel = {s["panel"]: s for s in plan["segments"]}
        self.assertEqual(by_panel["bins"]["props"],
                         [{"prop": "cards", "count": 21,
                           "position": "spread across the table"}])
        # Nothing restates the cards on 'caught': their state stands
        # as the last panel set it.
        self.assertEqual(by_panel["caught"]["props"],
                         [{"prop": "cards", "count": 21,
                           "position": "spread across the table"}])
        # 'offer' changes the count; the position it does not
        # restate carries forward.
        self.assertEqual(by_panel["offer"]["props"],
                         [{"prop": "cards", "count": 18,
                           "position": "spread across the table"}])


class SubCompositions(FilmCase):
    """Issues #2562, #2563: a panel's parts compose as structure —
    an inset speaks in the panel's words (it stands inside the
    frame the still draws), and an internal cut speaks in the film
    segment's prompt and rides it as data (a still cannot show a
    sequence; the shot's second composition is the film's to
    execute)."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS,
            "parts": [
                {"panel": "bins", "name": "monitor", "kind": "inset",
                 "description": "The same room from the monitor's "
                                "camera",
                 "framing": "tight on the door",
                 "register": "security footage"},
                {"panel": "caught", "name": "hands", "kind": "cut",
                 "description": "Her hands, flat on the table",
                 "framing": "detail close-up"},
            ]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        for pid in ("bins", "caught"):
            self.approve_picture(pid)

    def test_the_inset_speaks_in_the_panels_words(self):
        words = panel_comp.panel_words(
            self.game, self.store, "bins", PANELS[0],
            fields=self.doc["sections"]["panels"]["data"])
        self.assertIn("Inset monitor: The same room from the "
                      "monitor's camera, tight on the door, "
                      "security footage", words)

    def test_the_internal_cut_speaks_and_rides_the_segment(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc,
                                       "panels")
        caught = next(s for s in plan["segments"]
                      if s["panel"] == "caught")
        self.assertIn("Internal cut to hands: Her hands, flat on "
                      "the table, detail close-up", caught["prompt"])
        self.assertEqual(caught["parts"],
                         [{"name": "hands", "kind": "cut",
                           "description": "Her hands, flat on the table",
                           "framing": "detail close-up"}])
        bins = next(s for s in plan["segments"] if s["panel"] == "bins")
        self.assertNotIn("parts", bins)


class CastEdges(FilmCase):
    """Issues #2568, #2569: a panel can name the form of a cast
    subject it uses — the name resolving against the subject's
    reference pool by its tags (issue #2561's dimension), an
    unresolvable name named by the packet itself — and a scene's
    panel-local entities, declared once, speak in the packets of
    the panels they stand in, like cast."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS,
            "forms": [{"panel": "caught",
                       "subject": "guild-receptionist",
                       "form": "film-design"}],
            "entities": [{"name": "the blue van",
                          "description": "A battered blue van, its "
                                         "left headlight hanging "
                                         "loose",
                          "panels": ["bins", "caught"]}]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.fields = self.doc["sections"]["panels"]["data"]

    def words(self, panel):
        row = panel_comp.panel_row(self.fields, panel)
        return panel_comp.panel_words(self.game, self.store, panel,
                                      row, fields=self.fields)

    def test_a_resolved_form_is_selected_and_named(self):
        from depthdriver.data import add_ref
        add_ref(self.store, "npc", "guild-receptionist",
                _png(self.root / "wip" / "design.png"),
                "identity", "front", tags=["film-design"])
        self.assertIn("Identity of Guild Receptionist, in the "
                      "film-design form:", self.words("caught"))

    def test_an_unresolvable_form_is_named_by_the_packet(self):
        self.assertIn("names the form 'film-design' for Guild "
                      "Receptionist, but no entry in Guild "
                      "Receptionist's reference pool carries that "
                      "name", self.words("caught"))
        self.assertIn("Identity of Guild Receptionist:",
                      self.words("caught"))

    def test_the_entity_speaks_where_it_stands_and_nowhere_else(self):
        self.assertIn("Entity the blue van: A battered blue van, "
                      "its left headlight hanging loose",
                      self.words("bins"))
        self.assertIn("Entity the blue van", self.words("caught"))
        self.assertNotIn("blue van", self.words("offer"))


class AuthoredAnimation(FilmCase):
    """Issues #2579, #2567: a panel's authored animation is spoken
    in its film segment's prompt and carried in the segment as
    data — the element, its layer, its shape and its ends — while
    the panel's still words never carry it: a still cannot show a
    change over time. An in-place change is one row whose from and
    to both stand on a held composition."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS,
            "animations": [
                {"panel": "bins", "element": "the counter",
                 "layer": "detail", "shape": "steps", "from": "0",
                 "to": "9", "at": "second 2"},
                {"panel": "caught", "element": "her grin",
                 "layer": "subject", "shape": "ramp",
                 "from": "closed", "to": "wide"}]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.fields = self.doc["sections"]["panels"]["data"]
        self.approve_picture("bins")
        self.approve_picture("caught")

    def segment(self, panel):
        plan = film_comp.compile_scene(self.game, self.store,
                                       self.doc, "panels")
        return next(s for s in plan["segments"]
                    if s["panel"] == panel)

    def test_the_segment_carries_the_animation_as_data(self):
        self.assertEqual(self.segment("bins")["animations"], [
            {"element": "the counter", "layer": "detail",
             "shape": "steps", "from": "0", "to": "9",
             "at": "second 2"}])
        self.assertEqual(self.segment("caught")["animations"], [
            {"element": "her grin", "layer": "subject",
             "shape": "ramp", "from": "closed", "to": "wide"}])

    def test_the_segment_prompt_speaks_the_animation(self):
        self.assertIn("Animation the counter: the detail layer, "
                      "steps from 0 to 9, at second 2.",
                      self.segment("bins")["prompt"])
        self.assertIn("Animation her grin: the subject layer, "
                      "ramps from closed to wide.",
                      self.segment("caught")["prompt"])

    def test_the_still_words_never_carry_the_animation(self):
        row = panel_comp.panel_row(self.fields, "bins")
        words = panel_comp.panel_words(self.game, self.store, "bins",
                                       row, fields=self.fields)
        self.assertNotIn("Animation", words)
        self.assertNotIn("counter", words)


class SceneDetails(FilmCase):
    """Issue #2581: the scene's standing detail objects ride a
    segment as data — the scene-wide objects in every panel, a
    panel-named row of the same name standing over the scene-wide
    row for its panel — and are never spoken into the prompt: a
    detail treatment is typeset text and format, read exactly by
    the legs that typeset and composite."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS,
            "details": [
                {"name": "caption face",
                 "words": "Captions in the house face, low in "
                          "the frame."},
                {"name": "caption face",
                 "words": "Captions in the house face, burned "
                          "white for the night panels.",
                 "panels": ["caught"]},
                {"name": "film border",
                 "words": "A film-strip border on the long edges.",
                 "panels": ["bins"]}]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        self.approve_picture("caught")

    def segment(self, panel):
        plan = film_comp.compile_scene(self.game, self.store,
                                       self.doc, "panels")
        return next(s for s in plan["segments"]
                    if s["panel"] == panel)

    def test_the_scene_wide_object_stands_in_every_panel(self):
        self.assertEqual(self.segment("bins")["details"], [
            {"name": "caption face",
             "words": "Captions in the house face, low in "
                      "the frame."},
            {"name": "film border",
             "words": "A film-strip border on the long edges."}])

    def test_a_panel_named_row_overrides_for_its_panel(self):
        self.assertEqual(self.segment("caught")["details"], [
            {"name": "caption face",
             "words": "Captions in the house face, burned white "
                      "for the night panels."}])

    def test_the_details_are_never_spoken(self):
        self.assertNotIn("house face",
                         self.segment("bins")["prompt"])
        self.assertNotIn("house face",
                         self.segment("caught")["prompt"])


class LetteringAndFill(FilmCase):
    """Issues #2553, #2584: a panel's lettering rides its segment
    as data — its key, text, typesetting direction and timing —
    and is never spoken into the prompt, because text is typeset,
    never generated into art. A panel's generative fill rides as
    data too, and speaks in the prompt under its own label: the
    packet's one sanctioned invention, inside the detail layer."""

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS,
            "lettering": [
                {"panel": "bins", "key": "count", "text": "3",
                 "face": "a condensed grotesque", "weight": "black",
                 "placement": "centred", "scale": 2, "hold": 1.5,
                 "enter": "type-on", "exit": "fade"},
                {"panel": "bins", "key": "word", "text": "DAWN"}],
            "fills": [
                {"panel": "bins",
                 "latitude": "shadows and background detail"}]}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        self.approve_picture("caught")

    def segment(self, panel):
        plan = film_comp.compile_scene(self.game, self.store,
                                       self.doc, "panels")
        return next(s for s in plan["segments"]
                    if s["panel"] == panel)

    def test_the_lettering_rides_the_segment_as_data(self):
        self.assertEqual(self.segment("bins")["lettering"], [
            {"key": "count", "text": "3",
             "face": "a condensed grotesque", "weight": "black",
             "placement": "centred", "enter": "type-on",
             "exit": "fade", "scale": 2, "hold": 1.5},
            {"key": "word", "text": "DAWN"}])

    def test_the_lettering_is_never_spoken(self):
        prompt = self.segment("bins")["prompt"]
        self.assertNotIn("DAWN", prompt)
        self.assertNotIn("condensed grotesque", prompt)

    def test_a_panel_with_no_lettering_carries_none(self):
        segment = self.segment("caught")
        self.assertNotIn("lettering", segment)
        self.assertNotIn("fill", segment)

    def test_the_fill_rides_as_data_and_speaks_its_latitude(self):
        segment = self.segment("bins")
        self.assertEqual(segment["fill"],
                         {"latitude": "shadows and background detail"})
        self.assertIn("Detail fill: shadows and background detail.",
                      segment["prompt"])

    def test_the_still_words_carry_the_fill_but_not_the_lettering(self):
        fields = self.doc["sections"]["panels"]["data"]
        row = panel_comp.panel_row(fields, "bins")
        words = panel_comp.panel_words(self.game, self.store, "bins",
                                       row, fields=fields)
        self.assertIn("Detail fill: shadows and background detail.",
                      words)
        self.assertNotIn("DAWN", words)


class LockSchedule(FilmCase):
    """Issue #2554: the scene's lock schedule resolves per panel —
    a layer's home lock from the scene's start, a switch holding
    whole-scene for its layer from its panel onward, layers
    switching independently — and rides the segment as data, never
    spoken into the prompt."""

    LOCKS = [
        {"layer": "frame", "lock": "polished-chibi"},
        {"layer": "frame", "lock": "watercolor wash", "at": "caught"},
        {"layer": "subject", "lock": "muted anime", "at": "caught"},
        {"layer": "subject", "lock": "company style"},
    ]

    def setUp(self):
        super().setUp()
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": PANELS, "locks": self.LOCKS}
        self.store.save(doc)
        self.doc = self.store.load("caught-at-the-bins")
        self.approve_picture("bins")
        self.approve_picture("caught")

    def segment(self, panel):
        plan = film_comp.compile_scene(self.game, self.store,
                                       self.doc, "panels")
        return next(s for s in plan["segments"]
                    if s["panel"] == panel)

    def test_the_home_locks_stand_before_any_switch(self):
        self.assertEqual(self.segment("bins")["locks"],
                         {"frame": "polished-chibi",
                          "subject": "company style"})

    def test_a_switch_holds_from_its_panel_onward(self):
        self.assertEqual(self.segment("caught")["locks"],
                         {"frame": "watercolor wash",
                          "subject": "muted anime"})

    def test_the_resolution_reads_the_table_directly(self):
        fields = {"panels": PANELS, "locks": self.LOCKS}
        self.assertEqual(lock_mod.panel_locks(fields, "offer"),
                         {"frame": "watercolor wash",
                          "subject": "muted anime"})
        self.assertEqual(lock_mod.panel_locks(fields, "nowhere"), {})

    def test_the_locks_are_never_spoken(self):
        prompt = self.segment("caught")["prompt"]
        self.assertNotIn("watercolor wash", prompt)
        self.assertNotIn("muted anime", prompt)


class LayeredSegment(FilmCase):
    """A segment's prompt is the panel's own composition, so the
    scene's layers ride the film leg's packets on the same words
    (issues #2580, #2582, #2564)."""

    def test_a_segment_prompt_carries_the_environment_and_placement(self):
        row = dict(PANELS[1], environment="village")
        fields = {"panels": [row],
                  "environments": [{"id": "village",
                                    "description": "A cobbled village "
                                    "green at dawn."}],
                  "placements": [{"panel": "caught",
                                  "subject": "guild-receptionist",
                                  "x": 0.8, "y": 0.5, "depth": "foreground",
                                  "height": 0.6, "scale": 2}]}
        prompt = film_comp.segment_prompt(self.game, self.store, "caught",
                                          row, fields=fields)
        self.assertIn("A cobbled village green at dawn.", prompt)
        self.assertIn("guild-receptionist stands at the right of the "
                      "frame", prompt)
        self.assertIn("twice their standing height", prompt)


if __name__ == "__main__":
    unittest.main()
