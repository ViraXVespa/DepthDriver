"""The golden live runs, offline: the archive store, the timing bands,
the shape comparator (with planted drift), and the practice replay
itself — the check CI runs so a practice story that drifts from the
live one fails here, not on the reference PC. The replay runs the
SimBackend only; the live capture is the reference PC's act
(docs/GOLDEN.md)."""
from __future__ import annotations

import copy
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver.cli.main import main
from depthdriver.golden import runner as runner_mod
from depthdriver.golden import store as store_mod
from depthdriver.golden import suite


def _doc() -> dict:
    """A minimal valid archive document, shaped like a real capture."""
    shape = {"flow": "generate", "fingerprint": suite.fingerprint(),
             "request": {"action": "generate", "type": "item", "step": "art",
                         "args": {"count": 1}, "look": suite.LOOK,
                         "setup": "klein-base-4b"},
             "result": {"ok": True, "keys": ["added", "ok", "outs", "used"]},
             "used_keys": ["path", "seed", "settings"],
             "outputs": [{"kind": "still", "format": "png", "width": 256,
                          "height": 256, "seconds": None}],
             "seconds_band": "10 seconds to a minute", "notes": []}
    return {"schema": store_mod.SCHEMA,
            "captured": {"at": "2026-12-08T02:02:47-06:00", "by": None,
                         "machine": "TEST-PC", "profile": "16gb"},
            "flows": {"generate": shape}}


class StoreCase(unittest.TestCase):
    def test_record_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive.json"
            store_mod.record(_doc(), path)
            loaded = store_mod.load(path)
            self.assertEqual(loaded["flows"]["generate"]["result"]["ok"], True)
            self.assertEqual(loaded["captured"]["machine"], "TEST-PC")

    def test_load_missing_is_none_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(store_mod.load(Path(tmp) / "nope.json"))

    def test_malformed_doc_is_refused_at_the_write(self):
        bad = _doc()
        bad["flows"]["generate"]["result"] = {"keys": []}  # ok is required
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                store_mod.record(bad, Path(tmp) / "archive.json")


class BandCase(unittest.TestCase):
    def test_bands_are_wide_and_bounded(self):
        self.assertEqual(suite.band_for(0.5), "under 10 seconds")
        self.assertEqual(suite.band_for(9.99), "under 10 seconds")
        self.assertEqual(suite.band_for(10), "10 seconds to a minute")
        self.assertEqual(suite.band_for(59), "10 seconds to a minute")
        self.assertEqual(suite.band_for(60), "1 to 5 minutes")
        self.assertEqual(suite.band_for(300), "5 to 20 minutes")
        self.assertEqual(suite.band_for(1200), "20 minutes or more")
        self.assertIsNone(suite.band_for(None))


class CompareCase(unittest.TestCase):
    """Planted drift: every mutation of a matching shape must be named."""

    def setUp(self):
        self.golden = _doc()["flows"]["generate"]

    def test_identical_shapes_match(self):
        self.assertEqual(suite.compare_shape("generate", self.golden,
                                             copy.deepcopy(self.golden)), [])

    def test_simulated_marker_is_not_drift(self):
        replay = copy.deepcopy(self.golden)
        replay["result"]["keys"] = ["added", "ok", "outs", "simulated", "used"]
        self.assertEqual(suite.compare_shape("generate", self.golden, replay), [])

    def test_a_missing_result_key_is_named(self):
        replay = copy.deepcopy(self.golden)
        replay["result"]["keys"] = ["added", "ok", "used"]
        problems = suite.compare_shape("generate", self.golden, replay)
        self.assertTrue(any("missing keys" in p and "outs" in p for p in problems), problems)

    def test_an_extra_result_key_is_named(self):
        replay = copy.deepcopy(self.golden)
        replay["result"]["keys"] = ["added", "ok", "outs", "tuned", "used"]
        problems = suite.compare_shape("generate", self.golden, replay)
        self.assertTrue(any("does not" in p and "tuned" in p for p in problems), problems)

    def test_a_format_change_is_named(self):
        replay = copy.deepcopy(self.golden)
        replay["outputs"][0]["format"] = "jpg"
        problems = suite.compare_shape("generate", self.golden, replay)
        self.assertTrue(any("format differs" in p for p in problems), problems)

    def test_a_request_change_is_named(self):
        replay = copy.deepcopy(self.golden)
        replay["request"]["setup"] = "sdxl"
        problems = suite.compare_shape("generate", self.golden, replay)
        self.assertTrue(any("setup differs" in p for p in problems), problems)

    def test_a_film_length_change_is_named(self):
        golden = {"request": {}, "result": {"ok": True, "keys": ["ok"]},
                  "outputs": [{"kind": "clip", "format": "mp4", "width": 1152,
                               "height": 648, "seconds": 5.0}]}
        replay = copy.deepcopy(golden)
        replay["outputs"][0]["seconds"] = 1.0
        problems = suite.compare_shape("preview", golden, replay)
        self.assertTrue(any("length differs" in p for p in problems), problems)

    def test_an_unrecorded_golden_film_length_is_named(self):
        # #1345: a golden film whose probe failed at capture carries
        # seconds: None — the same None a still legitimately carries.
        # The comparison must name that, not skip the length check in
        # silence, whatever the practice run produced.
        golden = {"request": {}, "result": {"ok": True, "keys": ["ok"]},
                  "outputs": [{"kind": "clip", "format": "mp4", "width": None,
                               "height": None, "seconds": None}]}
        for replay_seconds in (5.0, None):
            replay = copy.deepcopy(golden)
            replay["outputs"][0]["seconds"] = replay_seconds
            problems = suite.compare_shape("preview", golden, replay)
            self.assertTrue(any("never" in p and "recorded" in p
                                and "length" in p for p in problems),
                            (replay_seconds, problems))

    def test_recorded_not_compared_facts_may_differ(self):
        replay = copy.deepcopy(self.golden)
        replay["outputs"][0]["width"] = 512   # the setup's size, not the flow's
        replay["outputs"][0]["height"] = 512
        replay["seconds_band"] = "under 10 seconds"  # a practice clock is theatrical
        replay["used_keys"] = ["path", "seed"]        # the diary is thinner in practice
        self.assertEqual(suite.compare_shape("generate", self.golden, replay), [])


class PreviewShapeCase(unittest.TestCase):
    """#1346: the preview flow owes a film. _preview_shape used to
    record zero outputs in silence when the run named no video or
    the named file was not on disk — and an output count of 0
    compares equal to 0 forever, so the archived preview could
    never fail on outputs again. Both silences are refusals now,
    each naming its own cause; a film that is on disk is recorded."""

    def _api(self, root: Path):
        from types import SimpleNamespace

        return SimpleNamespace(api=SimpleNamespace(
            b=SimpleNamespace(root=root)))

    def test_a_preview_that_names_no_video_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(runner_mod.GoldenError) as caught:
                runner_mod._preview_shape(self._api(Path(tmp)), {"ok": True}, 1.0)
        self.assertIn("named no video", str(caught.exception))

    def test_a_preview_whose_film_is_not_on_disk_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = {"ok": True, "video": "wip/preview.mp4"}
            with self.assertRaises(runner_mod.GoldenError) as caught:
                runner_mod._preview_shape(self._api(Path(tmp)), result, 1.0)
        self.assertIn("wip/preview.mp4", str(caught.exception))
        self.assertIn("not on disk", str(caught.exception))

    def test_a_preview_with_its_film_on_disk_records_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            film = Path(tmp) / "wip" / "preview.mp4"
            film.parent.mkdir(parents=True)
            film.write_bytes(b"not a real film; the shape records its presence")
            result = {"ok": True, "video": "wip/preview.mp4"}
            shape = runner_mod._preview_shape(self._api(Path(tmp)), result, 1.0)
        self.assertEqual(len(shape["outputs"]), 1)
        self.assertEqual(shape["outputs"][0]["kind"], "clip")


class CaptureCase(unittest.TestCase):
    """#1345: the capture refuses a film it could not probe — the one
    moment (reference PC, human watching) where the failure can be
    caught, instead of archiving a shape whose length comparison is
    silently disabled for the archive's whole life."""

    def _capture_with(self, preview_outputs):
        shapes = {"generate": _doc()["flows"]["generate"],
                  "preview": {"flow": "preview", "outputs": preview_outputs}}
        with mock.patch.object(runner_mod, "run_flows", return_value=shapes):
            with tempfile.TemporaryDirectory() as tmp:
                return runner_mod.run_capture(Path(tmp), host={})

    def test_capture_refuses_an_unprobeable_film(self):
        film = {"kind": "clip", "format": "mp4", "width": None,
                "height": None, "seconds": None}
        with self.assertRaises(runner_mod.GoldenError) as caught:
            self._capture_with([film])
        self.assertIn("could not be probed", str(caught.exception))
        self.assertIn("never compare film lengths", str(caught.exception))

    def test_capture_archives_a_probeable_film(self):
        film = {"kind": "clip", "format": "mp4", "width": 1152,
                "height": 648, "seconds": 5.0}
        doc = self._capture_with([film])
        self.assertEqual(doc["flows"]["preview"]["outputs"], [film])


class ArchiveCase(unittest.TestCase):
    def test_the_committed_archive_is_valid_and_current(self):
        doc = store_mod.load()
        self.assertIsNotNone(doc, "no golden archive is committed — capture one "
                                  "on the reference PC (docs/GOLDEN.md)")
        self.assertEqual(set(doc["flows"]), set(suite.FLOWS))
        for flow, shape in doc["flows"].items():
            self.assertEqual(shape["fingerprint"], suite.fingerprint(),
                             f"{flow}: the archive was captured against a different "
                             "flow definition — capture a fresh golden run")


class ReplayCase(unittest.TestCase):
    def test_practice_replay_matches_the_golden_archive(self):
        doc = store_mod.load()
        self.assertIsNotNone(doc, "no golden archive is committed — capture one "
                                  "on the reference PC (docs/GOLDEN.md)")
        with mock.patch.dict(os.environ, {"DD_SIM_DELAY": "0"}):
            with tempfile.TemporaryDirectory() as tmp:
                problems = runner_mod.run_check(Path(tmp), doc)
        self.assertEqual(problems, [],
                         "practice mode has drifted from the golden live runs:\n"
                         + "\n".join(problems))


def _archive(fingerprint: str | None = None) -> dict:
    """Both flows, with one fingerprint. None means the suite's current one."""
    doc = _doc()
    fp = suite.fingerprint() if fingerprint is None else fingerprint
    doc["flows"]["generate"]["fingerprint"] = fp
    preview = copy.deepcopy(doc["flows"]["generate"])
    preview["flow"] = "preview"
    preview["fingerprint"] = fp
    doc["flows"]["preview"] = preview
    return doc


def _run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


class RefusalCase(unittest.TestCase):
    """The two reasons run_check refuses to compare, without replaying."""

    def test_a_missing_flow_is_named_and_not_compared(self):
        doc = _doc()  # generate only; preview has no golden run
        replay = {"generate": copy.deepcopy(doc["flows"]["generate"]), "preview": {}}
        with mock.patch.object(runner_mod, "run_flows", return_value=replay):
            problems = runner_mod.run_check(Path("."), doc)
        self.assertEqual(problems, [
            "preview: the archive has no golden run for this flow — "
            "capture one (`dd golden --capture` on the reference PC)"])

    def test_a_stale_fingerprint_is_named_and_not_compared(self):
        doc = _archive("not-this-suite")
        with mock.patch.object(runner_mod, "run_flows", return_value={}) as replay:
            with mock.patch.object(suite, "compare_shape", return_value=["drift"]) as compared:
                problems = runner_mod.run_check(Path("."), doc)
        replay.assert_called_once()
        compared.assert_not_called()
        self.assertEqual(problems, [
            f"{flow}: the golden run was captured against a different "
            "flow definition — capture a fresh golden run "
            "(`dd golden --capture` on the reference PC)"
            for flow in suite.FLOWS])


class GoldenExitCase(unittest.TestCase):
    """cmd_golden's exit codes: 0 match, 1 drift, 2 cannot check."""

    def test_no_archive_exits_2(self):
        with mock.patch("depthdriver.golden.cli.store_mod.load", return_value=None):
            code, out = _run("golden", "--check")
        self.assertEqual(code, 2)
        self.assertIn("No golden archive has been committed yet", out)
        self.assertNotIn("Traceback", out)

    def test_a_broken_archive_exits_2(self):
        with mock.patch("depthdriver.golden.cli.store_mod.load",
                        side_effect=ValueError("archive.json could not be read")):
            code, out = _run("golden", "--check")
        self.assertEqual(code, 2)
        self.assertIn("golden: archive.json could not be read", out)

    def test_a_machine_that_cannot_run_the_flows_exits_2(self):
        doc = _archive()
        with mock.patch("depthdriver.golden.cli.store_mod.load", return_value=doc), \
             mock.patch.object(runner_mod, "run_flows",
                               side_effect=runner_mod.GoldenError("the machine cannot run the flows")):
            code, out = _run("golden", "--check")
        self.assertEqual(code, 2)
        self.assertIn("golden: the machine cannot run the flows", out)

    def test_drift_exits_1(self):
        doc = _archive("not-this-suite")
        with mock.patch("depthdriver.golden.cli.store_mod.load", return_value=doc), \
             mock.patch.object(runner_mod, "run_flows", return_value={}):
            code, out = _run("golden", "--check")
        self.assertEqual(code, 1)
        self.assertIn("different flow definition", out)
        self.assertIn("Golden check:", out)

    def test_a_match_exits_0(self):
        doc = _archive()
        replay = {flow: copy.deepcopy(shape) for flow, shape in doc["flows"].items()}
        with mock.patch("depthdriver.golden.cli.store_mod.load", return_value=doc), \
             mock.patch.object(runner_mod, "run_flows", return_value=replay):
            code, out = _run("golden", "--check")
        self.assertEqual(code, 0)
        self.assertIn("the practice replay matches the golden live runs", out)


if __name__ == "__main__":
    unittest.main()
