"""Batch composition over the voice pipeline, and the canon backfill
(issue #1586, voice slice 8; the backfill is #1063's remainder).

The batch idiom is proven the way the brief names it: a fixture batch
over mixed items — one clean, one provider-absent, one corrupt — yields
the three dispositions by name; a re-run performs zero duplicate work,
asserted by provider call counts (resume reads the records, so a
standing leg never reaches its provider again); and the backfill's
disposition logic is proven on a miniature store — two video records,
one with a soundtrack and one without. Providers are the family's
fixtures with call counters wrapped around them; CI has no laptop.
"""
import io
import json
import unittest
import wave
from pathlib import Path

import numpy as np

from depthdriver import clip
from depthdriver.audio_batch import run_audio_batch, run_backfill
from depthdriver.audio_diarize import FixtureDiarizer
from depthdriver import audio_ingest
from depthdriver.audio_ingest import (audio_root, citation, ingest_audio,
                                       load_audio)
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import confirm_subject_profile, seat_voice_ref


def seat(store, type_id, subject_id, citation, **kw):
    """Seat a voice reference the way the Studio's voice surface does:
    the citation is resolved against the audio record here, and the
    judged span is handed to the store's seat (issue #1794)."""
    audio_id, start, end = audio_ingest.parse_citation(citation)
    span = audio_ingest.span_at(store.game, audio_id, start, end)
    return seat_voice_ref(store, type_id, subject_id, citation, span, **kw)


def build_profile(store, type_id, subject_id, **kw):
    """Build a subject's voice profile through the Studio's voice
    surface — the conductor the profile split names (issue #1794)."""
    from depthdriver.studio.backend import Backend
    return Backend(store.game).build_subject_profile(type_id, subject_id, **kw)
from depthdriver.video_ingest import ingest_video, load_video
from depthdriver.video_transcribe import FixtureTranscriber
from depthdriver.voice_embed import FixtureEmbedder
from tests.helpers import GameCase, cleanup, fresh_game

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")

SEGMENTS = [{"start": 0.0, "end": 2.0, "text": "the words the fixture hears"}]


def tone(f0: float, decay: float, seconds: float, rate: int = 48000) -> np.ndarray:
    """One synthesised 'voice': the embedding suite's recipe (see
    test_audio_diarize) — a harmonic stack the silence map reads as
    speech with texture."""
    t = np.arange(int(rate * seconds)) / rate
    sig = np.zeros_like(t)
    for k in range(1, 13):
        sig += (1.0 / k ** decay) * np.sin(2 * np.pi * f0 * k * t + 0.7 * k)
    sig *= 0.75 + 0.25 * np.sin(2 * np.pi * 3.0 * t)
    return sig / np.max(np.abs(sig)) * 0.7


def write_wav(path: Path, parts: list, rate: int = 48000) -> Path:
    """Assemble a WAV from (samples, seconds-of-silence) parts."""
    out = []
    for part in parts:
        if isinstance(part, float):
            out.append(np.zeros(int(rate * part)))
        else:
            out.append(part)
    samples = np.concatenate(out) if out else np.zeros(1)
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return path


class CountingTranscriber(FixtureTranscriber):
    def __init__(self, segments):
        super().__init__(segments)
        self.calls = 0

    def __call__(self, audio, language=""):
        self.calls += 1
        return super().__call__(audio, language)


class CountingEmbedder(FixtureEmbedder):
    def __init__(self):
        self.calls = 0

    def __call__(self, audio):
        self.calls += 1
        return super().__call__(audio)


class CountingDiarizer(FixtureDiarizer):
    def __init__(self):
        self.calls = 0

    def __call__(self, audio):
        self.calls += 1
        return super().__call__(audio)


def providers():
    return {"transcriber": CountingTranscriber(SEGMENTS),
            "embedder": CountingEmbedder(),
            "diarizer": CountingDiarizer()}


@needs_ffmpeg
class MixedBatch(GameCase):
    """One clean source, one the providers never reach, one corrupt."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        write_wav(self.root / "clean.wav", [tone(120.0, 1.0, 4.0)])
        write_wav(self.root / "absent.wav", [tone(210.0, 2.0, 4.0)])
        ingest_audio(self.game, self.root / "clean.wav", audio_id="clean")
        ingest_audio(self.game, self.root / "absent.wav", audio_id="absent")
        broken = audio_root(self.game) / "broken"
        broken.mkdir(parents=True)
        (broken / "record.json").write_text("{ not json", encoding="utf-8")

    def test_the_three_dispositions_by_name(self):
        prov = providers()
        report = run_audio_batch(self.game, ["clean", "broken"],
                                 legs=("transcribe", "embed", "diarize"), **prov)
        rows = {item["id"]: item["legs"] for item in report["items"]}
        for leg in ("transcribe", "embed", "diarize"):
            self.assertEqual(rows["clean"][leg]["status"], "done", rows["clean"])
            self.assertEqual(rows["broken"][leg]["status"], "failed", rows["broken"])
            self.assertIn("is damaged", rows["broken"][leg]["detail"])
        self.assertEqual(report["counts"]["transcribe"]["done"], 1)
        self.assertEqual(report["counts"]["transcribe"]["failed"], 1)
        # No providers at all: the legs state their problem per item,
        # and the legs that do not apply say why instead.
        report = run_audio_batch(self.game, ["absent"])
        legs = report["items"][0]["legs"]
        for leg in ("transcribe", "embed", "diarize"):
            self.assertEqual(legs[leg]["status"], "unmeasured", legs)
        self.assertIn("[whisper]", legs["transcribe"]["detail"])
        self.assertEqual(legs["attribute"]["status"], "skipped")
        self.assertIn("no closed cast", legs["attribute"]["detail"])
        self.assertEqual(legs["offer"]["status"], "skipped")
        self.assertIn("no subject", legs["offer"]["detail"])

    def test_a_rerun_performs_zero_duplicate_work(self):
        first = providers()
        run_audio_batch(self.game, ["clean"],
                        legs=("transcribe", "embed", "diarize"), **first)
        self.assertGreater(first["transcriber"].calls, 0)
        self.assertGreater(first["embedder"].calls, 0)
        self.assertGreater(first["diarizer"].calls, 0)
        second = providers()
        report = run_audio_batch(self.game, ["clean"],
                                 legs=("transcribe", "embed", "diarize"), **second)
        self.assertEqual(second["transcriber"].calls, 0)
        self.assertEqual(second["embedder"].calls, 0)
        self.assertEqual(second["diarizer"].calls, 0)
        for leg in ("transcribe", "embed", "diarize"):
            self.assertEqual(report["items"][0]["legs"][leg]["status"], "standing")

    def test_an_unknown_leg_is_refused_before_any_work(self):
        with self.assertRaises(ValueError):
            run_audio_batch(self.game, ["clean"], legs=("polish",))


@needs_ffmpeg
class AttributeAndOffer(GameCase):
    """The composition with the subject voice block: attribution over a
    closed cast, and the embedding leg's spans offered — proposed,
    never auto-confirmed, and never moving a seated reference."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        write_wav(self.root / "dialogue.wav",
                  [tone(120.0, 1.0, 4.0), 0.8, tone(210.0, 2.0, 4.0), 0.8,
                   tone(120.0, 1.0, 4.0)])
        write_wav(self.root / "voice-a.wav", [tone(120.0, 1.0, 8.0)])
        write_wav(self.root / "voice-a2.wav", [tone(120.0, 1.0, 7.0)])
        ingest_audio(self.game, self.root / "dialogue.wav", audio_id="dialogue",
                     subject="voice-a-sub")
        for audio_id in ("voice-a", "voice-a2"):
            ingest_audio(self.game, self.root / f"{audio_id}.wav", audio_id=audio_id)
        self.store.create("hero", "Voice A", "voice-a-sub")
        for src, slot in (("voice-a", "anchor"), ("voice-a2", "second")):
            seat(self.store, "hero", "voice-a-sub",
                           citation(src, 0, 3), family="enrolment",
                           slot=slot, source_kind="provided", by="test")
        build_profile(self.store, "hero", "voice-a-sub",
                              embedder=FixtureEmbedder(), by="test")
        confirm_subject_profile(self.store, "hero", "voice-a-sub", by="Vira")

    def _refs(self):
        doc = self.store.load("voice-a-sub")
        return doc["voice"]["refs"], doc["voice"]["profile"]

    def test_attribute_lands_and_the_offer_files_loose_refs(self):
        refs_before, profile_before = self._refs()
        report = run_audio_batch(self.game, ["dialogue"],
                                 cast=["hero/voice-a-sub"], **providers())
        legs = report["items"][0]["legs"]
        self.assertEqual(legs["attribute"]["status"], "done", legs)
        self.assertEqual(legs["offer"]["status"], "done", legs)
        refs, profile = self._refs()
        offered = [r for r in refs if r not in refs_before]
        self.assertTrue(offered)
        for ref in offered:
            self.assertEqual(ref["audio"], "dialogue")
            self.assertIsNone(ref.get("family"))
            self.assertIsNone(ref.get("slot"))
            self.assertEqual(ref["source"], "external")
        # The seated enrolment references stand exactly where they were,
        # and the confirmed profile is untouched by the offer.
        for ref in refs_before:
            self.assertIn(ref, refs)
        self.assertEqual(profile, profile_before)
        # A re-run offers nothing twice: the leg reads standing.
        report = run_audio_batch(self.game, ["dialogue"], legs=("offer",))
        self.assertEqual(report["items"][0]["legs"]["offer"]["status"], "standing")
        refs_after, _ = self._refs()
        self.assertEqual(len(refs_after), len(refs))


@needs_ffmpeg
class BackfillMiniature(unittest.TestCase):
    """The backfill's disposition logic on a miniature store: one
    video with a soundtrack, one without."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        clip.run(["-f", "lavfi", "-i", "color=c=red:size=160x90:rate=12:duration=4",
                  "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac",
                  "-shortest", str(self.root / "with-sound.mp4")])
        clip.run(["-f", "lavfi", "-i", "color=c=blue:size=160x90:rate=12:duration=4",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264",
                  str(self.root / "silent-film.mp4")])
        for video_id in ("with-sound", "silent-film"):
            ingest_video(self.game, self.root / f"{video_id}.mp4",
                         video_id=video_id, interval=2.0,
                         diff_threshold=None, sample_step=0.5)

    def tearDown(self):
        cleanup(self.root)

    def test_the_dispositions(self):
        prov = providers()
        report = run_backfill(self.game, **prov)
        rows = {item["video"]: item for item in report["items"]}
        sound = rows["with-sound"]
        self.assertEqual(sound["legs"]["promote"]["status"], "done")
        self.assertEqual(sound["audio"], "with-sound")
        self.assertEqual(sound["legs"]["video-transcript"]["status"], "done")
        self.assertEqual(sound["legs"]["transcribe"]["status"], "done")
        promoted = load_audio(self.game, "with-sound")
        self.assertEqual(promoted["provenance"]["from"], "with-sound")
        self.assertIsNotNone(load_video(self.game, "with-sound")
                             ["transcript"]["provider"])
        silent = rows["silent-film"]
        self.assertIsNone(silent["audio"])
        for leg in ("promote", "video-transcript", "transcribe"):
            self.assertEqual(silent["legs"][leg]["status"], "skipped",
                             silent["legs"])
        self.assertIn("no audio track", silent["legs"]["promote"]["detail"])

    def test_a_rerun_resumes_off_the_records(self):
        run_backfill(self.game, **providers())
        second = providers()
        report = run_backfill(self.game, **second)
        self.assertEqual(second["transcriber"].calls, 0)
        rows = {item["video"]: item for item in report["items"]}
        sound = rows["with-sound"]
        self.assertEqual(sound["legs"]["promote"]["status"], "standing")
        self.assertEqual(sound["legs"]["video-transcript"]["status"], "standing")
        self.assertEqual(sound["legs"]["transcribe"]["status"], "standing")

    def test_no_providers_still_promotes_and_states_the_rest(self):
        report = run_backfill(self.game, ["with-sound"])
        legs = report["items"][0]["legs"]
        self.assertEqual(legs["promote"]["status"], "done")
        self.assertEqual(legs["video-transcript"]["status"], "unmeasured")
        self.assertEqual(legs["transcribe"]["status"], "unmeasured")
        self.assertEqual(legs["embed"]["status"], "unmeasured")


@needs_ffmpeg
class BatchMcp(unittest.TestCase):
    """The batch through the MCP server — the way agents drive DD."""

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        write_wav(self.root / "clean.wav", [tone(120.0, 1.0, 4.0)])
        ingest_audio(self.game, self.root / "clean.wav", audio_id="clean")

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
        serve(Backend(self.game), write=write,
              inp=io.StringIO(json.dumps(req) + "\n"), out=out)
        row = json.loads(out.getvalue().splitlines()[0])
        if "error" in row:
            return {"error": row["error"]}
        if row["result"].get("isError"):
            return {"isError": True, "text": row["result"]["content"][0]["text"]}
        return json.loads(row["result"]["content"][0]["text"])

    def test_batch_needs_write_and_reports(self):
        refused = self.call("audio_batch", {"ids": ["clean"]})
        self.assertTrue(refused.get("isError"))
        report = self.call("audio_batch", {"ids": ["clean"]}, write=True)
        legs = report["items"][0]["legs"]
        self.assertEqual(legs["transcribe"]["status"], "unmeasured")
        self.assertEqual(report["counts"]["transcribe"]["unmeasured"], 1)
