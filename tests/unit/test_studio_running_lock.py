"""Two overlapping studio starts cannot both proceed (issue #1862).

No model is downloaded and no benchmark or fill generation runs. The
first start is held inside the stretch that used to sit between the
check and the flag, and the second start must be refused there.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from depthdriver.config.load import load_game
from depthdriver.setup import core as setup_core
from depthdriver.studio.backend import ApiError, Backend
from tests.helpers import cleanup, fresh_game, template_game


def _join(test, threads):
    for thread in threads:
        thread.join(5)
        test.assertFalse(thread.is_alive(), "a start did not finish")


class DownloadLock(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.backend = Backend(load_game(self.root))
        self.models = Path(tempfile.mkdtemp(prefix="dd-hw-lock-"))
        self.backend._hw_models_dir = lambda: self.models  # type: ignore[method-assign]

    def tearDown(self):
        cleanup(self.root)
        shutil.rmtree(self.models, ignore_errors=True)

    def test_overlapping_downloads_one_starts(self):
        entered = threading.Event()
        release = threading.Event()
        proceeded = []
        results = []
        errors = []

        def slow_plan(wanted, models_dir):
            # The page rebuild after a start plans every setup. Only the
            # download's own plan is the start this test is watching.
            if list(wanted) != ["klein-base-4b"]:
                return []
            proceeded.append("plan")
            if len(proceeded) == 1:
                entered.set()
                release.wait(5)
            return []

        def first():
            try:
                self.backend.hardware_download({"setups": ["klein-base-4b"]})
                results.append("started")
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)

        def second():
            try:
                self.backend.hardware_download({"setups": ["klein-base-4b"]})
                results.append("started")
            except ApiError as exc:
                results.append(exc.status)
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)
            finally:
                release.set()

        with mock.patch.object(setup_core, "plan_files", slow_plan):
            workers = [threading.Thread(target=first), threading.Thread(target=second)]
            workers[0].start()
            self.assertTrue(entered.wait(5), "the first download never reached planning")
            workers[1].start()
            _join(self, workers)
            self._wait_until_idle()
        self.assertEqual(errors, [])
        self.assertEqual(proceeded, ["plan"])
        self.assertEqual(results.count("started"), 1)
        self.assertIn(409, results)
        self.assertFalse(self.backend._hw_download_state()["running"])

    def test_a_planning_failure_gives_the_flag_back(self):
        def boom(wanted, models_dir):
            raise OSError("the plan could not be read")

        with mock.patch.object(setup_core, "plan_files", boom):
            with self.assertRaises(OSError):
                self.backend.hardware_download({"setups": ["klein-base-4b"]})
            self.assertFalse(self.backend._hw_download_state()["running"])
            with self.assertRaises(OSError):
                self.backend.hardware_download({"setups": ["klein-base-4b"]})
        self.assertFalse(self.backend._hw_download_state()["running"])

    def _wait_until_idle(self):
        for _ in range(200):
            if not self.backend._hw_download_state()["running"]:
                return
            threading.Event().wait(0.01)
        self.fail("the download thread did not finish")


class BenchmarkLock(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("DD_BENCH_FILE")
        os.environ["DD_BENCH_FILE"] = str(Path(self._tmp.name) / "benchmarks.json")
        self.game = load_game(Path(__file__).parent.parent / "fixtures" / "minigame")
        self.backend = Backend(self.game)
        self.backend.comfy_client = object()

    def tearDown(self):
        if self._old is None:
            os.environ.pop("DD_BENCH_FILE", None)
        else:
            os.environ["DD_BENCH_FILE"] = self._old
        self._tmp.cleanup()

    def test_overlapping_batches_one_starts(self):
        from depthdriver.bench import runner as bench_runner
        from depthdriver.bench import suite as bench_suite

        entered = threading.Event()
        release = threading.Event()
        proceeded = []
        results = []
        errors = []
        real = bench_suite.TASKS

        class Gate(tuple):
            def __contains__(self, item):
                proceeded.append(item)
                if len(proceeded) == 1:
                    entered.set()
                    release.wait(5)
                return item in real

        def first():
            try:
                self.backend.bench_run({"tasks": ["make"], "setups": []})
                results.append("started")
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)

        def second():
            try:
                self.backend.bench_run({"tasks": ["make"], "setups": []})
                results.append("started")
            except ApiError as exc:
                results.append(exc.status)
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)
            finally:
                release.set()

        with mock.patch.object(bench_suite, "TASKS", Gate(real)), \
                mock.patch.object(bench_runner, "run_batch", return_value={"id": "batch-lock"}):
            workers = [threading.Thread(target=first), threading.Thread(target=second)]
            workers[0].start()
            self.assertTrue(entered.wait(5), "the first batch never reached its task check")
            workers[1].start()
            _join(self, workers)
            self._wait_until_idle()
        self.assertEqual(errors, [])
        self.assertEqual(proceeded, ["make"])
        self.assertEqual(results.count("started"), 1)
        self.assertIn(409, results)
        self.assertFalse(self.backend._bench_state()["running"])

    def _wait_until_idle(self):
        for _ in range(200):
            if not self.backend._bench_state()["running"]:
                return
            threading.Event().wait(0.01)
        self.fail("the batch thread did not finish")


class FillLock(unittest.TestCase):
    def setUp(self):
        self.root = template_game("RunningLock")
        self.game = load_game(self.root)
        from depthdriver.studio.sim import SimBackend

        self.backend = SimBackend(self.game)
        self.backend.store.create("character", "Hero", "hero")
        self.backend.store.create("character", "Other", "other")

    def tearDown(self):
        cleanup(self.root)

    def test_overlapping_fills_for_one_subject_one_starts(self):
        from depthdriver.studio import ref_fills as studio_fills

        entered = threading.Event()
        release = threading.Event()
        proceeded = []
        results = []
        errors = []

        class Slow(dict):
            def get(self, key, default=None):
                if key == "only":
                    proceeded.append(key)
                    if len(proceeded) == 1:
                        entered.set()
                        release.wait(5)
                return dict.get(self, key, default)

        def first():
            try:
                studio_fills.start_fill_run(self.backend, "hero", Slow({"only": ["identity/side"]}))
                results.append("started")
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)

        def second():
            try:
                studio_fills.start_fill_run(self.backend, "hero", {"only": ["identity/side"]})
                results.append("started")
            except ApiError as exc:
                results.append(exc.status)
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)
            finally:
                release.set()

        with mock.patch("depthdriver.drivers.ref_fill.run_fills", return_value={"errors": []}):
            workers = [threading.Thread(target=first), threading.Thread(target=second)]
            workers[0].start()
            self.assertTrue(entered.wait(5), "the first fill never reached its options")
            workers[1].start()
            _join(self, workers)
            self._wait_until_idle("hero")
        self.assertEqual(errors, [])
        self.assertEqual(proceeded, ["only"])
        self.assertEqual(results.count("started"), 1)
        self.assertIn(409, results)
        self.assertFalse(studio_fills.run_state(self.backend, "hero")["running"])

    def test_fills_for_two_subjects_both_start(self):
        from depthdriver.studio import ref_fills as studio_fills

        barrier = threading.Barrier(2)
        results = []
        errors = []

        class Slow(dict):
            def get(self, key, default=None):
                if key == "only":
                    barrier.wait(5)
                return dict.get(self, key, default)

        def run(subject_id):
            try:
                studio_fills.start_fill_run(self.backend, subject_id, Slow())
                results.append(subject_id)
            except Exception as exc:  # noqa: BLE001 — the test records it
                errors.append(exc)

        with mock.patch("depthdriver.drivers.ref_fill.run_fills", return_value={"errors": []}):
            workers = [threading.Thread(target=run, args=("hero",)),
                       threading.Thread(target=run, args=("other",))]
            for worker in workers:
                worker.start()
            _join(self, workers)
            self._wait_until_idle("hero")
            self._wait_until_idle("other")
        self.assertEqual(errors, [])
        self.assertCountEqual(results, ["hero", "other"])

    def _wait_until_idle(self, subject_id):
        from depthdriver.studio import ref_fills as studio_fills

        for _ in range(200):
            if not studio_fills.run_state(self.backend, subject_id)["running"]:
                return
            threading.Event().wait(0.01)
        self.fail(f"the fill run for {subject_id} did not finish")


if __name__ == "__main__":
    unittest.main()
