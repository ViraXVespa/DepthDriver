"""The `notProven` list (core/notproven.py) and the QA taxonomy traits.

Every check result says plainly what it did not prove: the shared helper,
the results that carry it (`dd check`'s run_check, a picture review, the
Verify-shaped tile checkers, the studio Verify list and review rows), and
the facing / scale / attachment traits the trait checklists gained — in the
existing format, so the checker-miss flow picks them like any other trait.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core import notproven as NP
from depthdriver.core.check import run_check
from depthdriver.drivers import review as R
from depthdriver.imaging import seamproof, wang, wfc
from tests.helpers import LoadedGameCase, RootCase, fresh_game


class Helper(unittest.TestCase):
    def test_no_declaration_still_yields_the_generic_entry(self):
        self.assertEqual(NP.not_proven(), [NP.GENERIC])
        self.assertEqual(NP.not_proven([]), [NP.GENERIC])
        self.assertEqual(NP.not_proven(["  ", ""]), [NP.GENERIC])

    def test_declared_entries_are_cleaned_and_deduped(self):
        self.assertEqual(NP.not_proven([" a  b ", "a b", "c"]), ["a b", "c"])

    def test_attach_sets_the_list_and_keeps_an_existing_one(self):
        self.assertEqual(NP.attach({}, ["x"])["notProven"], ["x"])
        self.assertEqual(NP.attach({"notProven": ["mine"]}, ["x"])["notProven"], ["mine"])
        self.assertEqual(NP.attach({})["notProven"], [NP.GENERIC])


class GapWriteDowns(unittest.TestCase):
    """The #1807 family's standing gaps, written down in the owning
    checkers' lists (issues #1809, #1811, #1812, #1814): a gap a check
    cannot judge stands in that check's `notProven`, in plain words,
    until a check exists for it."""

    def test_review_states_passing_takes_are_never_ranked(self):
        self.assertTrue(any("never ranks" in entry for entry in NP.REVIEW_NOT_PROVEN))

    def test_guide_check_states_handedness_is_not_read(self):
        self.assertTrue(any("handedness" in entry and "mirror" in entry
                            for entry in NP.GUIDE_CHECK_NOT_PROVEN))

    def test_anim_qa_states_action_intent_and_layer_coverage(self):
        self.assertTrue(any("the action that was asked for" in entry
                            for entry in NP.ANIM_QA_NOT_PROVEN))
        self.assertTrue(any("layer" in entry and "coverage" in entry
                            for entry in NP.ANIM_QA_NOT_PROVEN))

    def test_tune_report_carries_its_own_list(self):
        from depthdriver.drivers import tune as T

        doc = {"schema": "dd.checks/1",
               "fix_library": {"no_nose": {"add": "No nose.", "negative": "nose"}},
               "roles": {"side": {"flow": "prompt",
                                  "checks": [{"id": "no_nose", "fail_if": "A nose."}]}}}
        fake = {"verdict": "pass", "failed": [],
                "checks": [{"id": "no_nose", "pass": True, "reason": ""}]}
        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "still.png"
            Image.new("RGB", (8, 8), (255, 0, 255)).save(pic)
            report = T.run_tune(doc, pic, "side", Path(tmp) / "t",
                                lambda _p: fake, lambda *a: pic)
            self.assertEqual(report["status"], "pass")
            self.assertTrue(any("redrawn against its guide" in entry
                                for entry in report["notProven"]))
            self.assertTrue(any("frames before and after" in entry
                                for entry in report["notProven"]))
            written = (Path(tmp) / "t" / "report.md").read_text(encoding="utf-8")
            self.assertIn("## Not proven", written)


class RunCheck(LoadedGameCase):
    def test_run_check_carries_what_it_does_not_prove(self):
        result = run_check(self.game, "test")
        self.assertTrue(result["notProven"])
        self.assertTrue(any("runs nothing" in entry for entry in result["notProven"]))
        self.assertTrue(any("looks right" in entry for entry in result["notProven"]))


class ReviewResult(unittest.TestCase):
    def test_review_image_result_carries_the_list(self):
        doc = {"schema": "dd.checks/1", "fix_library": {},
               "roles": {"isolated": {"flow": "prompt", "checks": [
                   {"id": "one_thing", "fail_if": "More than one subject."}]}}}
        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "pic.png"
            Image.new("RGBA", (8, 8), (255, 0, 255, 255)).save(pic)
            ask = lambda path, text: json.dumps(
                {"verdict": "pass", "checks": [{"id": "one_thing", "pass": True, "reason": ""}]})
            result = R.review_image(doc, pic, "isolated", ask, log=lambda *a: None)
        self.assertEqual(result["verdict"], "pass")
        self.assertTrue(result["notProven"])
        self.assertTrue(any("game size" in entry or "at the size" in entry
                            for entry in result["notProven"]))


class VerifyShapedCheckers(unittest.TestCase):
    def test_seam_proof_and_layout_check_carry_the_list(self):
        tiles = {m: wang.tile(8, "wang-corner-16", m, (90, 120, 80), (140, 105, 60), 0)
                 for m in wang.masks("wang-corner-16")}
        proof = seamproof.prove_tiles("wang-corner-16", tiles, (90, 120, 80), (140, 105, 60))
        self.assertTrue(proof["ok"], proof["message"])
        self.assertTrue(proof["notProven"])
        missing = seamproof.prove_tiles("wang-corner-16", {}, (90, 120, 80), (140, 105, 60))
        self.assertFalse(missing["ok"])
        self.assertTrue(missing["notProven"])
        layout = wfc.check_layout("wang-corner-16", [[0, 0], [0, 0]])
        self.assertTrue(layout["notProven"])


class StudioSurfaces(RootCase):
    def setUp(self):
        from depthdriver.studio.backend import Backend

        self.root = fresh_game()
        self.game = load_game(self.root)
        self.backend = Backend(self.game)

    def test_verify_list_carries_the_list(self):
        self.assertTrue(self.backend.verify()["notProven"])

    def test_checker_miss_findings_log_round_trips(self):
        report = self.backend.file_feedback({
            "kind": "checker-miss", "words": "The sword floats beside the hand.",
            "trait": "attachment", "checker_said": "passed",
            "layer": "the picture itself", "fix": "Redraw the hand around the grip.",
            "reverified": True,
            "location": {"route": "/verify"}})["report"]
        self.assertEqual(report["layer"], "the picture itself")
        self.assertEqual(report["fix"], "Redraw the hand around the grip.")
        self.assertTrue(report["reverified"])
        (listed,) = [r for r in self.backend.feedback_list() if r["id"] == report["id"]]
        self.assertEqual(listed["fix"], "Redraw the hand around the grip.")

    def test_checker_miss_findings_log_fields_are_optional_but_capped(self):
        plain = self.backend.file_feedback({
            "kind": "checker-miss", "words": "Wrong way round.",
            "trait": "facing", "location": {"route": "/verify"}})["report"]
        self.assertIsNone(plain["layer"])
        self.assertIsNone(plain["reverified"])
        from depthdriver.studio.backend import ApiError
        with self.assertRaises(ApiError):
            self.backend.file_feedback({
                "kind": "checker-miss", "words": "x", "trait": "facing",
                "layer": "x" * 201, "location": {"route": "/verify"}})
        with self.assertRaises(ApiError):
            self.backend.file_feedback({
                "kind": "checker-miss", "words": "x", "trait": "facing",
                "reverified": "maybe", "location": {"route": "/verify"}})


class TaxonomyTraits(LoadedGameCase):
    def test_the_new_traits_are_checklist_rows_in_the_existing_format(self):
        checks = self.game.checks
        isolated = checks["roles"]["isolated"]["checks"]
        ids = [row["id"] for row in isolated]
        for trait in ("facing", "scale", "attachment"):
            self.assertIn(trait, ids)
            row = next(r for r in isolated if r["id"] == trait)
            self.assertTrue(row["fail_if"])
            # The fix library words the trait, so a failed check can be auto-tuned
            # and a checker miss can name it in plain words.
            self.assertTrue(checks["fix_library"][trait]["add"])
            self.assertTrue(checks["fix_library"][trait]["negative"])
        self.assertIn("scale", [r["id"] for r in checks["roles"]["place"]["checks"]])

    def test_the_new_traits_render_as_plain_labels_and_count_as_misses(self):
        from depthdriver.studio.backend import Backend

        backend = Backend(self.game)
        labels = backend.check_labels()
        for trait in ("facing", "scale", "attachment"):
            self.assertIn(trait, labels)
            self.assertNotEqual(labels[trait], trait)
        backend.file_feedback({"kind": "checker-miss", "words": "It faces the wrong way.",
                               "trait": "facing", "checker_said": "passed",
                               "location": {"route": "/verify"}})
        counts = {row["trait"]: row for row in backend.checker_miss_counts()}
        self.assertEqual(counts["facing"]["count"], 1)
        self.assertEqual(counts["facing"]["label"], labels["facing"])

    def test_a_failed_new_trait_gets_a_correction_plan(self):
        spec = R.role_spec(self.game.checks, "isolated")
        plan = R.correction_plan(self.game.checks, spec, ["facing", "attachment"])
        self.assertEqual(plan["action"], "prompt")
        self.assertTrue(any("faces" in add for add in plan["adds"]))


if __name__ == "__main__":
    unittest.main()
