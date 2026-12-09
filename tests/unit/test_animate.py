"""Blender capture driver (drivers/animate.py): specs, cycle, finishing and the stand-in compare. Blender is not run."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from tests.helpers import cleanup, fresh_game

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
        cap = (A.SCRIPTS / "capture.py").read_text()
        self.assertIn("ShaderNodeBsdfPrincipled", cap)
        self.assertIn("(0.72, 0.64, 0.55, 1.0)", cap)
        self.assertIn('"Roughness"].default_value = 0.92', cap)
        self.assertIn('bpy.data.lights.new("KeySun", "SUN")', cap)
        self.assertIn("_sun_data.energy = 3.0", cap)
        self.assertIn("Vector((-0.30, 0.72, -0.62))", cap)
        self.assertIn("(0.45, 0.45, 0.48, 1.0)", cap)
        self.assertIn("_bg.inputs[1].default_value = 0.35", cap)
        self.assertNotIn("ShaderNodeEmission", cap)
        pose = (A.SCRIPTS / "pose.py").read_text()
        self.assertIn("ShaderNodeBsdfPrincipled", pose)
        self.assertIn("(0.72, 0.64, 0.55, 1.0)", pose)
        self.assertNotIn("ShaderNodeEmission", pose)


class WithGame(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.game = load_game(self.root)

    def tearDown(self):
        cleanup(self.root)

    def test_render_clip_finishes_frames_with_a_fake_blender(self):
        blend = Path(self.game.wip) / "blend" / "hero.blend"
        blend.parent.mkdir(parents=True, exist_ok=True)
        blend.write_bytes(b"BLENDER")
        canvas = int(self.game.export["canvas_px"])

        def fake(_blender, script, spec, marker, blend=None):
            self.assertEqual(script, "capture.py")
            for cam in spec["cameras"]:
                for row in spec["cycle"]:
                    im = Image.new("RGBA", (spec["size"], spec["size"]), (0, 0, 0, 0))
                    im.paste((200, 50, 50, 255), (spec["size"] // 4, spec["size"] // 4, spec["size"] // 2, spec["size"] // 2))
                    im.save(Path(spec["out"]) / f"{cam}-{int(row['frame']):02d}.png")
            return marker

        with mock.patch.object(A, "_run_blender", fake), mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            rep = A.render_clip(self.game, "hero", clip="walk", dirs=4, frames=4, stance="neutral")
        folder = Path(self.game.wip) / "review" / "hero-walk"
        self.assertEqual(rep["sheets"], ["down-sheet.png", "left-sheet.png", "up-sheet.png", "right-sheet.png"])
        with Image.open(folder / "left-sheet.png") as sheet:
            self.assertEqual(sheet.size, (canvas * 4, canvas))
        self.assertEqual(json.loads((folder / "report.json").read_text())["stance"], "neutral")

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
