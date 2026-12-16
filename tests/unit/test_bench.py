"""Benchmarks: suite derivation, scoring math, the store, the report, and
a full batch run against a fake case runner (no ComfyUI, no model runs)."""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image

from depthdriver.bench import measure, report as report_mod, runner, store as store_mod, suite
from depthdriver.config.schema import validate as validate_schema
from depthdriver.smoke import runner as smoke_runner


def _setups():
    return {s.id: s for s in suite.derive_setups()}


class SuiteTests(unittest.TestCase):
    def test_tasks_follow_the_setup_kind(self):
        setups = _setups()
        self.assertEqual(setups["klein-base-4b"].tasks, ("make", "style"))
        self.assertEqual(setups["klein-base-4b-edit"].tasks, ("make", "tune"))
        self.assertEqual(setups["tile-seamless"].tasks, ("make",))

    def test_picture_judges_stay_inside_judgeids_keyspace(self):
        """Issue #1725: PICTURE_JUDGES claims to be the picture family of
        judgeid's judge keyspace, but the tuple is kept by hand — the
        drift shape #1464 abolished in verdicts. Pin it: every name in
        the tuple must be a judge judgeid knows, so a rename in the
        registry of record fails here instead of silently
        un-benchmarking the workflows that judge produces."""
        from depthdriver.smoke import judgeid

        known = set(judgeid.known_judges())
        for judge in suite.PICTURE_JUDGES:
            self.assertIn(judge, known,
                          f"{judge} is in PICTURE_JUDGES but not in judgeid's keyspace")

    def test_non_picture_outputs_are_excluded_with_a_reason(self):
        setups = _setups()
        for wid in ("qwen3-vl-int8", "hunyuan-2.1", "stable-audio-3", "wan2.2-ti2v-5b"):
            self.assertIsNotNone(setups[wid].excluded, wid)
            self.assertIn("not a single picture", setups[wid].excluded)

    def test_fingerprint_moves_with_the_seed_set(self):
        setups = [s for s in suite.derive_setups() if not s.excluded][:3]
        a = suite.fingerprint(setups, suite.TASKS, suite.SEEDS)
        b = suite.fingerprint(setups, suite.TASKS, (1, 2, 3))
        self.assertNotEqual(a, b)
        self.assertEqual(a, suite.fingerprint(setups, suite.TASKS, suite.SEEDS))

    def test_fingerprint_moves_with_the_tune_reviewer_and_checklist(self):
        setups = [s for s in suite.derive_setups() if not s.excluded][:1]
        base = suite.fingerprint(setups, suite.TASKS, suite.SEEDS)
        self.assertIsNotNone(suite.tune_reviewer())
        with mock.patch.object(suite, "tune_reviewer", return_value="other-review"):
            self.assertNotEqual(suite.fingerprint(setups, suite.TASKS, suite.SEEDS), base)
        with mock.patch.object(suite, "tune_checks", return_value={"roles": {}}):
            self.assertNotEqual(suite.fingerprint(setups, suite.TASKS, suite.SEEDS), base)
        self.assertEqual(base, suite.fingerprint(setups, suite.TASKS, suite.SEEDS))

    def test_fingerprint_moves_with_the_reviewer_content_not_just_its_id(self):
        """Issue #1726: the fingerprint folded the tune reviewer by
        catalog id only, so an in-place edit of the review workflow
        file — the same id, different reviewer text — left the
        fingerprint unmoved and batches judged under different
        reviewer text compared as one suite. The reviewer's content
        hash is folded beside the id now."""
        setups = [s for s in suite.derive_setups() if not s.excluded][:1]
        base = suite.fingerprint(setups, suite.TASKS, suite.SEEDS)
        self.assertIsNotNone(suite.tune_reviewer_content())
        with mock.patch.object(suite, "tune_reviewer_content", return_value="0" * 64):
            self.assertNotEqual(suite.fingerprint(setups, suite.TASKS, suite.SEEDS), base)
        self.assertEqual(base, suite.fingerprint(setups, suite.TASKS, suite.SEEDS))

    def test_tune_fixtures(self):
        doc = suite.tune_checks()
        role = doc["roles"][suite.TUNE_ROLE]
        self.assertEqual([c["id"] for c in role["checks"]], ["one_thing"])
        self.assertIn("one_thing", doc["fix_library"])
        with tempfile.TemporaryDirectory() as td:
            pic = suite.tune_start_picture(Path(td) / "start.png")
            with Image.open(pic) as im:
                self.assertEqual(im.size, (512, 512))


class MeasureTests(unittest.TestCase):
    def test_score_runs(self):
        runs = [{"verdict": "pass", "seconds": 10.0, "vram_mib": 8000},
                {"verdict": "pass", "seconds": 14.0, "vram_mib": 9000},
                {"verdict": "fail", "seconds": 12.0, "vram_mib": 8500},
                {"verdict": "unjudged", "seconds": 1.0, "vram_mib": None}]
        scores = measure.score_runs(runs)
        self.assertEqual(scores["runs"], 4)
        self.assertEqual(scores["judged"], 3)
        self.assertAlmostEqual(scores["accuracy"], 2 / 3, places=3)
        self.assertEqual(scores["median_seconds"], 11.0)
        self.assertEqual(scores["peak_vram_mib"], 9000)

    def test_score_runs_with_no_judged_runs(self):
        scores = measure.score_runs([{"verdict": "unjudged", "seconds": None, "vram_mib": None}])
        self.assertIsNone(scores["accuracy"])
        self.assertIsNone(scores["median_seconds"])
        self.assertIsNone(scores["peak_vram_mib"])

    def test_palette_adherence(self):
        with tempfile.TemporaryDirectory() as td:
            on = Path(td) / "on.png"
            Image.new("RGB", (64, 64), (163, 59, 46)).save(on)  # the palette's first red
            off = Path(td) / "off.png"
            Image.new("RGB", (64, 64), (20, 200, 240)).save(off)  # a neon cyan, nowhere near
            self.assertEqual(measure.palette_adherence(on, suite.STYLE_PALETTE), 1.0)
            self.assertLess(measure.palette_adherence(off, suite.STYLE_PALETTE), 0.05)
            self.assertIsNone(measure.palette_adherence(Path(td) / "missing.png",
                                                        suite.STYLE_PALETTE))

    def test_consistency_needs_two_pictures(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td) / "a.png"
            Image.new("RGB", (64, 64), (120, 40, 30)).save(a)
            self.assertIsNone(measure.consistency([a]))
            same = measure.consistency([a, a])
            self.assertEqual(same["off_palette_worst"], 0.0)

    def test_score_tune(self):
        self.assertEqual(measure.score_tune({"status": "pass", "turns": 2, "limit": 4}),
                         {"status": "pass", "turns": 2, "limit": 4})
        self.assertIsNone(measure.score_tune({"status": "limit", "turns": 4, "limit": 4})["turns"])


def _batch(make_scores: dict, setup_id: str = "klein-base-4b") -> dict:
    return {"id": "bench-x", "at": "2026-12-08T00:00:00-06:00", "by": None,
            "machine": "testbox", "profile": "16gb", "fingerprint": "f",
            "seeds": [101], "setups": {setup_id: {"make": {"runs": [], "scores": make_scores}}}}


class ReportTests(unittest.TestCase):
    def test_fit_picks_the_smallest_profile_that_holds_the_peak(self):
        self.assertEqual(report_mod.fit_for(8000)["id"], "8gb")
        self.assertEqual(report_mod.fit_for(8730)["id"], "12gb")
        self.assertEqual(report_mod.fit_for(20000)["id"], "24gb")
        self.assertIsNone(report_mod.fit_for(30000)["id"])
        self.assertIsNone(report_mod.fit_for(None))

    def test_candidates(self):
        self.assertEqual(report_mod.candidate_for({"judged": 3, "accuracy": 0.0}), "Broken")
        self.assertEqual(report_mod.candidate_for({"judged": 3, "accuracy": 1.0}), "Working")
        self.assertIsNone(report_mod.candidate_for({"judged": 3, "accuracy": 0.5}))
        self.assertIsNone(report_mod.candidate_for({"judged": 0, "accuracy": None}))

    def test_rows_and_render(self):
        batch = _batch({"runs": 3, "judged": 3, "passed": 3, "accuracy": 1.0,
                        "median_seconds": 12.0, "peak_vram_mib": 8730})
        rows = report_mod.rows(batch)
        self.assertEqual(rows[0]["candidate"], "Working")
        self.assertEqual(rows[0]["fit"]["id"], "12gb")
        text = report_mod.render_text(batch)
        self.assertIn("klein-base-4b", text)
        self.assertIn("Mark candidate: Working.", text)

    def test_rows_of_no_batch_are_empty(self):
        self.assertEqual(report_mod.rows(None), [])


class StoreTests(unittest.TestCase):
    def test_round_trip_and_latest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "benchmarks.json"
            self.assertIsNone(store_mod.latest(store_mod.load(path)))
            store_mod.record(_batch({"runs": 0, "judged": 0, "passed": 0, "accuracy": None,
                                     "median_seconds": None, "peak_vram_mib": None}), path)
            doc = store_mod.load(path)
            self.assertEqual(store_mod.latest(doc)["id"], "bench-x")

    def test_a_bad_verdict_word_is_refused_at_the_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "benchmarks.json"
            batch = _batch({"runs": 1, "judged": 1, "passed": 0, "accuracy": 0.0,
                            "median_seconds": 1.0, "peak_vram_mib": 10})
            batch["setups"]["klein-base-4b"]["make"]["runs"] = [
                {"seed": 101, "verdict": "banana", "seconds": 1.0, "vram_mib": 10,
                 "measurements": {}, "problems": [], "notProven": [], "request": None,
                 "artifacts": []}]
            with self.assertRaises(ValueError):
                store_mod.record(batch, path)

    def test_a_corrupt_store_is_named_and_left_in_place(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "benchmarks.json"
            raw = "{not json"
            path.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                store_mod.load(path)
            self.assertIn("not a benchmark store", str(caught.exception))
            batch = _batch({"runs": 0, "judged": 0, "passed": 0, "accuracy": None,
                            "median_seconds": None, "peak_vram_mib": None})
            with self.assertRaises(ValueError):
                store_mod.record(batch, path)
            self.assertEqual(path.read_text(encoding="utf-8"), raw)
            self.assertFalse(path.with_suffix(".tmp").exists())
            path.write_text("[]\n", encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                store_mod.load(path)
            self.assertIn("not a benchmark store", str(caught.exception))
            self.assertEqual(path.read_text(encoding="utf-8"), "[]\n")

    def test_report_of_a_corrupt_store_exits_2(self):
        from depthdriver.bench.cli import cmd_bench

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "benchmarks.json"
            path.write_text("{", encoding="utf-8")
            args = SimpleNamespace(list_=False, report=True, seeds=None, tasks=None,
                                   setups=None, no_wait=True, wait=0)
            buf = io.StringIO()
            with mock.patch.dict(os.environ, {"DD_BENCH_FILE": str(path)}):
                with redirect_stdout(buf):
                    code = cmd_bench(args)
            self.assertEqual(code, 2)
            self.assertIn("not a benchmark store", buf.getvalue())
            self.assertEqual(path.read_text(encoding="utf-8"), "{")

    def test_the_run_path_prints_a_store_error_and_exits_2(self):
        from depthdriver.bench.cli import cmd_bench

        class _Up:
            def queue_depth(self):
                return 0

        args = SimpleNamespace(list_=False, report=False, seeds=None, tasks=None,
                               setups=["klein-base-4b"], no_wait=True, wait=0)
        buf = io.StringIO()
        with mock.patch("depthdriver.comfy.client.Client.from_host", return_value=_Up()), \
             mock.patch.object(runner, "run_batch", side_effect=ValueError(
                 "benchmarks.json: not a benchmark store (schema dd.benchmarks/1)")):
            with redirect_stdout(buf):
                code = cmd_bench(args)
        self.assertEqual(code, 2)
        self.assertIn("not a benchmark store", buf.getvalue())


class StyleLockTests(unittest.TestCase):
    def test_the_lock_lands_in_the_styled_game_only(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            styled = runner._scratch_game(base / "styled", styled=True)
            style = styled.style_for("item")
            self.assertIn("Hand-painted storybook look", style["prompt"])
            self.assertIn("#a33b2e", style.get("palette") or "")
            plain = runner._scratch_game(base / "plain")
            self.assertNotIn("Hand-painted storybook look", plain.style_for("item")["prompt"])

    def test_the_lock_edit_stays_inside_the_style_section(self):
        text = ('[style]\nprompt = "old"\nnegative = ""\n\n'
                '[style.types.item]\nmode = "extend"\nprompt = "keep me"\n')
        out = runner._write_style_lock(text)
        self.assertIn("keep me", out)
        self.assertIn(suite.STYLE_PALETTE[0], out)


class _FakeClient:
    def queue_depth(self):
        return 0

    def device_vram(self):
        return (16 * 1024 ** 3, 8 * 1024 ** 3)  # 8192 MiB used


def _fake_case_run(case, game, client, fixture_paths, out_root, cancelled=None, seed=None):
    folder = Path(out_root) / case.workflows[0]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "item-art_00001_.png"
    Image.new("RGB", (64, 64), (163, 59, 46)).save(out)
    verdict = {"verdict": "pass", "measurements": {"saturation": 0.5}, "problems": [],
               "notProven": [], "request": {"prompt": "fixed ask", "negative": None,
                                            "seed": seed, "size": [64, 64],
                                            "workflow": case.workflows[0], "models": [],
                                            "settings": {}}}
    return verdict, [out]


class RunnerTests(unittest.TestCase):
    def test_bench_calls_the_public_smoke_seam(self):
        """Bench must not name the smoke runner's private case run or
        VRAM poll (issue #971). The public names are the seam, and
        the case-run wrapper still honours a test replacement of the
        private function."""
        src = Path(runner.__file__).read_text(encoding="utf-8")
        self.assertNotIn("_run_workflow_case", src)
        self.assertNotIn("_VramPoll", src)
        self.assertIs(smoke_runner.VramPoll, smoke_runner._VramPoll)
        seen = {}

        def marker(*_args, **_kwargs):
            seen["hit"] = True
            return {"verdict": "fail"}, []

        original = smoke_runner._run_workflow_case
        smoke_runner._run_workflow_case = marker
        try:
            got = smoke_runner.run_workflow_case()
        finally:
            smoke_runner._run_workflow_case = original
        self.assertTrue(seen.get("hit"))
        self.assertEqual(got[0]["verdict"], "fail")

    def test_a_batch_records_scores_and_keeps_every_picture(self):
        original = smoke_runner._run_workflow_case
        smoke_runner._run_workflow_case = _fake_case_run
        try:
            with tempfile.TemporaryDirectory() as td:
                store_file = Path(td) / "benchmarks.json"
                batch = runner.run_batch(["klein-base-4b"], ("make", "style"), (101, 202),
                                         client=_FakeClient(), store_file=store_file,
                                         progress=lambda *a: None)
                doc = store_mod.load(store_file)
                self.assertEqual(store_mod.latest(doc)["id"], batch["id"])
                tasks = batch["setups"]["klein-base-4b"]
                for task in ("make", "style"):
                    self.assertEqual(len(tasks[task]["runs"]), 2)
                    scores = tasks[task]["scores"]
                    self.assertEqual(scores["accuracy"], 1.0)
                    self.assertEqual(scores["peak_vram_mib"], 8192)
                    self.assertEqual(scores["consistency"]["off_palette_worst"], 0.0)
                    for run in tasks[task]["runs"]:
                        self.assertEqual(run["request"]["seed"], run["seed"])
                        kept = Path(td) / run["artifacts"][0]["path"]
                        self.assertTrue(kept.is_file(), kept)
                self.assertEqual(tasks["style"]["scores"]["adherence"], 1.0)
        finally:
            smoke_runner._run_workflow_case = original

    def test_a_busy_queue_records_not_made_never_a_failure(self):
        # Issue #1341: a run the busy queue never let happen is recorded
        # as "error" — counted, never judged — so a fully blocked setup
        # earns no accuracy and no "Broken" mark candidate, while the
        # batch still counts as failed for the exit code.
        from depthdriver.bench.cli import batch_failed

        original_wait = smoke_runner.wait_for_idle
        smoke_runner.wait_for_idle = lambda client, wait_s, progress: False
        try:
            with tempfile.TemporaryDirectory() as td:
                store_file = Path(td) / "benchmarks.json"
                batch = runner.run_batch(["klein-base-4b"], ("make",), (101, 202),
                                         client=_FakeClient(), store_file=store_file,
                                         progress=lambda *a: None)
                entry = batch["setups"]["klein-base-4b"]["make"]
                for run in entry["runs"]:
                    self.assertEqual(run["verdict"], "error")
                    self.assertIn("not made", run["problems"][0])
                scores = entry["scores"]
                self.assertEqual(scores["runs"], 2)
                self.assertEqual(scores["judged"], 0)
                self.assertIsNone(scores["accuracy"])
                rows = report_mod.rows(batch)
                self.assertIsNone(rows[0]["candidate"])
                self.assertNotIn("Mark candidate", report_mod.render_text(batch))
                self.assertTrue(batch_failed(batch))
        finally:
            smoke_runner.wait_for_idle = original_wait

    def test_a_blocked_seed_does_not_poison_the_made_ones(self):
        original_wait = smoke_runner.wait_for_idle
        original_run = smoke_runner._run_workflow_case
        calls = {"n": 0}

        def flaky_wait(client, wait_s, progress):
            calls["n"] += 1
            return calls["n"] > 1

        smoke_runner.wait_for_idle = flaky_wait
        smoke_runner._run_workflow_case = _fake_case_run
        try:
            with tempfile.TemporaryDirectory() as td:
                batch = runner.run_batch(["klein-base-4b"], ("make",), (101, 202),
                                         client=_FakeClient(),
                                         store_file=Path(td) / "benchmarks.json",
                                         progress=lambda *a: None)
                entry = batch["setups"]["klein-base-4b"]["make"]
                self.assertEqual(entry["runs"][0]["verdict"], "error")
                self.assertEqual(entry["runs"][1]["verdict"], "pass")
                self.assertEqual(entry["scores"]["judged"], 1)
                self.assertEqual(entry["scores"]["accuracy"], 1.0)
                rows = report_mod.rows(batch)
                self.assertEqual(rows[0]["candidate"], "Working")
        finally:
            smoke_runner.wait_for_idle = original_wait
            smoke_runner._run_workflow_case = original_run

    def test_a_finished_batch_spools_bench_result_telemetry(self):
        # With telemetry on in the host file, the batch's scores spool as
        # bench_result reports beside it — no manual report needed. The
        # endpoint is a dead port: sending fails and keeps the spool,
        # which is exactly what the test reads.
        import os
        from unittest import mock

        from depthdriver import telemetry
        from depthdriver.config.host import load_host

        original = smoke_runner._run_workflow_case
        smoke_runner._run_workflow_case = _fake_case_run
        try:
            with tempfile.TemporaryDirectory() as td:
                host_file = Path(td) / "host.toml"
                host_file.write_text('[telemetry]\nenabled = true\nendpoint = "http://127.0.0.1:9"\n',
                                     encoding="utf-8")
                with mock.patch.dict(os.environ, {"DD_HOST_FILE": str(host_file)}):
                    batch = runner.run_batch(["klein-base-4b"], ("make",), (101,),
                                             client=_FakeClient(),
                                             store_file=Path(td) / "benchmarks.json",
                                             progress=lambda *a: None)
                    host = load_host()
                    bodies = [b for b in telemetry.pending(host) if b["event"] == "bench_result"]
                    # The kicked background flush (which fails against the
                    # dead endpoint and keeps the spool) must settle before
                    # the folder goes away, or it rewrites the spool into
                    # the folder being cleaned.
                    thread = telemetry._flush_thread
                    if thread is not None:
                        thread.join(timeout=5)
                self.assertEqual(len(bodies), 1)
                props = bodies[0]["props"]
                self.assertEqual(props["setup"], "klein-base-4b")
                self.assertEqual(props["task"], "make")
                self.assertEqual(props["seeds"], [101])
                self.assertEqual(props["fingerprint"], batch["fingerprint"])
                self.assertEqual(props["accuracy"], 1.0)
                self.assertEqual(props["peak_vram_mib"], 8192)
        finally:
            smoke_runner._run_workflow_case = original

    def test_an_unknown_setup_is_refused_in_plain_words(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(runner.BenchError):
                runner.run_batch(["no-such-setup"], ("make",), (101,),
                                 client=_FakeClient(),
                                 store_file=Path(td) / "benchmarks.json",
                                 progress=lambda *a: None)

    def test_an_excluded_setup_is_refused_with_its_reason(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(runner.BenchError) as caught:
                runner.run_batch(["hunyuan-2.1"], ("make",), (101,),
                                 client=_FakeClient(),
                                 store_file=Path(td) / "benchmarks.json",
                                 progress=lambda *a: None)
            self.assertIn("not benchmarked", str(caught.exception))


class StudioTests(unittest.TestCase):
    """The Benchmarks page's backend: the payload in real and practice
    mode, and the practice refusal to run a real batch."""

    def setUp(self):
        import os

        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("DD_BENCH_FILE")
        os.environ["DD_BENCH_FILE"] = str(Path(self._tmp.name) / "benchmarks.json")
        from depthdriver.config.load import load_game

        self.game = load_game(Path(__file__).parent.parent / "fixtures" / "minigame")

    def tearDown(self):
        import os

        if self._old is None:
            os.environ.pop("DD_BENCH_FILE", None)
        else:
            os.environ["DD_BENCH_FILE"] = self._old
        self._tmp.cleanup()

    def test_real_backend_with_an_empty_store(self):
        from depthdriver.studio.backend import Backend

        payload = Backend(self.game).bench()
        self.assertIsNone(payload["batch"])
        self.assertEqual(payload["rows"], [])
        self.assertTrue(any(s["id"] == "klein-base-4b" for s in payload["setups"]))
        self.assertFalse(payload["run"]["running"])

    def test_real_backend_attaches_kept_picture_state(self):
        from depthdriver.studio.backend import ApiError, Backend

        batch = _batch({"runs": 1, "judged": 1, "passed": 1, "accuracy": 1.0,
                        "median_seconds": 1.0, "peak_vram_mib": 8730})
        batch["setups"]["klein-base-4b"]["make"]["runs"] = [
            {"seed": 101, "verdict": "pass", "seconds": 1.0, "vram_mib": 8730,
             "measurements": {}, "problems": [], "notProven": [], "request": None,
             "artifacts": [{"name": "seed-101.png",
                            "path": "benchmark-artifacts/bench-x/klein-base-4b/make/seed-101.png"}]}]
        store_mod.record(batch)
        backend = Backend(self.game)
        payload = backend.bench()
        art = payload["batch"]["setups"]["klein-base-4b"]["make"]["runs"][0]["artifacts"][0]
        self.assertFalse(art["exists"])  # the file was never written: a note, not a break
        self.assertIn("/api/studio/bench-file?", art["url"])
        self.assertEqual(payload["rows"][0]["candidate"], "Working")
        with self.assertRaises(ApiError):
            backend.resolve_bench_file("bench-x", "klein-base-4b", "make", "seed-101.png")
        with self.assertRaises(ApiError):
            backend.resolve_bench_file("..", "klein-base-4b", "make", "seed-101.png")

    def test_setups_carry_the_pick_and_mark_for_the_smart_default(self):
        # §7.10's Run sheet starts from the smart default — the pick per
        # kind plus named challengers — and offers an "Unmarked" set:
        # both facts ride on the payload, from the Build page's sources
        # (#519). At most one setup per kind is the pick.
        from depthdriver.studio.backend import Backend

        payload = Backend(self.game).bench()
        picks = {}
        for s in payload["setups"]:
            self.assertIn("pick", s)
            self.assertIn(s["mark"], ("working", "broken", "untested"))
            if s["pick"]:
                self.assertNotIn(s["kind"], picks, "two picks for one kind")
                picks[s["kind"]] = s["id"]
        self.assertTrue(picks, "no setup is the pick for its kind")

    def test_practice_backend_shows_a_practice_batch_and_refuses_runs(self):
        from depthdriver.studio.backend import ApiError
        from depthdriver.studio.sim import SimBackend

        backend = SimBackend(self.game)
        payload = backend.bench()
        self.assertTrue(payload["simulated"])
        self.assertEqual(payload["batch"]["id"], "bench-practice")
        with self.assertRaises(ApiError):
            backend.bench_run({})
        with self.assertRaises(ApiError):
            backend.resolve_bench_file("bench-practice", "klein-base-4b", "make", "seed-101.png")

    def _finished_state(self, backend):
        import time

        state = backend._bench_state()
        for _ in range(200):
            if not state["running"]:
                return state
            time.sleep(0.025)
        self.fail("the batch thread did not finish")

    def _run_with(self, side_effect):
        from depthdriver.studio.backend import Backend

        backend = Backend(self.game)
        backend.comfy_client = object()  # run_batch is mocked; no client is used
        with mock.patch.object(runner, "run_batch", side_effect=side_effect):
            backend.bench_run({})
            return self._finished_state(backend)

    def test_bench_run_refuses_a_string_for_tasks(self):
        from depthdriver.studio.backend import ApiError, Backend

        backend = Backend(self.game)
        with self.assertRaises(ApiError) as caught:
            backend.bench_run({"tasks": "make"})
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("list", caught.exception.message)
        self.assertFalse(backend._bench_state()["running"])

    def test_bench_run_refuses_a_string_for_setups(self):
        from depthdriver.studio.backend import ApiError, Backend

        backend = Backend(self.game)
        with self.assertRaises(ApiError) as caught:
            backend.bench_run({"setups": "klein-base-4b"})
        self.assertEqual(caught.exception.status, 400)
        self.assertIn("list", caught.exception.message)
        self.assertFalse(backend._bench_state()["running"])

    def test_bench_run_refuses_non_string_names(self):
        from depthdriver.studio.backend import ApiError, Backend

        backend = Backend(self.game)
        with self.assertRaises(ApiError) as caught:
            backend.bench_run({"tasks": [7]})
        self.assertEqual(caught.exception.status, 400)

    def test_a_bench_error_shows_its_message_without_its_class_name(self):
        state = self._run_with(runner.BenchError("no setup named 'x'"))
        self.assertEqual(state["error"], "no setup named 'x'")

    def test_a_comfy_error_shows_its_message_without_its_class_name(self):
        from depthdriver.comfy.client import ComfyError

        state = self._run_with(ComfyError("ComfyUI is not answering at http://localhost:8188"))
        self.assertEqual(state["error"], "ComfyUI is not answering at http://localhost:8188")

    def test_an_unexpected_error_shows_a_designed_sentence_and_logs_the_trace(self):
        from depthdriver.studio.backend import Backend

        backend = Backend(self.game)
        backend.comfy_client = object()
        with mock.patch.object(runner, "run_batch", side_effect=KeyError("x")):
            with self.assertLogs("depthdriver.studio.benchmarks", level="ERROR"):
                backend.bench_run({})
                state = self._finished_state(backend)
        self.assertNotIn("KeyError", state["error"])
        self.assertNotIn("'x'", state["error"])
        self.assertIn("studio log", state["error"])


class SeedParseTests(unittest.TestCase):
    def test_repeated_seeds_are_refused(self):
        from depthdriver.bench.cli import _parse_seeds

        self.assertIsNone(_parse_seeds("7,7,7"))
        self.assertIsNone(_parse_seeds("101,202,101"))
        self.assertEqual(_parse_seeds("101,202"), (101, 202))
        self.assertEqual(_parse_seeds("7"), (7,))

    def test_a_duplicate_seed_batch_exits_2_before_any_client_is_built(self):
        # The refusal lands at parse time, the way a bad --tasks is
        # refused: no client, no run, no picture written or overwritten.
        from depthdriver.bench.cli import cmd_bench

        args = SimpleNamespace(list_=False, report=False, seeds="7,7", tasks=None,
                               setups=None, no_wait=True, wait=0)
        buf = io.StringIO()
        with mock.patch("depthdriver.comfy.client.Client.from_host") as from_host:
            with redirect_stdout(buf):
                code = cmd_bench(args)
        self.assertEqual(code, 2)
        self.assertIn("each seed once", buf.getvalue())
        from_host.assert_not_called()


class ExitTests(unittest.TestCase):
    def test_an_error_verdict_fails_the_batch(self):
        from depthdriver.bench.cli import batch_failed

        ok = {"setups": {"a": {"make": {"runs": [{"verdict": "pass"}]}}}}
        self.assertFalse(batch_failed(ok))
        crashed = {"setups": {"a": {"tune": {"runs": [{"verdict": "error"}]}}}}
        self.assertTrue(batch_failed(crashed))
        failed = {"setups": {"a": {"make": {"runs": [{"verdict": "fail"}]}}}}
        self.assertTrue(batch_failed(failed))
        mixed = {"setups": {"a": {"make": {"runs": [{"verdict": "pass"}]},
                                  "tune": {"runs": [{"verdict": "error"}]}}}}
        self.assertTrue(batch_failed(mixed))


class BenchmarksStoreSchema(unittest.TestCase):
    """#1410: the benchmarks store document, through the real
    validate() entry. The shared batch/run/task definitions are the
    sizes store's twins (parity pinned in test_schema_parity.py);
    benchmarks' own divergence — setups is required and holds task
    records — is pinned here."""

    TASK = {"runs": [{"verdict": "pass"}], "scores": {}}

    def doc(self, batch):
        return {"schema": "dd.benchmarks/1", "batches": [batch]}

    def batch(self, **over):
        batch = {"id": "b1", "at": "t", "fingerprint": "f", "seeds": [1],
                 "setups": {"s": {"look": self.TASK}}}
        batch.update(over)
        return batch

    def test_a_minimal_batch_is_accepted(self):
        self.assertEqual(validate_schema(self.doc(self.batch()), "benchmarks"), [])

    def test_an_unknown_verdict_is_refused(self):
        task = {"runs": [{"verdict": "great"}], "scores": {}}
        doc = self.doc(self.batch(setups={"s": {"look": task}}))
        self.assertTrue(validate_schema(doc, "benchmarks"))

    def test_a_batch_missing_fingerprint_is_refused(self):
        batch = self.batch()
        del batch["fingerprint"]
        self.assertTrue(validate_schema(self.doc(batch), "benchmarks"))

    def test_a_batch_without_setups_is_refused(self):
        batch = self.batch()
        del batch["setups"]
        self.assertTrue(validate_schema(self.doc(batch), "benchmarks"))


if __name__ == "__main__":
    unittest.main()
