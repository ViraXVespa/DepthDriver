"""Key-set generation (issue #1104): the generation-time loop that
holds one skeleton across a character's pose keys. Every behaviour is
proven with fake generators at the generation boundary — a loop that
has never been seen catching a bad drawing inside the loop is
unproven. The fixtures are drawn figures whose heights and segment
lengths move under the test's control (the test_keyreg figures, at a
smaller canvas so the guide checker's fit search stays cheap), and
the master is taken both as a picture and as a landmark table — the
interface the proportion gate itself consumes, so the loop inherits
the landmark reader's accuracy as the reader improves (#1105)."""
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from PIL import Image, ImageDraw

from tests.helpers import MINIGAME, REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.comfy.client import ComfyCancelled, ComfyError
from depthdriver.drivers import keyset
from depthdriver.imaging import keyreg

BG = (24, 18, 32)
SKIN = (200, 160, 120)
COAT = (90, 40, 110)
DARK = (50, 50, 60)
SIZE = 256
MASTER_H = 143   # 144 px with the inclusive sole row: 56.2% of the frame
BAD_H = 127      # 128 px: 50.0% of the frame — 6.2 points off the master


def _figure(height=MASTER_H, leg_share=0.40, size=SIZE):
    """A standing figure on a fixed sole line (the test_keyreg
    fixture): skin head, coat torso, dark legs. `height` and
    `leg_share` plant the proportion defects."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    head_h = int(height * 0.19)
    cx = size // 2
    hw = int(height * 0.16)
    d.ellipse([cx - hw // 2, crown, cx + hw // 2, crown + head_h], fill=SKIN)
    d.rectangle([cx - hw, crown + head_h, cx + hw, sole - int(height * leg_share)], fill=COAT)
    lw = int(hw * 0.55)
    d.rectangle([cx - lw, sole - int(height * leg_share), cx - 4, sole], fill=DARK)
    d.rectangle([cx + 4, sole - int(height * leg_share), cx + lw, sole], fill=DARK)
    return im


def _echo(guide, pose, seed):
    """The faithful generator: the drawing is the conditioned guide
    itself, restyled not at all."""
    return guide.copy()


def _poses(*guides):
    return [{"name": f"pose {i + 1}", "guide": g} for i, g in enumerate(guides)]


class PoseNames(unittest.TestCase):
    def test_hostile_and_duplicate_names_refused_before_generation(self):
        # Issue #1879: names become file names — refuse up front,
        # before the generator is ever called.
        master = _figure()
        guide = _figure()
        calls = []

        def gen(g, pose, seed):
            calls.append(pose)
            return g.copy()

        for bad in ("walk/1", "run:left", "  "):
            with self.assertRaises(ValueError, msg=bad):
                keyset.generate_keyset([{"name": bad, "guide": guide}],
                                       master=master, generate=gen)
        with self.assertRaises(ValueError):
            keyset.generate_keyset(
                [{"name": "x", "guide": guide}, {"name": "x", "guide": guide}],
                master=master, generate=gen)
        self.assertEqual(calls, [])

    def test_spaced_names_still_run(self):
        master = _figure()
        res = keyset.generate_keyset(_poses(_figure(), _figure()),
                                     master=master, generate=_echo)
        self.assertTrue(res["ok"], res["message"])


class Conditioning(unittest.TestCase):
    def test_guides_land_on_the_master_skeleton(self):
        # The raw guides disagree with the master and with each other;
        # the set still passes, because each guide is conditioned on
        # the master before any drawing happens.
        master = _figure()
        res = keyset.generate_keyset(
            _poses(_figure(128, leg_share=0.50), _figure(152, leg_share=0.30)),
            master=master, generate=_echo, seed=7)
        self.assertTrue(res["ok"], res["message"])
        mrow = keyreg.landmarks(master)
        for guide in res["guides"]:
            row = keyreg.landmarks(guide)
            self.assertEqual(row["crown"], mrow["crown"])
            self.assertEqual(row["sole"], mrow["sole"])
            self.assertEqual(row["height_px"], mrow["height_px"])
        self.assertEqual(res["set_check"]["ok"], True)
        self.assertEqual([p["attempts"][0]["seed"] for p in res["poses"]], [7, 10007])


class InLoopGate(unittest.TestCase):
    def test_a_bad_drawing_is_redrawn_and_the_better_kept(self):
        calls = []

        def flaky(guide, pose, seed):
            calls.append(seed)
            return _figure(BAD_H) if len(calls) == 1 else guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=flaky, seed=3)
        self.assertTrue(res["ok"], res["message"])
        pose = res["poses"][0]
        self.assertEqual(len(pose["attempts"]), 2)
        self.assertEqual(pose["kept_seed"], calls[1])
        first = pose["attempts"][0]
        self.assertTrue(first["problems"])
        self.assertIn("share of the frame", " ".join(first["problems"]))

    def test_an_unfixable_pose_is_named_with_its_numbers(self):
        def always_bad(guide, pose, seed):
            return _figure(BAD_H)

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=always_bad, seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        self.assertFalse(pose["ok"])
        self.assertEqual(len(pose["attempts"]), 3)
        text = " ".join(res["problems"])
        self.assertIn("pose 'pose 1'", text)
        self.assertIn("does not sit on the master's", text)
        self.assertIn("50.0%", text)
        # The set gate alone cannot see a one-key set's deviation —
        # the in-loop gate is what caught this, and the record says so.
        self.assertTrue(res["set_check"]["ok"])

    def test_the_set_gate_fails_what_each_key_passes_alone(self):
        # Each drawing sits inside the band against the master
        # (+2.7 / −2.7 points of frame share), so every pose passes
        # its in-loop gate — but the two disagree with *each other*
        # by 5.5 points, and the finished set must fail on its spread.
        heights = {"pose 1": 150, "pose 2": 136}

        def drifting(guide, pose, seed):
            return _figure(heights[pose["name"]])

        res = keyset.generate_keyset(_poses(_figure(), _figure()),
                                     master=_figure(), generate=drifting, seed=5)
        self.assertEqual([p["ok"] for p in res["poses"]], [True, True])
        self.assertFalse(res["ok"])
        self.assertFalse(res["set_check"]["ok"])
        self.assertIn("not stable across the keys as generated",
                      " ".join(res["problems"]))


class OffCanvasDrawings(unittest.TestCase):
    """Issue #1703: a drawing that comes back off the guide's
    canvas is named and not measured — never resized onto the
    canvas. The loop's founding rule is that a drawing is never
    warped, squeezed or stretched to fit anything; the old
    read-back resized on any size mismatch under a comment
    claiming the shape was unchanged, measured the gates on the
    distorted picture, and kept the distorted picture."""

    def test_off_canvas_drawings_end_the_run_named_with_their_sizes(self):
        sizes = {"pose 1": (320, 320), "pose 2": (320, 256)}

        def off_canvas(guide, pose, seed):
            return Image.new("RGB", sizes[pose["name"]], BG)

        with self.assertRaises(ValueError) as caught:
            keyset.generate_keyset(_poses(_figure(), _figure()),
                                   master=_figure(), generate=off_canvas,
                                   seed=3)
        text = str(caught.exception)
        self.assertIn("'pose 1'", text)
        self.assertIn("'pose 2'", text)
        self.assertIn("320×320", text)
        self.assertIn("320×256", text)
        self.assertIn("256×256", text)
        self.assertIn("not resized to fit", text)
        self.assertIn("no drawing exists to keep", text)

    def test_an_off_canvas_attempt_is_redrawn_and_the_on_canvas_one_kept(self):
        calls = []

        def flaky(guide, pose, seed):
            calls.append(seed)
            return _figure(size=320) if len(calls) == 1 else guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=flaky, seed=3)
        self.assertTrue(res["ok"], res["message"])
        pose = res["poses"][0]
        self.assertEqual(len(pose["attempts"]), 2)
        first = pose["attempts"][0]
        self.assertIn("off the guide's", " ".join(first["problems"]))
        self.assertIsNone(first["landmarks"])
        self.assertEqual(pose["kept_seed"], calls[1])
        self.assertEqual(res["keys"][0].size, (SIZE, SIZE))


class MasterForms(unittest.TestCase):
    def test_a_landmark_table_master_is_consumed_as_given(self):
        # The #1105 interface: landmarks measured elsewhere, handed
        # over as a table — the loop gates against the table, not
        # against a re-read of a picture.
        mrow = keyreg.landmarks(_figure())
        table = {k: mrow[k] for k in ("crown", "shoulder", "hip", "sole", "sole_cx")}
        res = keyset.generate_keyset(_poses(_figure(128), _figure(152)),
                                     master=table, generate=_echo, seed=11)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(res["master"]["crown"], table["crown"])
        self.assertEqual(res["master"]["sole"], table["sole"])

    def test_the_record_carries_what_was_not_proven(self):
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=_echo, seed=1)
        self.assertTrue(any("master skeleton itself is right" in line
                            for line in res["notProven"]))


def _column(height=MASTER_H, size=SIZE):
    """A uniform column on the master's sole line: a skin band on a
    coat column, no neck pinch the reader can use and no torso-to-leg
    transition at all — its hip line reads as a fallback estimate
    while the master's reads measured (the lane A shape, #1134)."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    cx = size // 2
    hw = int(height * 0.16)
    d.rectangle([cx - hw, crown, cx + hw, sole], fill=COAT)
    d.rectangle([cx - hw // 2, crown, cx + hw // 2, crown + int(height * 0.19)],
                fill=SKIN)
    return im


class UnmeasuredLines(unittest.TestCase):
    """Issue #1134: a drawing whose hip the reader could only place
    at a fixed share is not compared against the master's measured
    hip — the pose is named for the unmeasured line, never for a
    deviation minted between routes."""

    def test_a_fallback_hip_is_named_unmeasured_not_deviating(self):
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=lambda guide, pose, seed: _column(),
                                     seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        self.assertFalse(pose["ok"])
        self.assertTrue(pose["unmeasured"], pose)
        self.assertIn("the hip line is unmeasured", pose["unmeasured"][0])
        self.assertIn("feature colours", pose["unmeasured"][0])
        text = " ".join(res["problems"])
        self.assertIn("could not be measured against the master's skeleton", text)
        # No phantom deviation: the hip-dependent shares are never
        # reported as missing the master.
        self.assertNotIn("hip-to-sole share of the figure's height does not sit",
                         text)
        self.assertNotIn("shoulder-to-hip share of the figure's height does not sit",
                         text)
        for attempt in pose["attempts"]:
            self.assertTrue(attempt["unmeasured"], attempt)

    def test_a_later_measurable_drawing_recovers_the_pose(self):
        calls = []

        def recovering(guide, pose, seed):
            calls.append(seed)
            return _column() if len(calls) == 1 else guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=recovering, seed=3)
        self.assertTrue(res["ok"], res["message"])
        pose = res["poses"][0]
        self.assertEqual(len(pose["attempts"]), 2)
        self.assertEqual(pose["kept_seed"], calls[1])
        self.assertEqual(pose["unmeasured"], [])

    def test_a_basis_crossing_is_named_unmeasured_not_deviating(self):
        # Issue #1722: the basis doctrine (#1152) lived only in
        # check_tables' residual gate; the loop's _deviations
        # subtracted a plate drawing's shares from an alpha
        # master's without ever looking at either row's basis —
        # the #1147 phantom mechanism, structurally open in the
        # loop. The master here is a landmark table read on the
        # alpha basis; the drawings are opaque pictures, read on
        # the plate basis, with routes that agree throughout.
        mrow = keyreg.landmarks(_figure())
        master = {k: mrow[k] for k in ("crown", "shoulder", "hip", "sole",
                                       "shoulder_src", "hip_src")}
        master["basis"] = "alpha"
        res = keyset.generate_keyset(_poses(_figure()), master=master,
                                     generate=_echo, seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        self.assertFalse(pose["ok"])
        self.assertTrue(pose["unmeasured"], pose)
        text = " ".join(pose["unmeasured"])
        self.assertIn("the shoulder line is unmeasured", text)
        self.assertIn("the hip line is unmeasured", text)
        self.assertIn("an alpha silhouette", text)
        self.assertIn("a plate silhouette", text)
        self.assertIn("no deviation is computed", text)
        # No deviation was minted across the crossing: the drawing
        # is the conditioned guide itself, true to the master, so
        # any 'does not sit' problem would be the phantom itself.
        self.assertNotIn("does not sit on the master's",
                         " ".join(pose["attempts"][0]["problems"]))

    def test_one_basis_family_compares_as_before(self):
        # The control: the same landmark-table master stating the
        # basis the drawings actually stand on (plate) compares
        # normally — a stated basis is not by itself a blocker.
        mrow = keyreg.landmarks(_figure())
        master = {k: mrow[k] for k in ("crown", "shoulder", "hip", "sole",
                                       "shoulder_src", "hip_src")}
        master["basis"] = "plate"
        res = keyset.generate_keyset(_poses(_figure()), master=master,
                                     generate=_echo, seed=3)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(res["poses"][0]["unmeasured"], [])


def _belted_column(height=MASTER_H, size=SIZE):
    """A uniform-width column on the master's sole line whose lines
    only colours can read: a skin band at the top (its lower edge on
    the master's chin row) and a dark band whose top edge is the
    master's hip row. The silhouette never narrows and never drops,
    so the hip is a fallback estimate to the profile reader however
    the column is warped — the lane A shape, with a belt."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    cx = size // 2
    hw = int(height * 0.16)
    d.rectangle([cx - hw, crown, cx + hw, sole], fill=COAT)
    d.rectangle([cx - hw // 2, crown, cx + hw // 2,
                 crown + int(height * 0.19)], fill=SKIN)
    d.rectangle([cx - hw, sole - int(height * 0.40), cx + hw, sole], fill=DARK)
    return im


_FEATURES = [keyreg.feature("skin", [SKIN]),
             keyreg.feature("waist", [DARK], landmark="hip", edge="top",
                            zone=(0.35, 0.95), zone_cols="figure")]


class FeaturesInTheLoop(unittest.TestCase):
    """Issue #1149: the feature colours the loop's own unmeasured
    text prescribes are a first-class input to `generate_keyset`,
    read on the master, the guides and the drawings alike — the
    lane could only supply them out-of-band, after the loop, and
    the poses exhausted themselves against lines nobody could
    measure in-loop."""

    def test_unconfigured_the_belted_column_is_unmeasured(self):
        res = keyset.generate_keyset(_poses(_belted_column()), master=_figure(),
                                     generate=_echo, seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        self.assertTrue(pose["unmeasured"], pose)
        self.assertIn("the hip line is unmeasured", pose["unmeasured"][0])
        attempt = pose["attempts"][0]
        self.assertEqual(attempt["landmarks"]["hip_src"], "fallback")
        self.assertNotIn("feature:", attempt["landmarks"]["shoulder_src"])
        self.assertNotIn("feature:", res["master"]["hip_src"])

    def test_configured_the_feature_route_measures_both_sides(self):
        res = keyset.generate_keyset(_poses(_belted_column()), master=_figure(),
                                     generate=_echo, seed=3, features=_FEATURES)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(res["master"]["shoulder_src"], "feature:skin")
        self.assertEqual(res["master"]["hip_src"], "feature:waist")
        pose = res["poses"][0]
        self.assertTrue(pose["ok"])
        self.assertEqual(pose["unmeasured"], [])
        attempt = pose["attempts"][0]
        self.assertEqual(attempt["landmarks"]["shoulder_src"], "feature:skin")
        self.assertEqual(attempt["landmarks"]["hip_src"], "feature:waist")
        for row in res["landmarks"]:
            self.assertEqual(row["shoulder_src"], "feature:skin")
            self.assertEqual(row["hip_src"], "feature:waist")
        self.assertTrue(res["set_check"]["ok"])

    def test_features_none_is_the_unconfigured_path(self):
        bare = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                      generate=_echo, seed=5)
        named = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                       generate=_echo, seed=5, features=None)
        for key in ("ok", "message", "problems", "master", "landmarks",
                    "poses", "band"):
            self.assertEqual(bare[key], named[key])


def _full_frame(guide, pose, seed):
    """The hammer-family generator (issue #1150): a wide figure
    filling the whole frame, whatever the guide says — the seed
    changes nothing, the conditioning never lands."""
    im = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([30, 0, SIZE - 30, 48], fill=SKIN)
    d.rectangle([30, 48, SIZE - 30, 150], fill=COAT)
    d.rectangle([30, 150, SIZE - 30, SIZE - 1], fill=DARK)
    return im


def _wide_same_share(guide, pose, seed):
    """The winded shape: crown and sole on the master's lines, a
    silhouette far wider than the guide's — the overlap can never
    be high, but the guide's size in the frame demonstrably landed."""
    im = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(im)
    sole = SIZE - 60
    crown = sole - MASTER_H
    d.rectangle([40, crown, SIZE - 40, crown + 27], fill=SKIN)
    d.rectangle([40, crown + 27, SIZE - 40, sole - 57], fill=COAT)
    d.rectangle([40, sole - 57, SIZE - 40, sole], fill=DARK)
    return im


class GuideCollapse(unittest.TestCase):
    """Issue #1150: a pose whose generator is not following its
    guide at all — same low overlap, same wrong size, every seed —
    is named for that, in its record and in the set's problems,
    instead of exhausting silently as a generic guide miss."""

    def test_a_full_frame_generator_is_named_as_not_following(self):
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=_full_frame, seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        collapse = pose["guide_collapse"]
        self.assertIsNotNone(collapse, pose)
        # The naming carries the runs, not an adjective.
        self.assertEqual(len(collapse["ious"]), 3)
        self.assertTrue(all(v < collapse["iou_floor"]
                            for v in collapse["ious"]))
        self.assertEqual(collapse["shares"], [1.0, 1.0, 1.0])
        self.assertIn("the generator is not following this pose's guide",
                      collapse["message"])
        self.assertIn("pose 'pose 1': the generator is not following",
                      " ".join(res["problems"]))
        # The budget was still spent in full: the naming is the fix,
        # not an early stop, and every recorded attempt was spent.
        self.assertEqual(len(pose["attempts"]), 3)

    def test_a_proportion_miss_is_not_a_collapse(self):
        # The drawing overlaps its guide well and misses on the
        # landmark lines — an ordinary miss, named by the deviation
        # lines as before, never as an unfollowed guide.
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=lambda g, p, s: _figure(BAD_H),
                                     seed=3)
        pose = res["poses"][0]
        self.assertFalse(pose["ok"])
        self.assertIsNone(pose["guide_collapse"], pose)
        self.assertNotIn("not following", " ".join(res["problems"]))

    def test_taking_the_guides_size_is_not_a_collapse(self):
        # Low overlap on every try, but the figure's share of the
        # frame sits on the guide's: the conditioning reached the
        # drawing (the winded shape — a pose redrawn over a sibling
        # pose's guide), so the name is not given.
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=_wide_same_share, seed=3)
        pose = res["poses"][0]
        self.assertTrue(all(a["iou"] < 0.4 for a in pose["attempts"]))
        self.assertIsNone(pose["guide_collapse"], pose)

    def test_a_pose_that_lands_on_its_last_try_is_not_a_collapse(self):
        # The hindsight point: two flat full-frame tries, then the
        # guide lands. An early stop would have discarded this key;
        # the read across the tries must clear the pose.
        calls = []

        def late(guide, pose, seed):
            calls.append(seed)
            return guide.copy() if len(calls) == 3 else _full_frame(guide, pose, seed)

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=late, seed=3)
        self.assertTrue(res["ok"], res["message"])
        self.assertIsNone(res["poses"][0]["guide_collapse"])

    def test_the_lane_final_pass_table_through_the_shipped_read(self):
        # The Video B remake's final pass (RERUN2-REPORT §3 and
        # keyset-report-final.json), replayed as data through the
        # read the loop ships: the hammer family is named, the
        # poses whose guides held are not, and walk-P4 — which the
        # lane's own text records drawing full-frame — is named.
        runs = {
            "heft": ([0.1188, 0.119, 0.1152], [1.0, 1.0, 1.0]),
            "apex": ([0.1334, 0.136, 0.1359], [1.0, 1.0, 1.0]),
            "strike": ([0.3491, 0.3509, 0.3496], [1.0, 1.0, 1.0]),
            "recovery": ([0.1179, 0.1181, 0.3162], [1.0, 1.0, 0.9961]),
            "walk-P1": ([0.3261, 0.2251, 0.7011], [1.0, 1.0, 0.9688]),
            "walk-P2": ([0.2154, 0.6725, 0.5627], [1.0, 0.9648, 0.959]),
            "walk-P3": ([0.6673, 0.452, 0.4082], [0.96, 0.9795, 0.9639]),
            "walk-P4": ([0.1979, 0.1926, 0.1997], [1.0, 1.0, 1.0]),
            "frustration": ([0.1196, 0.1189, 0.1195], [1.0, 1.0, 1.0]),
            "winded": ([0.119, 0.1921, 0.1195], [1.0, 0.9463, 1.0]),
        }
        named = {"heft", "apex", "strike", "recovery", "walk-P4", "frustration"}
        for name, (ious, shares) in runs.items():
            tries = [{"guide_ok": False, "iou": iou,
                      "landmarks": {"height_share": share}}
                     for iou, share in zip(ious, shares)]
            collapse = keyset._guide_collapse(tries, 0.957, 0.03)
            if name in named:
                self.assertIsNotNone(collapse, name)
            else:
                self.assertIsNone(collapse, name)


def _two_figures(height=MASTER_H, size=SIZE):
    """Two figures side by side on one sole line (issue #1195):
    the bodies stand apart, the heads further — the shape a
    generator's second-figure birth leaves in a drawing."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    head_h = int(height * 0.19)
    hw = int(height * 0.16)
    for cx in (size // 4, 3 * size // 4):
        d.ellipse([cx - hw // 2, crown, cx + hw // 2, crown + head_h], fill=SKIN)
        d.rectangle([cx - hw, crown + head_h, cx + hw, sole - int(height * 0.40)],
                    fill=COAT)
        lw = int(hw * 0.55)
        d.rectangle([cx - lw, sole - int(height * 0.40), cx - 4, sole], fill=DARK)
        d.rectangle([cx + 4, sole - int(height * 0.40), cx + lw, sole], fill=DARK)
    return im


def _figure_with_prop(height=MASTER_H, size=SIZE):
    """One figure holding a wide prop overhead on a shaft (the
    apex shape): the prop's mass joins the head's cluster through
    the shaft, so the crown band still reads one head."""
    im = _figure(height, size=size).convert("RGB")
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    cx = size // 2
    d.rectangle([cx - 2, crown - 34, cx + 2, crown + 2], fill=DARK)
    d.rectangle([cx - 20, crown - 40, cx + 20, crown - 28], fill=DARK)
    return im


class SecondFigure(unittest.TestCase):
    """Issue #1195: a drawing that carries a second figure is
    failed under that name — the landmark rows read across two
    bodies are not a measurement of either, so the attempt is
    never reported as a proportion miss."""

    def test_the_read_names_two_heads_and_clears_one(self):
        read = keyset._second_figure(_two_figures().convert("RGBA"))
        self.assertIsNotNone(read)
        self.assertEqual(len(read["heads"]), 2)
        for head in read["heads"]:
            self.assertGreaterEqual(head["share"],
                                    keyset.SECOND_FIGURE_MIN_HEAD_SHARE)
        self.assertIsNone(keyset._second_figure(_figure().convert("RGBA")))
        self.assertIsNone(keyset._second_figure(_figure(BAD_H).convert("RGBA")))

    def test_a_connected_overhead_prop_is_not_a_second_figure(self):
        self.assertIsNone(keyset._second_figure(
            _figure_with_prop().convert("RGBA")))

    def test_a_two_figure_attempt_is_named_not_deviated(self):
        res = keyset.generate_keyset(
            _poses(_figure()), master=_figure(),
            generate=lambda g, p, s: _two_figures(), seed=3)
        self.assertFalse(res["ok"])
        pose = res["poses"][0]
        for attempt in pose["attempts"]:
            self.assertIsNotNone(attempt["second_figure"], attempt)
            self.assertIn("second figure", attempt["problems"][0])
            # The merged rows' deviations are not this attempt's
            # name: exactly one problem, and it is the naming one.
            self.assertEqual(len(attempt["problems"]), 1, attempt)
            self.assertEqual(attempt["unmeasured"], [])
        text = " ".join(res["problems"])
        self.assertIn("the drawing carries a second figure", text)
        self.assertNotIn("does not sit on the master's", text)

    def test_a_one_figure_drawing_outranks_a_two_figure_one(self):
        calls = []

        def births_then_lands(guide, pose, seed):
            calls.append(seed)
            return _two_figures() if len(calls) == 1 else guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=births_then_lands, seed=3)
        self.assertTrue(res["ok"], res["message"])
        pose = res["poses"][0]
        self.assertEqual(pose["kept_seed"], calls[1])
        self.assertIsNotNone(pose["attempts"][0]["second_figure"])
        self.assertIsNone(pose["attempts"][1]["second_figure"])


class AttemptFeedback(unittest.TestCase):
    """Issue #1195: a try's adherence reads change the next try's
    conditioning — the loop's hands, not just its voice. The fake
    generators capture the pose copies they are handed, so the
    conditioning inputs of attempt 2 are read off the boundary
    itself."""

    def test_a_guide_miss_raises_the_next_attempts_strength(self):
        seen = []

        def miss_then_land(guide, pose, seed):
            seen.append(dict(pose))
            return (_full_frame(guide, pose, seed) if len(seen) == 1
                    else guide.copy())

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=miss_then_land, seed=3)
        self.assertTrue(res["ok"], res["message"])
        # Attempt 1 ran as shipped: no settings of the loop's.
        self.assertEqual(seen[0].get("attempt_settings"), {})
        self.assertEqual(seen[0].get("attempt_guide_form"), "sprite")
        # Attempt 1 kept no guide, so attempt 2's conditioning
        # inputs changed: the strength the loop asks the workflow
        # for, recorded on the attempt with its cause.
        self.assertEqual(seen[1].get("attempt_settings"), {"strength": 1.25})
        first, second = res["poses"][0]["attempts"]
        self.assertEqual(first["conditioning"],
                         {"guide_form": "sprite", "strength": None})
        self.assertIsNone(first["feedback"])
        self.assertEqual(second["conditioning"],
                         {"guide_form": "sprite", "strength": 1.25})
        self.assertIn("kept no guide", second["feedback"])
        self.assertIn("conditioning strength rises to 1.25", second["feedback"])

    def test_the_ladder_ends_on_the_silhouette_form(self):
        guides_seen = []

        def never_lands(guide, pose, seed):
            guides_seen.append(guide)
            return _full_frame(guide, pose, seed)

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=never_lands, attempts=4, seed=3)
        attempts = res["poses"][0]["attempts"]
        self.assertEqual([a["conditioning"] for a in attempts],
                         [{"guide_form": "sprite", "strength": None},
                          {"guide_form": "sprite", "strength": 1.25},
                          {"guide_form": "sprite", "strength": 1.5},
                          {"guide_form": "silhouette", "strength": 1.5}])
        self.assertIn("silhouette form", attempts[3]["feedback"])
        # The last attempt's guide really is the other form: the
        # conditioned guide's own silhouette, flat-filled.
        self.assertEqual(guides_seen[3].size, guides_seen[0].size)
        self.assertNotEqual(guides_seen[3].tobytes(), guides_seen[0].tobytes())
        sil = keyset._silhouette_form(res["guides"][0])
        self.assertEqual(guides_seen[3].tobytes(), sil.tobytes())

    def test_a_miss_at_the_top_of_the_ladder_says_only_the_seed_changes(self):
        def never_lands(guide, pose, seed):
            return _full_frame(guide, pose, seed)

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=never_lands, attempts=5, seed=3)
        attempts = res["poses"][0]["attempts"]
        self.assertEqual(attempts[4]["conditioning"],
                         {"guide_form": "silhouette", "strength": 1.5})
        note = attempts[4]["feedback"]
        self.assertIn("top state", note)
        self.assertIn("only the seed changes", note)
        self.assertFalse(note.rstrip().endswith("so"))
        self.assertIn("silhouette form", attempts[3]["feedback"])

    def test_a_proportion_miss_alone_does_not_climb(self):
        # The drawing kept its guide (overlap 0.81) and missed the
        # master's proportions: conditioning is not that failure,
        # so attempt 2 runs under attempt 1's conditioning.
        seen = []

        def off_then_land(guide, pose, seed):
            seen.append(dict(pose))
            return _figure(BAD_H) if len(seen) == 1 else guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=off_then_land, seed=3)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(seen[1].get("attempt_settings"), {})
        second = res["poses"][0]["attempts"][1]
        self.assertEqual(second["conditioning"],
                         {"guide_form": "sprite", "strength": None})
        self.assertIsNone(second["feedback"])

    def test_feedback_off_is_the_loop_as_it_was(self):
        seen = []

        def never_lands(guide, pose, seed):
            seen.append(pose)
            return _full_frame(guide, pose, seed)

        poses = _poses(_figure())
        res = keyset.generate_keyset(poses, master=_figure(),
                                     generate=never_lands, seed=3,
                                     feedback=False)
        # The caller's own pose dict, untouched, on every attempt.
        self.assertTrue(all(p is poses[0] for p in seen))
        for attempt in res["poses"][0]["attempts"]:
            self.assertEqual(attempt["conditioning"],
                             {"guide_form": "sprite", "strength": None})
            self.assertIsNone(attempt["feedback"])


def _scenery_guide(size=SIZE):
    """A production frame, not an extraction (Lane A, #1237): the
    figure stands the canvas's full height in front of a bench band
    that runs the whole width across the lower third — the
    silhouette spans the frame top to bottom and carries a
    horizontal band mass a lone figure does not have."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, size - 86, size - 1, size - 1], fill=(110, 95, 80))
    cx = size // 2
    hw = 23
    d.ellipse([cx - hw // 2, 0, cx + hw // 2, 48], fill=SKIN)
    d.rectangle([cx - hw, 48, cx + hw, size - 103], fill=COAT)
    lw = int(hw * 0.55)
    d.rectangle([cx - lw, size - 103, cx - 4, size - 1], fill=DARK)
    d.rectangle([cx + 4, size - 103, cx + lw, size - 1], fill=DARK)
    return im


class GuideIntake(unittest.TestCase):
    """Issue #1237: the loop validates what it is handed, not only
    what it makes — a guide carrying scenery is named at intake,
    before a single generation is spent being measured against a
    figure-plus-set-dressing mass."""

    def test_a_scenery_guide_is_named_at_intake(self):
        calls = []

        def counting(guide, pose, seed):
            calls.append(seed)
            return guide.copy()

        with self.assertRaises(ValueError) as caught:
            keyset.generate_keyset(_poses(_scenery_guide()), master=_figure(),
                                   generate=counting, seed=3)
        text = str(caught.exception)
        self.assertIn("pose 'pose 1'", text)
        self.assertIn("not a figure-only extraction", text)
        self.assertIn("spans the full frame height", text)
        self.assertIn("horizontal band", text)
        # Intake precedes generation: the boundary was never called,
        # so no generation was spent on the scenery mass.
        self.assertEqual(calls, [])

    def test_every_scenery_guide_is_named_in_one_refusal(self):
        with self.assertRaises(ValueError) as caught:
            keyset.generate_keyset(_poses(_figure(), _scenery_guide()),
                                   master=_figure(), generate=_echo, seed=3)
        text = str(caught.exception)
        self.assertIn("pose 'pose 2'", text)
        self.assertNotIn("pose 'pose 1':", text)

    def test_a_clean_guide_passes_intake_in_silence(self):
        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=_echo, seed=1)
        self.assertTrue(res["ok"], res["message"])


class Refusals(unittest.TestCase):
    def test_no_poses(self):
        with self.assertRaises(ValueError):
            keyset.generate_keyset([], master=_figure(), generate=_echo)

    def test_guides_must_share_a_canvas(self):
        small = Image.new("RGB", (64, 64), BG)
        with self.assertRaises(ValueError):
            keyset.generate_keyset(_poses(_figure(), small),
                                   master=_figure(), generate=_echo)

    def test_master_picture_must_share_the_canvas(self):
        small = Image.new("RGB", (64, 64), BG)
        with self.assertRaises(ValueError):
            keyset.generate_keyset(_poses(_figure()), master=small, generate=_echo)

    def test_landmark_master_missing_a_row(self):
        with self.assertRaises(ValueError):
            keyset.generate_keyset(_poses(_figure()),
                                   master={"crown": 100, "shoulder": 130},
                                   generate=_echo)

    def test_a_generator_returning_no_picture_is_refused(self):
        with self.assertRaises(ValueError):
            keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                   generate=lambda guide, pose, seed: None)


def _png_bytes(image):
    buf = io.BytesIO()
    image.convert("RGBA").save(buf, format="PNG")
    return buf.getvalue()


class GuideRedrawFeed(unittest.TestCase):
    """The production generator (`guide_redraw_generator`) feeds the
    workflow a guide FILE from a folder that outlives the run —
    `cmd_keyset` reuses the same runs folder verbatim on every
    re-run. The file must hold *this* call's guide: a re-run with a
    corrected guide (or a fixed master) under the same pose name and
    form must draw over the new guide, never the cached file an
    earlier run left behind (issue #1303). The fake workflow reads
    the fed file's bytes at call time, so what the workflow would
    have drawn over is exactly what is asserted."""

    def _generate(self, folder, fed):
        def fake_run(game, kind, **kw):
            fed.append(Path(kw["images"][0]).read_bytes())
            made = Path(kw["dest"]) / f"drawing-{len(fed)}.png"
            Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(made)
            return SimpleNamespace(dest=made)

        generate = keyset.guide_redraw_generator(
            None, folder=folder, type_id="figure", step="keys")
        return generate, fake_run

    def test_a_rerun_sends_this_runs_guide_not_the_cached_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            fed = []
            generate, fake_run = self._generate(Path(tmp), fed)
            first = Image.new("RGBA", (16, 16), (200, 30, 30, 255))
            second = Image.new("RGBA", (16, 16), (30, 30, 200, 255))
            with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
                generate(first, {"name": "strike"}, seed=1)
                generate(second, {"name": "strike"}, seed=2)
            self.assertEqual(fed, [_png_bytes(first), _png_bytes(second)])

    def test_a_rerun_in_a_guide_form_sends_this_runs_guide(self):
        with tempfile.TemporaryDirectory() as tmp:
            fed = []
            generate, fake_run = self._generate(Path(tmp), fed)
            pose = {"name": "strike", "attempt_guide_form": "silhouette"}
            first = Image.new("RGBA", (16, 16), (200, 30, 30, 255))
            second = Image.new("RGBA", (16, 16), (30, 30, 200, 255))
            with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
                generate(first, pose, seed=1)
                generate(second, pose, seed=2)
            self.assertEqual(fed, [_png_bytes(first), _png_bytes(second)])


class GuideRedrawWorkflowChoice(unittest.TestCase):
    """Issue #1308: the generator can name the guide-redraw workflow
    a draw runs on — the shipped `guide-redraw` by default, the
    img2img sibling when a caller measures that conditioning
    structure — and the factory settings (its denoise) ride into
    the run under the attempt's seed, which still wins."""

    def _call(self, folder, **factory_kw):
        seen = []

        def fake_run(game, kind, **kw):
            seen.append(kw)
            made = Path(kw["dest"]) / "drawing.png"
            Image.new("RGBA", (8, 8), (10, 20, 30, 255)).save(made)
            return SimpleNamespace(dest=made)

        generate = keyset.guide_redraw_generator(
            None, folder=folder, type_id="figure", step="keys", **factory_kw)
        guide = Image.new("RGBA", (16, 16), (200, 30, 30, 255))
        with mock.patch("depthdriver.drivers.run.run", side_effect=fake_run):
            generate(guide, {"name": "strike"}, seed=7)
        return seen[-1]

    def test_the_default_workflow_is_the_shipped_guide_redraw(self):
        with tempfile.TemporaryDirectory() as tmp:
            kw = self._call(Path(tmp))
            self.assertEqual(kw["workflow"], "guide-redraw")

    def test_a_named_workflow_and_its_settings_reach_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            kw = self._call(Path(tmp), workflow="guide-redraw-img2img",
                            settings={"denoise": 0.65})
            self.assertEqual(kw["workflow"], "guide-redraw-img2img")
            self.assertEqual(kw["settings"]["denoise"], 0.65)
            self.assertEqual(kw["settings"]["seed"], 7)


class KeysetCliFeatures(unittest.TestCase):
    """Issue #1304: the loop's features remedy (#1149) was unreachable
    from `dd keyset` — the only production entry point: its parser
    had no feature options and `cmd_keyset` never passed `features`,
    so a subject whose lines read as fallback was permanently
    blocked by a command whose own remedy text named an input it
    did not accept. The flags are `dd img`'s `--feature-*` set,
    shared with it, and what they build is what the driver expects."""

    def _parse(self, *extra, master="master.png", guide="strike=guide.png"):
        from depthdriver.cli.main import build_parser
        return build_parser().parse_args(
            ["keyset", "--game", str(MINIGAME), "--subject", "hero",
             "--step", "keys", "--master", master,
             "--guide", guide, *extra])

    def test_repeated_feature_flags_build_the_feature_the_driver_expects(self):
        from depthdriver.imaging.cli import _features
        args = self._parse("--feature-color", "200,160,120",
                           "--feature-color", "bone",
                           "--feature-name", "skin",
                           "--feature-landmark", "hip",
                           "--feature-tolerance", "3")
        self.assertEqual(_features(args),
                         [keyreg.feature("skin", ["200,160,120", "bone"],
                                         landmark="hip", tolerance=3)])

    def test_no_feature_flags_means_no_features(self):
        from depthdriver.imaging.cli import _features
        self.assertIsNone(_features(self._parse()))

    def _run_cmd_keyset(self, tmp, *extra):
        """Drive cmd_keyset with the generation seam faked: the
        redraw generator is a sentinel and generate_keyset records
        what the command handed it, returning a held set."""
        from depthdriver.cli.main import cmd_keyset
        master = Path(tmp) / "master.png"
        guide = Path(tmp) / "guide.png"
        _figure().convert("RGBA").save(master)
        _figure().convert("RGBA").save(guide)
        args = self._parse("--out", str(Path(tmp) / "out"), *extra,
                           master=str(master), guide=f"strike={guide}")
        doc = {"type": "figure", "sections": {"keys": {"data": {}}}}
        captured = {}

        def fake_generate_keyset(poses, **kw):
            captured.update(kw)
            return {"ok": True, "message": "the set held", "problems": [],
                    "band": 3.0, "master": {}, "poses": poses,
                    "keys": [_figure().convert("RGBA") for _ in poses],
                    "landmarks": [], "notProven": [], "checkpoint": None,
                    "set_check": {"ok": True}}

        with mock.patch("depthdriver.cli.main.Store") as store, \
                mock.patch.object(keyset, "guide_redraw_generator",
                                  return_value=object()), \
                mock.patch.object(keyset, "generate_keyset",
                                  side_effect=fake_generate_keyset):
            store.return_value.load.return_value = doc
            code = cmd_keyset(args)
        return code, captured, Path(tmp) / "out"

    def test_cmd_keyset_passes_supplied_features_to_the_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, captured, out = self._run_cmd_keyset(
                tmp, "--feature-color", "200,160,120",
                "--feature-color", "bone", "--feature-name", "skin",
                "--feature-landmark", "hip", "--feature-tolerance", "3")
            self.assertTrue((out / "keyset-report.json").is_file())
        self.assertEqual(code, 0)
        self.assertEqual(captured["features"],
                         [keyreg.feature("skin", ["200,160,120", "bone"],
                                         landmark="hip", tolerance=3)])
        # Issue #1227: the command hands the loop its output folder
        # as the checkpoint, so a resubmission of the same command
        # resumes the run it interrupted.
        self.assertEqual(captured["checkpoint"], out)

    def test_cmd_keyset_without_feature_flags_passes_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, captured, _out = self._run_cmd_keyset(tmp)
        self.assertEqual(code, 0)
        self.assertIsNone(captured["features"])


def _interruption():
    """The error the comfy client's wait raises when ComfyUI
    interrupts a run: a `ComfyError` carrying the run's status
    messages, `execution_interrupted` among them — the shape
    `Client.wait` builds from the server's own answer."""
    return ComfyError('ComfyUI run failed: [["execution_interrupted", '
                      '{"prompt_id": "abc", "node_id": "7", '
                      '"node_type": "TextEncodeZImageOmni"}]]')


class InterruptionRetry(unittest.TestCase):
    """Issue #1227, the retry half: a generation call the service
    interrupts is retried — bounded, with backoff — before the
    attempt is scored as failed. The production run that filed the
    issue died 13 seconds into a 40–50 minute run on exactly this
    error and was resubmitted by hand from zero."""

    def test_an_interrupted_call_is_retried_within_the_attempt(self):
        calls = []

        def flaky(guide, pose, seed):
            calls.append(seed)
            if len(calls) == 1:
                raise _interruption()
            return guide.copy()

        with mock.patch("time.sleep") as slept:
            res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                         generate=flaky, seed=3)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(len(calls), 2)        # the call, plus one retry
        self.assertEqual(calls[0], calls[1])   # the retry is of the call: same seed
        pose = res["poses"][0]
        self.assertEqual(len(pose["attempts"]), 1)   # no extra scored attempt
        self.assertEqual(pose["attempts"][0]["interruptions"], 1)
        self.assertEqual([c.args[0] for c in slept.call_args_list],
                         [keyset.DEFAULT_RETRY_BACKOFF])

    def test_the_backoff_doubles_per_retry(self):
        calls = []

        def twice(guide, pose, seed):
            calls.append(seed)
            if len(calls) <= 2:
                raise _interruption()
            return guide.copy()

        with mock.patch("time.sleep") as slept:
            res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                         generate=twice, seed=3)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual([c.args[0] for c in slept.call_args_list],
                         [keyset.DEFAULT_RETRY_BACKOFF,
                          2 * keyset.DEFAULT_RETRY_BACKOFF])
        self.assertEqual(res["poses"][0]["attempts"][0]["interruptions"], 2)

    def test_a_spent_retry_scores_the_attempt_and_the_next_attempt_runs(self):
        calls = []

        def dead_first_attempt(guide, pose, seed):
            calls.append(seed)
            if seed == 3:   # attempt 1's seed: the service stays down for it
                raise _interruption()
            return guide.copy()

        with mock.patch("time.sleep"):
            res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                         generate=dead_first_attempt, seed=3)
        self.assertTrue(res["ok"], res["message"])
        pose = res["poses"][0]
        self.assertEqual(len(pose["attempts"]), 2)
        first = pose["attempts"][0]
        self.assertEqual(first["interruptions"], keyset.DEFAULT_GEN_RETRIES + 1)
        self.assertIn("execution_interrupted", " ".join(first["problems"]))
        self.assertIsNone(first["landmarks"])
        self.assertEqual(pose["kept_seed"], calls[-1])

    def test_a_pose_no_attempt_could_draw_ends_the_run_named(self):
        def always_dead(guide, pose, seed):
            raise _interruption()

        with mock.patch("time.sleep"), self.assertRaises(ValueError) as caught:
            keyset.generate_keyset(_poses(_figure(), _figure()), master=_figure(),
                                   generate=always_dead, seed=3)
        text = str(caught.exception)
        self.assertIn("execution_interrupted", text)
        self.assertIn("'pose 1'", text)
        self.assertIn("'pose 2'", text)

    def test_the_sleep_clock_is_injectable(self):
        # The backoff's clock is a parameter so callers (and the
        # suite) never wait on a real backoff: a recording fake
        # stands in for time.sleep and sees the exact delay.
        calls, sleeps = [], []

        def flaky(guide, pose, seed):
            calls.append(seed)
            if len(calls) == 1:
                raise _interruption()
            return guide.copy()

        res = keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                     generate=flaky, seed=3, retry_backoff=0.25,
                                     sleep=sleeps.append)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(sleeps, [0.25])

    def test_a_cancel_is_never_retried(self):
        calls = []

        def cancelling(guide, pose, seed):
            calls.append(seed)
            raise ComfyCancelled("Cancelled")

        with mock.patch("time.sleep"), self.assertRaises(ComfyCancelled):
            keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                   generate=cancelling, seed=3)
        self.assertEqual(len(calls), 1)

    def test_an_ordinary_run_failure_is_not_retried(self):
        calls = []

        def failing(guide, pose, seed):
            calls.append(seed)
            raise ComfyError('ComfyUI run failed: [["execution_error", {}]]')

        with mock.patch("time.sleep"), self.assertRaises(ComfyError):
            keyset.generate_keyset(_poses(_figure()), master=_figure(),
                                   generate=failing, seed=3)
        self.assertEqual(len(calls), 1)


class CheckpointResume(unittest.TestCase):
    """Issue #1227, the resume half: kept poses persist with their
    verdicts in the run's output folder, and a resumed run skips
    them — a resubmission is a continuation, not a restart. A
    checkpoint that does not validate is named and ignored, never
    silently trusted."""

    def test_a_resumed_run_regenerates_nothing_and_reports_every_pose(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure(), _figure())
            first = keyset.generate_keyset(poses, master=_figure(),
                                           generate=_echo, seed=7,
                                           checkpoint=folder)
            self.assertTrue(first["ok"], first["message"])
            self.assertEqual(first["checkpoint"]["resumed"], [])
            self.assertTrue((folder / "pose 1.png").is_file())
            self.assertTrue((folder / keyset.CHECKPOINT_NAME).is_file())

            calls = []

            def counting_bad(guide, pose, seed):
                calls.append(pose["name"])
                return _figure(BAD_H)   # would fail the gate if ever drawn

            second = keyset.generate_keyset(poses, master=_figure(),
                                            generate=counting_bad, seed=7,
                                            checkpoint=folder)
            self.assertEqual(calls, [])   # nothing was regenerated
            self.assertTrue(second["ok"], second["message"])
            self.assertEqual(second["checkpoint"]["resumed"],
                             ["pose 1", "pose 2"])
            self.assertEqual([p["kept_seed"] for p in second["poses"]],
                             [p["kept_seed"] for p in first["poses"]])
            self.assertEqual([p["attempts"] for p in second["poses"]],
                             [p["attempts"] for p in first["poses"]])
            self.assertEqual(len(second["keys"]), 2)

    def test_a_run_that_dies_mid_set_resumes_where_it_stopped(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure(), _figure())

            def dying(guide, pose, seed):
                if pose["name"] == "pose 2":
                    raise ComfyError("ComfyUI is not answering at http://host")
                return guide.copy()

            with self.assertRaises(ComfyError):
                keyset.generate_keyset(poses, master=_figure(), generate=dying,
                                       seed=7, checkpoint=folder)

            calls = []

            def healthy(guide, pose, seed):
                calls.append(pose["name"])
                return guide.copy()

            res = keyset.generate_keyset(poses, master=_figure(),
                                         generate=healthy, seed=7,
                                         checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(calls, ["pose 2"])   # pose 1 was not regenerated
            self.assertEqual(res["checkpoint"]["resumed"], ["pose 1"])
            self.assertEqual([p["name"] for p in res["poses"]],
                             ["pose 1", "pose 2"])

    def test_an_undrawn_pose_leaves_a_checkpoint_the_resume_completes(self):
        # The two halves together: pose 2's service stays down past
        # the retry bound, the run refuses naming it, and the
        # resubmission — service back — completes the set standing
        # on pose 1's checkpoint.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure(), _figure())

            def down_for_two(guide, pose, seed):
                if pose["name"] == "pose 2":
                    raise _interruption()
                return guide.copy()

            with self.assertRaises(ValueError) as caught:
                keyset.generate_keyset(poses, master=_figure(),
                                       generate=down_for_two, seed=7,
                                       sleep=lambda seconds: None,
                                       checkpoint=folder)
            self.assertIn("'pose 2'", str(caught.exception))

            calls = []

            def healthy(guide, pose, seed):
                calls.append(pose["name"])
                return guide.copy()

            res = keyset.generate_keyset(poses, master=_figure(),
                                         generate=healthy, seed=7,
                                         checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(calls, ["pose 2"])
            self.assertEqual(res["checkpoint"]["resumed"], ["pose 1"])

    def test_a_different_seed_ignores_the_checkpoint_and_names_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure())
            keyset.generate_keyset(poses, master=_figure(), generate=_echo,
                                   seed=7, checkpoint=folder)
            calls = []

            def counting(guide, pose, seed):
                calls.append(seed)
                return guide.copy()

            res = keyset.generate_keyset(poses, master=_figure(),
                                         generate=counting, seed=8,
                                         checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(len(calls), 1)   # regenerated, not carried
            self.assertEqual(res["checkpoint"]["resumed"], [])
            ignored = res["checkpoint"]["ignored"]
            self.assertEqual(len(ignored), 1)
            self.assertIn("different run", ignored[0]["why"])
            self.assertIn("seed", ignored[0]["why"])

    def test_a_different_master_ignores_the_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure())
            keyset.generate_keyset(poses, master=_figure(), generate=_echo,
                                   seed=7, checkpoint=folder)
            res = keyset.generate_keyset(poses, master=_figure(BAD_H),
                                         generate=_echo, seed=7,
                                         checkpoint=folder)
            self.assertEqual(res["checkpoint"]["resumed"], [])
            self.assertIn("master skeleton",
                          res["checkpoint"]["ignored"][0]["why"])

    def test_a_corrupt_manifest_is_named_and_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure())
            keyset.generate_keyset(poses, master=_figure(), generate=_echo,
                                   seed=7, checkpoint=folder)
            (folder / keyset.CHECKPOINT_NAME).write_text("{not json")
            calls = []

            def counting(guide, pose, seed):
                calls.append(seed)
                return guide.copy()

            res = keyset.generate_keyset(poses, master=_figure(),
                                         generate=counting, seed=7,
                                         checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(res["checkpoint"]["resumed"], [])
            self.assertIn("could not be read",
                          res["checkpoint"]["ignored"][0]["why"])

    def test_a_missing_kept_key_is_named_and_regenerated(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure(), _figure())
            keyset.generate_keyset(poses, master=_figure(), generate=_echo,
                                   seed=7, checkpoint=folder)
            (folder / "pose 2.png").unlink()
            calls = []

            def counting(guide, pose, seed):
                calls.append(pose["name"])
                return guide.copy()

            res = keyset.generate_keyset(poses, master=_figure(),
                                         generate=counting, seed=7,
                                         checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(calls, ["pose 2"])
            self.assertEqual(res["checkpoint"]["resumed"], ["pose 1"])
            ignored = res["checkpoint"]["ignored"]
            self.assertEqual(len(ignored), 1)
            self.assertEqual(ignored[0]["pose"], "pose 2")
            self.assertIn("could not be read back", ignored[0]["why"])


class Composition(unittest.TestCase):
    """Issue #1698: the composition entry. A prior pass's drawing
    fed back through `generate_keyset` is registered onto the
    master skeleton before the sampler sees it — displaced by the
    warp, which is how the #1308 Phase 2 two-pass measurement
    spent pass 1's adherence (0/24 pass-2 attempts guide-true).
    `compose_keyset` enters the same loop below the conditioning
    step: the drawing is its own conditioned guide, unwarped, and
    everything below the seam — measurement, the master gate, the
    checkpoint discipline — is the loop both entries share."""

    def test_the_prior_drawing_reaches_the_generator_unwarped(self):
        # The drawing stands off the master (shorter, different leg
        # share) — exactly what the warp would move. Through the
        # composition entry the generator is handed the drawing
        # itself, byte for byte, and the loop names the deviation
        # instead of warping it into agreement first.
        master = _figure()
        prior = _figure(BAD_H, leg_share=0.50)
        seen = []

        def gen(guide, pose, seed):
            seen.append(guide.copy())
            return guide.copy()

        res = keyset.compose_keyset(_poses(prior), master=master,
                                    generate=gen, seed=5)
        as_fed = prior.convert("RGBA")
        self.assertEqual(seen[0].tobytes(), as_fed.tobytes())
        self.assertEqual(res["guides"][0].tobytes(), as_fed.tobytes())
        # The in-loop guide read is against the prior drawing
        # itself: the echo agrees with it completely.
        attempt = res["poses"][0]["attempts"][0]
        self.assertEqual(attempt["iou"], 1.0)
        self.assertTrue(attempt["guide_ok"])
        # And the master still gates: the drawing's own proportions
        # are named, not corrected away.
        self.assertFalse(res["ok"])
        self.assertIn("share of the frame", res["message"])
        self.assertIn("no registration", res["checked"][0])

    def test_the_same_drawing_through_the_plain_entry_is_warped(self):
        # The contrast that names the seam: one drawing, two
        # entries. The plain entry's conditioned guide lands on the
        # master's landmarks; the composition entry's guide is the
        # drawing where it stood.
        master = _figure()
        prior = _figure(BAD_H, leg_share=0.50)
        mrow = keyreg.landmarks(master)
        plain = keyset.generate_keyset(_poses(prior), master=master,
                                       generate=_echo, seed=5)
        prow = keyreg.landmarks(plain["guides"][0])
        self.assertEqual(prow["crown"], mrow["crown"])
        self.assertEqual(prow["sole"], mrow["sole"])
        self.assertEqual(prow["height_px"], mrow["height_px"])
        self.assertIn("registered onto the master skeleton",
                      plain["checked"][0])
        comp = keyset.compose_keyset(_poses(prior), master=master,
                                     generate=_echo, seed=5)
        crow = keyreg.landmarks(comp["guides"][0])
        self.assertNotEqual(crow["height_px"], mrow["height_px"])

    def test_kept_keys_of_a_plain_run_compose_clean(self):
        # The denominated use: pass 1's kept keys, fed back as the
        # poses' guides, hold the set — the composed graph
        # assembles, every drawing is measured against the prior
        # drawing and the master, and the proportion gate passes on
        # keys that already stand on the skeleton.
        master = _figure()
        first = keyset.generate_keyset(_poses(_figure(), _figure()),
                                       master=master, generate=_echo,
                                       seed=7)
        self.assertTrue(first["ok"], first["message"])
        poses = [{"name": p["name"], "guide": k}
                 for p, k in zip(first["poses"], first["keys"])]
        res = keyset.compose_keyset(poses, master=master,
                                    generate=_echo, seed=11)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(res["set_check"]["ok"], True)
        self.assertEqual([p["attempts"][0]["seed"] for p in res["poses"]],
                         [11, 10011])
        for pose in res["poses"]:
            self.assertEqual(pose["attempts"][0]["iou"], 1.0)
            self.assertTrue(pose["ok"])

    def test_the_pairing_shape_the_measurement_drives(self):
        # The Phase 2 driver's call shape: one attempt, the pass-1
        # attempt's own seed as the run seed, the pose's prompt
        # words riding the pose dict untouched.
        master = _figure()
        prior = _figure()
        seen = []

        def gen(guide, pose, seed):
            seen.append((pose.get("prompt"), seed))
            return guide.copy()

        poses = [{"name": "walk-P4", "guide": prior, "prompt": "walking"}]
        res = keyset.compose_keyset(poses, master=master, generate=gen,
                                    attempts=1, seed=78211)
        self.assertTrue(res["ok"], res["message"])
        self.assertEqual(seen, [("walking", 78211)])
        self.assertEqual(res["poses"][0]["kept_seed"], 78211)

    def test_a_plain_checkpoint_is_not_carried_by_a_composition(self):
        # The entries' conditioning differs by construction, so a
        # generation's checkpoint is a different run to a
        # composition even when every other fact matches: it is
        # named and ignored, and the pose is generated.
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure())
            first = keyset.generate_keyset(poses, master=_figure(),
                                           generate=_echo, seed=7,
                                           checkpoint=folder)
            self.assertTrue(first["ok"], first["message"])
            calls = []

            def counting(guide, pose, seed):
                calls.append(pose["name"])
                return guide.copy()

            res = keyset.compose_keyset(poses, master=_figure(),
                                        generate=counting, seed=7,
                                        checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(calls, ["pose 1"])
            self.assertEqual(res["checkpoint"]["resumed"], [])
            ignored = res["checkpoint"]["ignored"]
            self.assertEqual(len(ignored), 1)
            self.assertIn("the entry point differs", ignored[0]["why"])

    def test_a_composition_checkpoint_resumes_for_a_composition(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            poses = _poses(_figure())
            first = keyset.compose_keyset(poses, master=_figure(),
                                          generate=_echo, seed=7,
                                          checkpoint=folder)
            self.assertTrue(first["ok"], first["message"])
            calls = []

            def counting(guide, pose, seed):
                calls.append(pose["name"])
                return guide.copy()

            res = keyset.compose_keyset(poses, master=_figure(),
                                        generate=counting, seed=7,
                                        checkpoint=folder)
            self.assertTrue(res["ok"], res["message"])
            self.assertEqual(calls, [])
            self.assertEqual(res["checkpoint"]["resumed"], ["pose 1"])
            self.assertEqual([p["attempts"] for p in res["poses"]],
                             [p["attempts"] for p in first["poses"]])


if __name__ == "__main__":
    unittest.main()
