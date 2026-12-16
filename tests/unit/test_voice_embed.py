"""Voice embedding and the consistency read (issue #1586, voice
slice 3): the embedder provider boundary, the profile-to-be, and
voicecheck in the house judge shape.

Providers are stubbed at the boundary, the way the family's other
steps stub theirs — CI has no laptop and no SpeechBrain. The fixture
embedder is a spectral stand-in (deterministic, labelled a fixture
wherever it lands), so the maths is exercised end to end on
synthesised voices: two harmonic recipes whose spectra differ the way
two voices' do. The live route (the laptop host file's [embedder]
command, SpeechBrain ECAPA behind it) is proven on the laptop itself;
its evidence is on #1586.
"""
import io
import json
import math
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import numpy as np

from depthdriver import clip
from depthdriver.audio_ingest import ingest_audio, load_audio
from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.voice_embed import (BAND_SAME, CommandEmbedder, EmbeddingError,
                                     FixtureEmbedder, build_profile, check_embedding,
                                     embed_audio, embed_span, voicecheck)
from tests.helpers import cleanup, fresh_game, mcp_route

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def make_voice(path: Path, f0: float, decay: float, seconds: float = 8.0,
               rate: int = 48000) -> Path:
    """A synthesised 'voice': a harmonic stack at f0 with the given
    harmonic decay, amplitude-wobbled so the silence map sees speech
    with texture. Two recipes (f0, decay) read as two voices to the
    fixture embedder's spectrum, the way two speakers' would."""
    t = np.arange(int(rate * seconds)) / rate
    sig = np.zeros_like(t)
    for k in range(1, 13):
        sig += (1.0 / k ** decay) * np.sin(2 * np.pi * f0 * k * t + 0.7 * k)
    sig *= 0.75 + 0.25 * np.sin(2 * np.pi * 3.0 * t)
    sig = (sig / np.max(np.abs(sig)) * 0.7 * 32767).astype(np.int16)
    stereo = np.repeat(sig[:, None], 2, axis=1)
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(stereo.tobytes())
    return path


def fake_embed_script(root: Path, embedder: str = "fake@model-1", dim: int = 192) -> Path:
    """A stand-in embedding command: writes a constant vector and the
    identity it was handed — the boundary's contract, nothing more."""
    script = root / "fake_embed.py"
    vec = [round(math.sin(i) , 6) for i in range(dim)]
    script.write_text(
        "import json, sys\n"
        f"json.dump({{'embedding': {vec!r}, 'embedder': {embedder!r}}}, open(sys.argv[2], 'w'))\n")
    return script


class OtherEmbedder:
    """A second stub provider whose identity differs — the cross-space
    case the read must refuse to number."""

    name = "other"
    identity = "other@model-2"

    def __call__(self, audio):
        return {"embedding": [1.0] + [0.0] * 191, "embedder": self.identity, "dim": 192}


@needs_ffmpeg
class VoiceEmbed(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        make_voice(self.root / "voice-a.wav", 120.0, 1.0)
        make_voice(self.root / "voice-a2.wav", 120.0, 1.0, seconds=7.0)
        make_voice(self.root / "voice-b.wav", 210.0, 2.0)
        ingest_audio(self.game, self.root / "voice-a.wav", audio_id="voice-a")
        ingest_audio(self.game, self.root / "voice-a2.wav", audio_id="voice-a2")
        ingest_audio(self.game, self.root / "voice-b.wav", audio_id="voice-b")
        self.fx = FixtureEmbedder()

    def tearDown(self):
        cleanup(self.root)

    # -- the boundary ---------------------------------------------------

    def test_fixture_answer_validates_and_is_deterministic(self):
        row = embed_span(self.game, "voice-a@00:01-00:04", embedder=self.fx)
        self.assertEqual(row["embedder"], FixtureEmbedder.identity)
        self.assertEqual(row["dim"], 192)
        self.assertAlmostEqual(math.sqrt(sum(x * x for x in row["embedding"])), 1.0, places=5)
        again = embed_span(self.game, "voice-a@00:01-00:04", embedder=self.fx)
        self.assertEqual(row["embedding"], again["embedding"])
        self.assertGreaterEqual(row["speech_sec"], 2.9)

    def test_answer_without_an_embedder_name_is_refused(self):
        with self.assertRaises(EmbeddingError) as ctx:
            check_embedding({"embedding": [0.5] * 192})
        self.assertIn("names no embedder", str(ctx.exception))
        with self.assertRaises(EmbeddingError):
            check_embedding({"embedder": "x@y-1", "embedding": [0.0] * 192})

    def test_command_provider_is_a_real_boundary(self):
        import sys
        script = fake_embed_script(self.root)
        provider = CommandEmbedder(f"{sys.executable} {script} {{audio}} {{out}}")
        row = embed_span(self.game, "voice-a@00:01-00:04", embedder=provider)
        self.assertEqual(row["provider"], "command")
        self.assertEqual(row["embedder"], "fake@model-1")
        self.assertEqual(row["dim"], 192)

    def test_no_provider_configured_says_so(self):
        with mock.patch("depthdriver.voice_embed.load_host", return_value={}):
            rec = embed_audio(self.game, "voice-a")
        self.assertIsNone(rec["voice"]["provider"])
        self.assertIsNone(rec["voice"]["embedding"])
        self.assertIn("[embedder]", rec["voice"]["problem"])
        with mock.patch("depthdriver.voice_embed.load_host", return_value={}):
            with self.assertRaises(EmbeddingError):
                embed_span(self.game, "voice-a@00:01-00:04")

    # -- the record leg ---------------------------------------------------

    def test_embed_audio_lands_the_vector_and_its_embedder(self):
        rec = embed_audio(self.game, "voice-a", embedder=self.fx)
        v = rec["voice"]
        self.assertEqual(v["provider"], "fixture")
        self.assertEqual(v["embedder"], FixtureEmbedder.identity)
        self.assertEqual(len(v["embedding"]), 192)
        self.assertIsNone(v["problem"])
        self.assertEqual(load_audio(self.game, "voice-a")["voice"]["embedder"],
                         FixtureEmbedder.identity)

    # -- the profile --------------------------------------------------------

    def test_profile_builds_proposed_with_its_scatter(self):
        rows = [embed_span(self.game, "voice-a@00:00-00:03", embedder=self.fx),
                embed_span(self.game, "voice-a@00:04-00:07", embedder=self.fx)]
        profile = build_profile(rows, by="the test")
        self.assertEqual(profile["state"], "proposed")
        self.assertEqual(profile["spread"]["n_spans"], 2)
        self.assertEqual(profile["built_from"],
                         ["voice-a@00:00-00:03", "voice-a@00:04-00:07"])
        self.assertGreater(profile["spread"]["min_cos_to_centroid"], 0.9)
        self.assertEqual(profile["built_by"], "the test")

    def test_profile_refusals_name_themselves(self):
        row = embed_span(self.game, "voice-a@00:00-00:03", embedder=self.fx)
        with self.assertRaises(ValueError) as ctx:
            build_profile([row])
        self.assertIn("at least 2 enrolment spans", str(ctx.exception))
        other = dict(row, embedder="other@model-2", citation="voice-b@00:00-00:03")
        with self.assertRaises(ValueError) as ctx:
            build_profile([row, other])
        self.assertIn("different embedders", str(ctx.exception))
        short = dict(row, speech_sec=1.0, citation="voice-a@00:00-00:01")
        mate = embed_span(self.game, "voice-a@00:04-00:07", embedder=self.fx)
        with self.assertRaises(ValueError) as ctx:
            build_profile([short, mate])
        self.assertIn("too little to enrol", str(ctx.exception))

    # -- the read -----------------------------------------------------------

    ENROL = ["voice-a@00:00-00:03", "voice-a@00:04-00:07"]

    def test_same_voice_reads_consistent_other_voice_materially_lower(self):
        same = voicecheck(self.game, "voice-a2@00:01-00:04",
                          enrol=self.ENROL, embedder=self.fx)
        self.assertFalse(same["unmeasured"])
        self.assertTrue(same["ok"], same["message"])
        self.assertEqual(same["band"], "consistent")
        self.assertGreaterEqual(same["cos"], BAND_SAME)
        self.assertIsNotNone(same["cos_min_profile_span"])
        self.assertIn(same["least_span"], self.ENROL)
        other = voicecheck(self.game, "voice-b@00:01-00:04",
                           enrol=self.ENROL, embedder=self.fx)
        self.assertFalse(other["unmeasured"])
        self.assertLess(other["cos"], same["cos"] - 0.2,
                        f"same {same['cos']} vs other {other['cos']}")
        self.assertFalse(other["ok"])

    def test_short_take_is_unmeasured_with_the_remedy(self):
        result = voicecheck(self.game, "voice-a@00:00-00:01.5",
                            enrol=self.ENROL, embedder=self.fx)
        self.assertTrue(result["unmeasured"])
        self.assertIsNone(result["cos"])
        self.assertIn("UNMEASURED", result["message"])
        self.assertIn("longer stretch", result["message"])

    def test_cross_embedder_comparison_is_unmeasured(self):
        rows = [embed_span(self.game, c, embedder=self.fx) for c in self.ENROL]
        profile = build_profile(rows)
        result = voicecheck(self.game, "voice-a2@00:01-00:04",
                            profile=profile, embedder=OtherEmbedder())
        self.assertTrue(result["unmeasured"])
        self.assertIn("different models", result["message"])
        self.assertIn("other@model-2", result["message"])

    def test_no_provider_is_unmeasured_not_a_number(self):
        with mock.patch("depthdriver.voice_embed.load_host", return_value={}):
            result = voicecheck(self.game, "voice-a@00:01-00:04", enrol=self.ENROL)
        self.assertTrue(result["unmeasured"])
        self.assertIn("[embedder]", result["message"])
        self.assertEqual(result["judge"]["kind"], "voicecheck")
        self.assertEqual(len(result["judge"]["code"]), 16)

    # -- the CLI --------------------------------------------------------------

    def test_cli_embed_and_voicecheck(self):
        import sys
        script = fake_embed_script(self.root)
        cmd = f"{sys.executable} {script} {{audio}} {{out}}"
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "embed", "--game", str(self.root), "voice-a",
                         "--command", cmd])
        self.assertEqual(code, 0)
        self.assertIn("embedded via command (fake@model-1, 192-dim)", out.getvalue())
        # A short take through the CLI: the gate fires, the read says so.
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["audio", "voicecheck", "--game", str(self.root),
                         "voice-a@00:00-00:01.5",
                         "--enrol", "voice-a@00:00-00:03",
                         "--enrol", "voice-a@00:04-00:07",
                         "--command", cmd])
        self.assertEqual(code, 1)
        self.assertIn("UNMEASURED", out.getvalue())


@needs_ffmpeg
class VoiceEmbedMcp(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        make_voice(self.root / "voice-a.wav", 120.0, 1.0)
        ingest_audio(self.game, self.root / "voice-a.wav", audio_id="voice-a")

    def tearDown(self):
        cleanup(self.root)

    def call(self, name, args=None, write=False):
        from depthdriver.mcp.server import serve
        from depthdriver.studio.backend import Backend
        root, routed = mcp_route(name, args or {})
        req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": root, "arguments": routed}}
        out = io.StringIO()
        serve(Backend(self.game), write=write, inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        if row["result"].get("isError"):
            return {"isError": True, "text": row["result"]["content"][0]["text"]}
        return json.loads(row["result"]["content"][0]["text"])

    def test_embed_tool_needs_write_and_states_no_provider(self):
        refused = self.call("audio_embed", {"id": "voice-a"})
        self.assertTrue(refused.get("isError"))
        with mock.patch("depthdriver.voice_embed.load_host", return_value={}):
            done = self.call("audio_embed", {"id": "voice-a"}, write=True)
        self.assertIsNone(done["voice"]["provider"])
        self.assertIn("[embedder]", done["voice"]["problem"])

    def test_voicecheck_tool_reads_without_write(self):
        # The provider is the host file's [embedder] command — the
        # only command this read may run (issue #1891).
        import sys
        script = fake_embed_script(self.root)
        cmd = f"{sys.executable} {script} {{audio}} {{out}}"
        host = {"embedder": {"command": cmd}}
        with mock.patch("depthdriver.voice_embed.load_host", return_value=host):
            done = self.call("audio_voicecheck",
                             {"take": "voice-a@00:00-00:01.5",
                              "enrol": ["voice-a@00:00-00:03", "voice-a@00:03-00:06"]})
        self.assertTrue(done["unmeasured"], done)
        self.assertEqual(done["judge"]["kind"], "voicecheck")

    def test_voicecheck_tool_refuses_a_command_from_the_caller(self):
        # Issue #1891's repro: a read-only server ran any command a
        # caller passed to audio_voicecheck. The operation takes no
        # command argument now, so the call is refused before anything
        # runs — under --write too, the schema being the same.
        marker = self.root / "ro_proof"
        for write in (False, True):
            refused = self.call("audio_voicecheck",
                                {"take": "voice-a@00:00-00:05",
                                 "enrol": ["voice-a@00:01-00:04",
                                           "voice-a@00:05-00:08"],
                                 "command": f"touch {marker}"},
                                write=write)
            self.assertIn("error", refused, refused)
            self.assertIn("command", refused["error"]["message"])
            self.assertFalse(marker.exists())

    def test_command_siblings_refuse_read_only_and_run_nothing(self):
        # The sweep of the same shape (issue #1891): the embedding,
        # diarization and attribution operations take the same
        # command argument, but each stands behind the write gate,
        # so a read-only server refuses before the command is read.
        marker = self.root / "ro_proof"
        calls = [("audio_embed", {"id": "voice-a"}),
                 ("audio_diarize", {"id": "voice-a"}),
                 ("audio_attribute", {"id": "voice-a", "cast": []})]
        for name, args in calls:
            refused = self.call(name, {**args, "command": f"touch {marker}"})
            self.assertTrue(refused.get("isError"), (name, refused))
            self.assertIn("read-only", refused["text"], name)
            self.assertFalse(marker.exists(), name)


if __name__ == "__main__":
    unittest.main()
