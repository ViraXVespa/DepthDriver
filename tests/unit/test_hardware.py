"""The studio's Hardware surface (#539): this PC, its profiles, making a new
one, and the license gate in front of any download.

Practice mode walks the whole flow against its own profiles folder with a
made-up card below every shipped profile; real mode is exercised with the
profiles folder and the fetcher faked — no GPU, no network, no real
downloads, and the machine's real profiles folder is never written.
"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import cleanup, fresh_game  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.config.load import load_game
from depthdriver.core import profiles
from depthdriver.setup import core as setup_core
from depthdriver.studio.backend import ApiError, Backend
from depthdriver.studio.sim import SimBackend

PICKS = [{"kind": "still", "workflow": "klein-base-4b", "why": "The smallest measured picture setup."},
         {"kind": "audio", "workflow": "stable-audio-3", "why": "Measured 2,492 MiB."},
         {"kind": "review", "workflow": "", "why": "Left out: the review setup measured 12,502 MiB."}]


def new_profile_body(**over):
    body = {"id": "5gb", "label": "5 GB GPU (mine)", "vram_gb": 5, "ram_gb": 16,
            "about": "A small card, picked by hand.", "picks": PICKS,
            "offload": {"text_encoder": "cpu", "free_between_families": True, "lowvram": True}}
    body.update(over)
    return body


class PracticeFlow(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.b = SimBackend(load_game(self.root))

    def tearDown(self):
        cleanup(self.root)

    def test_payload_is_the_practice_card_below_every_profile(self):
        hw = self.b.hardware()
        self.assertTrue(hw["simulated"])
        self.assertEqual(hw["machine"]["vram_gb"], 5.0)
        self.assertTrue(hw["assessment"]["below_all"])
        self.assertEqual({p["id"] for p in hw["profiles"]}, {"8gb", "12gb", "16gb", "24gb"})
        by_id = {s["id"]: s for s in hw["setups"]}
        self.assertTrue(by_id["krea2-turbo"]["gated"])
        self.assertEqual(by_id["krea2-turbo"]["licenses"][0]["name"], "Krea 2 Community License")
        kinds = {k["kind"]: k for k in hw["kinds"]}
        self.assertIn("klein-base-4b", {s["id"] for s in kinds["still"]["setups"]})

    def test_create_and_activate_stay_in_practice(self):
        out = self.b.hardware_create_profile(new_profile_body())
        self.assertEqual(out["created"], "5gb")
        made = next(p for p in out["hardware"]["profiles"] if p["id"] == "5gb")
        self.assertEqual(made["origin"], "studio")
        self.assertFalse(made["tested"])
        self.assertEqual({p["kind"] for p in made["picks"]}, {"still", "audio"})
        self.assertEqual({row["kind"] for row in made["left_out"]}, {"review"})
        self.assertTrue((self.b.hw_profiles_dir() / "5gb.toml").is_file())
        out = self.b.hardware_set_active({"profile": "5gb"})
        self.assertEqual(out["hardware"]["active"], "5gb")

    def test_create_refusals_carry_the_reasons(self):
        with self.assertRaises(ApiError) as ctx:
            self.b.hardware_create_profile(new_profile_body(picks=[{"kind": "still", "workflow": "klein-base-4b", "why": ""}]))
        self.assertIn("why line", ctx.exception.message)
        with self.assertRaises(ApiError) as ctx:
            self.b.hardware_create_profile(new_profile_body(id="16gb"))
        self.assertIn("was not saved", ctx.exception.message)
        self.assertTrue(any("already exists" in p for p in ctx.exception.extra["problems"]))

    def test_download_is_refused_in_practice(self):
        with self.assertRaises(ApiError) as ctx:
            self.b.hardware_download({"setups": ["klein-base-4b"]})
        self.assertEqual(ctx.exception.status, 409)
        self.assertIn("Practice mode can't download", ctx.exception.message)


class RealMode(unittest.TestCase):
    def setUp(self):
        self.root = fresh_game()
        self.tmp = Path(tempfile.mkdtemp(prefix="dd-hw-"))
        self._patch = mock.patch.object(profiles, "PROFILES_DIR", self.tmp)
        self._patch.start()
        profiles.all_profiles.cache_clear()
        self.b = Backend(load_game(self.root))

    def tearDown(self):
        self._patch.stop()
        profiles.all_profiles.cache_clear()
        cleanup(self.root)

    def test_create_writes_where_profiles_live(self):
        out = self.b.hardware_create_profile(new_profile_body())
        self.assertEqual(out["created"], "5gb")
        self.assertTrue((self.tmp / "5gb.toml").is_file())
        self.assertEqual(profiles.problems(self.tmp / "5gb.toml"), [])

    def test_download_needs_the_models_folder(self):
        with self.assertRaises(ApiError) as ctx:
            self.b.hardware_download({"setups": ["klein-base-4b"]})
        self.assertIn("models folder is not set", ctx.exception.message)

    def test_license_gate_stands_before_any_download(self):
        models_dir = self.tmp / "models"
        models_dir.mkdir()
        self.b._hw_models_dir = lambda: models_dir  # type: ignore[method-assign]
        with self.assertRaises(ApiError) as ctx:
            self.b.hardware_download({"setups": ["krea2-turbo"]})
        self.assertEqual(ctx.exception.status, 400)
        self.assertIn("License check first", ctx.exception.message)
        self.assertEqual(ctx.exception.extra["licenses"][0]["name"], "Krea 2 Community License")
        self.assertFalse(self.b._hw_download_state()["running"])

    def test_confirmed_download_fetches_the_missing_files(self):
        models_dir = self.tmp / "models"
        models_dir.mkdir()
        self.b._hw_models_dir = lambda: models_dir  # type: ignore[method-assign]

        def fake_fetch(source, dest, opener=None, token=None):
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as fh:  # sparse: the recorded size, no real bytes moved
                fh.truncate(int(source["size"]))
            return dest

        page = "https://huggingface.co/krea/Krea-2-Turbo"
        with mock.patch.object(setup_core, "fetch", fake_fetch):
            self.b.hardware_download({"setups": ["krea2-turbo"], "accepted": [page]})
            for _ in range(100):
                if not self.b._hw_download_state()["running"]:
                    break
                time.sleep(0.05)
        state = self.b._hw_download_state()
        self.assertFalse(state["running"])
        self.assertEqual(sorted(state["done"]),
                         ["krea2_turbo_fp8_scaled.safetensors", "qwen3vl_4b_fp8_scaled.safetensors",
                          "qwen_image_vae.safetensors"])
        after = {s["id"]: s for s in self.b.hardware()["setups"]}
        self.assertTrue(all(f["state"] == "ready" for f in after["krea2-turbo"]["files"]))


if __name__ == "__main__":
    unittest.main()
