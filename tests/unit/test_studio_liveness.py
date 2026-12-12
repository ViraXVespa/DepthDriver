"""The studio's liveness (issue #1241): a supervised run's exit is
recorded with its cause; the read tells serving from down-recorded
from down-unrecorded; and the read itself leaves a live studio —
and its record — exactly as it found them."""
from __future__ import annotations

import io
import json
import logging
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from depthdriver.studio import liveness, liveness_read

START = {"pid": 4242, "command": ["dd", "studio"], "checkout": "a" * 40,
         "interpreter": "/usr/bin/python", "version": "0.3.0",
         "host": "127.0.0.1", "port": 8189, "game": "TestGame"}


class _Resp:
    def __init__(self, payload=None, headers=None):
        self._body = json.dumps(payload or {}).encode("utf-8")
        self.headers = headers or {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _info_payload(checkout="a" * 40):
    return {"substrate": {"checkout": checkout, "checkout_now": checkout,
                          "diverged": False,
                          "words": "serving the checkout it started on"}}


def _refusing(req, timeout=None):
    raise urllib.error.URLError("connection refused")


class RecordTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.path = Path(self.td.name) / "studio-liveness.json"

    def tearDown(self):
        self.td.cleanup()

    def test_start_writes_the_processs_own_identity(self):
        doc = liveness.record_start(self.path, **START)
        self.assertEqual(doc["state"], "running")
        self.assertEqual(doc["pid"], 4242)
        self.assertEqual(doc["command"], ["dd", "studio"])
        self.assertEqual(doc["checkout"], "a" * 40)
        self.assertIsNone(doc["exit_code"])
        self.assertEqual(liveness.read_record(self.path), doc)

    def test_an_exception_exit_is_recorded_with_its_cause(self):
        ring = liveness.LogRing()
        log = logging.getLogger("test.liveness")
        log.addHandler(ring)
        log.setLevel(logging.INFO)
        try:
            with self.assertRaisesRegex(ValueError, "boom"):
                with liveness.supervised(self.path, start=START, ring=ring):
                    log.info("serving started")
                    log.warning("something smelled warm")
                    raise ValueError("boom")
        finally:
            log.removeHandler(ring)
        doc = liveness.read_record(self.path)
        self.assertEqual(doc["state"], "exited")
        self.assertEqual(doc["exit_kind"], "exception")
        self.assertEqual(doc["exit_code"], 1)
        self.assertEqual(doc["exit_detail"], "ValueError: boom")
        self.assertTrue(doc["exited_at"])
        self.assertEqual(doc["pid"], 4242)  # the start's identity survives
        self.assertEqual(len(doc["last_lines"]), 2)
        self.assertTrue(doc["last_lines"][-1].endswith("something smelled warm"))

    def test_a_clean_exit_and_an_interrupted_one(self):
        with liveness.supervised(self.path, start=START):
            pass
        doc = liveness.read_record(self.path)
        self.assertEqual((doc["exit_kind"], doc["exit_code"]), ("clean", 0))

        with self.assertRaises(KeyboardInterrupt):
            with liveness.supervised(self.path, start=START):
                raise KeyboardInterrupt
        doc = liveness.read_record(self.path)
        self.assertEqual(doc["exit_kind"], "interrupted")

    def test_the_first_exit_is_the_record(self):
        liveness.record_start(self.path, **START)
        first = liveness.record_exit(self.path, code=1, kind="exception",
                                     detail="ValueError: boom")
        self.assertIsNotNone(first)
        again = liveness.record_exit(self.path, code=0, kind="clean")
        self.assertIsNone(again)
        self.assertEqual(liveness.read_record(self.path)["exit_detail"],
                         "ValueError: boom")

    def test_a_record_that_cannot_be_written_never_stops_the_run(self):
        blocker = Path(self.td.name) / "blocker"
        blocker.write_text("a file, not a folder", encoding="utf-8")
        watch = liveness.supervised(blocker / "studio-liveness.json",
                                    start=START)
        with watch:
            ran = True
        self.assertTrue(ran)
        self.assertIsInstance(watch.unwatched, OSError)

    def test_read_record_tolerates_absence_and_garbage(self):
        self.assertIsNone(liveness.read_record(Path(self.td.name) / "nope.json"))
        bad = Path(self.td.name) / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertIsNone(liveness.read_record(bad))

    def test_the_ring_keeps_only_the_last_lines(self):
        ring = liveness.LogRing(keep=3)
        log = logging.getLogger("test.ring")
        log.addHandler(ring)
        log.setLevel(logging.INFO)
        try:
            for i in range(6):
                log.info("line %d", i)
        finally:
            log.removeHandler(ring)
        self.assertEqual(ring.lines(), ["INFO test.ring: line 3",
                                        "INFO test.ring: line 4",
                                        "INFO test.ring: line 5"])


class StatusTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.path = Path(self.td.name) / "studio-liveness.json"

    def tearDown(self):
        self.td.cleanup()

    def _record(self, **exit_over):
        liveness.record_start(self.path, **START)
        if exit_over:
            liveness.record_exit(self.path, **exit_over)
        return self.path

    def test_serving_carries_the_stamp_and_leaves_the_record_alone(self):
        path = self._record()
        before = path.read_bytes()

        def opener(req, timeout=None):
            return _Resp(_info_payload())

        read = liveness_read.status(path=path, host="127.0.0.1", port=8189,
                               opener=opener)
        self.assertEqual(read["state"], "serving")
        self.assertTrue(read["answering"])
        self.assertEqual(read["checkout"], "a" * 40)
        self.assertIn("serving checkout", read["words"])
        self.assertEqual(path.read_bytes(), before)  # a live studio is left alone

    def test_the_pin_gate_logs_in_with_the_host_files_pin(self):
        path = self._record()
        seen = []

        def opener(req, timeout=None):
            seen.append(req)
            if req.full_url.endswith("/login"):
                return _Resp({}, headers={"Set-Cookie": "dd_studio=x; Path=/"})
            if req.get_header("Cookie"):
                return _Resp(_info_payload())
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)

        read = liveness_read.status(path=path, host="127.0.0.1", port=8189,
                               pin="2468", opener=opener)
        self.assertEqual(read["state"], "serving")
        self.assertEqual(len(seen), 3)

    def test_down_with_a_recorded_cause(self):
        path = self._record(code=1, kind="exception",
                            detail="RuntimeError: kaput")
        read = liveness_read.status(path=path, host="127.0.0.1", port=8189,
                               opener=_refusing)
        self.assertEqual(read["state"], "down-recorded")
        self.assertIn("RuntimeError: kaput", read["words"])

    def test_down_with_no_exit_record_names_exactly_that(self):
        path = self._record()
        read = liveness_read.status(path=path, host="127.0.0.1", port=8189,
                               opener=_refusing)
        self.assertEqual(read["state"], "down-unrecorded")
        self.assertIn("left no exit record", read["words"])
        self.assertIn("4242", read["words"])

    def test_no_record_at_all(self):
        read = liveness_read.status(path=Path(self.td.name) / "none.json",
                               host="127.0.0.1", port=8189, opener=_refusing)
        self.assertEqual(read["state"], "no-record")


class _Substrate:
    checkout = "b" * 40
    interpreter = "/usr/bin/python"
    version = "0.3.0"

    def startup_line(self):
        return "studio substrate: fake"


class _Server:
    def __init__(self, exc=None):
        self.api = SimpleNamespace(substrate=_Substrate())
        self._exc = exc

    def serve_forever(self):
        if self._exc is not None:
            raise self._exc

    def server_close(self):
        pass


class CmdStudioTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.base = Path(self.td.name)

    def tearDown(self):
        self.td.cleanup()

    def _args(self, **over):
        base = {"status": False, "game": None, "simulate": False,
                "host": "127.0.0.1", "port": 0, "pin": ""}
        base.update(over)
        return SimpleNamespace(**base)

    def _run(self, server, args):
        from depthdriver.cli import main

        env = {"DD_HOST_FILE": str(self.base / "host.toml")}
        game = SimpleNamespace(problems=[], name="TestGame")
        with mock.patch.dict("os.environ", env), \
                mock.patch.object(main, "_game", return_value=(game, "test")), \
                mock.patch("depthdriver.studio.fastapi_server.make_fastapi_server",
                           return_value=server):
            with redirect_stdout(io.StringIO()):
                return main.cmd_studio(args)

    def test_a_serving_exception_lands_on_the_record(self):
        with self.assertRaisesRegex(RuntimeError, "kaput"):
            self._run(_Server(RuntimeError("kaput")), self._args())
        doc = liveness.read_record(self.base / "studio-liveness.json")
        self.assertEqual(doc["exit_kind"], "exception")
        self.assertEqual(doc["exit_detail"], "RuntimeError: kaput")
        self.assertEqual(doc["game"], "TestGame")
        self.assertEqual(doc["command"], sys.argv)

    def test_a_clean_serve_records_a_clean_exit(self):
        self.assertEqual(self._run(_Server(), self._args()), 0)
        doc = liveness.read_record(self.base / "studio-liveness.json")
        self.assertEqual((doc["exit_kind"], doc["exit_code"]), ("clean", 0))

    def test_status_prints_the_recorded_cause_and_returns_1(self):
        from depthdriver.cli import main

        path = self.base / "studio-liveness.json"
        liveness.record_start(path, **{**START, "port": 1})
        liveness.record_exit(path, code=1, kind="exception",
                             detail="RuntimeError: kaput",
                             last_lines=["WARNING uvicorn.error: warm"])
        env = {"DD_HOST_FILE": str(self.base / "host.toml")}
        out = io.StringIO()
        with mock.patch.dict("os.environ", env), redirect_stdout(out):
            rc = main.cmd_studio(self._args(status=True, host="127.0.0.1", port=1))
        self.assertEqual(rc, 1)
        self.assertIn("RuntimeError: kaput", out.getvalue())
        self.assertIn("warm", out.getvalue())


if __name__ == "__main__":
    unittest.main()
