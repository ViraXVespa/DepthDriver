"""Planted proofs for issue #1767: the smoke cases whose purpose is a
geometric claim about a fixture the suite draws itself — the segment
case's mask, the composition control's pose, the multi-reference
stills' guide-keeping — are judged by deterministic geometric checks,
not by output sanity alone. Each test plants the wrong answer the
case's purpose names and the right one, and reads the verdicts: the
wrong answers failed by the sanity judges they used to pass, and fail
now by name; the right answers pass.

The frames-2d sub-item of #1767 is not proven here: its per-frame
overlap is held (its wiring needs the runner dispatch — the record
stands on the issue), so the frames case's judge is pinned below as
unchanged rather than silently re-pointed."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import fixtures, verdicts


class _FixtureCase(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.dir = Path(self._td.name)
        self.made = fixtures.build(self.dir / "fx")


class MaskPlacementTests(_FixtureCase):
    """The segment case asks for the figure's head. Its judge used to
    measure only how much of the picture the mask claimed, so the
    whole figure and the ground — the two wrong answers its purpose
    names — passed (HQ's verification on the issue reproduced both
    passing, digit for digit). The judge now reads the mask's
    placement against the head region the fixture's own drawing
    fixes."""

    def _mask(self, name: str, mask: np.ndarray) -> Path:
        path = self.dir / name
        Image.fromarray((mask * 255).astype(np.uint8)).save(path)
        return path

    def _figure(self) -> np.ndarray:
        sil = np.asarray(Image.open(self.made["silhouette"]).convert("RGB"),
                         dtype=np.int32)
        return np.abs(sil - np.array([255, 0, 255])).max(axis=2) > 60

    def _head(self, size: int = fixtures.SIZE) -> np.ndarray:
        im = Image.new("L", (size, size), 0)
        box = [c * size // fixtures.SIZE for c in fixtures.FIGURE_HEAD]
        ImageDraw.Draw(im).ellipse(box, fill=255)
        return np.asarray(im) > 127

    def test_the_head_mask_passes_with_its_placement_measured(self):
        got = verdicts.judge_mask(self._mask("head.png", self._head()),
                                  expect_size=(256, 256))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertEqual(got["measurements"]["head_iou"], 1.0)
        self.assertEqual(got["measurements"]["head_containment"], 1.0)
        self.assertEqual(got["measurements"]["head_coverage"], 1.0)

    def test_the_whole_figure_fails_it_claims_more_than_the_head(self):
        got = verdicts.judge_mask(self._mask("figure.png", self._figure()),
                                  expect_size=(256, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertLess(got["measurements"]["head_containment"], 0.5)
        self.assertTrue(any("lies on the figure's head" in p
                            for p in got["problems"]), got["problems"])

    def test_the_ground_fails_it_covers_none_of_the_head(self):
        got = verdicts.judge_mask(self._mask("ground.png", ~self._figure()),
                                  expect_size=(256, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertEqual(got["measurements"]["head_coverage"], 0.0)
        self.assertTrue(any("covers 0% of the figure's head" in p
                            for p in got["problems"]), got["problems"])

    def test_a_different_part_fails(self):
        torso = np.zeros((256, 256), dtype=bool)
        torso[68:161, 104:153] = True
        got = verdicts.judge_mask(self._mask("torso.png", torso),
                                  expect_size=(256, 256))
        self.assertEqual(got["verdict"], "fail")
        self.assertLess(got["measurements"]["head_coverage"], 0.5)

    def test_the_placement_read_scales_with_the_canvas(self):
        got = verdicts.judge_mask(self._mask("head512.png", self._head(512)),
                                  expect_size=(512, 512))
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreater(got["measurements"]["head_containment"], 0.9)
        self.assertGreater(got["measurements"]["head_coverage"], 0.9)


class GuideWiringTests(unittest.TestCase):
    """The derivation itself: the control and multi-reference stills
    carry the guide judge and the declared colour waiver, and the
    guide fixture their verdicts consume rides in their fingerprints
    whether or not the run feeds it."""

    @classmethod
    def setUpClass(cls):
        cls.cases = {c.id: c for c in cases_mod.derive_cases()}

    def test_the_control_and_multi_ref_stills_carry_the_guide_judge(self):
        for case_id in ("workflow:zimage-turbo", "workflow:klein-base-4b",
                        "workflow:krea2-turbo"):
            case = self.cases[case_id]
            self.assertEqual(case.judge, "guide", case_id)
            self.assertFalse(case.color, case_id)

    def test_a_guide_judged_case_fingerprints_the_guide_it_is_read_against(self):
        # zimage feeds only the silhouette, but its judge compares the
        # output with the guide fixture: the guide's hash is in the
        # case's fixture part, so a guide redraw stales the case.
        parts = self.cases["workflow:zimage-turbo"].parts
        self.assertIn("guide", parts["fixtures"])
        self.assertIn("silhouette", parts["fixtures"])

    def test_the_held_and_neighbouring_cases_keep_their_judges(self):
        # frames-2d's per-frame overlap is the held line of #1767: its
        # judge stays the anim judge until the desk routes the wiring.
        self.assertEqual(self.cases["workflow:frames-2d"].judge, "anim")
        self.assertEqual(self.cases["workflow:sam3-segment"].judge, "mask")
        self.assertEqual(self.cases["workflow:guide-redraw"].judge, "guide")
        self.assertEqual(self.cases["workflow:krea2-turbo-edit"].judge, "figure")


class GuideProofTests(_FixtureCase):
    """The planted pair the guide wiring stands on: a drawing that
    keeps the guide's figure passes the guide judge; a drawing whose
    figure departs from it fails the guide judge by name, while the
    picture judge — the judge these cases used to carry — passes it:
    the sanity read cannot see the claim the cases make."""

    def test_a_drawing_that_keeps_the_figure_passes(self):
        got = verdicts.judge_guide(self.made["guide"], self.made["silhouette"],
                                   color=False)
        self.assertEqual(got["verdict"], "pass", got)
        self.assertGreaterEqual(got["measurements"]["guide_iou"], 0.8)

    def test_a_mirrored_figure_fails_the_guide_judge_and_passes_the_picture_judge(self):
        out = self.made["view_back"]
        got = verdicts.judge_guide(self.made["guide"], out, color=False)
        self.assertEqual(got["verdict"], "fail")
        self.assertTrue(any("did not keep its guide" in p
                            for p in got["problems"]), got["problems"])
        self.assertEqual(verdicts.judge_picture(out)["verdict"], "pass")


if __name__ == "__main__":
    unittest.main()
