"""Rig driver (drivers/rig.py): build_blend's plumbing with the Blender run faked. Blender is not run.

The fake stands where rig_mesh.py stands: it receives the spec, writes the blend to the spec's
dest on success, and returns the RIG_RESULT verdict as data — the shape _run_rig parses out of
the real script's stdout, failure verdicts included.
"""
from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import GameCase

from depthdriver.config.load import load_game
from depthdriver.drivers import animate as A
from depthdriver.drivers import rig as RIG

PER_BONE = {"thigh.L": 5983, "thigh.R": 24420, "shin.L": 12751, "shin.R": 13092,
            "foot.L": 4925, "foot.R": 3869, "upper_arm.L": 2650, "upper_arm.R": 44126}


def proximity_verdict() -> dict:
    """A fused-mesh rig as slice 3 measured one: automatic weights covered nothing, the
    proximity fallback covered everything, and the mesh moved. The numbers are the
    Attempt 1 body's shape, shrunk to fixture scale only in the vertex counts' owner."""
    return {
        "ok": True, "weights_method": "proximity", "verts": 111816,
        "fit": {"scale": 1.1705, "mesh_height": 1.9665, "figure_height": 1.68,
                "bbox": [[-0.508, -0.258, 0.0], [0.508, 0.258, 1.9665]]},
        "coverage": {"verts": 111816, "unweighted": 0, "per_bone": dict(PER_BONE),
                     "bones_without_verts": [], "ok": True},
        "auto_coverage": {"verts": 111816, "unweighted": 111816,
                          "per_bone": {name: 0 for name in PER_BONE},
                          "bones_without_verts": sorted(PER_BONE), "ok": False},
        "motion": {"max": 0.365, "mean": 0.1142, "moved_fraction": 1.0},
    }


class BuildBlend(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.calls: list[dict] = []

    def _kept_body(self, subject: str = "hero") -> Path:
        glb = Path(self.game.wip) / "gen" / f"{subject}-body.glb"
        glb.parent.mkdir(parents=True, exist_ok=True)
        glb.write_bytes(b"glTF-fake")
        return glb

    def _fake_run(self, verdict: dict, *, write_dest: bool = True):
        def fake(_blender, spec):
            self.calls.append(spec)
            if write_dest:
                dest = Path(spec["dest"])
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(b"BLENDER")
            return verdict
        return fake

    def _build(self, verdict: dict, *, write_dest: bool = True, **kw):
        with mock.patch.object(RIG, "_run_rig", self._fake_run(verdict, write_dest=write_dest)), \
                mock.patch.object(A, "blender_bin", lambda host=None: Path("blender")):
            return RIG.build_blend(self.game, "hero", **kw)

    def test_success_carries_the_rig_numbers(self):
        source = self._kept_body()
        rep = self._build(proximity_verdict())
        dest = Path(self.game.wip) / "blend" / "hero.blend"
        self.assertEqual(rep["status"], "pass")
        self.assertEqual(rep["glb"], str(source))
        self.assertEqual(rep["blend"], str(dest))
        # The fallback is named in the result, with the failed attempt's coverage beside it:
        # a reader never has to open a Blender log to learn automatic weights covered nothing.
        self.assertEqual(rep["weights"], "proximity")
        self.assertEqual(rep["auto_coverage"]["unweighted"], 111816)
        self.assertEqual(rep["coverage"]["per_bone"], PER_BONE)
        self.assertEqual(rep["coverage"]["unweighted"], 0)
        self.assertEqual(rep["motion"], {"max": 0.365, "mean": 0.1142, "moved_fraction": 1.0})
        self.assertEqual(rep["fit"]["scale"], 1.1705)
        # The blend is where animate looks, and the report is written beside it.
        self.assertEqual(A.blend_for(self.game, "hero"), dest)
        on_disk = json.loads((dest.parent / "hero-rig-report.json").read_text())
        self.assertEqual(on_disk, rep)
        # The spec the script received names the kept GLB and carries a walk cycle to prove motion with.
        self.assertEqual(self.calls[0]["glb"], str(source))
        self.assertEqual(len(self.calls[0]["cycle"]), 8)
        self.assertEqual(self.calls[0]["bones"], list(A.WALK_BONES) + ["jaw"])

    def test_automatic_weights_success(self):
        verdict = proximity_verdict()
        verdict["weights_method"] = "automatic"
        verdict["auto_coverage"] = verdict["coverage"]
        self._kept_body()
        rep = self._build(verdict)
        self.assertEqual(rep["weights"], "automatic")
        self.assertEqual(rep["coverage"]["unweighted"], 0)

    def test_rig_failure_refuses_with_the_scripts_reason_and_leaves_no_blend(self):
        self._kept_body()
        verdict = {"ok": False, "reason": "the rig's weights do not cover the mesh "
                                          "(12 of 90 vertices carry no weight)"}
        # The fake writes a dest anyway: the driver, not the script's good behaviour,
        # is what guarantees a failed rig leaves nothing behind.
        with self.assertRaises(RIG.RigError) as caught:
            self._build(verdict)
        self.assertIn("weights do not cover the mesh", str(caught.exception))
        dest = Path(self.game.wip) / "blend" / "hero.blend"
        self.assertFalse(dest.exists())
        with self.assertRaises(A.AnimateError):
            A.blend_for(self.game, "hero")

    def test_motion_failure_refuses_with_the_scripts_reason(self):
        self._kept_body()
        verdict = {"ok": False, "reason": "the mesh barely moves with the bones "
                                          "(furthest vertex travels 0.0000 of 1.9665 height)"}
        with self.assertRaises(RIG.RigError) as caught:
            self._build(verdict, write_dest=False)
        self.assertIn("barely moves with the bones", str(caught.exception))
        self.assertFalse((Path(self.game.wip) / "blend" / "hero.blend").exists())

    def test_missing_glb_names_the_body_step(self):
        with mock.patch.object(RIG, "_run_rig", side_effect=AssertionError("blender must not run")):
            with self.assertRaises(RIG.RigError) as caught:
                RIG.build_blend(self.game, "hero")
        message = str(caught.exception)
        self.assertIn("no kept 3D body for hero", message)
        self.assertIn("build the 3D body first", message)
        self.assertIn("hero-body.glb", message)

    def test_explicit_glb_and_a_missing_one(self):
        other = Path(self.game.wip) / "gen" / "hero-refined.glb"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_bytes(b"glTF-fake")
        rep = self._build(proximity_verdict(), glb=other)
        self.assertEqual(rep["glb"], str(other))
        with self.assertRaises(RIG.RigError) as caught:
            RIG.build_blend(self.game, "hero", glb=Path(self.game.wip) / "gen" / "nope.glb")
        self.assertIn("not on disk", str(caught.exception))

    def test_existing_blend_is_never_overwritten(self):
        self._kept_body()
        dest = Path(self.game.wip) / "blend" / "hero.blend"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"BLENDER")
        with mock.patch.object(RIG, "_run_rig", side_effect=AssertionError("blender must not run")):
            with self.assertRaises(RIG.RigError) as caught:
                RIG.build_blend(self.game, "hero")
        self.assertIn("already on disk", str(caught.exception))
        self.assertEqual(dest.read_bytes(), b"BLENDER")

    def test_idle_blend_shadowing_is_refused(self):
        # blend_for prefers <subject>-idle.blend: a new plain blend beside one would
        # be built, reported as a pass, and never animated from. Refuse instead.
        self._kept_body()
        idle = Path(self.game.wip) / "blend" / "hero-idle.blend"
        idle.parent.mkdir(parents=True, exist_ok=True)
        idle.write_bytes(b"BLENDER")
        with mock.patch.object(RIG, "_run_rig", side_effect=AssertionError("blender must not run")):
            with self.assertRaises(RIG.RigError) as caught:
                RIG.build_blend(self.game, "hero")
        self.assertIn("hero-idle.blend", str(caught.exception))

    def test_protected_subject_is_refused(self):
        self.game.config["protect"] = [{"subject": "hero", "actions": ["rig"]}]
        self._kept_body()
        with self.assertRaises(RIG.RigError) as caught:
            RIG.build_blend(self.game, "hero")
        self.assertIn("protected from rig", str(caught.exception))

    def test_ok_verdict_without_a_blend_is_a_failure(self):
        self._kept_body()
        with self.assertRaises(RIG.RigError) as caught:
            self._build(proximity_verdict(), write_dest=False)
        self.assertIn("was not written", str(caught.exception))


class RunRig(unittest.TestCase):
    """_run_rig's parsing contract: the verdict is data, on success and on failure alike."""

    def _proc(self, stdout: str, stderr: str = "", returncode: int = 0):
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)

    def test_parses_the_verdict_out_of_blenders_noise(self):
        out = "Blender 4.0.2\nread prefs\nRIG_RESULT {\"ok\": true, \"weights_method\": \"automatic\"}\n"
        with mock.patch.object(RIG.subprocess, "run", return_value=self._proc(out)):
            verdict = RIG._run_rig(Path("blender"), {"dest": "x"})
        self.assertTrue(verdict["ok"])
        self.assertEqual(verdict["weights_method"], "automatic")

    def test_a_failure_verdict_comes_back_as_data_not_an_exception(self):
        out = 'RIG_RESULT {"ok": false, "reason": "the kept GLB brought no mesh into the scene"}\n'
        with mock.patch.object(RIG.subprocess, "run", return_value=self._proc(out, returncode=1)):
            verdict = RIG._run_rig(Path("blender"), {"dest": "x"})
        self.assertFalse(verdict["ok"])
        self.assertIn("no mesh into the scene", verdict["reason"])

    def test_no_verdict_raises_with_the_output_tail(self):
        with mock.patch.object(RIG.subprocess, "run",
                               return_value=self._proc("", stderr="segfault in blender", returncode=139)):
            with self.assertRaises(RIG.RigError) as caught:
                RIG._run_rig(Path("blender"), {"dest": "x"})
        self.assertIn("segfault in blender", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


class RunRigTimeout(unittest.TestCase):
    """DD #1878: the rig run is bounded the same way as the animate run."""

    def _proc(self, stdout: str, stderr: str = "", returncode: int = 0):
        return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)

    def test_a_timeout_raises_in_plain_words(self):
        with mock.patch.object(RIG.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired(cmd=["blender"], timeout=5)):
            with self.assertRaises(RIG.RigError) as caught:
                RIG._run_rig(Path("blender"), {"dest": "x"}, timeout=5)
        self.assertIn("took too long", str(caught.exception))

    def test_the_ceiling_reaches_the_run(self):
        with mock.patch.object(RIG.subprocess, "run",
                               return_value=self._proc('RIG_RESULT {"ok": true}\n')) as run:
            RIG._run_rig(Path("blender"), {"dest": "x"}, timeout=9)
        self.assertEqual(run.call_args.kwargs["timeout"], 9)
