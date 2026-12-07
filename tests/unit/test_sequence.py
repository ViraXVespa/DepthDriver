"""Frame sequences: temporal palette hysteresis (snap-seq) and colour lock.

All fixtures are synthetic frame sequences made in the test: a flat shape whose
colour jitters around a palette boundary, and a banded body whose chroma
drifts. Adapted from agent-sprite-forge's quantize-seq / colour_lock ideas
(MIT, Copyright (c) 2026 0x0funky) — see depthdriver/imaging/sequence.py.
"""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from depthdriver.imaging import sequence as seq
from depthdriver.imaging.color import rgb_to_oklab
from depthdriver.ops import builtin_ops
from tests.unit.test_filters_wang import cli

RED = (200, 80, 80)
PURPLE = (170, 100, 130)
PALETTE = [RED, PURPLE]
# just on the RED side of the palette boundary in OKLab (nearest is RED, by ~0.00001)
BOUNDARY_RED = (186, 80, 110)
# just on the PURPLE side, a similar small step away
BOUNDARY_PURPLE = (188, 84, 114)


def frame(rgb, size=(8, 8)) -> Image.Image:
    arr = np.zeros((size[1], size[0], 4), np.uint8)
    arr[..., :3] = rgb
    arr[..., 3] = 255
    return Image.fromarray(arr, "RGBA")


def colour_at(im: Image.Image, x=0, y=0):
    return tuple(int(v) for v in np.asarray(im)[y, x, :3])


class TestHysteresis(unittest.TestCase):
    def test_jitter_around_a_boundary_is_held(self):
        frames = [frame(c) for c in [BOUNDARY_RED, BOUNDARY_PURPLE] * 3]
        out, stats = seq.snap_sequence(frames, PALETTE, mode="once")
        self.assertEqual([colour_at(f) for f in out], [RED] * 6)
        self.assertGreater(stats["held_px"], 0)
        self.assertEqual(stats["flips"], 0)
        self.assertGreater(stats["flips_without_hysteresis"], 0)
        self.assertEqual(stats["noise_flips"], 0)
        self.assertGreater(stats["noise_flips_without_hysteresis"], 0)
        self.assertEqual(stats["noise_flip_reduction"], 1.0)

    def test_a_real_change_still_switches(self):
        blue = (40, 60, 200)
        frames = [frame(RED), frame(RED), frame(blue), frame(blue)]
        out, stats = seq.snap_sequence(frames, [RED, blue], mode="once")
        self.assertEqual([colour_at(f) for f in out], [RED, RED, blue, blue])
        self.assertEqual(stats["held_px"], 0)

    def test_loop_seeding_stops_the_wrap_pop(self):
        # frame 1 sits just on the RED side of the boundary, the rest of the
        # loop is PURPLE: unseeded, frame 1 pops against the last frame
        frames = [frame(BOUNDARY_RED), frame(PURPLE), frame(PURPLE), frame(PURPLE)]
        once, _ = seq.snap_sequence(frames, PALETTE, mode="once")
        loop, _ = seq.snap_sequence(frames, PALETTE, mode="loop")
        self.assertEqual(colour_at(once[0]), RED)
        self.assertEqual(colour_at(loop[0]), PURPLE)
        self.assertEqual(colour_at(loop[0]), colour_at(loop[-1]))

    def test_shared_palette_is_learned_from_the_frames(self):
        cols = seq.build_shared_palette([frame(RED), frame(PURPLE)], 2)
        self.assertEqual(sorted(cols), sorted(PALETTE))

    def test_bad_sequences_are_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "same size"):
            seq.snap_sequence([frame(RED), frame(RED, (4, 4))], PALETTE)
        with self.assertRaisesRegex(ValueError, "at least one frame"):
            seq.snap_sequence([], PALETTE)
        with self.assertRaisesRegex(ValueError, "mode is"):
            seq.snap_sequence([frame(RED)], PALETTE, mode="sideways")


def body(top, mid, bot) -> Image.Image:
    """A banded body on clear pixels: three horizontal blocks, feet at the bottom."""
    arr = np.zeros((36, 24, 4), np.uint8)
    arr[2:12, 3:21, :3] = top
    arr[12:24, 3:21, :3] = mid
    arr[24:34, 3:21, :3] = bot
    arr[2:34, 3:21, 3] = 255
    return Image.fromarray(arr, "RGBA")


MASTER_TOP, MASTER_MID, MASTER_BOT = (180, 60, 50), (200, 170, 140), (60, 80, 180)
DRIFT_TOP, DRIFT_BOT = (162, 88, 42), (110, 60, 190)


def chroma_distance(im: Image.Image, x, y, target) -> float:
    lab = rgb_to_oklab(np.asarray(im)[y, x, :3].reshape(1, 1, 3).astype(np.uint8)).astype(float)[0, 0]
    ref = rgb_to_oklab(np.array(target, np.uint8).reshape(1, 1, 3)).astype(float)[0, 0]
    return float(np.linalg.norm(lab[1:] - ref[1:]))


class TestColourLock(unittest.TestCase):
    def setUp(self):
        self.master = body(MASTER_TOP, MASTER_MID, MASTER_BOT)
        self.drift = body(DRIFT_TOP, MASTER_MID, DRIFT_BOT)

    def test_chroma_drift_is_removed(self):
        out, stats = seq.colour_lock([self.master, self.drift, self.drift], self.master)
        self.assertGreater(stats["mean_shift"], 0)
        for y, target in ((6, MASTER_TOP), (29, MASTER_BOT)):
            before = chroma_distance(self.drift, 10, y, target)
            after = chroma_distance(out[1], 10, y, target)
            self.assertLess(after, before * 0.7, (y, before, after))
        # the undrifted middle block is left alone
        self.assertEqual(colour_at(out[1], 10, 18), MASTER_MID)

    def test_lightness_is_byte_identical_in_oklab(self):
        arr = np.asarray(self.drift)
        lab = rgb_to_oklab(arr[..., :3])
        ref_lab, ref_band = seq.reference_colours(self.master)
        locked, _stats = seq.lock_oklab(lab, arr[..., 3], ref_lab, ref_band)
        self.assertTrue(np.array_equal(lab[..., 0], locked[..., 0]))
        # and at the picture level it survives the round trip to 8-bit RGB
        out, _ = seq.colour_lock([self.drift], self.master)
        before = rgb_to_oklab(arr[..., :3])[..., 0]
        after = rgb_to_oklab(np.asarray(out[0])[..., :3])[..., 0]
        solid = arr[..., 3] > 0
        self.assertLessEqual(float(np.abs(after - before)[solid].max()), 0.01)

    def test_alpha_never_changes_and_first_frame_is_the_default_reference(self):
        out, stats = seq.colour_lock([self.master, self.drift])
        self.assertEqual(stats["frames"], 2)
        for f in out:
            self.assertTrue(np.array_equal(np.asarray(f)[..., 3], np.asarray(self.master)[..., 3]))

    def test_an_opaque_reference_is_refused_in_plain_words(self):
        flat = Image.new("RGBA", (24, 36), (10, 20, 30, 255))
        with self.assertRaisesRegex(ValueError, "no transparency"):
            seq.colour_lock([self.drift], flat)


class TestWiring(unittest.TestCase):
    def test_ops_are_registered(self):
        ops = builtin_ops()
        self.assertIn("snap-seq", ops)
        self.assertIn("colour-lock", ops)
        self.assertEqual(ops["snap-seq"].takes, "pictures")
        self.assertEqual(ops["colour-lock"].takes, "pictures")

    def test_cli_tools_write_every_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, c in enumerate([BOUNDARY_RED, BOUNDARY_PURPLE, BOUNDARY_RED]):
                frame(c).save(root / f"f{i}.png")
            out_dir = root / "seq"
            stdout, _ = cli("snap-seq", *[str(root / f"f{i}.png") for i in range(3)],
                            "--palette", "#c85050,#aa6482", "--mode", "once", "--out-dir", str(out_dir))
            self.assertIn("held_px", stdout)
            self.assertEqual(sorted(p.name for p in out_dir.glob("*.png")), ["f0.png", "f1.png", "f2.png"])
            lock_dir = root / "lock"
            body(MASTER_TOP, MASTER_MID, MASTER_BOT).save(root / "m.png")
            body(DRIFT_TOP, MASTER_MID, DRIFT_BOT).save(root / "d.png")
            stdout, _ = cli("colour-lock", str(root / "m.png"), str(root / "d.png"),
                            "--master", str(root / "m.png"), "--out-dir", str(lock_dir))
            self.assertIn("mean_shift", stdout)
            self.assertEqual(sorted(p.name for p in lock_dir.glob("*.png")), ["d.png", "m.png"])


if __name__ == "__main__":
    unittest.main()
