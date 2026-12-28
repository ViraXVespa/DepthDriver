"""Steps and pictures approved through the MCP server alone (issue #3043)."""
import json
import time

from depthdriver.mcp.server import Server
from depthdriver.studio.sim import SimBackend
from tests.helpers import LoadedGameCase, mcp_route


class McpApprovals(LoadedGameCase):
    def setUp(self):
        super().setUp()
        self.server = Server(SimBackend(self.game), write=True, by="builder")

    def call(self, name, args, server=None):
        root, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": root, "arguments": args}}
        result = json.loads((server or self.server).handle(json.dumps(req)))["result"]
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

    def fill(self, step, **fields):
        items = [{"path": f"sections.{step}.{k}", "value": v} for k, v in fields.items()]
        self.ok("set_fields", {"type": "slime", "id": "blob", "items": items})

    def job(self, cmd, step, args=None):
        job = self.ok("job_start", {"cmd": cmd, "subject": "blob", "step": step,
                                    "args": args or {}, "ack_soft": True})["job"]
        end = time.time() + 30
        while job["status"] in ("queued", "running") and time.time() < end:
            time.sleep(0.02)
            job = self.ok("job", {"id": job["id"]})["job"]
        self.assertEqual(job["status"], "done", job)
        return job

    def test_a_subject_walks_from_start_to_its_next_job(self):
        self.ok("create", {"type": "slime", "name": "Blob"})
        self.refused("job_start", {"cmd": "generate", "subject": "blob", "step": "look"},
                     "Finish step 'start' with build step_finish.")
        self.refused("step_finish", {"id": "blob", "step": "details"}, "step_finish")

        steps = {s["id"]: s for s in self.ok("step_finish", {"id": "blob", "step": "start"})["steps"]}
        self.assertEqual((steps["start"]["status"], steps["start"]["done_by"]), ("done", "builder"))
        self.assertTrue(steps["details"]["available"])

        self.refused("step_finish", {"id": "blob", "step": "details"}, "")
        self.fill("details", summary="A green blob.", hp=3)
        self.ok("step_finish", {"id": "blob", "step": "details"})

        self.fill("look", look="A round green blob.")
        pictures = self.job("generate", "look")["pictures"]
        self.assertTrue(pictures)
        self.refused("step_finish", {"id": "blob", "step": "look"}, "")
        for pic in pictures:
            judged = self.ok("picture_judge", {"id": "blob", "path": pic["path"], "state": "approved",
                                               "view": "front", "by": "reviewer"})
            self.assertEqual((judged["state"], judged["state_by"]), ("approved", "reviewer"))
            self.assertTrue((self.root / judged["kept"]).is_file())
        self.ok("step_finish", {"id": "blob", "step": "look"})

        self.fill("big", scale=2)
        self.job("variant", "big", {"image": pictures[0]["path"], "text": "twice as large"})

        self.refused("picture_judge", {"id": "blob", "path": pictures[0]["path"], "state": "rejected"},
                     "Reopen step 'look' with build step_reopen.")
        steps = {s["id"]: s for s in self.ok("step_reopen", {"id": "blob", "step": "look"})["steps"]}
        self.assertEqual(steps["look"]["reopened_by"], "builder")
        self.assertFalse(steps["big"]["available"])
        judged = self.ok("picture_judge", {"id": "blob", "path": str(self.root / pictures[0]["path"]),
                                           "state": "rejected"})
        self.assertEqual(judged["state"], "rejected")

    def test_approvals_need_write(self):
        server = Server(SimBackend(self.game))
        for name, args in (("step_finish", {"id": "blob", "step": "start"}),
                           ("step_reopen", {"id": "blob", "step": "start"}),
                           ("picture_judge", {"id": "blob", "path": "x.png", "state": "approved"})):
            out = self.call(name, args, server)
            self.assertIn("read-only", out["text"])
