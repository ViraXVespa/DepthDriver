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
            size=720, jitter=0):
    """A standing figure with a drawn face: hair chord over a skin
    head, two eyes and a mouth at controlled places. `arm` and
    `jitter` vary the pose and the drawing hand without touching the
    face's design; the face knobs plant the defects."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    height = 380
    crown = sole - height
    head_h = int(height * 0.22)
    cx = size // 2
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

    def test_a_faceless_key_is_named(self):
        blank = Image.new("RGB", (720, 720), BG)
        res = facereg.check_faces([_master(), blank])
        self.assertFalse(res["ok"])
        self.assertIn("shows no face", " ".join(res["problems"]))

    def test_the_master_is_its_own_reference(self):
        res = facereg.check_faces([_master(), _fresh()], master=1)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["master_index"], 1)


if __name__ == "__main__":
    unittest.main()
