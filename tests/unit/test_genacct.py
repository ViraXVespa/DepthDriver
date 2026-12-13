"""Generation accounting (issue #1111): every gated attempt recorded
against the gates that judged it, read back as a true success rate.

Proven three ways: the gate-outcome classification on real gate
checks (a faithful drawn variant passes both of the pose-variant
gate's outcomes; the production prop defect — a hammer head at 1.76x
the master's ratio, DD-PIPELINE-FINDINGS #44 — fails as prop-scale
and only as prop-scale); the report's arithmetic on a scripted
history whose rates are known exactly; and the ledger round-trip,
including that a ledger written before accounting landed loads as
an absence of record, never as a zero rate.
"""
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import posevar
from depthdriver.smoke import genacct, ledger as ledger_mod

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


def _variant(head_scale=1.0):
    im, cx, hw, hip = _figure()
    d = ImageDraw.Draw(im)
    hand = (cx - hw + 6, hip + 60)
    x1 = hand[0] - 104
    d.rectangle([x1, hand[1], hand[0], hand[1] + 5], fill=CREAM)
    w, h = round(34 * head_scale), round(44 * head_scale)
    top = hand[1] + 3 - h // 2
    d.rectangle([x1 - w, top, x1 - 1, top + h - 1], fill=STEEL)
    return im


def _failed(class_, detail="a measured problem"):
    return genacct.gate_outcome(class_, class_, {"ok": False, "problems": [detail]})


def _passed(class_):
    return genacct.gate_outcome(class_, class_, {"ok": True, "problems": []})


def _scripted_history():
    """Ten attempts over four asks of one route, rates known exactly:
    ask one passes at index 4, ask two at index 1, ask three never,
    ask four was never judged."""
    recs = []

    def add(ask, index, outcomes, **kw):
        recs.append(genacct.attempt_record("route-x", ask, index, outcomes, **kw))

    add("a1", 1, [_failed("proportions")])
    add("a1", 2, [_failed("faces")])
    add("a1", 3, [_failed("proportions"), _failed("markers")])
    add("a1", 4, [_passed("proportions")], picked=True)
    add("a2", 1, [_passed("proportions")], picked=True)
    add("a3", 1, [_failed("colour")])
    add("a3", 2, [_failed("colour")])
    add("a3", 3, [_failed("proportions")])
    add("a4", 1, [])
    add("a4", 2, [])
    return recs


class GateOutcomes(unittest.TestCase):
    def test_a_gate_check_becomes_an_outcome_in_its_own_words(self):
        out = genacct.gate_outcome("markers", "markers",
                                   {"ok": False, "problems": ["the skull marker does not read"]})
        self.assertFalse(out["ok"])
        self.assertEqual(out["failures"],
                         [{"class": "markers", "detail": "the skull marker does not read"}])

    def test_an_unknown_class_is_refused(self):
        with self.assertRaises(ValueError):
            genacct.gate_outcome("vibes", "vibes", {"ok": True, "problems": []})

    def test_posevar_split_faithful_variant_passes_both_gates(self):
        check = posevar.check_variant(_master(), _variant(), prop=PROP)
        outcomes = genacct.posevar_outcomes(check)
        self.assertEqual([o["gate"] for o in outcomes], ["proportions", "prop-scale"])
        self.assertTrue(all(o["ok"] for o in outcomes), outcomes)

    def test_posevar_split_the_production_prop_defect_fails_as_prop_scale_only(self):
        check = posevar.check_variant(_master(), _variant(head_scale=1.76), prop=PROP)
        outcomes = {o["gate"]: o for o in genacct.posevar_outcomes(check)}
        self.assertTrue(outcomes["proportions"]["ok"], outcomes)
        self.assertFalse(outcomes["prop-scale"]["ok"])
        self.assertTrue(all(f["class"] == "prop-scale"
                            for f in outcomes["prop-scale"]["failures"]))
        self.assertIn("hammer", outcomes["prop-scale"]["failures"][0]["detail"])

    def test_posevar_without_a_prop_is_one_outcome(self):
        check = posevar.check_variant(_master(), _variant())
        outcomes = genacct.posevar_outcomes(check)
        self.assertEqual(len(outcomes), 1)
        self.assertEqual(outcomes[0]["class"], "proportions")


class ReportArithmetic(unittest.TestCase):
    def test_the_scripted_historys_rates(self):
        rep = genacct.report(_scripted_history(), route="route-x")
        self.assertEqual(rep["attempts"], 10)
        self.assertEqual(rep["judged"], 8)
        self.assertEqual(rep["unjudged"], 2)
        self.assertEqual(rep["passed"], 2)
        self.assertAlmostEqual(rep["attempt_pass_rate"], 2 / 8)
        self.assertEqual(rep["asks"], 4)
        self.assertEqual(rep["asks_passed"], 2)
        self.assertEqual(rep["first_attempt"]["judged"], 3)
        self.assertEqual(rep["first_attempt"]["passed"], 1)
        self.assertAlmostEqual(rep["first_attempt"]["rate"], 1 / 3)
        self.assertEqual(rep["passes_by_index"], {"1": 1, "4": 1})
        self.assertEqual(rep["picks"], 2)
        self.assertEqual(rep["failures"],
                         {"proportions": 3, "colour": 2, "faces": 1, "markers": 1})

    def test_unjudged_attempts_never_reach_a_denominator(self):
        rep = genacct.report([genacct.attempt_record("r", "a", 1, [])])
        self.assertIsNone(rep["attempt_pass_rate"])
        self.assertEqual(rep["unjudged"], 1)
        self.assertIn("absence of record", genacct.render(
            genacct.report([], route="r")))

    def test_route_and_subject_filters_and_the_per_route_breakdown(self):
        recs = _scripted_history()
        recs.append(genacct.attempt_record("route-y", "b1", 1, [_passed("markers")],
                                           subject="someone"))
        rep = genacct.report(recs)
        self.assertEqual(set(rep["routes"]), {"route-x", "route-y"})
        self.assertEqual(rep["routes"]["route-y"]["attempts"], 1)
        only = genacct.report(recs, subject="someone")
        self.assertEqual(only["attempts"], 1)
        self.assertEqual(genacct.report(recs, route="route-y")["passed"], 1)

    def test_a_bad_date_is_refused_in_plain_words(self):
        """Issue #1758: a mistyped --since showed a traceback from
        _when; the report now refuses it as a ValueError the CLI and
        the MCP handler can both surface as words."""
        with self.assertRaisesRegex(ValueError, "not a date I can read"):
            genacct.report([], since="2026-13-01")
        with self.assertRaisesRegex(ValueError, "not a date I can read"):
            genacct.report([], until="yesterday")

    def test_a_reversed_window_is_refused_not_reported_empty(self):
        """Issue #1758: since after until printed an empty report, as
        if the window simply held nothing. It is a mistake, refused;
        a same-day window is not reversed and still reads."""
        with self.assertRaisesRegex(ValueError, "runs backwards"):
            genacct.report([], since="2026-12-01", until="2026-11-01")
        rep = genacct.report([], since="2026-12-01", until="2026-12-01")
        self.assertEqual(rep["attempts"], 0)

    def test_the_window_filters_by_time(self):
        recs = [genacct.attempt_record("r", "a", 1, [_passed("markers")],
                                       at="2026-12-01T10:00:00-06:00"),
                genacct.attempt_record("r", "a", 2, [_failed("markers")],
                                       at="2026-12-10T10:00:00-06:00")]
        self.assertEqual(genacct.report(recs, since="2026-12-05")["attempts"], 1)
        self.assertEqual(genacct.report(recs, until="2026-12-05")["attempts"], 1)
        self.assertEqual(genacct.report(recs, until="2026-12-10")["attempts"], 2)


class LedgerRoundTrip(unittest.TestCase):
    def test_attempts_append_and_read_back(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "smoke.json"
            saved = genacct.record_spread(
                "route-x", "draw the pose", [
                    {"outcomes": [_failed("proportions")], "seed": 11},
                    {"outcomes": [_passed("proportions")], "seed": 12, "picked": True},
                ], path=path)
            self.assertEqual(len(saved), 2)
            back = ledger_mod.load_generations(path)
            self.assertEqual([r["index"] for r in back], [1, 2])
            self.assertEqual(back[0]["ok"], False)
            self.assertEqual(back[1]["ok"], True)
            self.assertTrue(back[1]["picked"])
            self.assertEqual(back[0]["ask"], back[1]["ask"])
            self.assertTrue(back[0]["ask"].startswith("route-x#"))
            rep = genacct.report(back, route="route-x")
            self.assertAlmostEqual(rep["first_attempt"]["rate"], 0.0)
            self.assertEqual(rep["passes_by_index"], {"2": 1})

    def test_a_ledger_from_before_accounting_loads_empty(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "smoke.json"
            path.write_text('{"schema": "dd.smoke/1", "cases": {}}\n', encoding="utf-8")
            self.assertEqual(ledger_mod.load_generations(path), [])
            self.assertEqual(ledger_mod.load(path)["cases"], {})

    def test_a_malformed_attempt_is_refused_at_the_write(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "smoke.json"
            with self.assertRaises(ValueError):
                ledger_mod.record_generation({"at": "2026-12-11T09:00:00-06:00"}, path=path)

    def test_the_recording_of_a_real_loop(self):
        """The pose-variant loop with a supplied generator: the first
        candidate carries the planted prop defect, the second is
        faithful — the record the CLI's wiring writes, rates exact."""
        master = _master()
        candidates = [_variant(head_scale=1.76), _variant()]
        res = posevar.pose_variant(master, "the other side", lambda p, i: candidates[i],
                                   tries=2, prop=PROP)
        self.assertTrue(res["ok"], res["attempts"][-1]["check"]["problems"])
        rows = [{"outcomes": genacct.posevar_outcomes(a["check"]),
                 "picked": a["attempt"] == res["chosen"]} for a in res["attempts"]]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "smoke.json"
            genacct.record_spread("klein-base-4b-edit", "the other side", rows, path=path)
            rep = genacct.report(ledger_mod.load_generations(path))
        core = rep["routes"]["klein-base-4b-edit"]
        self.assertEqual(core["attempts"], 2)
        self.assertEqual(core["passed"], 1)
        self.assertEqual(core["passes_by_index"], {"2": 1})
        self.assertEqual(core["failures"], {"prop-scale": 1})


if __name__ == "__main__":
    unittest.main()
