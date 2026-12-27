"""The subject voice block (issue #1586, voice slice 4): voice
references seated with the reference pool's supersession semantics,
the stored profile's lifecycle, voice design changes, and the block's
Situations.

The block mirrors the pool (depthdriver.data.refs) rather than
inventing new semantics, so the proofs are the pool's own, restated
for sound: seat → supersede → history queryable; a design change
stamps the other current entries and demotes a confirmed profile;
embeddings from two embedders never mix in one profile. Providers are
the embedding step's fixture — no model runs here.
"""
import unittest
from pathlib import Path

import numpy as np

from depthdriver import audio_ingest, clip
from depthdriver.audio_ingest import ingest_audio
from depthdriver.config.load import load_game
from depthdriver.config.schema import validate as validate_schema
from depthdriver.core.store import Layout, Store
from depthdriver.data import (add_voice_ref_rule,
                              confirm_subject_profile, recast_subject_voice,
                              seat_voice_ref, set_field, voice_feed,
                              voice_rule_feed, voice_view)
from depthdriver.data.voice import find_voice_ref, validate_voice_rule
from depthdriver.voice_embed import FixtureEmbedder
from tests.helpers import GameCase

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def make_voice(path: Path, f0: float, decay: float, seconds: float = 8.0,
               rate: int = 48000) -> Path:
    """A synthesised 'voice', the embedding suite's recipe: a harmonic
    stack at f0 with the given decay, amplitude-wobbled so the silence
    map sees speech with texture."""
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


def cite(audio_id: str, start: float, end: float) -> str:
    return audio_ingest.citation(audio_id, start, end)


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


class VoiceBase(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")

    def block(self):
        return self.store.load("hero")["voice"]


class RecordShape(VoiceBase):
    def test_new_records_start_with_an_empty_voice_block(self):
        self.assertEqual(self.block(), {"refs": [], "ref_rules": [],
                                        "design_changes": [], "profile": None,
                                        "profile_history": []})

    def test_a_record_written_before_voice_heals_on_load(self):
        doc = self.store.load("hero")
        del doc["voice"]
        self.store.save(doc, propagate=False)
        self.assertEqual(self.store.load("hero")["voice"]["refs"], [])

    def test_a_voice_ref_without_a_span_is_refused(self):
        doc = self.store.load("hero")
        doc["voice"]["refs"] = [{"audio": "voice-a"}]
        with self.assertRaisesRegex(ValueError, "span"):
            self.store.save(doc, propagate=False)

    def test_a_recast_on_a_voiceless_subject_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no voice to recast"):
            recast_subject_voice(self.store, "hero", "hero",
                                 "recast: a new voice actor", by="Vira")


@needs_ffmpeg
class AudioBase(VoiceBase):
    def setUp(self):
        super().setUp()
        make_voice(self.root / "voice-a.wav", 120.0, 1.0)
        make_voice(self.root / "voice-a2.wav", 120.0, 1.0, seconds=7.0)
        make_voice(self.root / "voice-b.wav", 210.0, 2.0)
        ingest_audio(self.game, self.root / "voice-a.wav", audio_id="voice-a")
        ingest_audio(self.game, self.root / "voice-a2.wav", audio_id="voice-a2")
        ingest_audio(self.game, self.root / "voice-b.wav", audio_id="voice-b")
        self.a1 = cite("voice-a", 0, 3)
        self.a2 = cite("voice-a2", 0, 3)
        self.a3 = cite("voice-a", 4, 7)
        self.b1 = cite("voice-b", 0, 3)

    def seat_enrolment_pair(self):
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        seat(self.store, "hero", "hero", self.a2,
                       family="enrolment", slot="take", by="Vira")


class Seating(AudioBase):
    def test_seat_supersede_and_the_history_stays_queryable(self):
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        seat(self.store, "hero", "hero", self.a2,
                       family="enrolment", slot="anchor", by="Vira")
        doc = self.store.load("hero")
        first = find_voice_ref(doc, self.a1)
        self.assertIn("superseded", first)
        self.assertEqual(first["superseded"]["replaced_by"], self.a2)
        self.assertEqual(first["superseded"]["by"], "Vira")
        view = voice_view(self.store, "hero", "hero")
        self.assertEqual(view["counts"]["superseded"], 1)
        self.assertEqual(view["counts"]["current"], 1)
        anchor = next(s for s in view["seats"] if s["slot"] == "anchor")
        self.assertEqual(anchor["entry"]["citation"], self.a2)

    def test_reseating_a_superseded_reference_makes_it_current(self):
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        seat(self.store, "hero", "hero", self.a2,
                       family="enrolment", slot="anchor", by="Vira")
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        doc = self.store.load("hero")
        self.assertNotIn("superseded", find_voice_ref(doc, self.a1))
        self.assertEqual(find_voice_ref(doc, self.a2)["superseded"]["replaced_by"],
                         self.a1)

    def test_seating_refusals_write_nothing(self):
        for citation in ("voice-a@00:01", "voice-a@00:06-00:09",
                         "nope@00:00-00:01"):
            with self.assertRaises(ValueError, msg=citation):
                seat(self.store, "hero", "hero", citation,
                               family="enrolment", slot="anchor", by="Vira")
        with self.assertRaisesRegex(ValueError, "together"):
            seat(self.store, "hero", "hero", self.a1,
                           family="enrolment", by="Vira")
        with self.assertRaisesRegex(ValueError, "no voice family"):
            seat(self.store, "hero", "hero", self.a1,
                           family="moods", slot="anchor", by="Vira")
        self.assertEqual(self.block()["refs"], [])


class DesignChanges(AudioBase):
    def test_an_enrolment_supersession_stamps_the_other_current_refs(self):
        self.seat_enrolment_pair()
        seat(self.store, "hero", "hero", self.b1,
                       family="performance", slot="main", by="Vira")
        seat(self.store, "hero", "hero", self.a3,
                       family="enrolment", slot="anchor", by="Vira")
        block = self.block()
        change = block["design_changes"][-1]
        self.assertEqual(change["what"], "refs")
        doc = self.store.load("hero")
        for citation in (self.a2, self.b1):
            self.assertEqual(find_voice_ref(doc, citation)["predates_design"],
                             change["at"], citation)
        self.assertNotIn("predates_design", find_voice_ref(doc, self.a3))
        view = voice_view(self.store, "hero", "hero")
        self.assertEqual({s["citation"] for s in view["stale"]}, {self.a2, self.b1})
        self.assertEqual(view["counts"]["design_changes"], 1)

    def test_a_prose_edit_mirrors_into_the_voice_block(self):
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        set_field(self.store, "hero", "hero", "lore.description",
                  "A hero of few words.", by="Vira")
        block = self.block()
        self.assertEqual([c["what"] for c in block["design_changes"]], ["prose"])
        doc = self.store.load("hero")
        self.assertEqual(find_voice_ref(doc, self.a1)["predates_design"],
                         block["design_changes"][0]["at"])
        self.assertTrue(doc["refs"]["design_changes"])

    def test_a_prose_edit_on_a_voiceless_subject_leaves_the_block_empty(self):
        self.store.create("hero", "Hero Two", "hero2")
        set_field(self.store, "hero", "hero2", "lore.description",
                  "Nothing to say yet.", by="Vira")
        self.assertEqual(self.store.load("hero2")["voice"]["design_changes"], [])


class AlternatingEmbedder:
    """A provider whose identity changes between calls — the
    cross-space case the store-level build must refuse."""

    name = "alternating"

    def __init__(self):
        self.calls = 0

    def __call__(self, audio):
        self.calls += 1
        identity = "stub-a@1" if self.calls % 2 == 1 else "stub-b@1"
        return {"embedding": [1.0] + [0.0] * 15, "embedder": identity, "dim": 16}


class Profile(AudioBase):
    def test_the_profile_lifecycle(self):
        self.seat_enrolment_pair()
        build_profile(self.store, "hero", "hero",
                              embedder=FixtureEmbedder(), by="Vira")
        block = self.block()
        profile = block["profile"]
        self.assertEqual(profile["state"], "proposed")
        self.assertEqual(profile["embedder"], FixtureEmbedder.identity)
        self.assertEqual(profile["built_from"], [self.a1, self.a2])
        view = voice_view(self.store, "hero", "hero")
        self.assertNotIn("centroid", view["profile"])
        self.assertEqual(validate_schema(self.store.load("hero"), "subject"), [])

        confirm_subject_profile(self.store, "hero", "hero", by="Vira")
        profile = self.block()["profile"]
        self.assertEqual(profile["state"], "confirmed")
        self.assertEqual(profile["confirmed_by"], "Vira")
        with self.assertRaisesRegex(ValueError, "already confirmed"):
            confirm_subject_profile(self.store, "hero", "hero", by="Vira")

        build_profile(self.store, "hero", "hero",
                              embedder=FixtureEmbedder(), by="Vira")
        block = self.block()
        self.assertEqual(block["profile"]["state"], "proposed")
        self.assertIn("supersedes", block["profile"])
        self.assertEqual(len(block["profile_history"]), 1)
        self.assertIn("superseded", block["profile_history"][0])
        self.assertEqual(block["profile_history"][0]["state"], "confirmed")

    def test_a_recast_demotes_a_confirmed_profile(self):
        self.seat_enrolment_pair()
        build_profile(self.store, "hero", "hero",
                              embedder=FixtureEmbedder(), by="Vira")
        confirm_subject_profile(self.store, "hero", "hero", by="Vira")
        recast_subject_voice(self.store, "hero", "hero",
                             "recast: a new voice actor", by="Vira")
        block = self.block()
        self.assertEqual(block["profile"]["state"], "proposed")
        self.assertNotIn("confirmed_by", block["profile"])
        self.assertEqual(block["design_changes"][-1]["what"], "recast")

    def test_a_profile_refuses_fewer_than_two_enrolment_spans(self):
        seat(self.store, "hero", "hero", self.a1,
                       family="enrolment", slot="anchor", by="Vira")
        with self.assertRaisesRegex(ValueError, "at least 2"):
            build_profile(self.store, "hero", "hero",
                                  embedder=FixtureEmbedder(), by="Vira")
        self.assertIsNone(self.block()["profile"])

    def test_mixed_embedders_are_refused_at_the_store_level(self):
        self.seat_enrolment_pair()
        with self.assertRaisesRegex(ValueError, "different embedders"):
            build_profile(self.store, "hero", "hero",
                                  embedder=AlternatingEmbedder(), by="Vira")
        self.assertIsNone(self.block()["profile"])


class Situations(AudioBase):
    def test_rule_validation_refusals(self):
        for rule, words in (({"use": ["enrolment"]}, "needs a when"),
                            ({"when": {"step": "body"}, "use": ["moods"]},
                             "no voice family"),
                            ({"when": {"step": "dance"}, "use": ["enrolment"]},
                             "no step")):
            with self.assertRaisesRegex(ValueError, words, msg=repr(rule)):
                validate_voice_rule(self.game, "hero", rule)

    def test_the_feed_serves_current_enrolment_and_names_empty_uses(self):
        self.seat_enrolment_pair()
        add_voice_ref_rule(self.store, "hero", "hero",
                           {"when": {"step": "body"}, "use": ["enrolment"]},
                           by="Vira")
        feed = voice_feed(self.store, "hero", "hero", {"step": "body"})
        self.assertEqual({f["citation"] for f in feed["fed"]}, {self.a1, self.a2})
        seat(self.store, "hero", "hero", self.a3,
                       family="enrolment", slot="anchor", by="Vira")
        feed = voice_feed(self.store, "hero", "hero", {"step": "body"})
        self.assertEqual({f["citation"] for f in feed["fed"]}, {self.a3, self.a2})
        preview = voice_rule_feed(self.store, "hero", "hero",
                                  {"when": {"step": "body"}, "use": ["reference"]})
        self.assertEqual(preview["fed"], [])
        self.assertEqual(preview["empty"], ["reference"])
        other = voice_feed(self.store, "hero", "hero", {"step": "charm"})
        self.assertEqual(other["fed"], [])


if __name__ == "__main__":
    unittest.main()
