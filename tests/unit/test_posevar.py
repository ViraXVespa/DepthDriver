"""Pose variants (issue #1108): the prop-scale gate and the
generate–measure–retry loop, proven on planted defects and on a
faithful variant — a check that has never been seen failing on a
defect it names is unproven. The fixtures are drawn figures holding
a drawn prop at sizes the test controls; the failure multiples are
the production record's (DD-PIPELINE-FINDINGS #44: an edit drew the
held hammer's head at 1.76x the master's width ratio, another drew
the tool at 1.35–1.47x its length ratio, under "the same
sledgehammer" wording)."""
import re
import unittest

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import posevar

BG = (24, 18, 32)
SKIN = (200, 160, 120)
COAT = (90, 40, 110)
DARK = (50, 50, 60)
STEEL = (110, 108, 140)
CREAM = (240, 232, 198)

PROP = {"name": "hammer", "head": [STEEL], "handle": [CREAM], "tol": 40}
SIZE = 720
HEIGHT = 380
SOLE = SIZE - 60
CROWN = SOLE - HEIGHT


def _figure():
    """The master key: a standing figure holding a hammer low at
    its right side — a cream handle running right from the hand, a
    steel head 34x44 at its end."""
    im = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(im)
    head_h = int(HEIGHT * 0.19)
    cx = SIZE // 2
    hw = int(HEIGHT * 0.16)
    d.ellipse([cx - hw // 2, CROWN, cx + hw // 2, CROWN + head_h], fill=SKIN)
    hip = SOLE - int(HEIGHT * 0.40)
    d.rectangle([cx - hw, CROWN + head_h, cx + hw, hip], fill=COAT)
    lw = int(hw * 0.55)
    d.rectangle([cx - lw, hip, cx - 4, SOLE], fill=DARK)
    d.rectangle([cx + 4, hip, cx + lw, SOLE], fill=DARK)
    return im, cx, hw, hip


def _master():
    im, cx, hw, hip = _figure()
    d = ImageDraw.Draw(im)
    hand = (cx + hw - 6, hip + 60)
    d.rectangle([hand[0], hand[1], hand[0] + 104, hand[1] + 5], fill=CREAM)
    hx = hand[0] + 104
    d.rectangle([hx, hand[1] - 19, hx + 33, hand[1] + 24], fill=STEEL)
    return im


def _variant(head_scale=1.0, length_scale=1.0, side=-1, prop=True):
    """The same figure, the hammer held low at the other side (or
    not held at all). head_scale and length_scale plant the prop
    defects; the figure itself never changes. (Rectangles are
    drawn to w-1/h-1: PIL fills both endpoints, and the measures
    this file asserts are exact pixel counts.)"""
    im, cx, hw, hip = _figure()
    if not prop:
        return im
    d = ImageDraw.Draw(im)
    hand = (cx - hw + 6, hip + 60) if side < 0 else (cx + hw - 6, hip + 60)
    run = int(104 * length_scale)
    x1 = hand[0] - run if side < 0 else hand[0] + run
    d.rectangle([min(hand[0], x1), hand[1], max(hand[0], x1), hand[1] + 5], fill=CREAM)
    w, h = round(34 * head_scale), round(44 * head_scale)
    hx0 = x1 - w if side < 0 else x1
    top = hand[1] + 3 - h // 2
    d.rectangle([hx0, top, hx0 + w - 1, top + h - 1], fill=STEEL)
    return im


class PropMeasure(unittest.TestCase):
    def test_the_master_prop_is_measured(self):
        m = posevar.measure_prop(_master(), head=[STEEL], handle=[CREAM], tol=40)
        self.assertTrue(m["found"])
        self.assertAlmostEqual(m["head_short_ratio"], 34 / 381, delta=0.01)
        self.assertAlmostEqual(m["head_long_ratio"], 44 / 381, delta=0.01)
        self.assertGreater(m["length_ratio"], m["head_short_ratio"])

    def test_a_picture_without_the_prop_colours_finds_nothing(self):
        m = posevar.measure_prop(_variant(prop=False), head=[STEEL], handle=[CREAM], tol=40)
        self.assertFalse(m["found"])

    def test_a_handle_that_touches_nothing_holds_nothing(self):
        # Issue #1715: the module's own rule is that handle-coloured
        # pieces that touch nothing of the figure hold nothing. A
        # hammer lying on the ground — handle and head together,
        # both far from the figure — must not steer the head
        # selection: with nothing held, the head is the largest
        # head-colour component (here a plain steel anvil) and no
        # handle piece joins the length. Before the fix the ground
        # handle counted as held and the ground hammer's head was
        # the measured "held" head.
        im, _cx, _hw, _hip = _figure()
        d = ImageDraw.Draw(im)
        d.rectangle([520, 640, 623, 645], fill=CREAM)   # the ground hammer's handle
        d.rectangle([624, 622, 657, 665], fill=STEEL)   # its head, 34x44
        d.rectangle([40, 40, 139, 109], fill=STEEL)     # an anvil, 100x70
        m = posevar.measure_prop(im, head=[STEEL], handle=[CREAM], tol=40)
        self.assertTrue(m["found"])
        self.assertEqual(m["head_box"], (40, 40, 140, 110))
        self.assertEqual((m["head_w"], m["head_h"]), (100, 70))
        # The length spans the anvil alone: the ground handle is
        # not a held piece, so it adds nothing to the prop's box.
        self.assertAlmostEqual(
            m["length_ratio"],
            round((100 ** 2 + 70 ** 2) ** 0.5 / m["height_px"], 4), delta=0.001)

    def test_an_unheld_piece_elsewhere_does_not_steer_the_held_prop(self):
        # The module comment's own scene (issue #1715): the figure
        # holds its hammer while a pale anvil top elsewhere wears
        # the handle's colour. That piece holds nothing, so the
        # held prop measures exactly as it does with no anvil in
        # the scene. Before the fix the anvil top counted as held,
        # and the gate read the anvil's body and the hammer's head
        # as one 512px-wide head.
        im = _master()
        d = ImageDraw.Draw(im)
        d.rectangle([40, 40, 139, 47], fill=CREAM)      # the anvil's pale top
        d.rectangle([40, 48, 139, 109], fill=STEEL)     # the anvil's body
        m = posevar.measure_prop(im, head=[STEEL], handle=[CREAM], tol=40)
        plain = posevar.measure_prop(_master(), head=[STEEL], handle=[CREAM], tol=40)
        self.assertEqual(m["head_box"], plain["head_box"])
        self.assertEqual((m["head_w"], m["head_h"]),
                         (plain["head_w"], plain["head_h"]))
        # The length in pixels is the master's own (the ratios
        # differ: the scene's silhouette spans anvil to sole, so
        # the two reads stand on different figure heights).
        self.assertAlmostEqual(m["length_ratio"] * m["height_px"],
                               plain["length_ratio"] * plain["height_px"],
                               delta=0.5)


class VariantGate(unittest.TestCase):
    def test_a_faithful_variant_passes(self):
        report = posevar.variant_report(_master(), _variant(), prop=PROP)
        self.assertTrue(report["ok"], report["message"])
        self.assertFalse(report["fail"])

    def test_the_production_head_failure_fails_with_its_numbers(self):
        report = posevar.variant_report(_master(), _variant(head_scale=1.76), prop=PROP)
        self.assertFalse(report["ok"])
        text = " ".join(report["message"].split())
        self.assertIn("hammer", text)
        found = re.search(r"head's long side is not the master's: .*? — (1\.7\d)x", text)
        self.assertIsNotNone(found, text)  # the planted 1.76x, read back at pixel grain

    def test_the_production_length_failure_fails(self):
        report = posevar.variant_report(_master(), _variant(length_scale=1.42), prop=PROP)
        self.assertFalse(report["ok"])
        self.assertTrue(any("length" in p for p in
                            [report["message"]]))

    def test_a_variant_that_lost_the_prop_fails(self):
        report = posevar.variant_report(_master(), _variant(prop=False), prop=PROP)
        self.assertFalse(report["ok"])
        self.assertIn("no hammer could be measured on the variant", report["message"])

    def test_without_a_prop_the_check_gates_proportions_only(self):
        report = posevar.variant_report(_master(), _variant())
        self.assertTrue(report["ok"], report["message"])
        self.assertIn("no prop was named", report["note"] or "")

    def test_a_whole_picture_rescale_keeps_the_ratios(self):
        big = _variant().resize((1080, 1080), Image.NEAREST)
        report = posevar.variant_report(_master(), big, prop=PROP)
        self.assertTrue(report["ok"], report["message"])

    def test_a_different_canvas_pass_names_the_unmeasured_residual(self):
        # Issue #1715: on different canvases the variant cannot be
        # registered onto the master, so the registration gate's
        # decisive half — the post-registration residual — never
        # runs. The branch used to take the spread verdict and drop
        # the gate's "no residual measured" note, so this pass
        # stood silent about the gate it never ran; the result's
        # note now carries it.
        big = _variant().resize((1080, 1080), Image.NEAREST)
        report = posevar.variant_report(_master(), big, prop=PROP)
        self.assertTrue(report["ok"], report["message"])
        self.assertIn("no residual could be measured", report["note"] or "")
        self.assertIn("do not share a canvas", report["note"] or "")

    def test_a_shared_canvas_pass_carries_no_residual_note(self):
        # The residual ran here (the keys share a canvas), so the
        # note stays empty — the naming above must not leak into
        # the branch that measured what it claims.
        report = posevar.variant_report(_master(), _variant(), prop=PROP)
        self.assertTrue(report["ok"], report["message"])
        self.assertIsNone(report["note"])

    def test_a_different_canvas_without_a_prop_names_both_gaps(self):
        big = _variant().resize((1080, 1080), Image.NEAREST)
        report = posevar.variant_report(_master(), big)
        self.assertTrue(report["ok"], report["message"])
        self.assertIn("no prop was named", report["note"] or "")
        self.assertIn("no residual could be measured", report["note"] or "")


class Loop(unittest.TestCase):
    def test_the_loop_retries_with_the_measured_deviation_and_lands(self):
        calls = []

        def generate(prompt, attempt):
            calls.append(prompt)
            return _variant(head_scale=1.76) if attempt == 0 else _variant()

        res = posevar.pose_variant(_master(), "the same woman, hammer held low at her left",
                                   generate, tries=3, prop=PROP)
        self.assertTrue(res["ok"])
        self.assertEqual(res["chosen"], 2)
        self.assertEqual(len(res["attempts"]), 2)
        self.assertIn("Correction from the last attempt", calls[1])
        self.assertIn("0.089", calls[1])  # the master's head-width ratio, in the ask

    def test_an_exhausted_loop_returns_its_closest_attempt_failed(self):
        def generate(prompt, attempt):
            return _variant(head_scale=1.76)

        res = posevar.pose_variant(_master(), "a pose", generate, tries=2, prop=PROP)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["attempts"]), 2)
        problems = " ".join(res["attempts"][-1]["check"]["problems"])
        self.assertIn("head's long side is not the master's", problems)

    def test_a_first_attempt_pass_stops_the_loop(self):
        calls = []

        def generate(prompt, attempt):
            calls.append(prompt)
            return _variant()

        res = posevar.pose_variant(_master(), "a pose", generate, tries=3, prop=PROP)
        self.assertTrue(res["ok"])
        self.assertEqual(len(calls), 1)


class AskExit(unittest.TestCase):
    def test_a_failed_ask_exits_1_and_a_pass_exits_0(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from tests.unit.test_filters_wang import cli

        image = Image.new("RGB", (8, 8), (0, 0, 0))
        failed = {"ok": False, "image": image, "chosen": 1, "attempts": [], "notProven": "unproven"}
        passed = {**failed, "ok": True}
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "master.png"
            image.save(src)
            old = os.getcwd()
            os.chdir(tmp)
            try:
                with patch("depthdriver.config.find.find_game", return_value=(Path(tmp), "test")), \
                        patch("depthdriver.config.load.load_game", return_value=object()), \
                        patch("depthdriver.imaging.posevar.edit_generator", return_value=lambda *_a, **_k: None), \
                        patch("depthdriver.imaging.posevar.edit_plan", return_value={"workflow": "edit"}), \
                        patch("depthdriver.imaging.posevar.pose_variant", side_effect=[failed, passed]), \
                        patch("depthdriver.imaging.cli._record_pose_variant", return_value=(0, None)):
                    bad, err = cli("pose-variant", str(src), "--ask", "a pose", "--game", str(tmp),
                                   "--json", expect=1)
                    good, _err = cli("pose-variant", str(src), "--ask", "a pose", "--game", str(tmp),
                                     "--json", expect=0)
            finally:
                os.chdir(old)
        self.assertFalse(json.loads(bad)["ok"])
        self.assertTrue(json.loads(good)["ok"])
        self.assertNotIn("Traceback", err)


class SubjectAccounting(unittest.TestCase):
    def test_the_named_subject_lands_in_the_ledger_and_measures(self):
        # Issue #1709: the pose-variant loop recorded its attempts with
        # no subject, so genacct's per-subject report — which the store
        # already supported — could never measure anything the route
        # produced. The run now names its subject (--subject) and the
        # records carry it: the subject's window measures the run, and
        # another subject's window is honestly empty. A run that names
        # no subject still records, with no subject — the window
        # excludes it rather than guessing.
        import os
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from depthdriver.smoke import genacct, ledger
        from tests.unit.test_filters_wang import cli

        image = Image.new("RGB", (8, 8), (0, 0, 0))
        result = {"ok": True, "image": image, "chosen": 2,
                  "attempts": [
                      {"attempt": 1, "check": {"ok": False,
                                               "problems": ["the figure's head is too wide"]}},
                      {"attempt": 2, "check": {"ok": True, "problems": []}}],
                  "notProven": "unproven"}
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "master.png"
            image.save(src)
            book = Path(tmp) / "ledger.json"
            real_spread = genacct.record_spread

            def spread(route, ask, rows, **kw):
                return real_spread(route, ask, rows, path=book, **kw)

            old = os.getcwd()
            os.chdir(tmp)
            try:
                with patch("depthdriver.config.find.find_game", return_value=(Path(tmp), "test")), \
                        patch("depthdriver.config.load.load_game", return_value=object()), \
                        patch("depthdriver.imaging.posevar.edit_generator", return_value=lambda *_a, **_k: None), \
                        patch("depthdriver.imaging.posevar.edit_plan", return_value={"workflow": "edit"}), \
                        patch("depthdriver.imaging.posevar.pose_variant", return_value=result), \
                        patch("depthdriver.smoke.genacct.record_spread", side_effect=spread):
                    cli("pose-variant", str(src), "--ask", "a pose", "--game", str(tmp),
                        "--subject", "hero/hero", "--json", expect=0)
                    cli("pose-variant", str(src), "--ask", "a pose", "--game", str(tmp),
                        "--json", expect=0)
            finally:
                os.chdir(old)
            records = ledger.load_generations(path=book)
        named = [r for r in records if r.get("subject") == "hero/hero"]
        unnamed = [r for r in records if r.get("subject") is None]
        self.assertEqual(len(named), 2)
        self.assertEqual(len(unnamed), 2)
        rep = genacct.report(records, subject="hero/hero")
        self.assertEqual(rep["attempts"], 2)
        self.assertEqual(rep["judged"], 2)
        self.assertEqual(rep["passed"], 1)
        self.assertEqual(rep["attempt_pass_rate"], 0.5)
        self.assertEqual(genacct.report(records, subject="other/hero")["attempts"], 0)


if __name__ == "__main__":
    unittest.main()
