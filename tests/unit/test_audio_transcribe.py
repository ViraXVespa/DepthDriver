"""Audio transcription (issue #1586, voice slice 2; #1063's audio leg):
an ingested audio source's transcript step, over the video family's
provider boundary.

Providers are stubbed at the boundary, the way the video family's tests
stub theirs — CI has no laptop and no Whisper. The live route (the
laptop host file's [whisper] command, faster-whisper behind it) is
proven on the laptop itself; its closing evidence is on #1031.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from depthdriver import clip
from depthdriver.audio_ingest import ingest_audio, list_audios, load_audio
from depthdriver.audio_transcribe import transcribe_audio, transcript_rows
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from tests.helpers import cleanup, fresh_game

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def make_talking(path: Path) -> Path:
    """Six seconds of tone at 48 kHz stereo — a stand-in waveform; the
    providers under test are stubbed, so the words are theirs."""
    clip.run(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6",
              "-ac", "2", str(path)])
    return path


@needs_ffmpeg
class AudioTranscribe(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_talking(self.root / "audition.wav")
        ingest_audio(self.game, self.src, audio_id="audition")

    def tearDown(self):
        cleanup(self.root)

    def test_fixture_provider_segments_land_on_the_record(self):
        from depthdriver.video_transcribe import FixtureTranscriber
        rec = transcribe_audio(self.game, "audition", transcriber=FixtureTranscriber(
            [{"start": 2.0, "end": 3.5, "text": "the hats are gone"},
             {"start": 0.5, "end": 2.0, "text": "hear me out"}]))
        self.assertEqual(rec["transcript"]["provider"], "fixture")
        self.assertEqual([s["text"] for s in rec["transcript"]["segments"]],
                         ["hear me out", "the hats are gone"])  # time order
        self.assertIsNone(rec["transcript"]["problem"])
        self.assertTrue(list_audios(self.game)[0]["has_transcript"])
        self.assertEqual(load_audio(self.game, "audition")["transcript"]["provider"], "fixture")

    def test_segments_carry_their_citations(self):
        from depthdriver.video_transcribe import FixtureTranscriber
        rec = transcribe_audio(self.game, "audition", transcriber=FixtureTranscriber(
            [{"start": 0.5, "end": 2.0, "text": "hear me out"}]))
        rows = transcript_rows(rec)
        self.assertEqual(rows[0]["citation"], "audition@00:00.5-00:02")
        self.assertEqual(rows[0]["text"], "hear me out")

    def test_command_provider_is_a_real_boundary(self):
        import sys
        from depthdriver.video_transcribe import CommandTranscriber
        script = self.root / "fake_whisper.py"
        script.write_text(
            "import json, sys\n"
            "json.dump([{'start': 0, 'end': 1.5, 'text': 'from the command'}], open(sys.argv[2], 'w'))\n")
        rec = transcribe_audio(self.game, "audition", transcriber=CommandTranscriber(
            f"{sys.executable} {script} {{audio}} {{out}}"))
        self.assertEqual(rec["transcript"]["provider"], "command")
        self.assertEqual(rec["transcript"]["segments"][0]["text"], "from the command")

    def test_no_provider_configured_says_so(self):
        with mock.patch("depthdriver.video_transcribe.load_host", return_value={}):
            rec = transcribe_audio(self.game, "audition")
        self.assertIsNone(rec["transcript"]["provider"])
        self.assertIn("[whisper]", rec["transcript"]["problem"])
        self.assertEqual(load_audio(self.game, "audition")["transcript"]["problem"],
                         rec["transcript"]["problem"])

    def test_cli_transcribe_round_trip(self):
        import sys
        script = self.root / "fake_whisper.py"
        script.write_text(
            "import json, sys\n"
            "json.dump([{'start': 0, 'end': 1.5, 'text': 'from the cli'}], open(sys.argv[2], 'w'))\n")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "transcribe", "--game", str(self.root), "audition",
                         "--command", f"{sys.executable} {script} {{audio}} {{out}}"])
        self.assertEqual(code, 0)
        self.assertIn("1 segment(s) via command", out.getvalue())
        self.assertIn("audition@00:00-00:01.5 from the cli", out.getvalue())


class CommandSplit(unittest.TestCase):
    """The command template's split: POSIX rules eat Windows backslashes,
    so the Windows branch must keep real laptop paths whole."""

    def test_windows_split_keeps_backslashes_and_unquotes(self):
        import os
        from depthdriver.video_transcribe import _split_command
        cmd = (r'"C:\Users\someone\tools\whisper-venv\Scripts\python.exe" '  # release-check: allow (test sample: real Windows path shapes are the subject)
               r"C:\Users\someone\tools\dd-whisper.py "  # release-check: allow (test sample)
               r"C:\Users\someone\AppData\Local\Temp\dd-transcribe-x\audio.wav "  # release-check: allow (test sample)
               r"C:\Users\someone\AppData\Local\Temp\dd-transcribe-x\segments.json")  # release-check: allow (test sample)
        with mock.patch.object(os, "name", "nt"):
            parts = _split_command(cmd)
        self.assertEqual(parts[0], r"C:\Users\someone\tools\whisper-venv\Scripts\python.exe")  # release-check: allow (test sample)
        self.assertEqual(parts[2],
                         r"C:\Users\someone\AppData\Local\Temp\dd-transcribe-x\audio.wav")  # release-check: allow (test sample)
        self.assertEqual(len(parts), 4)

    def test_posix_split_unchanged(self):
        from depthdriver.video_transcribe import _split_command
        self.assertEqual(_split_command("python w.py {audio} {out}".replace("{audio}", "/tmp/a.wav").replace("{out}", "/tmp/o.json")),
                         ["python", "w.py", "/tmp/a.wav", "/tmp/o.json"])


@needs_ffmpeg
class AudioTranscribeMcp(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.src = make_talking(self.root / "audition.wav")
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

    def test_transcribe_tool_needs_write_and_states_no_provider(self):
        refused = self.call("audio_transcribe", {"id": "audition"})
        self.assertTrue(refused.get("isError"))
        with mock.patch("depthdriver.video_transcribe.load_host", return_value={}):
            done = self.call("audio_transcribe", {"id": "audition"}, write=True)
        self.assertIsNone(done["transcript"]["provider"])
        self.assertIn("[whisper]", done["transcript"]["problem"])
        self.assertEqual(done["segments"], [])


if __name__ == "__main__":
    unittest.main()
