"""The panels step executes video (issue #2542): the film compile, the
count, the art-needs packets, and the studio job on the agent route.

A panel row asks for a clip beside its picture, and the step is not
finished until an approved clip stands against it. The compile
(style/film.py) is pinned here by its outputs: segments in table
order, the panel's own words with its camera move spoken as motion,
the approved picture as the first frame, the next panel's approved
picture as the authored last frame — fed only where the route takes
two pictures, and named as unfed where it does not.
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
from depthdriver.core.jobs import Job
from depthdriver.core.store import Layout, Store
from depthdriver.mcp.server import serve
from depthdriver.studio.backend import Backend
from depthdriver.style import film as film_comp
from tests.helpers import RootCase, mcp_route, template_game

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


class Compile(FilmCase):
    def test_segments_follow_the_asks_in_table_order(self):
        first = self.approve_picture("bins", 1000.0)
        second = self.approve_picture("caught", 1001.0)
        self.approve_picture("offer", 1002.0)
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels",
                                       seconds=5.0, takes=2)
        self.assertEqual(plan["schema"], "dd.film-plan/1")
        segs = plan["segments"]
        self.assertEqual([s["panel"] for s in segs], ["bins", "caught"])
        self.assertEqual(segs[0]["first_frame"], first)
        self.assertEqual(segs[0]["last_frame"], second)
        self.assertEqual(segs[0]["last_panel"], "caught")
        # caught's next row is offer: it asks for no clip, but its
        # approved picture stands, so it is caught's authored last frame.
        self.assertEqual(segs[1]["last_panel"], "offer")
        self.assertEqual(segs[0]["seconds"], 5.0)
        self.assertEqual(segs[0]["takes"], 2)

    def test_the_last_frame_is_the_next_panels_picture_when_it_stands(self):
        self.approve_picture("bins", 1000.0)
        caught = self.approve_picture("caught", 1001.0)
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        seg = plan["segments"][0]
        self.assertEqual(seg["last_frame"], caught)
        self.assertEqual(seg["last_panel"], "caught")

    def test_no_next_picture_no_last_frame(self):
        self.approve_picture("bins", 1000.0)
        self.approve_picture("caught", 1001.0)
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        self.assertIsNone(plan["segments"][1]["last_frame"])

    def test_the_prompt_is_the_panels_words_with_its_move_spoken(self):
        self.approve_picture("bins", 1000.0)
        self.approve_picture("caught", 1001.0)
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels",
                                       adjust="She freezes, listening.")
        bins, caught = plan["segments"]
        self.assertIn("refuse bins at dawn", bins["prompt"])
        self.assertIn("The camera pushes in slowly.", bins["prompt"])
        self.assertIn("She freezes, listening.", bins["prompt"])
        self.assertIn("arms folded", caught["prompt"])
        self.assertIn(SUMMARY, caught["prompt"])
        self.assertNotIn("pushes in", caught["prompt"])  # no move on that row

    def test_compile_refuses_an_asking_panel_with_no_approved_picture(self):
        self.approve_picture("caught", 1001.0)
        with self.assertRaises(film_comp.FilmError) as caught_exc:
            film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        self.assertIn("bins", str(caught_exc.exception))
        self.assertIn("no approved picture", str(caught_exc.exception))

    def test_a_scene_with_no_asks_compiles_to_an_empty_plan(self):
        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {"panels": [
            {**row, "clip": False} for row in PANELS]}
        self.store.save(doc)
        plan = film_comp.compile_scene(self.game, self.store,
                                       self.store.load("caught-at-the-bins"), "panels")
        self.assertEqual(plan["segments"], [])

    def test_compile_panel_films_a_named_panel_that_does_not_ask(self):
        self.approve_picture("offer", 1002.0)
        plan = film_comp.compile_panel(self.game, self.store, self.doc, "panels", "offer")
        self.assertEqual([s["panel"] for s in plan["segments"]], ["offer"])

    def test_compile_panel_refuses_a_panel_the_table_does_not_hold(self):
        with self.assertRaises(film_comp.FilmError) as caught_exc:
            film_comp.compile_panel(self.game, self.store, self.doc, "panels", "cellar")
        self.assertIn("no panel called cellar", str(caught_exc.exception))

    def test_the_ask_reads_its_word_forms(self):
        for value, want in ((True, True), ("true", True), ("yes", True),
                            (False, False), ("", False), (None, False)):
            self.assertEqual(film_comp.row_wants_clip({"clip": value}), want, value)


class FramesFor(unittest.TestCase):
    SEG = {"panel": "bins", "first_frame": "wip/a.png",
           "last_frame": "wip/b.png", "last_panel": "caught"}

    def test_a_one_picture_route_is_fed_the_first_frame_and_told(self):
        frames, note = film_comp.frames_for(self.SEG, "/game", slots=1)
        self.assertEqual(frames, [Path("/game/wip/a.png")])
        self.assertIn("caught", note)
        self.assertIn("not fed", note)

    def test_a_two_picture_workflow_is_fed_both_frames(self):
        frames, note = film_comp.frames_for(self.SEG, "/game", slots=2)
        self.assertEqual(frames, [Path("/game/wip/a.png"), Path("/game/wip/b.png")])
        self.assertIsNone(note)

    def test_an_agent_route_is_fed_by_its_declared_capabilities(self):
        frames, note = film_comp.frames_for(
            self.SEG, "/game", capabilities=("image-to-video", "first-last-frame"))
        self.assertEqual(len(frames), 2)
        self.assertIsNone(note)
        frames, note = film_comp.frames_for(
            self.SEG, "/game", capabilities=("image-to-video",))
        self.assertEqual(len(frames), 1)
        self.assertIn("first-last-frame", note)

    def test_no_last_frame_no_note(self):
        seg = {**self.SEG, "last_frame": None, "last_panel": None}
        frames, note = film_comp.frames_for(seg, "/game", slots=1)
        self.assertEqual(frames, [Path("/game/wip/a.png")])
        self.assertIsNone(note)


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


class McpSurface(FilmCase):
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

    def test_art_needs_serves_one_film_packet_per_missing_panel_clip(self):
        for pid in ("bins", "caught", "offer"):
            self.approve_picture(pid)
        needs = self.call("art_needs", {"type": "story-scene",
                                        "id": "caught-at-the-bins"})
        step = next(s for s in needs["steps"] if s["id"] == "panels")
        self.assertEqual(step["finish_blocker"], "no_panel_clips")
        self.assertEqual(step["needs_kind"], "clip")
        self.assertEqual(step["missing"], ["bins", "caught"])
        packets = step["packets"]
        self.assertEqual([p["panel"] for p in packets], ["bins", "caught"])
        first = packets[0]
        self.assertEqual(first["workflow"], "wan2.2-ti2v-5b")
        self.assertIn("refuse bins at dawn", first["prompt"])
        self.assertIn("pushes in slowly", first["prompt"])
        self.assertEqual(first["segment"]["last_panel"], "caught")
        self.assertTrue(any("bins" in u for u in first["uploads"]), first["uploads"])
        # The local route's workflow takes one picture: bins' authored
        # last frame stands unfed, and the packet says so.
        self.assertIn("not fed", first["note"])
        # caught's last frame is offer's picture (approved, though offer
        # asks for no clip) — authored, and likewise unfed on this route.
        self.assertEqual(packets[1]["segment"]["last_panel"], "offer")
        self.assertTrue(packets[1]["segment"]["last_frame"].endswith("offer.png"))
        self.assertIn("not fed", packets[1]["note"])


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

    def test_the_job_refuses_a_named_panel_with_no_approved_picture(self):
        from depthdriver.studio.backend import ApiError

        body = self.backend.body_for("film", "caught-at-the-bins", {"panel": "offer"})
        job = Job("film", "caught-at-the-bins", {}, gpu=True, simulated=False)
        job.step = "panels"
        with self.assertRaises(ApiError) as caught_exc:
            body(job)
        self.assertIn("no approved picture", str(caught_exc.exception))

    def test_the_job_refuses_when_no_panel_asks(self):
        from depthdriver.studio.backend import ApiError

        doc = self.store.load("caught-at-the-bins")
        doc["sections"]["panels"]["data"] = {"panels": [
            {**row, "clip": False} for row in PANELS]}
        self.store.save(doc)
        body = self.backend.body_for("film", "caught-at-the-bins", {})
        job = Job("film", "caught-at-the-bins", {}, gpu=True, simulated=False)
        job.step = "panels"
        with self.assertRaises(ApiError) as caught_exc:
            body(job)
        self.assertIn("No panel on this step asks for a clip", str(caught_exc.exception))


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

    def test_segments_carry_their_lines_tracks(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        by_panel = {s["panel"]: s for s in plan["segments"]}
        caught = by_panel["caught"]
        self.assertEqual([l["track"]["key"] for l in caught["lines"]],
                         ["warning", "claim"])
        self.assertEqual([l["track"]["beat"] for l in caught["lines"]], [1, 2])
        self.assertTrue(all(l["track"]["fit"] == "estimate" for l in caught["lines"]))
        self.assertTrue(all(l["track"]["spans"] for l in caught["lines"]))
        self.assertEqual(by_panel["bins"]["lines"], [])

    def test_segment_prompt_speaks_the_mouth_direction(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        caught = next(s for s in plan["segments"] if s["panel"] == "caught")
        self.assertIn("Guild Receptionist speaks the line", caught["prompt"])
        self.assertIn("mouths stay closed", caught["prompt"])
        bins = next(s for s in plan["segments"] if s["panel"] == "bins")
        self.assertNotIn("speaks the line", bins["prompt"])

    def test_unresolvable_lines_are_named_in_the_plan_notes(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels")
        notes = " ".join(plan["notes"])
        self.assertIn("player character", notes)
        self.assertIn("not-a-line", notes)

    def test_tracks_fit_the_segments_seconds_in_beat_order(self):
        plan = film_comp.compile_scene(self.game, self.store, self.doc, "panels",
                                       seconds=6.0)
        caught = next(s for s in plan["segments"] if s["panel"] == "caught")
        lines = caught["lines"]
        self.assertTrue(all(l["track"]["fit"] == "segment" for l in lines))
        self.assertAlmostEqual(sum(l["track"]["seconds"] for l in lines), 6.0, places=2)
        self.assertEqual(lines[0]["at"], 0.0)
        self.assertAlmostEqual(lines[1]["at"], lines[0]["track"]["seconds"], places=2)
        for line in lines:
            self.assertEqual(line["track"]["spans"][-1]["end"], line["track"]["seconds"])


if __name__ == "__main__":
    unittest.main()
