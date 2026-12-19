"""tools/app_bundle_check.py: the studio bundle's carriage judge.

The bundle is machine-carried (issue #2107): app changes land their
sources alone, the rebuilt bundle follows as its own carry pull
request, and a change mixing the two is refused. These tests pin the
judge's reading of a change's shape — the build itself is injected,
so no Node runs here: the verdicts are about which files stand in
the change, and the build is consulted only for the pure carry and
for the one excepted landing (the studio cutover, issue #2477: the
bundle rides it, proved byte-exact by the same build).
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


class CarriageShapes(unittest.TestCase):
    def test_sources_only_passes_with_the_carry_named_and_no_build(self):
        problems, notes = abc.judge([SRC, ENTRY], never_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("bundle carry is owed at landing", notes[0])

    def test_the_generator_alone_is_a_sources_change(self):
        problems, notes = abc.judge(["tools/build_app.py"], never_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)

    def test_bundle_with_sources_is_refused_naming_the_split(self):
        problems, notes = abc.judge([SRC, ASSET], never_build)
        self.assertEqual(notes, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("machine-carried and lands alone", problems[0])
        self.assertIn(ASSET, problems[0])
        self.assertIn(SRC, problems[0])

    def test_bundle_with_any_other_content_is_refused(self):
        problems, _notes = abc.judge([ASSET, "README.md"], never_build)
        self.assertEqual(len(problems), 1)
        self.assertIn("README.md", problems[0])

    def test_pure_carry_with_a_current_build_passes(self):
        problems, notes = abc.judge([ASSET, ENTRY], current_build)
        self.assertEqual(problems, [])
        self.assertEqual(notes, [])

    def test_pure_carry_is_judged_by_the_build(self):
        problems, _notes = abc.judge([ASSET], stale_build)
        self.assertTrue(any("not what the app sources build" in p
                            for p in problems))
        self.assertTrue(any("index-abc123.js (differs)" in p
                            for p in problems))

    def test_furniture_alone_is_no_shape_at_all(self):
        problems, notes = abc.judge([ENTRY], never_build)
        self.assertEqual(problems, [])
        self.assertEqual(notes, [])

    def test_classify_sorts_the_parts(self):
        parts = abc.classify([SRC, ASSET, ENTRY, "tools/build_app.py",
                              "docs/SMOKE.md"])
        self.assertEqual(parts["bundle"], [ASSET])
        self.assertEqual(parts["sources"], [SRC, "tools/build_app.py"])
        self.assertEqual(parts["furniture"], [ENTRY])
        self.assertEqual(parts["others"], ["docs/SMOKE.md"])


CUTOVER = "changelog/unreleased/next-2477-studio-cutover.md"
WEB = "depthdriver/studio/web/js/app.js"


class CutoverException(unittest.TestCase):
    """The one excepted landing (issue #2477, pull request #2509):
    keyed to the landing's own changelog entry and its retirement of
    the legacy web tree, proved by the build like a carry, and closed
    to every other change."""

    def test_the_cutover_landing_rides_proved_by_the_build(self):
        problems, notes = abc.judge([SRC, ASSET, CUTOVER, WEB], current_build)
        self.assertEqual(problems, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("#2477", notes[0])
        self.assertIn("expires with this landing", notes[0])

    def test_the_cutover_landing_with_a_stale_bundle_is_refused(self):
        problems, _notes = abc.judge([SRC, ASSET, CUTOVER, WEB], stale_build)
        self.assertTrue(any("not what the change's sources build" in p
                            for p in problems))
        self.assertTrue(any("index-abc123.js (differs)" in p
                            for p in problems))

    def test_the_entry_alone_does_not_except(self):
        problems, _notes = abc.judge([SRC, ASSET, CUTOVER], never_build)
        self.assertEqual(len(problems), 1)
        self.assertIn("machine-carried and lands alone", problems[0])

    def test_the_tree_retirement_alone_does_not_except(self):
        problems, _notes = abc.judge([SRC, ASSET, WEB], never_build)
        self.assertEqual(len(problems), 1)
        self.assertIn("machine-carried and lands alone", problems[0])


if __name__ == "__main__":
    unittest.main()
