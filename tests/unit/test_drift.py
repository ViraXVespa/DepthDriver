"""Ref-pool drift (issue #1017): pool members and candidates measured
against a subject's locked references, proven on planted departures —
a check that has never been seen failing on a defect it names is
unproven. The fixtures are drawn figures in facereg's tradition: the
same figure drawn fresh passes; the garment repainted plaid (the
issue's own evidence: a plaid sheet against a locked solid) is named
as a palette departure with the moved words; detail the grid cannot
hold is named as a style departure; eyes drawn wider apart are named
as an identity departure. Accessories are named unmeasured on every
row — the class no read in the repo can score.
"""
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from PIL import Image, ImageDraw

from depthdriver.cli.main import main
from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_ref, ref_drift, seed_ref
from tests.helpers import GameCase

BG = (24, 18, 32)
SKIN = (216, 168, 124)
HAIR = (52, 34, 44)
COAT = (200, 30, 30)
DARK = (40, 36, 48)
FEATURE = (30, 22, 26)


def figure(plaid=False, eye_gap=13, detail=False, size=360):
    """A standing figure with a drawn face and a solid red coat —
    the locked design. The knobs plant the departures: `plaid`
    repaints the coat in white checks, `detail` lays a one-pixel
    checker the grid cannot hold over the whole frame, `eye_gap`
    draws the eyes wider apart."""
    im = Image.new("RGB", (size, size), BG)
    d = ImageDraw.Draw(im)
    height = 320
    sole = size - 15
    crown = sole - height
    head_h = int(height * 0.22)
    cx = size // 2
    hw = int(height * 0.30)
    hem = sole - int(height * 0.40)
    d.rectangle([cx - hw, crown + head_h, cx + hw, hem], fill=COAT)
    if plaid:
        for x in range(cx - hw, cx + hw, 13):
            d.rectangle([x, crown + head_h, x + 6, hem], fill=(240, 240, 240))
        for y in range(crown + head_h, hem, 13):
            d.rectangle([cx - hw, y, cx + hw, y + 6], fill=(240, 240, 240))
    lw = int(hw * 0.55)
    d.rectangle([cx - lw, hem, cx - 2, sole], fill=DARK)
    d.rectangle([cx + 2, hem, cx + lw, sole], fill=DARK)
    d.ellipse([cx - hw // 2, crown, cx + hw // 2, crown + head_h], fill=SKIN)
    d.chord([cx - hw // 2, crown, cx + hw // 2, crown + head_h],
            180, 360, fill=HAIR)
    fx, fy = cx, crown + int(head_h * 0.64)
    for s in (-1, 1):
        ex = fx + s * eye_gap
        d.ellipse([ex - 3, fy - 2, ex + 3, fy + 2], fill=FEATURE)
    d.rectangle([fx - 4, fy + 8, fx + 4, fy + 10], fill=FEATURE)
    if detail:
        px = im.load()
        for y in range(size):
            for x in range(size):
                if (x + y) % 2 == 0:
                    r, g, b = px[x, y]
                    px[x, y] = (min(255, r + 70), min(255, g + 70),
                                min(255, b + 70))
    return im


def run(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = main(list(argv))
    return code, buf.getvalue()


class DriftBase(GameCase):
    def setUp(self):
        super().setUp()
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("hero", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir(exist_ok=True)

    def pic(self, name: str, **knobs) -> Path:
        path = self.outside / name
        figure(**knobs).save(path)
        return path

    def locked_pool(self):
        """The hero with a locked design: front.png in identity/front
        and named the sample source, a fresh drawing loose."""
        add_ref(self.store, "hero", "hero", self.pic("front.png"),
                "identity", "front")
        seed_ref(self.store, "hero", "hero", "front.png")
        add_ref(self.store, "hero", "hero", self.pic("loose.png"))

    def row(self, report, name_part):
        return next(r for r in report["rows"] if name_part in r["name"])


class LockedBasis(DriftBase):
    def test_the_sample_and_identity_are_the_anchors(self):
        self.locked_pool()
        report = ref_drift(self.store, "hero", "hero")
        self.assertTrue(report["locked"])
        self.assertEqual(len(report["anchors"]), 1)
        self.assertIn("front.png", report["anchors"][0])
        self.assertIn("locked references", report["anchor_basis"])

    def test_a_clean_pool_holds(self):
        self.locked_pool()
        report = ref_drift(self.store, "hero", "hero")
        self.assertTrue(report["ok"], report["problems"])
        self.assertFalse(report["fail"])
        for row in report["rows"]:
            self.assertFalse(row["drift"], row)

    def test_an_undrifted_candidate_passes_clean(self):
        self.locked_pool()
        cand = self.pic("candidate.png")
        report = ref_drift(self.store, "hero", "hero", candidates=[cand])
        row = self.row(report, "candidate.png")
        self.assertFalse(row["drift"], row["departures"])
        self.assertTrue(report["ok"], report["problems"])

    def test_accessories_are_named_unmeasured_on_every_row(self):
        self.locked_pool()
        report = ref_drift(self.store, "hero", "hero")
        for row in report["rows"]:
            self.assertTrue(any(n.startswith("accessories")
                                for n in row["unmeasured"]), row)


class PlantedDrift(DriftBase):
    def test_a_plaid_garment_is_a_palette_departure(self):
        self.locked_pool()
        cand = self.pic("plaid.png", plaid=True)
        report = ref_drift(self.store, "hero", "hero", candidates=[cand])
        row = self.row(report, "plaid.png")
        self.assertTrue(row["drift"])
        words = [d for d in row["departures"] if d.startswith("palette:")]
        self.assertTrue(words, row["departures"])
        self.assertIn("red", words[0])
        self.assertIn("white", words[0])
        self.assertGreater(row["measures"]["palette_share_delta"],
                           row["measures"]["palette_band"])
        self.assertFalse(report["ok"])

    def test_unholdable_detail_is_a_style_departure(self):
        self.locked_pool()
        cand = self.pic("busy.png", detail=True)
        report = ref_drift(self.store, "hero", "hero", candidates=[cand])
        row = self.row(report, "busy.png")
        self.assertTrue(row["drift"])
        self.assertTrue(any(d.startswith("style register:")
                            for d in row["departures"]), row["departures"])

    def test_wide_eyes_are_an_identity_departure(self):
        self.locked_pool()
        cand = self.pic("wide.png", eye_gap=24)
        report = ref_drift(self.store, "hero", "hero", candidates=[cand])
        row = self.row(report, "wide.png")
        self.assertTrue(row["drift"])
        self.assertTrue(any(d.startswith("identity:")
                            for d in row["departures"]), row["departures"])
        self.assertGreater(row["measures"]["identity"]["max_feature_move"],
                           0.10)

    def test_a_drifted_pool_member_is_named_in_its_own_row(self):
        self.locked_pool()
        add_ref(self.store, "hero", "hero", self.pic("member.png",
                                                     plaid=True))
        report = ref_drift(self.store, "hero", "hero")
        row = self.row(report, "member.png")
        self.assertTrue(row["drift"], row)
        self.assertFalse(report["ok"])

    def test_a_drifting_picture_gets_its_heatmap(self):
        self.locked_pool()
        cand = self.pic("plaid.png", plaid=True)
        out = self.outside / "evidence"
        report = ref_drift(self.store, "hero", "hero", candidates=[cand],
                           out_dir=out)
        row = self.row(report, "plaid.png")
        self.assertEqual(len(row["evidence"]), 1)
        self.assertTrue(Path(row["evidence"][0]).is_file())


class UnmeasuredAndConsensus(DriftBase):
    def test_a_picture_with_no_face_is_unmeasured_for_identity(self):
        self.locked_pool()
        blank = self.outside / "swatch.png"
        Image.new("RGB", (120, 120), COAT).save(blank)
        report = ref_drift(self.store, "hero", "hero", candidates=[blank])
        row = self.row(report, "swatch.png")
        self.assertTrue(any(n.startswith("identity (face): this picture")
                            for n in row["unmeasured"]), row["unmeasured"])

    def test_no_lock_reads_against_the_pool_consensus(self):
        add_ref(self.store, "hero", "hero", self.pic("one.png"))
        add_ref(self.store, "hero", "hero", self.pic("two.png"))
        report = ref_drift(self.store, "hero", "hero")
        self.assertFalse(report["locked"])
        self.assertIn("consensus", report["anchor_basis"])
        self.assertTrue(report["ok"], report["problems"])

    def test_an_empty_pool_names_its_problem(self):
        report = ref_drift(self.store, "hero", "hero")
        self.assertFalse(report["ok"])
        self.assertIn("no picture to measure", report["message"])

    def test_a_missing_candidate_refuses_in_plain_words(self):
        self.locked_pool()
        with self.assertRaises(ValueError):
            ref_drift(self.store, "hero", "hero",
                      candidates=[self.outside / "nope.png"])


class TheVerb(DriftBase):
    def test_cli_exit_codes_and_words(self):
        self.locked_pool()
        code, out = run("data", "refs-drift", "--game", str(self.root),
                        "hero/hero")
        self.assertEqual(code, 0, out)
        self.assertIn("holds", out)
        cand = self.pic("plaid.png", plaid=True)
        code, out = run("data", "refs-drift", "--game", str(self.root),
                        "hero/hero", "--candidate", str(cand))
        self.assertEqual(code, 1, out)
        self.assertIn("DRIFTED", out)
        self.assertIn("palette:", out)

    def test_cli_json_is_the_report(self):
        self.locked_pool()
        code, out = run("data", "refs-drift", "--game", str(self.root),
                        "hero/hero", "--json")
        self.assertEqual(code, 0, out)
        report = json.loads(out)
        self.assertTrue(report["ok"])
        self.assertEqual(report["subject"], "hero/hero")


if __name__ == "__main__":
    unittest.main()
