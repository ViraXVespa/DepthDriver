"""Dialog assembly and the smoothness read (issue #1586, voice
slice 7): the assembly's side of the contract (two-pass loudnorm to a
stated target, true-silence gaps, de-clicked boundaries, a manifest
that validates) and dialogcheck measuring the rendered track — a
clean assembly passes; a deliberately clicked join, a planted level
jump, a gap 400 ms off its claim in either direction, and a line cut
mid-speech are each caught by name.

No model and no provider is involved: the fixtures are synthesised
tones whose levels are known by construction, ingested through the
family's own ingest so the citations the assembly consumes are the
store's real ones. The sabotage tracks are assembled by hand (raw
concatenation, no normalisation, no de-click) precisely so the read
has something to catch — the read is exercised against renders the
assembly would never produce.
"""
import json
import unittest
import wave
from pathlib import Path

import numpy as np

from depthdriver import clip
from depthdriver.audio_ingest import ingest_audio
from depthdriver.dialog import (DialogError, assemble_dialog, dialogcheck,
                                dialog_manifest_path, judge_identity,
                                validate_manifest)
from tests.helpers import LoadedGameCase

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")

RATE = 48000


def tone(f0: float, amp: float, seconds: float, rate: int = RATE) -> np.ndarray:
    """One steady 'voice' as samples: a harmonic stack, amplitude-
    wobbled so the silence map sees speech with texture, scaled to the
    given peak amplitude — its loudness is set by construction."""
    t = np.arange(int(rate * seconds)) / rate
    sig = np.zeros_like(t)
    for k in range(1, 9):
        sig += (1.0 / k) * np.sin(2 * np.pi * f0 * k * t + 0.7 * k)
    sig *= 0.8 + 0.2 * np.sin(2 * np.pi * 3.0 * t)
    return sig / np.max(np.abs(sig)) * amp


def write_wav(path: Path, parts: list, rate: int = RATE) -> Path:
    """A WAV from parts: sample arrays and floats (seconds of silence),
    concatenated raw — no fades, no normalisation."""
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


def manifest_for(rows: list, target: float = -16.0) -> dict:
    """A hand-built dialog manifest in the schema's shape, claiming the
    given per-line spans and gaps — the claims a sabotage render is
    measured against."""
    lines, at = [], 0.0
    for i, (start, end, gap) in enumerate(rows):
        lines.append({"index": i + 1, "audio": "sabotage",
                      "citation": f"sabotage@00:00-00:01",
                      "subject": None, "text": None, "note": None,
                      "span": {"start": start, "end": end},
                      "source_sec": round(end - start, 3),
                      "start": start, "end": end, "gap_after": gap,
                      "input_lufs": None, "gain_db": 0.0,
                      "normalization": "", "lufs": None})
    return {"schema": "dd.dialog/1", "track": "sabotage.wav",
            "target_lufs": target, "target_source": "the test's stated "
            "target", "target_note": "test fixture",
            "assembled_at": "2026-01-01T00:00:00", "assembled_by": "test",
            "settings": {"rate": RATE, "channels": 2, "declick_sec": 0.008,
                         "normalisation": "none (sabotage fixture)"},
            "lines": lines,
            "total_sec": round(max(e for _, e, _ in rows), 3)}


@needs_ffmpeg
class AssemblyCase(LoadedGameCase):
    """Sources at three known levels, each a 2 s tone with a 1 s silence
    tail, ingested as records the assembly can cite."""

    def setUp(self) -> None:
        super().setUp()
        self.srcs = {}
        for name, f0, amp in (("quiet-line", 140.0, 0.06),
                              ("mid-line", 180.0, 0.22),
                              ("loud-line", 220.0, 0.75)):
            src = write_wav(self.root / f"{name}.wav",
                            [tone(f0, amp, 2.0), 1.0])
            ingest_audio(self.game, src, audio_id=name, kind="dialog-line")
            self.srcs[name] = src

    def lines(self, gaps=(0.4, 0.3)):
        rows = []
        for i, name in enumerate(("quiet-line", "mid-line", "loud-line")):
            rows.append({"audio": name, "span": {"start": 0.0, "end": 2.0},
                         "subject": f"speaker-{i + 1}",
                         "text": f"line {i + 1}",
                         "gap_after": gaps[i] if i < len(gaps) else 0.0})
        return rows


@needs_ffmpeg
class TestAssembly(AssemblyCase):

    def test_clean_assembly_passes_the_read(self):
        out = self.root / "scene.wav"
        manifest = assemble_dialog(self.game, self.lines(), out,
                                   by="test")
        self.assertEqual(validate_manifest(manifest), [])
        self.assertTrue(Path(dialog_manifest_path(out)).is_file())
        # The assembly's own measurements: lines that went in at three
        # very different levels all land at the target.
        for row in manifest["lines"]:
            self.assertAlmostEqual(row["lufs"], -16.0, delta=1.0)
            self.assertEqual(row["normalization"], "linear")
        read = dialogcheck(self.game, out)
        self.assertFalse(read["unmeasured"], read["message"])
        self.assertTrue(read["ok"], read["message"])
        self.assertEqual(read["problems"], [])
        self.assertEqual(read["target_lufs"], -16.0)
        self.assertIn("provisional", read["target_source"])
        for row in read["lines"]:
            self.assertLessEqual(abs(row["dev_target"]), 1.0)
            self.assertIsNotNone(row["measured_edges"])
        for join in read["joins"]:
            self.assertLessEqual(abs(join["gap"]["deviation"]), 0.120)
            self.assertFalse(any(c["click"] for c in join["clicks"]))
        self.assertLessEqual(read["track"]["true_peak_dbtp"], -1.0)
        self.assertEqual(read["judge"]["kind"], "dialogcheck")
        self.assertEqual(read["judge"]["code"], judge_identity())
        self.assertIn("cannot judge", read["message"])

    def test_target_is_a_parameter_not_a_ruling(self):
        out = self.root / "scene-quiet.wav"
        manifest = assemble_dialog(self.game, self.lines(), out,
                                   target_lufs=-23.0, by="test")
        self.assertEqual(manifest["target_lufs"], -23.0)
        self.assertEqual(manifest["target_source"],
                         "the caller's stated target")
        read = dialogcheck(self.game, out)
        self.assertTrue(read["ok"], read["message"])
        for row in read["lines"]:
            self.assertAlmostEqual(row["lufs"], -23.0, delta=1.0)

    def test_citation_rows_and_whole_record_rows(self):
        out = self.root / "scene-cited.wav"
        rows = [{"audio": "quiet-line@00:00-00:02", "gap_after": 0.2},
                {"audio": "loud-line", "gap_after": 0.0}]
        manifest = assemble_dialog(self.game, rows, out, by="test")
        self.assertEqual(manifest["lines"][0]["citation"],
                         "quiet-line@00:00-00:02")
        self.assertEqual(manifest["lines"][1]["span"],
                         {"start": 0.0, "end": 3.0})
        read = dialogcheck(self.game, out)
        self.assertTrue(read["ok"], read["message"])

    def test_empty_line_list_is_refused(self):
        with self.assertRaises(DialogError):
            assemble_dialog(self.game, [], self.root / "none.wav")

    def test_line_cut_mid_speech_is_named(self):
        # One continuous 4 s take, cited only to its midpoint: the
        # source's speech runs well past the cited end.
        src = write_wav(self.root / "long-take.wav", [tone(160.0, 0.4, 4.0)])
        ingest_audio(self.game, src, audio_id="long-take",
                     kind="dialog-line")
        out = self.root / "cut.wav"
        assemble_dialog(self.game,
                        [{"audio": "long-take",
                          "span": {"start": 0.0, "end": 2.0},
                          "gap_after": 0.0}], out, by="test")
        read = dialogcheck(self.game, out)
        self.assertFalse(read["ok"])
        self.assertTrue(any("cut mid-speech" in p
                            for p in read["problems"]), read["problems"])


@needs_ffmpeg
class TestSabotage(LoadedGameCase):
    """dialogcheck over hand-built renders: each defect planted, each
    caught by name. No game is needed for the render-side legs."""

    def check(self, track: Path, manifest: dict) -> dict:
        return dialogcheck(None, track, manifest)

    def test_clicked_join_is_named(self):
        a = tone(160.0, 0.75, 1.0)
        b = tone(190.0, 0.75, 1.0)
        track = write_wav(self.root / "clicked.wav", [a, 0.3, b])
        read = self.check(track, manifest_for([(0.0, 1.0, 0.3),
                                               (1.3, 2.3, 0.0)]))
        self.assertFalse(read["ok"])
        self.assertTrue(any("click" in p for p in read["problems"]),
                        read["problems"])
        clicks = [c for j in read["joins"] for c in j["clicks"] if c["click"]]
        self.assertTrue(clicks)

    def test_level_jump_is_named(self):
        a = tone(160.0, 0.05, 1.5)
        b = tone(190.0, 0.8, 1.5)
        track = write_wav(self.root / "jump.wav", [a, 0.3, b])
        read = self.check(track, manifest_for([(0.0, 1.5, 0.3),
                                               (1.8, 3.3, 0.0)]))
        self.assertFalse(read["ok"])
        join = read["joins"][0]
        self.assertGreater(join["jump_lu"], 2.0)
        self.assertTrue(any("level jumps" in p for p in read["problems"]),
                        read["problems"])

    def test_scripted_jump_is_published_not_failed(self):
        a = tone(160.0, 0.05, 1.5)
        b = tone(190.0, 0.8, 1.5)
        track = write_wav(self.root / "shout.wav", [a, 0.3, b])
        manifest = manifest_for([(0.0, 1.5, 0.3), (1.8, 3.3, 0.0)])
        manifest["lines"][1]["note"] = "shout"
        read = self.check(track, manifest)
        join = read["joins"][0]
        self.assertGreater(join["jump_lu"], 2.0)
        self.assertTrue(join["scripted"])
        self.assertFalse(any("level jumps" in p for p in read["problems"]),
                         read["problems"])

    def test_gap_400ms_short_of_its_claim_is_named(self):
        # The render's gap is 0.9 s; the manifest claims 0.5 s and
        # places the second line 400 ms before it actually starts.
        a = tone(160.0, 0.5, 1.0)
        b = tone(190.0, 0.5, 1.0)
        track = write_wav(self.root / "gap-lie.wav", [a, 0.9, b])
        read = self.check(track, manifest_for([(0.0, 1.0, 0.5),
                                               (1.5, 2.5, 0.0)]))
        self.assertFalse(read["ok"])
        self.assertTrue(any("gap measures" in p for p in read["problems"]),
                        read["problems"])
        self.assertAlmostEqual(read["joins"][0]["gap"]["measured"], 0.9,
                               delta=0.05)

    def test_gap_400ms_longer_than_the_render_is_named(self):
        # The render's gap is 0.5 s; the manifest claims 0.9 s and
        # places the second line 400 ms after it actually starts.
        a = tone(160.0, 0.5, 1.0)
        b = tone(190.0, 0.5, 1.0)
        track = write_wav(self.root / "gap-lie-2.wav", [a, 0.5, b])
        read = self.check(track, manifest_for([(0.0, 1.0, 0.9),
                                               (1.9, 2.5, 0.0)]))
        self.assertFalse(read["ok"])
        self.assertTrue(any("gap measures" in p for p in read["problems"]),
                        read["problems"])
        self.assertAlmostEqual(read["joins"][0]["gap"]["measured"], 0.5,
                               delta=0.05)

    def test_missing_manifest_and_missing_track_read_unmeasured(self):
        track = write_wav(self.root / "bare.wav", [tone(160.0, 0.5, 1.0)])
        read = dialogcheck(None, track)
        self.assertTrue(read["unmeasured"])
        self.assertIn("UNMEASURED", read["message"])
        read = dialogcheck(None, self.root / "not-there.wav",
                           manifest_for([(0.0, 1.0, 0.0)]))
        self.assertTrue(read["unmeasured"])

    def test_manifest_that_does_not_validate_reads_unmeasured(self):
        track = write_wav(self.root / "bare-2.wav", [tone(160.0, 0.5, 1.0)])
        bad = manifest_for([(0.0, 1.0, 0.0)])
        bad["schema"] = "dd.dialog/99"
        read = self.check(track, bad)
        self.assertTrue(read["unmeasured"])


if __name__ == "__main__":
    unittest.main()
