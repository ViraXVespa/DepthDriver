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
