"""Skeleton registration and proportion stability (issue #1092): every
check proven on a planted defect and on a clean set — a check that has
never been seen failing on a defect it names is unproven. The fixtures
are drawn figures whose heights and segment lengths move under the
test's control, plus the landmark table of a real production key set
whose instability was measured and published as this work's evidence
(RegISTRATION-EVIDENCE, Timelapse, 2026-12-11): eight keys of one
character, transcribed as numbers with neutral labels."""
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import keyreg

BG = (24, 18, 32)
SKIN = (200, 160, 120)
COAT = (90, 40, 110)
DARK = (50, 50, 60)


def _figure(height=380, leg_share=0.40, size=720):
    """A standing figure on a plain ground, standing on a fixed sole
    line: skin head, coat torso, dark legs. `height` and `leg_share`
    plant the proportion defects."""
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


def _varying():
    """The Video B family: one character whose figure runs 51-55% of
    the frame from key to key."""
    return [_figure(370), _figure(380), _figure(395)]


def _stable():
    return [_figure(380), _figure(382), _figure(379)]


class Landmarks(unittest.TestCase):
    def test_crown_and_sole_are_read_exactly(self):
        row = keyreg.landmarks(_figure(380))
        self.assertEqual(row["sole"], 660)
        self.assertEqual(row["crown"], 660 - 380)
        self.assertEqual(row["height_px"], 381)
        self.assertAlmostEqual(row["height_share"], 381 / 720, places=3)

    def test_segment_shares_describe_the_drawing(self):
        row = keyreg.landmarks(_figure(380, leg_share=0.40))
        self.assertAlmostEqual(row["leg_share"], 0.40, delta=0.03)
        self.assertAlmostEqual(row["head_share"], 0.19, delta=0.04)
        self.assertAlmostEqual(row["head_share"] + row["torso_share"] + row["leg_share"],
                               1.0, places=2)

    def test_no_figure_is_none(self):
        self.assertIsNone(keyreg.landmarks(Image.new("RGB", (64, 64), BG)))


class SpreadGate(unittest.TestCase):
    def test_the_51_to_55_family_fails_with_numbers(self):
        res = keyreg.check_proportions(_varying())
        self.assertFalse(res["ok"])
        text = " ".join(res["problems"])
        self.assertIn("51.5%", text)
        self.assertIn("55.0%", text)
        self.assertIn("as generated", text)
        self.assertGreater(res["measurements"]["spreads"]["height_share"],
                           keyreg.PROPORTION_MAX_SPREAD)

    def test_a_stable_set_passes(self):
        res = keyreg.check_proportions(_stable())
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["residuals"]["max_share"], 0.0)

    def test_segment_drift_fails_even_at_one_height(self):
        keys = [_figure(380, 0.40), _figure(380, 0.40), _figure(380, 0.50)]
        res = keyreg.check_proportions(keys)
        self.assertFalse(res["ok"])
        self.assertTrue(any("hip-to-sole" in p for p in res["problems"]), res["problems"])

    def test_an_empty_key_is_a_problem_not_a_crash(self):
        keys = [_figure(), Image.new("RGB", (720, 720), BG)]
        res = keyreg.check_proportions(keys)
        self.assertFalse(res["ok"])
        self.assertTrue(any("shows no figure" in p for p in res["problems"]))

    def test_mismatched_sizes_are_refused(self):
        with self.assertRaises(ValueError):
            keyreg.check_proportions([_figure(), Image.new("RGB", (64, 64), BG)])


class Registration(unittest.TestCase):
    def test_registered_keys_land_on_the_masters_landmarks(self):
        out, report = keyreg.register_keys(_varying())
        master = report["master"]
        for entry in report["keys"]:
            after = entry["after"]
            self.assertEqual(after["crown"], master["crown"])
            self.assertEqual(after["sole"], master["sole"])
            self.assertEqual(after["height_px"], master["height_px"])
        self.assertFalse(report["proportions_before"]["ok"])
        self.assertTrue(report["proportions_after"]["ok"],
                        report["proportions_after"]["problems"])

    def test_the_master_may_be_a_landmark_dict(self):
        out, report = keyreg.register_keys(
            [_figure(370), _figure(395)],
            master={"crown": 290, "shoulder": 367, "hip": 512, "sole": 660})
        for entry in report["keys"]:
            self.assertEqual(entry["after"]["crown"], 290)
            self.assertEqual(entry["after"]["sole"], 660)

    def test_a_key_with_no_figure_is_refused_in_plain_words(self):
        with self.assertRaises(ValueError):
            keyreg.register_keys([_figure(), Image.new("RGB", (720, 720), BG)])


# The evidence set: eight keys of one production character, measured by
# the production's own instrument and published as this work's design
# input. Rows are staged on the film's 720px frame with soles pinned
# at y=660 (the staging's own anchor); segments are (head, torso, leg)
# in px. The master is key 3.
_EVIDENCE_BEFORE = [(114, 192, 64), (114, 198, 58), (119, 187, 89), (114, 198, 58),
                    (114, 187, 69), (114, 198, 58), (114, 198, 58), (114, 198, 58)]
_EVIDENCE_HEIGHTS = [370, 370, 395, 370, 370, 370, 370, 370]
_EVIDENCE_AFTER = [(119, 189, 87), (119, 195, 81), (119, 187, 89), (119, 202, 74),
                   (119, 214, 62), (119, 202, 74), (119, 202, 74), (119, 195, 81)]


def _staged_row(index, segments, height):
    crown = 660 - height + 1
    return keyreg.row(index, crown, crown + segments[0],
                      crown + segments[0] + segments[1], 660, 720)


class EvidenceSet(unittest.TestCase):
    """The gate over the published table: the raw set must fail on its
    spread (25px of height, legs 58-89px), and — the finding the check
    was redesigned for — the warped set must still fail on its
    post-registration hip residual (+27px on key 5) rather than being
    certified by its own anchors."""

    def _check(self):
        before = [_staged_row(i, s, h)
                  for i, (s, h) in enumerate(zip(_EVIDENCE_BEFORE, _EVIDENCE_HEIGHTS))]
        after = [_staged_row(i, s, 395) for i, s in enumerate(_EVIDENCE_AFTER)]
        master = _staged_row(2, _EVIDENCE_BEFORE[2], 395)
        return keyreg.check_tables(before, after, master)

    def test_the_raw_set_fails_on_its_spread(self):
        res = self._check()
        self.assertFalse(res["ok"])
        spreads = res["measurements"]["spreads"]
        # 25px of height over the 720 frame: 51.4% to 54.9%.
        self.assertAlmostEqual(spreads["height_share"], 0.0347, places=3)
        # Legs 58-89px: 15.7% to 22.5% of each key's own height.
        self.assertGreater(spreads["leg_share"], 0.06)
        # The head holds: its share spreads under a point.
        self.assertLess(spreads["head_share"], 0.01)

    def test_the_warped_set_still_fails_on_its_hip_residual(self):
        res = self._check()
        text = " ".join(res["problems"])
        self.assertIn("after registration, the hip line", text)
        self.assertIn("key 5 +27px", text)
        per_key = {e["index"]: e for e in res["measurements"]["residuals"]["per_key"]}
        self.assertEqual(per_key[4]["hip"], 27)
        self.assertEqual(per_key[2]["hip"], 0)  # the master registers to itself
        self.assertGreater(res["measurements"]["residuals"]["max_share"],
                           keyreg.PROPORTION_MAX_SPREAD)


def _robe(pinch=True, skin=True, height=380, size=720):
    """A column figure — the shape the silhouette reader could not
    read (issue #1105): a face band on a uniform coat column. No neck
    pinch, no leg transition; optionally a planted waist narrowing.
    The chin sits at crown + 70, the pinch at crown + 250."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    sole = size - 60
    crown = sole - height
    cx = size // 2
    d.rectangle([cx - 90, crown, cx + 90, sole], fill=COAT)
    if skin:
        d.rectangle([cx - 30, crown, cx + 30, crown + 70], fill=SKIN)
    if pinch:
        for x0, x1 in ((cx - 90, cx - 51), (cx + 51, cx + 90)):
            d.rectangle([x0, crown + 250, x1, crown + 257], fill=BG)
    return im


def _robe_arm(side="left"):
    """The pinch robe with one arm extended sideways at the waist's
    own rows: a bar of coat running out of the column across the
    pinch rows, on the named side. The arm is not part of the torso
    band the pinch reads — the question issue #1707 asks is whether
    the band's edges agree that it isn't."""
    im = _robe()
    d = ImageDraw.Draw(im)
    sole = 720 - 60
    crown = sole - 380
    cx = 720 // 2
    if side == "left":
        d.rectangle([cx - 230, crown + 244, cx - 91, crown + 264], fill=COAT)
    else:
        d.rectangle([cx + 91, crown + 244, cx + 230, crown + 264], fill=COAT)
    return im


class FeatureLandmarks(unittest.TestCase):
    """Issue #1105: landmarks read from caller-supplied features, and
    every fallible line labelled with how it was read."""

    def test_the_chin_is_the_skin_bands_lower_edge(self):
        row = keyreg.landmarks(_robe(), [keyreg.feature("skin", [SKIN])])
        self.assertEqual(row["shoulder"], row["crown"] + 70)
        self.assertEqual(row["shoulder_src"], "feature:skin")

    def test_the_waist_pinch_reads_the_hip(self):
        row = keyreg.landmarks(_robe())
        self.assertEqual(row["hip_src"], "profile-pinch")
        self.assertAlmostEqual(row["hip"], row["crown"] + 250, delta=6)

    def test_a_left_extended_arm_cannot_hold_the_pinch_up(self):
        # Issue #1707: the pinch band's left edge was the
        # silhouette's global leftmost pixel, so an arm extended
        # to the left set the edge and its pixels were summed into
        # the pinch widths — the pinch read as no narrower than the
        # torso and the hip fell back. The band is the shoulder
        # rows' extent on BOTH sides, so the arm is outside it.
        row = keyreg.landmarks(_robe_arm("left"))
        self.assertEqual(row["hip_src"], "profile-pinch")
        self.assertAlmostEqual(row["hip"], row["crown"] + 250, delta=6)

    def test_a_right_extended_arm_cannot_hold_the_pinch_up(self):
        # The control the old code already passed: the right edge
        # always came from the shoulder rows.
        row = keyreg.landmarks(_robe_arm("right"))
        self.assertEqual(row["hip_src"], "profile-pinch")
        self.assertAlmostEqual(row["hip"], row["crown"] + 250, delta=6)

    def test_a_column_with_nothing_to_read_falls_back_and_says_so(self):
        row = keyreg.landmarks(_robe(pinch=False))
        self.assertEqual(row["hip_src"], "fallback")
        self.assertEqual(row["hip"],
                         row["crown"] + round(keyreg.HIP_FALLBACK_SHARE * row["height_px"]))

    def test_the_report_names_fallback_landmarks(self):
        res = keyreg.proportions_report([_robe(pinch=False), _robe(pinch=False)])
        self.assertTrue(any("hip" in f for f in res["fallbacks"]), res["fallbacks"])
        self.assertIn("fallback estimate", res["message"])

    def test_the_report_is_quiet_when_every_line_is_measured(self):
        res = keyreg.proportions_report(
            [_robe(), _robe()], features=[keyreg.feature("skin", [SKIN])])
        self.assertEqual(res["fallbacks"], [])
        self.assertNotIn("fallback estimate", res["message"])
        self.assertEqual(res["keys"][0]["shoulder_src"], "feature:skin")

    def test_a_feature_with_too_little_in_the_zone_is_not_a_reading(self):
        row = keyreg.landmarks(_robe(skin=False),
                               [keyreg.feature("skin", [SKIN])])
        self.assertNotEqual(row["shoulder_src"], "feature:skin")

    def test_feature_definitions_are_validated(self):
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [SKIN], landmark="elbow")
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [(1, 2)])
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [])


DRIFTED_SKIN = (216, 178, 138)   # SKIN drifted the way a generated
# drawing drifts it: 16–18 steps per channel from the measured tone —
# far outside a ±3 tolerance, still plainly the same tan.


def _robe_tone(tone, pinch=True):
    """The #1105 robe with its face band in a caller-chosen tone (or
    no band at all): the chin sits at crown + 70."""
    im = Image.new("RGB", (720, 720), BG)
    d = ImageDraw.Draw(im)
    sole = 720 - 60
    crown = sole - 380
    cx = 720 // 2
    d.rectangle([cx - 90, crown, cx + 90, sole], fill=COAT)
    if tone is not None:
        d.rectangle([cx - 30, crown, cx + 30, crown + 70], fill=tone)
    if pinch:
        for x0, x1 in ((cx - 90, cx - 51), (cx + 51, cx + 90)):
            d.rectangle([x0, crown + 250, x1, crown + 257], fill=BG)
    return im


class ClassAndWindowFeatures(unittest.TestCase):
    """Issue #1149: a feature's colours may be a colour class or an
    HSV window, not only exact tones. The Video B remake's final
    pass supplied the master's measured skin tones at tolerance 3
    and no feature-route read fired on any generated key — the
    drawings do not carry the master's exact tones. A class window
    is what still catches them."""

    def test_a_bare_tone_feature_reads_a_drifted_drawing(self):
        # Issue #1194 supersedes this test's #1149 form ("an exact
        # tone feature MISSES a drifted drawing"): a bare tone now
        # derives its drift-tolerant window in feature() itself, so
        # the same declaration that read only the master reads the
        # drifted drawing too — that transfer is the issue's whole
        # ask. The class and window forms below are unchanged.
        row = keyreg.landmarks(
            _robe_tone(DRIFTED_SKIN),
            [keyreg.feature("skin", [SKIN], tolerance=3)])
        self.assertEqual(row["shoulder_src"], "feature:skin")
        self.assertEqual(row["shoulder"], row["crown"] + 70)

    def test_a_class_feature_reads_the_drifted_drawing(self):
        row = keyreg.landmarks(
            _robe_tone(DRIFTED_SKIN),
            [keyreg.feature("skin", ["tan"], tolerance=3)])
        self.assertEqual(row["shoulder_src"], "feature:skin")
        self.assertEqual(row["shoulder"], row["crown"] + 70)

    def test_a_window_feature_reads_the_drifted_drawing(self):
        window = {"hue": [15, 55], "sat": [0.2, 0.8], "val": [0.3, 0.95]}
        row = keyreg.landmarks(
            _robe_tone(DRIFTED_SKIN),
            [keyreg.feature("skin", [window], tolerance=3)])
        self.assertEqual(row["shoulder_src"], "feature:skin")
        self.assertEqual(row["shoulder"], row["crown"] + 70)

    def test_a_tone_carrying_a_class_matches_either(self):
        feat = keyreg.feature("skin", [{"rgb": SKIN, "class": "tan"}],
                              tolerance=3)
        # The declaration is stored as what it matches by: the tone
        # and the class, either one sufficient.
        self.assertEqual(feat["colors"], [SKIN, "tan"])
        for robe in (_robe_tone(SKIN), _robe_tone(DRIFTED_SKIN)):
            row = keyreg.landmarks(robe, [feat])
            self.assertEqual(row["shoulder_src"], "feature:skin")
            self.assertEqual(row["shoulder"], row["crown"] + 70)

    def test_a_class_feature_with_too_little_in_the_zone_is_not_a_reading(self):
        row = keyreg.landmarks(
            _robe_tone(None), [keyreg.feature("skin", ["tan"])])
        self.assertNotEqual(row["shoulder_src"], "feature:skin")

    def test_the_report_reads_a_drifted_set_by_its_class_feature(self):
        res = keyreg.proportions_report(
            [_robe_tone(DRIFTED_SKIN), _robe_tone(DRIFTED_SKIN)],
            features=[keyreg.feature("skin", ["tan"], tolerance=3)])
        self.assertEqual(res["keys"][0]["shoulder_src"], "feature:skin")
        self.assertEqual(res["keys"][1]["shoulder_src"], "feature:skin")
        exact = keyreg.proportions_report(
            [_robe_tone(DRIFTED_SKIN), _robe_tone(DRIFTED_SKIN)],
            features=[keyreg.feature("skin", [SKIN], tolerance=3)])
        # Under #1149 this tone-only report read nothing — the
        # definitions did not transfer. Under #1194 the bare tone's
        # derived window reads the drifted set on the same route.
        self.assertEqual(exact["keys"][0]["shoulder_src"], "feature:skin")
        self.assertEqual(exact["keys"][1]["shoulder_src"], "feature:skin")

    def test_class_and_window_definitions_are_validated(self):
        with self.assertRaises(ValueError):
            keyreg.feature("skin", ["beige-ish"])
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [{"hue": [400, 500]}])
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [{"sat": [0.5, 0.2]}])
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [{"rgb": (1, 2), "class": "tan"}])
        with self.assertRaises(ValueError):
            keyreg.feature("skin", [{"class": "tan", "bogus": 1}])


def _robe_scatter(band=True, trailing=True):
    """The robe with a scatter of skin-tone pixels trailing below
    the chin: a 3-px dotted column running down the coat inside the
    head zone — more matching pixels in total than a reading needs,
    never a mass in any row."""
    im = Image.new("RGB", (720, 720), BG)
    d = ImageDraw.Draw(im)
    sole = 720 - 60
    crown = sole - 380
    cx = 720 // 2
    d.rectangle([cx - 90, crown, cx + 90, sole], fill=COAT)
    if band:
        d.rectangle([cx - 30, crown, cx + 30, crown + 70], fill=SKIN)
    if trailing:
        for y in range(crown + 90, crown + 160, 2):
            d.rectangle([cx - 1, y, cx + 1, y], fill=SKIN)
    return im


class DerivedToneWindows(unittest.TestCase):
    """Issue #1194: a feature declared as measured tones derives
    the drift-tolerant form itself. The proof run's configuration —
    exact tones at tolerance 3, measured from the master's plate —
    fired on the master and on no generated drawing, so every
    feature line was unmeasured and every pose failed as
    unmeasurable. The matcher now derives an HSV window centred on
    each bare tone, with published spreads, so one definition reads
    master and drawings on a single basis; and a band edge is the
    extreme row of a mass, so drift scatter cannot mint one."""

    def test_a_bare_tone_derives_its_window(self):
        feat = keyreg.feature("skin", [SKIN], tolerance=3)
        windows = [c for c in feat["colors"] if isinstance(c, dict)]
        self.assertEqual(len(windows), 1)
        win = windows[0]
        self.assertAlmostEqual(win["sat"][0], 0.40 - keyreg.FEATURE_DERIVED_SAT_SPREAD,
                               delta=0.02)
        self.assertAlmostEqual(win["sat"][1], 0.40 + keyreg.FEATURE_DERIVED_SAT_SPREAD,
                               delta=0.02)
        self.assertEqual(win["val"][1], 1.0)
        self.assertEqual(len(win["hue"]), 1)
        lo, hi = win["hue"][0]
        self.assertAlmostEqual(hi - lo, 2 * keyreg.FEATURE_DERIVED_HUE_SPREAD,
                               delta=1.0)
        self.assertEqual(len(feat["derived"]), 1)
        self.assertIn("(200, 160, 120)", feat["derived"][0])

    def test_a_pale_tone_derives_no_hue_range(self):
        # The record's skin tone: saturation 0.16, under the pale
        # threshold — its character is its brightness, so the
        # derived window binds sat/val only, like the marker gate's
        # pale classes.
        feat = keyreg.feature("skin", [(252, 246, 212)], tolerance=3)
        win = next(c for c in feat["colors"] if isinstance(c, dict))
        self.assertNotIn("hue", win)
        self.assertIn("any hue", feat["derived"][0])

    def test_an_explicit_class_or_window_wins_over_derivation(self):
        by_class = keyreg.feature("skin", [{"rgb": SKIN, "class": "tan"}],
                                  tolerance=3)
        self.assertEqual(by_class["colors"], [SKIN, "tan"])
        self.assertEqual(by_class["derived"], [])
        window = {"hue": [15, 55], "sat": [0.2, 0.8], "val": [0.3, 0.95]}
        by_window = keyreg.feature("skin", [{"rgb": SKIN, "window": window}],
                                   tolerance=3)
        self.assertEqual(by_window["derived"], [])
        # Only the caller's own window rides in the definition —
        # stored normalized, but the one dict present.
        self.assertEqual(
            len([c for c in by_window["colors"] if isinstance(c, dict)]), 1)

    def test_scatter_below_the_band_is_not_an_edge(self):
        row = keyreg.landmarks(_robe_scatter(),
                               [keyreg.feature("skin", [SKIN])])
        self.assertEqual(row["shoulder_src"], "feature:skin")
        self.assertEqual(row["shoulder"], row["crown"] + 70)

    def test_scatter_alone_is_not_a_reading(self):
        row = keyreg.landmarks(_robe_scatter(band=False),
                               [keyreg.feature("skin", [SKIN])])
        self.assertNotEqual(row["shoulder_src"], "feature:skin")

    def test_the_report_publishes_the_derivation(self):
        res = keyreg.proportions_report(
            [_robe_tone(DRIFTED_SKIN), _robe_tone(DRIFTED_SKIN)],
            features=[keyreg.feature("skin", [SKIN], tolerance=3)])
        self.assertEqual(res["features"][0]["name"], "skin")
        self.assertEqual(len(res["features"][0]["derived"]), 1)
        plain = keyreg.proportions_report([_robe(), _robe()])
        self.assertNotIn("features", plain)


class ProvenanceConsistency(unittest.TestCase):
    """Issue #1134: a set gate compares a landmark line only where
    the whole set read it the same measured way. A fallback estimate
    subtracted from a measurement minted the phantom deviation that
    exhausted every pose of the key-set loop's first live run — the
    master read by the waist pinch, every drawing a fixed share."""

    def test_line_state_rules(self):
        self.assertEqual(keyreg.line_state(["profile-pinch", "profile"]),
                         ("measured", None))
        self.assertEqual(keyreg.line_state(["profile-pinch", "fallback"]),
                         ("unmeasured", "fallback"))
        self.assertEqual(keyreg.line_state(["feature:skin", "profile"]),
                         ("unmeasured", "routes"))
        self.assertEqual(keyreg.line_state([None, "profile"]),
                         ("measured", None))
        self.assertEqual(keyreg.line_state([None, None]), ("measured", None))

    def test_a_fallback_hip_in_the_set_makes_the_hip_line_unmeasured(self):
        # Key 1 is the pinch robe (hip measured), key 2 the plain
        # column (hip a fallback estimate). The hip-dependent shares
        # must not be computed at all — before this fix the plain
        # column's fixed share was subtracted from the pinch reading
        # and reported as the set's deviation.
        res = keyreg.check_proportions([_robe(), _robe(pinch=False)])
        self.assertFalse(res["ok"])
        unmeasured = res["measurements"]["unmeasured"]
        hip = [u for u in unmeasured if u["line"] == "hip"]
        self.assertTrue(hip, unmeasured)
        self.assertTrue(all(u["why"] == "fallback" for u in hip))
        self.assertEqual(res["measurements"]["spreads"]["leg_share"], None)
        self.assertEqual(res["measurements"]["spreads"]["torso_share"], None)
        self.assertEqual(res["measurements"]["spreads"]["height_share"], 0.0)
        text = " ".join(res["problems"])
        self.assertIn("the hip line is unmeasured", text)
        self.assertIn("feature colours", text)  # the remedy is named
        self.assertNotIn("hip-to-sole share of the figure's height is not stable",
                         text)
        self.assertNotIn("the hip line still does not sit", text)

    def test_mixed_measured_routes_are_unmeasured_too(self):
        # Both lines measured, but by different routes on different
        # rows: readings from different routes are not subtracted.
        before = [dict(keyreg.landmarks(_robe()), index=0),
                  dict(keyreg.landmarks(_robe()), index=1)]
        before[1]["hip_src"] = "feature:skin"
        master = dict(before[0])
        res = keyreg.check_tables(before, None, master)
        self.assertFalse(res["ok"])
        hip = [u for u in res["measurements"]["unmeasured"] if u["line"] == "hip"]
        self.assertTrue(hip, res["measurements"]["unmeasured"])
        self.assertEqual(hip[0]["why"], "routes")
        self.assertEqual(res["measurements"]["spreads"]["leg_share"], None)

    def test_the_same_measured_route_gates_numerically(self):
        res = keyreg.check_proportions([_robe(), _robe()])
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["measurements"]["unmeasured"], [])

    def test_a_deviating_measured_hip_still_fails_with_its_number(self):
        keys = [_figure(380, 0.40), _figure(380, 0.40), _figure(380, 0.50)]
        res = keyreg.check_proportions(keys)
        self.assertFalse(res["ok"])
        self.assertEqual(res["measurements"]["unmeasured"], [])
        self.assertTrue(any("hip-to-sole" in p and "spread of" in p
                            for p in res["problems"]), res["problems"])


class ReportShape(unittest.TestCase):
    def test_the_report_is_the_verify_shape(self):
        res = keyreg.proportions_report(_stable())
        self.assertTrue(res["ok"])
        self.assertFalse(res["fail"])
        self.assertEqual(len(res["keys"]), 3)
        self.assertIn("residuals", res)
        self.assertTrue(res["notProven"])
        self.assertIn("share one set of proportions", res["message"])

    def test_a_failing_report_names_both_measurements(self):
        res = keyreg.proportions_report(_varying())
        self.assertTrue(res["fail"])
        self.assertIn("as generated", res["message"])


class AnimQaWiring(unittest.TestCase):
    """The check joins anim-qa only when asked: the default verdict set
    is the set existing callers (and the smoke judge) already know."""

    def test_off_by_default(self):
        from depthdriver.imaging import animqa
        res = animqa.check_animation(_stable())
        self.assertNotIn("proportions", res["checks"])
        self.assertEqual(res["checked"], animqa.CHECKED)
        self.assertFalse(any("proportion" in c for c in res["checked"]))

    def test_on_when_asked_and_it_gates(self):
        from depthdriver.imaging import animqa
        res = animqa.check_animation(_varying(), proportions=True)
        self.assertIn("proportions", res["checks"])
        self.assertFalse(res["ok"])
        self.assertIn("51.5%", res["message"])
        self.assertTrue(any("proportion" in c for c in res["checked"]))
        self.assertTrue(any("normalised against the master" in n for n in res["notProven"]))

    def test_on_when_asked_and_a_stable_set_passes(self):
        from depthdriver.imaging import animqa
        res = animqa.check_animation(_stable(), proportions=True)
        self.assertTrue(res["ok"], res["message"])
        self.assertIn("proportions hold", res["message"])


class Surfaces(unittest.TestCase):
    """The same step and check on the dd img CLI (and with it the MCP
    img_ tools, which are built from the same registry) and as chain
    ops."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _save(self, ims, prefix):
        paths = []
        for i, im in enumerate(ims):
            p = self.dir / f"{prefix}-{i}.png"
            im.save(p)
            paths.append(str(p))
        return paths

    def test_cli_proportions_fails_a_varying_set_with_exit_1(self):
        import io
        import json
        from contextlib import redirect_stderr, redirect_stdout
        from depthdriver.cli.main import main
        paths = self._save(_varying(), "key")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["img", "proportions", *paths, "--json"])
        self.assertEqual(code, 1)
        res = json.loads(out.getvalue())
        self.assertFalse(res["ok"])
        self.assertIn("51.5%", res["message"])

    def test_cli_key_reg_writes_registered_keys_and_the_table(self):
        import io
        import json
        from contextlib import redirect_stderr, redirect_stdout
        from depthdriver.cli.main import main
        paths = self._save(_varying(), "key")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["img", "key-reg", *paths, "--out-dir", str(self.dir / "reg"), "--json"])
        self.assertEqual(code, 0)
        res = json.loads(out.getvalue())
        self.assertEqual(len(res["outputs"]), 3)
        self.assertFalse(res["proportions_before"]["ok"])
        self.assertTrue(res["proportions_after"]["ok"])
        for p in res["outputs"]:
            self.assertTrue((self.dir / "reg" / p.split("/")[-1]).exists() or
                            __import__("pathlib").Path(p).exists(), p)

    def test_ops(self):
        from depthdriver.ops import chains, core
        ops = core.builtin_ops()
        self.assertEqual(ops["proportions"].makes, "data")
        bad = chains.run_op(ops["proportions"], _varying(), core.Context(), {})
        self.assertFalse(bad.ok, bad)
        self.assertFalse(bad.data["ok"])
        self.assertIn("51.5%", bad.data["message"])
        good = chains.run_op(ops["proportions"], _stable(), core.Context(), {})
        self.assertTrue(good.ok, good)
        reg = chains.run_op(ops["key-reg"], _varying(), core.Context(), {})
        self.assertTrue(reg.ok, reg)
        self.assertEqual(len(reg.items), 3)
        self.assertEqual(reg.data["master"]["height_px"],
                         reg.data["keys"][0]["after"]["height_px"])

    def test_cli_feature_color_reads_the_chin(self):
        import io
        import json
        from contextlib import redirect_stderr, redirect_stdout
        from depthdriver.cli.main import main
        paths = self._save([_robe(), _robe()], "robe")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["img", "proportions", *paths,
                         "--feature-color", "200,160,120",
                         "--feature-name", "skin", "--json"])
        res = json.loads(out.getvalue())
        self.assertEqual(res["keys"][0]["shoulder"], res["keys"][0]["crown"] + 70)
        self.assertEqual(res["keys"][0]["shoulder_src"], "feature:skin")

    def test_ops_feature_params(self):
        from depthdriver.ops import chains, core
        ops = core.builtin_ops()
        res = chains.run_op(ops["proportions"], [_robe(), _robe()], core.Context(),
                            {"feature_colors": "200,160,120", "feature_name": "skin"})
        self.assertTrue(res.ok, res)
        self.assertEqual(res.data["keys"][0]["shoulder_src"], "feature:skin")
        self.assertEqual(res.data["keys"][0]["hip_src"], "profile-pinch")


def _edge_figure(size=720):
    """A figure on an opaque plate (RGBA, no transparency anywhere)
    whose crown touches the frame's top edge and whose sole stands
    on its bottom edge, with a neck pinch the width profile reads:
    head rows 0-150, pinch 150-180, torso 180-450, legs 450-719."""
    im = Image.new("RGBA", (size, size), BG + (255,))
    d = ImageDraw.Draw(im)
    cx = size // 2
    d.ellipse([cx - 60, 0, cx + 60, 150], fill=SKIN + (255,))
    d.rectangle([cx - 20, 150, cx + 20, 180], fill=SKIN + (255,))
    d.rectangle([cx - 100, 180, cx + 100, 450], fill=COAT + (255,))
    d.rectangle([cx - 55, 450, cx - 5, size - 1], fill=DARK + (255,))
    d.rectangle([cx + 5, 450, cx + 55, size - 1], fill=DARK + (255,))
    return im


class WarpBasis(unittest.TestCase):
    """Issue #1147: the warp built its output on a transparent canvas,
    so a key whose figure touches a frame edge came out of
    registration with transparent margins it never had; the
    re-measurement flipped to the alpha basis, read the warp's own
    pasted rectangle as the silhouette (full width at every row), and
    the shoulder reader returned its floor — a constant phantom
    residual of -(the master's head segment - 1) on every such key."""

    def test_an_edge_touching_key_keeps_its_basis_through_the_warp(self):
        row = keyreg.landmarks(_edge_figure())
        self.assertEqual(row["basis"], "plate")
        self.assertEqual(row["crown"], 0)
        self.assertEqual(row["sole"], 719)

    def test_a_transparent_key_reads_on_the_alpha_basis(self):
        im = Image.new("RGBA", (720, 720), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([300, 200, 420, 660], fill=COAT + (255,))
        row = keyreg.landmarks(im)
        self.assertEqual(row["basis"], "alpha")

    def test_registration_of_an_edge_touching_key_mints_no_constant(self):
        master = _figure(380)
        mrow = keyreg.landmarks(master)
        out, report = keyreg.register_keys([_edge_figure()], master=master)
        after = report["keys"][0]["after"]
        self.assertEqual(after["basis"], "plate")
        self.assertEqual(after["crown"], mrow["crown"])
        self.assertEqual(after["sole"], mrow["sole"])
        # The phantom: the shoulder re-read at the clamp floor, one
        # row below the crown, whatever the drawing.
        self.assertNotEqual(after["shoulder"], after["crown"] + 1)
        head = (after["shoulder"] - after["crown"]) - (mrow["shoulder"] - mrow["crown"])
        self.assertLess(abs(head), 60, report["proportions_before"]["problems"])
        self.assertNotEqual(head, -(mrow["shoulder"] - mrow["crown"]) + 1)


class ResidualBasis(unittest.TestCase):
    """The residual gate's basis rule: a line read on two silhouette
    bases is two different measurements, so the measures that hang on
    it are unmeasured — the routes may agree and it still does not
    subtract."""

    def _tables(self, after_basis):
        before = [_staged_row(i, s, h)
                  for i, (s, h) in enumerate(zip(_EVIDENCE_BEFORE, _EVIDENCE_HEIGHTS))]
        after = [_staged_row(i, s, 395) for i, s in enumerate(_EVIDENCE_AFTER)]
        master = _staged_row(2, _EVIDENCE_BEFORE[2], 395)
        for row in before + after + [master]:
            row["shoulder_src"] = "profile"
            row["hip_src"] = "profile-pinch"
        master["basis"] = "plate"
        for row in after:
            row["basis"] = after_basis
        return keyreg.check_tables(before, after, master)

    def test_a_basis_crossing_makes_the_residual_lines_unmeasured(self):
        res = self._tables("alpha")
        text = " ".join(res["problems"])
        self.assertIn("the shoulder line is unmeasured after registration", text)
        self.assertIn("on an alpha silhouette", text)
        self.assertIn("on a plate silhouette", text)
        # The +27px hip residual of the evidence set is NOT computed
        # across the basis crossing.
        self.assertNotIn("key 5 +27px", text)
        unmeasured = {(u["gate"], u["line"]) for u in res["measurements"]["unmeasured"]}
        self.assertIn(("residual", "shoulder"), unmeasured)
        self.assertIn(("residual", "hip"), unmeasured)

    def test_the_record_names_the_basis_cause_not_the_routes(self):
        # Issue #1721: the prose problem names the bases, and the
        # machine record must too — an entry recorded as why:
        # "routes" with a routes map tells a consumer of the record
        # that the routes disagreed, when every route in this set
        # agrees and only the bases cross.
        res = self._tables("alpha")
        entries = [u for u in res["measurements"]["unmeasured"]
                   if u["gate"] == "residual"]
        self.assertEqual({u["line"] for u in entries}, {"shoulder", "hip"})
        for entry in entries:
            self.assertEqual(entry["why"], "basis")
            self.assertNotIn("routes", entry)
            self.assertEqual(entry["bases"]["the master"], "plate")
            self.assertTrue(all(b == "alpha" for label, b in
                                entry["bases"].items() if label != "the master"))

    def test_one_basis_gates_the_residual_numerically(self):
        res = self._tables("plate")
        text = " ".join(res["problems"])
        self.assertIn("key 5 +27px", text)
        self.assertNotIn("different silhouette bases", text)

    def test_the_plate_reads_are_one_basis_family(self):
        # Corner- and ring-referenced plate reads are the same
        # measurement with two references for the background: they
        # still compare.
        res = self._tables("plate-ring")
        text = " ".join(res["problems"])
        self.assertIn("key 5 +27px", text)
        self.assertNotIn("different silhouette bases", text)


if __name__ == "__main__":
    unittest.main()
