"""Ground-truth calibration of the landmark reader (issue #1229):
figures drawn to known plans, every reader route scored against the
placed rows. The published table is pinned exactly — a route whose
read changes must re-publish its calibration, in the open — and the
bounds the calibration justifies are asserted in plain numbers: the
measured routes land close where the anatomy shows, and the
fallback's error on a plan it cannot see is larger than the gate's
own band, which is why its lines are labelled and never gated."""
import unittest

from PIL import Image

from tests.helpers import REPO  # noqa: F401  (sets DD_HOST_FILE)

from depthdriver.imaging import keycal, keyreg


class Fixtures(unittest.TestCase):
    def test_the_fixtures_carry_their_placed_rows(self):
        """Each fixture's crown and sole — the two exact rows — read
        back exactly, and the placed leg share is the plan's."""
        for name, build in keycal.FIXTURES.items():
            im, placed, feats = build()
            row = keyreg.landmarks(im, feats)
            self.assertEqual(row["crown"], placed["crown"], name)
            self.assertEqual(row["sole"], placed["sole"], name)
            height = placed["sole"] - placed["crown"] + 1
            self.assertAlmostEqual(
                (placed["sole"] + 1 - placed["hip"]) / height,
                keycal.calibrate()["fixtures"][name]["placed_leg_share"],
                places=4, msg=name)

    def test_route_reads_publishes_every_route(self):
        """The seam the calibration reads through: every route's own
        row, before reconciliation — and None for no silhouette."""
        im, placed, feats = keycal.limb_visible()
        reads = keyreg.route_reads(im, feats)
        self.assertEqual(reads["crown"], placed["crown"])
        self.assertEqual(reads["sole"], placed["sole"])
        for line in ("shoulder", "hip"):
            self.assertIn("profile", reads[line])
            self.assertIn("fallback", reads[line])
        self.assertIn("feature:legs", reads["hip"])
        self.assertIsNone(keyreg.route_reads(Image.new("RGB", (64, 64), keycal.BG)))


class Calibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cal = keycal.calibrate()

    def test_the_published_table_matches_a_fresh_run(self):
        """PUBLISHED is the calibration, as data: a fresh run must
        reproduce it exactly, per route and per fixture spread."""
        self.assertEqual(self.cal["routes"], keycal.PUBLISHED["routes"])
        spreads = {name: {"all": fx["leg_spread_pts"],
                          "measured": fx["leg_spread_measured_pts"]}
                   for name, fx in self.cal["fixtures"].items()}
        self.assertEqual(spreads, keycal.PUBLISHED["leg_spreads"])

    def test_feature_routes_read_the_placed_rows(self):
        """Wherever a feature fires, it reads the plan: exact on the
        limb-visible figure and the sprite, 1 px on the robe's sash."""
        fx = self.cal["fixtures"]
        for name in ("limb-visible", "sprite"):
            self.assertEqual(fx[name]["errors"]["hip"]["feature:legs"]["px"], 0, name)
            self.assertEqual(fx[name]["errors"]["shoulder"]["feature:skin"]["px"], 0, name)
        self.assertEqual(fx["robed"]["errors"]["hip"]["feature:sash"]["px"], -1)
        self.assertEqual(fx["robed"]["errors"]["shoulder"]["feature:skin"]["px"], 0)

    def test_measured_hip_routes_land_close_where_legs_show(self):
        """On the figures whose legs show, the silhouette routes'
        leg shares sit within 2 points of the plan (the drop early,
        the pinch late, each by roughly its smoothing window) — and
        the reconciled landmarks() leg share within 1.5."""
        fx = self.cal["fixtures"]
        for name in ("limb-visible", "sprite"):
            for route in ("profile", "profile-pinch"):
                err = fx[name]["errors"]["hip"][route]
                if name == "sprite" and route == "profile-pinch":
                    continue  # the sprite's pinch is the scale lesson, pinned below
                self.assertLessEqual(abs(err["pts"]), 2.0, f"{name} {route}")
        for name, build in keycal.FIXTURES.items():
            if name == "bare column":
                continue
            im, placed, feats = build()
            row = keyreg.landmarks(im, feats)
            height = placed["sole"] - placed["crown"] + 1
            placed_leg = (placed["sole"] + 1 - placed["hip"]) / height
            self.assertAlmostEqual(row["leg_share"], placed_leg, delta=0.015, msg=name)

    def test_the_sprite_pinch_is_the_scale_lesson(self):
        """At 64 px tall, the pinch's +3 px is 4.69 points — the
        largest measured-route error on the sprite. Pinned as
        measured, so the number cannot quietly improve or worsen."""
        err = self.cal["fixtures"]["sprite"]["errors"]["hip"]["profile-pinch"]
        self.assertEqual(err, {"px": 3, "pts": 4.69})

    def test_the_fallback_hip_error_exceeds_the_gate_band(self):
        """The calibration's headline: on plans that put the leg-top
        at 60–62%, the fallback share lands 19–29 px early — 4.7 to
        7.2 leg points, past the proportion gate's 3-point band. A
        fallback hip inside a gated comparison would mint phantom
        deviations; the provenance rule's refusal has its numbers."""
        fx = self.cal["fixtures"]
        for name in ("limb-visible", "robed", "bare column"):
            err = fx[name]["errors"]["hip"]["fallback"]
            self.assertGreater(abs(err["pts"]), keyreg.PROPORTION_MAX_SPREAD * 100, name)
        self.assertEqual(fx["bare column"]["errors"]["hip"]["fallback"]["px"], -19)
        self.assertEqual(fx["limb-visible"]["errors"]["hip"]["fallback"]["px"], -29)

    def test_one_figure_reads_several_leg_shares_across_routes(self):
        """The record's complaint, published as a number: one figure,
        one plan, and the leg shares its routes imply spread 8.23
        points across all routes (2.74 across the measured ones) on
        the limb-visible figure — larger than the band the gate
        enforces, which is why routes are never subtracted."""
        fx = self.cal["fixtures"]["limb-visible"]
        self.assertEqual(fx["leg_spread_pts"], 8.23)
        self.assertEqual(fx["leg_spread_measured_pts"], 2.74)
        self.assertGreater(fx["leg_spread_pts"], keyreg.PROPORTION_MAX_SPREAD * 100)


if __name__ == "__main__":
    unittest.main()
