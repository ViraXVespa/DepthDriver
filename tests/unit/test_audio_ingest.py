"""Audio ingest (issue #1586, voice slice 1): audio becomes citable
source material, measured as it lands.

The fixtures are made here with ffmpeg's own sources: tone bursts with a
known silence between them (so the silence map has a known answer), and a
steady tone loudness-normalised to a known target with ffmpeg's two-pass
loudnorm (so the loudness read has a known answer).
"""
import io
import json
import re
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from depthdriver import clip
from depthdriver.audio_ingest import (citation, ingest_audio, list_audios,
                                      load_audio, parse_citation, remove_audio,
                                      span_at, validate_record)
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from tests.helpers import cleanup, fresh_game

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def make_bursts(path: Path) -> Path:
    """Six seconds: a 2s tone, 1.5s of silence, a 2.5s tone."""
    args = []
    for dur, src in ((2, "sine=frequency=440:sample_rate=48000"),
                     (1.5, "anullsrc=channel_layout=stereo:sample_rate=48000"),
                     (2.5, "sine=frequency=880:sample_rate=48000")):
        args += ["-t", str(dur), "-f", "lavfi", "-i", src]
    args += ["-filter_complex", "[0][1][2]concat=n=3:v=0:a=1,volume=0.25[out]",
             "-map", "[out]", "-ac", "2", str(path)]
    clip.run(args)
    return path


def make_loud_fixture(path: Path, target_i=-16.0) -> Path:
    """A steady tone whose integrated loudness is the target, by
    loudnorm's own two passes (measure, then apply the measured values)."""
    raw = path.with_name("raw-" + path.name)
    clip.run(["-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=6",
              "-ac", "1", str(raw)])
    p = subprocess.run([clip.ffmpeg_path(), "-hide_banner", "-nostats", "-i", str(raw),
                        "-af", f"loudnorm=I={target_i}:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    block = re.search(r"\{\s*\"input_i\".*?\}", p.stderr, re.S)
    measured = json.loads(block.group(0))
    apply = (f"loudnorm=I={target_i}:TP=-1.5:LRA=11"
             f":measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
             f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
             f":offset={measured['target_offset']}:linear=true")
    clip.run(["-i", str(raw), "-af", apply, "-ar", "48000", str(path)])
    raw.unlink()
    return path


def independent_lufs(path: Path) -> float:
    """ffmpeg's integrated loudness of a file, read here — not through
    the module under test."""
    p = subprocess.run([clip.ffmpeg_path(), "-hide_banner", "-nostats", "-i", str(path),
                        "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    summary = p.stderr[p.stderr.rfind("Summary:"):]
    return float(re.search(r"I:\s*(-?[\d.]+) LUFS", summary).group(1))


@needs_ffmpeg
class AudioIngest(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_bursts(self.root / "audition.wav")

    def tearDown(self):
        cleanup(self.root)

    def audio_folder(self, audio_id):
        return self.root / "depthdriver" / "sources" / "audio" / audio_id

    def test_record_facts_and_measures(self):
        rec = ingest_audio(self.game, self.src, audio_id="audition",
                           subject="someone", kind="take",
                           url="https://example.invalid/post/1")
        self.assertEqual(rec["schema"], "dd.audio/1")
        self.assertEqual(validate_record(rec), [])
        self.assertEqual(rec["provenance"]["file"], "audition.wav")
        self.assertEqual(rec["provenance"]["url"], "https://example.invalid/post/1")
        self.assertEqual(rec["audio"]["rate"], 48000)
        self.assertEqual(rec["audio"]["channels"], 2)
        self.assertAlmostEqual(rec["audio"]["sec"], 6.0, delta=0.1)
        self.assertTrue((self.audio_folder("audition") / "audio.wav").is_file())
        m = rec["measures"]
        self.assertIsNone(m["problem"])
        self.assertAlmostEqual(m["integrated_lufs"], independent_lufs(self.src), delta=0.5)
        self.assertLess(m["true_peak_dbtp"], 0)
        self.assertIsNotNone(m["lra_lu"])
        self.assertIn("ebur128", m["provenance"]["by"])
        self.assertTrue(m["provenance"]["ffmpeg"].startswith("ffmpeg version"))
        # The known layout: one silence span over the gap, speech either side.
        self.assertEqual(len(m["silence"]), 1)
        self.assertAlmostEqual(m["silence"][0]["start"], 2.0, delta=0.35)
        self.assertAlmostEqual(m["silence"][0]["end"], 3.5, delta=0.35)
        self.assertEqual(len(m["speech"]), 2)
        self.assertAlmostEqual(m["speech"][0]["start"], 0.0, delta=0.35)
        self.assertAlmostEqual(m["speech"][1]["end"], 6.0, delta=0.35)
        # The later legs are stated, not faked.
        self.assertIsNone(rec["transcript"]["provider"])
        self.assertIn("not been run", rec["transcript"]["problem"])
        self.assertIn("not been read", rec["turns"]["problem"])
        self.assertIn("no voice embedding", rec["voice"]["problem"])

    def test_known_loudness_fixture_reads_within_half_lu(self):
        loud = make_loud_fixture(self.root / "loud.wav")
        rec = ingest_audio(self.game, loud, audio_id="loud")
        self.assertAlmostEqual(rec["measures"]["integrated_lufs"], -16.0, delta=0.5)

    def test_mp3_ingests(self):
        mp3 = self.root / "audition.mp3"
        try:
            clip.run(["-i", str(self.src), "-c:a", "libmp3lame", str(mp3)])
        except clip.ClipError:
            self.skipTest("no mp3 encoder in this ffmpeg")
        rec = ingest_audio(self.game, mp3, audio_id="audition-mp3")
        self.assertEqual(rec["audio"]["codec"], "mp3")
        self.assertTrue((self.audio_folder("audition-mp3") / "audio.mp3").is_file())

    def test_provenance_duplicate_and_kind_refusals(self):
        ingest_audio(self.game, self.src, audio_id="audition")
        with self.assertRaises(ValueError):
            ingest_audio(self.game, self.src, audio_id="audition")
        with self.assertRaises(ValueError):
            ingest_audio(self.game, self.src, audio_id="other", kind="loud noises")

    def test_unreadable_and_silent_files_fail_named_and_leave_nothing(self):
        junk = self.root / "junk.wav"
        junk.write_text("this is not audio", encoding="utf-8")
        with self.assertRaises(ValueError):
            ingest_audio(self.game, junk, audio_id="junk")
        self.assertFalse(self.audio_folder("junk").exists())
        silent = self.root / "silent.mp4"
        clip.run(["-f", "lavfi", "-i", "color=c=red:size=160x90:rate=12:duration=2",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", str(silent)])
        with self.assertRaises(ValueError):
            ingest_audio(self.game, silent, audio_id="silent")
        self.assertFalse(self.audio_folder("silent").exists())

    def test_list_load_span_remove(self):
        ingest_audio(self.game, self.src, audio_id="audition")
        rows = list_audios(self.game)
        self.assertEqual([r["id"] for r in rows], ["audition"])
        self.assertIsNotNone(rows[0]["integrated_lufs"])
        self.assertFalse(rows[0]["has_transcript"])
        row = span_at(self.game, "audition", "00:01", "00:04")
        self.assertEqual(row["citation"], "audition@00:01-00:04")
        self.assertEqual(len(row["silence"]), 1)  # the gap sits inside the span
        self.assertEqual(len(row["speech"]), 2)
        moment = span_at(self.game, "audition", 1.0)
        self.assertEqual(moment["citation"], "audition@00:01")
        with self.assertRaises(ValueError):
            span_at(self.game, "audition", "00:05", "00:09")  # past the end, named
        self.assertEqual(load_audio(self.game, "audition")["id"], "audition")
        remove_audio(self.game, "audition")
        self.assertEqual(list_audios(self.game), [])
        with self.assertRaises(ValueError):
            load_audio(self.game, "audition")

    def test_torn_record_lists_with_problem(self):
        ingest_audio(self.game, self.src, audio_id="audition")
        rec_file = self.audio_folder("audition") / "record.json"
        rec_file.write_text("{not json", encoding="utf-8")
        rows = list_audios(self.game)
        self.assertEqual(len(rows), 1)
        self.assertIn("problem", rows[0])
        with self.assertRaises(ValueError):
            load_audio(self.game, "audition")
        # A record that parses but no longer fits the schema is damaged too.
        rec_file.write_text(json.dumps({"schema": "dd.audio/1", "id": "audition"}),
                            encoding="utf-8")
        rows = list_audios(self.game)
        self.assertIn("problem", rows[0])
        with self.assertRaises(ValueError):
            load_audio(self.game, "audition")

    def test_cli_round_trip(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "ingest", "--game", str(self.root),
                         str(self.src), "--id", "audition", "--kind", "take"])
        self.assertEqual(code, 0)
        self.assertIn("LUFS integrated", out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "span", "--game", str(self.root),
                         "audition@00:01-00:04", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["citation"], "audition@00:01-00:04")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "list", "--game", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("audition", out.getvalue())


@needs_ffmpeg
class AudioVideoLegs(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.clip_file = self.root / "appeal.mp4"
        clip.run(["-f", "lavfi", "-i", "color=c=red:size=160x90:rate=12:duration=4",
                  "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac",
                  "-shortest", str(self.clip_file)])

    def tearDown(self):
        cleanup(self.root)

    def test_a_video_files_audio_leg_is_stored(self):
        rec = ingest_audio(self.game, self.clip_file, audio_id="appeal-audio")
        self.assertEqual(rec["audio"]["stored"], "audio.wav")
        self.assertEqual(rec["audio"]["rate"], 16000)
        self.assertEqual(rec["audio"]["channels"], 1)
        self.assertEqual(rec["provenance"]["file"], "appeal.mp4")

    def test_promotion_from_an_ingested_video(self):
        from depthdriver.video_ingest import ingest_video
        ingest_video(self.game, self.clip_file, video_id="appeal",
                     interval=2.0, diff_threshold=None, sample_step=0.5)
        rec = ingest_audio(self.game, from_video="appeal", audio_id="appeal-audio")
        self.assertEqual(rec["provenance"]["from"], "appeal")
        self.assertEqual(rec["audio"]["rate"], 16000)
        self.assertAlmostEqual(rec["audio"]["sec"], 4.0, delta=0.2)


@needs_ffmpeg
class AudioMcp(unittest.TestCase):
    """The read-back through the MCP server — the way agents drive DD."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_bursts(self.root / "audition.wav")
        ingest_audio(self.game, self.src, audio_id="audition")

    def tearDown(self):
        cleanup(self.root)

    def call(self, name, args=None, write=False):
        from depthdriver.mcp.server import serve
        from depthdriver.studio.backend import Backend
        from tests.helpers import mcp_route

        name, args = mcp_route(name, args)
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

    def test_sources_source_span(self):
        rows = self.call("audio_sources")
        self.assertEqual([r["id"] for r in rows["audios"]], ["audition"])
        rec = self.call("audio_source", {"id": "audition"})
        self.assertIsNotNone(rec["measures"]["integrated_lufs"])
        span = self.call("audio_span", {"id": "audition", "at": "00:01", "end": "00:04"})
        self.assertEqual(span["citation"], "audition@00:01-00:04")
        self.assertTrue(Path(span["path"]).is_file())

    def test_ingest_tool_needs_write_and_lands(self):
        refused = self.call("audio_ingest", {"file": str(self.src), "id": "second"})
        self.assertTrue(refused.get("isError"))
        done = self.call("audio_ingest", {"file": str(self.src), "id": "second"}, write=True)
        self.assertEqual(done["id"], "second")
        self.assertIsNotNone(done["measures"]["integrated_lufs"])


class Citations(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(parse_citation("audition@01:23"), ("audition", 83.0, None))
        self.assertEqual(parse_citation("audition@01:23-01:40"), ("audition", 83.0, 100.0))
        self.assertEqual(citation("audition", 83.0), "audition@01:23")
        self.assertEqual(citation("audition", 83.0, 100.0), "audition@01:23-01:40")
        with self.assertRaises(ValueError):
            parse_citation("audition")
        with self.assertRaises(ValueError):
            parse_citation("audition@01:40-01:23")


if __name__ == "__main__":
    unittest.main()
