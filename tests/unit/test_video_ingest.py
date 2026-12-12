"""Video ingest (issue #1012): a video becomes citable source material.

The clips are made here with ffmpeg's own colour sources — three solid
segments (red, blue, green, two seconds each) — so the extraction controls
have known changes at known times: nothing changes inside a segment, and the
whole picture changes at t=2 and t=4.
"""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver import clip
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.video_ingest import (citation, format_time, frame_at,
                                      ingest_video, list_videos, load_video,
                                      parse_citation, parse_time, remove_video)
from tests.helpers import MINIGAME, cleanup, fresh_game

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def _png(path: Path, colour="red") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), colour).save(path)


class CandidateStaging(unittest.TestCase):
    """Candidate frames are staged beside the kept frames, not on the system
    temp disk (issue #1045)."""

    def test_candidates_are_staged_in_the_destination_directory(self):
        from depthdriver import video_ingest as vi
        recorded = {}
        real = vi.tempfile.TemporaryDirectory

        def wrapped(*args, **kwargs):
            recorded["dir"] = kwargs.get("dir")
            recorded["prefix"] = kwargs.get("prefix")
            return real(*args, **kwargs)

        def fake_info(_path):
            return {"sec": 6.0}

        def fake_frames(_src, out, every=0.0, at=None, scale_w=0):
            dest = Path(out)
            self.assertEqual(dest.parent, Path(recorded["dir"]))
            _png(dest / "frame-0000.png")
            return ["frame-0000.png"]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(vi.tempfile, "TemporaryDirectory", wrapped), \
                mock.patch.object(vi._clip_edit, "info", fake_info), \
                mock.patch.object(vi._clip_edit, "frames", fake_frames):
            rows = vi.extract_frames(Path("appeal.mp4"), Path(d),
                                     interval=2.0, diff_threshold=None, sample_step=1.0)
            self.assertEqual(list(Path(d).glob("dd-video-candidates-*")), [])
        self.assertEqual(Path(recorded["dir"]), Path(d))
        self.assertEqual(recorded["prefix"], "dd-video-candidates-")
        self.assertEqual(rows[0]["why"], "first")


class ShortClipSampling(unittest.TestCase):
    """A clip shorter than the sample step is readable; extraction keeps its
    opening frame instead of reporting that the file produced nothing (#1046)."""

    def test_shorter_than_the_step_keeps_the_opening_frame(self):
        from depthdriver import video_ingest as vi
        calls = {}

        def fake_info(_path):
            return {"sec": 0.19}

        def fake_frames(_src, out, every=0.0, at=None, scale_w=0):
            calls["every"] = every
            calls["at"] = list(at) if at is not None else None
            _png(Path(out) / "frame-0000.png")
            return ["frame-0000.png"]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(vi._clip_edit, "info", fake_info), \
                mock.patch.object(vi._clip_edit, "frames", fake_frames):
            rows = vi.extract_frames(Path("blink.mp4"), Path(d),
                                     interval=2.0, diff_threshold=None, sample_step=1.0)
            kept = Path(d) / "frame-0001.png"
            self.assertTrue(kept.is_file())
        self.assertEqual(calls["at"], [0.0])
        self.assertEqual(calls["every"], 0.0)
        self.assertEqual([(r["t"], r["why"]) for r in rows], [(0.0, "first")])

    def test_a_longer_clip_still_samples_on_the_step(self):
        from depthdriver import video_ingest as vi
        calls = {}

        def fake_info(_path):
            return {"sec": 6.0}

        def fake_frames(_src, out, every=0.0, at=None, scale_w=0):
            calls["every"] = every
            calls["at"] = at
            _png(Path(out) / "frame-0000.png", "red")
            _png(Path(out) / "frame-0001.png", "blue")
            return ["frame-0000.png", "frame-0001.png"]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(vi._clip_edit, "info", fake_info), \
                mock.patch.object(vi._clip_edit, "frames", fake_frames):
            rows = vi.extract_frames(Path("appeal.mp4"), Path(d),
                                     interval=1.0, diff_threshold=None, sample_step=1.0)
        self.assertEqual(calls["every"], 1.0)
        self.assertIsNone(calls["at"])
        self.assertEqual([r["t"] for r in rows], [0.0, 1.0])
        self.assertEqual([r["why"] for r in rows], ["first", "interval"])

    def test_an_unreadable_duration_keeps_the_ordinary_path(self):
        from depthdriver.clip import ClipError
        from depthdriver import video_ingest as vi

        def fake_info(_path):
            raise ClipError("no duration")

        def fake_frames(_src, out, every=0.0, at=None, scale_w=0):
            self.assertEqual(every, 1.0)
            self.assertIsNone(at)
            _png(Path(out) / "frame-0000.png")
            return ["frame-0000.png"]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(vi._clip_edit, "info", fake_info), \
                mock.patch.object(vi._clip_edit, "frames", fake_frames):
            rows = vi.extract_frames(Path("mystery.mp4"), Path(d),
                                     interval=2.0, diff_threshold=None, sample_step=1.0)
        self.assertEqual(rows[0]["why"], "first")


class FrameNameOrder(unittest.TestCase):
    """ffmpeg's %04d names widen, and a string sort would play frame 10000
    before frame 9999 (issue #1256)."""

    def test_names_past_four_digits_stay_in_time_order(self):
        from depthdriver import video_ingest as vi

        def fake_info(_path):
            return {"sec": 12000.0}

        def fake_frames(_src, out, every=0.0, at=None, scale_w=0):
            _png(Path(out) / "frame-9999.png", "red")
            _png(Path(out) / "frame-10000.png", "blue")
            _png(Path(out) / "frame-10001.png", "green")
            return ["frame-10000.png", "frame-9999.png", "frame-10001.png"]

        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(vi._clip_edit, "info", fake_info), \
                mock.patch.object(vi._clip_edit, "frames", fake_frames):
            rows = vi.extract_frames(Path("long.mp4"), Path(d),
                                     interval=0.5, diff_threshold=None, sample_step=1.0)
            self.assertEqual([r["t"] for r in rows], [0.0, 1.0, 2.0])
            expect = {"frame-0001.png": (255, 0, 0), "frame-0002.png": (0, 0, 255),
                      "frame-0003.png": (0, 128, 0)}
            for name, colour in expect.items():
                with Image.open(Path(d) / name) as im:
                    self.assertEqual(im.getpixel((0, 0)), colour)


def make_segments(path: Path, segments=("red", "blue", "green"), sec=2) -> Path:
    args = []
    for colour in segments:
        args += ["-f", "lavfi", "-i", f"color=c={colour}:size=160x90:rate=12:duration={sec}"]
    streams = "".join(f"[{i}]" for i in range(len(segments)))
    args += ["-filter_complex", f"{streams}concat=n={len(segments)}:v=1:a=0",
             "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)]
    clip.run(args)
    return path


@needs_ffmpeg
class VideoIngest(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_segments(self.root / "appeal.mp4")

    def tearDown(self):
        cleanup(self.root)

    def test_interval_floor_only(self):
        rec = ingest_video(self.game, self.src, video_id="appeal",
                           interval=2.0, diff_threshold=None, sample_step=0.5)
        times = [f["t"] for f in rec["frames"]]
        self.assertEqual(times, [0.0, 2.0, 4.0])
        self.assertEqual([f["why"] for f in rec["frames"]],
                         ["first", "interval", "interval"])
        for row in rec["frames"]:
            self.assertTrue((self.root / "depthdriver" / "sources" / "video"
                             / "appeal" / "frames" / row["file"]).is_file())
        self.assertTrue((self.root / "depthdriver" / "sources" / "video"
                         / "appeal" / "video.mp4").is_file())

    def test_diff_trigger_only(self):
        rec = ingest_video(self.game, self.src, video_id="appeal",
                           interval=0, diff_threshold=0.1, sample_step=0.5)
        times = [f["t"] for f in rec["frames"]]
        self.assertEqual(times, [0.0, 2.0, 4.0])
        self.assertEqual([f["why"] for f in rec["frames"]], ["first", "diff", "diff"])
        self.assertTrue(all(f["diff"] is None or f["diff"] >= 0.1
                            for f in rec["frames"][1:]))

    def test_controls_compose_diff_fires_between_ticks(self):
        # A 3s floor alone would take 0 and 3 (inside the blue segment); the
        # diff trigger must catch the cuts at 2 and 4 between the ticks.
        rec = ingest_video(self.game, self.src, video_id="appeal",
                           interval=3.0, diff_threshold=0.1, sample_step=0.5)
        times = [f["t"] for f in rec["frames"]]
        self.assertIn(2.0, times)
        self.assertIn(4.0, times)

    def test_a_failed_extraction_leaves_nothing_behind(self):
        # Issue #1260: the copy is made before extraction, so a failed
        # extraction used to leave the copied video and partial frames
        # in a record-less folder no surface names. The failure still
        # propagates; the folder does not survive it, and the same id
        # ingests cleanly on retry.
        from depthdriver import video_ingest as vi
        folder = (self.root / "depthdriver" / "sources" / "video" / "appeal")
        with mock.patch.object(vi, "extract_frames",
                               side_effect=RuntimeError("produced no frames")):
            with self.assertRaises(RuntimeError):
                ingest_video(self.game, self.src, video_id="appeal")
        self.assertFalse(folder.exists())
        self.assertEqual(list_videos(self.game), [])
        rec = ingest_video(self.game, self.src, video_id="appeal",
                           interval=2.0, diff_threshold=None, sample_step=0.5)
        self.assertEqual(rec["id"], "appeal")

    def test_a_failed_ingest_keeps_a_source_that_lived_in_the_folder(self):
        # The no-copy path: the source already sits at the stored
        # path, so cleanup removes only the frames this attempt
        # extracted — never the caller's own file.
        from depthdriver import video_ingest as vi
        folder = (self.root / "depthdriver" / "sources" / "video" / "appeal")
        folder.mkdir(parents=True)
        inside = folder / "video.mp4"
        inside.write_bytes(self.src.read_bytes())
        with mock.patch.object(vi, "extract_frames",
                               side_effect=RuntimeError("produced no frames")):
            with self.assertRaises(RuntimeError):
                ingest_video(self.game, inside, video_id="appeal")
        self.assertTrue(inside.is_file())
        self.assertFalse((folder / "frames").exists())

    def test_both_controls_off_is_refused(self):
        with self.assertRaises(ValueError):
            ingest_video(self.game, self.src, video_id="appeal",
                         interval=0, diff_threshold=None)

    def test_provenance_and_duplicate_refusal(self):
        rec = ingest_video(self.game, self.src, video_id="appeal",
                           url="https://example.invalid/post/1", post_id="42",
                           date="2026-12-10", interval=2.0, diff_threshold=None)
        self.assertEqual(rec["provenance"]["url"], "https://example.invalid/post/1")
        self.assertEqual(rec["provenance"]["post_id"], "42")
        self.assertEqual(rec["provenance"]["file"], "appeal.mp4")
        self.assertEqual(rec["transcript"]["provider"], None)
        self.assertIn("not been run", rec["transcript"]["problem"])
        with self.assertRaises(ValueError):
            ingest_video(self.game, self.src, video_id="appeal")

    def test_list_load_frame_remove(self):
        ingest_video(self.game, self.src, video_id="appeal",
                     interval=2.0, diff_threshold=None, sample_step=0.5)
        rows = list_videos(self.game)
        self.assertEqual([r["id"] for r in rows], ["appeal"])
        self.assertEqual(rows[0]["frames"], 3)
        self.assertFalse(rows[0]["has_transcript"])
        row = frame_at(self.game, "appeal", "00:02")
        self.assertEqual(row["t"], 2.0)
        self.assertEqual(row["citation"], "appeal@00:02")
        near = frame_at(self.game, "appeal", 3.4)
        self.assertEqual(near["t"], 4.0)  # nearest extraction, its own time stated
        self.assertEqual(load_video(self.game, "appeal")["id"], "appeal")
        remove_video(self.game, "appeal")
        self.assertEqual(list_videos(self.game), [])
        with self.assertRaises(ValueError):
            load_video(self.game, "appeal")

    def test_cli_round_trip(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["video", "ingest", "--game", str(self.root),
                         str(self.src), "--id", "appeal", "--interval", "2",
                         "--no-diff", "--sample-step", "0.5"])
        self.assertEqual(code, 0)
        self.assertIn("appeal@00:02", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["video", "frame", "--game", str(self.root),
                         "appeal@00:02", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["t"], 2.0)

    def test_a_sub_second_file_ingests_at_the_default_step(self):
        from depthdriver.clip import edit as clip_edit
        short = self.root / "blink.mp4"
        clip.run(["-f", "lavfi", "-i", "color=c=navy:size=160x90:rate=30:duration=0.19",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", str(short)])
        probed = clip_edit.info(short)["sec"]
        self.assertLess(probed, 1.0, probed)
        rec = ingest_video(self.game, short, video_id="blink")
        self.assertEqual(len(rec["frames"]), 1)
        self.assertEqual(rec["frames"][0]["t"], 0.0)
        self.assertEqual(rec["frames"][0]["why"], "first")
        self.assertTrue((self.root / "depthdriver" / "sources" / "video"
                         / "blink" / "frames" / rec["frames"][0]["file"]).is_file())


def make_talking(path: Path, sec=4) -> Path:
    """A clip with an audio track (a tone — the fixture providers do the talking)."""
    clip.run(["-f", "lavfi", "-i", f"color=c=red:size=160x90:rate=12:duration={sec}",
              "-f", "lavfi", "-i", f"sine=frequency=440:duration={sec}",
              "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path)])
    return path


@needs_ffmpeg
class VideoTranscribe(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_talking(self.root / "appeal.mp4")
        ingest_video(self.game, self.src, video_id="appeal",
                     interval=2.0, diff_threshold=None, sample_step=0.5)

    def tearDown(self):
        cleanup(self.root)

    def test_fixture_provider_segments_land_on_the_record(self):
        from depthdriver.video_transcribe import FixtureTranscriber, transcribe_video
        rec = transcribe_video(self.game, "appeal", transcriber=FixtureTranscriber(
            [{"start": 2.0, "end": 3.5, "text": "the hats are gone"},
             {"start": 0.5, "end": 2.0, "text": "hear me out"}]))
        self.assertEqual(rec["transcript"]["provider"], "fixture")
        self.assertEqual([s["text"] for s in rec["transcript"]["segments"]],
                         ["hear me out", "the hats are gone"])  # time order
        self.assertIsNone(rec["transcript"]["problem"])
        self.assertTrue(list_videos(self.game)[0]["has_transcript"])
        self.assertEqual(load_video(self.game, "appeal")["transcript"]["provider"], "fixture")

    def test_command_provider_is_a_real_boundary(self):
        import sys
        from depthdriver.video_transcribe import CommandTranscriber, transcribe_video
        script = self.root / "fake_whisper.py"
        script.write_text(
            "import json, sys\n"
            "json.dump([{'start': 0, 'end': 1.5, 'text': 'from the command'}], open(sys.argv[2], 'w'))\n")
        rec = transcribe_video(self.game, "appeal", transcriber=CommandTranscriber(
            f"{sys.executable} {script} {{audio}} {{out}}"))
        self.assertEqual(rec["transcript"]["provider"], "command")
        self.assertEqual(rec["transcript"]["segments"][0]["text"], "from the command")

    def test_no_provider_configured_says_so(self):
        from unittest import mock
        from depthdriver.video_transcribe import transcribe_video
        with mock.patch("depthdriver.video_transcribe.load_host", return_value={}):
            rec = transcribe_video(self.game, "appeal")
        self.assertIsNone(rec["transcript"]["provider"])
        self.assertIn("[whisper]", rec["transcript"]["problem"])

    def test_no_audio_track_says_so(self):
        from depthdriver.video_transcribe import FixtureTranscriber, transcribe_video
        silent = make_segments(self.root / "silent.mp4", segments=("red",), sec=2)
        ingest_video(self.game, silent, video_id="silent",
                     interval=2.0, diff_threshold=None)
        rec = transcribe_video(self.game, "silent",
                               transcriber=FixtureTranscriber([{"start": 0, "end": 1, "text": "x"}]))
        self.assertIn("no audio track", rec["transcript"]["problem"])


@needs_ffmpeg
class VideoMcp(unittest.TestCase):
    """The read-back through the MCP server — the way agents drive DD."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_segments(self.root / "appeal.mp4")
        ingest_video(self.game, self.src, video_id="appeal",
                     interval=2.0, diff_threshold=None, sample_step=0.5)

    def tearDown(self):
        cleanup(self.root)

    def call(self, name, args=None, write=False):
        from depthdriver.mcp.server import serve
        from depthdriver.studio.backend import Backend
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": name, "arguments": args or {}}}
        out = io.StringIO()
        serve(Backend(self.game), write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        if row["result"].get("isError"):
            return {"isError": True, "text": row["result"]["content"][0]["text"]}
        return json.loads(row["result"]["content"][0]["text"])

    def test_sources_source_frame(self):
        rows = self.call("video_sources")
        self.assertEqual([r["id"] for r in rows["videos"]], ["appeal"])
        rec = self.call("video_source", {"id": "appeal"})
        self.assertEqual(len(rec["frames"]), 3)
        frame = self.call("video_frame", {"id": "appeal", "at": "00:02"})
        self.assertEqual(frame["citation"], "appeal@00:02")
        self.assertTrue(Path(frame["path"]).is_file())

    def test_ingest_tool_needs_write_and_lands(self):
        refused = self.call("video_ingest", {"file": str(self.src), "id": "second"})
        self.assertTrue(refused.get("isError"))
        done = self.call("video_ingest", {"file": str(self.src), "id": "second",
                                          "interval": 2.0, "diff": None}, write=True)
        self.assertEqual(done["id"], "second")
        self.assertEqual(done["frames"], 3)


@needs_ffmpeg
class VideoScreenText(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_segments(self.root / "appeal.mp4")
        ingest_video(self.game, self.src, video_id="appeal",
                     interval=2.0, diff_threshold=None, sample_step=0.5)

    def tearDown(self):
        cleanup(self.root)

    def test_fixture_reader_entries_carry_citations(self):
        from depthdriver.video_text import FixtureTextReader, read_screen_text
        rec = read_screen_text(self.game, "appeal", reader=FixtureTextReader(
            {"frame-0002.png": "HATS ARE GONE"}))
        st = rec["screen_text"]
        self.assertEqual(st["provider"], "fixture")
        self.assertEqual(st["frames_read"], 3)
        self.assertEqual(st["entries"], [{"n": 2, "t": 2.0, "citation": "appeal@00:02",
                                          "text": "HATS ARE GONE"}])
        self.assertTrue(list_videos(self.game)[0]["has_screen_text"])

    def test_no_tesseract_says_so(self):
        from unittest import mock
        from depthdriver.video_text import read_screen_text
        with mock.patch("depthdriver.video_text.ocr.have_tesseract", return_value=False):
            rec = read_screen_text(self.game, "appeal")
        self.assertIsNone(rec["screen_text"]["provider"])
        self.assertIn("Tesseract", rec["screen_text"]["problem"])
        self.assertEqual(rec["screen_text"]["entries"], [])


class Times(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(parse_time("01:23"), 83.0)
        self.assertEqual(parse_time("1:02:03.5"), 3723.5)
        self.assertEqual(parse_time(12), 12.0)
        self.assertEqual(format_time(83.0), "01:23")
        self.assertEqual(format_time(83.5), "01:23.5")
        self.assertEqual(format_time(3723.5), "1:02:03.5")
        self.assertEqual(format_time(83.94), "01:23.9")
        self.assertEqual(format_time(83.97), "01:24")
        self.assertEqual(format_time(59.96), "01:00")
        self.assertEqual(format_time(3599.96), "1:00:00")
        self.assertEqual(parse_time(format_time(83.97)), 84.0)
        self.assertEqual(parse_citation("appeal@01:23"), ("appeal", 83.0))
        self.assertEqual(citation("appeal", 83.0), "appeal@01:23")
        with self.assertRaises(ValueError):
            parse_time("soon")
        with self.assertRaises(ValueError):
            parse_citation("appeal")

    def test_an_id_without_a_time_names_the_citation_shape(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["video", "frame", "--game", str(MINIGAME), "appeal"])
        self.assertEqual(code, 1)
        text = out.getvalue()
        self.assertIn("video-id@MM:SS", text)
        self.assertNotIn("--at", text)
        self.assertIn("appeal", text)


class TornRecord(unittest.TestCase):
    """A torn record.json is named in plain words and does not hide the
    other videos (issue #1257)."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def _write(self, video_id, text):
        from depthdriver.video_ingest import record_path
        path = record_path(self.game, video_id)
        path.parent.mkdir(parents=True)
        path.write_text(text, encoding="utf-8")

    def _good(self):
        self._write("appeal", json.dumps({
            "id": "appeal", "name": "Appeal",
            "video": {"sec": 4}, "frames": [{}, {}],
            "provenance": {"url": ""},
            "transcript": {"provider": None},
            "screen_text": {"provider": None},
        }))

    def test_a_torn_record_is_named_and_the_rest_still_list(self):
        self._good()
        self._write("torn", "{")
        self._write("blank", "null")
        rows = {r["id"]: r for r in list_videos(self.game)}
        self.assertEqual(set(rows), {"appeal", "blank", "torn"})
        self.assertEqual(rows["appeal"]["frames"], 2)
        self.assertNotIn("problem", rows["appeal"])
        for bad in ("torn", "blank"):
            self.assertIn("could not be read", rows[bad]["problem"])
            self.assertIn("record.json", rows[bad]["problem"])
        with self.assertRaises(ValueError) as caught:
            load_video(self.game, "torn")
        self.assertIn("could not be read", str(caught.exception))
        self.assertIn("record.json", str(caught.exception))
        with self.assertRaises(ValueError) as missing:
            load_video(self.game, "nope")
        self.assertIn("appeal", str(missing.exception))

    def test_the_list_command_names_a_torn_record_and_keeps_the_others(self):
        self._good()
        self._write("torn", "{")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["video", "list", "--game", str(self.root)])
        self.assertEqual(code, 0)
        text = out.getvalue()
        self.assertIn("appeal — Appeal", text)
        self.assertIn("could not be read", text)

    def test_save_replaces_the_record_whole(self):
        from depthdriver.video_ingest import _save, record_path
        record = {
            "id": "appeal", "name": "Appeal",
            "video": {"sec": 4}, "frames": [],
            "provenance": {}, "transcript": {"provider": None},
            "screen_text": {"provider": None},
        }
        _save(self.game, record)
        folder = record_path(self.game, "appeal").parent
        self.assertEqual(list(folder.glob("*.tmp")), [])
        self.assertEqual(load_video(self.game, "appeal")["name"], "Appeal")
        record["name"] = "Renamed"
        _save(self.game, record)
        self.assertEqual(load_video(self.game, "appeal")["name"], "Renamed")
        self.assertEqual(list(folder.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
