"""Preview runs (drivers/preview_run.py): the changed subject is packed
into a disposable copy of the game, the copy is run and filmed, and the
game's real tree is never written to.

No real Godot here: a stand-in executable plays its part (import exits
clean; a film run writes a real tiny AVI — made with ffmpeg, like the
conversion the driver then does — and prints the stage's marker). The
point is the driver's own behaviour: the copy, the packing, the
refusals, and the cleanup."""
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from depthdriver import PKG_DIR
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.drivers import preview_run as pr

FAKE_OK = """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
if "--import" in args:
    sys.exit(0)
movie = args[args.index("--write-movie") + 1]
subject = args[args.index("--dd-subject") + 1]
import shutil
shutil.copyfile(__SOURCE_AVI__, movie)
print("PREVIEW OK " + subject)
"""

FAKE_PROBLEM = """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
if "--import" in args:
    sys.exit(0)
print("PREVIEW PROBLEM: 'gold' is not in the export.")
sys.exit(1)
"""

FAKE_CRASH = """#!/usr/bin/env python3
import sys
sys.stderr.write("godot exploded")
sys.exit(3)
"""


def _make_avi(dest: Path) -> None:
    """One second of plain colour as a real AVI (the movie writer's
    format), so the driver's ffmpeg conversion has something true to
    convert."""
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=0x395CA0:size=320x180:rate=30:duration=1",
                    "-c:v", "mjpeg", "-q:v", "5", str(dest)], check=True)


@unittest.skipUnless(shutil.which("ffmpeg"), "the conversion half needs ffmpeg")
class PreviewRunDriver(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dd-pv2-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # A game that is both a DepthDriver game (the starter template)
        # and a Godot project (a project.godot at its root).
        self.root = self.tmp / "game"
        shutil.copytree(PKG_DIR / "templates" / "project", self.root)
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Preview test"), encoding="utf-8")
        (self.root / "project.godot").write_text(
            "; Engine configuration file.\nconfig_version=5\n\n[application]\nconfig/name=\"Preview test\"\n",
            encoding="utf-8")
        game = load_game(self.root)
        self.assertEqual(game.problems, [])
        store = Store(game, Layout.real(game))
        doc = store.create("item", "Gold Coin")
        self.sid = doc["id"]
        store.close()
        self.picture = self.tmp / "changed.png"
        Image.new("RGBA", (64, 64), (220, 170, 40, 255)).save(self.picture)
        self.avi = self.tmp / "source.avi"
        _make_avi(self.avi)
        self.dest = self.tmp / "out" / "film.mp4"

    def _godot(self, script: str) -> Path:
        path = self.tmp / "fake-godot"
        path.write_text(script.replace("__SOURCE_AVI__", repr(str(self.avi))), encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def _host(self, godot: Path) -> dict:
        return {"godot": {"path": str(godot)}}

    def _temp_copies(self) -> list[Path]:
        return [p for p in Path(tempfile.gettempdir()).glob("dd-preview-*") if p.is_dir()]

    def test_films_the_change_in_a_copy_and_leaves_the_game_untouched(self):
        before = self._temp_copies()
        notes = []
        report = pr.run_preview(self.root, self.sid, self.picture, "front", self.dest,
                                host=self._host(self._godot(FAKE_OK)), note=notes.append)
        self.assertTrue(self.dest.is_file())
        self.assertAlmostEqual(report["seconds"], 1.0, delta=0.2)
        self.assertEqual((report["width"], report["height"]), (320, 180))
        # The copy is gone; the real game gained nothing at all.
        self.assertEqual(self._temp_copies(), before)
        self.assertFalse((self.root / "dd_testbed").exists())
        self.assertFalse((self.root / pr.ART_FOLDER).exists())
        game = load_game(self.root)
        store = Store(game, Layout.real(game))
        self.assertIsNone(store.load(self.sid)["exported_at"],
                          "the export happened in the copy, never in the real game")
        store.close()
        self.assertTrue(any("packed" in n for n in notes))

    def test_stage_problems_refuse_in_plain_words_and_leave_nothing(self):
        with self.assertRaises(pr.PreviewRunError) as caught:
            pr.run_preview(self.root, self.sid, self.picture, "front", self.dest,
                           host=self._host(self._godot(FAKE_PROBLEM)))
        self.assertIn("is not in the export", str(caught.exception))
        self.assertFalse(self.dest.exists())
        self.assertFalse((self.root / "dd_testbed").exists())

    def test_a_godot_failure_refuses_with_its_own_words(self):
        with self.assertRaises(pr.PreviewRunError) as caught:
            pr.run_preview(self.root, self.sid, self.picture, "front", self.dest,
                           host=self._host(self._godot(FAKE_CRASH)))
        self.assertIn("godot exploded", str(caught.exception))
        self.assertFalse(self.dest.exists())

    def test_no_godot_project_refuses_before_any_copying(self):
        plain = self.tmp / "plain"
        shutil.copytree(PKG_DIR / "templates" / "project", plain)
        cfg = plain / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Plain"), encoding="utf-8")
        with self.assertRaises(pr.PreviewRunError) as caught:
            pr.run_preview(plain, self.sid, self.picture, "front", self.dest,
                           host=self._host(self._godot(FAKE_OK)))
        self.assertIn("project.godot", str(caught.exception))

    def test_no_godot_anywhere_refuses_in_plain_words(self):
        with mock.patch("depthdriver.setup.discovery._godot", return_value=None):
            with self.assertRaises(pr.PreviewRunError) as caught:
                pr.run_preview(self.root, self.sid, self.picture, "front", self.dest,
                               host={"godot": {"path": ""}})
        self.assertIn("Godot is not set up", str(caught.exception))

    def test_a_missing_picture_refuses(self):
        with self.assertRaises(pr.PreviewRunError) as caught:
            pr.run_preview(self.root, self.sid, self.tmp / "gone.png", "front", self.dest,
                           host=self._host(self._godot(FAKE_OK)))
        self.assertIn("gone", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
