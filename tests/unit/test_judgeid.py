"""The judge identity (issue #717): a case's fingerprint carries which
judge read its result AND which version of that judge — the code
behind its verdict, and for reviewed cases the review's model and
contract — so a judge change stales exactly the cases that judge
reads, through the ordinary stale machinery.

The synthetic functions at this module's top are the closure walker's
test material: the walker follows DepthDriver functions in production;
here it is pointed at this module so the following is testable without
touching real judge code.
"""
from __future__ import annotations

import unittest

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import judgeid, review as review_mod

_THRESHOLD = 7


def _leaf(value):
    return value > _THRESHOLD


def _root(value):
    return _leaf(value)


class _Measures:
    leaf = staticmethod(_leaf)


def _root_via_class(value):
    return _Measures.leaf(value)


def _unrelated(value):
    return value


class ClosureTests(unittest.TestCase):
    """The source closure itself: what a verdict path reaches is in,
    what it does not reach is out, and module constants it reads are
    carried as values."""

    def setUp(self):
        self.closure = judgeid._Closure(pkg=__name__)

    def test_calls_are_followed_and_constants_read(self):
        keys = self.closure.add_function(_root)
        units = self.closure.units
        self.assertIn(f"{__name__}._root", units)
        self.assertIn(f"{__name__}._leaf", units)
        self.assertIn(f"{__name__}._THRESHOLD", units)
        self.assertEqual(units[f"{__name__}._THRESHOLD"], "7")
        self.assertIn(f"{__name__}._leaf", keys)

    def test_what_is_not_reached_is_not_in(self):
        self.closure.add_function(_root)
        self.assertNotIn(f"{__name__}._unrelated", self.closure.units)

    def test_attribute_chains_are_followed(self):
        self.closure.add_function(_root_via_class)
        self.assertIn(f"{__name__}._leaf", self.closure.units)


class IdentityTests(unittest.TestCase):
    def test_identities_are_stable_and_distinct(self):
        self.assertEqual(judgeid.machine_identity("picture"),
                         judgeid.machine_identity("picture"))
        self.assertNotEqual(judgeid.machine_identity("picture"),
                            judgeid.machine_identity("tile"))
        self.assertNotEqual(judgeid.machine_identity("picture"),
                            judgeid.machine_identity("audio"))

    def test_an_unknown_judge_is_refused(self):
        """A judge judgeid cannot name gets no identity: derivation
        refuses it in plain words rather than fingerprinting a judge
        whose changes could not stale its cases — the silent gap this
        issue exists to close, refused at the door."""
        with self.assertRaises(ValueError):
            judgeid.machine_identity("no-such-judge")

    def test_the_proportion_measure_reaches_exactly_its_own_cases(self):
        """The founding example (issue #717, from #688): the chest
        yardstick lives in the proportion measure, so that code is in
        the identities of the cases the measure reads — the check
        cases and the mesh-gated body family — and in no others'."""
        chest = "depthdriver.drivers.proportion._chest_width"
        self.assertIn(chest, judgeid.machine_sources("check"))
        self.assertIn(chest, judgeid.machine_sources("mesh"))
        self.assertNotIn(chest, judgeid.machine_sources("picture"))
        self.assertNotIn(chest, judgeid.machine_sources("audio"))
        self.assertNotIn(chest, judgeid.machine_sources("grid"))

    def test_the_review_identity_covers_the_contract_and_the_pictures(self):
        """The review's identity is its workflow and model (hashed from
        the catalog in review_identity) and its contract: the prompt
        template and the reply parsing, plus the pictures the media
        module makes of non-picture results — the drawn sound among
        them, whose scale is part of the reading (issue #636)."""
        units = judgeid.review_sources()
        self.assertIn("depthdriver.smoke.review.TEMPLATE", units)
        self.assertIn("depthdriver.smoke.review.parse_reply", units)
        self.assertIn("depthdriver.smoke.media.audio_picture", units)
        self.assertIn("depthdriver.smoke.media.mesh_views", units)


class CasePartTests(unittest.TestCase):
    """Every derived case carries its judge's identity as the judge
    part of its fingerprint, with the review component present exactly
    on the cases the review reads."""

    @classmethod
    def setUpClass(cls):
        cls.cases = cases_mod.derive_cases()

    def test_every_case_carries_its_judges_identity(self):
        for case in self.cases:
            part = case.parts["judge"]
            self.assertEqual(part["kind"], case.judge, case.id)
            self.assertEqual(part["code"], judgeid.machine_identity(case.judge), case.id)
            if case.judge in review_mod.REVIEWABLE_JUDGES:
                self.assertEqual(part["review"], judgeid.review_identity(), case.id)
            else:
                self.assertIsNone(part["review"], case.id)

    def test_every_judges_code_is_real_except_the_unjudged(self):
        """Video is existence only — no machine code judges it, so its
        identity is its kind alone. Every other judge's identity is
        made of actual verdict code."""
        for case in self.cases:
            if case.judge == "video":
                self.assertEqual(judgeid.machine_sources("video"), {})
            else:
                self.assertTrue(judgeid.machine_sources(case.judge), case.id)

    def test_no_unit_comes_from_outside_the_package(self):
        """The identity is a fact about the checkout, never about the
        machine deriving it: every unit in every judge's closure —
        and in the review's — is DepthDriver's own code. The leak
        this pins: the proportion measure reads OpenCV's constants
        behind a lazy `import cv2`, so on a machine where OpenCV is
        installed (the CI runners) the check judge's closure picked
        up cv2.* units that a machine without it (the repo venv)
        never saw, and the same checkout derived two identities.
        The review closure had the same disease in milder form —
        a PIL resampling constant and sys.platform itself."""
        from depthdriver.smoke import verdicts
        for judge in verdicts.JUDGES:
            for key in judgeid.machine_sources(judge):
                self.assertTrue(key.startswith("depthdriver."), (judge, key))
        for key in judgeid.review_sources():
            self.assertTrue(key.startswith("depthdriver."), key)


if __name__ == "__main__":
    unittest.main()
