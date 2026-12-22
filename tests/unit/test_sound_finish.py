"""The finishing pass on generated audio (issue #2703).

Generated sounds used to ship at whatever loudness the model happened
to give them. The pass measures a made sound with the ingest side's
own instruments (`depthdriver.audio_measures` — ffmpeg's ebur128 read),
levels it to its target, and caps its true peak; the fixtures here are
built with the wave module and judged by reading the finished file
back through the same measures, the way the ingest tests judge theirs.
"""
import math
import tempfile
import unittest
import wave
from pathlib import Path

from depthdriver import audio_measures, clip, sound_finish

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


def tone(path: Path, seconds: float = 2.0, amp: int = 12000, rate: int = 22050) -> Path:
    """A steady sine of a known height: its loudness and peak are the
    arithmetic of its amplitude, so the leveling has a known answer."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(
            int(amp * math.sin(2 * math.pi * 220 * i / rate)).to_bytes(2, "little", signed=True)
            for i in range(int(rate * seconds))))
    return path


def burst(path: Path, seconds: float = 2.0, burst_sec: float = 0.05,
          amp: int = 30000, rate: int = 22050) -> Path:
    """A short hot burst in a quiet file: modest overall loudness, a
    true peak near the ceiling — the shape that cannot be leveled up
    inside the cap."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n, b = int(rate * seconds), int(rate * burst_sec)
        w.writeframes(b"".join(
            (int(amp * math.sin(2 * math.pi * 220 * i / rate)) if i < b else 0)
            .to_bytes(2, "little", signed=True) for i in range(n)))
    return path


class Finish(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="dd-finish-"))

    @needs_ffmpeg
    def test_levels_a_sound_down_to_its_target(self):
        path = tone(self.dir / "tone.wav")
        before = audio_measures.measure_audio(path)
        out = sound_finish.finish(path, target_lufs=-18.0)
        self.assertIsNone(out["defect"], out)
        self.assertAlmostEqual(out["gain_db"], -18.0 - before["integrated_lufs"], delta=0.3)
        self.assertAlmostEqual(out["loudness_lufs"], -18.0, delta=0.5)
        self.assertLessEqual(out["true_peak_dbtp"], sound_finish.TRUE_PEAK_CAP_DBTP + 0.15)
        # The file on disk is the finished sound, not the raw one.
        self.assertAlmostEqual(audio_measures.measure_audio(path)["integrated_lufs"],
                               -18.0, delta=0.5)

    @needs_ffmpeg
    def test_levels_a_sound_up_to_its_target(self):
        path = tone(self.dir / "tone.wav")
        out = sound_finish.finish(path, target_lufs=-10.0)
        self.assertIsNone(out["defect"], out)
        self.assertGreater(out["gain_db"], 0)
        self.assertAlmostEqual(out["loudness_lufs"], -10.0, delta=0.5)

    @needs_ffmpeg
    def test_a_sound_already_at_its_target_is_not_rewritten(self):
        path = tone(self.dir / "tone.wav")
        raw = path.read_bytes()
        at = audio_measures.measure_audio(path)["integrated_lufs"]
        out = sound_finish.finish(path, target_lufs=at)
        self.assertEqual(out["gain_db"], 0)
        self.assertIsNone(out["defect"], out)
        self.assertEqual(path.read_bytes(), raw)

    @needs_ffmpeg
    def test_a_sound_that_cannot_level_inside_the_cap_names_the_defect(self):
        """The burst's true peak already stands near the ceiling: the
        gain its target asks for would carry the peak far past the cap.
        The sound is leveled as far as the cap allows, its delivered
        peak stands under the cap, and the shortfall is a named defect
        on the record — not a silent pass-through."""
        path = burst(self.dir / "burst.wav")
        before = audio_measures.measure_audio(path)
        self.assertGreater(before["true_peak_dbtp"], sound_finish.TRUE_PEAK_CAP_DBTP)
        out = sound_finish.finish(path, target_lufs=-8.0)
        self.assertIsNotNone(out["defect"], out)
        self.assertIn("cannot be leveled", out["defect"])
        self.assertIn("true-peak cap", out["defect"])
        self.assertLessEqual(out["true_peak_dbtp"], sound_finish.TRUE_PEAK_CAP_DBTP + 0.15)
        self.assertLess(out["loudness_lufs"], -9.0)  # it did not reach the target

    @needs_ffmpeg
    def test_the_measures_are_the_ingest_sides_own(self):
        """Acceptance: the measurement is the ingest side's own code
        path — the record's provenance is the measures' provenance, and
        a fresh ingest read of the finished file reports the same
        numbers the record carries."""
        path = tone(self.dir / "tone.wav")
        out = sound_finish.finish(path, target_lufs=-16.0)
        self.assertEqual(out["provenance"]["by"], "ffmpeg ebur128 (BS.1770) + silencedetect")
        reread = audio_measures.measure_audio(path)
        self.assertEqual(out["loudness_lufs"], reread["integrated_lufs"])
        self.assertEqual(out["true_peak_dbtp"], reread["true_peak_dbtp"])

    @needs_ffmpeg
    def test_an_unreadable_file_fails_in_plain_words(self):
        path = self.dir / "not-audio.wav"
        path.write_text("this is not a sound", encoding="utf-8")
        with self.assertRaises(ValueError):
            sound_finish.finish(path, target_lufs=-18.0)


if __name__ == "__main__":
    unittest.main()
