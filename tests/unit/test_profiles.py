"""Hardware profiles: schema, catalog consistency, fit rules, pick precedence, doctor and studio wiring."""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import GameCase

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core import catalog, profiles
from depthdriver.studio.sim import SimBackend


class Shipped(unittest.TestCase):
    def test_every_profile_is_valid(self):
        self.assertEqual(profiles.problems(), [])
        self.assertEqual(set(profiles.all_profiles()), {"8gb", "12gb", "16gb", "24gb"})

    def test_only_16gb_is_reference(self):
        status = {pid: p["status"] for pid, p in profiles.all_profiles().items()}
        self.assertEqual(status, {"8gb": "community", "12gb": "community", "16gb": "reference", "24gb": "community"})

    def test_every_pick_has_a_reason(self):
        for pid, p in profiles.all_profiles().items():
            for kind in p["models"]:
                self.assertTrue(p["why"].get(kind), f"{pid} {kind} has no why line")

    def test_reference_picks_fit_their_profile(self):
        for pid, p in profiles.all_profiles().items():
            for kind, wid in p["models"].items():
                f = profiles.fit(p, catalog.workflow(wid))
                self.assertIn(f["state"], ("fits", "tight"), f"{pid} picks {wid}, which is {f['state']}")

    def test_bad_profile_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "4gb.toml"
            bad.write_text('schema = "dd.profile/1"\nid = "four"\nlabel = "x"\nstatus = "measured"\nvram_gb = 4\nram_gb = 16\n'
                           '[models]\nstill = "qwen3-vl-int8"\nmesh = "nope"\n')
            text = "\n".join(profiles.problems(bad))
        self.assertIn("must match the file name", text)
        self.assertIn("is a review workflow", text)
        self.assertIn("'nope' is not in", text)
        self.assertIn("status", text)

    def test_a_bom_profile_is_the_same_profile(self):
        # Issue #1855: a byte-order mark an editor left in a profile is
        # tolerated, as it is in the game config.
        src = sorted(profiles.PROFILES_DIR.glob("*.toml"))[0]
        with tempfile.TemporaryDirectory() as tmp:
            marked = Path(tmp) / src.name
            marked.write_bytes(b"\xef\xbb\xbf" + src.read_bytes())
            self.assertEqual(profiles.problems(marked), [])

    def test_a_utf16_profile_is_a_problem_in_plain_words(self):
        src = sorted(profiles.PROFILES_DIR.glob("*.toml"))[0]
        with tempfile.TemporaryDirectory() as tmp:
            marked = Path(tmp) / src.name
            marked.write_bytes(b"\xff\xfe" + src.read_bytes().decode("utf-8").encode("utf-16-le"))
            text = "\n".join(profiles.problems(marked))
        self.assertIn("is not UTF-8 text (saved as UTF-16?)", text)


class Fit(unittest.TestCase):
    def setUp(self):
        self.p16 = profiles.all_profiles()["16gb"]

    def test_16gb_matches_the_measured_labels(self):
        # docs/VRAM.md: Hi3D 11,267 MiB "Yes", Qwen3-VL 12,502 "Yes, tight", Direct3D-V3 8,889 "Yes",
        # Krea 2 Turbo 14,449 "Yes, tight" (measured 2026-12-06; it carried no number before).
        state = lambda wid: profiles.fit(self.p16, catalog.workflow(wid))["state"]
        self.assertEqual(state("hi3d-int8"), "fits")
        self.assertEqual(state("qwen3-vl-int8"), "tight")
        self.assertEqual(state("direct3d-v3-1536"), "fits")
        self.assertEqual(state("qwen-bf16"), "tight")
        self.assertEqual(state("qwen-bf16-edit"), "tight")
        self.assertEqual(state("krea2-turbo"), "tight")
        self.assertEqual(state("proportion-fix"), "unknown")

    def test_estimates_say_so(self):
        # No shipped setup still carries an estimate (Hunyuan3D 2.0 multi-view
        # and turbo were the last; measured 2026-12-07), so the estimate path
        # is exercised on a fabricated row: a peak from an estimate says so.
        f = profiles.fit(self.p16, {"id": "unmeasured-example", "vram_mib": None,
                                    "vram_est_mib": 10240})
        self.assertEqual(f["source"], "estimate")
        self.assertIn("(estimate)", f["words"])
        f = profiles.fit(self.p16, catalog.workflow("hunyuan-2.0-mv"))
        self.assertEqual((f["source"], f["peak_mib"]), ("measured", 6216))
        self.assertNotIn("(estimate)", f["words"])
        f = profiles.fit(self.p16, catalog.workflow("hunyuan-2.0-mv-turbo"))
        self.assertEqual((f["source"], f["peak_mib"]), ("measured", 10126))
        self.assertNotIn("(estimate)", f["words"])
        f = profiles.fit(self.p16, catalog.workflow("qwen-int8"))
        self.assertEqual((f["source"], f["peak_mib"]), ("measured", 8024))
        # Klein carried the estimate this test used to read; the starter-model
        # comparison measured it (8.73 GB at 512x512), so it says "measured" now.
        f = profiles.fit(self.p16, catalog.workflow("klein-base-4b"))
        self.assertEqual((f["source"], f["peak_mib"]), ("measured", 8940))
        self.assertNotIn("(estimate)", f["words"])

    def test_too_big_and_override(self):
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.fit(p8, catalog.workflow("qwen3-vl-int8"))["state"], "too_big")
        p = {**p8, "workflows": {"qwen3-vl-int8": {"fit": "heavy", "why": "offloaded"}}}
        self.assertEqual(profiles.fit(p, catalog.workflow("qwen3-vl-int8"))["state"], "heavy")
        self.assertEqual(profiles.fit(None, catalog.workflow("qwen-int8"))["state"], "unknown")


class Pick(unittest.TestCase):
    def test_starter_default_is_klein(self):
        # Vira's 2026-12-07 pick from the model comparison: every profile starts
        # still/edit on FLUX.2 klein base 4B fp8 (Apache-2.0), not Qwen-Image.
        for pid, p in profiles.all_profiles().items():
            self.assertEqual(profiles.pick("still", {}, p), ("klein-base-4b", "profile"), pid)
            self.assertEqual(profiles.pick("edit", {}, p), ("klein-base-4b-edit", "profile"), pid)

    def test_game_over_profile_over_catalog(self):
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.pick("edit", {}, p8), ("klein-base-4b-edit", "profile"))
        self.assertEqual(profiles.pick("edit", {"edit": "qwen-int8-edit"}, p8), ("qwen-int8-edit", "game"))
        self.assertEqual(profiles.pick("review", {}, p8), ("qwen3-vl-int8", "catalog"))
        self.assertEqual(profiles.pick("edit", {"edit": "not-a-workflow"}, p8), ("klein-base-4b-edit", "profile"))
        self.assertEqual(profiles.pick(None, {}, p8), (None, "catalog"))


class Wiring(GameCase):
    def run_cli(self, *argv, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}), contextlib.redirect_stdout(out):
            code = main(list(argv))
        return code, out.getvalue()

    def test_doctor_reports_the_profile(self):
        code, text = self.run_cli("doctor", "--game", str(self.root), env={"DD_GPU_PROFILE": "12gb"})
        self.assertIn("hardware profile 12gb: 12 GB GPU", text)
        self.assertIn("community recommendation, untested", text)
        self.assertIn("still: klein-base-4b (", text)

    def test_doctor_flags_an_unknown_profile(self):
        code, text = self.run_cli("doctor", "--game", str(self.root), env={"DD_GPU_PROFILE": "3gb"})
        self.assertIn("FIX hardware profile '3gb' is not in profiles/", text)
        self.assertEqual(code, 1)

    def test_profiles_command(self):
        code, text = self.run_cli("profiles", "--check")
        self.assertEqual((code, text.strip()), (0, "OK"))
        code, text = self.run_cli("profiles", env={"DD_GPU_PROFILE": "24gb"})
        self.assertEqual(code, 0)
        self.assertIn("* 24gb", text)
        self.assertIn("direct3d-v3-1536", text)
        self.assertNotIn("problem:", text)

    def test_list_mode_prints_the_problems_it_fails_on(self):
        bad = ["6gb names a workflow that is not in the catalog"]
        with mock.patch.object(profiles, "problems", return_value=bad):
            code, text = self.run_cli("profiles", env={"DD_GPU_PROFILE": "16gb"})
        self.assertEqual(code, 1)
        self.assertIn("problem: 6gb names a workflow that is not in the catalog", text)
        self.assertIn("* 16gb", text)

    def test_studio_shows_fit_and_picks(self):
        with mock.patch.dict(os.environ, {"DD_GPU_PROFILE": "8gb"}):
            b = SimBackend(load_game(self.root))
        info = b.info()
        self.assertEqual(info["profile"]["id"], "8gb")
        reg = info["registry"]
        self.assertEqual(reg["setups"]["qwen3-vl-int8"]["fit"]["state"], "too_big")
        game_models = load_game(self.root).models
        want = game_models.get("edit") or "klein-base-4b-edit"
        self.assertEqual(reg["picks"]["edit"]["id"], want)


class MadeProfiles(unittest.TestCase):
    """Profiles a person builds (the studio's setup writes them): rendered in
    the shipped shape, validated by the same problems() the CLI check runs,
    and refused — with nothing written — when they do not hold up."""

    DOC = {"schema": "dd.profile/1", "id": "6gb", "label": "6 GB GPU (mine)",
           "status": "community", "vram_gb": 6, "ram_gb": 16,
           "about": "A small card, picked by hand.",
           "models": {"still": "klein-base-4b", "audio": "stable-audio-3"},
           "why": {"still": "The smallest measured picture setup.",
                   "audio": "Measured 2,492 MiB.",
                   "review": "Left out: the review setup measured 12,502 MiB."},
           "offload": {"text_encoder": "cpu", "free_between_families": True, "lowvram": True}}

    def test_write_lands_a_valid_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            where = Path(tmp)
            self.assertEqual(profiles.write_profile(dict(self.DOC), where), [])
            landed = where / "6gb.toml"
            self.assertTrue(landed.is_file())
            self.assertEqual(profiles.problems(landed), [])
            self.assertEqual(profiles.origin_of(landed), "studio")
            rows = {d["id"]: d for d in profiles.collect(where)}
            self.assertEqual(rows["6gb"]["origin"], "studio")
            self.assertEqual(rows["16gb"]["origin"], "shipped")
            self.assertEqual(rows["6gb"]["models"]["still"], "klein-base-4b")

    def test_write_refuses_an_existing_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            where = Path(tmp)
            self.assertEqual(profiles.write_profile(dict(self.DOC), where), [])
            again = profiles.write_profile(dict(self.DOC), where)
            self.assertTrue(any("already exists" in p for p in again), again)
            shipped = profiles.write_profile({**self.DOC, "id": "16gb"}, where)
            self.assertTrue(any("already exists" in p for p in shipped), shipped)

    def test_write_refuses_a_bad_profile_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            where = Path(tmp)
            bad = {**self.DOC, "id": "5gb", "models": {"still": "qwen3-vl-int8", "mesh": "nope"}}
            probs = profiles.write_profile(bad, where)
            self.assertTrue(any("is a review workflow" in p for p in probs), probs)
            self.assertTrue(any("is not in" in p for p in probs), probs)
            self.assertFalse((where / "5gb.toml").exists())
            self.assertEqual([p.name for p in where.glob("*.toml")], [])

    def test_render_keeps_measured_on(self):
        # Issue #1950: a profile's measurement record (the vendors and
        # devices its picks were measured on) survives the render, so a
        # made profile can carry it like the shipped 16 GB one does.
        doc = {**self.DOC, "measured_on": ["NVIDIA GeForce RTX 3080 Laptop GPU"]}
        text = profiles.render_profile(doc)
        self.assertIn('measured_on = ["NVIDIA GeForce RTX 3080 Laptop GPU"]', text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "6gb.toml"
            path.write_text(text, encoding="utf-8")
            landed = profiles._read(path)
            self.assertEqual(profiles.problems(path), [])
        self.assertEqual(landed["measured_on"], doc["measured_on"])

    def test_render_round_trips(self):
        text = profiles.render_profile(self.DOC, studio=True)
        self.assertIn(profiles.STUDIO_MARKER, text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "6gb.toml"
            path.write_text(text, encoding="utf-8")
            doc = profiles._read(path)
        self.assertEqual(doc["models"], self.DOC["models"])
        self.assertEqual(doc["offload"], self.DOC["offload"])
        self.assertEqual(doc["why"]["review"], self.DOC["why"]["review"])


if __name__ == "__main__":
    unittest.main()
