"""The GitHub Pages demo build: structure, snapshot, shim, and determinism.

Builds the demo into a temp dir with tools/build_pages_demo.py and checks what
lands there: the studio's static files, the demo shim answering the API, the
snapshot of the minigame fixture, the patched fileUrl (pictures load as plain
static files, since <img> srcs are not fetch calls the shim could answer), and
that two builds are byte-identical (no timestamps, ids, or mtimes leak in).
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "tools" / "build_pages_demo.py"
SHIM = REPO / "tools" / "pages_demo" / "demo-api.js"
GAME = REPO / "tests" / "fixtures" / "minigame"


class PagesDemoTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(prefix="pages-demo-")
        self.out = Path(self.tmp.name) / "demo"
        self.build(self.out)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def build(self, out: Path) -> None:
        subprocess.run(
            [sys.executable, str(BUILD), "--out", str(out), "--game", str(GAME)],
            cwd=REPO, check=True, capture_output=True, text=True,
        )

    def test_output_structure(self) -> None:
        self.assertTrue((self.out / "index.html").is_file())
        self.assertTrue((self.out / "studio.css").is_file())
        self.assertTrue((self.out / "js" / "app.js").is_file())
        self.assertTrue((self.out / "js" / "demo-api.js").is_file())
        self.assertTrue((self.out / "demo-data.json").is_file())
        self.assertTrue((self.out / "files").is_dir())
        self.assertTrue(any((self.out / "files").iterdir()), "no demo files copied")
        index = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="js/demo-api.js"', index, "shim not injected into index.html")
        shim = (self.out / "js" / "demo-api.js").read_text(encoding="utf-8")
        self.assertEqual(shim, SHIM.read_text(encoding="utf-8"), "shim differs from the source")

    def test_snapshot(self) -> None:
        data = json.loads((self.out / "demo-data.json").read_text(encoding="utf-8"))
        self.assertTrue(data["info"]["simulated"], "snapshot is not a practice-mode snapshot")
        self.assertEqual(
            {s["id"] for s in data["subjects"]},
            {"sim-hero", "sim-slime", "sim-coin", "sim-lore"},
        )
        hero = data["shows"]["sim-hero"]
        self.assertEqual(hero["subject"]["name"], "Sim Hero")
        self.assertTrue(hero["stills"], "hero has no picture in the snapshot")
        self.assertTrue(data["feedback"], "no feedback reports in the snapshot")
        self.assertGreater(data["verify"]["total"], 0, "verify is empty in the snapshot")
        self.assertGreater(data["smoke"]["total"], 0, "smoke is empty in the snapshot")
        self.assertEqual(data["smoke"]["covered"], 0, "practice snapshot claims a real smoke run")

    def test_file_url_patched(self) -> None:
        api_js = (self.out / "js" / "api.js").read_text(encoding="utf-8")
        self.assertIn("demo build: static files, no server", api_js)
        self.assertNotIn("/api/studio/file?path=", api_js)

    def test_two_builds_identical(self) -> None:
        other = Path(self.tmp.name) / "demo2"
        self.build(other)
        for name in ("demo-data.json",):
            self.assertEqual(
                (self.out / name).read_bytes(), (other / name).read_bytes(),
                f"{name} differs between builds",
            )
        mine = sorted(p.name for p in (self.out / "files").iterdir())
        theirs = sorted(p.name for p in (other / "files").iterdir())
        self.assertEqual(mine, theirs, "demo files differ between builds")
        for name in mine:
            self.assertEqual(
                (self.out / "files" / name).read_bytes(),
                (other / "files" / name).read_bytes(),
                f"files/{name} differs between builds",
            )


if __name__ == "__main__":
    unittest.main()
