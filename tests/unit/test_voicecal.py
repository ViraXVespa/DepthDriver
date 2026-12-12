"""Calibration of the voice consistency read (issue #1586, voice
slice 5): the published calibration record, the band rule that
derives the read's verdict bands from it, and the read's behaviour
over a labelled fixture set in the deterministic fixture space.

The live calibration (SpeechBrain ECAPA over the synthesised
fixture voices, on the laptop) is the record's evidence and is
not re-run in CI — CI has no laptop and no SpeechBrain. What CI
pins is everything that must not drift silently: the bands the
read ships re-derive from the published distributions by the
stated rule, the record's summaries match its distributions, and
the read's behaviour over labelled takes (same voice consistent,
another voice not, short and cross-embedder reads UNMEASURED)
holds in the fixture embedder's space with the calibrated bands.
"""
import unittest
from pathlib import Path

import numpy as np

from depthdriver import clip
from depthdriver.audio_ingest import citation, ingest_audio, load_audio
from depthdriver.config.load import load_game
from depthdriver.voice_embed import (BAND_DRIFT, BAND_SAME, FixtureEmbedder,
                                     build_profile, embed_span, voicecheck)
from depthdriver.voicecal import (CLIP_SECONDS, SPEAKERS, TAKES, TEXTS,
                                  PUBLISHED, derive_bands, summarize)
from tests.helpers import cleanup, fresh_game

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


class PublishedRecord(unittest.TestCase):
    def test_bands_rederive_from_the_published_distributions(self):
        centroid = PUBLISHED["routes"]["centroid"]
        derived = derive_bands(centroid["same"], centroid["diff"])
        self.assertEqual(derived, PUBLISHED["bands"])
        self.assertEqual(derived, {"same": BAND_SAME, "drift": BAND_DRIFT})

    def test_separation_matches_the_distributions(self):
        centroid = PUBLISHED["routes"]["centroid"]
        sep = PUBLISHED["separation"]
        self.assertEqual(sep["same_floor"], min(centroid["same"]))
        self.assertEqual(sep["diff_ceiling"], max(centroid["diff"]))
        self.assertAlmostEqual(sep["gap"],
                               sep["same_floor"] - sep["diff_ceiling"],
                               places=4)

    def test_summaries_match_the_distributions_on_both_routes(self):
        for route in ("centroid", "span-min"):
            block = PUBLISHED["routes"][route]
            for side in ("same", "diff"):
                values = block[side]
                summary = block[f"{side}_summary"]
                self.assertEqual(summary["n"], len(values))
                self.assertEqual(summary["min"], min(values))
                self.assertEqual(summary["max"], max(values))
                self.assertAlmostEqual(summary["mean"],
                                       sum(values) / len(values), places=4)
            # The calibration's headline holds on both routes: the
            # distributions do not overlap.
            self.assertGreater(min(block["same"]), max(block["diff"]))

    def test_record_names_its_embedder_and_material(self):
        run = PUBLISHED["run"]
        self.assertIn("ecapa", run["embedder"])
        self.assertIn("synthesised", run["material"])
        for speaker, profile in PUBLISHED["profiles"].items():
            self.assertEqual(profile["spread"]["n_spans"], 3)
            self.assertEqual(len(profile["built_from"]), 3)
            self.assertTrue(all(c.startswith(f"{speaker}-enrol-")
                                for c in profile["built_from"]))

    def test_fixture_manifest_is_complete_and_labelled(self):
        self.assertEqual(len(SPEAKERS), 3)
        enrol = [t for t in TAKES if t["role"] == "enrolment"]
        held = [t for t in TAKES if t["role"] == "held-out"]
        self.assertEqual(len(enrol), 3)
        self.assertEqual(len(held), 4)
        for take in TAKES:
            self.assertLess(take["text"], len(TEXTS))
        for speaker in SPEAKERS:
            self.assertEqual(set(CLIP_SECONDS[speaker]),
                             {t["take"] for t in TAKES})
            for seconds in CLIP_SECONDS[speaker].values():
                self.assertGreaterEqual(seconds, 5.0)
                self.assertLessEqual(seconds, 15.0)


class BandRule(unittest.TestCase):
    def test_bands_sit_inside_the_gap_by_the_stated_fractions(self):
        bands = derive_bands([0.80, 0.90], [0.10, 0.30])
        # gap 0.50 over a different-voice ceiling of 0.30
        self.assertEqual(bands, {"same": 0.675, "drift": 0.425})

    def test_overlapping_distributions_are_refused(self):
        with self.assertRaises(ValueError) as ctx:
            derive_bands([0.40, 0.55], [0.30, 0.50])
        self.assertIn("overlap", str(ctx.exception))

    def test_an_empty_side_is_refused(self):
        with self.assertRaises(ValueError):
            derive_bands([], [0.10])
        with self.assertRaises(ValueError):
            derive_bands([0.90], [])

    def test_summarize_gathers_a_run_into_the_record_shape(self):
        rows = [
            {"same": True, "cos": 0.90, "cos_min": 0.85},
            {"same": True, "cos": 0.80, "cos_min": 0.75},
            {"same": False, "cos": 0.30, "cos_min": 0.25},
            {"same": False, "cos": 0.20, "cos_min": 0.28},
        ]
        record = summarize(rows)
        self.assertEqual(record["centroid"]["same"], [0.80, 0.90])
        self.assertEqual(record["centroid"]["diff"], [0.20, 0.30])
        self.assertEqual(record["span-min"]["same"], [0.75, 0.85])
        self.assertEqual(record["span-min"]["diff"], [0.25, 0.28])
        self.assertEqual(record["centroid"]["same_summary"]["mean"], 0.85)


def make_voice(path: Path, f0: float, decay: float, seconds: float,
               wobble: float, rate: int = 48000) -> Path:
    """A synthesised 'voice' in the fixture embedder's space (the
    test_voice_embed recipe with a wobble dial): a harmonic stack
    at f0 with the given harmonic decay. A speaker is one recipe;
    its takes vary the recipe slightly, the way one voice varies
    across renditions."""
    t = np.arange(int(rate * seconds)) / rate
    sig = np.zeros_like(t)
    for k in range(1, 13):
        sig += (1.0 / k ** decay) * np.sin(2 * np.pi * f0 * k * t + 0.7 * k)
    sig *= 0.75 + 0.25 * np.sin(2 * np.pi * wobble * t)
    sig = (sig / np.max(np.abs(sig)) * 0.7 * 32767).astype(np.int16)
    stereo = np.repeat(sig[:, None], 2, axis=1)
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(stereo.tobytes())
    return path


class OtherEmbedder:
    """A second stub provider whose identity differs — the
    cross-space case the read must refuse to number."""

    name = "other"
    identity = "other@model-2"

    def __call__(self, audio):
        return {"embedding": [1.0] + [0.0] * 191, "embedder": self.identity,
                "dim": 192}


@needs_ffmpeg
class CalibratedBehaviour(unittest.TestCase):
    """The read over labelled takes, in the fixture space, judged
    by the calibrated bands. The fixture takes are gentler than
    the calibration's rendered conditions (the fixture embedder
    is a spectral stand-in, not ECAPA); what is pinned is the
    behaviour's shape — own voice consistent, other voices not,
    the gates unchanged — not the ECAPA numbers, which are the
    published record's."""

    RECIPES = {"voice-a": (120.0, 1.0), "voice-b": (210.0, 2.0),
               "voice-c": (85.0, 0.55)}
    ENROL = [(1.00, 0.0, 8.0, 3.0), (1.01, 0.03, 7.5, 2.6),
             (0.99, -0.03, 8.5, 3.4)]
    HELD = [(1.015, 0.03, 7.0, 2.6), (0.985, -0.03, 8.0, 3.4),
            (1.01, 0.01, 6.5, 3.2)]

    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)
        self.fx = FixtureEmbedder()
        self.ids = {}
        for speaker, (f0, decay) in self.RECIPES.items():
            self.ids[speaker] = {"enrol": [], "held": []}
            for i, (s, d, sec, wob) in enumerate(self.ENROL):
                aid = f"{speaker}-enrol-{i + 1}"
                make_voice(self.root / f"{aid}.wav", f0 * s, decay + d, sec, wob)
                ingest_audio(self.game, self.root / f"{aid}.wav", audio_id=aid)
                self.ids[speaker]["enrol"].append(aid)
            for i, (s, d, sec, wob) in enumerate(self.HELD):
                aid = f"{speaker}-held-{i + 1}"
                make_voice(self.root / f"{aid}.wav", f0 * s, decay + d, sec, wob)
                ingest_audio(self.game, self.root / f"{aid}.wav", audio_id=aid)
                self.ids[speaker]["held"].append(aid)
        self.profiles = {}
        for speaker in self.RECIPES:
            rows = [embed_span(self.game, self.cite(a), embedder=self.fx)
                    for a in self.ids[speaker]["enrol"]]
            self.profiles[speaker] = build_profile(rows)

    def tearDown(self):
        cleanup(self.root)

    def cite(self, audio_id):
        sec = load_audio(self.game, audio_id)["audio"]["sec"]
        return citation(audio_id, 0.0, sec - 0.05)

    def test_same_voice_takes_read_consistent(self):
        for speaker in self.RECIPES:
            for aid in self.ids[speaker]["held"]:
                got = voicecheck(self.game, self.cite(aid),
                                 profile=self.profiles[speaker],
                                 embedder=self.fx)
                self.assertFalse(got["unmeasured"], got["message"])
                self.assertTrue(got["ok"], got["message"])
                self.assertEqual(got["band"], "consistent")
                self.assertGreaterEqual(got["cos"], BAND_SAME)

    def test_other_voice_takes_never_read_consistent(self):
        for speaker in self.RECIPES:
            for aid in self.ids[speaker]["held"]:
                own = voicecheck(self.game, self.cite(aid),
                                 profile=self.profiles[speaker],
                                 embedder=self.fx)
                for other, profile in self.profiles.items():
                    if other == speaker:
                        continue
                    got = voicecheck(self.game, self.cite(aid),
                                     profile=profile, embedder=self.fx)
                    self.assertFalse(got["unmeasured"], got["message"])
                    self.assertFalse(got["ok"], got["message"])
                    self.assertNotEqual(got["band"], "consistent")
                    self.assertLess(got["cos"], BAND_SAME)
                    self.assertLess(got["cos"], own["cos"])

    def test_short_take_stays_unmeasured_under_the_new_bands(self):
        aid = self.ids["voice-a"]["held"][0]
        got = voicecheck(self.game, f"{aid}@00:00-00:01.5",
                         profile=self.profiles["voice-a"], embedder=self.fx)
        self.assertTrue(got["unmeasured"])
        self.assertIsNone(got["cos"])
        self.assertIn("longer stretch", got["message"])

    def test_cross_embedder_stays_unmeasured_under_the_new_bands(self):
        aid = self.ids["voice-a"]["held"][0]
        got = voicecheck(self.game, self.cite(aid),
                         profile=self.profiles["voice-a"],
                         embedder=OtherEmbedder())
        self.assertTrue(got["unmeasured"])
        self.assertIn("different models", got["message"])


if __name__ == "__main__":
    unittest.main()
