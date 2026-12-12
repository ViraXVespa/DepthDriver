"""Job event sequence numbers survive the in-memory trim and a reload."""
import tempfile
import unittest
from pathlib import Path

from depthdriver.core.jobs import Job, Registry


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
