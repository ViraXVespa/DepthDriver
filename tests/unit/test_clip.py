"""dd clip on tiny clips made here with ffmpeg's own test sources (no video files are committed)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver import clip
from depthdriver.audio_measures import measure_audio
from depthdriver.cli.main import main
from depthdriver.clip import edit
from tests.helpers import REPO, TempDirCase

needs_ffmpeg = unittest.skipUnless(clip.have_ffmpeg(), "ffmpeg not installed")


class CheckLimits(unittest.TestCase):
    """The five named limits, including the frame rate. No ffmpeg: the checker
    reads a measurement dict the way export's info() builds one."""

    def test_a_rate_over_each_target_cap_is_named(self):
        gif = edit.check_limits(
            {"w": 100, "h": 100, "sec": 1, "mb": 1, "fps": 30}, edit.TARGETS["gif"])
        self.assertIn("faster than 15 fps", gif)
        x = edit.check_limits(
            {"w": 100, "h": 100, "sec": 1, "mb": 1, "fps": 120}, edit.TARGETS["x"])
        self.assertIn("faster than 60 fps", x)

    def test_a_rate_at_the_cap_is_not_over(self):
        self.assertEqual(
            edit.check_limits(
                {"w": 100, "h": 100, "sec": 1, "mb": 1, "fps": 15}, edit.TARGETS["gif"]),
            [])
        self.assertEqual(
            edit.check_limits(
                {"w": 100, "h": 100, "sec": 1, "mb": 1, "fps": 60}, edit.TARGETS["x"]),
            [])

    def test_other_limits_still_name_when_no_rate_was_measured(self):
        named = edit.check_limits(
            {"w": 2000, "h": 100, "sec": 200, "mb": 600}, edit.TARGETS["x"])
        self.assertTrue(any("wider" in line for line in named))
        self.assertFalse(any("fps" in line for line in named))


class SidecarText(unittest.TestCase):
    """Issue #2075: the caption cue list's sidecar forms, read as the documents a
    platform would read — no ffmpeg: the formatters are pure text over the cue list."""

    CUES = [(0.0, 1.5, "One"), (1.5, 0, "Two & <three>"), (3661.25, 3662.0, "Late")]

    def test_srt_document(self):
        self.assertEqual(edit.srt_text(self.CUES, dur=4.0),
                         "1\n00:00:00,000 --> 00:00:01,500\nOne\n\n"
                         "2\n00:00:01,500 --> 00:00:04,000\nTwo & <three>\n\n"
                         "3\n01:01:01,250 --> 01:01:02,000\nLate\n")

    def test_vtt_document(self):
        doc = edit.vtt_text(self.CUES, dur=4.0)
        self.assertTrue(doc.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:01.500 --> 00:00:04.000\nTwo &amp; &lt;three&gt;", doc)
        self.assertIn("01:01:01.250 --> 01:01:02.000\nLate", doc)

    def test_an_end_of_zero_resolves_to_the_clips_length(self):
        self.assertIn("00:00:01,500 --> 00:00:04,000", edit.srt_text([(1.5, 0, "x")], dur=4.0))
        with self.assertRaises(ValueError):       # no length known: nothing honest to write
            edit.srt_text([(1.5, 0, "x")])

    def test_refusals_by_name(self):
        with self.assertRaises(ValueError):
            edit.srt_text([(2.0, 1.0, "backwards")], dur=4.0)
        with self.assertRaises(ValueError):
            edit.srt_text([(-1.0, 1.0, "early")], dur=4.0)
        with self.assertRaises(ValueError):
            edit.sidecar_path("c.mp4", "ass")


def make_clip(path: Path, size="160x90", sec=2, rate=12, src="testsrc2") -> Path:
    clip.run(["-f", "lavfi", "-i", f"{src}=size={size}:rate={rate}:duration={sec}", "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)])
    return path


def make_scene(path: Path, colour="red", sec=2, rate=12, size="160x90", move="x='clip(10+t*30,0,140)':y=35") -> Path:
    """One quiet scene: a solid colour with a white block drifting across it — motion, but no scene change.

    The motion expressions carry a configure-time guard (issue #1866): ffmpeg 7.1 and later
    evaluate drawbox's position when the filter is configured, at a t outside every frame's
    span, and reject the out-of-range result before a frame exists. The x drift is bounded
    to the frame — a bound no standing call reaches (the drift tops out at 127.5 of 140) —
    and the y drift is gated to the fixture's own span, no in-frame bound being able to hold
    it (that drift leaves the frame, which is the scene its cases read). Inside the span,
    every frame renders exactly as the unguarded expressions rendered it. An overlay of a
    color source was tried first and rejected on evidence: it renders a measurably
    different scene to the colourmatch read, whose footing test then misses its footing —
    the drawbox render is the fixture's judged content, so the drawbox form stands. The
    footing case reads the scene in two named forms (issue #2871): this seconds drift,
    block resident, and a frame-count drive that takes the block out of the frame at
    once — each form's expectation its own, neither the fixture's single truth."""
    clip.run(["-f", "lavfi", "-i", f"color=c={colour}:size={size}:rate={rate}:duration={sec}",
              "-vf", f"drawbox={move}:w=20:h=20:color=white:t=fill",
              "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)])
    return path


def make_solid(path: Path, colour="black", sec=2, rate=12, size="160x90") -> Path:
    """One solid colour, still: the crossfade fixture — a blend of two solids reads as its own weight."""
    clip.run(["-f", "lavfi", "-i", f"color=c={colour}:size={size}:rate={rate}:duration={sec}",
              "-pix_fmt", "yuv420p", "-c:v", "libx264", str(path)])
    return path


def frame_means(path: Path) -> list:
    """Every frame's mean level, decoded as grey thumbnails — the delivered file's own account."""
    p = subprocess.run([clip.ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(path),
                        "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True)
    raw = np.frombuffer(p.stdout, dtype=np.uint8)
    n = raw.size // (64 * 36)
    return [float(x) for x in raw[:n * 64 * 36].reshape(n, -1).mean(axis=1)]


def make_tone_clip(path: Path, sec=2, freq=440, codec="aac", size="160x90", rate=12) -> Path:
    clip.run(["-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={sec}",
              "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={sec}",
              "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", codec, str(path)])
    return path


def frame_colour(n: int) -> tuple[int, int, int]:
    """The colour that names frame n in an indexed fixture: channel steps of 32 and 24, far wider
    than the codec's rounding, so a decoded frame's mean colour identifies the frame it was."""
    return ((n % 8) * 32, (n // 8) * 24, 96)


def make_indexed_segment(path: Path, frames_dir: Path, start: int, count: int, size: str, rate=12) -> Path:
    """A segment whose frames name themselves (see frame_colour), encoded losslessly."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    w, h = (int(x) for x in size.split("x"))
    for k in range(count):
        Image.new("RGB", (w, h), frame_colour(start + k)).save(frames_dir / f"f{k:03d}.png")
    clip.run(["-framerate", str(rate), "-i", str(frames_dir / "f%03d.png"),
              "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(path)])
    return path


def join_by_copy(parts, out: Path, list_path: Path) -> Path:
    """Join segments by stream copy, the way an assembled file gets joined: the parts keep their
    own parameters, so the joined file's parameters change mid-stream at each seam."""
    list_path.write_text("".join(f"file '{p}'\n" for p in parts))
    clip.run(["-f", "concat", "-safe", "0", "-i", str(list_path), "-c", "copy", str(out)])
    return out


def cli(*argv, expect=0):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(["clip", *argv])
    assert code == expect, (argv, code, out.getvalue(), err.getvalue())
    return out.getvalue(), err.getvalue()


@needs_ffmpeg
class Clips(TempDirCase):
    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.a = make_clip(self.dir / "a.mp4")
        self.b = make_clip(self.dir / "b.mp4", src="smptebars", sec=2)

    def test_info_and_trim(self):
        i = edit.info(self.a)
        self.assertEqual((i["w"], i["h"]), (160, 90))
        self.assertAlmostEqual(i["sec"], 2, delta=0.2)
        out = edit.trim(self.a, 0.5, 1.5, self.dir / "t.mp4")
        self.assertAlmostEqual(edit.info(out)["sec"], 1.0, delta=0.25)

    def test_join_plain_and_crossfade(self):
        plain = edit.join([self.a, self.b], self.dir / "j.mp4")
        self.assertAlmostEqual(edit.info(plain)["sec"], 4, delta=0.3)
        fade = edit.join([self.a, self.b], self.dir / "jf.mp4", fade=0.5, transition="wipeleft")
        self.assertAlmostEqual(edit.info(fade)["sec"], 3.5, delta=0.3)
        big = make_clip(self.dir / "big.mp4", size="320x180")
        self.assertEqual(edit.info(edit.join([self.a, big], self.dir / "jm.mp4"))["w"], 160)    # sizes are matched to the first

    def test_a_last_clip_shorter_than_the_fade_refuses(self):
        short = make_clip(self.dir / "short.mp4", sec=0.3)
        with self.assertRaisesRegex(ValueError, "shorter than clip 2"):
            edit.join([self.a, short], self.dir / "bad.mp4", fade=1.0)
        self.assertFalse((self.dir / "bad.mp4").exists())

    def test_join_manifest_arithmetic_and_verify(self):
        c = make_clip(self.dir / "c.mp4", sec=3)
        out = edit.join([self.a, self.b, c], self.dir / "jm.mp4", fade=0.5, transition="fade")
        mpath = edit.join_manifest_path(out)
        self.assertTrue(mpath.is_file())
        data = json.loads(mpath.read_text())
        ia, ib, ic = (edit.info(p)["sec"] for p in (self.a, self.b, c))
        # hand-computed from the probed lengths: each part starts where the one before ended, less the 0.5 s fade
        exp = [(0.0, ia), (ia - 0.5, ia - 0.5 + ib), (ia + ib - 1.0, ia + ib + ic - 1.0)]
        for part, (s, e) in zip(data["parts"], exp):
            self.assertAlmostEqual(part["start"], s, places=3)
            self.assertAlmostEqual(part["end"], e, places=3)
        self.assertAlmostEqual(data["total"], exp[-1][1], places=3)
        self.assertEqual([p["fade_in"] for p in data["parts"]], [0.0, 0.5, 0.5])
        self.assertEqual([p["fade_out"] for p in data["parts"]], [0.5, 0.5, 0.0])
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        data["parts"][1]["end"] += 1.0    # tamper: part 2's end a full second late
        mpath.write_text(json.dumps(data))
        res = edit.verify_join(out)
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("part 2") for p in res["problems"]), res["problems"])

    def test_join_with_per_boundary_transitions(self):
        # Issue #2544: a scene's authored transitions differ per
        # boundary — a dissolve into one panel, a plain cut into the
        # next — and the join leg executes them as authored, the
        # manifest recording each boundary's own kind and length.
        c = make_clip(self.dir / "c.mp4", sec=3)
        out = edit.join([self.a, self.b, c], self.dir / "jb.mp4",
                        boundaries=[{"kind": "dissolve", "seconds": 0.5},
                                    {"kind": "cut"}])
        ia, ib, ic = (edit.info(p)["sec"] for p in (self.a, self.b, c))
        self.assertAlmostEqual(edit.info(out)["sec"], ia + ib + ic - 0.5,
                               delta=0.25)
        data = json.loads(edit.join_manifest_path(out).read_text())
        self.assertEqual([b["kind"] for b in data["boundaries"]],
                         ["dissolve", "cut"])
        self.assertEqual(data["boundaries"][0]["transition"], "dissolve")
        self.assertIsNone(data["boundaries"][1]["transition"])
        self.assertEqual([p["fade_in"] for p in data["parts"]],
                         [0.0, 0.5, 0.0])
        self.assertEqual([p["fade_out"] for p in data["parts"]],
                         [0.5, 0.0, 0.0])
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])

    def test_join_boundaries_refusals(self):
        with self.assertRaises(ValueError):  # a length on a cut
            edit.join([self.a, self.b], self.dir / "x.mp4",
                      boundaries=[{"kind": "cut", "seconds": 0.5}])
        with self.assertRaises(ValueError):  # a dissolve with no length
            edit.join([self.a, self.b], self.dir / "x.mp4",
                      boundaries=[{"kind": "dissolve"}])
        with self.assertRaises(ValueError):  # a kind the vocabulary lacks
            edit.join([self.a, self.b], self.dir / "x.mp4",
                      boundaries=[{"kind": "swirl", "seconds": 0.5}])
        with self.assertRaises(ValueError):  # one boundary per splice
            edit.join([self.a, self.b], self.dir / "x.mp4",
                      boundaries=[{"kind": "cut"}, {"kind": "cut"}])
        with self.assertRaises(ValueError):  # the two forms do not mix
            edit.join([self.a, self.b], self.dir / "x.mp4", fade=0.5,
                      boundaries=[{"kind": "cut"}])

    def test_join_cli_reads_a_transitions_list(self):
        out, _ = cli("join", str(self.a), str(self.b),
                     "--transitions", "dissolve:0.5",
                     "--out", str(self.dir / "jcli.mp4"))
        data = json.loads(edit.join_manifest_path(
            self.dir / "jcli.mp4").read_text())
        self.assertEqual([b["kind"] for b in data["boundaries"]],
                         ["dissolve"])

    def test_verify_measures_the_cut_in_the_clip(self):
        # Issue #1377: a manifest that lies about a boundary — self-consistent, the total kept — must
        # fail against the clip itself, not verify green on its own arithmetic. The sources are removed
        # first, so no source-length check can do the clip measurement's work for it.
        out = edit.join([self.a, self.b], self.dir / "jc.mp4")
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        self.a.unlink()
        self.b.unlink()
        mpath = edit.join_manifest_path(out)
        data = json.loads(mpath.read_text())
        data["parts"][0].update(end=3.0, sec=3.0)   # the boundary a full second late, the total untouched
        data["parts"][1].update(start=3.0, sec=1.0)
        mpath.write_text(json.dumps(data))
        lie = edit.verify_join(out)
        self.assertFalse(lie["ok"])
        self.assertTrue(any(p.startswith("part 1") and "cuts to the next part at 2.0 s" in p
                            for p in lie["problems"]), lie["problems"])
        self.assertAlmostEqual(res["parts"][0]["clip_end"], 2.0, delta=0.1)   # the splice, measured in the clip
        self.assertAlmostEqual(res["parts"][1]["clip_start"], 2.0, delta=0.1)

    def test_verify_measures_the_fade_in_the_clip(self):
        # The same lie through a crossfade: the claimed transition is shifted, its length and the
        # total kept, so the manifest's own arithmetic still agrees with itself.
        out = edit.join([self.a, self.b], self.dir / "jcf.mp4", fade=0.5, transition="fade")
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        self.a.unlink()
        self.b.unlink()
        mpath = edit.join_manifest_path(out)
        data = json.loads(mpath.read_text())
        data["parts"][0].update(end=2.75, sec=2.75)   # the fade 0.75 s late, still 0.5 s long
        data["parts"][1].update(start=2.25, sec=1.25)
        mpath.write_text(json.dumps(data))
        res = edit.verify_join(out)
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("part 1") and "runs from 1.5 s to 2.0 s" in p
                            for p in res["problems"]), res["problems"])

    def test_continuity_names_an_internal_cut(self):
        # Issue #1208: a clip that is two unrelated scenes under one file name must say so, with the
        # cut's time — a consumer excerpting or looping it otherwise inherits a scene jump it cannot
        # see. Two quiet scenes (a drifting block each) joined with a plain cut: the only hard change
        # in the file is the scene change at the join.
        a = make_scene(self.dir / "sa.mp4", colour="red")
        b = make_scene(self.dir / "sb.mp4", colour="blue", move="x=70:y='if(gt(t,3),0,5+t*30)'")
        out = edit.join([a, b], self.dir / "two-scenes.mp4")
        res = edit.continuity(out)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["cuts"]), 1, res)
        cut = res["cuts"][0]
        self.assertEqual(cut["kind"], "cut")
        self.assertAlmostEqual(cut["at"], 2.0, delta=0.3)
        self.assertEqual(len(res["segments"]), 2)
        self.assertGreater(res["segments"][0]["colour"][0], res["segments"][0]["colour"][2])  # the red scene
        self.assertGreater(res["segments"][1]["colour"][2], res["segments"][1]["colour"][0])  # the blue scene
        self.assertIn("a cut at 2 s", res["note"])

    def test_continuity_passes_a_continuous_clip(self):
        # Motion alone is not a scene change: one scene with a drifting block, four seconds of it,
        # reads as one scene throughout.
        one = make_scene(self.dir / "one.mp4", colour="green", sec=4)
        res = edit.continuity(one)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["cuts"], [])
        self.assertEqual(len(res["segments"]), 1)
        self.assertIn("one scene throughout", res["note"])

    def test_continuity_names_a_blend_and_the_cli_surfaces_it(self):
        # A crossfade between two scenes is a scene change too, spread over the blend's run: the read
        # names it as a blend with its span (the splice semantics of _measure_splice), and the CLI
        # fails the check so a script can act on it.
        a = make_scene(self.dir / "fa.mp4", colour="red")
        b = make_scene(self.dir / "fb.mp4", colour="blue", move="x=70:y='if(gt(t,3),0,5+t*30)'")
        out = edit.join([a, b], self.dir / "blended.mp4", fade=0.5, transition="fade")
        res = edit.continuity(out)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["cuts"]), 1, res)
        blend = res["cuts"][0]
        self.assertEqual(blend["kind"], "blend")
        self.assertAlmostEqual(blend["from"], 1.5, delta=0.35)
        self.assertAlmostEqual(blend["to"], 2.0, delta=0.35)
        text, _ = cli("continuity", str(out), "--json", expect=1)
        self.assertEqual(json.loads(text)["cuts"][0]["kind"], "blend")
        one = make_scene(self.dir / "one2.mp4", colour="green", sec=3)
        text, _ = cli("continuity", str(one), "--json")
        self.assertTrue(json.loads(text)["ok"])

    def test_continuity_names_a_palette_shift(self):
        # A generated clip can morph between scenes over a second or more: no single frame changes
        # hard, so a frame-to-frame read alone passes it as one scene — but the palette travels the
        # whole way (the clip cited in issue #1208 changes exactly like this). A slow crossfade
        # between the two quiet scenes stands in for the morph: the read names it as a palette shift
        # with the span of the palette's journey.
        a = make_scene(self.dir / "ma.mp4", colour="red", sec=3)
        b = make_scene(self.dir / "mb.mp4", colour="blue", sec=3, move="x=70:y='if(gt(t,3),0,5+t*30)'")
        out = edit.join([a, b], self.dir / "morph.mp4", fade=1.5, transition="fade")
        res = edit.continuity(out)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["cuts"]), 1, res)
        shift = res["cuts"][0]
        self.assertEqual(shift["kind"], "shift")
        self.assertAlmostEqual(shift["from"], 1.5, delta=0.5)
        self.assertAlmostEqual(shift["to"], 3.0, delta=0.5)
        self.assertIn("a palette shift", res["note"])

    def test_join_manifest_plain_cut_and_cli_verify(self):
        out = edit.join([self.a, self.b], self.dir / "jp.mp4")
        data = json.loads(edit.join_manifest_path(out).read_text())
        ia, ib = edit.info(self.a)["sec"], edit.info(self.b)["sec"]
        self.assertAlmostEqual(data["parts"][1]["start"], ia, places=3)
        self.assertAlmostEqual(data["total"], ia + ib, places=3)
        text, _ = cli("verify", str(out), "--json")
        self.assertTrue(json.loads(text)["ok"])
        data["total"] += 2.0
        edit.join_manifest_path(out).write_text(json.dumps(data))
        text, _ = cli("verify", str(out), "--json", expect=1)
        self.assertFalse(json.loads(text)["ok"])

    def test_caption_changes_the_picture_only_while_shown(self):
        out = edit.caption(self.a, self.dir / "c.mp4", text="HELLO", start=1.0, end=2.0, pos="top")
        frames = edit.frames(out, self.dir / "fr", at=[0.2, 1.5])
        early, late = (Image.open(self.dir / "fr" / n).convert("RGB") for n in frames)
        ref = edit.frames(self.a, self.dir / "ref", at=[0.2, 1.5])
        ref_early, ref_late = (Image.open(self.dir / "ref" / n).convert("RGB") for n in ref)
        diff = lambda p, q: sum(abs(x - y) for a, b in zip(p.getdata(), q.getdata()) for x, y in zip(a, b))  # noqa: E731
        self.assertLess(diff(early, ref_early), diff(late, ref_late))
        self.assertGreater(diff(late, ref_late), 1000)

    def test_caption_sidecars_carry_the_same_cues_as_the_burn_in(self):
        # Issue #2075: the sidecars are written from the call's own cue list, an end
        # of 0 resolving to the clip's length the way the burn-in reads it.
        cues = [(0.0, 1.0, "One"), (1.0, 0, "Two")]
        out = edit.caption(self.a, self.dir / "c.mp4", cues=cues, sidecars=("srt", "vtt"))
        dur = edit.info(self.a)["sec"]
        self.assertEqual((self.dir / "c.srt").read_text(encoding="utf-8"), edit.srt_text(cues, dur))
        self.assertEqual((self.dir / "c.vtt").read_text(encoding="utf-8"), edit.vtt_text(cues, dur))
        self.assertIn(f"--> {edit._stamp(dur, ',')}", (self.dir / "c.srt").read_text(encoding="utf-8"))
        self.assertTrue(edit.info(out)["sec"] > 0)   # the burn-in still rendered

    def test_caption_cli_sidecar_and_sidecar_only(self):
        o, _ = cli("caption", str(self.a), "--cue", "0,1,One", "--cue", "1,2,Two",
                   "--sidecar", "srt", "--sidecar", "vtt",
                   "--out", str(self.dir / "c.mp4"), "--json")
        res = json.loads(o)
        self.assertEqual(res["sidecars"], [str(self.dir / "c.srt"), str(self.dir / "c.vtt")])
        self.assertEqual(res["outputs"], [str(self.dir / "c.mp4"), *res["sidecars"]])
        self.assertTrue((self.dir / "c.srt").is_file() and (self.dir / "c.vtt").is_file())
        o, _ = cli("caption", str(self.a), "--cue", "0,1,One", "--sidecar", "srt",
                   "--sidecar-only", "--out", str(self.dir / "only.mp4"), "--json")
        res = json.loads(o)
        self.assertEqual(res["outputs"], [str(self.dir / "only.srt")])
        self.assertTrue((self.dir / "only.srt").is_file())
        self.assertFalse((self.dir / "only.mp4").exists())   # no video was rendered
        cli("caption", str(self.a), "--cue", "0,1,One", "--sidecar-only",
            "--out", str(self.dir / "x.mp4"), expect=2)      # sidecar-only needs a format

    def test_side_by_side_wipe_pip(self):
        s = edit.info(edit.sbs(self.a, self.b, self.dir / "s.mp4"))
        self.assertEqual(s["w"], 320)
        v = edit.info(edit.sbs(self.a, self.b, self.dir / "v.mp4", stack="v"))
        self.assertEqual(v["h"], 180)
        w = edit.info(edit.wipe(self.a, self.b, self.dir / "w.mp4", hold=0.2, sweep=0.6, back=False))
        self.assertEqual((w["w"], w["h"]), (160, 90))
        p = edit.info(edit.pip(self.a, self.b, self.dir / "p.mp4", corner="bl", scale=0.3))
        self.assertEqual((p["w"], p["h"]), (160, 90))

    def test_crop_zoom_fit(self):
        c = edit.info(edit.crop(self.a, (0, 0, 80, 45), self.dir / "c.mp4", (160, 90)))
        self.assertEqual((c["w"], c["h"]), (160, 90))
        z = edit.info(edit.zoom(self.a, (0, 0, 160, 90), (40, 20, 80, 45), self.dir / "z.mp4"))
        self.assertEqual((z["w"], z["h"]), (160, 90))
        for fill in ("pad", "crop", "blur"):
            f = edit.info(edit.fit(self.a, (90, 160), self.dir / f"f-{fill}.mp4", fill))
            self.assertEqual((f["w"], f["h"]), (90, 160), fill)
        self.assertEqual(edit.parse_box("0.5,0,0.5,1", 160, 90), (80.0, 0.0, 80.0, 90.0))

    def test_zoom_travels_each_named_curve(self):
        # Issue #2074: the view's position, read off the delivered frames. The fixture is a frame
        # split black|white at x=80; the zoom travels from the top-left quarter box to the
        # bottom-right, so the split's column in the output gives the view's x directly:
        # view_x = 80 - boundary/2. Expected positions are grow.ease's own values.
        from depthdriver.imaging.grow import ease
        src = self.dir / "halves.mp4"
        clip.run(["-f", "lavfi", "-i", "color=c=black:size=160x90:rate=12:duration=2",
                  "-vf", "drawbox=x=80:y=0:w=80:h=90:color=white:t=fill",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", str(src)])
        for curve in ("linear", "smooth", "in", "out"):
            out = edit.zoom(src, (0, 0, 80, 45), (80, 45, 80, 45), self.dir / f"z-{curve}.mp4", curve=curve)
            names = edit.frames(out, self.dir / f"zf-{curve}", at=[0.5, 1.5])
            for name, t in zip(names, (0.5, 1.5)):
                cols = np.asarray(Image.open(self.dir / f"zf-{curve}" / name).convert("L"), dtype=float).mean(axis=0)
                view_x = 80 - int(np.argmax(cols > 128)) / 2
                self.assertAlmostEqual(view_x, 80 * ease(curve, t / 2), delta=4,
                                       msg=f"{curve} at t={t}: view at {view_x}, the curve says {80 * ease(curve, t / 2)}")

    def test_zoom_default_is_the_smooth_it_always_was(self):
        plain = edit.zoom(self.a, (0, 0, 160, 90), (40, 20, 80, 45), self.dir / "zd.mp4")
        named = edit.zoom(self.a, (0, 0, 160, 90), (40, 20, 80, 45), self.dir / "zs.mp4", curve="smooth")
        self.assertEqual(plain.read_bytes(), named.read_bytes())    # the default path is byte for byte today's
        linear = edit.zoom(self.a, (0, 0, 160, 90), (40, 20, 80, 45), self.dir / "zl.mp4", curve="linear")
        self.assertNotEqual(plain.read_bytes(), linear.read_bytes())

    def test_join_crossfade_travels_each_named_curve(self):
        # Issue #2074: a black -> white crossfade's overlap frames are the blend's own weights,
        # decoded off the delivered file. The blend construction's progress runs over the overlap's
        # frames from first to last (j/(frames-1)); xfade's linear runs over the transition's
        # frames (j/frames) — both measured on this construction. Curves must land on their own
        # expectation and stand in the curve family's order at each sampled frame.
        from depthdriver.imaging.grow import ease
        black, white = make_solid(self.dir / "black.mp4"), make_solid(self.dir / "white.mp4", "white")
        means = {}
        for curve in ("linear", "smooth", "in", "out"):
            out = edit.join([black, white], self.dir / f"jc-{curve}.mp4", fade=1.0, transition="fade", curve=curve)
            self.assertAlmostEqual(edit.info(out)["sec"], 3.0, delta=0.3)
            self.assertTrue(edit.verify_join(out)["ok"], edit.verify_join(out)["problems"])
            means[curve] = frame_means(out)
        for j in (3, 8):    # overlap frames 12..23; blend frame j is output frame 12+j
            for curve in ("smooth", "in", "out"):
                self.assertAlmostEqual(means[curve][12 + j], 255 * ease(curve, j / 11), delta=16,
                                       msg=f"{curve} at overlap frame {j}")
            self.assertAlmostEqual(means["linear"][12 + j], 255 * (j / 12), delta=16,
                                   msg=f"linear at overlap frame {j}")
        self.assertLess(means["in"][15], means["smooth"][15])
        self.assertLess(means["smooth"][15], means["linear"][15])
        self.assertLess(means["linear"][15], means["out"][15])
        self.assertLess(means["in"][20], means["linear"][20])
        self.assertLess(means["linear"][20], means["smooth"][20])
        self.assertLess(means["smooth"][20], means["out"][20])

    def test_join_curve_refusals_are_named(self):
        with self.assertRaisesRegex(ValueError, "easing must be one of"):
            edit.zoom(self.a, (0, 0, 160, 90), (40, 20, 80, 45), self.dir / "bad.mp4", curve="bogus")
        with self.assertRaisesRegex(ValueError, "easing must be one of"):
            edit.join([self.a, self.b], self.dir / "bad.mp4", fade=0.5, curve="bogus")
        with self.assertRaisesRegex(ValueError, "shapes the fade transition's blend only"):
            edit.join([self.a, self.b], self.dir / "bad.mp4", fade=0.5, transition="wipeleft", curve="smooth")
        with self.assertRaisesRegex(ValueError, "no crossfade to shape"):
            edit.join([self.a, self.b], self.dir / "bad.mp4", curve="smooth")
        self.assertFalse((self.dir / "bad.mp4").exists())

    def test_join_manifest_names_the_curve_and_the_cli_surfaces_it(self):
        plain = edit.join([self.a, self.b], self.dir / "jm-c.mp4", fade=0.5)
        self.assertEqual(json.loads(edit.join_manifest_path(plain).read_text())["curve"], "linear")
        black, white = make_solid(self.dir / "bk.mp4"), make_solid(self.dir / "wh.mp4", "white")
        out = self.dir / "jc-cli.mp4"
        text, _ = cli("join", str(black), str(white), "--fade", "1", "--curve", "smooth",
                      "--out", str(out), "--json")
        res = json.loads(text)
        self.assertEqual(res["curve"], "smooth")
        self.assertEqual(json.loads(edit.join_manifest_path(out).read_text())["curve"], "smooth")
        zout = self.dir / "z-cli.mp4"
        text, _ = cli("zoom", str(self.a), "--box", "0,0,160,90", "--to", "40,20,80,45",
                      "--curve", "in", "--out", str(zout), "--json")
        self.assertEqual(json.loads(text)["curve"], "in")

    def test_curved_join_keeps_its_audio_account(self):
        a = make_tone_clip(self.dir / "ta.mp4", freq=440)
        b = make_tone_clip(self.dir / "tb.mp4", freq=660)
        out = edit.join([a, b], self.dir / "jca.mp4", fade=0.5, transition="fade", curve="in")
        data = json.loads(edit.join_manifest_path(out).read_text())
        self.assertEqual(data["curve"], "in")
        self.assertEqual(data["audio"]["state"], "all-present")
        self.assertAlmostEqual(edit.info(out)["sec"], 3.5, delta=0.3)
        self.assertTrue(edit.verify_join(out)["ok"], edit.verify_join(out)["problems"])

    def test_frames(self):
        names = edit.frames(self.a, self.dir / "fr", every=0.5)
        self.assertGreaterEqual(len(names), 3)
        self.assertTrue(all((self.dir / "fr" / n).is_file() for n in names))

    def test_every_mode_drops_frames_a_previous_run_left_behind(self):
        folder = self.dir / "fr"
        edit.frames(self.a, folder, every=0.5)
        (folder / "frame-0099.png").write_bytes(b"stale")
        names = edit.frames(self.a, folder, every=1.0)
        self.assertNotIn("frame-0099.png", names)
        self.assertFalse((folder / "frame-0099.png").exists())
        self.assertTrue(names)
        self.assertTrue(all((folder / n).is_file() for n in names))

    def test_export_for_x_and_gif(self):
        big = make_clip(self.dir / "big.mp4", size="1920x1080", sec=1, rate=24)
        out, over = edit.export(big, self.dir / "x.mp4", "x")
        i = edit.info(out)
        self.assertLessEqual((i["w"], i["h"]), (1280, 720))
        self.assertEqual(over, [])
        tall = make_clip(self.dir / "tall.mp4", size="1080x1920", sec=1, rate=24)
        t = edit.info(edit.export(tall, self.dir / "xt.mp4", "x")[0])
        self.assertLessEqual((t["w"], t["h"]), (720, 1280))
        self.assertGreater(t["h"], t["w"])
        gif, over = edit.export(self.a, self.dir / "g.gif", "gif")
        self.assertEqual(gif.read_bytes()[:3], b"GIF")
        self.assertEqual(over, [])
        self.assertTrue(edit.check_limits({"w": 2000, "h": 100, "sec": 200, "mb": 600}, edit.TARGETS["x"]))
        with self.assertRaises(ValueError):
            edit.export(self.a, self.dir / "n.mp4", "tiktok")

    def test_the_command_json_and_exit_codes(self):
        o, _ = cli("info", str(self.a), "--json")
        self.assertTrue(json.loads(o)["ok"])
        o, _ = cli("trim", str(self.a), "--start", "0", "--end", "1", "--out", str(self.dir / "t.mp4"), "--json")
        self.assertTrue(Path(json.loads(o)["outputs"][0]).is_file())
        o, _ = cli("caption", str(self.a), "--cue", "0,1,One", "--cue", "1,2,Two", "--out", str(self.dir / "c.mp4"), "--json")
        self.assertTrue(Path(json.loads(o)["outputs"][0]).is_file())
        cli("export", str(self.a), "--to", "gif", "--out", str(self.dir / "g.gif"))
        cli("info", str(self.dir / "missing.mp4"), expect=2)
        junk = self.dir / "junk.mp4"
        junk.write_bytes(b"not a video")
        cli("info", str(junk), expect=2)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["clip", "trim"])                       # a clip is required


@needs_ffmpeg
class ClipsFrames(TempDirCase):
    """Issue #1084: an export inside the rate cap applies no fps filter at all, and the frame count is
    verified against the input — a changed count is reported with both numbers, never shipped silently."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def _export_spying(self, src, out, target="x"):
        seen = []
        real = edit.run

        def spy(args):
            seen.append(args)
            return real(args)

        with mock.patch.object(edit, "run", spy):
            path, over = edit.export(src, out, target)
        vf = next(a for args in seen for a in args if "scale=" in a)
        return path, over, vf

    def test_frame_count_counts_decoded_frames(self):
        a = make_clip(self.dir / "a.mp4", sec=2, rate=12)
        self.assertEqual(edit.frame_count(a), 24)

    def test_own_rate_export_keeps_every_frame_and_composes_no_fps_term(self):
        a = make_clip(self.dir / "a.mp4", sec=2, rate=30)
        out, over, vf = self._export_spying(a, self.dir / "x.mp4")
        self.assertNotIn("fps=", vf)
        self.assertEqual(edit.frame_count(out), 60)
        self.assertEqual(over, [])

    def test_a_rounding_rate_inside_the_cap_is_not_resampled(self):
        # 30000/1001 fps — a rate that lands between grid points; inside the 60 fps cap, so no filter.
        a = self.dir / "ntsc.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30000/1001:duration=2",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", str(a)])
        n = edit.frame_count(a)
        out, over, vf = self._export_spying(a, self.dir / "x.mp4")
        self.assertNotIn("fps=", vf)
        self.assertEqual(edit.frame_count(out), n)
        self.assertEqual(over, [])

    def test_over_the_cap_converts_to_the_expected_count(self):
        a = make_clip(self.dir / "a.mp4", sec=1, rate=120)
        out, over, vf = self._export_spying(a, self.dir / "x.mp4")
        self.assertIn("fps=60", vf)
        self.assertEqual(edit.frame_count(out), 60)  # round(120 frames * 60 / 120)
        self.assertEqual(over, [])

    def test_the_account_names_a_loss_with_both_numbers(self):
        with mock.patch.object(edit, "frame_count", side_effect=[6727, 6726]):
            said = edit._frame_account("in.mp4", "out.mp4", 30.0, 60)
        self.assertIn("6727", said)
        self.assertIn("6726", said)

    def test_the_account_names_an_unexplained_conversion(self):
        with mock.patch.object(edit, "frame_count", side_effect=[6727, 3000]):
            said = edit._frame_account("in.mp4", "out.mp4", 120.0, 60)
        self.assertIn("6727", said)
        self.assertIn("3000", said)
        self.assertIn("3364", said)  # round(6727 * 60 / 120)


@needs_ffmpeg
class ClipsAudio(TempDirCase):
    """Issue #1083: a clip op carries the source's soundtrack; a join's manifest accounts for every part's."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.tone = make_tone_clip(self.dir / "tone.mp4", sec=3, freq=440)
        self.tone2 = make_tone_clip(self.dir / "tone2.mp4", sec=2, freq=660)
        self.silent = make_clip(self.dir / "silent.mp4", sec=2)

    def test_audio_info_and_the_carry_in_single_source_ops(self):
        self.assertEqual(edit.audio_info(self.tone), {"present": True, "codec": "aac", "sec": 3.0})
        self.assertFalse(edit.audio_info(self.silent)["present"])
        for out in (edit.trim(self.tone, 0.5, 2.0, self.dir / "t.mp4"),
                    edit.caption(self.tone, self.dir / "c.mp4", text="HI", start=0.0, end=1.0),
                    edit.fit(self.tone, (320, 180), self.dir / "f.mp4"),
                    edit.crop(self.tone, (0, 0, 80, 45), self.dir / "cr.mp4", (160, 90))):
            self.assertTrue(edit.audio_info(out)["present"], out)
        rep = edit.audio_report(self.silent, edit.trim(self.silent, 0, 1, self.dir / "ts.mp4"))
        self.assertEqual(rep, {"source": "absent", "output": "absent"})   # a silent source is reported as silent

    def test_export_copies_a_copyable_codec_and_reports(self):
        out, over = edit.export(self.tone, self.dir / "x.mp4", "x")
        self.assertEqual(over, [])
        self.assertEqual(edit.audio_report(self.tone, out), {"source": "present (aac)", "output": "present (aac)"})
        mp3 = make_tone_clip(self.dir / "mp3.mp4", sec=2, codec="libmp3lame")
        out = edit.export(mp3, self.dir / "xm.mp4", "x")[0]
        self.assertEqual(edit.audio_info(out)["codec"], "mp3")   # still mp3: stream-copied, not re-encoded
        chk = edit.decode_check(out)
        self.assertTrue(chk["ok"], chk["problems"])
        self.assertAlmostEqual(chk["audio_sec"], chk["sec"], delta=0.25)

    def test_join_all_present_plain_and_crossfade(self):
        for fade in (0.0, 0.5):
            out = edit.join([self.tone, self.tone2], self.dir / f"j{fade}.mp4", fade=fade)
            data = json.loads(edit.join_manifest_path(out).read_text())
            self.assertEqual([p["audio"] for p in data["parts"]], ["present-reencoded", "present-reencoded"])
            self.assertEqual(data["audio"]["state"], "all-present")
            chk = edit.decode_check(out)
            self.assertTrue(chk["ok"], chk["problems"])
            self.assertAlmostEqual(chk["audio_sec"], edit.info(out)["sec"], delta=0.25)
            res = edit.verify_join(out)
            self.assertTrue(res["ok"], res["problems"])
            self.assertEqual(res["audio"]["state"], "all-present")

    def test_join_mixed_names_the_mix(self):
        out = edit.join([self.tone, self.silent], self.dir / "jm.mp4")
        data = json.loads(edit.join_manifest_path(out).read_text())
        self.assertEqual([p["audio"] for p in data["parts"]], ["present-reencoded", "absent"])
        self.assertEqual(data["audio"]["state"], "mixed")
        self.assertIn("part 2", data["audio"]["note"])   # the silent part is named, not normalised away
        chk = edit.decode_check(out)
        self.assertTrue(chk["audio"])
        self.assertAlmostEqual(chk["audio_sec"], edit.info(out)["sec"], delta=0.25)   # padded to full length
        self.assertTrue(edit.verify_join(out)["ok"])

    def test_join_all_silent(self):
        out = edit.join([self.silent, self.silent], self.dir / "js.mp4")
        data = json.loads(edit.join_manifest_path(out).read_text())
        self.assertEqual(data["audio"]["state"], "none")
        self.assertFalse(edit.info(out)["audio"])
        self.assertTrue(edit.verify_join(out)["ok"])

    def test_verify_reads_both_audio_words_and_names_the_recorded_one(self):
        # Issue #1723: the join resamples, mixes and re-encodes its
        # audio, so the manifest's word is 'present-reencoded' now —
        # but manifests already on disk say 'present-copied', and
        # verify_join must keep reading them as the same disposition,
        # not skip the check as an unknown word. Both words verify
        # clean against sounding sources, and when a source has lost
        # its audio the drift problem names the word the manifest
        # actually recorded.
        out = edit.join([self.tone, self.tone2], self.dir / "jw.mp4")
        data = json.loads(edit.join_manifest_path(out).read_text())
        legacy = json.loads(json.dumps(data))
        for part in legacy["parts"]:
            part["audio"] = "present-copied"
        legacy_path = self.dir / "legacy-join.json"
        legacy_path.write_text(json.dumps(legacy))
        self.assertTrue(edit.verify_join(out, manifest=legacy_path)["ok"])
        for word in ("present-reencoded", "present-copied"):
            drift = json.loads(json.dumps(data))
            drift["parts"][0]["audio"] = word
            drift["parts"][0]["source"] = str(self.silent)
            drift_path = self.dir / f"drift-{word}.json"
            drift_path.write_text(json.dumps(drift))
            res = edit.verify_join(out, manifest=drift_path)
            self.assertFalse(res["ok"])
            self.assertTrue(any(word in p and "no audio stream now" in p
                                for p in res["problems"]), res["problems"])

    def test_verify_catches_a_stripped_soundtrack(self):
        out = edit.join([self.tone, self.tone2], self.dir / "j.mp4")
        stripped = self.dir / "stripped.mp4"
        clip.run(["-i", str(out), "-an", "-c:v", "copy", str(stripped)])
        edit.join_manifest_path(stripped).write_text(edit.join_manifest_path(out).read_text())
        res = edit.verify_join(stripped)
        self.assertFalse(res["ok"])
        self.assertTrue(any("stripped" in p for p in res["problems"]), res["problems"])


@needs_ffmpeg
class ClipsDecodeCheck(TempDirCase):
    """Issue #1378: decode_check measures the decode itself — every stream decoded and
    reported, each length counted from the decoded frames/samples, never the
    container's own duration claim."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def test_every_stream_is_reported_with_its_decoded_length(self):
        out = self.dir / "two.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=3",
                  "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
                  "-f", "lavfi", "-i", "sine=frequency=660:duration=2",
                  "-map", "0:v", "-map", "1:a", "-map", "2:a",
                  "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(out)])
        chk = edit.decode_check(out)
        self.assertTrue(chk["ok"], chk["problems"])
        self.assertEqual([(s["type"], s["codec"]) for s in chk["streams"]],
                         [("video", "h264"), ("audio", "aac"), ("audio", "aac")])
        for got, want in zip(chk["streams"], (3.0, 3.0, 2.0)):
            self.assertAlmostEqual(got["sec"], want, delta=0.25)
        self.assertAlmostEqual(chk["sec"], 3.0, delta=0.25)
        self.assertAlmostEqual(chk["audio_sec"], 3.0, delta=0.25)

    def test_the_second_soundtrack_is_decoded_too(self):
        # A soundtrack that is wreckage past the halfway mark: it probes as a
        # stream, but decoding it reports errors. ffmpeg's default stream
        # selection never decodes it (the intact soundtrack wins), so a check
        # that does not map every stream calls this clip fine.
        src = self.dir / "wreck_src.mp3"
        clip.run(["-f", "lavfi", "-i", "sine=frequency=660:duration=3:sample_rate=22050",
                  "-ac", "1", "-c:a", "libmp3lame", str(src)])
        data = bytearray(src.read_bytes())
        data[len(data) // 2:] = bytes(len(data) - len(data) // 2)
        wreck = self.dir / "wreck.mp3"
        wreck.write_bytes(bytes(data))
        good = make_tone_clip(self.dir / "good.mp4", sec=3)
        out = self.dir / "two_tracks.mp4"
        clip.run(["-i", str(good), "-i", str(wreck), "-map", "0", "-map", "1:a",
                  "-c", "copy", str(out)])
        chk = edit.decode_check(out)
        self.assertEqual(len(chk["streams"]), 3)
        self.assertFalse(chk["ok"])
        self.assertTrue(any("decoding reported" in p for p in chk["problems"]), chk["problems"])

    def test_lengths_come_from_the_decode_not_the_containers_claim(self):
        # A FLAC whose header claims 6 s of samples over 2 s of actual frames:
        # the claim is a lie only the decode itself can catch.
        flac = self.dir / "lie.flac"
        clip.run(["-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:a", "flac", str(flac)])
        data = bytearray(flac.read_bytes())
        self.assertEqual(bytes(data[:4]), b"fLaC")
        si = 8   # STREAMINFO follows the magic and its own block header
        rate = int.from_bytes(data[si + 10:si + 13], "big") >> 4
        claim = rate * 6
        data[si + 13] = (data[si + 13] & 0xF0) | ((claim >> 32) & 0x0F)
        data[si + 14:si + 18] = (claim & 0xFFFFFFFF).to_bytes(4, "big")
        flac.write_bytes(bytes(data))
        claimed = float(clip.probe(flac)["streams"][0]["duration"])
        self.assertAlmostEqual(claimed, 6.0, delta=0.1)   # the fixture really does lie
        chk = edit.decode_check(flac)
        self.assertTrue(chk["ok"], chk["problems"])
        self.assertAlmostEqual(chk["audio_sec"], 2.0, delta=0.25)


def make_score(path: Path, *, shift=0.0, hole=None, fade=True, alien=False) -> Path:
    """A score as a WAV: a low continuous tone (so RMS continuity has something continuous to
    read), a chirp sweeping across the template window 3.2–4.1 s, and a sharp attack burst
    peaking at 3.4525 s — inside frame 103 at 30 fps (3.4333–3.4667 s). The last 2 s fall
    away linearly when `fade` is set. `shift` delays the whole track by that many seconds,
    `hole` (start, end) silences a stretch, `alien` replaces the score with plain noise."""
    sr = 44100
    t = np.arange(6 * sr) / sr
    if alien:
        sig = np.random.default_rng(1089).normal(0, 0.2, len(t))
    else:
        sig = 0.15 * np.sin(2 * np.pi * 100 * t)  # 100 Hz: a whole number of periods in every window, so a steady stretch's RMS is identical window to window
        tau = t - 3.2
        chirp = (tau >= 0) & (tau <= 0.9)
        sig[chirp] += 0.3 * np.sin(2 * np.pi * (300 * tau[chirp] + (1000 / 3) * tau[chirp] ** 2))
        sig += 0.9 * np.exp(-0.5 * ((t - 3.4525) / 0.005) ** 2) * np.sin(2 * np.pi * 1200 * (t - 3.4525))
        if hole:
            sig[(t >= hole[0]) & (t < hole[1])] = 0.0
        if fade:
            sig[t >= 4.0] *= (6.0 - t[t >= 4.0]) / 2.0
        if shift:
            sig = np.concatenate([np.zeros(int(shift * sr)), sig])[:len(t)]
    subprocess.run([clip.ffmpeg_path(), "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                    "-i", "-", "-c:a", "pcm_s16le", str(path)],
                   input=sig.astype(np.float32).tobytes(), check=True)
    return path


def mux_score(path: Path, wav: Path, sec=6, rate=30) -> Path:
    """A delivered file: plain video with the score muxed in losslessly (PCM in MKV), so the
    delivered samples are the source's own samples and a true offset measures as itself."""
    clip.run(["-f", "lavfi", "-i", f"testsrc2=size=160x90:rate={rate}:duration={sec}",
              "-i", str(wav), "-map", "0:v", "-map", "1:a",
              "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "pcm_s16le", str(path)])
    return path


@needs_ffmpeg
class ClipsAudiocheck(unittest.TestCase):
    """Issue #1089: the Video B audiocheck, ported — a delivered file's soundtrack measured
    against the source it was laid from, on the delivered file itself."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        d = Path(cls._tmp.name)
        cls.dir = d
        cls.source = make_score(d / "source.wav")
        cls.good = mux_score(d / "good.mkv", cls.source)
        cls.shifted = mux_score(d / "shifted.mkv", make_score(d / "shifted.wav", shift=0.120))
        cls.hole = mux_score(d / "hole.mkv", make_score(d / "hole.wav", hole=(1.0, 1.5)))
        cls.nofade = mux_score(d / "nofade.mkv", make_score(d / "nofade.wav", fade=False))
        cls.alien = mux_score(d / "alien.mkv", make_score(d / "alien.wav", alien=True))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_a_correctly_muxed_file_passes_at_zero_offset(self):
        res = edit.audiocheck(self.good, self.source, (3.2, 4.1), frame=103, fade=2.0)
        self.assertTrue(res["ok"], res["problems"])
        self.assertAlmostEqual(res["offset"]["ms"], 0.0, delta=2.0)
        self.assertGreater(res["offset"]["ncc"], 0.9)
        self.assertEqual(res["attack"]["peak_frame"], 103)
        self.assertEqual(res["rms"]["dropouts"], [])
        self.assertLess(res["fade"]["slope_per_sec"], 0)

    def test_the_coincidence_can_be_claimed_by_time(self):
        res = edit.audiocheck(self.good, self.source, (3.2, 4.1), at=3.45)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["attack"]["claimed_frame"], 103)

    def test_a_planted_offset_is_measured_and_fails_the_claim(self):
        res = edit.audiocheck(self.shifted, self.source, (3.2, 4.1), fade=2.0)
        self.assertFalse(res["ok"])
        self.assertAlmostEqual(res["offset"]["ms"], 120.0, delta=4.0)
        self.assertTrue(any("from where the template says it belongs" in p for p in res["problems"]), res["problems"])

    def test_a_dropout_is_named(self):
        res = edit.audiocheck(self.hole, self.source, (3.2, 4.1), frame=103, fade=2.0)
        self.assertFalse(res["ok"])
        self.assertEqual(res["rms"]["dropouts"], [1.0])
        self.assertTrue(any("dropout" in p for p in res["problems"]), res["problems"])

    def test_an_unfallen_fade_is_named(self):
        # The claimed fade spans 4.5–6.0 s, where the score is the plain tone throughout:
        # a fade claim over a stretch that never falls must fail.
        res = edit.audiocheck(self.nofade, self.source, (3.2, 4.1), fade=1.5)
        self.assertFalse(res["ok"])
        self.assertTrue(any("do not fade" in p for p in res["problems"]), res["problems"])

    def test_a_template_that_is_not_there_is_named_not_measured(self):
        res = edit.audiocheck(self.alien, self.source, (3.2, 4.1))
        self.assertFalse(res["ok"])
        self.assertTrue(any("was not found" in p for p in res["problems"]), res["problems"])

    def test_a_file_with_no_audio_is_refused_by_name(self):
        silent = make_clip(self.dir / "silent.mp4")
        with self.assertRaises(clip.ClipError) as cm:
            edit.audiocheck(silent, self.source, (3.2, 4.1))
        self.assertIn("no audio stream", str(cm.exception))

    def test_the_cli_surfaces_it(self):
        o, _ = cli("audiocheck", str(self.good), str(self.source), "--template", "3.2,4.1",
                   "--frame", "103", "--fade", "2", "--json")
        self.assertTrue(json.loads(o)["ok"])
        cli("audiocheck", str(self.shifted), str(self.source), "--template", "3.2,4.1",
            "--fade", "2", "--json", expect=1)
        cli("audiocheck", str(make_clip(self.dir / "silent2.mp4")), str(self.source),
            "--template", "3.2,4.1", "--json", expect=2)


def make_wav(path: Path, sig: np.ndarray, sr=48000) -> Path:
    """A WAV written from float samples, the make_score way (ffmpeg from raw stdin)."""
    subprocess.run([clip.ffmpeg_path(), "-v", "error", "-y", "-f", "f32le", "-ar", str(sr), "-ac", "1",
                    "-i", "-", "-c:a", "pcm_s16le", str(path)],
                   input=sig.astype(np.float32).tobytes(), check=True)
    return path


def band_db(path: Path, a: float, b: float, freq: float) -> float:
    """The level of one tone's band in a delivered file's soundtrack, in dB, measured from the
    decode: the FFT band around `freq` over the window [a, b]. Only differences between windows
    of the same file are read, so the band's absolute calibration cancels."""
    p = subprocess.run([clip.ffmpeg_path(), "-v", "error", "-i", str(path), "-map", "0:a:0",
                        "-ac", "1", "-ar", "44100", "-f", "f32le", "-"], capture_output=True, check=True)
    x = np.frombuffer(p.stdout, dtype=np.float32).astype(np.float64)
    seg = x[int(a * 44100):int(b * 44100)]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    freqs = np.fft.rfftfreq(len(seg), 1 / 44100)
    band = spec[(freqs >= freq * 0.8) & (freqs <= freq * 1.25)]
    level = np.sqrt(np.mean(band ** 2)) / (len(seg) / 2)
    return 20 * np.log10(max(level, 1e-9))


@needs_ffmpeg
class ClipsMix(unittest.TestCase):
    """Issue #2077: the mix — a bed laid under a voice, ducked where the voice speaks, hit at
    the cut points. The levels are read off the delivered file, never off the mix's own say-so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        self = cls
        sr = 48000
        t = np.arange(4 * sr) / sr
        voice = np.zeros(4 * sr)
        for a, b in ((0.5, 1.5), (2.5, 3.5)):
            voice[int(a * sr):int(b * sr)] = 0.6 * np.sin(2 * np.pi * 1000 * t[int(a * sr):int(b * sr)])
        self.voice_wav = make_wav(self.dir / "voice.wav", voice)
        self.voice = self.dir / "voice.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=4",
                  "-i", str(self.voice_wav), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                  "-c:a", "aac", str(self.voice)])
        self.bed = make_wav(self.dir / "bed.wav", 0.4 * np.sin(2 * np.pi * 200 * t))
        self.short_bed = make_wav(self.dir / "short-bed.wav",
                                  0.4 * np.sin(2 * np.pi * 200 * np.arange(1.5 * sr) / sr))
        self.long_bed = make_wav(self.dir / "long-bed.wav",
                                 0.4 * np.sin(2 * np.pi * 200 * np.arange(6 * sr) / sr))
        self.silent_bed = make_wav(self.dir / "silent-bed.wav", np.zeros(4 * sr))
        silent_wav = make_wav(self.dir / "silent-voice.wav", np.zeros(4 * sr))
        self.silent_voice = self.dir / "silent-voice.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=4",
                  "-i", str(silent_wav), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                  "-c:a", "aac", str(self.silent_voice)])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_bed_ducks_by_the_named_level_and_takes_its_hit(self):
        out, facts = edit.mix(self.voice, self.bed, self.dir / "m.mp4", duck=12.0, hits=[2.0])
        self.assertEqual(facts["bed_gain_min_db"], -12.0)   # the curve the mix applied
        self.assertEqual(facts["bed_gain_max_db"], 6.0)
        full = band_db(out, 0.1, 0.4, 200)                  # the bed alone, before any speech
        ducked = band_db(out, 1.0, 1.4, 200)                # mid-burst: the duck is fully in
        self.assertAlmostEqual(ducked - full, -12.0, delta=2.0)
        hit = band_db(out, 2.1, 2.3, 200)                   # the hit at 2.0 peaks at 2.2
        self.assertAlmostEqual(hit - full, 6.0, delta=2.5)
        spoken = band_db(out, 1.0, 1.4, 1000)               # the voice itself rides over it
        self.assertGreater(spoken - band_db(out, 0.1, 0.4, 1000), 20.0)

    def test_audiocheck_proves_the_mix(self):
        # A steady tone repeats every cycle, so its offset cannot be told apart
        # (issue #3033): this voice sweeps in pitch instead.
        sr = 48000
        t = np.arange(4 * sr) / sr
        voice = np.where((t >= 0.5) & (t < 1.5), 0.6 * np.sin(2 * np.pi * (300 + 700 * t) * t), 0.0)
        wav = make_wav(self.dir / "sweep.wav", voice)
        src = self.dir / "sweep.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=4",
                  "-i", str(wav), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(src)])
        out, _ = edit.mix(src, self.bed, self.dir / "m.mp4", duck=12.0)
        res = edit.audiocheck(out, wav, (0.6, 1.4))
        self.assertTrue(res["ok"], res["problems"])

    def test_a_short_bed_loops_and_a_long_one_trims(self):
        out, facts = edit.mix(self.voice, self.short_bed, self.dir / "ml.mp4")
        self.assertTrue(facts["bed_how"].startswith("looped"), facts)
        self.assertGreater(band_db(out, 3.7, 3.95, 200), -55.0)   # the bed is still there at the end
        _, facts = edit.mix(self.voice, self.long_bed, self.dir / "mt.mp4")
        self.assertTrue(facts["bed_how"].startswith("trimmed"), facts)

    def test_a_silent_bed_is_reported_and_the_mix_still_runs(self):
        out, facts = edit.mix(self.voice, self.silent_bed, self.dir / "ms.mp4")
        self.assertEqual(facts["bed_state"], "silent")
        self.assertTrue(edit.audio_info(out)["present"])
        o, _ = cli("mix", str(self.voice), str(self.silent_bed), "--out", str(self.dir / "mc.mp4"), "--json")
        self.assertTrue(json.loads(o)["audio"]["bed"].startswith("silent"))

    def test_a_silent_voice_ducks_nothing_and_is_reported(self):
        out, facts = edit.mix(self.silent_voice, self.bed, self.dir / "mv.mp4", duck=12.0)
        self.assertEqual(facts["voice_state"], "silent")
        early = band_db(out, 0.1, 0.4, 200)
        in_burst = band_db(out, 1.0, 1.4, 200)   # where a voice would speak, if it had one
        self.assertAlmostEqual(in_burst - early, 0.0, delta=1.5)

    def test_a_track_with_no_audio_is_refused_by_name(self):
        plain = make_clip(self.dir / "plain.mp4", sec=2)
        with self.assertRaises(clip.ClipError) as cm:
            edit.mix(plain, self.bed, self.dir / "x.mp4")
        self.assertIn("no audio stream", str(cm.exception))
        with self.assertRaises(clip.ClipError) as cm:
            edit.mix(self.voice, plain, self.dir / "x.mp4")
        self.assertIn("no audio stream", str(cm.exception))

    def test_a_hot_mix_is_scaled_and_the_scaling_is_named(self):
        sr = 48000
        t = np.arange(4 * sr) / sr
        hot_voice = make_wav(self.dir / "hot-voice.wav", 0.95 * np.sin(2 * np.pi * 1000 * t))
        hot = self.dir / "hot.mp4"
        clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=4",
                  "-i", str(hot_voice), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                  "-c:a", "aac", str(hot)])
        hot_bed = make_wav(self.dir / "hot-bed.wav", 0.95 * np.sin(2 * np.pi * 200 * t))
        out, facts = edit.mix(hot, hot_bed, self.dir / "mh.mp4", duck=0.0)
        self.assertLess(facts["scaled_db"], 0.0)
        self.assertLessEqual(facts["peak_db"], 0.0)

    def test_the_cli_surfaces_the_account_and_validates(self):
        o, _ = cli("mix", str(self.voice), str(self.bed), "--duck", "12", "--hit", "2",
                   "--out", str(self.dir / "cc.mp4"), "--json")
        res = json.loads(o)
        self.assertTrue(res["ok"])
        self.assertTrue(res["audio"]["voice"].startswith("present"))
        self.assertTrue(res["audio"]["bed"].startswith("present"))
        self.assertTrue(res["audio"]["output"].startswith("present"))
        self.assertEqual(res["duck_db"], 12.0)
        self.assertEqual(res["hits"], [2.0])
        self.assertTrue(res["result"]["audio"])
        cli("mix", str(self.voice), str(self.bed), "--hit", "9",
            "--out", str(self.dir / "cb.mp4"), "--json", expect=2)
        with self.assertRaises(ValueError):
            edit.mix(self.voice, self.bed, self.dir / "x.mp4", duck=-1.0)


@needs_ffmpeg
class ClipsTitle(unittest.TestCase):
    """Issue #2078: the title card — one line of the caller's type, animated by a named move
    and eased by a named curve. Every measure is read off the delivered file's decoded
    frames, never off the render's own say-so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def _card(self, name, **kw):
        kw.setdefault("size", (320, 180))
        kw.setdefault("fps", 12)
        kw.setdefault("dur", 1.0)
        kw.setdefault("hold", 0.5)
        return edit.title("The Deep", self.dir / name, **kw)

    def _ink(self, path, idx):
        """One decoded frame's ink (the pixels standing off the black card): how much of it
        there is, how wide it stands, where its mass sits, and how bright it burns."""
        d = self.dir / f"ink-{Path(path).stem}-{idx}"
        edit.seqextract(path, d, [idx])
        a = np.asarray(Image.open(d / f"frame-{idx:04d}.png").convert("RGB")).astype(int)
        top = np.abs(a).max(axis=2)
        ink = top > 40
        ys, xs = ink.nonzero()
        if not len(xs):
            return {"count": 0, "w": 0, "cy": -1.0, "mean": 0.0, "left": 0, "right": 0}
        return {"count": int(ink.sum()), "w": int(xs.max() - xs.min() + 1),
                "cy": float(ys.mean()), "mean": float(top[ink].mean()),
                "left": int(ink[:, :a.shape[1] // 3].sum()),
                "right": int(ink[:, 2 * a.shape[1] // 3:].sum())}

    def test_reveal_brings_the_letters_in_left_to_right(self):
        out, facts = self._card("reveal.mp4", move="reveal")
        self.assertEqual(facts["letters"], 7)
        self.assertEqual(self._ink(out, 0)["count"], 0)      # nothing revealed yet
        mid = self._ink(out, 5)                              # the left letters stand first
        self.assertGreater(mid["left"], 0)
        self.assertEqual(mid["right"], 0)                    # the right side has not started
        last = self._ink(out, 17)
        self.assertGreater(last["count"], mid["count"])      # the whole line has arrived
        self.assertGreater(last["right"], 0)

    def test_tracking_opens_the_gaps_and_the_ink_itself_does_not_grow(self):
        out, facts = self._card("tracking.mp4", move="tracking", tracking=12)
        self.assertEqual(facts["tracking_px"], 12)
        early, mid, last = self._ink(out, 1), self._ink(out, 7), self._ink(out, 17)
        self.assertLess(early["w"], mid["w"])
        self.assertLess(mid["w"], last["w"])
        self.assertGreater(last["w"] - early["w"], 60)       # seven gaps opening to 12 px
        for s in (early, mid, last):                         # the same letters throughout
            self.assertAlmostEqual(s["count"], last["count"], delta=last["count"] * 0.15)

    def test_slide_raises_the_line_into_place_and_the_tail_holds(self):
        out, _ = self._card("slide.mp4", move="slide")
        self.assertEqual(self._ink(out, 0)["count"], 0)      # faded out, below its place
        mid, rest = self._ink(out, 6), self._ink(out, 17)
        self.assertGreater(mid["cy"], rest["cy"] + 5)        # it started below where it rests
        self.assertLess(mid["mean"], rest["mean"] - 40)      # and faded in, not cut in
        held = self._ink(out, 13)                            # the finished card, held
        self.assertEqual(held["count"], rest["count"])
        self.assertAlmostEqual(held["cy"], rest["cy"], delta=1.0)

    def test_the_easing_curve_is_the_named_one(self):
        lin, _ = self._card("lin.mp4", move="tracking", tracking=12, ease_name="linear")
        smo, facts = self._card("smo.mp4", move="tracking", tracking=12, ease_name="smooth")
        self.assertEqual(facts["ease"], "smooth")
        # a quarter into the move the smooth curve (0.156 of the way) trails the linear one
        # (0.25), and the decoded frames say so: the linear card's line stands wider there
        self.assertGreater(self._ink(lin, 3)["w"], self._ink(smo, 3)["w"] + 4)

    def test_the_account_and_the_file_agree(self):
        out, facts = self._card("acct.mp4", move="reveal")
        got = edit.info(out)
        self.assertEqual((got["w"], got["h"]), (320, 180))
        self.assertEqual(got["fps"], 12.0)
        self.assertEqual(facts["frames"], 18)
        self.assertAlmostEqual(got["sec"], facts["sec"], delta=0.1)

    def test_refusals_by_name(self):
        with self.assertRaises(ValueError) as cm:
            edit.title("  ", self.dir / "x.mp4")
        self.assertIn("a title needs text", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            edit.title("Two\nlines", self.dir / "x.mp4")
        self.assertIn("one line", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            edit.title("The Deep", self.dir / "x.mp4", move="spin")
        self.assertIn("move is one of", str(cm.exception))
        with self.assertRaises(ValueError) as cm:
            edit.title("The Deep", self.dir / "x.mp4", ease_name="bounce")
        self.assertIn("easing must be one of", str(cm.exception))
        with self.assertRaises(ValueError):
            edit.title("The Deep", self.dir / "x.mp4", dur=0)

    def test_the_cli_surfaces_the_account_and_validates(self):
        o, _ = cli("title", "The Deep", "--move", "tracking", "--tracking", "12",
                   "--size", "320x180", "--fps", "12", "--dur", "1", "--hold", "0.5",
                   "--out", str(self.dir / "cc.mp4"), "--json")
        res = json.loads(o)
        self.assertTrue(res["ok"])
        self.assertEqual(res["move"], "tracking")
        self.assertEqual(res["tracking_px"], 12)
        self.assertEqual(res["result"]["w"], 320)
        cli("title", "The Deep", "--bg", "banana", "--out", str(self.dir / "cb.mp4"), expect=2)
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            cli("title", "The Deep", "--size", "320x180", "--fps", "12", "--dur", "0.4", "--hold", "0.2")
            self.assertTrue((self.dir / "dd-clip-out" / "the-deep-title.mp4").is_file())
        finally:
            os.chdir(cwd)


def loudness_of(path):
    """A file's (integrated LUFS, true peak dBTP) read off the file itself with the house
    measure — the delivered file's own numbers, never a tool's account of them."""
    m = measure_audio(path, sec=edit.audio_info(path)["sec"] or None)
    return m["integrated_lufs"], m["true_peak_dbtp"]


@needs_ffmpeg
class ClipsMaster(unittest.TestCase):
    """Issue #2073: the loudness master — a clip's soundtrack brought to a named target,
    its true peak held under a ceiling. Every level is read off the delivered file with
    the house measure, never off the master's own say-so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        self = cls
        sr = 48000
        t = np.arange(3 * sr) / sr

        def clip_with(sig, name):
            wav = make_wav(self.dir / f"{name}.wav", sig)
            out = self.dir / f"{name}.mp4"
            clip.run(["-f", "lavfi", "-i", "testsrc2=size=160x90:rate=12:duration=3",
                      "-i", str(wav), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                      "-c:a", "aac", str(out)])
            return out

        self.quiet = clip_with(0.05 * np.sin(2 * np.pi * 1000 * t), "quiet")
        self.loud = clip_with(0.8 * np.sin(2 * np.pi * 1000 * t), "loud")
        # Peaky: a near-silent bed and three very short full-scale bursts — the integrated
        # loudness sits far under the target while the true peak already crowds full scale,
        # so the ceiling must bind long before the target is reached.
        peaky = 0.01 * np.sin(2 * np.pi * 1000 * t)
        for at in (0.5, 1.5, 2.5):
            peaky[int(at * sr):int((at + 0.02) * sr)] = \
                0.99 * np.sin(2 * np.pi * 1000 * t[int(at * sr):int((at + 0.02) * sr)])
        self.peaky = clip_with(peaky, "peaky")
        self.silent = clip_with(np.zeros(3 * sr), "silent")
        self.noaudio = make_clip(self.dir / "noaudio.mp4", sec=3)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_a_quiet_clip_is_mastered_to_the_target_and_the_file_proves_it(self):
        before, _ = loudness_of(self.quiet)
        self.assertLess(before, -20.0)  # the fixture is quiet, so the master has work to do
        out, facts = edit.master(self.quiet, self.dir / "mq.mp4")
        after, _ = loudness_of(out)
        self.assertAlmostEqual(after, -14.0, delta=0.5)
        self.assertAlmostEqual(facts["after_lufs"], after, delta=0.2)
        self.assertAlmostEqual(facts["before_lufs"], before, delta=0.2)
        self.assertAlmostEqual(facts["gain_db"], -14.0 - before, delta=0.2)
        self.assertFalse(facts["ceiling_limited"])
        self.assertAlmostEqual(facts["miss_lu"], after - -14.0, delta=0.2)
        # The picture is the source's, frame for frame: a master changes the soundtrack.
        got = edit.frames(out, self.dir / "mfr", at=[0.2, 2.0])
        ref = edit.frames(self.quiet, self.dir / "mref", at=[0.2, 2.0])
        diff = lambda p, q: sum(abs(x - y) for a, b in zip(p.getdata(), q.getdata()) for x, y in zip(a, b))  # noqa: E731
        for g, r in zip(got, ref):
            self.assertEqual(diff(Image.open(self.dir / "mfr" / g).convert("RGB"),
                                  Image.open(self.dir / "mref" / r).convert("RGB")), 0)

    def test_a_loud_clip_is_mastered_down_and_its_peak_stays_under_the_ceiling(self):
        out, facts = edit.master(self.loud, self.dir / "ml.mp4")
        after, peak = loudness_of(out)
        self.assertLess(facts["gain_db"], 0.0)
        self.assertAlmostEqual(after, -14.0, delta=0.5)
        self.assertLessEqual(peak, -1.0 + 0.3)

    def test_a_named_target_is_the_one_hit(self):
        out, facts = edit.master(self.quiet, self.dir / "mt.mp4", target=-20.0)
        after, _ = loudness_of(out)
        self.assertEqual(facts["target_lufs"], -20.0)
        self.assertAlmostEqual(after, -20.0, delta=0.5)

    def test_the_ceiling_limits_the_gain_and_the_shortfall_is_named(self):
        before, peak = loudness_of(self.peaky)
        # The fixture's shape: the gain the target needs exceeds the room the ceiling leaves.
        self.assertGreater(-14.0 - before, -1.0 - peak)
        out, facts = edit.master(self.peaky, self.dir / "mp.mp4")
        self.assertTrue(facts["ceiling_limited"])
        self.assertAlmostEqual(facts["gain_db"], -1.0 - peak, delta=0.05)
        after, after_peak = loudness_of(out)
        self.assertLessEqual(after_peak, -1.0 + 0.3)
        self.assertLess(after, -14.0 - 0.5)  # the miss is real, and the facts name it
        self.assertAlmostEqual(facts["miss_lu"], after - -14.0, delta=0.2)
        self.assertLess(facts["miss_lu"], -0.5)

    def test_a_silent_soundtrack_and_a_missing_one_are_refused_by_name(self):
        with self.assertRaises(clip.ClipError) as cm:
            edit.master(self.silent, self.dir / "ms.mp4")
        self.assertIn("silent", str(cm.exception))
        with self.assertRaises(clip.ClipError) as cm:
            edit.master(self.noaudio, self.dir / "mn.mp4")
        self.assertIn("no audio stream", str(cm.exception))
        with self.assertRaises(ValueError):
            edit.master(self.quiet, self.dir / "mx.mp4", ceiling=0.5)

    def test_the_cli_surfaces_the_account_and_a_miss_fails(self):
        o, _ = cli("master", str(self.quiet), "--out", str(self.dir / "cq.mp4"), "--json")
        res = json.loads(o)
        self.assertTrue(res["ok"])
        self.assertEqual(res["target_lufs"], -14.0)
        self.assertGreater(res["gain_db"], 0.0)
        self.assertAlmostEqual(res["after_lufs"], -14.0, delta=0.5)
        self.assertTrue(res["result"]["audio"])
        cli("master", str(self.peaky), "--out", str(self.dir / "cp.mp4"), "--json", expect=1)
        cli("master", str(self.noaudio), "--out", str(self.dir / "cn.mp4"), "--json", expect=2)


class WithoutFFmpeg(unittest.TestCase):
    def test_a_plain_message_and_exit_3(self):
        code = "import sys\nfrom depthdriver.cli.main import main\nsys.exit(main(sys.argv[1:]))\n"
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "PYTHONPATH": str(REPO), "PATH": d}
            env.pop("DD_FFMPEG", None)
            env.pop("DD_FFPROBE", None)
            r = subprocess.run([sys.executable, "-c", code, "clip", "info", "x.mp4"], capture_output=True, text=True, env=env, cwd=d)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertIn("ffmpeg", r.stderr.lower())
            self.assertIn("DD_FFMPEG", r.stderr)
            r = subprocess.run([sys.executable, "-c", code, "clip", "info", "x.mp4", "--json"], capture_output=True, text=True, env=env, cwd=d)
            self.assertEqual((r.returncode, json.loads(r.stdout)["error"]), (3, "needs_ffmpeg"))
            r = subprocess.run([sys.executable, "-c", code, "img", "info", "x.png"], capture_output=True, text=True, env=env, cwd=d)
            self.assertNotEqual(r.returncode, 3)         # the picture tools never need it

    def test_the_env_variable_points_at_a_program(self):
        with mock_env(DD_FFMPEG="/no/such/ffmpeg"):
            self.assertFalse(clip.have_ffmpeg())
            with self.assertRaises(clip.NeedsFFmpeg):
                clip.ffmpeg_path()


class mock_env:
    def __init__(self, **kw):
        self.kw, self.old = kw, {}

    def __enter__(self):
        for k, v in self.kw.items():
            self.old[k] = os.environ.get(k)
            os.environ[k] = v

    def __exit__(self, *a):
        for k, v in self.old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


@needs_ffmpeg
class SeqExtract(TempDirCase):
    """dd clip seqextract (issue #1090): frames by index, counted by a sequential decode."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def _joined_size(self) -> Path:
        """The hazard fixture: two 24-frame parts joined by stream copy, the second taller than
        the first (160x90, then 160x120), so the file's parameters change mid-stream at frame 24."""
        a = make_indexed_segment(self.dir / "sa.mp4", self.dir / "fa", 0, 24, "160x90")
        b = make_indexed_segment(self.dir / "sb.mp4", self.dir / "fb", 24, 24, "160x120")
        return join_by_copy([a, b], self.dir / "joined.mp4", self.dir / "list.txt")

    def assert_frame_is(self, png: Path, n: int):
        with Image.open(png) as im:
            mean = np.asarray(im.convert("RGB"), dtype=np.int32).reshape(-1, 3).mean(axis=0)
        want = np.array(frame_colour(n))
        self.assertTrue(bool(np.all(np.abs(mean - want) <= 8)),
                        f"{png.name}: mean colour {mean} is not frame {n}'s {want}")

    def test_the_hazard_join_extracts_the_exact_frames_by_index(self):
        # A frame-counting filter cannot pass this fixture: measured on a join built exactly this
        # way, trim=end_frame=24 lets all 48 frames through (its counter restarts at the size
        # change) and select=eq(n,30) returns nothing at all (neither part's count reaches 30) —
        # so a filter-based extractor serves the wrong frames past the seam, or none. The indexes
        # below straddle the seam at 24 and run to the last frame, and each extracted PNG is
        # checked two ways: against the colour the fixture built into that frame, and byte for
        # byte against a sequential ground-truth decode done here in the test.
        joined = self._joined_size()
        self.assertEqual(edit.frame_count(joined), 48)
        want = [0, 23, 24, 30, 47]
        res = edit.seqextract(joined, self.dir / "out", want)
        self.assertEqual(res["frames"], want)
        p = subprocess.run([clip.ffmpeg_path(), "-v", "error", "-i", str(joined),
                            "-fps_mode", "passthrough",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        fsz = 160 * 90 * 3
        self.assertEqual(len(p.stdout) % fsz, 0)
        truth = [np.frombuffer(p.stdout[i:i + fsz], dtype=np.uint8).reshape(90, 160, 3)
                 for i in range(0, len(p.stdout), fsz)]
        self.assertEqual(len(truth), 48)
        for n in want:
            png = self.dir / "out" / f"frame-{n:04d}.png"
            self.assert_frame_is(png, n)
            with Image.open(png) as im:
                self.assertTrue(np.array_equal(np.asarray(im.convert("RGB")), truth[n]),
                                f"frame {n} differs from the ground-truth decode")

    def test_a_rate_change_join_extracts_true_indexes(self):
        # The hazard in its other parameter: one size, the second part at another rate (10 fps,
        # then 30). A decode under the default frame sync drops decoded frames to fit the
        # timestamp grid — 62 of this file's 80 frames are served that way — so the counting has
        # to pass every decoded frame through. The colours the fixture built in are the truth.
        a = make_indexed_segment(self.dir / "ra.mp4", self.dir / "fra", 0, 20, "160x90", rate=10)
        b = make_indexed_segment(self.dir / "rb.mp4", self.dir / "frb", 20, 60, "160x90", rate=30)
        joined = join_by_copy([a, b], self.dir / "joined-rate.mp4", self.dir / "list2.txt")
        self.assertEqual(edit.frame_count(joined), 80)
        res = edit.seqextract(joined, self.dir / "out", [0, 19, 20, 79])
        self.assertEqual(res["frames"], [0, 19, 20, 79])
        for n in (0, 19, 20, 79):
            self.assert_frame_is(self.dir / "out" / f"frame-{n:04d}.png", n)

    def test_first_and_last_frames_of_a_plain_clip(self):
        src = make_indexed_segment(self.dir / "plain.mp4", self.dir / "fp", 0, 12, "160x90")
        res = edit.seqextract(src, self.dir / "out", [11, 0])  # unordered: the report is in index order
        self.assertEqual(res["frames"], [0, 11])
        self.assert_frame_is(self.dir / "out" / "frame-0000.png", 0)
        self.assert_frame_is(self.dir / "out" / "frame-0011.png", 11)

    def test_an_index_past_the_end_is_named_with_the_count(self):
        joined = self._joined_size()
        with self.assertRaisesRegex(edit.ClipError, r"frame 500 is past the end.*48 frames"):
            edit.seqextract(joined, self.dir / "out", [500])
        with self.assertRaisesRegex(edit.ClipError, r"frame 60, 500 are past the end.*48 frames"):
            edit.seqextract(joined, self.dir / "out", [47, 60, 500])

    def test_no_index_and_a_negative_index_are_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "at least one frame index"):
            edit.seqextract(self.dir / "none.mp4", self.dir / "out", [])
        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            edit.seqextract(self.dir / "none.mp4", self.dir / "out", [-1])

    def test_the_cli_surfaces_it(self):
        joined = self._joined_size()
        text, _ = cli("seqextract", str(joined), "24", "30", "--out", str(self.dir / "cli-out"), "--json")
        got = json.loads(text)
        self.assertTrue(got["ok"])
        self.assertEqual(got["indexes"], [24, 30])
        self.assert_frame_is(self.dir / "cli-out" / "frame-0024.png", 24)
        self.assert_frame_is(self.dir / "cli-out" / "frame-0030.png", 30)
        cli("seqextract", str(joined), "500", "--json", expect=2)
        cli("seqextract", str(joined), "soon", expect=2)


GOLD = (255, 210, 63)  # the banner's colour class, calibrated the way FIX-RECORD.md records: a target colour, a tolerance, a band
SIG_BG = (24, 24, 32)  # a background far from the signature on every channel


def make_signature_clip(path: Path, frames_dir: Path, total: int, present=(), strays=()) -> Path:
    """A lossless clip whose frames are a flat background, with the signature drawn into the frames
    named in `present` (a 40x10 block at (60, 10): 400 pixels) and into the frames named in
    `strays` (three 4x4 blocks: 48 pixels). The blocks are 4x4 or larger because the decoded
    counts must be the drawn counts, exactly. The clip is stored as lossless RGB, because a
    YUV round trip shifts edge pixels on some ffmpeg builds (issue #3033)."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    for k in range(total):
        im = Image.new("RGB", (160, 90), SIG_BG)
        px = im.load()
        if k in present:
            for y in range(10, 20):
                for x in range(60, 100):
                    px[x, y] = GOLD
        if k in strays:
            for bx in (0, 8, 16):
                for y in range(80, 84):
                    for x in range(bx, bx + 4):
                        px[x, y] = GOLD
        im.save(frames_dir / f"f{k:03d}.png")
    clip.run(["-framerate", "12", "-i", str(frames_dir / "f%03d.png"),
              "-c:v", "libx264rgb", "-qp", "0", "-pix_fmt", "rgb24", str(path)])
    return path


@needs_ffmpeg
class SigScan(TempDirCase):
    """dd clip sigscan (issue #1088): a colour signature counted in every frame — the Video B
    method from FIX-RECORD.md, where the banner was bounded to session frames 549-613 and the
    shipped trailer's proof was a maximum of 0 across every frame."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def test_a_signature_in_a_known_range_reports_exactly_that_range(self):
        src = make_signature_clip(self.dir / "sig.mp4", self.dir / "fs", 30, present=range(10, 20))
        res = edit.sigscan(src, GOLD)
        self.assertEqual(res["frames"], 30)
        self.assertEqual(res["counts"], [0] * 10 + [400] * 10 + [0] * 10)
        self.assertFalse(res["clean"])
        self.assertEqual(res["max"], 400)
        self.assertEqual(res["max_frame"], 10)
        self.assertEqual(len(res["present"]), 1, res)
        run = res["present"][0]
        self.assertEqual((run["from"], run["to"], run["peak"], run["peak_frame"]), (10, 19, 400, 10))
        self.assertIn("frames 10–19", res["note"])

    def test_a_clean_clip_reports_clean_with_a_zero_max(self):
        # The shipped-trailer proof: every frame scanned, the highest count anywhere is 0.
        src = make_signature_clip(self.dir / "clean.mp4", self.dir / "fc", 24)
        res = edit.sigscan(src, GOLD)
        self.assertTrue(res["clean"], res)
        self.assertEqual(res["max"], 0)
        self.assertEqual(res["present"], [])
        self.assertEqual(res["counts"], [0] * 24)
        self.assertIn("clean:", res["note"])

    def test_a_single_frame_flash_is_caught(self):
        # The scan is every frame, not a sampling: a signature that exists for exactly one frame
        # of twenty is present in the report, in that frame.
        src = make_signature_clip(self.dir / "flash.mp4", self.dir / "ff", 20, present=(7,))
        res = edit.sigscan(src, GOLD)
        self.assertFalse(res["clean"])
        self.assertEqual([(r["from"], r["to"]) for r in res["present"]], [(7, 7)])
        self.assertEqual(res["counts"][7], 400)
        self.assertEqual(sum(res["counts"]), 400)

    def test_the_floor_decides_what_counts_as_present(self):
        # A few stray signature pixels are noise the calibration sets a floor against: under the
        # floor the clip reads clean, and the maximum is still reported honestly either way.
        src = make_signature_clip(self.dir / "stray.mp4", self.dir / "ft", 16, strays=(5,))
        res = edit.sigscan(src, GOLD)
        self.assertFalse(res["clean"])
        self.assertEqual(res["max"], 48)
        self.assertEqual([(r["from"], r["to"]) for r in res["present"]], [(5, 5)])
        floored = edit.sigscan(src, GOLD, floor=64)
        self.assertTrue(floored["clean"], floored)
        self.assertEqual(floored["max"], 48)
        self.assertEqual(floored["present"], [])

    def test_a_box_restricts_the_count_to_the_band(self):
        # The production detector counted its band (the banner's top-centre strip), not the whole
        # frame: a signature outside the box is not counted, and inside it, it is.
        src = make_signature_clip(self.dir / "band.mp4", self.dir / "fb", 10, present=range(10))
        bottom = edit.sigscan(src, GOLD, box=edit.parse_box("0,45,160,45", 160, 90))
        self.assertTrue(bottom["clean"], bottom)
        self.assertEqual(bottom["box"], [0, 45, 160, 45])
        top = edit.sigscan(src, GOLD, box=edit.parse_box("0,0,160,45", 160, 90))
        self.assertFalse(top["clean"])
        self.assertEqual([(r["from"], r["to"]) for r in top["present"]], [(0, 9)])

    def test_the_cli_fails_the_check_when_the_signature_is_present(self):
        src = make_signature_clip(self.dir / "cli.mp4", self.dir / "fl", 30, present=range(10, 20))
        text, _ = cli("sigscan", str(src), "--near", "#ffd23f", "--json", expect=1)
        got = json.loads(text)
        self.assertFalse(got["clean"])
        self.assertEqual(got["max"], 400)
        self.assertEqual([(r["from"], r["to"]) for r in got["present"]], [(10, 19)])
        text, _ = cli("sigscan", str(src), "--near", "#ffd23f", "--floor", "500", "--json")
        self.assertTrue(json.loads(text)["clean"])
        clean = make_signature_clip(self.dir / "cli-clean.mp4", self.dir / "flc", 12)
        text, _ = cli("sigscan", str(clean), "--near", "#ffd23f", "--json")
        self.assertTrue(json.loads(text)["clean"])


def span_colour(path: Path, start: float, end: float) -> tuple[float, float, float]:
    """The mean colour of a delivered file over [start, end), measured off its decode (thumbnails
    at 8 a second, the continuity sampling) — the colourmatch tests read the file, never the
    tool's own account of it."""
    p = subprocess.run([clip.ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-i", str(path),
                        "-vf", "fps=8,scale=64:36,format=rgb24", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    raw = np.frombuffer(p.stdout, dtype=np.uint8)
    n = raw.size // (64 * 36 * 3)
    frames = raw[:n * 64 * 36 * 3].reshape(n, 64 * 36, 3).astype(np.float64)
    sel = [frames[k] for k in range(n) if start <= k / 8 < end]
    return tuple(float(c) for c in np.mean(sel, axis=(0, 1)))


@needs_ffmpeg
class ClipsColourmatch(unittest.TestCase):
    """Issue #2076: the colour match — continuity reads palette drift and corrects none of it.
    The palettes are read off the delivered files (span_colour), never off the match's say-so."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls._tmp.name)
        self = cls
        a = make_scene(self.dir / "ca.mp4", colour="0x7A5A40")
        b = make_scene(self.dir / "cb.mp4", colour="0x4A5A78", move="x=70:y='if(gt(t,3),0,5+t*30)'")
        self.two = edit.join([a, b], self.dir / "two-drifted.mp4")
        self.master = make_scene(self.dir / "master.mp4", colour="0x3F7A3F", sec=3)
        img = Image.new("RGB", (64, 64), (200, 180, 60))
        for x in range(32, 64):
            for y in range(64):
                img.putpixel((x, y), (40, 60, 120))
        self.frame_ref = self.dir / "ref.png"
        img.save(self.frame_ref)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_scenes_are_matched_onto_the_first_scene(self):
        out, facts = edit.colourmatch(self.two, self.dir / "matched.mp4")
        self.assertEqual(facts["target"]["from"], "the clip's first scene")
        self.assertEqual(len(facts["scenes"]), 2, facts)
        first, second = facts["scenes"]
        self.assertLess(first["dist"], 1.0)          # the anchor stands on its own footing
        self.assertGreater(second["dist"], 20.0)     # the drift was real, in the read's own numbers
        # Measured off the delivered file: the second scene now stands where the first one does.
        want = span_colour(out, 0.0, 2.0)
        got = span_colour(out, 2.0, 4.0)
        for c in range(3):
            self.assertAlmostEqual(got[c], want[c], delta=9.0)
        self.assertLess(second["after_dist"], 6.0)
        self.assertLess(second["after_dist"], second["dist"])

    def test_a_reference_clip_sets_the_footing(self):
        out, facts = edit.colourmatch(self.two, self.dir / "to-master.mp4", ref=self.master)
        self.assertEqual(facts["target"]["from"], f"the clip {self.master.name}")
        want = span_colour(self.master, 0.0, 3.0)
        for start in (0.0, 2.0):
            got = span_colour(out, start, start + 2.0)
            for c in range(3):
                self.assertAlmostEqual(got[c], want[c], delta=9.0)
        for scene in facts["scenes"]:
            self.assertLess(scene["after_dist"], scene["dist"])

    def _footing_case(self, name, move, want):
        one = make_scene(self.dir / f"{name}.mp4", colour="0x7A5A40", sec=2, move=move)
        out, facts = edit.colourmatch(one, self.dir / f"{name}-matched.mp4", ref=self.frame_ref)
        self.assertEqual(facts["target"]["colour"], [120, 120, 90])
        got = span_colour(out, 0.0, 2.0)
        for c, w in enumerate(want):
            self.assertAlmostEqual(got[c], w, delta=9.0)

    def test_a_reference_frame_sets_the_footing_block_gone_at_once(self):
        # Issue #2871's settlement, form one: the block driven by frame count — 30 a frame
        # at the fixture's 12 a second (360 a second in t, the bound parking it past the
        # edge), out of the frame by frame 5. The expectation stands as tuned: the case
        # judges the match where the bright block barely figures.
        self._footing_case("footing-frame-count", "x='clip(10+360*t,0,160)':y=35", (120, 120, 90))

    def test_a_reference_frame_sets_the_footing_block_resident(self):
        # Issue #2871's settlement, form two: the fixture's stated seconds trajectory, the
        # block resident throughout. The expectation is re-tuned to this scene's own
        # measured footing — (111.8, 109.3, 85.9) off the delivered file: colourmatch's
        # std-driven gain clips the resident white block and the matched span lands there.
        # The case judges the match as it honestly performs with a small resident bright
        # block in the picture. Neither form is the fixture's single truth.
        self._footing_case("footing-seconds", "x='clip(10+t*30,0,140)':y=35", (112, 109, 86))

    def test_a_flat_scene_takes_the_offset_only(self):
        # A solid scene has no spread to match: its gains stand at 1 and its mean still lands
        # on the footing — an unclamped gain would manufacture spread out of codec noise.
        flat = self.dir / "flat.mp4"
        clip.run(["-f", "lavfi", "-i", "color=c=0xB03A2E:size=160x90:rate=12:duration=2",
                  "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(flat)])
        _out, facts = edit.colourmatch(flat, self.dir / "flat-matched.mp4", ref=self.master)
        scene = facts["scenes"][0]
        self.assertEqual(scene["gain"], [1.0, 1.0, 1.0], scene)
        self.assertLess(scene["after_dist"], 6.0)

    def test_strength_zero_is_identity_and_strength_is_bounded(self):
        out, _facts = edit.colourmatch(self.two, self.dir / "untouched.mp4", strength=0.0)
        before = span_colour(self.two, 2.0, 4.0)
        after = span_colour(out, 2.0, 4.0)
        for c in range(3):
            self.assertAlmostEqual(after[c], before[c], delta=6.0)
        for bad in (-0.1, 1.1):
            with self.assertRaises(ValueError):
                edit.colourmatch(self.two, self.dir / "x.mp4", strength=bad)

    def test_a_blended_join_matches_its_settled_scenes(self):
        a = make_scene(self.dir / "ba.mp4", colour="0x7A5A40")
        b = make_scene(self.dir / "bb.mp4", colour="0x4A5A78", move="x=70:y='if(gt(t,3),0,5+t*30)'")
        blended = edit.join([a, b], self.dir / "blended-drift.mp4", fade=0.5, transition="fade")
        _out, facts = edit.colourmatch(blended, self.dir / "blended-matched.mp4")
        self.assertEqual(len(facts["scenes"]), 2, facts)
        for scene in facts["scenes"]:
            self.assertLess(scene["after_dist"], 6.0, scene)

    def test_the_soundtrack_is_carried(self):
        tone = make_tone_clip(self.dir / "tone.mp4", sec=2)
        out, _facts = edit.colourmatch(tone, self.dir / "tone-matched.mp4", ref=self.frame_ref)
        self.assertTrue(edit.audio_info(out)["present"])

    def test_the_cli_surfaces_it(self):
        o, _ = cli("colourmatch", str(self.two), "--out", str(self.dir / "cli.mp4"), "--json")
        got = json.loads(o)
        self.assertEqual(len(got["scenes"]), 2, got)
        self.assertTrue(Path(got["outputs"][0]).is_file())
        cli("colourmatch", str(self.two), "--strength", "2", "--json", expect=2)


def make_solid_segment(path: Path, frames_dir: Path, colour, count=24, size="160x90", rate=12) -> Path:
    """A segment of one flat colour, encoded losslessly — its decoded frames are that colour."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    w, h = (int(x) for x in size.split("x"))
    for k in range(count):
        Image.new("RGB", (w, h), colour).save(frames_dir / f"f{k:03d}.png")
    clip.run(["-framerate", str(rate), "-i", str(frames_dir / "f%03d.png"),
              "-c:v", "libx264", "-qp", "0", "-pix_fmt", "yuv420p", str(path)])
    return path


@needs_ffmpeg
class ClipsJoinFrames(TempDirCase):
    """Issue #1091: verify_join measures the frames at a join against their sources — the boundary
    classification, the source diffs, and the exit-frame contract ported from the Video B
    production's join verification. Before the port, verify_join (issue #1377) measured where a
    boundary sits and how long each part runs, but never what the frames there are: a part swapped
    for different content of the same length verified green."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.a = make_scene(self.dir / "a.mp4", colour="red")
        self.b = make_scene(self.dir / "b.mp4", colour="blue", move="x=70:y='if(gt(t,3),0,5+t*30)'")

    def test_a_clean_join_passes_all_three_frame_measures(self):
        out = edit.join([self.a, self.b], self.dir / "j.mp4")
        last = edit.frame_count(out) - 1
        got = edit.seqextract(out, self.dir / "exit", [last])
        contract = Path(got["outputs"][0])
        res = edit.verify_join(out, exit_frame=contract)
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(res["samples"], res)
        self.assertTrue(all(s["ok"] for s in res["samples"]), res["samples"])
        boundary = res["boundaries"][0]
        rows = boundary["classification"]["frames"]
        self.assertTrue(boundary["classification"]["ok"], boundary)
        self.assertEqual([r["side"] for r in rows], [1] * 5 + [2] * 5, rows)
        self.assertTrue(all(r["clean"] for r in rows), rows)
        self.assertEqual(res["exit"]["max"], 0, res["exit"])
        self.assertTrue(res["exit"]["ok"])

    def test_a_crossfades_frames_are_diffed_but_not_classified(self):
        out = edit.join([self.a, self.b], self.dir / "jf.mp4", fade=0.5, transition="fade")
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(res["samples"], res)
        self.assertIn("crossfade", res["boundaries"][0]["note"])

    def test_a_planted_blend_frame_at_a_cut_is_named(self):
        # One blend frame (half red, half blue) spliced between the two segments by stream copy,
        # under a manifest that claims a plain two-part cut: the frame belongs to neither side.
        seg_a = make_solid_segment(self.dir / "sa.mp4", self.dir / "fa", (255, 0, 0))
        seg_x = make_solid_segment(self.dir / "sx.mp4", self.dir / "fx", (128, 0, 128), count=1)
        seg_b = make_solid_segment(self.dir / "sb.mp4", self.dir / "fb", (0, 0, 255))
        out = join_by_copy([seg_a, seg_x, seg_b], self.dir / "blend.mp4", self.dir / "list.txt")
        manifest = {"tool": "join", "version": 1, "output": out.name, "fade": 0.0,
                    "transition": "fade", "total": 4.0,
                    "parts": [{"index": 1, "source": str(seg_a), "sec": 2.0, "start": 0.0,
                               "end": 2.0, "fade_in": 0.0, "fade_out": 0.0},
                              {"index": 2, "source": str(seg_b), "sec": 2.0, "start": 2.0,
                               "end": 4.0, "fade_in": 0.0, "fade_out": 0.0}],
                    "audio": {"state": "none", "note": "no part carries audio"}}
        edit.join_manifest_path(out).write_text(json.dumps(manifest))
        res = edit.verify_join(out)
        self.assertFalse(res["ok"])
        self.assertTrue(any("frame 24" in p and "neither side's frame" in p
                            for p in res["problems"]), res["problems"])
        rows = {r["frame"]: r for r in res["boundaries"][0]["classification"]["frames"]}
        self.assertFalse(rows[24]["clean"], rows[24])
        self.assertTrue(all(r["clean"] for n, r in rows.items() if n != 24), rows)
        bad = [s for s in res["samples"] if not s["ok"]]
        self.assertEqual([s["frame"] for s in bad], [24], res["samples"])

    def test_a_swapped_body_segment_is_named_by_its_frames(self):
        # The production failure shape: the joined file rebuilt with a different middle segment
        # of the same length, the original manifest kept. Every length and splice still verifies;
        # only the frames give it away.
        c = make_scene(self.dir / "c.mp4", colour="green", move="x=120:y='clip(60-t*20,0,70)'")
        out = edit.join([self.a, self.b, c], self.dir / "jm.mp4")
        other_b = make_scene(self.dir / "b2.mp4", colour="purple", move="x=30:y=10")
        swapped = edit.join([self.a, other_b, c], self.dir / "jm-swapped.mp4")
        out.write_bytes(swapped.read_bytes())
        res = edit.verify_join(out)
        self.assertFalse(res["ok"])
        self.assertTrue(any("neither side's frame" in p for p in res["problems"]), res["problems"])
        self.assertTrue(any("differs from its source frame" in p for p in res["problems"]),
                        res["problems"])
        self.assertTrue(all("frame" in p for p in res["problems"]), res["problems"])

    def test_the_exit_frame_contract(self):
        out = edit.join([self.a, self.b], self.dir / "je.mp4")
        last = edit.frame_count(out) - 1
        got = edit.seqextract(out, self.dir / "exit2", [last])
        contract = Path(got["outputs"][0])
        res = edit.verify_join(out, exit_frame=contract)
        self.assertTrue(res["ok"], res["problems"])
        text, _ = cli("verify", str(out), "--exit-frame", str(contract), "--json")
        self.assertTrue(json.loads(text)["ok"])
        # The same join with a different tail segment: its own manifest is consistent and its
        # frames match its own sources — only the contract names it.
        other_b = make_scene(self.dir / "b3.mp4", colour="purple", move="x=30:y=10")
        other = edit.join([self.a, other_b], self.dir / "je2.mp4")
        res = edit.verify_join(other)
        self.assertTrue(res["ok"], res["problems"])
        res = edit.verify_join(other, exit_frame=contract)
        self.assertFalse(res["ok"])
        self.assertFalse(res["exit"]["ok"])
        self.assertGreater(res["exit"]["max"], 0, res["exit"])
        self.assertTrue(any("exit frame" in p for p in res["problems"]), res["problems"])
        text, _ = cli("verify", str(other), "--exit-frame", str(contract), "--json", expect=1)
        self.assertFalse(json.loads(text)["ok"])


@needs_ffmpeg
class ClipsFrameTrim(TempDirCase):
    """Issue #2839: a trim owed to the frame, not the second. The specimen
    was a 214-frame clip owed 213: the excess is one frame (0.0417 s at
    24 fps), no seconds value names the cut, and the timestamp form wrote
    the clip back unchanged. The frame form names the span [start, end)
    in frames and the delivered file is counted to hold exactly it."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.a = make_solid_segment(self.dir / "a.mp4", self.dir / "fa",
                                    (200, 30, 30), count=24, rate=12)

    def test_a_frame_trim_keeps_exactly_the_named_span(self):
        out, acct = edit.trim_frames(self.a, 2, 20, self.dir / "t.mp4")
        self.assertEqual(acct, {"start_frame": 2, "end_frame": 20, "frames": 18})
        self.assertEqual(edit.frame_count(out), 18)

    def test_a_one_frame_trim_is_expressible(self):
        out, acct = edit.trim_frames(self.a, 0, 23, self.dir / "t.mp4")
        self.assertEqual(acct["frames"], 23)
        self.assertEqual(edit.frame_count(out), 23)

    def test_bounds_are_held_to_the_clips_counted_frames(self):
        with self.assertRaisesRegex(ValueError, "holds 24 frames"):
            edit.trim_frames(self.a, 0, 25, self.dir / "t.mp4")
        with self.assertRaisesRegex(ValueError, "end_frame must come after start_frame"):
            edit.trim_frames(self.a, 5, 5, self.dir / "t.mp4")

    def test_the_cli_frame_form_and_its_refusals(self):
        o, _ = cli("trim", str(self.a), "--end-frame", "20", "--out",
                   str(self.dir / "t.mp4"), "--json")
        got = json.loads(o)
        self.assertTrue(got["ok"])
        self.assertEqual(got["frames"], {"start_frame": 0, "end_frame": 20, "frames": 20})
        cli("trim", str(self.a), "--end", "1", "--end-frame", "20",
            "--out", str(self.dir / "t.mp4"), expect=2)  # the two forms do not mix
        cli("trim", str(self.a), "--start-frame", "3",
            "--out", str(self.dir / "t.mp4"), expect=2)  # a frame trim names its end


@needs_ffmpeg
class ClipsVerifyHonesty(TempDirCase):
    """Issue #2838: verify_join's picture-level checks run, and the verdict
    never covers a check that did not run. The specimen: a 36-part join
    whose sources stood on disk at the manifest's own absolute paths,
    read by every part as "not on disk" with all boundary frames
    unchecked and `ok` still true — the frame read named an option the
    standing ffmpeg no longer takes, the decode died, and the failure
    was folded into the missing-source note."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)
        self.a = make_solid_segment(self.dir / "a.mp4", self.dir / "fa",
                                    (200, 30, 30), count=24, rate=12)
        self.b = make_solid_segment(self.dir / "b.mp4", self.dir / "fb",
                                    (30, 30, 200), count=24, rate=12)
        self.out = edit.join([self.a, self.b], self.dir / "j.mp4")

    def test_the_frame_checks_run_on_a_clean_join(self):
        res = edit.verify_join(self.out)
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(res["samples"], res)
        self.assertTrue(all(s["ok"] for s in res["samples"]))
        self.assertIn("classification", res["boundaries"][0])
        self.assertEqual(res["unchecked"], [])

    def test_a_source_gone_from_disk_is_named_unchecked_not_covered(self):
        self.b.unlink()
        res = edit.verify_join(self.out)
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(any("not on disk" in u for u in res["unchecked"]), res["unchecked"])

    def test_a_source_that_will_not_decode_is_a_problem_with_its_ground(self):
        real = edit._presented

        def flaky(path, w, h, fps, half):
            if Path(path) == self.b:
                raise edit.ClipError("cannot decode the frames: a planted failure")
            return real(path, w, h, fps, half)

        with mock.patch.object(edit, "_presented", flaky):
            res = edit.verify_join(self.out)
        self.assertFalse(res["ok"])
        named = [p for p in res["problems"] if "could not be decoded" in p]
        self.assertTrue(named, res["problems"])
        self.assertIn("a planted failure", named[0])
        notes = " ".join(b.get("note", "") for b in res["boundaries"])
        self.assertNotIn("not on disk", notes)


@needs_ffmpeg
class ClipsVerifyShortParts(TempDirCase):
    """Issue #2907: the boundary machinery against parts shorter than the classification
    window (0.4 s) and nearer a neighbouring boundary than the tolerance (0.25 s). The
    specimen is DD #2838's bounded six-part verify: two legitimate 5-frame parts at
    24 fps, whose preceding boundary's window ran past the short part into the next and
    accused its frames there, whose own readable cut the splice search dropped against
    the neighbouring claim, and whose first frame was sampled as the previous part's
    last because a splice time counted from the decode's seek rounded to the nearest
    frame instead of the first frame at or after it. The manifests below are written
    in the join's own form — cumulative probed seconds, so a claimed start stands a
    fraction of a frame past the frame it names, as the specimen's did."""

    def setUp(self):
        super().setUp()
        self.dir = Path(self.td.name)

    def _part(self, index, source, sec, start):
        return {"index": index, "source": str(source), "sec": sec, "start": start,
                "end": round(start + sec, 3), "fade_in": 0.0, "fade_out": 0.0}

    def _manifest(self, out, parts, total):
        manifest = {"tool": "join", "version": 1, "output": out.name, "fade": 0.0,
                    "transition": "fade", "total": total, "parts": parts,
                    "audio": {"state": "none", "note": "no part carries audio"}}
        edit.join_manifest_path(out).write_text(json.dumps(manifest))

    def test_a_lagging_splice_time_anchors_at_the_next_parts_first_frame(self):
        # The cut stands at frame 100 (4.167 s); the manifest claims it at 4.179 s and
        # the splice search's seek is not frame-aligned, so the measured splice time
        # lags the cut's later frame by 0.7 of a frame — the frame nearest it is part
        # 1's last. The anchor is the first frame at or after the splice time, frame
        # 100: part 1's last frame is never sampled as part 2's first.
        a = make_solid_segment(self.dir / "a.mp4", self.dir / "fa", (255, 0, 0),
                               count=100, rate=24)
        b = make_solid_segment(self.dir / "b.mp4", self.dir / "fb", (0, 0, 255),
                               count=30, rate=24)
        out = join_by_copy([a, b], self.dir / "j.mp4", self.dir / "list.txt")
        self._manifest(out, [self._part(1, a, 4.179, 0.0),
                             self._part(2, b, 1.25, 4.179)], 5.429)
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["boundaries"][0]["frame"], 100, res["boundaries"])
        self.assertEqual(res["unchecked"], [], res["unchecked"])

    def test_a_short_part_classifies_within_itself_and_its_splices_are_read(self):
        # A 5-frame part (0.208 s) between two long parts: shorter than the window,
        # nearer the next boundary (0.208 s) than the tolerance. Its frames classify
        # at both its boundaries and nowhere else — the first boundary's window
        # closes at the part's own last frame — and both its splices are measured
        # in the clip, so its span stands measured and nothing is left unchecked.
        a = make_solid_segment(self.dir / "a.mp4", self.dir / "fa", (255, 0, 0),
                               count=100, rate=24)
        b = make_solid_segment(self.dir / "b.mp4", self.dir / "fb", (0, 200, 0),
                               count=5, rate=24)
        c = make_solid_segment(self.dir / "c.mp4", self.dir / "fc", (0, 0, 255),
                               count=30, rate=24)
        out = join_by_copy([a, b, c], self.dir / "j.mp4", self.dir / "list.txt")
        self._manifest(out, [self._part(1, a, 4.179, 0.0),
                             self._part(2, b, 0.208, 4.179),
                             self._part(3, c, 1.25, 4.387)], 5.637)
        res = edit.verify_join(out)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["unchecked"], [], res["unchecked"])
        first, second = res["boundaries"]
        self.assertEqual(first["frame"], 100, res["boundaries"])
        self.assertEqual(second["frame"], 105, res["boundaries"])
        rows = first["classification"]["frames"]
        self.assertEqual([r["frame"] for r in rows], list(range(90, 105)), rows)
        self.assertEqual([r["side"] for r in rows], [1] * 10 + [2] * 5, rows)
        self.assertTrue(all(r["clean"] for r in rows), rows)
        rows = second["classification"]["frames"]
        self.assertEqual([r["frame"] for r in rows], list(range(100, 115)), rows)
        self.assertEqual([r["side"] for r in rows], [2] * 5 + [3] * 10, rows)
        self.assertTrue(all(r["clean"] for r in rows), rows)
        short = res["parts"][1]
        self.assertIn("clip_start", short, res["parts"])
        self.assertIn("clip_end", short, res["parts"])


if __name__ == "__main__":
    unittest.main()
