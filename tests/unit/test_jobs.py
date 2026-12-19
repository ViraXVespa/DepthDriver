"""Job event sequence numbers survive the in-memory trim and a reload."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from depthdriver.core.jobs import ACTIVE as ACTIVE_WORDS
from depthdriver.core.jobs import KEEP, GpuBusy, Job, Registry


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


class MalformedFile(unittest.TestCase):
    """A jobs file that is valid JSON of the wrong shape starts empty
    (issue #1848). The four shapes that used to raise out of Registry()."""

    def test_the_four_bad_shapes_do_not_stop_startup(self):
        shapes = [
            "[]",
            '{"jobs": [1]}',
            '{"jobs": {"a": 1}}',
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            for text in shapes:
                path.write_text(text, encoding="utf-8")
                reg = Registry(path)
                self.assertEqual(reg.rows(), [], text)
            path.write_text(
                '{"jobs": [{"id": "a", "status": "done", "events": [{"t": 1}, {"seq": true}]}]}',
                encoding="utf-8")
            reg = Registry(path)
            self.assertEqual(len(reg.rows()), 1)
            loaded = reg.get("a")
            self.assertEqual(loaded.status, "done")
            self.assertEqual(loaded.events, [])
            self.assertEqual(loaded.view()["last_seq"], 0)


class MemoryRetention(unittest.TestCase):
    """Finished jobs past KEEP leave memory, and a finished job's events
    cap at the same 200 the file keeps (issue #1852). A running job does not."""

    def test_finished_jobs_past_keep_leave_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            for i in range(KEEP + 5):
                job = Job("preview", None, {}, gpu=False, simulated=True)
                job.status = "done"
                job.created = float(i)
                job.finished = float(i)
                reg.jobs[job.id] = job
            reg.save()
            self.assertEqual(len(reg.jobs), KEEP)
            created = sorted(int(j.created) for j in reg.jobs.values())
            self.assertEqual(created, list(range(5, KEEP + 5)))

    def test_a_finished_jobs_events_cap_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            job = Job("preview", None, {}, gpu=False, simulated=True)
            for i in range(250):
                job.emit("log", str(i))
            job.status = "done"
            job.finished = time.time()
            reg.jobs[job.id] = job
            reg.save()
            kept = reg.jobs[job.id]
            self.assertEqual(len(kept.events), 200)
            self.assertEqual(kept.events[-1]["seq"], 250)

    def test_a_running_jobs_events_stay_whole_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            job = Job("preview", None, {}, gpu=False, simulated=True)
            for i in range(250):
                job.emit("log", str(i))
            job.status = "running"
            job.heartbeat = time.time()
            reg.jobs[job.id] = job
            reg._owned.add(job.id)
            reg.save()
            self.assertEqual(len(reg.jobs[job.id].events), 250)


class SharedFile(unittest.TestCase):
    """Two registries on one file (issue #1847): saves merge, and a second
    model job is refused while one is still going."""

    def test_two_saves_keep_both_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            first = Registry(path)
            second = Registry(path)
            kept = []
            barrier = threading.Barrier(2)

            def publish(reg):
                job = Job("preview", None, {}, gpu=False, simulated=True)
                job.status = "done"
                job.finished = time.time()
                reg.jobs[job.id] = job
                barrier.wait(5)
                reg.save()
                kept.append(job.id)

            threads = [threading.Thread(target=publish, args=(reg,)) for reg in (first, second)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
            self.assertEqual(len(kept), 2)
            saved = {row["id"] for row in json.loads(path.read_text(encoding="utf-8"))["jobs"]}
            self.assertEqual(saved, set(kept))

    def test_a_second_model_job_is_refused_while_one_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            studio = Registry(path)
            mcp = Registry(path)
            gate = threading.Event()
            started = []
            refused = []
            barrier = threading.Barrier(2)

            def slow(job):
                gate.wait(10)
                return {"ok": True}

            def go(reg):
                barrier.wait(5)
                try:
                    job = reg.start(Job("generate", None, {}, gpu=True, simulated=True), slow)
                except GpuBusy:
                    refused.append(True)
                else:
                    started.append(job.id)

            threads = [threading.Thread(target=go, args=(reg,)) for reg in (studio, mcp)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
            try:
                self.assertEqual(len(started), 1, started)
                self.assertEqual(len(refused), 1)
                saved = {row["id"] for row in json.loads(path.read_text(encoding="utf-8"))["jobs"]}
                self.assertEqual(saved, set(started))
                self.assertEqual(studio.busy_gpu().id, started[0])
                self.assertEqual(mcp.busy_gpu().id, started[0])
            finally:
                gate.set()
                if started:
                    self.assertTrue(_wait_for(lambda: Registry(path).get(started[0]).status == "done"))


class SeenStamp(unittest.TestCase):
    """The seen stamp (issue #1903): the record the header's
    finished dot derives from — it rides the job's row, survives
    the registry file, and a second process's read carries it."""

    def test_the_stamp_rides_the_row_and_survives_a_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            job = Job("preview", None, {}, gpu=False, simulated=True)
            job.status = "done"
            job.finished = time.time()
            reg.jobs[job.id] = job
            self.assertIsNone(job.row()["seen"])
            job.seen = time.time()
            reg.save()
            again = Registry(path).get(job.id)
            self.assertIsNotNone(again)
            self.assertEqual(again.row()["seen"], job.seen)
            self.assertGreaterEqual(again.seen, again.finished)

    def test_the_seen_route_stamps_the_job_and_404s_an_unknown_one(self):
        from depthdriver.studio.api import Api

        class NoBackend:
            """The seen act touches no backend surface (the job it
            answers carries no ask), so any accidental reach for
            one fails loudly here."""

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.json"
            reg = Registry(path)
            # The serving process owns the jobs it starts, as the
            # studio server holds them: the stamp is laid on the
            # owner's live record and published with it.
            job = Job("preview", None, {}, gpu=False, simulated=True)
            reg.start(job, lambda j: {})
            self.assertTrue(_wait_for(lambda: reg.get(job.id).status == "done"))
            api = Api(NoBackend(), reg)  # type: ignore[arg-type]
            code, out = api.handle("POST", f"/api/studio/jobs/{job.id}/seen", {})
            self.assertEqual(code, 200, out)
            self.assertIsNotNone(out["seen"])
            self.assertGreaterEqual(out["seen"], out["finished"])
            again = Registry(path).get(job.id)
            self.assertEqual(again.row()["seen"], out["seen"])
            code, out = api.handle("POST", "/api/studio/jobs/abcdef012345/seen", {})
            self.assertEqual(code, 404, out)
