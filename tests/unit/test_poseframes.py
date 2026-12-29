"""The pose-frame ask keeps the ground plain (issue #3091)."""
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import poseframes


class PlainGroundAsk(unittest.TestCase):
    def test_a_plain_background_ask_gains_the_ground_sentence(self):
        asked = poseframes.plain_prompt("walking stride, plain background")
        self.assertIn("plain background", asked)
        self.assertIn(poseframes.PLAIN_GROUND, asked)

    def test_the_ground_sentence_is_not_repeated(self):
        once = poseframes.plain_prompt(poseframes.PLAIN_GROUND)
        self.assertEqual(once, poseframes.PLAIN_GROUND)
        self.assertEqual(poseframes.plain_prompt(once), once)

    def test_the_avoid_list_names_the_room(self):
        avoid = poseframes.plain_negative("blurry")
        self.assertTrue(avoid.startswith("blurry, "))
        self.assertIn("room", avoid)
        self.assertIn("columns", avoid)
        self.assertNotIn("scarf", avoid)
        self.assertEqual(poseframes.plain_negative(avoid), avoid)
        # The approved picture may wear a scarf the prompt does not name
        # (issue #3097). The avoid-list leaves the reference clothes alone.
        self.assertEqual(poseframes.plain_negative(None, "walking"), poseframes.PLAIN_NEGATIVE)

    def test_a_passing_walk_pose_lifts_the_swing_foot(self):
        # A passing map whose legs hang straight reads as a stand, and a
        # standing frame then covers the map (issue #3094).
        for index, swing, stance in ((1, 10, 13), (3, 13, 10)):
            body = poseframes.walk_pose(index)["people"][0]["pose_keypoints_2d"]
            swing_y = body[swing * 3 + 1]
            stance_y = body[stance * 3 + 1]
            self.assertLess(swing_y, stance_y - 30)
            # A passing map whose feet stack on the midline draws as a
            # profile, and the frame then turns side-on (issue #3099).
            swing_x = body[swing * 3]
            stance_x = body[stance * 3]
            self.assertGreater(abs(swing_x - stance_x), 30)
            right_shoulder = body[2 * 3]
            left_shoulder = body[5 * 3]
            self.assertGreater(left_shoulder - right_shoulder, 50)

    def test_a_standing_read_does_not_hold_a_lifted_foot(self):
        # A stand can cover a passing map's legs (issue #3094). The lift
        # check reads the feet, not the overlap.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            control = root / "map.png"
            stand = root / "stand.png"
            lifted = root / "lift.png"
            self._skeleton(control, lift=True)
            self._skeleton(stand, lift=False)
            self._skeleton(lifted, lift=True)
            self.assertFalse(poseframes.lift_holds(control, stand))
            self.assertTrue(poseframes.lift_holds(control, lifted))
            # A stray foot dot below the lifted foot is not the foot
            # (the pose read left one on a passing frame).
            stray = root / "stray.png"
            self._skeleton(stray, lift=True)
            with Image.open(stray) as im:
                dotted = im.convert("RGB")
            dotted.putpixel((80, 118), (0, 0, 255))
            dotted.save(stray)
            self.assertTrue(poseframes.lift_holds(control, stray))

    def test_a_side_read_does_not_hold_a_front_map(self):
        # Side reads collapse the shoulders (issue #3099).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            control = root / "map.png"
            side = root / "side.png"
            front = root / "front.png"
            self._skeleton(control, shoulders=80)
            self._skeleton(side, shoulders=30)
            self._skeleton(front, shoulders=80)
            self.assertFalse(poseframes.facing_holds(control, side))
            self.assertTrue(poseframes.facing_holds(control, front))
            # A back view keeps the shoulders apart and drops the face
            # points (issue #3105).
            back = root / "back.png"
            self._skeleton(back, shoulders=80, face=False)
            self.assertFalse(poseframes.facing_holds(control, back))

    def _skeleton(self, path: Path, *, lift: bool = False, shoulders: int = 80,
                  face: bool = True) -> None:
        im = Image.new("RGB", (128, 128), (0, 0, 0))
        mid = 64
        half = shoulders // 2
        im.putpixel((mid - half, 36), (255, 170, 0))
        im.putpixel((mid + half, 36), (85, 255, 0))
        if face:
            for y in range(8, 28):
                for x in range(54, 74):
                    im.putpixel((x, y), (255, 255, 255))
        for y in range(70, 120):
            im.putpixel((48, y), (0, 255, 0))
            if not lift or y < 80:
                im.putpixel((80, y), (0, 0, 255))
        im.save(path)

    def test_the_mask_places_the_figure_on_plain_ground(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frame = Image.new("RGB", (32, 32), (20, 80, 20))
            for x in range(10, 22):
                for y in range(6, 28):
                    frame.putpixel((x, y), (200, 40, 40))
            frame_path = root / "frame.png"
            frame.save(frame_path)
            mask = Image.new("L", (32, 32), 0)
            for x in range(10, 22):
                for y in range(6, 28):
                    mask.putpixel((x, y), 255)
            mask_path = root / "mask.png"
            mask.save(mask_path)
            out = poseframes.composite_plain(frame_path, mask_path, root / "plain.png")
            with Image.open(out) as placed:
                self.assertEqual(placed.getpixel((1, 1)), poseframes.PLAIN_RGB)
                self.assertEqual(placed.getpixel((16, 16)), (200, 40, 40))

    def test_the_identity_picture_is_the_figure_on_the_frame_ground(self):
        # A framed sprite's empty margins fill the identity picture, and
        # the walk leaves the plate (issue #3106).
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            framed = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            for y in range(8, 56):
                for x in range(24, 40):
                    framed.putpixel((x, y), (40, 80, 180, 255))
            src = root / "framed.png"
            framed.save(src)
            out = poseframes.prepare_reference(src, root / "reference.png", width=128, height=128)
            with Image.open(out) as placed:
                rgb = placed.convert("RGB")
                self.assertEqual(rgb.size, (128, 128))
                self.assertEqual(rgb.getpixel((2, 2)), poseframes.PLAIN_RGB)
                ink = [y for y in range(128) if rgb.getpixel((64, y)) != poseframes.PLAIN_RGB]
                self.assertGreaterEqual(ink[-1] - ink[0], 90)

    def test_a_vest_does_not_hold_the_plate_sleeves(self):
        # A pose-locked frame can turn the tunic into a vest (issue #3097).
        # The near upper arm is bare when its skin share clears the plate's.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plate_pose = root / "plate-pose.png"
            control = root / "control.png"
            plate = root / "plate.png"
            sleeved = root / "sleeved.png"
            vest = root / "vest.png"
            self._arms_map(plate_pose, standing=True)
            self._arms_map(control, standing=False)
            self._figure(plate, sleeves=True, standing=True)
            self._figure(sleeved, sleeves=True, standing=False)
            self._figure(vest, sleeves=False, standing=False)
            magenta = root / "magenta.png"
            opened = root / "opened.png"
            self._figure(magenta, sleeves=True, standing=False, cloth=(210, 40, 170))
            self._figure(opened, sleeves=True, standing=False, chest=(210, 40, 170))
            self.assertTrue(poseframes.garment_holds(plate, plate_pose, sleeved, control))
            self.assertFalse(poseframes.garment_holds(plate, plate_pose, vest, control))
            self.assertFalse(poseframes.garment_holds(plate, plate_pose, magenta, control))
            # The arm check passed a walk frame whose collar opened into
            # the undershirt. The chest read catches that opening.
            self.assertFalse(poseframes.garment_holds(plate, plate_pose, opened, control))

    def _arms_map(self, path: Path, *, standing: bool) -> None:
        im = Image.new("RGB", (128, 128), (0, 0, 0))
        im.putpixel((64, 28), (255, 85, 0))
        # Right arm on the image left, left arm on the image right.
        r_sho, l_sho = ((48, 36), (80, 36)) if standing else ((46, 40), (82, 38))
        r_elb, l_elb = ((44, 62), (84, 62)) if standing else ((40, 66), (88, 64))
        im.putpixel(r_sho, (255, 170, 0))
        im.putpixel(l_sho, (85, 255, 0))
        im.putpixel(r_elb, (255, 255, 0))
        im.putpixel(l_elb, (0, 255, 0))
        im.save(path)

    def _figure(self, path: Path, *, sleeves: bool, standing: bool,
                cloth: tuple[int, int, int] = (30, 90, 180),
                chest: tuple[int, int, int] | None = None) -> None:
        im = Image.new("RGB", (128, 128), poseframes.PLAIN_RGB)
        skin = (220, 170, 130)
        # Upper arms sit just below the shoulders the map names.
        bands = ((40, 58), (76, 94)) if standing else ((36, 56), (78, 98))
        for x0, x1 in bands:
            for y in range(40, 58):
                for x in range(x0, x1):
                    im.putpixel((x, y), cloth if sleeves else skin)
        # The chest sits under the neck, between the shoulders.
        for y in range(36, 70):
            for x in range(58, 72):
                im.putpixel((x, y), chest or cloth)
        im.save(path)

    def test_the_pose_frame_starts_from_the_approved_picture(self):
        # Denoise 0.92 kept the standing plate and left a passing
        # frame standing (issue #3103). Denoise 1.0 lets the map
        # move the figure. The picture still steers identity through
        # the IP-Adapter, and stays encoded for a lower denoise.
        root = Path(__file__).resolve().parents[2]
        ui = json.loads((root / "workflows/frames/sd15-pose-frames.json").read_text())
        kinds = {node["id"]: node["type"] for node in ui["nodes"]}
        self.assertEqual(kinds[11], "VAEEncode")
        self.assertEqual(kinds[16], "ImageScale")
        sampler = next(node for node in ui["nodes"] if node["id"] == 12)
        self.assertEqual(sampler["widgets_values"][-1], 1.0)
        control = next(node for node in ui["nodes"] if node["type"] == "ControlNetApplyAdvanced")
        self.assertEqual(control["widgets_values"][0], 1.4)
        adapter = next(node for node in ui["nodes"] if node["type"] == "IPAdapterAdvanced")
        self.assertEqual(adapter["widgets_values"][0], 0.95)
