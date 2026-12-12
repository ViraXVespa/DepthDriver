"""Batch video ingest (issue #1082): a manifest, per-item state, resume.

The clip layer is faked the way test_video_ingest's unit classes fake it —
`info` returns known facts and `frames` writes one candidate — so the
batch's own behaviour (state, isolation, resume, overrides) is what is
under test, not ffmpeg.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver import video_ingest as vi
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.video_batch import (default_state_path, load_manifest,
                                     load_state, run_batch)
from depthdriver.video_ingest import list_videos, remove_video
from tests.helpers import GameCase


def _fake_info(_path):
    return {"w": 64, "h": 36, "fps": 30.0, "sec": 6.0, "codec": "h264",
            "audio": False}


def _fake_frames(_src, out, every=0.0, at=None, scale_w=0):
    dest = Path(out)
    dest.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), "red").save(dest / "frame-0000.png")
    return ["frame-0000.png"]


class BatchIngest(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.dir = self.root / "harvest"
        self.dir.mkdir()
        for name in ("one.mp4", "two.mp4", "three.mp4"):
            (self.dir / name).write_bytes(b"fake video bytes")
        self.patches = [mock.patch.object(vi._clip_edit, "info", _fake_info),
                        mock.patch.object(vi._clip_edit, "frames", _fake_frames)]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def _manifest(self, lines, name="manifest.jsonl"):
        path = self.dir / name
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_a_batch_lands_each_item_and_records_state(self):
        manifest = self._manifest([
            '{"file": "one.mp4", "id": "one"}',
            '{"file": "two.mp4", "id": "two", "url": "https://example.test/2"}',
        ])
        report = run_batch(self.game, manifest)
        self.assertEqual(report["landed"], ["one", "two"])
        self.assertEqual(report["failed"], [])
        self.assertEqual([v["id"] for v in list_videos(self.game)], ["one", "two"])
        standing = load_state(default_state_path(manifest))
        self.assertEqual(standing["one.mp4"]["status"], "done")
        self.assertEqual(standing["one.mp4"]["frames"], 1)
        rec = json.loads((self.root / "depthdriver" / "sources" / "video"
                          / "two" / "record.json").read_text())
        self.assertEqual(rec["provenance"]["url"], "https://example.test/2")

    def test_one_bad_file_never_stops_the_batch(self):
        manifest = self._manifest([
            '{"file": "one.mp4", "id": "one"}',
            '{"file": "missing.mp4", "id": "gone"}',
            '{"file": "two.mp4", "id": "two"}',
        ])
        report = run_batch(self.game, manifest)
        self.assertEqual(report["landed"], ["one", "two"])
        self.assertEqual(len(report["failed"]), 1)
        self.assertEqual(report["failed"][0]["file"], "missing.mp4")
        self.assertIn("no file", report["failed"][0]["problem"])
        standing = load_state(default_state_path(manifest))
        self.assertEqual(standing["missing.mp4"]["status"], "failed")

    def test_resume_skips_landed_and_retries_failed(self):
        manifest = self._manifest([
            '{"file": "one.mp4", "id": "one"}',
            '{"file": "three.mp4", "id": "three"}',
        ])
        first = run_batch(self.game, manifest)
        self.assertEqual(first["landed"], ["one", "three"])
        second = run_batch(self.game, manifest)
        self.assertEqual(second["landed"], [])
        self.assertEqual(second["skipped"], ["one", "three"])
        # A failed item is retried on the next run, attempts climbing.
        bad = self._manifest(['{"file": "missing.mp4", "id": "gone"}'], "bad.jsonl")
        run_batch(self.game, bad)
        run_batch(self.game, bad)
        rows = [json.loads(l) for l in
                default_state_path(bad).read_text().splitlines() if l.strip()]
        self.assertEqual([r["attempts"] for r in rows], [1, 2])

    def test_a_landed_item_whose_record_was_removed_is_ingested_again(self):
        manifest = self._manifest(['{"file": "one.mp4", "id": "one"}'])
        run_batch(self.game, manifest)
        remove_video(self.game, "one")
        report = run_batch(self.game, manifest)
        self.assertEqual(report["landed"], ["one"])
        self.assertEqual(report["skipped"], [])

    def test_per_item_controls_override_the_batch(self):
        manifest = self._manifest([
            '{"file": "one.mp4", "id": "one", "interval": 2.0}',
            '{"file": "two.mp4", "id": "two"}',
        ])
        run_batch(self.game, manifest, interval=9.0)
        one = json.loads((self.root / "depthdriver" / "sources" / "video"
                          / "one" / "record.json").read_text())
        two = json.loads((self.root / "depthdriver" / "sources" / "video"
                          / "two" / "record.json").read_text())
        self.assertEqual(one["extraction"]["interval"], 2.0)
        self.assertEqual(two["extraction"]["interval"], 9.0)

    def test_a_malformed_manifest_refuses_before_any_ingest(self):
        manifest = self._manifest([
            '{"file": "one.mp4", "id": "one"}',
            '{"file": "two.mp4", "bogus": 1}',
        ])
        with self.assertRaises(ValueError) as ctx:
            load_manifest(manifest)
        self.assertIn("line 2", str(ctx.exception))
        with self.assertRaises(ValueError):
            run_batch(self.game, manifest)
        self.assertEqual(list_videos(self.game), [])

    def test_the_cli_runs_a_batch_and_reports(self):
        manifest = self._manifest(['{"file": "one.mp4", "id": "one"}'])
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(["video", "ingest-batch", "--game", str(self.root),
                       str(manifest)])
        self.assertEqual(rc, 0)
        self.assertIn("ingested one", out.getvalue())
        self.assertIn("batch: 1 ingested, 0 skipped, 0 failed", out.getvalue())


if __name__ == "__main__":
    unittest.main()
