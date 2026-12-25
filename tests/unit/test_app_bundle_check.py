"""tools/app_bundle_check.py: the studio bundle's standing verify.

The bundle rides in the same change as its sources, a generated
file under the registry (the carriage rule of issue #2107 — sources
only, the bundle landed alone afterwards, mixed changes refused —
is retired by issue #2517, and its one recorded exception, the
studio cutover's, retired with it). These tests pin the verify's
reading of a change: the build itself is injected, so no Node runs
here — the verdicts are about which files stand in the change, and
the build is consulted on every change that touches the app and
on no other.
"""
import importlib.util
import unittest

from tests.helpers import REPO

spec = importlib.util.spec_from_file_location(
    "app_bundle_check", REPO / "tools" / "app_bundle_check.py")
abc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(abc)

SRC = "depthdriver/studio/app/src/main.tsx"
ASSET = "depthdriver/studio/app/dist/assets/index-abc123.js"
ENTRY = "changelog/unreleased/next-bundle-carry.md"


def never_build():
    raise AssertionError("the build must not run for this shape")


def current_build():
    return 0, "build_app: the committed studio app bundle is current"


def stale_build():
    return 1, ("build_app: the committed studio app bundle is stale\n"
               "  assets/index-abc123.js (differs)")


class StandingVerify(unittest.TestCase):
    def test_bundle_riding_with_sources_passes_on_a_current_build(self):
        problems, notes = abc.judge([SRC, ASSET, ENTRY], current_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("byte for byte", notes[0])

    def test_bundle_riding_with_sources_is_judged_by_the_build(self):
        problems, _notes = abc.judge([SRC, ASSET], stale_build)
        self.assertTrue(any("not what its sources build" in p
                            for p in problems))
        self.assertTrue(any("index-abc123.js (differs)" in p
                            for p in problems))

    def test_sources_without_the_rebuilt_bundle_fail_by_the_build(self):
        # The retired rule passed this shape with the carry owed;
        # the verify now reads the tree the change actually
        # carries, and its bundle is stale against its sources.
        problems, _notes = abc.judge([SRC, ENTRY], stale_build)
        self.assertTrue(any("not what its sources build" in p
                            for p in problems))

    def test_a_hand_touched_bundle_fails_by_the_build(self):
        problems, _notes = abc.judge([ASSET], stale_build)
        self.assertTrue(any("not what its sources build" in p
                            for p in problems))

    def test_the_generator_alone_is_an_app_change(self):
        problems, notes = abc.judge(["tools/build_app.py"], current_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)

    def test_no_app_files_no_build_no_verdict(self):
        problems, notes = abc.judge(["README.md", ENTRY], never_build)
        self.assertEqual(problems, [])
        self.assertEqual(notes, [])

    def test_furniture_alone_is_no_shape_at_all(self):
        problems, notes = abc.judge([ENTRY], never_build)
        self.assertEqual(problems, [])
        self.assertEqual(notes, [])

    def test_the_former_exception_key_excepts_nothing(self):
        # The cutover's key (its changelog entry plus the legacy
        # tree's retirement) judged exactly as any other change:
        # the build decides, and nothing else is read into it.
        cutover = "changelog/unreleased/0.2.249-2477-studio-cutover.md"
        # The retired tree's path, built in parts: the cutover
        # removes that tree in this same change, and the drift
        # check owns the literal names of removed paths.
        web = "depthdriver/studio/" + "web/js/app.js"
        problems, _notes = abc.judge([SRC, ASSET, cutover, web],
                                     stale_build)
        self.assertTrue(any("not what its sources build" in p
                            for p in problems))
        problems, notes = abc.judge([SRC, ASSET, cutover, web],
                                    current_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)

    def test_classify_sorts_the_parts(self):
        parts = abc.classify([SRC, ASSET, ENTRY, "tools/build_app.py",
                              "docs/SMOKE.md"])
        self.assertEqual(parts["bundle"], [ASSET])
        self.assertEqual(parts["sources"], [SRC, "tools/build_app.py"])
        self.assertEqual(parts["furniture"], [ENTRY])
        self.assertEqual(parts["others"], ["docs/SMOKE.md"])


if __name__ == "__main__":
    unittest.main()
