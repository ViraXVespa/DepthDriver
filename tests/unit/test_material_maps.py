from tests.helpers import TempDirCase
"""Material-map companions: height, roughness, emissive + the lit preview."""
import shutil
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.config.load import load_game
from depthdriver import shipcatalog as catalog
from depthdriver.core import chain
from depthdriver.imaging import material, normal
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.sim import SimBackend

FIXTURE = Path("tests/fixtures/minigame")
FLAT = (128, 128, 255)


class TestMaterialMapsWiring(TempDirCase):

    def setUp(self):
        super().setUp()
        self.root = Path(self.td.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        self.game = load_game(self.root)

    def _picture(self, backend) -> Path:
        src = backend.wip() / "gen" / "src.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGBA", (16, 16), (100, 150, 200, 255)).save(src)
        return src

    def _run(self, backend, doc, args):
        from depthdriver.jobs import Job
        job = Job("material-maps", doc["id"], args, gpu=False, simulated=backend.simulated)
        job.step = "art"
        return backend.body_for("material-maps", doc["id"], args)(job)

    def test_real_runner_makes_the_whole_set(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        out = self._run(backend, doc, {"image": backend.rel(src)})
        self.assertTrue(out["ok"])
        self.assertEqual(len(out["added"]), 4)
        roles = sorted(r.get("map") for r in out["added"])
        self.assertEqual(roles, ["emissive", "height", "lit", "roughness"])
        for row in out["added"]:
            with Image.open(backend.resolve_file(row["path"])) as im:
                self.assertEqual(im.size, (16, 16) if row["map"] != "lit" else (16 * 3 + 8, 16))

    def test_real_runner_refuses_without_a_picture(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        with self.assertRaisesRegex(ApiError, "pick a picture"):
            self._run(backend, doc, {})

    def test_real_runner_refuses_a_bad_emissive_colour(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        with self.assertRaisesRegex(ApiError, "not a colour"):
            self._run(backend, doc, {"image": backend.rel(src), "emissive_color": "banana"})

    def test_material_stills_inherit_the_source_view(self):
        # Like the normal map: the set belongs to its source picture's view.
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        gen = backend.wip() / "gen"
        gen.mkdir(parents=True, exist_ok=True)
        src = gen / f"{doc['id']}-front-a.png"
        Image.new("RGBA", (16, 16), (100, 150, 200, 255)).save(src)
        out = self._run(backend, doc, {"image": backend.rel(src)})
        rows = {r["path"]: r for r in backend.stills(backend.store.load(doc["id"]))}
        for row in out["added"]:
            self.assertEqual(rows[row["path"]]["view"], "front")
            self.assertEqual(rows[row["path"]]["map"], row["map"])

    def test_practice_runner_fakes_the_set(self):
        backend = SimBackend(self.game)
        doc = backend.store.create("hero", "Test hero")
        out = self._run(backend, doc, {})
        self.assertTrue(out["ok"])
        self.assertTrue(out["simulated"])
        self.assertEqual(sorted(r.get("map") for r in out["added"]),
                         ["emissive", "height", "lit", "roughness"])


if __name__ == "__main__":
    unittest.main()
