"""Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Blender is not run."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from tests.helpers import LoadedGameCase

from depthdriver.config.load import load_game
from depthdriver.drivers import animate as A
from depthdriver.drivers import turnaround as T


class Pure(unittest.TestCase):
    def test_facings_and_stances(self):
        with self.assertRaises(ValueError):
            T.facings_for(3)
        self.assertEqual(A.cameras_for("turnaround", 8), T.FACINGS)
        self.assertEqual(A.cameras_for("neutral", 8), ("down",))
        self.assertEqual(T.facings_for(4), ("down", "left", "up", "right"))
        with self.assertRaises(ValueError):
            A.stance_of("blob")
        self.assertEqual(A.stance_of(None), "turnaround")
        self.assertEqual(T.camera_for("+y", "left"), "right")

    def test_frame_motion(self):
        still = [Image.new("RGBA", (16, 16), (10, 20, 30, 255)) for _ in range(4)]
        self.assertEqual(A.frame_motion(still), 0.0)
        self.assertEqual(A.frame_motion(still[:1]), 0.0)
        moved = [Image.new("RGBA", (16, 16), (0, 0, 0, 0)) for _ in range(3)]
        moved[1].paste((255, 0, 0, 255), (0, 0, 8, 16))
        moved[2].paste((255, 0, 0, 255), (0, 0, 4, 16))
        self.assertEqual(A.frame_motion(moved), 0.5)

    def test_cycle_opposes_limbs(self):
        with self.assertRaises(ValueError):
            A.cycle(2)
        rows = A.cycle(8)
        self.assertEqual(len(rows), 8)
        self.assertAlmostEqual(rows[2]["thigh_l"] + rows[2]["thigh_r"], 0)
        self.assertAlmostEqual(rows[2]["arm_l"] + rows[2]["arm_r"], 0)
        self.assertFalse(any(k.startswith("hand") for k in rows[0]))

    def test_clip_spec(self):
        spec = A.clip_spec(Path("/tmp/x"), clip="idle", stance="turnaround", dirs=4, frames=8, size=512, piece="coat")
        self.assertTrue(spec["rest"])
        self.assertEqual(len(spec["cycle"]), 1)
        self.assertEqual(spec["yaws"]["left"], 90)
        self.assertEqual(spec["piece"], "coat")

    def test_scripts_read_the_spec(self):
        cap = (A.SCRIPTS / "capture.py").read_text()
        self.assertIn('if missing and not spec.get("rest")', cap)
        self.assertIn("obj.hide_render = not show", cap)
        self.assertIn('int(spec["size"])', cap)
        stand = (A.SCRIPTS / "stand_in.py").read_text()
        self.assertNotIn("bpy.ops.wm.save", stand)
        self.assertIn('spec["ortho_scale"]', stand)
        self.assertIn("save_as_mainfile", (A.SCRIPTS / "pose.py").read_text())

    def test_capture_clay_is_lit(self):
        # Issue #486, Variant A: the capture render is a lit Principled clay
        # under a raking key sun with a soft world ambient. The flat emission
        # clay it replaced left front-facing motion unreadable (~0.17%
        # finished frame difference; the lit render measured ~2.70% at peak
        # in the #486 prototype). These pins hold the prototype's proven
        # parameters so the behaviour cannot silently drift back to flat.
        # The clay's colour and roughness are pinned once, in rig_math
        # (test_rig_math); both scripts must read that source — a literal
        # copy in either script is the drift issue #1383 removed.
        cap = (A.SCRIPTS / "capture.py").read_text()
        self.assertIn("ShaderNodeBsdfPrincipled", cap)
        self.assertIn("rig_math.CLAY_COLOR", cap)
        self.assertIn("rig_math.CLAY_ROUGHNESS", cap)
        self.assertNotIn("(0.72, 0.64, 0.55", cap)
        self.assertIn('bpy.data.lights.new("KeySun", "SUN")', cap)
        self.assertIn("_sun_data.energy = 3.0", cap)
        self.assertIn("Vector((-0.30, 0.72, -0.62))", cap)
        self.assertIn("(0.45, 0.45, 0.48, 1.0)", cap)
        self.assertIn("_bg.inputs[1].default_value = 0.35", cap)
        self.assertNotIn("ShaderNodeEmission", cap)
        pose = (A.SCRIPTS / "pose.py").read_text()
        self.assertIn("ShaderNodeBsdfPrincipled", pose)
        self.assertIn("rig_math.CLAY_COLOR", pose)
        self.assertIn("rig_math.CLAY_ROUGHNESS", pose)
        self.assertNotIn("(0.72, 0.64, 0.55", pose)
        self.assertIn("issue #486", pose)
        self.assertNotIn("ShaderNodeEmission", pose)


class WithGame(LoadedGameCase):
    def test_render_clip_finishes_frames_with_a_fake_blender(self):
        blend = Path(self.game.wip) / "blend" / "hero.blend"
        blend.parent.mkdir(parents=True, exist_ok=True)
        blend.write_bytes(b"BLENDER")
        canvas = int(self.game.export["canvas_px"])

        def fake(_blender, script, spec, marker, blend=None):
            self.assertEqual(script, "capture.py")
            for cam in spec["cameras"]:
                for row in spec["cycle"]:
                    n = int(row["frame"])
                    im = Image.new("RGBA", (spec["size"], spec["size"]), (0, 0, 0, 0))
                    im.paste((200, 50, 50, 255), (spec["size"] // 4 + n * 16, spec["size"] // 4,
                                                  spec["size"] // 2 + n * 16, spec["size"] // 2))
                    im.save(Path(spec["out"]) / f"{cam}-{n:02d}.png")
            return marker

        with mock.patch.object(A, "_run_blender", fake), mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="walk", dirs=4, frames=4, stance="neutral")
        folder = Path(self.game.wip) / "review" / "hero-walk"
        self.assertEqual(rep["sheets"], ["down-sheet.png", "left-sheet.png", "up-sheet.png", "right-sheet.png"])
        with Image.open(folder / "left-sheet.png") as sheet:
            self.assertEqual(sheet.size, (canvas * 4, canvas))
        self.assertEqual(json.loads((folder / "report.json").read_text())["stance"], "neutral")
        self.assertGreater(rep["motion"]["peak"], A.MOTION_FLOOR)

    def _blend(self):
        blend = Path(self.game.wip) / "blend" / "hero.blend"
        blend.parent.mkdir(parents=True, exist_ok=True)
        blend.write_bytes(b"BLENDER")
        return blend

    def _fake_blender(self, moving):
        def fake(_blender, script, spec, marker, blend=None):
            for cam in spec["cameras"]:
                for row in spec["cycle"]:
                    n = int(row["frame"])
                    shift = n * 16 if moving else 0
                    im = Image.new("RGBA", (spec["size"], spec["size"]), (0, 0, 0, 0))
                    im.paste((200, 50, 50, 255), (spec["size"] // 4 + shift, spec["size"] // 4,
                                                  spec["size"] // 2 + shift, spec["size"] // 2))
                    im.save(Path(spec["out"]) / f"{cam}-{n:02d}.png")
            return marker
        return fake

    def test_render_clip_refuses_a_frozen_walk(self):
        # Issue #1005: a walk whose mesh never follows the bones renders
        # pixel-identical frames; that is a fail with the measurements in
        # the report, never a pass a caller can register.
        self._blend()
        with mock.patch.object(A, "_run_blender", self._fake_blender(moving=False)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            with self.assertRaises(A.AnimateError) as caught:
                A.render_clip(self.game, "hero", clip="walk", dirs=4, frames=4)
        self.assertIn("did not move", str(caught.exception))
        folder = Path(self.game.wip) / "review" / "hero-walk"
        report = json.loads((folder / "report.json").read_text())
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["motion"]["peak"], 0.0)
        self.assertEqual(report["motion"]["floor"], A.MOTION_FLOOR)
        self.assertTrue(all(v == 0.0 for v in report["motion"]["facings"].values()))

    def test_render_clip_rest_clip_is_not_gated(self):
        self._blend()
        with mock.patch.object(A, "_run_blender", self._fake_blender(moving=False)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="idle", dirs=4, frames=8)
        self.assertEqual(rep["status"], "pass")
        self.assertNotIn("motion", rep)

    def test_render_clip_piece_layer_is_measured_not_gated(self):
        # A piece that does not itself move (the eyes on a walk) is a
        # legitimate layer; the assembled clip is what must move.
        self._blend()
        with mock.patch.object(A, "_run_blender", self._fake_blender(moving=False)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="walk", dirs=4, frames=4, piece="eyes")
        self.assertEqual(rep["status"], "pass")
        self.assertEqual(rep["motion"]["peak"], 0.0)


class Talk(unittest.TestCase):
    """Issue #2545: a talk clip driven by a line's viseme track —
    the jaw channel sampled from the track, the line's frames then
    rest, and the mannequin built with a jaw to carry it."""

    def _track(self, text="Ah, mum."):
        from depthdriver.style import lipsync

        return lipsync.track_for_line(text, key="line", beat=1)

    def test_talk_cycle_samples_the_track_and_stops(self):
        track = self._track()
        rows = A.talk_cycle(track, fps=12, tail=3)
        spoken = max(1, round(track["seconds"] * 12))
        self.assertEqual(len(rows), spoken + 3)
        from depthdriver.style import lipsync

        for i, row in enumerate(rows[:spoken]):
            self.assertAlmostEqual(row["mouth"],
                                   lipsync.openness_at(track, (i + 0.5) / 12), places=3)
            self.assertEqual(row["thigh_l"], 0)
        self.assertTrue(all(r["mouth"] == 0.0 for r in rows[spoken:]))
        self.assertGreater(max(r["mouth"] for r in rows), 0.9)  # the "Ah" opens fully

    def test_talk_cycle_refuses_an_empty_track(self):
        with self.assertRaises(A.AnimateError):
            A.talk_cycle({"spans": [], "seconds": 0.0})
        with self.assertRaises(A.AnimateError):
            A.talk_cycle(None)

    def test_clip_spec_talk_with_and_without_a_track(self):
        track = self._track()
        spec = A.clip_spec(Path("/tmp/x"), clip="talk", stance="turnaround", dirs=4,
                           frames=8, size=512, track=track)
        self.assertTrue(spec["mouth"])
        self.assertEqual(len(spec["cycle"]), len(A.talk_cycle(track)))
        plain = A.clip_spec(Path("/tmp/x"), clip="talk", stance="turnaround", dirs=4,
                            frames=8, size=512)
        self.assertFalse(plain["mouth"])
        self.assertEqual(len(plain["cycle"]), 1)  # no track: the old rest stand

    def test_mannequin_carries_a_jaw(self):
        spec = A.pose_spec("hero", "hero.blend", {
            "camera": {"ortho_scale": 3.2, "location": [0.0, -8.0, 1.2], "euler_x": 1.4},
        })
        self.assertIn("jaw", spec["bones"])
        self.assertIn("jaw", [row["name"] for row in spec["skeleton"]])
        self.assertIn("jaw", [p.get("group") for p in spec["parts"]])

    def test_capture_script_reads_the_mouth_channel(self):
        cap = (A.SCRIPTS / "capture.py").read_text()
        self.assertIn('"mouth" in row', cap)
        self.assertIn('"jaw": jaw is not None', cap)


class TalkRender(WithGame):
    def _fake_blender_jaw(self, moving, jaw):
        def fake(_blender, script, spec, marker, blend=None):
            for cam in spec["cameras"]:
                for row in spec["cycle"]:
                    n = int(row["frame"])
                    shift = n * 16 if moving else 0
                    im = Image.new("RGBA", (spec["size"], spec["size"]), (0, 0, 0, 0))
                    im.paste((200, 50, 50, 255), (spec["size"] // 4 + shift, spec["size"] // 4,
                                                  spec["size"] // 2 + shift, spec["size"] // 2))
                    im.save(Path(spec["out"]) / f"{cam}-{n:02d}.png")
            return "WALK_RESULT " + json.dumps({"frames": [], "jaw": jaw})
        return fake

    def test_talk_render_with_a_fed_jaw(self):
        from depthdriver.style import lipsync

        self._blend()
        track = lipsync.track_for_line("Ah, mum.", key="line", beat=1)
        with mock.patch.object(A, "_run_blender", self._fake_blender_jaw(True, True)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="talk", dirs=4, track=track)
        self.assertEqual(rep["status"], "pass")
        self.assertTrue(rep["jaw"].startswith("fed"))
        self.assertEqual(rep["track"]["key"], "line")
        self.assertEqual(rep["frames"], len(A.talk_cycle(track)))

    def test_talk_render_with_an_unfed_jaw_is_named_not_gated(self):
        # A blend with no jaw bone cannot move its mouth: the clip
        # still renders, the report names the channel unfed, and the
        # frozen gate does not fire on a mouth nothing could move.
        from depthdriver.style import lipsync

        self._blend()
        track = lipsync.track_for_line("Ah, mum.", key="line", beat=1)
        with mock.patch.object(A, "_run_blender", self._fake_blender_jaw(False, False)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="talk", dirs=4, track=track)
        self.assertEqual(rep["status"], "pass")
        self.assertTrue(rep["jaw"].startswith("unfed"))

    def test_missing_blend_and_bad_names(self):
        with self.assertRaises(A.AnimateError):
            A.blend_for(self.game, "nobody")
        with self.assertRaises(A.AnimateError):
            A.render_clip(self.game, "hero", clip="a walk")


class StandIn(unittest.TestCase):
    def test_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for f in range(3):
                pieces = []
                for i, name in enumerate(A.STAND_PIECES):
                    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
                    im.paste((255, i * 80, 0, 255), (i * 4, f + 2, i * 4 + 4, f + 6))
                    im.save(folder / f"{name}-{f:02d}.png")
                    pieces.append(im)
                from depthdriver.imaging.stack import restack
                restack(pieces).save(folder / f"stack-{f:02d}.png")
            self.assertEqual(A.stand_match(folder), [])
            Image.new("RGBA", (16, 16)).save(folder / "stack-01.png")
            self.assertTrue(A.stand_match(folder))


if __name__ == "__main__":
    unittest.main()


class Keyframes(unittest.TestCase):
    def test_pick(self):
        frames = [Image.new("RGBA", (8, 8), (v, 0, 0, 255)) for v in (0, 10, 200, 20, 90)]
        self.assertEqual(A.pick_keyframes(frames), [0, 3, 2])
        with self.assertRaises(ValueError):
            A.pick_keyframes(frames[:2])

    def test_pick_never_picks_the_sheet(self):
        # Issue #465: a packed sheet read as a frame (8x a frame's width) used
        # to be crowned the "most different" pick on a shape sentinel, so a
        # keyframe artifact could be the whole source sheet. A sheet in the
        # list must change nothing: the picks are the frames' own picks.
        from depthdriver.drivers import finish

        frames = []
        for i in range(8):
            im = Image.new("RGBA", (16, 16), (200, 190, 170, 255))
            if i not in (1, 5):
                im.paste((180, 60, 60, 255), (4 + (i % 3), 3, 8 + (i % 3), 13))
            frames.append(im)
        sheet, _spec = finish.strip(frames)
        self.assertEqual(sheet.size, (128, 16))
        picked = A.pick_keyframes(frames + [sheet])
        self.assertEqual(picked, A.pick_keyframes(frames))
        self.assertNotIn(8, picked)
        sheet_bytes = sheet.tobytes()
        for i in picked:
            self.assertEqual(frames[i].size, (16, 16))
            self.assertNotEqual(frames[i].tobytes(), sheet_bytes)

    def test_pick_refuses_when_genuine_frames_run_short(self):
        # Two frames and a sheet are not three frames: the sheet cannot make
        # up the count.
        from depthdriver.drivers import finish

        frames = [Image.new("RGBA", (16, 16), (v, 0, 0, 255)) for v in (0, 200)]
        sheet, _spec = finish.strip(frames * 4)
        with self.assertRaises(ValueError):
            A.pick_keyframes(frames + [sheet])


class BlenderTimeout(unittest.TestCase):
    """DD #1878: a Blender run is bounded, and the ceiling is the host file's to set."""

    def test_the_fallback_agrees_with_the_host_defaults(self):
        from depthdriver.config.host import DEFAULTS

        self.assertEqual(A.BLENDER_TIMEOUT, DEFAULTS["blender"]["timeout_seconds"])

    def test_the_ceiling_comes_from_the_host_file(self):
        self.assertEqual(A.blender_timeout({"blender": {"timeout_seconds": 7}}), 7)
        self.assertEqual(A.blender_timeout({"blender": {"timeout_seconds": "30"}}), 30)
        self.assertEqual(A.blender_timeout({}), A.BLENDER_TIMEOUT)
        self.assertEqual(A.blender_timeout({"blender": {"timeout_seconds": -5}}), A.BLENDER_TIMEOUT)
        self.assertEqual(A.blender_timeout({"blender": {"timeout_seconds": "soon"}}), A.BLENDER_TIMEOUT)

    def test_a_timeout_raises_in_plain_words_and_the_ceiling_reaches_the_run(self):
        with mock.patch.object(A.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired(cmd=["blender"], timeout=5)) as run:
            with self.assertRaises(A.AnimateError) as caught:
                A._run_blender(Path("blender"), "pose.py", {}, "POSE_RESULT", timeout=5)
        self.assertIn("took too long", str(caught.exception))
        self.assertEqual(run.call_args.kwargs["timeout"], 5)

    @unittest.skipUnless(os.name == "posix", "the stand-in blender is a shell script")
    def test_a_hung_blender_is_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "blender"
            fake.write_text("#!/bin/sh\nsleep 60\n")
            fake.chmod(0o755)
            started = time.time()
            with self.assertRaises(A.AnimateError):
                A._run_blender(fake, "pose.py", {}, "POSE_RESULT", timeout=1)
            self.assertLess(time.time() - started, 30)
