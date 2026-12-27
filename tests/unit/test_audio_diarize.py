"""Speaker turns and closed-cast attribution (issue #1586, voice
slice 6; the diarization follow-on #1064): the diarizer provider
boundary, the light diarizer, the diarization error rate, and
attribution landing as claims against a closed cast.

Providers are stubbed at the boundary, the way the family's other
steps stub theirs — CI has no laptop and no pyannote. The fixture
diarizer and the fixture embedder are deterministic stand-ins
(labelled fixtures wherever they land), so the maths is exercised
end to end on synthesised voices whose speakers are known by
construction: an assembled dialogue of two harmonic recipes, where
the enrolled voice's turns must attribute as claims, the
unconfirmed voice's turns must stay unattributed, and a voice
outside the cast is never named. The live route (the laptop host
file's [diarizer] command, pyannote behind it, and the light route
over the real embedder) is proven on the laptop itself; its
measurement is published in `audio_diarize.PUBLISHED_RUN` and on
the issue.
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

from depthdriver import clip
from depthdriver.audio_diarize import (CommandDiarizer, DiarizationError,
                                       FixtureDiarizer, attribute_turns,
                                       check_turns, der, diarize_audio,
                                       light_diarize)
from depthdriver.audio_ingest import ingest_audio, load_audio
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver import audio_ingest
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
from depthdriver.voice_embed import FixtureEmbedder
from tests.helpers import GameCase

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def tone(f0: float, decay: float, seconds: float, rate: int = 48000) -> np.ndarray:
    """One synthesised 'voice' as samples: the embedding suite's
    recipe — a harmonic stack at f0 with the given decay,
    amplitude-wobbled so the silence map sees speech with texture."""
    t = np.arange(int(rate * seconds)) / rate
    sig = np.zeros_like(t)
    for k in range(1, 13):
        sig += (1.0 / k ** decay) * np.sin(2 * np.pi * f0 * k * t + 0.7 * k)
    sig *= 0.75 + 0.25 * np.sin(2 * np.pi * 3.0 * t)
    return sig / np.max(np.abs(sig)) * 0.7


def write_wav(path: Path, parts: list, rate: int = 48000) -> Path:
    """Assemble a WAV from (samples, seconds-of-silence) parts: each
    part is either a sample array or a float silence length."""
    import wave

    out = []
    for part in parts:
        if isinstance(part, float):
            out.append(np.zeros(int(rate * part)))
        else:
            out.append(part)
    sig = np.concatenate(out)
    pcm = (sig * 32767).astype(np.int16)
    stereo = np.repeat(pcm[:, None], 2, axis=1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(stereo.tobytes())
    return path


def fake_diarizer_script(root: Path, turns: list, diarizer: str = "fake@model-1") -> Path:
    """A stand-in diarization command: writes the turns it was handed
    and the identity it was given — the boundary's contract, nothing
    more."""
    script = root / "fake_diarize.py"
    script.write_text(
        "import json, sys\n"
        f"json.dump({{'diarizer': {diarizer!r}, 'turns': {turns!r}}}, open(sys.argv[2], 'w'))\n")
    return script


class OtherEmbedder:
    """A second stub provider whose identity differs — the
    cross-space case the read must refuse to number."""

    name = "other"
    identity = "other@model-2"

    def __call__(self, audio):
        return {"embedding": [1.0] + [0.0] * 191, "embedder": self.identity, "dim": 192}


class FlakyEmbedder:
    """The fixture embedder with one bad turn in it: the second span it
    is handed raises EmbeddingError, the way a real provider fails on
    one span of audio. Every other span embeds as the fixture does."""

    name = "fixture"
    identity = "fixture-spectral@depthdriver-1"

    def __init__(self):
        self.calls = 0
        self._inner = FixtureEmbedder()

    def __call__(self, audio):
        self.calls += 1
        if self.calls == 2:
            from depthdriver.voice_embed import EmbeddingError

            raise EmbeddingError("the fixture embedder choked on this span")
        return self._inner(audio)


class CheckTurns(unittest.TestCase):
    def test_a_valid_answer_is_sorted_and_shaped(self):
        got = check_turns({"diarizer": "x@y-1", "turns": [
            {"start": 5, "end": 8, "speaker": "SPEAKER_01"},
            {"start": 0, "end": 4, "speaker": "SPEAKER_00"}]})
        self.assertEqual(got["diarizer"], "x@y-1")
        self.assertEqual([t["speaker"] for t in got["turns"]],
                         ["SPEAKER_00", "SPEAKER_01"])

    def test_an_answer_naming_no_diarizer_is_refused(self):
        with self.assertRaisesRegex(DiarizationError, "no diarizer"):
            check_turns({"turns": []})

    def test_an_answer_with_no_turns_key_is_refused(self):
        with self.assertRaisesRegex(DiarizationError, "no turns"):
            check_turns({"diarizer": "x@y-1"})

    def test_a_turn_ending_before_it_starts_is_refused(self):
        with self.assertRaisesRegex(DiarizationError, "ends at"):
            check_turns({"diarizer": "x@y-1",
                         "turns": [{"start": 4, "end": 4, "speaker": "SPEAKER_00"}]})

    def test_a_turn_with_no_times_is_refused(self):
        with self.assertRaisesRegex(DiarizationError, "no numeric start/end"):
            check_turns({"diarizer": "x@y-1", "turns": [{"speaker": "SPEAKER_00"}]})


class DiarizationErrorRate(unittest.TestCase):
    REF = [{"start": 0.0, "end": 4.0, "speaker": "alice"},
           {"start": 5.0, "end": 9.0, "speaker": "bob"}]

    def test_identical_turns_score_zero(self):
        self.assertEqual(der(self.REF, list(self.REF))["der"], 0.0)

    def test_relabeled_turns_score_zero_under_the_best_mapping(self):
        hyp = [{"start": 0.0, "end": 4.0, "speaker": "SPEAKER_01"},
               {"start": 5.0, "end": 9.0, "speaker": "SPEAKER_00"}]
        got = der(self.REF, hyp)
        self.assertEqual(got["der"], 0.0)
        self.assertEqual(got["mapping"], {"alice": "SPEAKER_01", "bob": "SPEAKER_00"})

    def test_a_missed_speaker_is_charged(self):
        hyp = [{"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00"}]
        got = der(self.REF, hyp)
        self.assertGreater(got["miss"], 0.3)
        self.assertGreater(got["der"], 0.3)

    def test_speech_over_silence_is_a_false_alarm(self):
        hyp = list(self.REF) + [{"start": 4.2, "end": 4.8, "speaker": "alice"}]
        got = der(self.REF, hyp, collar=0.1)
        self.assertGreater(got["false_alarm"], 0.0)

    def test_an_empty_reference_is_refused(self):
        with self.assertRaisesRegex(ValueError, "reference turns"):
            der([], self.REF)


@needs_ffmpeg
class DiarizeBase(GameCase):
    """An assembled two-voice dialogue whose turns are known by
    construction: voice A, a breath, voice B, a breath, voice A."""

    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.a = tone(120.0, 1.0, 4.0)
        self.b = tone(210.0, 2.0, 4.0)
        write_wav(self.root / "dialogue.wav",
                  [self.a, 0.8, self.b, 0.8, tone(120.0, 1.0, 4.0)])
        ingest_audio(self.game, self.root / "dialogue.wav", audio_id="dialogue")
        write_wav(self.root / "voice-a.wav", [tone(120.0, 1.0, 8.0)])
        write_wav(self.root / "voice-a2.wav", [tone(120.0, 1.0, 7.0)])
        write_wav(self.root / "voice-b.wav", [tone(210.0, 2.0, 8.0)])
        write_wav(self.root / "voice-b2.wav", [tone(210.0, 2.0, 7.0)])
        for audio_id in ("voice-a", "voice-a2", "voice-b", "voice-b2"):
            ingest_audio(self.game, self.root / f"{audio_id}.wav", audio_id=audio_id)


@needs_ffmpeg
class DiarizeLeg(DiarizeBase):
    def test_no_provider_states_the_problem_and_names_the_light_route(self):
        rec = diarize_audio(self.game, "dialogue")
        self.assertIsNone(rec["turns"]["provider"])
        self.assertIn("[diarizer]", rec["turns"]["problem"])
        self.assertIn("light", rec["turns"]["problem"])
        self.assertEqual(load_audio(self.game, "dialogue")["turns"]["turns"], [])

    def test_the_fixture_diarizer_finds_the_dialogues_turns(self):
        rec = diarize_audio(self.game, "dialogue", diarizer=FixtureDiarizer())
        self.assertEqual(rec["turns"]["provider"], "fixture")
        self.assertEqual(rec["turns"]["diarizer"], "fixture-light@depthdriver-1")
        speakers = [t["speaker"] for t in rec["turns"]["turns"]]
        self.assertEqual(speakers, ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"])

    def test_a_command_diarizers_answer_lands_with_its_identity(self):
        script = fake_diarizer_script(self.root, [
            {"start": 0.0, "end": 4.0, "speaker": "SPEAKER_00"},
            {"start": 4.8, "end": 8.8, "speaker": "SPEAKER_01"}])
        provider = CommandDiarizer(f"{sys.executable} {script} {{audio}} {{out}}")
        rec = diarize_audio(self.game, "dialogue", diarizer=provider)
        self.assertEqual(rec["turns"]["provider"], "command")
        self.assertEqual(rec["turns"]["diarizer"], "fake@model-1")
        self.assertEqual(len(rec["turns"]["turns"]), 2)

    def test_a_turn_past_the_audios_end_is_refused(self):
        script = fake_diarizer_script(self.root, [
            {"start": 0.0, "end": 99.0, "speaker": "SPEAKER_00"}])
        provider = CommandDiarizer(f"{sys.executable} {script} {{audio}} {{out}}")
        with self.assertRaisesRegex(DiarizationError, "past the end"):
            diarize_audio(self.game, "dialogue", diarizer=provider)

    def test_the_light_diarizer_finds_the_same_turns(self):
        rec = light_diarize(self.game, "dialogue", embedder=FixtureEmbedder())
        self.assertEqual(rec["turns"]["provider"], "light")
        self.assertIn("fixture-spectral@depthdriver-1", rec["turns"]["diarizer"])
        speakers = [t["speaker"] for t in rec["turns"]["turns"]]
        self.assertEqual(speakers, ["SPEAKER_00", "SPEAKER_01", "SPEAKER_00"])

    def test_the_light_diarizer_without_an_embedder_states_its_problem(self):
        rec = light_diarize(self.game, "dialogue")
        self.assertIsNone(rec["turns"]["provider"])
        self.assertIn("[embedder]", rec["turns"]["problem"])


@needs_ffmpeg
class Attribution(DiarizeBase):
    """The #1064 acceptance, in the fixture space: two subjects
    enrolled on the dialogue's two voices; one confirmed, one left
    proposed; the cast names both."""

    def setUp(self):
        super().setUp()
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Voice A", "voice-a-sub")
        self.store.create("hero", "Voice B", "voice-b-sub")
        self.store.create("hero", "Voice A Twin", "voice-a-twin")
        from depthdriver.audio_ingest import citation
        for sub, one, two in (("voice-a-sub", "voice-a", "voice-a2"),
                              ("voice-b-sub", "voice-b", "voice-b2"),
                              ("voice-a-twin", "voice-a", "voice-a2")):
            seat(self.store, "hero", sub, citation(one, 0, 3),
                           family="enrolment", slot="anchor")
            seat(self.store, "hero", sub, citation(two, 0, 3),
                           family="enrolment", slot="second")
            build_profile(self.store, "hero", sub,
                                  embedder=FixtureEmbedder(), by="test")
        confirm_subject_profile(self.store, "hero", "voice-a-sub", by="Vira")
        diarize_audio(self.game, "dialogue", diarizer=FixtureDiarizer())

    def claims_by_status(self, rec):
        out = {}
        for claim in rec["attribution"]["claims"]:
            out.setdefault(claim["status"], []).append(claim)
        return out

    def test_the_confirmed_voice_attributes_and_the_proposed_grounds_no_claim(self):
        rec = attribute_turns(self.game, "dialogue",
                              ["hero/voice-a-sub", "hero/voice-b-sub"],
                              embedder=FixtureEmbedder())
        claims = self.claims_by_status(rec)
        attributed = claims.get("attributed", [])
        self.assertEqual(len(attributed), 2)
        for claim in attributed:
            self.assertEqual(claim["subject"], "hero/voice-a-sub")
            self.assertGreaterEqual(claim["confidence"], 0.746)
            self.assertIn("voice match", claim["basis"])
            self.assertIn("confirmed", claim["basis"])
        unattributed = claims.get("unattributed", [])
        self.assertEqual(len(unattributed), 1)
        self.assertIn("unattributed", unattributed[0]["basis"])
        cast = {m["subject"]: m for m in rec["attribution"]["cast"]}
        self.assertEqual(cast["hero/voice-b-sub"]["state"], "proposed")
        self.assertIn("grounds no claim", cast["hero/voice-b-sub"]["note"])

    def test_once_confirmed_the_second_voice_attributes_too(self):
        confirm_subject_profile(self.store, "hero", "voice-b-sub", by="Vira")
        rec = attribute_turns(self.game, "dialogue",
                              ["hero/voice-a-sub", "hero/voice-b-sub"],
                              embedder=FixtureEmbedder())
        claims = self.claims_by_status(rec)
        self.assertEqual(len(claims.get("attributed", [])), 3)
        subjects = {c["subject"] for c in claims["attributed"]}
        self.assertEqual(subjects, {"hero/voice-a-sub", "hero/voice-b-sub"})

    def test_two_profiles_of_one_voice_make_its_turns_ambiguous(self):
        confirm_subject_profile(self.store, "hero", "voice-a-twin", by="Vira")
        rec = attribute_turns(self.game, "dialogue",
                              ["hero/voice-a-sub", "hero/voice-a-twin"],
                              embedder=FixtureEmbedder())
        claims = self.claims_by_status(rec)
        ambiguous = claims.get("ambiguous", [])
        self.assertEqual(len(ambiguous), 2)
        for claim in ambiguous:
            self.assertEqual({c["subject"] for c in claim["candidates"]},
                             {"hero/voice-a-sub", "hero/voice-a-twin"})

    def test_one_turns_embed_failure_fails_by_name_and_the_rest_still_land(self):
        """Issue #1724: attribute_turns embedded every turn in one
        unguarded loop, so one turn's EmbeddingError voided the whole
        record's attribution. The failed turn now lands as a failed
        claim with the error named; the record and its other claims
        stand."""
        rec = attribute_turns(self.game, "dialogue",
                              ["hero/voice-a-sub", "hero/voice-b-sub"],
                              embedder=FlakyEmbedder())
        claims = rec["attribution"]["claims"]
        self.assertEqual(len(claims), 3, "every turn still lands a claim")
        failed = [c for c in claims if c["status"] == "failed"]
        self.assertEqual(len(failed), 1)
        self.assertIn("choked on this span", failed[0]["basis"])
        self.assertIsNone(failed[0]["subject"])
        landed = [c for c in claims if c["status"] != "failed"]
        self.assertTrue(any(c["status"] == "attributed" for c in landed),
                        "the surviving turns still attribute")

    def test_a_profile_from_another_embedder_is_never_scored(self):
        rec = attribute_turns(self.game, "dialogue", ["hero/voice-a-sub"],
                              embedder=OtherEmbedder())
        claims = self.claims_by_status(rec)
        self.assertEqual(len(claims.get("unattributed", [])), 3)
        cast = {m["subject"]: m for m in rec["attribution"]["cast"]}
        self.assertIn("different spaces", cast["hero/voice-a-sub"]["note"])

    def test_attribution_before_diarization_states_its_problem(self):
        rec = attribute_turns(self.game, "voice-a", ["hero/voice-a-sub"],
                              embedder=FixtureEmbedder())
        self.assertIsNone(rec["attribution"]["provider"])
        self.assertIn("diarize it first", rec["attribution"]["problem"])
        self.assertEqual(rec["attribution"]["claims"], [])

    def test_an_empty_cast_is_refused(self):
        with self.assertRaisesRegex(ValueError, "closed cast"):
            attribute_turns(self.game, "dialogue", [], embedder=FixtureEmbedder())

    def test_a_cast_member_the_store_does_not_hold_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no subject"):
            attribute_turns(self.game, "dialogue", ["hero/ghost"],
                            embedder=FixtureEmbedder())


if __name__ == "__main__":
    unittest.main()
