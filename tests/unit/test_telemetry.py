"""Telemetry: off by default, spooled verbatim, fire-and-forget."""
import io
import json
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from depthdriver import telemetry
from depthdriver.config.host import TEMPLATE, load_host


def _host(folder: Path, *, enabled: bool, endpoint: str = "http://127.0.0.1:9") -> dict:
    path = folder / "host.toml"
    body = f'[telemetry]\nenabled = {"true" if enabled else "false"}\nendpoint = "{endpoint}"\n'
    path.write_text(body, encoding="utf-8")
    return load_host({"DD_HOST_FILE": str(path)})


class _Resp:
    def __init__(self, status: int = 204) -> None:
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _Client:
    """A ComfyUI client stand-in with one named device."""

    def __init__(self, name: str = "cuda:0 NVIDIA GeForce RTX 3080 Laptop GPU : cudaMallocAsync",
                 total: int = 16 * 1024**3, free: int = 4 * 1024**3) -> None:
        self._name, self._vram = name, (total, free)

    def device_name(self):
        return self._name

    def device_vram(self):
        return self._vram


def _quiesce_telemetry() -> None:
    """Wait out any background flush an earlier test kicked. Flushes are
    one-at-a-time module-wide (#541), so a test that flushes must start
    from a quiet module or its flush rightly claims nothing. A kicked
    flush against a dead endpoint can take seconds (one 3s timeout per
    post), so wait for both the flush thread and the guard, patiently."""
    for _ in range(120):
        thread = telemetry._flush_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=1)
            continue
        if telemetry._flush_guard.acquire(blocking=False):
            telemetry._flush_guard.release()
            return
        time.sleep(0.05)


class TelemetryCase(unittest.TestCase):
    def setUp(self) -> None:
        _quiesce_telemetry()
        self._tmp = TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self) -> None:
        # Join the kicked flush before the temp dir goes away: a flush
        # still in flight can write into the tree mid-rmtree and fail
        # the cleanup (the #599 recurrence).
        telemetry.wait_for_flush()
        self._tmp.cleanup()

    # -- the switch ------------------------------------------------------

    def test_off_by_default_and_nothing_spools(self) -> None:
        host = load_host({"DD_HOST_FILE": str(self.folder / "absent.toml")})
        self.assertFalse(telemetry.enabled(host))
        self.assertFalse(telemetry.report("model_run", {"model": "x"}, host=host, kick=False))
        self.assertEqual(telemetry.pending(host), [])
        self.assertFalse(telemetry.spool_path(host).exists())

    def test_host_template_offers_the_switch_off(self) -> None:
        self.assertIn("[telemetry]", TEMPLATE)
        self.assertIn("enabled = false", TEMPLATE)

    # -- spooling ----------------------------------------------------------

    def test_report_spools_the_exact_body(self) -> None:
        host = _host(self.folder, enabled=True)
        self.assertTrue(telemetry.report("model_run", {"model": "klein", "ok": True},
                                         host=host, kick=False))
        (body,) = telemetry.pending(host)
        self.assertEqual(body["event"], "model_run")
        self.assertEqual(body["props"], {"model": "klein", "ok": True})
        self.assertTrue(body["app_version"])

    def test_oversize_report_is_dropped_not_truncated(self) -> None:
        host = _host(self.folder, enabled=True)
        self.assertFalse(telemetry.report("model_run", {"blob": "x" * 5000}, host=host, kick=False))
        self.assertFalse(telemetry.report("e" * 65, {}, host=host, kick=False))
        self.assertEqual(telemetry.pending(host), [])

    def test_spool_is_never_trimmed(self) -> None:
        # #1258: report() used to keep only the newest 500 spool lines,
        # silently discarding the oldest *unsent* reports — in the one
        # module whose promise is that every report is readable before
        # it is sent, and a flush keeps what it could not send. The
        # spool is never trimmed now: spool well past the old cap with
        # the endpoint unreachable (kick=False: nothing sends) and every
        # report must still be pending, oldest first.
        host = _host(self.folder, enabled=True)
        total = 525  # the old silent cap was 500 lines
        for n in range(total):
            self.assertTrue(telemetry.report("model_run", {"n": n}, host=host, kick=False))
        bodies = telemetry.pending(host)
        self.assertEqual([b["props"]["n"] for b in bodies], list(range(total)))
        lines = telemetry.spool_path(host).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), total)

    def test_clear_drops_pending_unsent(self) -> None:
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)
        telemetry.report("b", host=host, kick=False)
        self.assertEqual(telemetry.clear(host), 2)
        self.assertEqual(telemetry.pending(host), [])

    # -- sending -------------------------------------------------------------

    def test_flush_posts_and_empties_the_spool(self) -> None:
        host = _host(self.folder, enabled=True)
        telemetry.report("a", {"n": 1}, host=host, kick=False)
        telemetry.report("b", {"n": 2}, host=host, kick=False)
        seen: list[dict] = []

        def opener(req, timeout=None):
            seen.append(json.loads(req.data.decode("utf-8")))
            return _Resp()

        self.assertEqual(telemetry.flush(host, opener=opener), (2, 0))
        self.assertEqual([b["event"] for b in seen], ["a", "b"])
        self.assertEqual(telemetry.pending(host), [])

    def test_posts_name_the_client_in_the_user_agent(self) -> None:
        # Cloudflare refuses the default Python-urllib agent; the client
        # must identify itself or no report ever lands.
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)
        agents: list[str] = []

        def opener(req, timeout=None):
            agents.append(req.headers.get("User-agent", ""))
            return _Resp()

        telemetry.flush(host, opener=opener)
        self.assertEqual(len(agents), 1)
        self.assertTrue(agents[0].startswith("DepthDriver/"))

    def test_flush_failure_keeps_everything_and_never_raises(self) -> None:
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)

        def dead(req, timeout=None):
            raise urllib.error.URLError("no route")

        self.assertEqual(telemetry.flush(host, opener=dead), (0, 1))
        self.assertEqual(len(telemetry.pending(host)), 1)

    def test_flush_stops_at_the_first_failure(self) -> None:
        host = _host(self.folder, enabled=True)
        for name in ("a", "b", "c"):
            telemetry.report(name, host=host, kick=False)
        calls = {"n": 0}

        def flaky(req, timeout=None):
            calls["n"] += 1
            if calls["n"] == 2:
                raise urllib.error.URLError("down mid-flush")
            return _Resp()

        sent, kept = telemetry.flush(host, opener=flaky)
        self.assertEqual((sent, kept), (1, 2))
        self.assertEqual([b["event"] for b in telemetry.pending(host)], ["b", "c"])

    def test_racing_flushes_post_each_report_once(self) -> None:
        # #541: two flushes that overlap must not post the same spooled
        # report twice. The first flush blocks inside its post; the
        # second must claim nothing while the first owns the spool.
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)
        telemetry.report("b", host=host, kick=False)
        entered, release = threading.Event(), threading.Event()
        posted: list[str] = []

        def slow(req, timeout=None):
            posted.append(json.loads(req.data.decode("utf-8"))["event"])
            entered.set()
            release.wait(5)
            return _Resp()

        results: list[tuple[int, int]] = []
        first = threading.Thread(target=lambda: results.append(telemetry.flush(host, opener=slow)))
        first.start()
        self.assertTrue(entered.wait(5))
        self.assertEqual(telemetry.flush(host, opener=slow), (0, 2))
        release.set()
        first.join(5)
        self.assertEqual(results, [(2, 0)])
        self.assertEqual(posted, ["a", "b"])
        self.assertEqual(telemetry.pending(host), [])
        # The guard is free again afterwards: a later flush sends.
        telemetry.report("c", host=host, kick=False)
        self.assertEqual(telemetry.flush(host, opener=slow), (1, 0))

    def test_kicked_background_flush_racing_an_explicit_flush_posts_once(self) -> None:
        # The #537 proof's exact shape: report() kicks a background
        # flush, and an explicit flush (dd telemetry send) races it —
        # the one report must land exactly once.
        host = _host(self.folder, enabled=True)
        entered, release = threading.Event(), threading.Event()
        posted: list[dict] = []

        def fake_urlopen(req, timeout=None):
            posted.append(json.loads(req.data.decode("utf-8")))
            entered.set()
            release.wait(5)
            return _Resp()

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            self.assertTrue(telemetry.report("bench_result", {"fingerprint": "race"},
                                             host=host))
            self.assertTrue(entered.wait(5))
            self.assertEqual(telemetry.flush(host), (0, 1))
            release.set()
            telemetry._flush_thread.join(5)
        self.assertEqual(len(posted), 1)
        self.assertEqual(posted[0]["event"], "bench_result")
        self.assertEqual(telemetry.pending(host), [])

    def test_pending_never_reads_a_half_rewritten_spool(self) -> None:
        # #599: a flush rewrites the spool wholesale even when it sends
        # nothing, and pending() used to read the file with no lock — a
        # read landing mid-rewrite saw an empty or partial spool (the
        # intermittent BenchResultCase failure: bench_result events
        # missing on read). While flushes loop against a dead endpoint,
        # every read must come back complete.
        host = _host(self.folder, enabled=True)
        for n in range(3):
            telemetry.report("bench_result", {"n": n}, host=host, kick=False)
        stop = threading.Event()

        def flushing() -> None:
            while not stop.is_set():
                telemetry.flush(host)

        worker = threading.Thread(target=flushing, daemon=True)
        worker.start()
        try:
            for _ in range(2000):
                bodies = telemetry.pending(host)
                self.assertEqual([b["props"]["n"] for b in bodies], [0, 1, 2])
        finally:
            stop.set()
            worker.join(5)

    def test_a_failed_flush_writes_nothing_back(self) -> None:
        # #599 recurrence: a flush that sends nothing has nothing to
        # drop, so it must not rewrite the spool at all. The rewrite it
        # used to do anyway is what let a kicked flush outlive its
        # caller and re-create the spool inside a directory being
        # removed (tearDown rmtree: Directory not empty).
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)
        telemetry.report("b", host=host, kick=False)
        writes: list[Path] = []
        real_write = telemetry._write_spool

        def spy(path, text):
            writes.append(path)
            return real_write(path, text)

        def dead(req, timeout=None):
            raise urllib.error.URLError("no route")

        with mock.patch.object(telemetry, "_write_spool", spy):
            self.assertEqual(telemetry.flush(host, opener=dead), (0, 2))
        self.assertEqual(writes, [])
        self.assertEqual([b["event"] for b in telemetry.pending(host)], ["a", "b"])

    def test_wait_for_flush_joins_the_kicked_flush(self) -> None:
        # The lifecycle contract: while a kicked flush is still
        # sending, wait_for_flush says so; once it returns True, the
        # writer is done and the spool's directory is safe to remove.
        host = _host(self.folder, enabled=True)
        entered, release = threading.Event(), threading.Event()
        posted: list[dict] = []

        def fake_urlopen(req, timeout=None):
            posted.append(json.loads(req.data.decode("utf-8")))
            entered.set()
            release.wait(5)
            return _Resp()

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            self.assertTrue(telemetry.report("bench_result", {"fingerprint": "wait"},
                                             host=host))
            self.assertTrue(entered.wait(5))
            self.assertFalse(telemetry.wait_for_flush(timeout=0.2))
            release.set()
            self.assertTrue(telemetry.wait_for_flush(timeout=5))
        self.assertEqual(len(posted), 1)
        self.assertEqual(telemetry.pending(host), [])

    def test_flush_while_off_sends_nothing(self) -> None:
        host = _host(self.folder, enabled=True)
        telemetry.report("a", host=host, kick=False)
        off = _host(self.folder, enabled=False)

        def opener(req, timeout=None):  # pragma: no cover - must not be called
            raise AssertionError("posted while off")

        self.assertEqual(telemetry.flush(off, opener=opener), (0, 1))

    # -- hardware hash ---------------------------------------------------------

    def test_hardware_hash_is_a_stable_class_hash(self) -> None:
        a = telemetry.hardware_hash(_Client())
        b = telemetry.hardware_hash(_Client())
        self.assertEqual(a, b)
        self.assertEqual(len(a), 16)
        other = telemetry.hardware_hash(_Client(name="cuda:0 NVIDIA GeForce RTX 4090 : cudaMallocAsync",
                                                total=24 * 1024**3, free=1))
        self.assertNotEqual(a, other)
        self.assertIsNone(telemetry.hardware_hash(None))
        self.assertIsNone(telemetry.hardware_hash(object()))

    # -- measuring a run ---------------------------------------------------------

    def test_measure_run_spools_model_run_with_outcome(self) -> None:
        host = _host(self.folder, enabled=True)
        with telemetry.measure_run(_Client(), model="klein-base-4b", kind="still", host=host) as state:
            state["ok"] = True
        (body,) = telemetry.pending(host)
        props = body["props"]
        self.assertEqual(body["event"], "model_run")
        self.assertEqual(props["model"], "klein-base-4b")
        self.assertEqual(props["kind"], "still")
        self.assertIs(props["ok"], True)
        self.assertEqual(props["vram_mib"], 12 * 1024)
        self.assertIn("hw", props)
        self.assertGreaterEqual(props["seconds"], 0)

    def test_measure_run_records_failure_and_reraises(self) -> None:
        host = _host(self.folder, enabled=True)
        with self.assertRaises(RuntimeError):
            with telemetry.measure_run(_Client(), model="m", kind="still", host=host):
                raise RuntimeError("boom")
        (body,) = telemetry.pending(host)
        self.assertIs(body["props"]["ok"], False)

    def test_measure_run_is_a_passthrough_when_off(self) -> None:
        host = _host(self.folder, enabled=False)
        with telemetry.measure_run(_Client(), model="m", kind="still", host=host) as state:
            state["ok"] = True
        self.assertEqual(telemetry.pending(host), [])


def _fake_batch() -> dict:
    """A stored batch's shape, built by hand — no model run behind it."""
    picture = {"runs": 3, "judged": 3, "passed": 3, "accuracy": 1.0,
               "median_seconds": 12.5, "peak_vram_mib": 9011,
               "consistency": {"off_palette_worst": 0.02, "accent_retention": 0.9}}
    return {"id": "bench-x", "at": "2026-12-08T00:00:00-06:00",
            "fingerprint": "fp123", "seeds": [101, 202, 303],
            "setups": {"klein-base-4b": {
                "make": {"runs": [], "scores": dict(picture)},
                "style": {"runs": [], "scores": {**picture, "adherence": 0.99}},
                "tune": {"runs": [], "scores": {"status": "pass", "turns": 1, "limit": 4}}}}}


class BenchResultCase(unittest.TestCase):
    def setUp(self) -> None:
        _quiesce_telemetry()
        self._tmp = TemporaryDirectory()
        self.folder = Path(self._tmp.name)

    def tearDown(self) -> None:
        # Join the kicked flush before the temp dir goes away: a flush
        # still in flight can write into the tree mid-rmtree and fail
        # the cleanup (the #599 recurrence).
        telemetry.wait_for_flush()
        self._tmp.cleanup()

    def test_one_event_per_setup_per_task_with_the_scores(self) -> None:
        host = _host(self.folder, enabled=True)
        count = telemetry.report_bench_batch(_fake_batch(), client=_Client(), host=host)
        self.assertEqual(count, 3)
        bodies = telemetry.pending(host)
        self.assertEqual([b["event"] for b in bodies], ["bench_result"] * 3)
        by_task = {b["props"]["task"]: b["props"] for b in bodies}
        make = by_task["make"]
        self.assertEqual(make["setup"], "klein-base-4b")
        self.assertEqual(make["seeds"], [101, 202, 303])
        self.assertEqual(make["fingerprint"], "fp123")
        self.assertEqual(make["accuracy"], 1.0)
        self.assertEqual(make["median_seconds"], 12.5)
        self.assertEqual(make["peak_vram_mib"], 9011)
        self.assertEqual(make["consistency_off_palette_worst"], 0.02)
        self.assertEqual(make["consistency_accent_retention"], 0.9)
        self.assertNotIn("adherence", make)
        self.assertIn("hw", make)
        self.assertEqual(by_task["style"]["adherence"], 0.99)
        tune = by_task["tune"]
        self.assertEqual(tune["tune_status"], "pass")
        self.assertEqual(tune["tune_turns"], 1)
        self.assertEqual(tune["tune_limit"], 4)
        self.assertNotIn("accuracy", tune)
        # Anonymity: nothing but numbers and ids — no prompts, pictures,
        # paths or game content anywhere in a report.
        for body in bodies:
            for key in body["props"]:
                self.assertNotIn(key, ("prompt", "negative", "path", "file", "request"))

    def test_a_stopped_tune_reports_its_stop_word_not_turns(self) -> None:
        host = _host(self.folder, enabled=True)
        batch = _fake_batch()
        batch["setups"]["klein-base-4b"]["tune"]["scores"] = {"status": "limit", "turns": None, "limit": 4}
        telemetry.report_bench_batch(batch, client=_Client(), host=host)
        tune = next(b["props"] for b in telemetry.pending(host) if b["props"]["task"] == "tune")
        self.assertEqual(tune["tune_status"], "limit")
        self.assertNotIn("tune_turns", tune)

    def test_nothing_spools_when_off(self) -> None:
        host = _host(self.folder, enabled=False)
        self.assertEqual(telemetry.report_bench_batch(_fake_batch(), client=_Client(), host=host), 0)
        self.assertEqual(telemetry.pending(host), [])
        self.assertFalse(telemetry.spool_path(host).exists())

    def test_spool_kick_wait_remove_round_after_round(self) -> None:
        # The #599 recurrence's exact shape, as a contract: spool a
        # batch (which kicks a background flush at a dead endpoint),
        # wait for the flush, then remove the host directory. Round
        # after round the removal must succeed and leave nothing
        # behind — before wait_for_flush existed, the flush's late
        # write-back intermittently re-created the spool mid-removal
        # and the cleanup failed with Directory not empty.
        for _ in range(30):
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                host = _host(folder, enabled=True)
                telemetry.report_bench_batch(_fake_batch(), client=_Client(), host=host)
                self.assertTrue(telemetry.wait_for_flush(timeout=10))
            self.assertFalse(folder.exists())


class TelemetryCliCase(unittest.TestCase):
    def test_status_preview_clear_through_the_cli(self) -> None:
        from depthdriver.cli.main import cmd_telemetry

        class Args:
            action = None

        with TemporaryDirectory() as tmp:
            host_file = Path(tmp) / "host.toml"
            host_file.write_text('[telemetry]\nenabled = true\nendpoint = "http://127.0.0.1:9"\n',
                                 encoding="utf-8")
            with mock.patch.dict("os.environ", {"DD_HOST_FILE": str(host_file)}):
                host = load_host()
                telemetry.report("model_run", {"model": "m", "ok": True}, host=host, kick=False)
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(cmd_telemetry(Args()), 0)
                self.assertIn("telemetry is on", out.getvalue())
                self.assertIn("pending reports: 1", out.getvalue())

                Args.action = "preview"
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(cmd_telemetry(Args()), 0)
                self.assertIn('"model_run"', out.getvalue())

                Args.action = "clear"
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(cmd_telemetry(Args()), 0)
                self.assertIn("dropped 1", out.getvalue())
                self.assertEqual(telemetry.pending(host), [])


if __name__ == "__main__":
    unittest.main()
