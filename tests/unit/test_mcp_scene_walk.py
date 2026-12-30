"""A story-scene walks to its panels-step job through the MCP server
alone (issue #3075).

The specimen is Attempt 6's re-aimed leg (the drive's declared-layers
record, friction F-A6-12): a scene authored wholly through the agent
surface could never satisfy the step walk — every step pinned to its
never-finished Start step, and no MCP op finished a step — so the
composite job refused at start with "Finish Start first." and the leg
ran only by finishing the steps through the studio API, the surface
the MCP wraps. The step acts have stood on the surface since issue
#3043 (`build step_finish`, delegating to the studio backend's own
`set_step`); what stood unproved was this card's shape. Issue #3043's
own test walks a slime subject to a generate job, and the composite's
tests (issue #2894) drive the flow directly through the store,
bypassing both the surface and the walk. This test walks the leg's
own course through the MCP alone: the scene and its panel authored
through the surface's writes, the composite job refused at the gate
in the surface's words, start, details and cast finished through
`build step_finish` in walk order — the workaround's order, through
the agent surface this time — and the composite job then runs, its
picture registered against the panel. The panels step's own finish
still refuses, on its honest blocker: the op is the walk's real
finish, not a bypass of it.
"""
import json
import time

from depthdriver.config.load import load_game
from depthdriver.mcp.server import Server
from depthdriver.studio.sim import SimBackend
from tests.helpers import RootCase, mcp_route, template_game


class McpSceneWalk(RootCase):
    def setUp(self):
        super().setUp()
        self.root = template_game("Scene walk")
        self.server = Server(SimBackend(load_game(self.root)), write=True, by="builder")

    def call(self, name, args):
        root, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": root, "arguments": args}}
        result = json.loads(self.server.handle(json.dumps(req)))["result"]
        text = result["content"][0]["text"]
        return {"isError": True, "text": text} if result.get("isError") else json.loads(text)

    def ok(self, name, args):
        out = self.call(name, args)
        self.assertFalse(out.get("isError"), out)
        return out

    def refused(self, name, args, words):
        out = self.call(name, args)
        self.assertTrue(out.get("isError"), out)
        self.assertIn(words, out["text"])

    def author(self, *items):
        self.ok("set_fields", {"type": "story-scene", "id": "specimen-scene",
                               "items": [{"path": p, "value": v} for p, v in items]})

    def finish(self, step):
        return {s["id"]: s for s in self.ok("step_finish", {"id": "specimen-scene",
                                                            "step": step})["steps"]}

    def test_an_agent_authored_scene_walks_to_its_composite_job(self):
        self.ok("create", {"type": "story-scene", "name": "Specimen Scene"})
        self.author(("sections.panels.environments",
                     [{"id": "green", "description": "A village green."}]),
                    ("sections.panels.panels",
                     [{"id": "p1", "description": "The green, empty.",
                       "environment": "green"}]),
                    ("sections.details.summary", "A specimen scene."),
                    ("sections.cast.player_character", True))

        self.refused("job_start", {"cmd": "composite", "subject": "specimen-scene",
                                   "step": "panels", "args": {"panel": "p1"}},
                     "Finish step 'start' with build step_finish.")

        steps = self.finish("start")
        self.assertEqual((steps["start"]["status"], steps["start"]["done_by"]),
                         ("done", "builder"))
        self.assertTrue(steps["details"]["available"])
        steps = self.finish("details")
        self.assertEqual(steps["details"]["status"], "done")
        steps = self.finish("cast")
        self.assertEqual(steps["cast"]["status"], "done")
        self.assertTrue(steps["panels"]["available"])

        # The panels step's own finish stands on its blocker — a panel
        # with no approved picture — exactly as the leg recorded it.
        self.refused("step_finish", {"id": "specimen-scene", "step": "panels"},
                     "Approve a picture for: p1.")

        job = self.ok("job_start", {"cmd": "composite", "subject": "specimen-scene",
                                    "step": "panels", "args": {"panel": "p1"},
                                    "ack_soft": True})["job"]
        end = time.time() + 30
        while job["status"] in ("queued", "running") and time.time() < end:
            time.sleep(0.02)
            job = self.ok("job", {"id": job["id"]})["job"]
        self.assertEqual(job["status"], "done", job)
        self.assertTrue(job["pictures"])

        doc = self.server.backend.store.load("specimen-scene")
        rows = [r for r in doc["pictures"].values() if r.get("cmd") == "composite"]
        self.assertEqual(len(rows), 1, doc["pictures"])
        self.assertEqual((rows[0]["panel"], rows[0]["step"], rows[0]["state"]),
                         ("p1", "panels", "pending"))
