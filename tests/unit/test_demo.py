"""The served demo (issue #2456): the population build, the DemoBackend's
seams, and the page-event chain over the populated store.

Each test is the sole proof of a behaviour the served shape must keep:
the population carries the demo's contents as store records; the demo
backend reads that store with the real backend's code and routes job
submissions to the simulated bodies; the host machine's smoke/bench
ledgers never reach the demo; and the demo backend invents no subjects
of its own (the population is the only author of the demo store).
"""
from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools"))

import build_demo  # noqa: E402

from depthdriver.config.load import load_game  # noqa: E402
from depthdriver.studio.demo import DemoBackend, population_marker  # noqa: E402
from depthdriver.studio.server import make_api  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "minigame"


def call(api, method: str, path: str, body: dict | None = None):
    status, data = api.handle(method, "/api/studio" + path, body or {})
    assert status == 200, f"{method} {path} -> {status}: {data}"
    return data


class PopulationTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="dd-demo-test-"))
        self.out = self.tmp / "demo-game"

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_population_carries_the_demo_contents_as_records(self) -> None:
        result = build_demo.build(self.out, FIXTURE)
        self.assertEqual(result["subjects"], 4)
        marker = population_marker(self.out)
        self.assertIsNotNone(marker)
        self.assertEqual(marker["subjects"], 4)

        api = make_api(load_game(self.out), simulate=False, demo=True)
        subjects = {s["id"]: s for s in call(api, "GET", "/subjects")["subjects"]}
        self.assertEqual(set(subjects), {"sim-hero", "sim-slime", "sim-coin", "sim-lore"})
        self.assertEqual(subjects["sim-hero"]["tags"], ["hero", "tiny"])

        hero = call(api, "GET", "/subjects/sim-hero")
        pics = [p for p in (hero["subject"].get("pictures") or {}).values()]
        self.assertTrue(pics, "the hero carries its registered pictures")
        self.assertTrue(any(p.get("job") == "dead00000001" for p in pics),
                        "the population's registered picture stands with its job of record")

        reports = call(api, "GET", "/feedback")["reports"]
        self.assertEqual(len(reports), 2)
        self.assertEqual({r["kind"] for r in reports}, {"gap", "checker-miss"})

        marks = call(api, "GET", "/status")["marks"]
        flat = [m for scope in marks.values() for m in
                (scope.values() if isinstance(scope, dict) else [])]
        self.assertTrue(any(m.get("state") == "working" for m in flat),
                        "the seeded workflow mark stands in the status read")

    def test_two_populations_carry_the_same_subjects(self) -> None:
        other = self.tmp / "demo-game-2"
        build_demo.build(self.out, FIXTURE)
        build_demo.build(other, FIXTURE)
        api_a = make_api(load_game(self.out), simulate=False, demo=True)
        api_b = make_api(load_game(other), simulate=False, demo=True)
        ids_a = {s["id"] for s in call(api_a, "GET", "/subjects")["subjects"]}
        ids_b = {s["id"] for s in call(api_b, "GET", "/subjects")["subjects"]}
        self.assertEqual(ids_a, ids_b)

    def test_marker_absent_on_the_bare_fixture(self) -> None:
        self.assertIsNone(population_marker(FIXTURE))


class DemoBackendTests(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="dd-demo-test-"))
        self.out = self.tmp / "demo-game"
        build_demo.build(self.out, FIXTURE)
        self.api = make_api(load_game(self.out), simulate=False, demo=True)

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_job_submission_runs_simulated_and_lands_in_the_demo_store(self) -> None:
        api = self.api
        call(api, "POST", "/subjects/sim-slime/steps/start", {"action": "finish"})
        call(api, "POST", "/subjects/sim-slime/sections/details",
             {"data": {"summary": "A demo slime.", "hp": 5}})
        call(api, "POST", "/subjects/sim-slime/steps/details", {"action": "finish"})
        with mock.patch.dict(os.environ, {"DD_SIM_DELAY": "0"}):
            posted = call(api, "POST", "/jobs",
                          {"cmd": "generate", "subject": "sim-slime", "step": "look",
                           "args": {"count": 1}})
            jid = posted["id"]
            deadline = time.time() + 30
            job = {}
            while time.time() < deadline:
                job = call(api, "GET", f"/jobs/{jid}")
                if job["status"] in ("done", "failed", "error", "cancelled", "lost"):
                    break
                time.sleep(0.05)
        self.assertEqual(job["status"], "done")
        self.assertTrue(job["simulated"])
        self.assertTrue(job["result"]["ok"])
        added = job["result"]["added"]
        self.assertEqual(len(added), 1)
        self.assertTrue(added[0]["simulated"])
        # The picture the job made is a record in this store, read back live.
        slime = call(api, "GET", "/subjects/sim-slime")
        paths = {p.get("file") for p in (slime["subject"].get("pictures") or {}).values()}
        self.assertIn(added[0]["path"], paths)

    def test_the_step_gate_is_the_real_one(self) -> None:
        # The mirror had to re-implement the gate; the served demo's gate is
        # the backend's own — a generate on a gated step refuses in its words.
        status, data = self.api.handle(
            "POST", "/api/studio/jobs",
            {"cmd": "generate", "subject": "sim-hero", "step": "body", "args": {}})
        self.assertNotEqual(status, 200)
        self.assertEqual(data.get("gate"), "steps")

    def test_host_ledgers_never_reach_the_demo(self) -> None:
        backend = self.api.b
        self.assertEqual(backend._smoke_doc(), {"schema": "dd.smoke/1", "cases": {}})
        bench = backend._bench_doc()
        self.assertEqual(bench["batches"][0]["id"], "bench-practice")

    def test_demo_backend_invents_no_subjects(self) -> None:
        # Over an unpopulated fixture copy the demo backend's store stands
        # empty of sample subjects: SimBackend's first-open seed does not
        # run here, because the population is the demo store's only author.
        import shutil

        bare = self.tmp / "bare"
        shutil.copytree(FIXTURE, bare)
        backend = DemoBackend(load_game(bare))
        ids = {s["id"] for s in backend.store.list_subjects()}
        self.assertFalse({i for i in ids if i.startswith("sim-")},
                         f"the demo backend seeded subjects of its own: {sorted(ids)}")


class ServedNameTests(unittest.TestCase):
    """The demo's public name (issue #2456): a demo serve exists to be
    read at a public address the machine does not call itself (its
    funnel door), so the name is declared at serve time and the serve
    answers to it — and to nothing else foreign. Without a declaration
    the name is refused like any foreign host, and a non-demo serve
    gains nothing from a declaration: the transport boundary (#1841)
    is otherwise exactly as it stands."""

    def setUp(self) -> None:
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="dd-demo-name-test-"))
        self.out = self.tmp / "demo-game"
        build_demo.build(self.out, FIXTURE)
        self.servers = []

    def tearDown(self) -> None:
        import shutil

        for server in self.servers:
            server.shutdown()
            server.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def serve(self, **kw):
        import threading
        from http.client import HTTPConnection

        from depthdriver.studio.fastapi_server import make_fastapi_server

        server = make_fastapi_server(load_game(self.out), host="127.0.0.1",
                                     port=0, simulate=kw.pop("simulate", False), **kw)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.servers.append(server)
        self.conn = HTTPConnection
        return server.server_address[1]

    def get(self, port, path, host):
        c = self.conn("127.0.0.1", port, timeout=10)
        c.request("GET", path, None, {"Host": host})
        r = c.getresponse()
        r.read()
        return r.status

    def test_a_demo_serve_answers_to_its_declared_name(self) -> None:
        port = self.serve(demo=True, demo_name="demo.example")
        # the root redirects into the app (#2477); the app answers
        # under the declared name
        self.assertEqual(self.get(port, "/", "demo.example"), 301)
        self.assertEqual(self.get(port, "/app/", "demo.example"), 200)
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 200)
        self.assertEqual(self.get(port, "/api/studio/subjects", "attacker.example"), 403)

    def test_an_undeclared_name_is_refused(self) -> None:
        port = self.serve(demo=True)
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 403)
        self.assertEqual(self.get(port, "/api/studio/subjects", "127.0.0.1"), 200)

    def test_a_non_demo_serve_gains_nothing_from_a_declaration(self) -> None:
        port = self.serve(simulate=True, demo_name="demo.example")
        self.assertEqual(self.get(port, "/api/studio/subjects", "demo.example"), 403)


if __name__ == "__main__":
    unittest.main()
