"""A module moved to the platform sweep must not also run in the per-PR unit selection."""
import importlib.util
import tempfile
import unittest
from pathlib import Path

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location("affected_tests", REPO / "tools" / "affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)


class PlatformTests(unittest.TestCase):
    def test_held_modules_leave_the_selection(self):
        held = at.held_modules()
        self.assertTrue(held)
        self.assertFalse(held & at.all_test_modules())
        self.assertFalse(held & at.ALWAYS_RUN)
        one = sorted(held)[0]
        rel = one.replace(".", "/") + ".py"
        self.assertTrue((REPO / rel).is_file())
        self.assertEqual(at.select_tests([rel]), set())

    def test_only_tests_lists_are_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "platform_cases.yaml"
            path.write_text('cases:\n  a:\n    why: "tests/unit/test_x.py"\n    tests:\n'
                            '      - tests/unit/test_a.py\n    needs: [ffmpeg]\n'
                            '  b:\n    tests: [tests/unit/test_b.py]\n', encoding="utf-8")
            self.assertEqual(at.held_modules(path), {"tests.unit.test_a", "tests.unit.test_b"})
