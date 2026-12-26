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


class GapDispositions(unittest.TestCase):
    """The #1807 children's gaps (issues #1809, #1811, #1812, #1814, and
    grouping 18's #1810 and #1813), each written down as not proven in
    the owning checker's own list — or, where a check could be given,
    given one and tested as standing."""

    def test_review_carries_the_anchor_gaps(self):
        # #1809: no ranking among passing takes; #1811: no handedness check
        # before mirroring. The same-character gap stands carried by the
        # neighbours entry above them.
        self.assertTrue(any("rank the takes" in e for e in NP.REVIEW_NOT_PROVEN))
        self.assertTrue(any("handedness" in e for e in NP.REVIEW_NOT_PROVEN))
        self.assertTrue(any("matches its neighbours" in e for e in NP.REVIEW_NOT_PROVEN))

    def test_anim_qa_carries_the_motion_and_layer_gaps(self):
        # #1812: no check that the action matches the request; #1814: drift
        # compares to the clip's own reference frame, not the item picture.
        self.assertTrue(any("action that was asked for" in e for e in NP.ANIM_QA_NOT_PROVEN))
        self.assertTrue(any("item picture" in e for e in NP.ANIM_QA_NOT_PROVEN))

    def test_tune_carries_its_own_gaps(self):
        # #1811: no redraw-against-the-guide turn; #1812: no frame-in-sequence
        # context; #1814: no layer leak/coverage check behind a dressing edit.
        self.assertTrue(any("redrawn against its guide" in e for e in NP.TUNE_NOT_PROVEN))
        self.assertTrue(any("sequence that frame sits in" in e for e in NP.TUNE_NOT_PROVEN))
        self.assertTrue(any("stayed on the body" in e for e in NP.TUNE_NOT_PROVEN))

    def test_review_carries_the_clip_continuity_gap(self):
        # #1815: on the local route no check compares a clip against
        # its neighbours for continuity, and none judges the shot
        # against the scene's shot intent; the envelope carries the
        # anchors such a check would read, which is not checking them.
        self.assertTrue(any("one clip agrees with the next" in e
                            for e in NP.REVIEW_NOT_PROVEN))
        self.assertTrue(any("carrying them is not checking them" in e
                            for e in NP.REVIEW_NOT_PROVEN))

    def test_review_carries_the_pixel_level_gap(self):
        # #1810: eyes as whole pixels and the outline closed are
        # pixel-level judgments — code checks' business, not a VLM
        # review's at small size; no code check judges them yet.
        self.assertTrue(any("whole pixels" in e for e in NP.REVIEW_NOT_PROVEN))
        self.assertTrue(any("outline closed" in e for e in NP.REVIEW_NOT_PROVEN))

    def test_review_carries_the_scene_layout_gap(self):
        # #1813: no measure compares a scene plate against its layout
        # guide; the scene role's checks judge the plate as presented.
        self.assertTrue(any("kept the layout" in e for e in NP.REVIEW_NOT_PROVEN))
        self.assertTrue(any("layout guide" in e for e in NP.REVIEW_NOT_PROVEN))

    def test_check_carries_the_asset_plan_gaps(self):
        # #1817: dd check holds no asset plan — an asset nobody created
        # leaves no record for it to read, and an empty subject is not
        # told apart from a placeholder — and no record carries an
        # asset's licence for it to find.
        self.assertTrue(any("required assets stand created" in e for e in NP.CHECK_NOT_PROVEN))
        self.assertTrue(any("licence stands recorded" in e for e in NP.CHECK_NOT_PROVEN))

    def test_tune_carries_the_edit_locality_gap(self):
        # #1813: nothing in the loop compares before and after outside
        # an edit's region; the region-patch verify counts that for
        # patch edits, but no check runs it over the loop's edits.
        self.assertTrue(any("stayed inside the region" in e for e in NP.TUNE_NOT_PROVEN))

    def test_the_template_carries_a_scene_role(self):
        # #1813's given half: the shipped template's checks.yaml had no
        # scene/layout role; the scene role now stands, composed of the
        # starter library's standing checks (the library's set is the
        # review machinery's own — new ids are its build, not a
        # template edit), and every check it names resolves there. The
        # layout-specific measures stand written down, above.
        import yaml
        path = (Path(__file__).resolve().parents[2] / "depthdriver" / "templates"
                / "project" / "depthdriver" / "style" / "checks.yaml")
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        scene = doc["roles"]["scene"]
        ids = [c["id"] for c in scene["checks"]]
        for check_id in ids:
            self.assertIn(check_id, doc["fix_library"])
        self.assertIn("place", ids)
        self.assertIn("fills", ids)

    def test_a_tune_report_carries_the_list(self):
        from depthdriver.drivers import tune as T

        doc = {"schema": "dd.checks/1",
               "fix_library": {"no_nose": {"add": "No nose.", "negative": "nose"}},
               "roles": {"side": {"flow": "prompt",
                                  "checks": [{"id": "no_nose", "fail_if": "A nose."}]}}}
        passed = {"verdict": "pass", "failed": [],
                  "checks": [{"id": "no_nose", "pass": True, "reason": ""}]}
        with tempfile.TemporaryDirectory() as tmp:
            pic = Path(tmp) / "still.png"
            Image.new("RGB", (8, 8), (255, 0, 255)).save(pic)
            rep = T.run_tune(doc, pic, "side", Path(tmp) / "t",
                             lambda _p: passed, lambda *a: a[4])
            self.assertEqual(rep["status"], "pass")
            self.assertEqual(rep["notProven"], NP.not_proven(NP.TUNE_NOT_PROVEN))
            written = json.loads((Path(tmp) / "t" / "report.json").read_text())
            self.assertEqual(written["notProven"], rep["notProven"])
            self.assertIn("## Not proven", (Path(tmp) / "t" / "report.md").read_text())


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
