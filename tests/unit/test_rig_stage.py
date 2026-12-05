"""Rig probe (blocked is a report) and the capture stage record."""
import tempfile
import unittest
from pathlib import Path

from depthdriver.drivers import rig, stage


class Rig(unittest.TestCase):
    def test_nothing_configured_is_blocked(self):
        out = rig.probe_host({})
        self.assertEqual(out["status"], "blocked")
        self.assertIn("host file", out["reason"])

    def test_weights_without_bones_stay_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            mia = Path(tmp) / "mia"
            (mia / "output").mkdir(parents=True)
            (mia / "app_v2.py").write_text("x")
            (mia / "output" / "best.pth").write_bytes(b"1")
            self.assertEqual(rig.probe(mia, None)["status"], "blocked")
            (mia / "data" / "Mixamo").mkdir(parents=True)
            (mia / rig.BONES).write_bytes(b"fbx")
            self.assertEqual(rig.probe(mia, None)["status"], "ready")


class Stage(unittest.TestCase):
    def test_world(self):
        w = stage.world(128)
        self.assertEqual(w["pixels_per_unit"], 32)
        spec = stage.capture_spec(w, "out", 8)
        self.assertEqual((spec["size"], spec["ortho_scale"], spec["frames"]), (128, 4, 8))
        with self.assertRaises(ValueError):
            stage.world(130)


if __name__ == "__main__":
    unittest.main()
