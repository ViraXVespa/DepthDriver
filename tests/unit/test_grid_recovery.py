"""Grid recovery (unfake): the model-free op that rebuilds fake pixel art at its true native size."""
import io
import shutil
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import catalog, chain
from depthdriver.core.jobs import Job
from depthdriver.imaging import gridfix
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.sim import SimBackend

FIXTURE = Path("tests/fixtures/minigame")
PALETTE = [(230, 25, 75), (60, 180, 75), (255, 225, 25), (0, 130, 200), (245, 130, 48),
           (145, 30, 180), (70, 240, 240), (240, 50, 230), (210, 245, 60), (250, 190, 212),
           (0, 128, 128), (220, 190, 255), (170, 110, 40), (255, 250, 200), (128, 0, 0), (0, 0, 128)]


def true_art(cols: int, rows: int, seed: int = 1) -> Image.Image:
    """True pixel art, drawn in-test: one flat palette colour per cell."""
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(PALETTE), (rows, cols))
    arr = np.array(PALETTE, np.uint8)[idx]
    return Image.fromarray(np.dstack([arr, np.full((rows, cols), 255, np.uint8)]), "RGBA")


def close_share(a: Image.Image, b: Image.Image, tol: int) -> float:
    x = np.asarray(a.convert("RGBA")).astype(int)
    y = np.asarray(b.convert("RGBA")).astype(int)
    return float((np.abs(x - y).max(axis=2) <= tol).mean())


class TestGridRecoveryMath(unittest.TestCase):
    def test_clean_upscale_recovers_exactly(self):
        art = true_art(24, 18)
        fake = art.resize((144, 108), Image.NEAREST)
        info = gridfix.detect(fake)
        self.assertEqual((info["cols"], info["rows"]), (24, 18))
        self.assertEqual(info["confidence"], "high")
        self.assertEqual(info["decided"], "the grid checks agreed")
        out, _ = gridfix.recover(fake)
        self.assertEqual(out.size, art.size)
        self.assertEqual(close_share(out, art, 0), 1.0)

    def test_a_single_check_carrying_an_axis_reports_low_confidence(self):
        from unittest import mock
        art = true_art(16, 16)
        fake = art.resize((128, 128), Image.NEAREST)
        gray = gridfix._gray(np.asarray(fake.convert("RGBA")))
        profile = gridfix._profile(gray, 1)
        with mock.patch.object(gridfix, "_detect_runlength", return_value=None), \
                mock.patch.object(gridfix, "_detect_selfsim", return_value=None):
            _step, _count, how = gridfix._pick_axis(gray, profile, 1, 128)
            self.assertEqual(how, "single")
            info = gridfix.detect(fake)
        self.assertEqual(info["confidence"], "low")
        self.assertEqual(info["decided"], "only one grid check found a grid")

    def test_anti_aliased_non_integer_upscale(self):
        art = true_art(24, 18)
        fake = art.resize((132, 99), Image.BILINEAR)  # 5.5px cells, smeared edges
        out, info = gridfix.recover(fake)
        self.assertEqual(out.size, (24, 18))
        self.assertGreaterEqual(close_share(out, art, 48), 0.9)

    def test_non_square_cells(self):
        art = true_art(20, 16, seed=3)
        fake = art.resize((128, 128), Image.BILINEAR)  # 6.4px wide, 8px tall cells
        out, info = gridfix.recover(fake)
        self.assertEqual(out.size, (20, 16))
        self.assertAlmostEqual(info["step_x"], 6.4, delta=0.3)
        self.assertAlmostEqual(info["step_y"], 8.0, delta=0.3)

    def test_jpeg_damage_and_noise(self):
        art = true_art(24, 18)
        fake = art.resize((144, 108), Image.BILINEAR)
        arr = np.asarray(fake.convert("RGB")).astype(np.int16)
        rng = np.random.default_rng(7)
        arr = np.clip(arr + rng.normal(0, 4, arr.shape), 0, 255).astype(np.uint8)
        buf = io.BytesIO()
        Image.fromarray(arr).save(buf, "JPEG", quality=70)
        buf.seek(0)
        out, _info = gridfix.recover(Image.open(buf).convert("RGBA"))
        self.assertEqual(out.size, (24, 18))
        # bilinear smear + noise + JPEG q70 on maximally busy art shifts
        # colours hard; the grid and most colours still land close
        self.assertGreaterEqual(close_share(out, art, 64), 0.9)

    def test_jpeg_does_not_steal_a_real_4px_grid(self):
        # Real 4px art has boundary energy at 8k+4 as well as 8k, so the
        # differential JPEG notch must not fire: the 4px grid survives JPEG.
        art = true_art(32, 24, seed=5)
        fake = art.resize((128, 96), Image.NEAREST)
        buf = io.BytesIO()
        fake.convert("RGB").save(buf, "JPEG", quality=80)
        buf.seek(0)
        out, info = gridfix.recover(Image.open(buf).convert("RGBA"))
        self.assertEqual(out.size, (32, 24))
        self.assertAlmostEqual(info["step_x"], 4.0, delta=0.2)

    def test_drifting_grid_counts_every_cell(self):
        # The cell step grows 6.0 -> 6.6 across 128 cells; the count must
        # still come out at 128 (drift-aware counting on the arbitration path).
        rng = np.random.default_rng(11)
        cols = 128
        idx = rng.integers(0, len(PALETTE), (24, cols))
        src = np.array(PALETTE, np.uint8)[idx]
        steps = [6.0 + 0.6 * i / (cols - 1) for i in range(cols)]
        pos = np.concatenate([[0], np.cumsum(steps)])
        width = int(round(pos[-1]))
        cell_of = np.clip(np.searchsorted(pos, np.arange(width) + 0.5, side="right") - 1, 0, cols - 1)
        fake = Image.fromarray(np.dstack([src[:, cell_of], np.full((24, width), 255, np.uint8)]), "RGBA")
        info = gridfix.detect(fake)
        self.assertEqual(info["cols"], cols)

    def test_transparency_survives(self):
        arr = np.asarray(true_art(16, 16, seed=9)).copy()
        arr[0:4, :, 3] = 0
        art = Image.fromarray(arr, "RGBA")
        out, _ = gridfix.recover(art.resize((96, 96), Image.NEAREST))
        self.assertEqual(out.size, (16, 16))
        self.assertEqual(close_share(out, art, 0), 1.0)

    def test_no_grid_is_refused_in_plain_words(self):
        flat = Image.new("RGBA", (64, 64), (10, 20, 30, 255))
        with self.assertRaisesRegex(ValueError, "no pixel grid could be found"):
            gridfix.detect(flat)
        tiny = Image.new("RGBA", (8, 8), (10, 20, 30, 255))
        with self.assertRaisesRegex(ValueError, "too small"):
            gridfix.detect(tiny)

    def test_adaptive_k_stays_in_bounds(self):
        few = np.asarray(true_art(8, 8, seed=2))
        self.assertGreaterEqual(gridfix._adaptive_k(few), 16)
        rng = np.random.default_rng(0)
        noisy = np.dstack([rng.integers(0, 256, (64, 64, 3), dtype=np.uint8),
                           np.full((64, 64), 255, np.uint8)])
        self.assertLessEqual(gridfix._adaptive_k(noisy), 48)


class TestGridRecoveryWiring(unittest.TestCase):
    def test_catalog_entry_and_op(self):
        spec = catalog.actions()["unfake"]
        self.assertTrue(spec["wired"])
        self.assertFalse(spec["gpu"])
        self.assertEqual(spec["takes"], "picture")
        self.assertEqual(spec["makes"], "still")
        self.assertEqual(spec["ops"], ["unfake"])
        self.assertIn("unfake", chain.FINISH_ACTIONS)
        self.assertEqual(chain.kinds()["unfake"]["takes"], ["picture"])
        self.assertEqual(chain.kinds()["unfake"]["gives"], "picture")
        from depthdriver.ops import builtin_ops
        self.assertIn("unfake", builtin_ops())

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "game"
        shutil.copytree(FIXTURE, self.root)
        self.game = load_game(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def _picture(self, backend) -> Path:
        src = backend.wip() / "gen" / "src.png"
        src.parent.mkdir(parents=True, exist_ok=True)
        true_art(24, 18).resize((144, 108), Image.NEAREST).save(src)
        return src

    def test_real_runner_recovers_the_grid(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        src = self._picture(backend)
        job = Job("unfake", doc["id"], {}, gpu=False, simulated=False)
        job.step = "art"
        out = backend.body_for("unfake", doc["id"], {"image": backend.rel(src)})(job)
        self.assertTrue(out["ok"])
        self.assertEqual((out["grid"]["cols"], out["grid"]["rows"]), (24, 18))
        made = backend.resolve_file(out["out"])
        with Image.open(made) as im:
            self.assertEqual(im.size, (24, 18))

    def test_real_runner_refuses_without_a_picture(self):
        backend = Backend(self.game)
        doc = backend.store.create("hero", "Test hero")
        job = Job("unfake", doc["id"], {}, gpu=False, simulated=False)
        with self.assertRaisesRegex(ApiError, "pick a picture"):
            backend.body_for("unfake", doc["id"], {})(job)

    def test_practice_runner_fakes_a_result(self):
        backend = SimBackend(self.game)
        doc = backend.store.create("hero", "Test hero")
        job = Job("unfake", doc["id"], {}, gpu=False, simulated=True)
        job.step = "art"
        out = backend.body_for("unfake", doc["id"], {})(job)
        self.assertTrue(out["ok"])
        self.assertTrue(out["simulated"])
        self.assertEqual(len(out["added"]), 1)


if __name__ == "__main__":
    unittest.main()
