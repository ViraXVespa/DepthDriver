"""Per-panel packets on the composer and the MCP surface (issue #2512).

The panels step makes one picture per panel row, and its composition —
the row's description as the prompt's core under the type lock, the
row's framing, the cast subjects' lent approved pictures as references
— stood only in the studio's panels family, so an agent driving the
MCP surface got a step-level packet and no panel's words at all
(Attempt 1 of the agentic video drive stopped on exactly that). The
composition lives in style/panels.py now, spoken by the run composer
(drivers/run.py plan()) and the studio alike. The composition's words
are the reviewed artefact and stand exercised by every panels run;
what stands proven here is what a run leaves behind it: the identity
back that files each answer against its panel row (issue #2513), the
art-needs read over the registry, and the cast lend's role record.
"""
from __future__ import annotations

import io
import json
import os
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import pictures as picreg
from depthdriver.core.store import Layout, Store
from depthdriver.drivers import run as R
from depthdriver.mcp.server import serve
from depthdriver.studio.backend import Backend
from tests.helpers import RootCase, mcp_route, template_game

SUMMARY = ("A stern guild receptionist, silver-streaked dark hair in a "
           "tight bun, green tabard.")
PANELS = [
    {"id": "bins", "description": "A figure crouched by the refuse bins at dawn.",
     "cast": [], "player": "from-behind", "framing": "wide establishing shot"},
    {"id": "caught", "description": "The receptionist, arms folded, looking down.",
     "cast": ["guild-receptionist"], "player": "over-shoulder",
     "framing": "close two-shot"},
    {"id": "offer", "description": "Hands taking the offered token and loaf.",
     "cast": ["npc/guild-receptionist"], "player": "hands",
     "framing": "detail close-up"},
]


def _png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), (200, 40, 40)).save(path)
    return path


class PanelCase(RootCase):
    """A template game holding one scene with three panel rows and one
    cast subject; the cast picture arrangements are each test's own."""

    def setUp(self):
        self.root = template_game("Panel packets")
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
        self.fields = {"panels": PANELS}

    def approve(self, rel: str, *, step: str, when: float) -> Path:
        """One approved picture on the cast subject, at a stated time."""
        path = _png(self.root / rel)
        os.utime(path, (when, when))
        doc = self.store.load("guild-receptionist")
        picreg.add_picture(doc, {"file": rel, "state": "approved", "step": step})
        self.store.save(doc)
        return path

    def plan(self, panel, **kw):
        return R.plan(self.game, "still", type_id="story-scene", step="panels",
                      subject="caught-at-the-bins", fields=self.fields,
                      store=self.store, panel=panel, seed=3, **kw)


class CastLend(PanelCase):
    def test_the_casts_approved_picture_is_fed_with_its_role_record(self):
        portrait = self.approve("subjects/npc/guild-receptionist/portrait.png",
                                step="portrait", when=1000)
        plan = self.plan("caught")
        self.assertEqual(plan.uploads[0], portrait)
        record = plan.refs_used[0]
        self.assertEqual(record["chose"], "cast")
        self.assertEqual(record["subject"], "guild-receptionist")
        self.assertEqual(record["path"],
                         "subjects/npc/guild-receptionist/portrait.png")

class McpSurface(PanelCase):
    def setUp(self):
        super().setUp()
        self.backend = Backend(self.game)

    def call(self, name, args=None, mid=1, write=False):
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"),
              out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def test_art_needs_attaches_one_packet_per_missing_panel(self):
        needs = self.call("art_needs", {"type": "story-scene",
                                        "id": "caught-at-the-bins"})
        step = next(s for s in needs["steps"] if s["id"] == "panels")
        self.assertEqual(step["finish_blocker"], "no_panels")
        self.assertEqual(step["missing"], ["bins", "caught", "offer"])
        self.assertIsNone(step["packet"])
        packets = step["packets"]
        self.assertEqual([p["panel"] for p in packets],
                         ["bins", "caught", "offer"])
        self.assertIn("refuse bins at dawn", packets[0]["prompt"])
        self.assertIn("offered token", packets[2]["prompt"])


class ArtNeedsStateLanguage(McpSurface):
    """Issue #2573: the map states a scene's art state in the state's
    own terms. On an agent-authored scene the Start step is never
    finished, so the flow gate pinned every later step to it and the
    map passed the gate through verbatim — filled steps carried
    blocked_by "start" — and the variants step, which declares no
    need and no required field, read as blocked / "empty" though its
    standing empty is by design for a single-version film."""

    def complete_the_storyboard(self):
        """Fill the script step and approve one picture per panel row,
        so the scene's storyboard stands complete and correct."""
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["details"]["data"] = {
            "summary": "A receptionist catches a figure at the bins."}
        doc["sections"]["script"]["data"] = {
            "beats": [{"panel": "bins", "lines": ["bins.one"]},
                      {"panel": "caught", "lines": ["caught.one"]},
                      {"panel": "offer", "lines": ["offer.one"]}]}
        self.store.save(doc)
        for row in PANELS:
            rel = f"subjects/story-scene/caught-at-the-bins/{row['id']}.png"
            _png(self.root / rel)
            doc = self.store.load("caught-at-the-bins")
            picreg.add_picture(doc, {"file": rel, "state": "approved",
                                     "step": "panels", "panel": row["id"]})
            self.store.save(doc)

    def needs(self, subject="caught-at-the-bins"):
        return self.call("art_needs", {"type": "story-scene", "id": subject})

    def test_filled_steps_carry_no_blocked_by(self):
        self.complete_the_storyboard()
        needs = self.needs()
        for step_id in ("details", "panels", "script"):
            step = next(s for s in needs["steps"] if s["id"] == step_id)
            self.assertEqual(step["state"], "filled", step_id)
            self.assertIsNone(step["blocked_by"], step_id)
            self.assertIsNone(step["blocked_by_label"], step_id)
        self.assertEqual(needs["counts"]["steps_blocked"], 0)

    def test_an_optional_step_standing_empty_reads_empty_by_design(self):
        self.complete_the_storyboard()
        needs = self.needs()
        variants = next(s for s in needs["steps"] if s["id"] == "variants")
        self.assertEqual(variants["state"], "empty")
        self.assertIsNone(variants["blocker"])
        self.assertIsNone(variants["needs_kind"])
        self.assertIsNone(variants["blocked_by"])
        self.assertEqual(variants["finish_blocker"], "empty",
                         "the flow's raw code still stands, stated as a code")
        self.assertEqual(needs["counts"]["steps_empty"], 2,
                         "variants and cast both stand empty by design")
        total = sum(needs["counts"][k] for k in
                    ("steps_filled", "steps_gap", "steps_blocked", "steps_empty"))
        self.assertEqual(total, len(needs["steps"]))

    def test_a_step_declaring_a_need_and_unwritten_still_reads_blocked(self):
        # An area's overview step: two optional fields, and a declared
        # pictures need. Standing unwritten its finish blocker is the
        # same "empty" code the variants step carries — but the need
        # makes its emptiness a genuine cannot-proceed.
        self.store.create("area", "An Unwritten Area", "unwritten-area")
        needs = self.call("art_needs", {"type": "area", "id": "unwritten-area"})
        overview = next(s for s in needs["steps"] if s["id"] == "overview")
        self.assertEqual(overview["finish_blocker"], "empty")
        self.assertEqual(overview["needs"], ["pictures"])
        self.assertEqual(overview["state"], "blocked",
                         "a step that declares a need and stands unwritten "
                         "is blocked, not empty-by-design")
        self.assertIn("holds nothing yet", overview["blocker"])


class AnswerPath(PanelCase):
    """The identity back (issue #2513): the agent-route run for a
    panels step names its panel row in the step request it serves and
    in the answer it accepts, and register-back files the artifact
    against that row, so the per-panel count moves as panels land."""

    def setUp(self):
        super().setUp()
        self.game.config["generation"] = {
            "backend": "agent",
            "agent": {"tool": "test-tools",
                      "capabilities": ["text-to-image", "multi-reference"]}}
        self.backend = Backend(self.game)

    def call(self, name, args=None, mid=1, write=False):
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": mid, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(self.backend, write=write, inp=io.StringIO(json.dumps(req) + "\n"),
              out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def _run_answered(self, panel, answer_panel="__same__"):
        """One agent-route panels run, answered from a thread's watch:
        returns (job, request) once the job settles."""
        import threading
        import time

        from depthdriver.drivers import backends as B
        from depthdriver.drivers import execute

        box = {}

        def go():
            box["job"] = execute.run_to_end(
                self.game, self.store, "still", type_id="story-scene",
                step="panels", subject="caught-at-the-bins",
                fields=self.fields, panel=panel, seed=3)

        thread = threading.Thread(target=go, daemon=True)
        thread.start()
        # The session folder is named by the job id, which the thread's
        # run creates; find the request by watching the runs folder.
        runs = self.game.wip / "agent-runs"
        request = None
        deadline = time.time() + 30
        while time.time() < deadline:
            if runs.is_dir():
                for folder in runs.iterdir():
                    if (folder / B.REQUEST_FILE).is_file():
                        request = json.loads(
                            (folder / B.REQUEST_FILE).read_text())
                        session = folder
                        break
            if request is not None:
                break
            time.sleep(0.05)
        self.assertIsNotNone(request, "the agent route never wrote its request")
        made = _png(self.root / "wip" / f"made-{panel}.png")
        B.write_answer(session, [made], tool="test-tools",
                       panel=panel if answer_panel == "__same__" else answer_panel)
        thread.join(30)
        self.assertFalse(thread.is_alive(), "the answered run never settled")
        return box["job"], request

    def test_the_request_names_its_panel_and_the_answer_files_against_it(self):
        job, request = self._run_answered("caught")
        self.assertEqual(request["panel"], "caught")
        self.assertIn("panel caught", request["answer"])
        self.assertEqual(job.status, "done", job.error)
        self.assertEqual(job.result["record"]["panel"], "caught")
        self.assertEqual(job.result["added"][0]["panel"], "caught")
        doc = self.store.load("caught-at-the-bins")
        entry = next(e for e in picreg.registry(doc).values()
                     if e.get("step") == "panels")
        self.assertEqual(entry["panel"], "caught")

    def test_an_answer_naming_a_different_panel_is_refused(self):
        job, _request = self._run_answered("caught", answer_panel="offer")
        self.assertEqual(job.status, "error", job.result)
        self.assertIn("names panel caught", job.error)
        self.assertIn("names panel offer", job.error)
        doc = self.store.load("caught-at-the-bins")
        self.assertEqual([e for e in picreg.registry(doc).values()
                          if e.get("step") == "panels"], [])

    def test_an_answer_that_names_no_panel_files_against_the_requests(self):
        job, _request = self._run_answered("caught", answer_panel=None)
        self.assertEqual(job.status, "done", job.error)
        self.assertEqual(job.result["added"][0]["panel"], "caught")

    def test_the_count_moves_as_panels_land(self):
        job, _request = self._run_answered("caught")
        self.assertEqual(job.status, "done", job.error)
        doc = self.store.load("caught-at-the-bins")
        entry = next(e for e in picreg.registry(doc).values()
                     if e.get("step") == "panels")
        picreg.judge(doc, entry, "approved")
        self.store.save(doc)
        row = next(r for r in self.backend.step_states(doc) if r["id"] == "panels")
        self.assertEqual(row["finish_missing"], ["bins", "offer"])
        needs = self.call("art_needs", {"type": "story-scene",
                                        "id": "caught-at-the-bins"})
        step = next(s for s in needs["steps"] if s["id"] == "panels")
        self.assertEqual(step["missing"], ["bins", "offer"])
        self.assertEqual([p["panel"] for p in step["packets"]], ["bins", "offer"])

    def test_register_back_refuses_a_panel_the_table_does_not_hold(self):
        import types

        from depthdriver.drivers import execute
        from depthdriver.drivers.run import RunError

        made = _png(self.root / "wip" / "loose.png")
        plan = types.SimpleNamespace(
            saved=[made], panel="nowhere", provenance={}, sent={},
            composed={}, used={}, workflow={"id": "klein-base-4b"},
            refs_used=[], streams_excluded=[])
        with self.assertRaises(RunError) as caught:
            execute.register_back(self.game, self.store, "caught-at-the-bins",
                                  plan, route="agent", job_id="t1", step="panels")
        self.assertIn("no panel called nowhere", str(caught.exception))

    def test_register_back_refuses_a_panel_on_a_step_with_no_table(self):
        import types

        from depthdriver.drivers import execute
        from depthdriver.drivers.run import RunError

        made = _png(self.root / "wip" / "loose2.png")
        plan = types.SimpleNamespace(
            saved=[made], panel="caught", provenance={}, sent={},
            composed={}, used={}, workflow={"id": "klein-base-4b"},
            refs_used=[], streams_excluded=[])
        with self.assertRaises(RunError) as caught:
            execute.register_back(self.game, self.store, "caught-at-the-bins",
                                  plan, route="agent", job_id="t2", step="details")
        self.assertIn("holds no panels table", str(caught.exception))

    def test_write_answer_records_the_panel(self):
        from depthdriver.drivers import backends as B

        session = self.root / "wip" / "agent-runs" / "job-x"
        session.mkdir(parents=True)
        (session / B.REQUEST_FILE).write_text("{}")
        made = _png(self.root / "wip" / "answer.png")
        path = B.write_answer(session, [made], tool="test-tools", panel="caught")
        doc = json.loads(path.read_text())
        self.assertEqual(doc["panel"], "caught")


ENVIRONMENTS = [
    {"id": "village", "description": "A cobbled village green at dawn, "
     "cottages around a well.", "art": "village-green",
     "horizon": 0.4, "depth_scale": 0.5},
]
LAYER_PANELS = [
    {"id": "arrival", "description": "The receptionist crosses the green.",
     "cast": ["guild-receptionist"], "player": "absent",
     "framing": "wide establishing shot", "environment": "village"},
    {"id": "well", "description": "The receptionist at the well, bucket in hand.",
     "cast": ["guild-receptionist"], "player": "absent",
     "framing": "medium shot", "environment": "village"},
    {"id": "road", "description": "The road out of the village, empty.",
     "cast": [], "player": "absent", "framing": "wide shot"},
]


class LayerCase(PanelCase):
    """The PanelCase scene with one declared environment, two panels
    standing in it, and an art subject to lend the place's picture."""

    def setUp(self):
        super().setUp()
        self.store.create("area", "Village Green", "village-green")
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {
            "panels": LAYER_PANELS, "environments": ENVIRONMENTS}
        self.store.save(doc)
        self.fields = {"panels": LAYER_PANELS, "environments": ENVIRONMENTS}

    def approve_art(self, rel: str, *, when: float) -> Path:
        path = _png(self.root / rel)
        os.utime(path, (when, when))
        doc = self.store.load("village-green")
        picreg.add_picture(doc, {"file": rel, "state": "approved",
                                 "step": "overview"})
        self.store.save(doc)
        return path

    def words(self, panel, fields=None):
        from depthdriver.style import panels as panel_comp
        row = next(r for r in LAYER_PANELS if r["id"] == panel)
        return panel_comp.panel_words(self.game, self.store, panel, row,
                                      fields=self.fields if fields is None
                                      else fields)


class EnvironmentWords(LayerCase):
    def test_the_environment_layer_rides_the_packet(self):
        words = self.words("arrival")
        self.assertIn("A cobbled village green at dawn, cottages around "
                      "a well.", words)

    def test_one_declaration_serves_every_panel_that_stands_in_it(self):
        for panel in ("arrival", "well"):
            self.assertIn("cobbled village green", self.words(panel))

    def test_a_panel_naming_no_environment_carries_none(self):
        self.assertNotIn("cobbled village green", self.words("road"))

    def test_an_undeclared_environment_refuses_in_plain_words(self):
        from depthdriver.style.panels import PanelError
        row = dict(LAYER_PANELS[0], environment="nowhere")
        from depthdriver.style import panels as panel_comp
        with self.assertRaises(PanelError) as caught:
            panel_comp.panel_words(self.game, self.store, "arrival", row,
                                   fields=self.fields)
        self.assertIn("nowhere", str(caught.exception))
        self.assertIn("does not declare", str(caught.exception))


class EnvironmentLend(LayerCase):
    def test_the_plate_is_fed_ahead_of_the_cast_with_its_role_record(self):
        plate = self.approve_art(
            "subjects/area/village-green/overview.png", when=900)
        portrait = self.approve(
            "subjects/npc/guild-receptionist/portrait.png",
            step="portrait", when=1000)
        plan = self.plan("arrival")
        self.assertEqual(plan.uploads[0], plate)
        self.assertEqual(plan.uploads[1], portrait)
        record = plan.refs_used[0]
        self.assertEqual(record["chose"], "environment")
        self.assertEqual(record["subject"], "village-green")
        self.assertEqual(record["environment"], "village")
        self.assertEqual(plan.refs_used[1]["chose"], "cast")

    def test_an_environment_with_no_approved_picture_is_carried_by_words(self):
        plan = self.plan("arrival")
        self.assertTrue(any("village" in w and "carried by its words" in w
                            for w in plan.warnings), plan.warnings)
        self.assertIn("cobbled village green", plan.composed["prompt"])


PLACEMENTS = [
    {"panel": "caught", "subject": "guild-receptionist", "x": 0.8,
     "y": 0.5, "depth": "foreground", "height": 0.6, "scale": 2},
]


class PlacementCase(PanelCase):
    """The PanelCase scene with placement rows over its panels."""

    def fields_with(self, placements):
        return {"panels": PANELS, "placements": placements}

    def words(self, panel, placements):
        from depthdriver.style import panels as panel_comp
        row = next(r for r in PANELS if r["id"] == panel)
        return panel_comp.panel_words(self.game, self.store, panel, row,
                                      fields=self.fields_with(placements))


class PlacementWords(PlacementCase):
    def test_a_placement_is_spoken_as_direction(self):
        words = self.words("caught", PLACEMENTS)
        self.assertIn("guild-receptionist stands at the right of the "
                      "frame, midway down the frame, in the foreground",
                      words)
        self.assertIn("taking up 120% of the frame's height", words)
        self.assertIn("twice their standing height", words)

    def test_a_placement_at_scale_one_says_no_multiple(self):
        rows = [dict(PLACEMENTS[0], scale=None)]
        words = self.words("caught", rows)
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("standing height (", words)
        self.assertNotIn("twice", words)

    def test_the_same_subject_at_two_scales_in_one_panel(self):
        rows = PLACEMENTS + [{"panel": "caught",
                              "subject": "guild-receptionist", "x": 0.1,
                              "y": 0.2, "depth": "background",
                              "height": 0.6, "scale": 0.5}]
        words = self.words("caught", rows)
        self.assertIn("twice their standing height", words)
        self.assertIn("half their standing height", words)
        self.assertIn("in the background", words)

    def test_a_scale_relation_is_stated_between_subjects(self):
        self.store.create("npc", "Watcher", "watcher")
        panels = [dict(PANELS[1], cast=["guild-receptionist", "watcher"])]
        rows = PLACEMENTS + [{"panel": "caught", "subject": "watcher",
                              "x": 0.2, "y": 0.5, "depth": "midground",
                              "height": 0.06}]
        from depthdriver.style import panels as panel_comp
        words = panel_comp.panel_words(
            self.game, self.store, "caught", panels[0],
            fields={"panels": panels, "placements": rows})
        self.assertIn("guild-receptionist stands 20 times the height "
                      "of watcher", words)

    def test_a_vacated_placement_speaks_the_empty_place(self):
        rows = [{"panel": "bins", "subject": "guild-receptionist",
                 "x": 0.5, "y": 0.8, "depth": "foreground",
                 "vacated": True}]
        words = self.words("bins", rows)
        self.assertIn("guild-receptionist is gone from where they stood",
                      words)
        self.assertIn("the place stands empty", words)

    def test_a_placement_naming_no_subject_record_refuses(self):
        from depthdriver.style.panels import PanelError
        rows = [{"panel": "caught", "subject": "ghost", "x": 0.5}]
        with self.assertRaises(PanelError) as caught:
            self.words("caught", rows)
        self.assertIn("ghost", str(caught.exception))


PERSPECTIVE_ENV = {"id": "village",
                   "description": "A cobbled village green at dawn.",
                   "horizon": 0.4, "depth_scale": 0.5}
PERSPECTIVE_PANEL = {"id": "caught",
                     "description": "The receptionist, arms folded, "
                                    "looking down.",
                     "cast": ["guild-receptionist"],
                     "player": "over-shoulder",
                     "framing": "close two-shot",
                     "environment": "village"}


class PerspectiveCase(PanelCase):
    """The PanelCase scene with one panel standing in an environment
    that carries perspective data (issue #2577)."""

    def words(self, placements, env=None, panel=None):
        from depthdriver.style import panels as panel_comp
        row = PERSPECTIVE_PANEL if panel is None else panel
        fields = {"panels": [row],
                  "environments": [PERSPECTIVE_ENV if env is None else env],
                  "placements": placements}
        return panel_comp.panel_words(self.game, self.store, row["id"],
                                      row, fields=fields)

    def placement(self, **kw):
        row = {"panel": "caught", "subject": "guild-receptionist",
               "height": 0.6}
        row.update(kw)
        return row


class PerspectiveWords(PerspectiveCase):
    def test_the_background_keeps_the_depth_scale(self):
        words = self.words([self.placement(depth="background")])
        self.assertIn("taking up 30% of the frame's height", words)
        self.assertIn("(at half their standing height by the place's "
                      "depth)", words)

    def test_the_foreground_keeps_the_standing_height(self):
        words = self.words([self.placement(depth="foreground")])
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("by the place's depth", words)
        self.assertNotIn("standing height (", words)

    def test_the_midground_keeps_the_geometric_midpoint(self):
        env = dict(PERSPECTIVE_ENV, depth_scale=0.25)
        words = self.words([self.placement(depth="midground")], env=env)
        self.assertIn("taking up 30% of the frame's height", words)
        self.assertIn("(at half their standing height by the place's "
                      "depth)", words)

    def test_where_the_feet_stand_reads_against_the_horizon(self):
        # At the horizon the ground-plane reading gives the background
        # limit, whatever plane the row names; at the frame's bottom
        # it gives the foreground limit.
        words = self.words([self.placement(depth="foreground", y=0.4)])
        self.assertIn("taking up 30% of the frame's height", words)
        words = self.words([self.placement(depth="background", y=1.0)])
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("by the place's depth", words)

    def test_the_span_between_horizon_and_bottom_reads_geometrically(self):
        env = dict(PERSPECTIVE_ENV, depth_scale=0.25)
        words = self.words([self.placement(y=0.7)], env=env)
        self.assertIn("taking up 30% of the frame's height", words)
        self.assertIn("(at half their standing height by the place's "
                      "depth)", words)

    def test_an_authored_scale_overrides_the_derivation(self):
        words = self.words([self.placement(depth="background", scale=2)])
        self.assertIn("taking up 120% of the frame's height", words)
        self.assertIn("(at twice their standing height)", words)
        self.assertNotIn("by the place's depth", words)

    def test_no_depth_scale_no_derivation(self):
        env = {"id": "village",
               "description": "A cobbled village green at dawn.",
               "horizon": 0.4}
        words = self.words([self.placement(depth="background")], env=env)
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("by the place's depth", words)

    def test_no_environment_no_derivation(self):
        panel = {k: v for k, v in PERSPECTIVE_PANEL.items()
                 if k != "environment"}
        words = self.words([self.placement(depth="background")],
                           panel=panel)
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("by the place's depth", words)

    def test_a_derived_multiple_speaks_without_a_height(self):
        row = self.placement(depth="background")
        del row["height"]
        words = self.words([row])
        self.assertIn("at half their standing height by the place's "
                      "depth", words)
        self.assertNotIn("taking up", words)

    def test_a_depth_outside_the_vocabulary_derives_nothing(self):
        words = self.words([self.placement(depth="upstage")])
        self.assertIn("taking up 60% of the frame's height", words)
        self.assertNotIn("by the place's depth", words)

    def test_the_scale_relation_reads_the_derived_sizes(self):
        self.store.create("npc", "Watcher", "watcher")
        panel = dict(PERSPECTIVE_PANEL,
                     cast=["guild-receptionist", "watcher"])
        rows = [self.placement(depth="foreground"),
                {"panel": "caught", "subject": "watcher",
                 "depth": "background", "height": 0.6}]
        words = self.words(rows, panel=panel)
        self.assertIn("guild-receptionist stands twice the height "
                      "of watcher", words)


class IdentitySeparation(PanelCase):
    """Issue #2719: a cast member's identity prose stands in the
    composed words under its identity label, set apart from the
    panel's staging sentences — the two carried as different kinds
    of text, so an answering seat can tell who a person is from
    what the panel stages."""

    def test_cast_words_carry_each_member_under_its_identity_label(self):
        from depthdriver.style import panels as panel_comp

        row = next(r for r in PANELS if r["id"] == "caught")
        words = panel_comp.cast_words(self.game, self.store, "caught", row)
        self.assertTrue(words.startswith("Identity of Guild Receptionist: "))
        self.assertIn("silver-streaked dark hair", words)

    def test_the_panel_words_stage_first_and_label_the_identity(self):
        from depthdriver.style import panels as panel_comp

        row = next(r for r in PANELS if r["id"] == "caught")
        words = panel_comp.panel_words(self.game, self.store, "caught", row,
                                       fields=self.fields)
        self.assertIn("The receptionist, arms folded, looking down", words)
        self.assertIn("Identity of Guild Receptionist: A stern guild "
                      "receptionist", words)
        self.assertLess(words.index("arms folded"),
                        words.index("Identity of Guild Receptionist"))
        # The identity prose stands nowhere bare: its only occurrence
        # in the composed words is the labelled one.
        self.assertEqual(words.count("A stern guild receptionist"), 1)

    def test_two_cast_members_carry_two_labels(self):
        from depthdriver.style import panels as panel_comp

        self.store.create("npc", "Cheese Officer", "cheese-officer")
        doc = self.store.load("cheese-officer")
        doc["sections"]["details"]["data"] = {
            "summary": "A round officer who delivers the reversed verdict "
                       "after one bite of bribe.", "role": "officer"}
        self.store.save(doc)
        row = {"id": "duo", "description": "Two figures at the counter.",
               "cast": ["guild-receptionist", "cheese-officer"],
               "player": "absent", "framing": "close two-shot"}
        words = panel_comp.cast_words(self.game, self.store, "duo", row)
        self.assertIn("Identity of Guild Receptionist:", words)
        self.assertIn("Identity of Cheese Officer:", words)
        self.assertLess(words.index("Identity of Guild Receptionist"),
                        words.index("Identity of Cheese Officer"))


SHAPE = ("Silver-streaked dark hair in a tight bun, green eyes, "
         "a green tabard over a grey dress.")


class AppearanceAndPrecedence(PanelCase):
    """Issue #2877: composition reads the cast's appearance fields —
    the body step's shape stands in the packet under its own label,
    as a stated part of what the packet carries — and where a panel
    names a cast subject's form and the name resolves, the packet
    states the precedence: that form's design governs the subject in
    this panel, over the record's general design, so the two never
    ride as an unranked contradiction. The lore facet's appearance
    field is the sourced evidence list the shape is drawn from and
    is not spoken."""

    def with_shape(self, shape=SHAPE, lore_appearance=None):
        doc = self.store.load("guild-receptionist")
        doc["sections"]["body"]["data"] = {"shape": shape}
        if lore_appearance is not None:
            doc["facets"]["lore"] = {"appearance": lore_appearance}
        self.store.save(doc)

    def caught(self):
        return next(r for r in PANELS if r["id"] == "caught")

    def form_fields(self):
        return {"panels": PANELS,
                "forms": [{"panel": "caught",
                           "subject": "guild-receptionist",
                           "form": "film-design"}]}

    def test_the_appearance_stands_under_its_own_label(self):
        from depthdriver.style import panels as panel_comp

        self.with_shape()
        words = panel_comp.cast_words(self.game, self.store, "caught",
                                      self.caught())
        self.assertIn("Appearance of Guild Receptionist: "
                      "Silver-streaked dark hair in a tight bun",
                      words)
        self.assertLess(words.index("Identity of Guild Receptionist"),
                        words.index("Appearance of Guild Receptionist"))

    def test_the_appearance_is_the_records_not_the_panels(self):
        # The panel's own words state none of the design facts; the
        # packet carries them from the record, by composition.
        from depthdriver.style import panels as panel_comp

        self.with_shape()
        row = self.caught()
        self.assertNotIn("green eyes", row["description"])
        words = panel_comp.panel_words(self.game, self.store, "caught",
                                       row, fields=self.fields)
        self.assertIn("Appearance of Guild Receptionist:", words)
        self.assertIn("green eyes", words)

    def test_no_shape_no_appearance_sentence(self):
        from depthdriver.style import panels as panel_comp

        words = panel_comp.cast_words(self.game, self.store, "caught",
                                      self.caught())
        self.assertNotIn("Appearance of", words)

    def test_the_lore_appearance_evidence_is_not_spoken(self):
        from depthdriver.style import panels as panel_comp

        self.with_shape(lore_appearance="- [SHOWN] Hair of starlight "
                                        "[Source: the evidence list]")
        words = panel_comp.cast_words(self.game, self.store, "caught",
                                      self.caught())
        self.assertNotIn("starlight", words)
        self.assertIn("Appearance of Guild Receptionist:", words)

    def test_a_resolved_form_governs_and_the_packet_says_so(self):
        from depthdriver.data import add_ref
        from depthdriver.style import panels as panel_comp

        self.with_shape()
        add_ref(self.store, "npc", "guild-receptionist",
                _png(self.root / "wip" / "design.png"),
                "identity", "front", tags=["film-design"])
        words = panel_comp.cast_words(self.game, self.store, "caught",
                                      self.caught(),
                                      fields=self.form_fields())
        self.assertIn("Identity of Guild Receptionist, in the "
                      "film-design form:", words)
        self.assertIn("Panel caught names the form 'film-design' for "
                      "Guild Receptionist: that form's design governs "
                      "Guild Receptionist in this panel, over the "
                      "record's general design", words)

    def test_an_unresolvable_form_governs_nothing(self):
        from depthdriver.style import panels as panel_comp

        self.with_shape()
        words = panel_comp.cast_words(self.game, self.store, "caught",
                                      self.caught(),
                                      fields=self.form_fields())
        self.assertIn("names the form 'film-design' for Guild "
                      "Receptionist, but no entry in Guild "
                      "Receptionist's reference pool carries that "
                      "name", words)
        self.assertNotIn("design governs", words)


if __name__ == "__main__":
    unittest.main()
