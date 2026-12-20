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


if __name__ == "__main__":
    unittest.main()
