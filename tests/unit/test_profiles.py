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
from depthdriver import shipcatalog as catalog
from depthdriver import hwprofiles as profiles
from depthdriver.studio.sim import SimBackend


class Shipped(unittest.TestCase):
    def test_every_profile_is_valid(self):
        self.assertEqual(profiles.problems(), [])
        self.assertEqual(set(profiles.all_profiles()), {"macos-6gb", "8gb", "12gb", "16gb", "24gb"})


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

    def test_game_over_profile_over_catalog(self):
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.pick("edit", {}, p8), ("klein-base-4b-edit", "profile"))
        self.assertEqual(profiles.pick("edit", {"edit": "qwen-int8-edit"}, p8), ("qwen-int8-edit", "game"))
        self.assertEqual(profiles.pick("edit", {"edit": "not-a-workflow"}, p8), ("klein-base-4b-edit", "profile"))
        self.assertEqual(profiles.pick(None, {}, p8), (None, "catalog"))

    def test_a_left_out_kind_has_no_pick(self):
        # Issue #1775: the community profiles leave kinds out on purpose,
        # with the reason in the kind's [why] line. The catalog fallback
        # used to hand a run of such a kind the catalog's first workflow
        # of it — the over-budget setup the profile was written to
        # exclude. A left-out kind now has no pick at all.
        p8 = profiles.all_profiles()["8gb"]
        for kind in ("review", "refine", "video"):
            self.assertEqual(profiles.pick(kind, {}, p8), (None, "profile"), kind)
            self.assertTrue(profiles.left_out(kind, {}, p8).startswith("Left out:"), kind)
        p12 = profiles.all_profiles()["12gb"]
        for kind in ("review", "video"):
            self.assertEqual(profiles.pick(kind, {}, p12), (None, "profile"), kind)
        # A kind the profile picks is not left out, why line and all.
        self.assertEqual(profiles.pick("refine", {}, p12), ("hi3d-int8", "profile"))
        self.assertIsNone(profiles.left_out("refine", {}, p12))
        p16 = profiles.all_profiles()["16gb"]
        self.assertEqual(profiles.pick("review", {}, p16), ("qwen3-vl-int8", "profile"))
        self.assertIsNone(profiles.left_out("review", {}, p16))

    def test_a_game_pin_overrides_a_left_out_kind(self):
        # Pinning in the game's [models] overrides the omission on
        # purpose; a pin that names no standing workflow does not.
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.pick("review", {"review": "qwen3-vl-int8"}, p8),
                         ("qwen3-vl-int8", "game"))
        self.assertIsNone(profiles.left_out("review", {"review": "qwen3-vl-int8"}, p8))
        self.assertEqual(profiles.pick("review", {"review": "not-a-workflow"}, p8),
                         (None, "profile"))

    def test_an_unmentioned_kind_still_falls_back_to_the_catalog(self):
        # Only a deliberate omission is honoured: a kind the profile
        # neither picks nor leaves out (no [why] line) still takes the
        # catalog's first workflow of the kind, on every profile.
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.pick("inpaint", {}, p8), ("proportion-fix", "catalog"))
        self.assertIsNone(profiles.left_out("inpaint", {}, p8))
        p16 = profiles.all_profiles()["16gb"]
        self.assertEqual(profiles.pick("segment", {}, p16), ("sam3-segment", "catalog"))
        # No profile at all: nothing is left out.
        self.assertEqual(profiles.pick("review", {}, None), ("qwen3-vl-int8", "catalog"))
        self.assertIsNone(profiles.left_out("review", {}, None))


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

    def test_doctor_names_a_left_out_kind_instead_of_the_catalog_pick(self):
        # Issue #1775: on the 12 GB profile the doctor used to report
        # review and video as catalog picks it knew were too big. It
        # now names them as what they are — kinds the profile leaves
        # out, with the profile's own reason.
        code, text = self.run_cli("doctor", "--game", str(self.root), env={"DD_GPU_PROFILE": "12gb"})
        self.assertIn("review: no setup — your 12gb hardware profile leaves review out: "
                      "Left out: Qwen3-VL 8B int8 peaked at 12,502 MiB, over 12 GB.", text)
        self.assertIn("video: no setup — your 12gb hardware profile leaves video out: "
                      "Left out: Wan 2.2 5B measured 13,809 MiB, over 12 GB.", text)
        self.assertNotIn("qwen3-vl-int8 (catalog pick)", text)
        self.assertNotIn("wan2.2-ti2v-5b (catalog pick)", text)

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


class PickTiered(unittest.TestCase):
    """The pick ladder (issue #1820): named tiers in standing order,
    then the profile/catalog tail `pick` stands on."""

    def test_tiers_stand_in_order(self):
        p8 = profiles.all_profiles()["8gb"]
        tiers = [("game", "qwen-int8-edit"), ("pack", "klein-base-4b-edit"), ("step", "qwen-bf16-edit")]
        self.assertEqual(profiles.pick_tiered("edit", tiers, p8, {}), ("qwen-int8-edit", "game"))
        tiers = [("game", None), ("pack", "klein-base-4b-edit"), ("step", "qwen-bf16-edit")]
        self.assertEqual(profiles.pick_tiered("edit", tiers, p8, {}), ("klein-base-4b-edit", "pack"))
        tiers = [("game", None), ("pack", None), ("step", "qwen-bf16-edit")]
        self.assertEqual(profiles.pick_tiered("edit", tiers, p8, {}), ("qwen-bf16-edit", "step"))

    def test_a_tier_naming_nothing_standing_is_passed_over(self):
        p8 = profiles.all_profiles()["8gb"]
        tiers = [("game", "not-a-workflow"), ("pack", "klein-base-4b-edit")]
        self.assertEqual(profiles.pick_tiered("edit", tiers, p8, {}), ("klein-base-4b-edit", "pack"))

    def test_the_tail_is_the_profile_then_the_catalog(self):
        p8 = profiles.all_profiles()["8gb"]
        self.assertEqual(profiles.pick_tiered("edit", [("pack", None)], p8, {}),
                         ("klein-base-4b-edit", "profile"))
        self.assertEqual(profiles.pick_tiered("edit", [("pack", None)], {}, {}),
                         (profiles.pick("edit", {}, {})[0], "catalog"))


if __name__ == "__main__":
    unittest.main()
