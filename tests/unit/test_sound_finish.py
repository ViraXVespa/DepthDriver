"""The finishing pass on generated audio (issue #2703).

Generated sounds used to ship at whatever loudness the model happened
to give them. The pass measures a made sound with the ingest side's
own instruments (the measures module's ffmpeg ebur128 read), levels
it to its target, and caps its true peak; where the cap binds on the
linear gain, a dynamics stage closes the crest gap first (issue
#3212). The fixtures here are built with the wave module and judged
by reading the finished file back through the same measures, the way
the ingest tests judge theirs.
"""
import math
import struct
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


def hot_bed(path: Path, seconds: float = 10.0, rate: int = 22050) -> Path:
    """A sustained body under transient peaks that stand over full
    scale — Leg 4's render shape (issue #3212): the body a half-scale
    sine, the peaks a 30 ms burst at 1.9× full scale once a second,
    written as an IEEE-float WAV, the form a hot render lands in
    (its true peak stands over 0 dBTP in the file itself)."""
    samples = []
    for i in range(int(rate * seconds)):
        t = i / rate
        body = 0.50 * math.sin(2 * math.pi * 220 * t)
        burst = 1.90 * math.sin(2 * math.pi * 220 * t) if (t % 1.0) < 0.03 else 0.0
        samples.append(burst if burst else body)
    data = b"".join(struct.pack("<f", s) for s in samples)
    riff = (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE"
            + b"fmt " + struct.pack("<IHHIIHH", 16, 3, 1, rate, rate * 4, 4, 32)
            + b"data" + struct.pack("<I", len(data)))
    path.write_bytes(riff + data)
    return path


def hot_integer_bed(path: Path, seconds: float = 10.0, rate: int = 22050) -> Path:
    """A sustained body under transient crests written as 16-bit PCM
    — the real render's form (issue #3218): the crests a short burst
    at a quarter of the sample rate once a second, hot enough that
    the written samples clip at full scale, so the file's samples
    stand at 0 dBFS while its true peak — the reconstruction between
    the samples — reads decibels over full scale, the shape the
    model's integer renders actually arrive in."""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = []
        for i in range(int(rate * seconds)):
            t = i / rate
            body = 0.50 * math.sin(2 * math.pi * 220 * t)
            burst = (1.90 * math.sin(2 * math.pi * (rate / 4) * t + math.pi / 4)
                     if (t % 1.0) < 0.03 else 0.0)
            s = burst if burst else body
            frames.append(max(-32768, min(32767, int(32767 * s)))
                          .to_bytes(2, "little", signed=True))
        w.writeframes(b"".join(frames))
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
        self.assertIsNone(out["dynamics"], out)  # the linear path: no stage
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
    def test_a_hot_transient_render_levels_inside_the_cap_through_the_stage(self):
        """Leg 4's shape (issue #3212): a sustained body whose peaks
        stand over full scale, against a target the linear gain
        cannot reach inside the cap — the gain it asks for exceeds
        the cap's allowance by decibels of crest. The dynamics stage
        closes the crest gap: the delivered track stands at its
        declared target, its true peak inside the cap, no defect,
        and the account names the stage — its settings and the crest
        it closed — beside the delivered measures."""
        path = hot_bed(self.dir / "hot-bed.wav")
        before = audio_measures.measure_audio(path)
        # The specimen's calibration is Leg 4's own: its render stood
        # at −8.16 LUFS against the bed's −12 declaration, a −3.84 dB
        # ask the cap's allowance fell ~2.4 dB short of.
        target = round(before["integrated_lufs"] - 3.84, 2)
        ask = round(target - before["integrated_lufs"], 2)
        self.assertGreater(before["true_peak_dbtp"] + ask,
                           sound_finish.TRUE_PEAK_CAP_DBTP,
                           "the specimen must bind on the linear path")
        out = sound_finish.finish(path, target_lufs=target)
        self.assertIsNone(out["defect"], out)
        self.assertAlmostEqual(out["loudness_lufs"], target, delta=0.5)
        self.assertLessEqual(out["true_peak_dbtp"],
                             sound_finish.TRUE_PEAK_CAP_DBTP + 0.15)
        dyn = out["dynamics"]
        self.assertIsNotNone(dyn, out)
        self.assertEqual(dyn["ratio"], sound_finish.DYNAMICS["ratio"])
        self.assertLess(dyn["crest_after_db"], dyn["crest_before_db"])
        # The file on disk is the finished sound, not the raw one.
        self.assertAlmostEqual(audio_measures.measure_audio(path)["integrated_lufs"],
                               target, delta=0.5)

    @needs_ffmpeg
    def test_a_hot_integer_render_levels_inside_the_cap_through_the_stage(self):
        """The real render's shape (issue #3218): integer PCM whose
        samples stand at full scale while its true peak reads over
        it, against a target whose gain levels the track *down* —
        the regime where the limiter's ceiling arithmetic (cap −
        gain) stands above full scale and the stage errored on
        Attempt 7's Leg 8 render (ffmpeg ERANGE at the limiter,
        the track filed unleveled and over the cap). The limiter
        now works in its ceiling's own domain: the delivered track
        stands at its declared target, its true peak inside the
        cap, no defect, and the account names the stage."""
        path = hot_integer_bed(self.dir / "hot-integer-bed.wav")
        with wave.open(str(path), "rb") as w:
            raw = w.readframes(w.getnframes())
        samples = struct.unpack(f"<{len(raw) // 2}h", raw)
        self.assertGreaterEqual(max(max(samples), -min(samples)), 32767,
                                "the specimen's samples must stand at full scale")
        before = audio_measures.measure_audio(path)
        self.assertGreater(before["true_peak_dbtp"], 0.0,
                           "the specimen's true peak must read over full scale")
        # The specimen's calibration is Leg 4's own, as the float
        # specimen's is: a −3.84 dB ask the cap's allowance falls
        # short of on the linear path.
        target = round(before["integrated_lufs"] - 3.84, 2)
        ask = round(target - before["integrated_lufs"], 2)
        self.assertGreater(before["true_peak_dbtp"] + ask,
                           sound_finish.TRUE_PEAK_CAP_DBTP,
                           "the specimen must bind on the linear path")
        out = sound_finish.finish(path, target_lufs=target)
        self.assertIsNone(out["defect"], out)
        self.assertAlmostEqual(out["loudness_lufs"], target, delta=0.5)
        self.assertLessEqual(out["true_peak_dbtp"],
                             sound_finish.TRUE_PEAK_CAP_DBTP + 0.15)
        dyn = out["dynamics"]
        self.assertIsNotNone(dyn, out)
        self.assertTrue(dyn["limited"], out)
        self.assertLess(dyn["crest_after_db"], dyn["crest_before_db"])
        # The file on disk is the finished sound, not the raw one.
        self.assertAlmostEqual(audio_measures.measure_audio(path)["integrated_lufs"],
                               target, delta=0.5)

    @needs_ffmpeg
    def test_a_sound_that_cannot_level_inside_the_cap_names_the_defect(self):
        """The burst's true peak already stands near the ceiling: the
        gain its target asks for would carry the peak far past the cap.
        The sound is leveled as far as the cap allows, its delivered
        peak stands under the cap, and the shortfall is a named defect
        on the record — not a silent pass-through. The dynamics stage
        (issue #3212) runs and is named in the account, and still
        cannot cure it: dynamics lifts a body, and a lone burst in
        silence has none — the stage's bounded honesty is the
        specimen's point."""
        path = burst(self.dir / "burst.wav")
        before = audio_measures.measure_audio(path)
        self.assertGreater(before["true_peak_dbtp"], sound_finish.TRUE_PEAK_CAP_DBTP)
        out = sound_finish.finish(path, target_lufs=-8.0)
        self.assertIsNotNone(out["defect"], out)
        self.assertIn("cannot be leveled", out["defect"])
        self.assertIn("true-peak cap", out["defect"])
        self.assertIn("dynamics stage", out["defect"])
        self.assertIsNotNone(out["dynamics"], out)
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
