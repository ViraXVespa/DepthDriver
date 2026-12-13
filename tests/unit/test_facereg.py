"""Face hold (issue #1106): every gate proven on a planted defect and
on a clean set — a check that has never been seen failing on a defect
it names is unproven. The fixtures are drawn figures whose faces move
under the test's control: the same face drawn fresh in a new pose,
the face drawn lower, the eyes drawn wider apart, a different face
altogether, the master's face pasted verbatim onto a posed body (the
production compensation the audit found, planted), and a key with no
figure at all. The planted numbers are the calibration the module's
bands carry: fresh jitter ~0.01 of the zone, wide eyes ~0.11, the
swap's palette ~0.70, the paste identical to the last pixel."""
import unittest

import numpy as np
from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import facereg

BG = (24, 18, 32)
SKIN = (216, 168, 124)
HAIR = (52, 34, 44)
COAT = (96, 44, 116)
DARK = (40, 36, 48)
FEATURE = (30, 22, 26)


def _figure(face_dy=0, skin=SKIN, eye_gap=26, mouth_w=16, arm="down",
            size=720, jitter=0, dx=0):
    """A standing figure with a drawn face: hair chord over a skin
    head, two eyes and a mouth at controlled places. `arm` and
    `jitter` vary the pose and the drawing hand without touching the
    face's design; `dx` stands the whole figure somewhere else in
    the frame; the face knobs plant the defects."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    height = 380
    crown = sole - height
    head_h = int(height * 0.22)
    cx = size // 2 + dx
    hw = int(height * 0.16)
    d.rectangle([cx - hw, crown + head_h, cx + hw, sole - int(height * 0.40)], fill=COAT)
    lw = int(hw * 0.55)
    d.rectangle([cx - lw, sole - int(height * 0.40), cx - 4, sole], fill=DARK)
    d.rectangle([cx + 4, sole - int(height * 0.40), cx + lw, sole], fill=DARK)
    if arm == "down":
        d.rectangle([cx + hw, crown + head_h + 10, cx + hw + 16,
                     crown + head_h + 150], fill=COAT)
    else:
        d.rectangle([cx + hw, crown + head_h - 120, cx + hw + 16,
                     crown + head_h + 10], fill=COAT)
    d.ellipse([cx - hw // 2, crown, cx + hw // 2, crown + head_h], fill=skin)
    d.chord([cx - hw // 2, crown, cx + hw // 2, crown + head_h], 180, 360, fill=HAIR)
    fx, fy = cx, crown + int(head_h * 0.64) + face_dy
    for s in (-1, 1):
        ex = fx + s * eye_gap // 2
        d.ellipse([ex - 5 + jitter, fy - 4, ex + 5 + jitter, fy + 4], fill=FEATURE)
    d.rectangle([fx - mouth_w // 2, fy + 15, fx + mouth_w // 2, fy + 19], fill=FEATURE)
    return im


def _master():
    return _figure()


def _fresh():
    """The same face drawn fresh (a pixel of hand jitter) in a new
    pose (arm raised clean over the head)."""
    return _figure(arm="up", jitter=1)


def _pasted():
    """The production compensation, planted: a posed body carrying
    the master's face zone verbatim."""
    im = _figure(arm="up")
    box = facereg.face_box(_master())
    im.paste(_master().crop(box), (box[0], box[1]))
    return im


def _pasted_displaced():
    """The production compensation with the pose standing somewhere
    else (issue #1704): the master's face zone pasted where THIS
    key's face is, sixty px from where the master's had been — the
    place the old copy gate never looked."""
    im = _figure(arm="up", dx=60)
    box = facereg.face_box(_master())
    im.paste(_master().crop(box), (box[0] + 60, box[1]))
    return im


class FaceRead(unittest.TestCase):
    def test_a_face_reads_its_layout(self):
        read = facereg.face_read(_master())
        self.assertIsNotNone(read)
        self.assertEqual(len(read["features"]), 4)  # hairline, two eyes, mouth
        self.assertGreater(read["box_h_share"], 0.05)
        self.assertLess(read["box_h_share"], 0.25)

    def test_no_figure_is_none(self):
        blank = Image.new("RGB", (64, 64), BG)
        self.assertIsNone(facereg.face_read(blank))
        self.assertIsNone(facereg.face_box(blank))
        self.assertIsNone(facereg.face_crop(blank))

    def test_face_crop_is_the_zone(self):
        master = _master()
        crop = facereg.face_crop(master)
        self.assertEqual(crop.size, (lambda b: (b[2] - b[0], b[3] - b[1]))(facereg.face_box(master)))


class HoldGate(unittest.TestCase):
    def test_a_fresh_drawing_in_a_new_pose_passes(self):
        res = facereg.check_faces([_master(), _fresh()])
        self.assertTrue(res["ok"], res["problems"])
        cmp = res["measurements"]["comparisons"][1]
        self.assertFalse(cmp["copied"])
        self.assertLess(cmp["max_feature_move"], facereg.FEATURE_MAX_MOVE)

    def test_compare_read_names_a_move_and_passes_a_copy(self):
        # The drift reading (issue #1017): two reads compared on the
        # same numbers and bands — and a verbatim copy of the master
        # is not a departure from it, so the copy gate does not speak.
        master = facereg.face_read(_master())
        _measures, words = facereg.compare_read(
            facereg.face_read(_figure(eye_gap=40)), master)
        self.assertTrue(any("feature sits" in w for w in words), words)
        measures, words = facereg.compare_read(
            facereg.face_read(_pasted()), master)
        self.assertEqual(words, [])
        self.assertLess(measures["max_feature_move"],
                        facereg.FEATURE_MAX_MOVE)

    def test_a_consistent_set_passes(self):
        res = facereg.faces_report([_master(), _fresh(), _figure(jitter=-1)])
        self.assertTrue(res["ok"], res["message"])
        self.assertIn("drawn fresh", res["message"])
        self.assertTrue(res["notProven"])

    def test_wide_eyes_fail_the_move_gate_with_numbers(self):
        res = facereg.check_faces([_master(), _figure(eye_gap=40)])
        self.assertFalse(res["ok"])
        text = " ".join(res["problems"])
        self.assertIn("drifted", text)
        self.assertIn("0.11", text)

    def test_a_lower_face_fails(self):
        res = facereg.check_faces([_master(), _figure(face_dy=10)])
        self.assertFalse(res["ok"])

    def test_a_swapped_face_fails(self):
        res = facereg.check_faces([_master(), _figure(skin=(196, 120, 96),
                                                      eye_gap=14, mouth_w=30)])
        self.assertFalse(res["ok"])
        self.assertIn("colours have shifted", " ".join(res["problems"]))

    def test_a_pasted_face_fails_as_a_copy_not_a_hold(self):
        res = facereg.check_faces([_master(), _pasted()])
        self.assertFalse(res["ok"])
        text = " ".join(res["problems"])
        self.assertIn("copied pixel for pixel", text)
        cmp = res["measurements"]["comparisons"][1]
        self.assertTrue(cmp["copied"])
        self.assertEqual(cmp["copy_identical_share"], 1.0)

    def test_a_face_pasted_where_the_pose_needs_it_still_fails_as_a_copy(self):
        # Issue #1704: the paste sits at this key's face, not at the
        # master's coordinates — the drift gates read it as the
        # master's own face drawn perfectly, so only the copy gate
        # can name it, and only if it looks where the paste is.
        res = facereg.check_faces([_master(), _pasted_displaced()])
        self.assertFalse(res["ok"])
        text = " ".join(res["problems"])
        self.assertIn("copied pixel for pixel", text)
        cmp = res["measurements"]["comparisons"][1]
        self.assertTrue(cmp["copied"])
        self.assertEqual(cmp["copy_identical_share"], 1.0)
        # The record says where the paste was found: at the place
        # it was planted — the master's box carried sixty px over,
        # which is not the master's coordinates (the old gate's only
        # crop) and not quite this key's re-read box either (the
        # read sits two rows off the paste, the jitter the search
        # exists to absorb).
        mbox = facereg.face_box(_master())
        self.assertEqual(cmp["copy_box"],
                         [mbox[0] + 60, mbox[1], mbox[2] + 60, mbox[3]])
        self.assertNotEqual(cmp["copy_box"],
                            res["measurements"]["keys"][1]["box"])

    def test_a_fresh_face_in_a_displaced_pose_is_not_a_copy(self):
        # The search must not mint copies out of mere displacement:
        # the same pose standing somewhere else, its face drawn
        # fresh, passes the whole gate.
        res = facereg.check_faces([_master(), _figure(arm="up", dx=60,
                                                      jitter=1)])
        self.assertTrue(res["ok"], res["problems"])
        cmp = res["measurements"]["comparisons"][1]
        self.assertFalse(cmp["copied"])

    def test_a_faceless_key_is_named(self):
        blank = Image.new("RGB", (720, 720), BG)
        res = facereg.check_faces([_master(), blank])
        self.assertFalse(res["ok"])
        self.assertIn("shows no face", " ".join(res["problems"]))

    def test_the_master_is_its_own_reference(self):
        res = facereg.check_faces([_master(), _fresh()], master=1)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["master_index"], 1)


def _corner_shaded(im, shade=(8, 6, 10)):
    """The same drawing on the same plate, with the corner patch
    shaded away from the plate's colour — Lane A's strike key
    (issue #1141) planted: the corner stops representing the
    background, and a silhouette referenced to that one pixel
    takes the whole frame for the figure."""
    im = im.copy()
    ImageDraw.Draw(im).rectangle([0, 0, 2, 2], fill=shade)
    return im


def _on_alpha(im):
    """The same drawing with the plate made transparent."""
    rgba = np.array(im.convert("RGBA"))
    rgba[np.all(rgba[:, :, :3] == BG, axis=2), 3] = 0
    return Image.fromarray(rgba, "RGBA")


class Basis(unittest.TestCase):
    """Every face read names its silhouette basis, and a comparison
    across bases is flagged in the verdict (issue #1141)."""

    def test_a_plate_read_names_its_basis(self):
        read = facereg.face_read(_master())
        self.assertEqual(read["basis"]["kind"], "plate")
        self.assertEqual(read["basis"]["background"], list(BG))
        self.assertGreater(read["basis"]["mask_share"], 0.0)
        self.assertLess(read["basis"]["mask_share"], 1.0)

    def test_a_corner_shaded_plate_reads_the_same_face_on_a_ring_basis(self):
        flat = facereg.face_read(_master())
        ring = facereg.face_read(_corner_shaded(_master()))
        self.assertIsNotNone(ring)
        self.assertEqual(ring["basis"]["kind"], "plate-ring")
        self.assertEqual(ring["basis"]["background"], list(BG))
        self.assertEqual(ring["box"], flat["box"])
        self.assertEqual(len(ring["features"]), len(flat["features"]))
        self.assertEqual(ring["palette"], flat["palette"])

    def test_an_alpha_picture_reads_on_an_alpha_basis(self):
        read = facereg.face_read(_on_alpha(_master()))
        self.assertIsNotNone(read)
        self.assertEqual(read["basis"]["kind"], "alpha")
        self.assertIsNone(read["basis"]["background"])
        self.assertEqual(len(read["features"]), len(facereg.face_read(_master())["features"]))

    def test_a_cross_basis_comparison_is_flagged_not_silent(self):
        res = facereg.check_faces([_master(), _corner_shaded(_fresh())])
        self.assertTrue(res["ok"], res["problems"])
        cmp = res["measurements"]["comparisons"][1]
        self.assertEqual(cmp["basis"], "plate-ring")
        self.assertTrue(cmp["cross_basis"])
        self.assertEqual(res["measurements"]["master_basis"]["kind"], "plate")
        self.assertIsNotNone(res["note"])
        self.assertIn("crosses silhouette bases", res["note"])
        report = facereg.faces_report([_master(), _corner_shaded(_fresh())])
        self.assertIn("crosses silhouette bases", report["message"])
        self.assertEqual(report["master_basis"]["kind"], "plate")

    def test_a_same_basis_comparison_carries_no_flag(self):
        res = facereg.check_faces([_master(), _fresh()])
        self.assertTrue(res["ok"], res["problems"])
        cmp = res["measurements"]["comparisons"][1]
        self.assertEqual(cmp["basis"], "plate")
        self.assertFalse(cmp["cross_basis"])
        self.assertIsNone(res["note"])


class FaceCropExit(unittest.TestCase):
    def test_no_face_is_a_failed_check(self):
        import json
        import tempfile
        from pathlib import Path

        from tests.unit.test_filters_wang import cli

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "blank.png"
            Image.new("RGB", (64, 64), BG).save(src)
            text, err = cli("face-crop", str(src), "--json", expect=1)
        res = json.loads(text)
        self.assertFalse(res["ok"])
        self.assertIn("no face", res["message"])
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
