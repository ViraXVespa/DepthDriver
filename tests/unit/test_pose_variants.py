"""Pose variants (issue #1106): the generation path that draws the
face fresh under the subject's face reference, gated by the face-hold
check. `generate` is faked throughout — it writes real PNGs of drawn
figures — so no model runs; what is proven is the path: the face
reference is resolved and rides as the second picture, the ask says
draw-don't-paste, a fresh drawing is accepted with its measurements,
and the two failures production actually shipped — a drifted face
and the master's face pasted onto a posed body — are rejected, the
paste named as a copy. The figures are the facereg fixtures: the same
drawn face, moved under the test's control."""
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.config.load import load_game
from depthdriver.core.store import Layout, Store
from depthdriver.data import add_ref
from depthdriver.drivers import pose_variant
from depthdriver.imaging import facereg
from tests.helpers import cleanup, fresh_game
from tests.unit.test_facereg import _figure, _master, _pasted


def _writing(figure, calls):
    """A fake generate: records the call, writes the figure, returns
    the path — the shape the real edit-run generate has."""
    def generate(*, images, prompt, adjust, dest, seed, step):
        calls.append({"images": images, "adjust": adjust, "step": step})
        out = Path(str(dest) + ".png")
        out.parent.mkdir(parents=True, exist_ok=True)
        figure.save(out)
        return out
    return generate


TEMPLATE = Path(__file__).resolve().parents[2] / "depthdriver" / "templates" / "game"


class PoseVariants(unittest.TestCase):
    """The shipped template game: a character plans the full shipped
    tree (identity, expressions, reactions, actions, detail) and its
    steps have recipes — the game a pose run actually runs against."""
    def setUp(self):
        self.root = fresh_game(TEMPLATE)
        cfg = self.root / "depthdriver.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace("{name}", "Poses"),
                       encoding="utf-8")
        self.game = load_game(self.root)
        self.store = Store(self.game, Layout.real(self.game))
        self.store.create("character", "Hero", "hero")
        self.outside = self.root.parent / "outside"
        self.outside.mkdir()
        self.master = self.outside / "master.png"
        _master().save(self.master)

    def tearDown(self):
        cleanup(self.root)

    def run_it(self, figure, poses=None, **kw):
        calls = []
        report = pose_variant.run_pose_variants(
            self.game, self.store, "character", "hero", self.master,
            poses or [{"slot": "walk", "words": "walking, mid-stride"}],
            generate=_writing(figure, calls), log=lambda _m: None, **kw)
        return report, calls

    def test_a_fresh_drawing_is_accepted_and_the_set_holds(self):
        report, calls = self.run_it(_figure(arm="up", jitter=1))
        self.assertEqual([r["slot"] for r in report["accepted"]], ["walk"])
        self.assertEqual(report["rejected"], [])
        self.assertTrue(report["set"]["ok"], report["set"]["message"])
        cmp = report["accepted"][0]["measurements"]
        self.assertFalse(cmp["copied"])

    def test_the_face_reference_rides_and_the_ask_says_draw_not_paste(self):
        report, calls = self.run_it(_figure(arm="up", jitter=1))
        self.assertEqual(len(calls), 1)
        images = calls[0]["images"]
        self.assertEqual(Path(images[0]), self.master)
        self.assertEqual(str(images[1]), report["face_reference"]["path"])
        self.assertIn("do not paste", calls[0]["adjust"])
        self.assertIn("walking, mid-stride", calls[0]["adjust"])
        # With no refs seeded, the reference is the master's own face zone.
        self.assertEqual(report["face_reference"]["origin"],
                         "the face zone cropped from the master key")
        with Image.open(report["face_reference"]["path"]) as ref_im:
            self.assertEqual(ref_im.size, _master().crop(facereg.face_box(_master())).size)

    def test_a_filled_detail_face_ref_wins_over_the_crop(self):
        face_png = self.outside / "face.png"
        _master().crop(facereg.face_box(_master())).save(face_png)
        add_ref(self.store, "character", "hero", face_png, family="detail", slot="face")
        report, _calls = self.run_it(_figure(arm="up", jitter=1))
        self.assertEqual(report["face_reference"]["origin"],
                         "the subject's filled detail/face ref")

    def test_a_drifted_face_is_rejected_with_the_checks_words(self):
        report, _calls = self.run_it(_figure(eye_gap=40))
        self.assertEqual(report["accepted"], [])
        self.assertEqual(len(report["rejected"]), 1)
        self.assertIn("drifted", " ".join(report["rejected"][0]["problems"]))

    def test_a_pasted_face_is_rejected_as_a_copy(self):
        report, _calls = self.run_it(_pasted())
        self.assertEqual(report["accepted"], [])
        self.assertIn("copied pixel for pixel",
                      " ".join(report["rejected"][0]["problems"]))

    def test_one_bad_pose_never_burns_the_run(self):
        figures = {"walk": _figure(eye_gap=40), "run": _figure(arm="up", jitter=1)}
        calls = []

        def generate(*, images, prompt, adjust, dest, seed, step):
            slot = Path(str(dest)).name.rsplit("-", 1)[-1]
            out = Path(str(dest) + ".png")
            out.parent.mkdir(parents=True, exist_ok=True)
            figures[slot].save(out)
            return out

        report = pose_variant.run_pose_variants(
            self.game, self.store, "character", "hero", self.master,
            [{"slot": "walk", "words": "walking"}, {"slot": "run", "words": "running"}],
            generate=generate, log=lambda _m: None)
        self.assertEqual([r["slot"] for r in report["accepted"]], ["run"])
        self.assertEqual([r["slot"] for r in report["rejected"]], ["walk"])

    def test_a_master_with_no_face_is_refused_in_plain_words(self):
        blank = self.outside / "blank.png"
        Image.new("RGB", (720, 720), (24, 18, 32)).save(blank)
        with self.assertRaisesRegex(ValueError, "no face could be read"):
            pose_variant.run_pose_variants(
                self.game, self.store, "character", "hero", blank,
                [{"slot": "walk", "words": "walking"}],
                generate=_writing(_figure(), []), log=lambda _m: None)

    def test_the_plan_names_poses_for_the_type(self):
        poses = pose_variant.planned_poses(self.store, "character")
        self.assertIn("walk", [p["slot"] for p in poses])


if __name__ == "__main__":
    unittest.main()
