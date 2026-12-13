"""The size suite (Q34): the pairs configuration, the asks and the cases
built from them, the finish and the draw-size measures, the store, the
decision-table report, and one batch run end to end with the case runner
faked — the benchmark suite's test pattern. No model runs.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml
from PIL import Image

from depthdriver.config.schema import validate as validate_schema
from depthdriver.sizes import measure, report as report_mod, runner, store as store_mod, suite
from depthdriver.smoke import runner as smoke_runner


class PairsTests(unittest.TestCase):
    def test_the_shipped_pairs_are_the_recorded_candidates(self):
        pairs = suite.load_pairs()
        self.assertEqual([(p.draw, p.make) for p in pairs], [(128, 256), (512, 1024)])
        self.assertEqual([p.name for p in pairs], ["128/256", "512/1024"])

    def test_adding_a_pair_is_one_line(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "sizes.yaml"
            doc = yaml.safe_load(suite.CONFIG_FILE.read_text(encoding="utf-8"))
            doc["pairs"].append({"draw": 64, "make": 128})
            cfg.write_text(yaml.safe_dump(doc), encoding="utf-8")
            pairs = suite.load_pairs(cfg)
            self.assertEqual(len(pairs), 3)
            self.assertEqual(pairs[-1].name, "64/128")

    def test_a_pair_without_both_sizes_is_refused(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "sizes.yaml"
            cfg.write_text("pairs:\n  - {draw: 128}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                suite.load_pairs(cfg)

    def test_pair_lookup_by_written_name(self):
        pairs = suite.load_pairs()
        self.assertEqual(suite.pair_by_name(pairs, "512/1024").make, 1024)
        self.assertIsNone(suite.pair_by_name(pairs, "999/999"))


class SuiteTests(unittest.TestCase):
    def test_the_asks_are_the_manual_packs_three_pictures(self):
        self.assertEqual(suite.ASK_IDS, ("figure", "item", "tile"))
        item = suite.ask_by_id("item")
        from depthdriver.smoke import cases as cases_mod

        self.assertEqual(item.prompt, cases_mod.STILL_PROMPT)  # the canonical still, verbatim
        tile = suite.ask_by_id("tile")
        self.assertEqual(tile.prompt, cases_mod.TILE_PROMPT)
        self.assertEqual(tile.judge, "tile")

    def test_case_for_sets_the_make_size_and_drops_references(self):
        derived = suite.derived_cases()
        pair = suite.Pair(128, 256)
        case = suite.case_for(suite.ask_by_id("item"), "klein-base-4b", pair, derived)
        self.assertEqual(case.run["size"], (256, 256))
        self.assertEqual(case.run["pictures"], [])
        self.assertEqual(case.run["prompt"], suite.ask_by_id("item").prompt)
        tile = suite.case_for(suite.ask_by_id("tile"), "tile-seamless", pair, derived)
        self.assertEqual(tile.run["size"], (256, 256))
        self.assertEqual(tile.judge, "tile")

    def test_the_fingerprint_moves_when_a_pair_is_added(self):
        setups = {"still": "klein-base-4b", "tile": "tile-seamless"}
        base = suite.fingerprint(suite.load_pairs(), suite.ASKS, setups, suite.SEEDS)
        more = suite.fingerprint(suite.load_pairs() + [suite.Pair(64, 128)],
                                 suite.ASKS, setups, suite.SEEDS)
        self.assertNotEqual(base, more)


class MeasureTests(unittest.TestCase):
    def _picture(self, folder: Path, name: str, size: int = 64) -> Path:
        im = Image.new("RGB", (size, size), (0, 0, 0))
        for x in range(size // 2, size):
            for y in range(size):
                im.putpixel((x, y), (255, 255, 255))
        path = folder / name
        im.save(path)
        return path

    def test_finish_brings_the_picture_to_draw_size(self):
        with tempfile.TemporaryDirectory() as td:
            made = self._picture(Path(td), "made.png", 64)
            out = measure.finish(made, 16, Path(td) / "draw.png")
            self.assertIsNotNone(out)
            with Image.open(out) as im:
                self.assertEqual(im.size, (16, 16))

    def test_finish_of_an_undecodable_picture_is_none(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.png"
            bad.write_text("not a picture", encoding="utf-8")
            self.assertIsNone(measure.finish(bad, 16, Path(td) / "draw.png"))

    def test_draw_quality_reads_a_kept_contrast(self):
        with tempfile.TemporaryDirectory() as td:
            made = self._picture(Path(td), "made.png", 64)
            finished = measure.finish(made, 16, Path(td) / "draw.png")
            q = measure.draw_quality(made, finished)
            self.assertGreater(q["contrast_kept"], 0.9)  # a hard edge survives a box average
            self.assertGreater(q["draw_detail"], 0)
            self.assertIsNotNone(q["draw_contrast"])

    def test_the_seam_is_scored_at_draw_size(self):
        with tempfile.TemporaryDirectory() as td:
            made = self._picture(Path(td), "made.png", 64)  # black left, white right: the wrap jumps
            finished = measure.finish(made, 32, Path(td) / "draw.png")
            seam = measure.seam_at_draw(finished)
            self.assertEqual(seam["verdict"], "seam")
            solid = Image.new("RGB", (32, 32), (90, 140, 60))
            solid_path = Path(td) / "solid.png"
            solid.save(solid_path)
            self.assertEqual(measure.seam_at_draw(solid_path)["verdict"], "ok")

    def test_score_ask_aggregates(self):
        runs = [{"verdict": "pass", "seconds": 2.0, "vram_mib": 8000,
                 "draw_quality": {"contrast_kept": 0.7, "draw_contrast": 40.0,
                                  "draw_detail": 5.0, "colour_kept": 0.9},
                 "seam": {"worst": 1.2, "verdict": "ok"}},
                {"verdict": "pass", "seconds": 4.0, "vram_mib": 9000,
                 "draw_quality": {"contrast_kept": 0.8, "draw_contrast": 50.0,
                                  "draw_detail": 7.0, "colour_kept": 1.0},
                 "seam": {"worst": 2.9, "verdict": "seam"}}]
        scores = measure.score_ask(runs)
        self.assertEqual(scores["accuracy"], 1.0)
        self.assertEqual(scores["peak_vram_mib"], 9000)
        self.assertEqual(scores["draw_quality"]["contrast_kept"], 0.75)
        self.assertEqual(scores["seam"]["worst"], 2.9)  # the worst run is the headline


class StoreTests(unittest.TestCase):
    def _batch(self) -> dict:
        return {"id": "sizes-test", "at": "2026-12-08T00:00:00-06:00", "by": None,
                "machine": "testbox", "profile": "16gb", "fingerprint": "abc123",
                "seeds": [101], "pairs": [{"draw": 128, "make": 256}],
                "setups": {"still": "klein-base-4b", "tile": "tile-seamless"},
                "results": {"128-256": {"item": {"runs": [
                    {"seed": 101, "verdict": "pass", "seconds": 1.0, "vram_mib": 8000,
                     "measurements": {}, "problems": [], "notProven": [], "request": None,
                     "draw_quality": {"contrast_kept": 0.7}, "seam": None, "artifacts": []}],
                    "scores": {"accuracy": 1.0}}}}}

    def test_round_trip_and_latest(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sizes.json"
            store_mod.record(self._batch(), path)
            doc = store_mod.load(path)
            self.assertEqual(store_mod.latest(doc)["id"], "sizes-test")

    def test_a_bad_verdict_word_is_refused_at_the_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sizes.json"
            batch = self._batch()
            batch["results"]["128-256"]["item"]["runs"][0]["verdict"] = "maybe"
            with self.assertRaises(ValueError):
                store_mod.record(batch, path)

    def test_a_corrupt_store_is_named_and_left_in_place(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sizes.json"
            raw = "{not json"
            path.write_text(raw, encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                store_mod.load(path)
            self.assertIn("not a size store", str(caught.exception))
            with self.assertRaises(ValueError):
                store_mod.record(self._batch(), path)
            self.assertEqual(path.read_text(encoding="utf-8"), raw)
            self.assertFalse(path.with_suffix(".tmp").exists())
            path.write_text("[]\n", encoding="utf-8")
            with self.assertRaises(ValueError) as caught:
                store_mod.load(path)
            self.assertIn("not a size store", str(caught.exception))
            self.assertEqual(path.read_text(encoding="utf-8"), "[]\n")

    def test_report_of_a_corrupt_store_exits_2(self):
        import io
        import os
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest import mock

        from depthdriver.sizes.cli import cmd_sizes

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "sizes.json"
            path.write_text("{", encoding="utf-8")
            args = SimpleNamespace(list_=False, report=True, seeds=None, asks=None,
                                   pairs=None, no_wait=True, wait=0)
            buf = io.StringIO()
            with mock.patch.dict(os.environ, {"DD_SIZES_FILE": str(path)}):
                with redirect_stdout(buf):
                    code = cmd_sizes(args)
            self.assertEqual(code, 2)
            self.assertIn("not a size store", buf.getvalue())
            self.assertEqual(path.read_text(encoding="utf-8"), "{")

    def test_the_run_path_prints_a_store_error_and_exits_2(self):
        import io
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        from unittest import mock

        from depthdriver.sizes.cli import cmd_sizes

        class _Up:
            def queue_depth(self):
                return 0

        args = SimpleNamespace(list_=False, report=False, seeds=None, asks=None,
                               pairs=None, no_wait=True, wait=0)
        buf = io.StringIO()
        with mock.patch("depthdriver.comfy.client.Client.from_host", return_value=_Up()), \
             mock.patch.object(runner, "run_batch", side_effect=ValueError(
                 "sizes.json: not a size store (schema dd.sizes/1)")):
            with redirect_stdout(buf):
                code = cmd_sizes(args)
        self.assertEqual(code, 2)
        self.assertIn("not a size store", buf.getvalue())


class ReportTests(unittest.TestCase):
    def _batch(self, fail_pair: str | None = None) -> dict:
        def task(verdict: str, contrast: float, detail: float, seam_worst=None) -> dict:
            scores = {"accuracy": 1.0 if verdict == "pass" else 0.0,
                      "median_seconds": 3.0, "peak_vram_mib": 9000,
                      "draw_quality": {"contrast_kept": 0.7, "draw_contrast": contrast,
                                       "draw_detail": detail, "colour_kept": 0.95}}
            if seam_worst is not None:
                scores["seam"] = {"worst": seam_worst, "median": seam_worst}
            return {"runs": [{"seed": 101, "verdict": verdict, "seconds": 3.0,
                              "vram_mib": 9000, "measurements": {},
                              "problems": ["the judge said no"] if verdict != "pass" else [],
                              "notProven": [], "request": None, "draw_quality": {},
                              "seam": None, "artifacts": []}],
                    "scores": scores}

        results = {}
        for pid, contrast, detail in (("128-256", 40.0, 5.0), ("512-1024", 85.0, 11.0)):
            verdict = "fail" if fail_pair == pid else "pass"
            results[pid] = {"figure": task(verdict, contrast, detail),
                            "item": task("pass", contrast, detail),
                            "tile": task("pass", contrast, detail, seam_worst=1.2)}
        return {"id": "sizes-x", "at": "2026-12-08T01:00:00-06:00", "by": None,
                "machine": "testbox", "profile": "16gb", "fingerprint": "abc",
                "seeds": [101, 202, 303],
                "pairs": [{"draw": 128, "make": 256}, {"draw": 512, "make": 1024}],
                "setups": {"still": "klein-base-4b", "tile": "tile-seamless"},
                "results": results}

    def test_no_batch_yet_is_a_plain_message(self):
        self.assertIn("No size batch", report_mod.render_text(None))

    def test_failures_come_first_and_the_defaults_do_not_move(self):
        text = report_mod.render_text(self._batch(fail_pair="128-256"))
        self.assertLess(text.index("Failures first"), text.index("Draw-size quality"))
        self.assertIn("the judge said no", text)
        self.assertIn("cannot be the default until that is understood", text)
        self.assertIn("defaults in DepthDriver stay 128/256", text)

    def test_a_clean_batch_says_so(self):
        text = report_mod.render_text(self._batch())
        self.assertIn("No run failed at either pair", text)
        self.assertIn("Seam at draw size", text)

    def test_a_run_that_was_not_made_is_not_a_failure(self):
        batch = self._batch()
        run = batch["results"]["128-256"]["figure"]["runs"][0]
        run["verdict"] = "error"
        run["problems"] = ["ComfyUI stayed busy; the run was not made"]
        table = report_mod.rows(batch)
        self.assertEqual(table["failures"], [])
        self.assertEqual(len(table["not_made"]), 1)
        text = report_mod.render_text(batch)
        self.assertIn("Not made", text)
        self.assertIn("ComfyUI stayed busy; the run was not made", text)
        self.assertIn("Runs were not made at 128/256", text)
        self.assertNotIn("cannot be the default", text)

    def test_reversed_pairs_are_compared_by_size(self):
        batch = self._batch()
        batch["pairs"] = [{"draw": 512, "make": 1024}, {"draw": 128, "make": 256}]
        for pid, seconds in (("128-256", 2.0), ("512-1024", 9.0)):
            for ask in batch["results"][pid].values():
                ask["scores"]["median_seconds"] = seconds
        text = report_mod.render_text(batch)
        self.assertIn("the 512/1024 picture carries contrast 85.0 and detail 11.0, "
                      "against 40.0 and 5.0 for 128/256", text)
        self.assertIn("2.0 s at 128/256 and 9.0 s at 512/1024", text)

    def test_two_failures_among_three_pairs_are_named(self):
        batch = self._batch()
        batch["pairs"] = [{"draw": 512, "make": 1024},
                          {"draw": 256, "make": 512},
                          {"draw": 128, "make": 256}]
        middle = self._batch()["results"]["128-256"]
        batch["results"]["256-512"] = middle
        batch["results"]["128-256"]["figure"]["runs"][0]["verdict"] = "fail"
        batch["results"]["512-1024"]["figure"]["runs"][0]["verdict"] = "fail"
        text = report_mod.render_text(batch)
        self.assertIn("Runs failed at 128/256, 512/1024", text)
        self.assertNotIn("both pairs", text)


class _FakeClient:
    def queue_depth(self):
        return 0

    def device_vram(self):
        return (16 * 1024 ** 3, 8 * 1024 ** 3)  # 8192 MiB used


def _fake_case_run(case, game, client, fixture_paths, out_root, cancelled=None, seed=None):
    folder = Path(out_root) / case.workflows[0]
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "art_00001_.png"
    im = Image.new("RGB", (64, 64), (0, 0, 0))
    for x in range(32, 64):
        for y in range(64):
            im.putpixel((x, y), (255, 255, 255))
    im.save(out)
    verdict = {"verdict": "pass", "measurements": {"saturation": 0.5}, "problems": [],
               "notProven": [], "request": {"prompt": "fixed ask", "negative": None,
                                            "seed": seed, "size": list(case.run["size"]),
                                            "workflow": case.workflows[0], "models": [],
                                            "settings": {}}}
    return verdict, [out]


class RunnerTests(unittest.TestCase):
    def test_a_batch_records_scores_and_keeps_both_pictures(self):
        original = smoke_runner._run_workflow_case
        smoke_runner._run_workflow_case = _fake_case_run
        try:
            with tempfile.TemporaryDirectory() as td:
                store_file = Path(td) / "sizes.json"
                batch = runner.run_batch(["128/256"], ["item", "tile"], (101,),
                                         client=_FakeClient(), store_file=store_file,
                                         progress=lambda *a: None)
                doc = store_mod.load(store_file)
                self.assertEqual(store_mod.latest(doc)["id"], batch["id"])
                entry = batch["results"]["128-256"]
                for ask_id in ("item", "tile"):
                    run = entry[ask_id]["runs"][0]
                    self.assertEqual(run["verdict"], "pass")
                    self.assertEqual(run["vram_mib"], 8192)
                    self.assertIsNotNone(run["draw_quality"]["contrast_kept"])
                    roles = {a["role"] for a in run["artifacts"]}
                    self.assertEqual(roles, {"made", "finished"})
                    for ref in run["artifacts"]:
                        self.assertTrue((Path(td) / ref["path"]).is_file(), ref["path"])
                self.assertIn("seam", entry["tile"]["scores"])
                self.assertEqual(batch["pairs"], [{"draw": 128, "make": 256}])
        finally:
            smoke_runner._run_workflow_case = original

    def test_a_busy_queue_records_not_made_never_a_failure(self):
        original_wait = smoke_runner.wait_for_idle
        smoke_runner.wait_for_idle = lambda client, wait_s, progress: False
        try:
            with tempfile.TemporaryDirectory() as td:
                store_file = Path(td) / "sizes.json"
                batch = runner.run_batch(["128/256"], ["item"], (101,),
                                         client=_FakeClient(), store_file=store_file,
                                         progress=lambda *a: None)
                entry = batch["results"]["128-256"]["item"]
                run = entry["runs"][0]
                self.assertEqual(run["verdict"], "error")
                self.assertIn("not made", run["problems"][0])
                self.assertEqual(entry["scores"]["judged"], 0)
                self.assertIsNone(entry["scores"]["accuracy"])
                table = report_mod.rows(batch)
                self.assertEqual(table["failures"], [])
                self.assertEqual(len(table["not_made"]), 1)
        finally:
            smoke_runner.wait_for_idle = original_wait

    def test_a_blocked_pair_does_not_poison_the_decision_table(self):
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
                batch = runner.run_batch(["128/256", "512/1024"], ["item"], (101,),
                                         client=_FakeClient(),
                                         store_file=Path(td) / "sizes.json",
                                         progress=lambda *a: None)
                blocked = batch["results"]["128-256"]["item"]
                made = batch["results"]["512-1024"]["item"]
                self.assertEqual(blocked["runs"][0]["verdict"], "error")
                self.assertEqual(made["runs"][0]["verdict"], "pass")
                self.assertEqual(made["scores"]["accuracy"], 1.0)
                text = report_mod.render_text(batch)
                self.assertNotIn("cannot be the default", text)
                self.assertIn("Runs were not made at 128/256", text)
        finally:
            smoke_runner.wait_for_idle = original_wait
            smoke_runner._run_workflow_case = original_run

    def test_an_unknown_pair_is_refused_in_plain_words(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(runner.SizesError) as caught:
                runner.run_batch(["999/999"], None, (101,), client=_FakeClient(),
                                 store_file=Path(td) / "sizes.json",
                                 progress=lambda *a: None)
            self.assertIn("128/256", str(caught.exception))

    def test_an_unknown_ask_is_refused_in_plain_words(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(runner.SizesError):
                runner.run_batch(None, ["portrait"], (101,), client=_FakeClient(),
                                 store_file=Path(td) / "sizes.json",
                                 progress=lambda *a: None)


class SizesStoreSchema(unittest.TestCase):
    """#1410: the sizes store document, through the real validate()
    entry. The shared batch/run/task definitions are the benchmarks
    store's twins (parity pinned in test_schema_parity.py); sizes'
    own divergences — task records under results beside pairs, and
    setups a name map that is not required — are pinned here."""

    TASK = {"runs": [{"verdict": "pass"}], "scores": {}}

    def doc(self, batch):
        return {"schema": "dd.sizes/1", "batches": [batch]}

    def batch(self, **over):
        batch = {"id": "b1", "at": "t", "fingerprint": "f", "seeds": [1],
                 "pairs": [{"draw": 1, "make": 2}],
                 "results": {"s": {"look": self.TASK}},
                 "setups": {"look": "s"}}
        batch.update(over)
        return batch

    def test_a_minimal_batch_is_accepted(self):
        self.assertEqual(validate_schema(self.doc(self.batch()), "sizes"), [])

    def test_an_unknown_verdict_is_refused(self):
        task = {"runs": [{"verdict": "great"}], "scores": {}}
        doc = self.doc(self.batch(results={"s": {"look": task}}))
        self.assertTrue(validate_schema(doc, "sizes"))

    def test_a_batch_missing_fingerprint_is_refused(self):
        batch = self.batch()
        del batch["fingerprint"]
        self.assertTrue(validate_schema(self.doc(batch), "sizes"))

    def test_a_batch_without_setups_is_accepted(self):
        batch = self.batch()
        del batch["setups"]
        self.assertEqual(validate_schema(self.doc(batch), "sizes"), [])

    def test_a_batch_without_pairs_is_refused(self):
        batch = self.batch()
        del batch["pairs"]
        self.assertTrue(validate_schema(self.doc(batch), "sizes"))


if __name__ == "__main__":
    unittest.main()
