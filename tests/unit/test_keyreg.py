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


if __name__ == "__main__":
    unittest.main()
