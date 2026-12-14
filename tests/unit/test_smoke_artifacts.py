"""The smoke store's own key. A case id must not be able to step out of it."""
import tempfile
import unittest
from pathlib import Path

from depthdriver.smoke import artifacts as artifacts_mod


class CaseKeyTests(unittest.TestCase):
    def test_dot_and_dotdot_fall_back_to_case(self):
        self.assertEqual(artifacts_mod.case_key(".."), "case")
        self.assertEqual(artifacts_mod.case_key("."), "case")
        self.assertEqual(artifacts_mod.case_key(""), "case")
        self.assertEqual(artifacts_mod.case_key("..-x"), "..-x")
        self.assertEqual(artifacts_mod.case_key("../x"), "..-x")
        self.assertEqual(artifacts_mod.case_key("workflow:klein-base-4b"),
                         "workflow--klein-base-4b")

    def test_a_dotdot_case_is_kept_inside_the_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "out.png"
            src.write_bytes(b"png")
            artifacts_mod.keep("..", [src], "pass", None,
                               at="2026-12-11T00:00:00+00:00",
                               ledger_file=base / "smoke.json")
            kept = base / "smoke-artifacts" / "case" / "latest" / "out.png"
            self.assertTrue(kept.is_file())
            self.assertFalse((base / "latest").exists())


class KeepReviewSheetTests(unittest.TestCase):
    """The review packet's picture (issue #1693): the exact sheet or
    panel a VL review was sent, kept in the case's review slot so it
    survives the review phase's scratch."""

    def test_sheet_lands_in_the_review_slot_and_is_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            src = base / "sheet.png"
            src.write_bytes(b"sheet-bytes")
            ref = artifacts_mod.keep_review_sheet("workflow:klein-base-4b", src,
                                                  ledger_file=base / "smoke.json")
            self.assertEqual(ref["slot"], "review")
            self.assertEqual(ref["kind"], "image")
            kept = base / "smoke-artifacts" / "workflow--klein-base-4b" / "review" / "sheet.png"
            self.assertEqual(kept.read_bytes(), b"sheet-bytes")
            self.assertEqual(artifacts_mod.locate(ref, base / "smoke.json"), kept)
            self.assertIn("slot=review", artifacts_mod.file_url(ref))
            # A fresh review replaces the last review's sheet.
            src.write_bytes(b"new-bytes")
            artifacts_mod.keep_review_sheet("workflow:klein-base-4b", src,
                                            ledger_file=base / "smoke.json")
            self.assertEqual(kept.read_bytes(), b"new-bytes")

    def test_missing_picture_keeps_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertIsNone(artifacts_mod.keep_review_sheet(
                "workflow:klein-base-4b", base / "gone.png",
                ledger_file=base / "smoke.json"))
