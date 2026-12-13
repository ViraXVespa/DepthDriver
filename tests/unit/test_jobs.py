"""Job event sequence numbers survive the in-memory trim and a reload."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from depthdriver.core.jobs import ACTIVE as ACTIVE_WORDS
from depthdriver.core.jobs import Job, Registry


def _wait_for(predicate, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


class EventSequence(unittest.TestCase):
    def test_numbers_keep_climbing_after_the_trim(self):
        job = Job("preview", None, {}, gpu=False, simulated=True)
        for i in range(2001):
            job.emit("log", str(i))
        seqs = [e["seq"] for e in job.events]
        self.assertEqual(len(seqs), 2000)
        self.assertEqual(seqs, list(range(2, 2002)))
        held = job.events[-1]["seq"]
        job.emit("log", "still going")
        fresh = job.view(since=held)
        self.assertEqual([e["seq"] for e in fresh["events"]], [held + 1])
        self.assertEqual(fresh["last_seq"], held + 1)

    def test_a_reload_continues_from_the_saved_tail(self):
        job = Job("preview", None, {}, gpu=False, simulated=True)
        for i in range(250):
            job.emit("log", str(i))
        held = job.events[-1]["seq"]
        self.assertEqual(held, 250)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            reg.jobs[job.id] = job
            reg.save()
            again = Registry(path).get(job.id)
        self.assertIsNotNone(again)
        self.assertEqual(len(again.events), 200)
        self.assertEqual(again.events[-1]["seq"], held)
        again.emit("log", "after reload")
        fresh = again.view(since=held)
        self.assertEqual([e["seq"] for e in fresh["events"]], [held + 1])
        self.assertEqual(fresh["last_seq"], held + 1)


class CrossProcess(unittest.TestCase):
    """Two registries on one file (issue #1966): the watcher follows a run
    it did not start, live, and can ask it to stop."""

    def test_a_watcher_follows_progress_and_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            owner = Registry(path)
            watcher = Registry(path)  # opened before the job exists

            def body(job):
                for i in range(5):
                    job.emit("stage", f"stage {i}", i * 25)
                    job.sleep(0.3)
                return {"ok": True}

            job = owner.start(Job("generate", None, {}, gpu=False, simulated=True), body)
            seen = []
            deadline = time.time() + 10
            while time.time() < deadline:
                view = watcher.get(job.id)
                if view is not None:
                    seen.append((view.status, view.stage, view.pct))
                    if view.status == "done":
                        break
                time.sleep(0.1)
            self.assertTrue(seen, "the watcher never saw the job")
            self.assertEqual(seen[-1][0], "done")
            stages = {stage for _, stage, _ in seen}
            self.assertTrue(any(s.startswith("stage ") for s in stages), seen)
            pcts = [pct for _, _, pct in seen]
            self.assertEqual(pcts, sorted(pcts))
            self.assertEqual(watcher.get(job.id).result, {"ok": True})

    def test_a_live_owners_job_is_not_lost_to_a_fresh_reader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            owner = Registry(path)
            gate = threading.Event()

            def body(job):
                gate.wait(10)
                return {"ok": True}

            job = owner.start(Job("generate", None, {}, gpu=False, simulated=True), body)
            self.assertTrue(_wait_for(lambda: owner.get(job.id).status == "running"))
            fresh = Registry(path)
            self.assertIn(fresh.get(job.id).status, ACTIVE_WORDS)
            self.assertTrue(_wait_for(lambda: fresh.get(job.id).status == "running"),
                            "the fresh reader never saw the run go live")
            gate.set()
            self.assertTrue(_wait_for(lambda: fresh.get(job.id).status == "done"))

    def test_an_active_row_with_a_stale_heartbeat_reads_lost(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            stale = Job("generate", None, {}, gpu=False, simulated=True)
            stale.status = "running"
            stale.heartbeat = time.time() - 3600
            fresh = Job("generate", None, {}, gpu=False, simulated=True)
            fresh.status = "running"
            fresh.heartbeat = time.time()
            rows = [stale.view(0), fresh.view(0)]
            path.write_text(json.dumps({"schema": "dd.studio.jobs/1", "jobs": rows}),
                            encoding="utf-8")
            reg = Registry(path)
            self.assertEqual(reg.get(stale.id).status, "lost")
            self.assertEqual(reg.get(fresh.id).status, "running")

    def test_cancel_from_another_process_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            owner = Registry(path)
            watcher = Registry(path)

            def body(job):
                while True:
                    job.sleep(0.2)

            job = owner.start(Job("generate", None, {}, gpu=False, simulated=True), body)
            self.assertTrue(_wait_for(lambda: owner.get(job.id).status == "running"))
            asked = watcher.request_cancel(job.id)
            self.assertIsNotNone(asked)
            self.assertTrue(_wait_for(lambda: owner.get(job.id).status == "cancelled"),
                            "the owner's run never took the relayed cancel")
            self.assertTrue(_wait_for(lambda: watcher.get(job.id).status == "cancelled"))

    def test_busy_gpu_sees_the_other_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            owner = Registry(path)
            watcher = Registry(path)
            gate = threading.Event()

            def body(job):
                gate.wait(10)
                return {"ok": True}

            job = owner.start(Job("generate", None, {}, gpu=True, simulated=True), body)
            self.assertTrue(_wait_for(lambda: watcher.busy_gpu() is not None
                                      and watcher.busy_gpu().id == job.id))
            gate.set()
            self.assertTrue(_wait_for(lambda: watcher.busy_gpu() is None))
