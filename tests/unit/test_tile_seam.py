"""Tile seam pass: the latent-roll maths, and the tile workflow's wiring of it.

The maths module is loaded by file path on purpose: the node pack lives outside the
`depthdriver` package (ComfyUI loads it, not DepthDriver), and its ComfyUI shell needs
torch, which the test venv does not have. The pure module needs neither.
"""
from __future__ import annotations

import importlib.util
import json
import re
import unittest
from pathlib import Path

import numpy as np

from depthdriver.comfy import workflows as W
from depthdriver.core import catalog

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "comfy_nodes" / "dd_seamless_tile"


def _load_math():
    spec = importlib.util.spec_from_file_location("dd_seam_math", PACK / "seam_math.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


M = _load_math()


def _load_nodes():
    """The pack's ComfyUI shell, loaded as part of its package so its relative
    import of the maths module resolves. It never imports torch itself — the
    tensors below are numpy arrays wearing a `.dim()` — so it loads here."""
    import sys
    import types

    pkg_name = "dd_seamless_tile_pack"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(PACK)]
        sys.modules[pkg_name] = pkg
    spec = importlib.util.spec_from_file_location(f"{pkg_name}.nodes", PACK / "nodes.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{pkg_name}.nodes"] = mod
    spec.loader.exec_module(mod)
    return mod


class FakeTensor(np.ndarray):
    """A numpy array with the one torch-ism the shell reads: `.dim()`."""

    def __new__(cls, data):
        return np.asarray(data, dtype=np.float32).view(cls)

    def dim(self):
        return self.ndim


class FakeModel:
    def __init__(self):
        self.wrapper = None

    def clone(self):
        return self

    def set_model_unet_function_wrapper(self, wrapper):
        self.wrapper = wrapper


class RollOffsets(unittest.TestCase):
    def test_offsets_are_patch_aligned_and_inside_the_latent(self):
        for t in (0.0, 1.0, 17.5, 250.0, 999.0, 1000.0):
            dy, dx = M.roll_offsets(t, 64, 48, patch=2)
            self.assertEqual((dy % 2, dx % 2), (0, 0), t)
            self.assertTrue(0 <= dy < 64 and 0 <= dx < 48, t)

    def test_offsets_change_from_step_to_step(self):
        seen = {M.roll_offsets(t, 64, 64, patch=2) for t in range(0, 1000, 37)}
        self.assertGreater(len(seen), 10)

    def test_same_timestep_same_offset(self):
        # The conditional and unconditional passes of one step share a timestep:
        # they must roll together or the guidance would compare two pictures.
        self.assertEqual(M.roll_offsets(123.25, 64, 64), M.roll_offsets(123.25, 64, 64))

    def test_too_small_to_roll_in_whole_patches_stays_put(self):
        self.assertEqual(M.roll_offsets(10.0, 2, 2, patch=2), (0, 0))
        self.assertEqual(M.roll_offsets(10.0, 0, 8, patch=2)[0], 0)


class RollAndPad(unittest.TestCase):
    def test_roll_then_roll_back_is_the_picture(self):
        a = np.arange(64, dtype=np.float32).reshape(1, 8, 8)
        dy, dx = M.roll_offsets(42.0, 8, 8, patch=2)
        self.assertTrue(np.array_equal(M.roll_spatial(M.roll_spatial(a, dy, dx), -dy, -dx), a))

    def test_roll_moves_the_edge_into_the_middle(self):
        a = np.zeros((1, 4, 4), dtype=np.float32)
        a[0, :, 0] = 1.0  # the left edge column
        rolled = M.roll_spatial(a, 0, 2)
        self.assertTrue(np.array_equal(rolled[0, :, 2], np.ones(4, dtype=np.float32)))

    def test_wrap_pad_puts_the_opposite_edge_next_door(self):
        a = np.arange(16, dtype=np.float32).reshape(1, 4, 4)
        padded = M.wrap_pad(a, 1)
        self.assertEqual(padded.shape, (1, 6, 6))
        self.assertTrue(np.array_equal(padded[0, 1:-1, 1:-1], a[0]))
        self.assertTrue(np.array_equal(padded[0, 0, 1:-1], a[0, -1]))   # above the top: the bottom row
        self.assertTrue(np.array_equal(padded[0, 1:-1, 0], a[0, :, -1]))  # left of the left: the right column

    def test_crop_amounts_follow_the_measured_decode_scale(self):
        # The first size is the padded latent that was decoded, the second its picture.
        self.assertEqual(M.crop_amounts((40, 40), (320, 320), 4), (32, 32))  # 8x VAE
        self.assertEqual(M.crop_amounts((36, 20), (144, 160), 2), (8, 16))   # non-square, non-uniform
        self.assertEqual(M.crop_amounts((32, 32), (256, 256), 0), (0, 0))

    def test_pad_decode_crop_round_trip_keeps_size_and_wrap(self):
        a = np.arange(64, dtype=np.float32).reshape(1, 1, 8, 8)
        decoded = M.wrap_pad(a, 2)  # a stand-in decode at scale 1
        py, px = M.crop_amounts((12, 12), (12, 12), 2)
        top, left, h, w = M.centre_crop_hw((12, 12), (12 - 2 * py, 12 - 2 * px))
        self.assertTrue(np.array_equal(decoded[..., top:top + h, left:left + w], a))


class WrapperCalls(unittest.TestCase):
    """The seam model's wrapper, driven the way ComfyUI actually calls it.

    Regression: the wrapper was written for the executor style only, and the
    sampler's dict-style call — wrapper(apply_model, {"input": ..., "timestep":
    ..., "c": {...}}) — died with "missing 1 required positional argument:
    'timestep'" on the first real run, so no tile ever generated.
    """

    def setUp(self):
        self.nodes = _load_nodes()
        self.model = FakeModel()
        self.nodes.DDSeamlessTileModel().patch(self.model, 2)
        self.wrapper = self.model.wrapper
        self.x = FakeTensor(np.arange(2 * 3 * 8 * 8, dtype=np.float32).reshape(2, 3, 8, 8))
        self.dy, self.dx = M.roll_offsets(100.0, 8, 8, patch=2)
        self.assertTrue(self.dy or self.dx)  # the test timestep must actually roll

    def _rolled(self, a):
        return np.roll(np.asarray(a), (self.dy, self.dx), axis=(-2, -1))

    def test_dict_style_rolls_the_input_and_rolls_the_answer_back(self):
        seen = {}

        def apply_model(input_x, timestep, **c):
            seen.update(x=input_x, t=timestep, c=c)
            return input_x * 2

        out = self.wrapper(apply_model, {"input": self.x, "timestep": 100.0,
                                         "c": {"c_crossattn": "cond"}, "cond_or_uncond": [0]})
        self.assertTrue(np.array_equal(np.asarray(seen["x"]), self._rolled(self.x)))
        self.assertEqual(seen["t"], 100.0)
        self.assertEqual(seen["c"], {"c_crossattn": "cond"})
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(self.x) * 2))

    def test_executor_style_rolls_the_same_way(self):
        seen = {}

        def executor(x, timestep, **kwargs):
            seen["x"] = x
            return x

        out = self.wrapper(executor, self.x, 100.0)
        self.assertTrue(np.array_equal(np.asarray(seen["x"]), self._rolled(self.x)))
        self.assertTrue(np.array_equal(np.asarray(out), np.asarray(self.x)))

    def test_executor_object_is_called_through_its_execute(self):
        class Executor:
            def __init__(self):
                self.seen = None

            def execute(self, x, timestep, **kwargs):
                self.seen = x
                return x

        executor = Executor()
        self.wrapper(executor, self.x, 100.0)
        self.assertTrue(np.array_equal(np.asarray(executor.seen), self._rolled(self.x)))

    def test_non_spatial_latent_passes_through_untouched(self):
        flat = FakeTensor(np.zeros((2, 3), dtype=np.float32))
        seen = {}

        def apply_model(input_x, timestep, **c):
            seen["x"] = input_x
            return input_x

        self.wrapper(apply_model, {"input": flat, "timestep": 100.0, "c": {}})
        self.assertIs(seen["x"], flat)


class WorkflowWiring(unittest.TestCase):
    def setUp(self):
        self.entry = next(w for w in catalog.workflows() if w["id"] == "tile-seamless")
        self.ui = W.load(ROOT / "workflows" / self.entry["file"])

    def test_the_tile_workflow_carries_the_seam_pass(self):
        api = W.to_api(self.ui, {"prompt": "p", "negative": "n", "seed": 3, "save": "dd/x"})
        sampler = W.by_class(api, "KSampler")[0][1]
        patch_id = sampler["inputs"]["model"][0]
        self.assertEqual(api[patch_id]["class_type"], "DDSeamlessTileModel")
        loader = W.by_class(api, "UNETLoader")[0][0]
        self.assertEqual(api[patch_id]["inputs"]["model"], [loader, 0])
        self.assertEqual(api[patch_id]["inputs"]["patch_size"], 2)
        decode_id, decode = W.by_class(api, "DDSeamlessVAEDecode")[0]
        self.assertEqual(decode["inputs"]["pad"], 4)
        sampler_id = W.by_class(api, "KSampler")[0][0]
        self.assertEqual(decode["inputs"]["samples"], [sampler_id, 0])
        scale = W.by_title(api, "Scale")[1]
        self.assertEqual(scale["inputs"]["image"], [decode_id, 0])

    def test_catalog_declares_the_nodes_the_file_uses(self):
        types = {n["type"] for n in self.ui["nodes"]}
        for name in self.entry.get("nodes") or []:
            self.assertIn(name, types)
        self.assertEqual(sorted(self.entry.get("nodes") or []),
                         ["DDSeamlessTileModel", "DDSeamlessVAEDecode"])

    def test_the_pack_defines_both_node_classes(self):
        src = (PACK / "nodes.py").read_text(encoding="utf-8")
        for name in ("DDSeamlessTileModel", "DDSeamlessVAEDecode"):
            self.assertRegex(src, rf"class {name}\b")
            self.assertIn(f'"{name}": {name}', src)
        init = (PACK / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("NODE_CLASS_MAPPINGS", init)

    def test_no_copied_pack_identity(self):
        # The pack is DepthDriver's own: its files must not carry another project's
        # name or node prefix (the technique was borrowed, the code was not).
        for path in PACK.rglob("*"):
            if path.is_file() and path.suffix in (".py", ".md"):
                self.assertNotIn("spritekiln", path.read_text(encoding="utf-8").lower(), path.name)
                self.assertNotIn("SK_", path.read_text(encoding="utf-8"), path.name)


class FakeDecoded(FakeTensor):
    """A decoded picture the way ComfyUI returns one: channels-last (BHWC)."""

    def contiguous(self):
        return self


class FakeVAE:
    """Stands in for ComfyUI's VAE: decode a latent to a channels-last picture
    at a fixed scale, each channel a distinct, position-coded pattern so a
    test can tell the channels apart and see where a crop landed."""

    def __init__(self, scale: int, channels: int):
        self.scale = scale
        self.channels = channels
        self.seen = None

    def decode(self, latent):
        self.seen = latent
        h, w = int(latent.shape[-2]) * self.scale, int(latent.shape[-1]) * self.scale
        yy, xx = np.mgrid[0:h, 0:w]
        img = np.stack([c * 100000 + yy * 100 + xx for c in range(self.channels)], axis=-1)
        return FakeDecoded(img[None])


class SeamlessDecodeCrop(unittest.TestCase):
    """The decode node's crop, driven the way ComfyUI drives it.

    Regression (issue #147): the crop read the decoded picture's last two axes
    as (height, width), but ComfyUI pictures are channels-last — so the crop
    sliced the width and the CHANNEL axis. On the Qwen 2.1 VAE (16x, RGBA)
    with the tile workflow's 8x8 latent and pad 4, the channels were cut from
    four to two and the saved tile rendered grayscale; the height axis was
    never cropped at all, on any VAE.
    """

    def setUp(self):
        self.nodes = _load_nodes()
        self.node = self.nodes.DDSeamlessVAEDecode()

    def test_qwen_rgba_decode_keeps_all_channels_and_crops_both_axes(self):
        vae = FakeVAE(scale=16, channels=4)
        latent = FakeTensor(np.zeros((1, 64, 8, 8), dtype=np.float32))
        (out,) = self.node.decode({"samples": latent}, vae, 4)
        # The padded latent (16x16) was decoded, then cropped back to the
        # unpadded picture: 128x128, all four channels still there.
        self.assertEqual(tuple(out.shape), (1, 128, 128, 4))
        self.assertEqual(tuple(vae.seen.shape), (1, 64, 16, 16))
        # Channel 0 and channel 3 carry their own values (not a cut-down set),
        # and the kept window is the centre of the padded decode.
        self.assertEqual(float(out[0, 0, 0, 0]), 64 * 100 + 64)
        self.assertEqual(float(out[0, 0, 0, 3]), 3 * 100000 + 64 * 100 + 64)
        self.assertEqual(float(out[0, -1, -1, 1]), 100000 + 191 * 100 + 191)

    def test_three_channel_decode_crops_height_as_well_as_width(self):
        vae = FakeVAE(scale=8, channels=3)
        latent = FakeTensor(np.zeros((1, 16, 10, 12), dtype=np.float32))
        (out,) = self.node.decode({"samples": latent}, vae, 2)
        self.assertEqual(tuple(out.shape), (1, 80, 96, 3))
        self.assertEqual(float(out[0, 0, 0, 0]), 16 * 100 + 16)

    def test_pad_zero_decodes_the_latent_itself_untouched(self):
        vae = FakeVAE(scale=16, channels=4)
        latent = FakeTensor(np.zeros((1, 64, 8, 8), dtype=np.float32))
        (out,) = self.node.decode({"samples": latent}, vae, 0)
        self.assertIs(vae.seen, latent)
        self.assertEqual(tuple(out.shape), (1, 128, 128, 4))


if __name__ == "__main__":
    unittest.main()
