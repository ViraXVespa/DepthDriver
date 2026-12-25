"""Detached agent-route runs (issue #2720): a generate job started
through the MCP surface is owned by a worker process whose lifetime
is the job's, so the session that started it may end — ordinarily or
otherwise — and the run stands. The handoff (the spec in the job's
session folder, the detached spawn), the refusal when no worker can
be started, the worker's own round trip read back through a second
session, and the record a worker leaves when it cannot start its
job. The in-process generate family's tests live in test_backends.py
(McpGenerate, on the starter seam)."""
import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from tests.helpers import GameCase

from depthdriver.drivers import agentrun, execute


def _png(path: Path, size=(16, 16), colour=(30, 120, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


class DetachedGenerate(GameCase):
    """One game on the declared agent route, served by Servers the
    test builds and drops the way sessions come and go."""

    def setUp(self):
        super().setUp()
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text + '\n[generation]\nbackend = "agent"\n\n[generation.agent]\n'
                   'tool = "declared-mcp-tool"\n'
                   'capabilities = ["text-to-image", "image-edit", '
                   '"multi-reference", "image-to-video", '
                   '"first-last-frame", "audio"]\n',
            encoding="utf-8")
        from depthdriver.config.load import load_game
        from depthdriver.studio.backend import Backend as StudioBackend

        self.game = load_game(self.root)
        self.backend = StudioBackend(self.game)
        self.store = self.backend.store
        self.store.create("coin", "Gold", "gold")

    def server(self):
        from depthdriver.config.load import load_game
        from depthdriver.mcp.server import Server
        from depthdriver.studio.backend import Backend as StudioBackend

        return Server(StudioBackend(load_game(self.root)), write=True)

    def call(self, server, name, args=None):
        from tests.helpers import mcp_route
        name, args = mcp_route(name, args)
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        row = json.loads(server.handle(json.dumps(req)))
        if "error" in row:
            return {"error": row["error"]}
        content = row["result"]["content"]
        if row["result"].get("isError"):
            return {"isError": True, "text": content[0]["text"]}
        return json.loads(content[0]["text"])

    def _wait_for(self, server, job_id, want, timeout=30):
        deadline = time.time() + timeout
        view = None
        while time.time() < deadline:
            view = self.call(server, "generate_status", {"job": job_id})
            if "job" in view and want(view):
                return view
            time.sleep(0.2)
        self.fail(f"generate job {job_id} never reached the wanted state: {view}")

    def _start(self, server):
        return self.call(server, "generate_start",
                         {"type": "coin", "id": "gold", "step": "art",
                          "kind": "still", "seed": 9})


class Handoff(DetachedGenerate):
    def test_the_spec_is_written_and_the_worker_spawned_detached(self):
        spawned = {}

        def fake_popen(argv, **kwargs):
            spawned["argv"] = argv
            spawned["kwargs"] = kwargs
            return object()

        server = self.server()
        with mock.patch.object(subprocess, "Popen", fake_popen):
            started = self._start(server)
        job_id = started["job"]["id"]
        session = execute.session_dir(self.game, job_id)
        spec = json.loads((session / agentrun.SPEC_FILE).read_text(encoding="utf-8"))
        self.assertEqual(spec["schema"], agentrun.SPEC_SCHEMA)
        self.assertEqual(spec["job_id"], job_id)
        self.assertEqual(spec["kind"], "still")
        self.assertEqual(spec["plan"]["subject"], "gold")
        self.assertEqual(spec["plan"]["step"], "art")
        self.assertEqual(spec["jobs"], str(server.jobs.path))
        argv = spawned["argv"]
        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1:3], ["-m", "depthdriver.drivers.agentrun"])
        self.assertEqual(argv[argv.index("--spec") + 1],
                         str(session / agentrun.SPEC_FILE))
        if sys.platform != "win32":
            self.assertTrue(spawned["kwargs"]["start_new_session"])
        # The starting session does not own the job: no thread of its
        # own waits on the answer.
        self.assertFalse(server.jobs.owns(job_id))

    def test_no_startable_worker_refuses_in_plain_words(self):
        def failing_popen(argv, **kwargs):
            raise OSError("no process slots")

        server = self.server()
        with mock.patch.object(subprocess, "Popen", failing_popen):
            started = self._start(server)
        self.assertTrue(started.get("isError"), started)
        self.assertIn("die with the session", started["text"])
        self.assertIn("lost whole", started["text"])


class WorkerRoundTrip(DetachedGenerate):
    def _thread_worker(self):
        """A popen stand-in that runs the worker in a thread of this
        process: the worker's code path whole, its lifetime the
        thread's — which no Server here owns or can end. Anything
        that is not the worker's own argv passes through to the real
        Popen (the Backend's git probes spawn their own)."""
        real_popen = subprocess.Popen

        def fake_popen(argv, **kwargs):
            if list(argv[1:3]) != ["-m", "depthdriver.drivers.agentrun"]:
                return real_popen(argv, **kwargs)
            spec = argv[argv.index("--spec") + 1]
            game = argv[argv.index("--project") + 1]
            thread = threading.Thread(
                target=agentrun.main, args=(["--project", game, "--spec", spec],),
                daemon=True)
            thread.start()
            return thread
        return fake_popen

    def test_the_run_lands_after_its_starting_session_is_gone(self):
        with mock.patch.object(subprocess, "Popen", self._thread_worker()):
            first = self.server()
            started = self._start(first)
            job_id = started["job"]["id"]
            del first  # the starting session ends, as sessions do
            second = self.server()
            waiting = self._wait_for(second, job_id, lambda v: "request" in v)
            self.assertEqual(waiting["request"]["subject"], "gold")
            made = _png(self.root / "worker-made.png")
            answered = self.call(second, "generate_answer",
                                 {"job": job_id, "files": [str(made)],
                                  "tool": "worker-stub"})
            self.assertNotIn("isError", answered, answered)
            done = self._wait_for(
                second, job_id,
                lambda v: v["job"]["status"] in ("done", "failed", "error"))
        self.assertEqual(done["job"]["status"], "done", done["job"].get("error"))
        self.assertEqual(done["job"]["result"]["route"], "agent")
        doc = self.store.load("gold")
        from depthdriver.core import pictures as picreg
        entries = [e for e in picreg.registry(doc).values()
                   if e.get("job") == job_id]
        self.assertEqual(len(entries), 1)

    def test_a_real_worker_process_owns_the_run(self):
        first = self.server()
        started = self._start(first)
        job_id = started["job"]["id"]
        del first
        second = self.server()
        waiting = self._wait_for(second, job_id, lambda v: "request" in v,
                                 timeout=90)
        self.assertEqual(waiting["request"]["subject"], "gold")
        made = _png(self.root / "real-worker-made.png")
        answered = self.call(second, "generate_answer",
                             {"job": job_id, "files": [str(made)],
                              "tool": "real-worker-stub"})
        self.assertNotIn("isError", answered, answered)
        done = self._wait_for(
            second, job_id,
            lambda v: v["job"]["status"] in ("done", "failed", "error"),
            timeout=90)
        self.assertEqual(done["job"]["status"], "done", done["job"].get("error"))


class OwningSession(DetachedGenerate):
    """Issue #2716: the session that starts a run reads its standing
    job back — generate_status answers from the owning session while
    the job waits, carrying the request it waits on, and the same
    session answers it and watches it land."""

    def test_the_starting_session_reads_its_own_job_back(self):
        with mock.patch.object(subprocess, "Popen",
                               WorkerRoundTrip._thread_worker(self)):
            server = self.server()
            started = self._start(server)
            job_id = started["job"]["id"]
            box: dict = {}

            def read_status():
                box["view"] = self.call(server, "generate_status",
                                        {"job": job_id})

            # Each read is driven on its own thread under a bound: a
            # hang fails this test in seconds instead of stalling.
            view = None
            deadline = time.time() + 30
            while time.time() < deadline:
                reader = threading.Thread(target=read_status, daemon=True)
                reader.start()
                reader.join(10)
                self.assertFalse(
                    reader.is_alive(),
                    "generate_status did not answer from the session "
                    "that started the run")
                view = box.get("view")
                if view and "request" in view:
                    break
                time.sleep(0.2)
            self.assertIsNotNone(view)
            self.assertIn("request", view)
            self.assertEqual(view["request"]["subject"], "gold")
            made = _png(self.root / "owning-session-made.png")
            answered = self.call(server, "generate_answer",
                                 {"job": job_id, "files": [str(made)],
                                  "tool": "owning-session-stub"})
            self.assertNotIn("isError", answered, answered)
            done = self._wait_for(
                server, job_id,
                lambda v: v["job"]["status"] in ("done", "failed", "error"))
            self.assertEqual(done["job"]["status"], "done",
                             done["job"].get("error"))


class WorkerFailure(DetachedGenerate):
    def test_a_worker_that_cannot_start_its_job_leaves_its_record(self):
        # The game's declaration names a capability outside the
        # vocabulary: building the run's backend refuses before any
        # job exists, so the worker's failure publish is the record.
        text = (self.root / "depthdriver.toml").read_text(encoding="utf-8")
        (self.root / "depthdriver.toml").write_text(
            text.replace('"first-last-frame", "audio"]',
                         '"first-last-frame", "audio", "teleportation"]'),
            encoding="utf-8")
        jobs_path = execute.registry_for(self.game).path
        spec = {"schema": agentrun.SPEC_SCHEMA, "job_id": "workerfail01",
                "kind": "still", "backend": "agent", "jobs": str(jobs_path),
                "plan": {"type_id": "coin", "step": "art", "subject": "gold",
                         "fields": {}, "images": [], "seed": None,
                         "workflow": None, "adjust": "", "prompt": None,
                         "negative": None, "size": None, "pick": None,
                         "drop": None, "exclude_streams": None, "panel": None}}
        session = execute.session_dir(self.game, "workerfail01")
        session.mkdir(parents=True, exist_ok=True)
        spec_path = session / agentrun.SPEC_FILE
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        rc = agentrun.main(["--game", str(self.root), "--spec", str(spec_path)])
        self.assertEqual(rc, 1)
        rows = {r["id"]: r for r in execute.registry_for(self.game).rows()}
        row = rows["workerfail01"]
        self.assertEqual(row["status"], "error")
        self.assertIn("could not start the job", row["error"])
        self.assertIn("teleportation", row["error"])


if __name__ == "__main__":
    unittest.main()
