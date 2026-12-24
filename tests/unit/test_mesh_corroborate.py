"""The mesh corroboration layer (#798): the claim vocabulary and its checks,
against the recorded #709/#718 claim corpus and constructed defects.

The fixtures are welded-box humanoids built here. The whole figure stands
in for the pinned hunyuan case (one connected body, an asymmetric
reference pose — one arm out, one down — that the reviewers condemned
reading after reading); the reference picture is its own front
silhouette, as the pinned case's reference matches its mesh. Every
manufactured charge in the corpus must come out refuted or
indeterminate, never corroborated; the corpus's real defects must
corroborate.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from depthdriver.drivers import proportion
from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb

STEP = 0.05


def _axis(a, b):
    n = int(round((b - a) / STEP))
    return [a + i * STEP for i in range(n + 1)]


class _Builder:
    """Surface-grid boxes welded on a shared lattice: boxes that touch
    share vertices, so a figure built from them is one connected piece."""

    def __init__(self):
        self.pts: dict[tuple, int] = {}
        self.faces: list[list[int]] = []

    def _idx(self, p):
        key = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        if key not in self.pts:
            self.pts[key] = len(self.pts)
        return self.pts[key]

    def _quad(self, a, b, c, d):
        self.faces.append([self._idx(a), self._idx(b), self._idx(c)])
        self.faces.append([self._idx(a), self._idx(c), self._idx(d)])

    def box(self, x0, x1, y0, y1, z0, z1):
        xs, ys, zs = _axis(x0, x1), _axis(y0, y1), _axis(z0, z1)
        for i in range(len(xs) - 1):
            for j in range(len(ys) - 1):
                self._quad((xs[i], ys[j], z0), (xs[i + 1], ys[j], z0), (xs[i + 1], ys[j + 1], z0), (xs[i], ys[j + 1], z0))
                self._quad((xs[i], ys[j], z1), (xs[i + 1], ys[j], z1), (xs[i + 1], ys[j + 1], z1), (xs[i], ys[j + 1], z1))
            for k in range(len(zs) - 1):
                self._quad((xs[i], y0, zs[k]), (xs[i + 1], y0, zs[k]), (xs[i + 1], y0, zs[k + 1]), (xs[i], y0, zs[k + 1]))
                self._quad((xs[i], y1, zs[k]), (xs[i + 1], y1, zs[k]), (xs[i + 1], y1, zs[k + 1]), (xs[i], y1, zs[k + 1]))
        for j in range(len(ys) - 1):
            for k in range(len(zs) - 1):
                self._quad((x0, ys[j], zs[k]), (x0, ys[j + 1], zs[k]), (x0, ys[j + 1], zs[k + 1]), (x0, ys[j], zs[k + 1]))
                self._quad((x1, ys[j], zs[k]), (x1, ys[j + 1], zs[k]), (x1, ys[j + 1], zs[k + 1]), (x1, ys[j], zs[k + 1]))
        return self

    def build(self):
        pts = np.array([k for k in self.pts], dtype=np.float64)
        order = np.argsort([self.pts[tuple(p)] for p in pts])
        pts = pts[order]
        return pts, np.array(self.faces, dtype=np.int64)


PARTS = {
    "leg_l": (-0.30, -0.05, 0.0, 0.90, -0.10, 0.10),
    "leg_r": (0.05, 0.30, 0.0, 0.90, -0.10, 0.10),
    "torso": (-0.40, 0.40, 0.85, 1.50, -0.10, 0.10),
    "neck": (-0.05, 0.05, 1.45, 1.60, -0.05, 0.05),
    "head": (-0.15, 0.15, 1.55, 2.00, -0.15, 0.15),
    "arm_l": (-0.55, -0.40, 0.90, 1.45, -0.05, 0.05),
    "arm_r": (0.40, 0.95, 1.30, 1.45, -0.05, 0.05),
}
DECLARED = ["head", "arm", "leg"]


def figure(names=None, **overrides):
    b = _Builder()
    for name, box in PARTS.items():
        if names is not None and name not in names:
            continue
        b.box(*overrides.get(name, box))
    return b.build()


def headless(pts, faces):
    """The #718 recipe: drop every face whose vertices all sit above 80%
    of the body's height, and prune the vertices they leave behind."""
    top = pts[:, 1].max()
    keep = [f for f in faces if not (pts[f, 1] > 0.8 * top).all()]
    faces = np.array(keep, dtype=np.int64)
    used = np.unique(faces)
    remap = {old: new for new, old in enumerate(used)}
    return pts[used], np.vectorize(remap.get)(faces)


def fragmented(pts, faces, cut=0.95):
    """Split the figure at a height band and offset the top piece."""
    upper = [i for i, f in enumerate(faces) if pts[f, 1].mean() > cut]
    upper_verts = np.unique(faces[upper])
    shifted = pts[upper_verts] + np.array([0.8, 0.0, 0.0])
    remap = {old: len(pts) + n for n, old in enumerate(upper_verts)}
    faces = faces.copy()
    for i in upper:
        faces[i] = [remap[v] for v in faces[i]]
    return np.vstack([pts, shifted]), faces


# The recorded corpus. (sentence, claim class, the outcome the artifact
# settles) — sources: the #709 pinned-case proofs and diagnosis, the
# #718 grid readings, as tabulated in the #791 design §1.
MANUFACTURED = [
    ("The left arm appears to be a separate, detached piece.", "detachment"),          # M1
    ("The body produced four separate, disconnected views that are not part of a single, unified mesh.", "detachment"),  # M2
    ("The arms are not symmetrically attached.", "pose"),                              # M3
    ("The top view shows impossible geometry; the figure looks flat and collapsed from above.", "thinness"),  # M4
    ("The left view shows collapsed geometry.", "thinness"),                           # M5
    ("The back view shows both arms extended.", "pose"),                               # M6
    ("The top-view arm does not match the reference.", "pose"),                        # M7
    ("The right arm is missing in the front view.", "missing_part"),                   # M8
    ("The left arm is missing in the back view.", "missing_part"),                     # M8
    ("The extended arm is missing, tucked against the torso in all frames.", "missing_part"),  # M8
    ("The top view is missing the head.", "missing_part"),                             # M9
    ("The model is missing a head and facial features in all views.", "missing_part"),  # M10
    ("The model is missing a head and facial features in all views.", "demanded_detail"),  # M10
    ("The results are flat, 2D silhouettes, not solid 3D meshes.", "solidity"),        # M11
    ("The mesh appears collapsed and paper-thin in the side views.", "thinness"),      # M5, Gemma
]


class Corroborate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        pts, faces = figure()
        cls.whole = glb.write_glb(d / "whole.glb", pts, faces)
        # The reference picture: the figure's own front silhouette.
        mask = proportion._raster([tuple(p) for p in pts.tolist()],
                                  [tuple(f) for f in faces.tolist()], 0, 180)
        img = Image.new("L", (180, 180), 255)
        px = img.load()
        for y in range(180):
            for x in range(180):
                if mask[y * 180 + x]:
                    px[x, y] = 0
        cls.reference = d / "reference.png"
        img.resize((360, 360), Image.NEAREST).save(cls.reference)
        cls.ctx = cor.load_context(cls.whole, cls.reference)
        cls.ctx_bare = cor.load_context(cls.whole)

        hp, hf = headless(pts, faces)
        cls.headless_path = glb.write_glb(d / "headless.glb", hp, hf)
        cls.ctx_headless = cor.load_context(cls.headless_path, cls.reference)

        fp, ff = fragmented(pts, faces)
        cls.ctx_fragmented = cor.load_context(glb.write_glb(d / "fragmented.glb", fp, ff), cls.reference)

        wp, wf = figure(head=(-0.35, 0.35, 1.55, 2.00, -0.15, 0.15))
        cls.ctx_wide = cor.load_context(glb.write_glb(d / "wide.glb", wp, wf), cls.reference)

        tp, tf = figure()
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(0.25, 0.55, 1.55, 2.00, -0.15, 0.15)
        tp, tf = b.build()
        cls.ctx_two_heads = cor.load_context(glb.write_glb(d / "twoheads.glb", tp, tf), cls.reference)

        ap, af = figure(names=[n for n in PARTS if n != "arm_r"])
        cls.ctx_armless = cor.load_context(glb.write_glb(d / "armless.glb", ap, af), cls.reference)

        pp, pf = figure()
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(-0.90, 0.90, 0.0, 2.00, -0.30, -0.25)
        pp, pf = b.build()
        cls.ctx_panel = cor.load_context(glb.write_glb(d / "panel.glb", pp, pf), cls.reference)

        # The whole figure plus a slab standing apart in the arm
        # band — a separated piece carrying arm material (the
        # #2640 specimen's shape).
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(-1.00, -0.85, 0.95, 1.40, -0.05, 0.05)
        sp, sf = b.build()
        cls.ctx_slab = cor.load_context(glb.write_glb(d / "slab.glb", sp, sf), cls.reference)

        # A gross occupancy break that names no part: the figure's
        # mass swamped by a base block, so the upper bands hold a
        # fraction of the mass the reference's bands hold there.
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(-2.0, 2.0, 0.0, 1.0, -2.0, 2.0)
        sp, sf = b.build()
        cls.swamped_path = glb.write_glb(d / "swamped.glb", sp, sf)
        cls.ctx_swamped = cor.load_context(cls.swamped_path, cls.reference)
        cls.ctx_swamped_bare = cor.load_context(cls.swamped_path)

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def settle(self, sentence, ctx, **kw):
        kw.setdefault("declared_parts", DECLARED)
        return cor.corroborate(sentence, ctx, **kw)

    # -- the corpus ----------------------------------------------------

    def test_every_manufactured_charge_is_refuted_never_corroborated(self):
        for sentence, cls_name in MANUFACTURED:
            with self.subTest(sentence=sentence, claim=cls_name):
                results = self.settle(sentence, self.ctx)
                mine = [r for r in results if r["class"] == cls_name]
                self.assertTrue(mine, f"no {cls_name} claim classified from {sentence!r}: {results}")
                for r in mine:
                    self.assertEqual(r["outcome"], cor.REFUTED,
                                     f"{sentence!r} -> {r['class']}: {r['reason']} {r['measurements']}")

    def test_a_claim_free_reply_raises_no_claims(self):
        text = ("The result does not look correct, and the image contains "
                "generation errors and evidence of model failures.")
        self.assertEqual(cor.classify_text(text), [])

    def test_an_unclassifiable_sentence_raises_no_claims(self):
        self.assertEqual(cor.classify_text("The overall impression is unconvincing."), [])

    # -- the real defects ----------------------------------------------

    def test_missing_head_corroborates_and_the_gates_cannot_see_it(self):
        rep = glb.check(self.headless_path)
        self.assertTrue(rep["ok"], rep)  # R1: the gates pass the headless mesh
        results = self.settle("The model is missing a head.", self.ctx_headless)
        mine = [r for r in results if r["class"] == "missing_part"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])
        self.assertGreater(mine[0]["measurements"]["mesh_head_step"], 0.9)

    def test_structural_suspicions_fire_on_the_headless_mesh_only(self):
        fired = cor.structural_suspicions(self.ctx_headless, declared_parts=DECLARED)
        self.assertTrue(any(s["class"] == "missing_part" and s["part"] == "head" for s in fired), fired)
        self.assertEqual(cor.structural_suspicions(self.ctx, declared_parts=DECLARED), [])

    def test_fragmentation_corroborates_detachment(self):
        results = self.settle("The mesh is fragmented into separate pieces.", self.ctx_fragmented)
        mine = [r for r in results if r["class"] == "detachment"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])
        self.assertLess(mine[0]["measurements"]["largest_share"], 0.6)

    def test_a_tolerated_extra_piece_does_not_corroborate_detachment(self):
        # hi3d's shape: a body plus small extra pieces its judge tolerates.
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(1.30, 1.40, 0.0, 0.10, 0.0, 0.10)
        b.box(1.30, 1.40, 0.30, 0.40, 0.0, 0.10)
        pts, faces = b.build()
        with tempfile.TemporaryDirectory() as d:
            ctx = cor.load_context(glb.write_glb(Path(d) / "extra.glb", pts, faces), self.reference)
        results = self.settle("Parts of the mesh appear detached.", ctx)
        mine = [r for r in results if r["class"] == "detachment"]
        self.assertEqual(mine[0]["outcome"], cor.REFUTED, mine[0])
        self.assertGreaterEqual(mine[0]["measurements"]["largest_share"], 0.6)


    def test_proportion_corroborates_against_the_declared_measure(self):
        gates = proportion.gates_for({"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]})
        wide = self.settle("The head is too wide.", self.ctx_wide, gates=gates)
        mine = [r for r in wide if r["class"] == "proportion"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])
        held = self.settle("The head is too wide.", self.ctx, gates=gates)
        mine = [r for r in held if r["class"] == "proportion"]
        self.assertEqual(mine[0]["outcome"], cor.REFUTED, mine[0])

    # -- the cited view's own measure (issue #2176) ----------------------
    #
    # The diagnosis record: a leg claim citing the side views was
    # refuted on the combined failure list — "the declared thigh
    # measure reads inside its band" — while the side view's own
    # verdict had taken no measure at all (its silhouette had no
    # ribcage to measure; its failure list carried tokens no
    # measurement earned). A settlement now rests only on a view
    # whose measure was successfully taken, and a claim citing a
    # view settles on that view alone. These tests seed the verdict
    # cache with hand-built per-view verdicts in check_glb's own
    # shapes: a taken view carries its chest reading; an untaken
    # one (closed, skipped or panel) carries blank readings.

    def _gates_ctx(self, front, side):
        gates = proportion.gates_for({"measures": [
            {"id": "head", "view": "front", "min": 0.2, "max": 0.6},
            {"id": "head", "view": "side", "min": 0.2, "max": 0.6},
            {"id": "thigh", "view": "front", "min": 0.2, "max": 0.8},
            {"id": "thigh", "view": "side", "min": 0.2, "max": 0.8}]})
        failed = [f"front {t}" for t in front["failed"]] + \
                 [f"side {t}" for t in side["failed"]]
        verdict = {"ok": not failed, "reason": "seeded", "failed": failed,
                   "front": front, "side": side}
        return gates, {"_glb_verdict": (gates, verdict)}

    @staticmethod
    def _taken(view, failed=()):
        return {"ok": not failed, "view": view, "failed": list(failed),
                "reason": f"{view} head 0.50 thigh 0.30 calf 0.20",
                "head_ratio": 0.5, "thigh_ratio": 0.3, "calf_ratio": 0.2,
                "aspect_ratio": 0.4, "head_px": 40, "chest_px": 80,
                "thigh_px": 24, "calf_px": 16}

    @staticmethod
    def _untaken(view, failed=()):
        return {"ok": False, "view": view, "failed": list(failed),
                "reason": "no ribcage to measure",
                "head_ratio": 0.0, "thigh_ratio": 0.0, "calf_ratio": 0.0,
                "aspect_ratio": 0.0, "head_px": 0, "chest_px": 0,
                "thigh_px": 0, "calf_px": 0}

    def test_a_side_view_claim_is_not_refuted_on_an_untaken_side_measure(self):
        # The diagnosis shape: the front thigh measure taken and
        # passing, the side view unmeasured — its failure list
        # carries the head's and thigh's high tokens unearned.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._untaken("side", ["head_wide", "thigh_thick"]))
        claim = {"class": "proportion", "part": "leg", "direction": "low",
                 "view": "side", "side": None, "text": "legs too short in the side views"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.INDETERMINATE, r)
        self.assertEqual(r["measurements"]["view"], "side")
        self.assertIs(r["measurements"]["view_consulted"], False)

    def test_a_side_view_claim_settles_on_the_side_views_own_measure(self):
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side"))
        claim = {"class": "proportion", "part": "leg", "direction": "low",
                 "view": "side", "side": None, "text": "legs too short in the side views"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIs(r["measurements"]["view_consulted"], True)
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["thigh_thin"]))
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertIs(r["measurements"]["view_consulted"], True)

    def test_a_side_view_claim_is_not_settled_by_the_front_views_measure(self):
        # The front measure fails while the cited side measure
        # stands taken and passing: the claim is about the side
        # view, and only the side view's evidence settles it.
        gates, ctx = self._gates_ctx(self._taken("front", ["thigh_thin"]),
                                     self._taken("side"))
        claim = {"class": "proportion", "part": "leg", "direction": "low",
                 "view": "side", "side": None, "text": "legs too short in the side views"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIs(r["measurements"]["view_consulted"], True)

    def test_a_viewless_claim_rests_only_on_views_that_took_the_measure(self):
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._untaken("side", ["head_wide", "thigh_thick"]))
        claim = {"class": "proportion", "part": "leg", "direction": "high",
                 "view": None, "side": None, "text": "legs too thick"}
        r = cor.check_claim(claim, ctx, gates=gates)
        # The untaken side's unearned thigh_thick token corroborates
        # nothing; the taken front measure reads inside its band.
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertEqual(r["measurements"]["views_consulted"], ["front"])

    def test_a_claim_citing_a_view_the_gates_do_not_declare_abstains(self):
        gates, ctx = self._gates_ctx(self._taken("front"), self._taken("side"))
        claim = {"class": "proportion", "part": "leg", "direction": "low",
                 "view": "back", "side": None, "text": "legs too short in the back view"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.INDETERMINATE, r)
        self.assertIs(r["measurements"]["view_consulted"], False)

    def test_the_diagnosis_sentence_abstains_on_an_untaken_side_measure(self):
        # The reviewer's own sentence from the #2176 diagnosis,
        # classified by production classify() and settled end to end.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._untaken("side", ["head_wide", "thigh_thick"]))
        results = cor.corroborate(
            "The legs are too short in the side views compared to the reference, "
            "making them appear undersized.", ctx, gates=gates)
        mine = [r for r in results if r["class"] == "proportion"]
        self.assertEqual(len(mine), 1, results)
        self.assertEqual(mine[0]["part"], "leg")
        self.assertEqual(mine[0]["view"], "side")
        self.assertEqual(mine[0]["outcome"], cor.INDETERMINATE, mine[0])

    # -- the direction cure (issue #2340, iteration 4) -------------------
    #
    # The convicted shape, from the mesh tuning corpus v1's recorded
    # settlements: a head claim (direction=low) citing the side view
    # settled REFUTED — "the declared head measure reads inside its
    # band" — on measurements carrying failed=['head_wide']: the
    # measure had failed, as the opposite direction token. A claim
    # whose cited measure fails as the opposite token now settles
    # direction_contradiction, its own outcome; the inside-band
    # prose issues only where the cited measure carries no failure
    # token of its own. These tests seed the recorded shapes: B5 is
    # corpus entry defect-proportion-body (claim low, side measure
    # failed head_wide), B6 defect-proportion-smooth (claim high,
    # settled view-less on the side failure).


    def test_a_claim_failing_as_the_opposite_token_is_a_direction_contradiction(self):
        # B5's recorded shape, all three readings identical.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["head_wide"]))
        claim = {"class": "proportion", "part": "head", "direction": "low",
                 "view": "side", "side": None, "text": "the head is too small"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.DIRECTION_CONTRADICTION, r)
        self.assertIs(r["measurements"]["view_consulted"], True)
        self.assertEqual(r["measurements"]["failed"], ["head_wide"])
        self.assertIn("head_wide", r["reason"])
        self.assertNotIn("inside its band", r["reason"])

    def test_the_flipped_claim_on_the_same_measure_corroborates(self):
        # B5 flipped (low -> high): the same failure is the claim's
        # own token, and the settlement is a corroboration.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["head_wide"]))
        claim = {"class": "proportion", "part": "head", "direction": "high",
                 "view": "side", "side": None, "text": "the head is too wide"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)

    def test_a_viewless_claim_failing_as_its_own_token_corroborates(self):
        # B6's recorded shape: claim high, view-less, the side
        # measure failed head_wide, the front measure clean.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["head_wide"]))
        claim = {"class": "proportion", "part": "head", "direction": "high",
                 "view": None, "side": None, "text": "the head is too wide"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)

    def test_the_flipped_viewless_claim_is_a_direction_contradiction(self):
        # B6 flipped (high -> low) on the same verdicts.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["head_wide"]))
        claim = {"class": "proportion", "part": "head", "direction": "low",
                 "view": None, "side": None, "text": "the head is too small"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.DIRECTION_CONTRADICTION, r)
        self.assertEqual(r["measurements"]["views_consulted"], ["front", "side"])
        self.assertNotIn("inside its band", r["reason"])

    def test_a_clean_measure_still_refutes_with_its_band_prose(self):
        # The corpus's clean cases (the good entries' head claims,
        # the headless entry's leg claim): the cited measure taken
        # and carrying no failure — a clean refutation, unchanged.
        gates, ctx = self._gates_ctx(self._taken("front"), self._taken("side"))
        claim = {"class": "proportion", "part": "head", "direction": "low",
                 "view": "side", "side": None, "text": "the head is too small"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIn("reads inside its band", r["reason"])

    def test_another_measures_failure_does_not_contradict_the_cited_measure(self):
        # The contradiction is scoped to the cited measure's own
        # tokens: the side view's failure list carries the thigh's
        # low token, the head measure itself reads clean.
        gates, ctx = self._gates_ctx(self._taken("front"),
                                     self._taken("side", ["thigh_thin"]))
        claim = {"class": "proportion", "part": "head", "direction": "low",
                 "view": "side", "side": None, "text": "the head is too small"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIn("reads inside its band", r["reason"])

    def test_a_corroboration_on_any_view_precedes_a_contradiction(self):
        # View-less precedence: the front measure fails as the
        # claim's own token, the side as the opposite — the claim is
        # corroborated on the front before any contradiction reads.
        gates, ctx = self._gates_ctx(self._taken("front", ["head_narrow"]),
                                     self._taken("side", ["head_wide"]))
        claim = {"class": "proportion", "part": "head", "direction": "low",
                 "view": None, "side": None, "text": "the head is too small"}
        r = cor.check_claim(claim, ctx, gates=gates)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)

    def test_a_duplicated_head_corroborates(self):
        results = self.settle("The figure has two heads.", self.ctx_two_heads)
        mine = [r for r in results if r["class"] == "duplicated_part"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])
        held = self.settle("The figure has two heads.", self.ctx)
        mine = [r for r in held if r["class"] == "duplicated_part"]
        self.assertEqual(mine[0]["outcome"], cor.REFUTED, mine[0])

    def test_a_removed_arm_corroborates_missing_part(self):
        results = self.settle("The right arm is missing.", self.ctx_armless)
        mine = [r for r in results if r["class"] == "missing_part"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])

    def test_a_panel_corroborates(self):
        results = self.settle("A flat panel is attached behind the figure.", self.ctx_panel)
        mine = [r for r in results if r["class"] == "panel"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED, mine[0])
        held = self.settle("A flat panel is attached behind the figure.", self.ctx)
        mine = [r for r in held if r["class"] == "panel"]
        self.assertEqual(mine[0]["outcome"], cor.REFUTED, mine[0])

    # -- the corroboration standard (#2626) ----------------------------

    def test_a_missing_part_claim_abstains_on_a_panelled_mesh(self):
        # The object rule: the panelled figure's head stands, but its
        # front silhouette is the plaque's outline — the head step
        # reads the rectangle's top (1.0) and corroborated the
        # standing head as missing at two bars. On a panelled mesh
        # the missing-part check abstains, naming the panel verdict;
        # the structural channel raises no part suspicion from the
        # plaque's outline either.
        results = self.settle("The head is missing.", self.ctx_panel)
        mine = [r for r in results if r["class"] == "missing_part"]
        self.assertEqual(mine[0]["outcome"], cor.INDETERMINATE, mine[0])
        self.assertIn("panel", mine[0]["reason"])
        fired = cor.structural_suspicions(self.ctx_panel, declared_parts=DECLARED)
        self.assertEqual([s for s in fired if s["class"] in ("missing_part", "duplicated_part")], [])

    def test_the_channel_raises_a_distribution_duplication_side_named(self):
        # A detached copy of the extended arm, standing further
        # right: the arm band holds two masses, both on the right,
        # under a total at the declared count. The un-sided claim
        # still refutes on the total (the claim-form doctrine,
        # #2140); the structural channel raises its finding in the
        # form its evidence supports — the duplication, side-named.
        b = _Builder()
        for name, box in PARTS.items():
            b.box(*box)
        b.box(1.10, 1.65, 1.30, 1.45, -0.05, 0.05)
        pos, faces = b.build()
        ctx = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "armcopy.glb", pos, faces), self.reference)
        results = self.settle("The figure has two arms.", ctx)
        mine = [r for r in results if r["class"] == "duplicated_part"]
        self.assertEqual(mine[0]["outcome"], cor.REFUTED, mine[0])
        fired = cor.structural_suspicions(ctx, declared_parts=DECLARED)
        dup = [s for s in fired if s["class"] == "duplicated_part" and s["part"] == "arm"]
        self.assertEqual(len(dup), 1, fired)
        self.assertEqual(dup[0]["side"], "right", dup[0])

    # -- the voiding leg's substance rule (#2640) ------------------------

    _GATED_DUP = {"class": "duplicated_part", "part": "arm", "side": None,
                  "direction": None, "view": "side",
                  "text": "two arms are shown in the side view"}

    def test_a_duplication_settles_on_its_substance_behind_the_gate(self):
        # The entry declares no parts, so the gate bars the part
        # verdict — but the claim's substance, arm material
        # standing in a separated piece, is read in the piece
        # form: the claim settles counted and refuted, the
        # misclassification named, the substance recorded.
        r = cor.check_claim(dict(self._GATED_DUP), self.ctx_slab,
                            declared_parts=[])
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        substance = r["measurements"].get("substance")
        self.assertIsNotNone(substance, r)
        self.assertEqual(substance["form"], "separated_piece")
        self.assertGreaterEqual(substance["largest_separated_share"],
                                cor._SEPARATED_SUBSTANCE_MIN_SHARE)
        self.assertIn("separated piece", r["reason"])

    def test_the_gate_still_abstains_where_no_piece_carries_the_part(self):
        # The whole figure stands in one piece: no separated
        # piece carries the arm, the substance cannot be named,
        # and the gate's abstention stands exactly as before.
        r = cor.check_claim(dict(self._GATED_DUP), self.ctx,
                            declared_parts=[])
        self.assertEqual(r["outcome"], cor.INDETERMINATE, r)
        self.assertNotIn("substance", r["measurements"])

    def test_the_gate_is_the_only_door_to_the_piece_read(self):
        # With the part declared the count verdict governs, as
        # before — on this fixture it refutes (the band's masses
        # read at the declared count) — and the piece read never
        # runs: no substance mark, no separated-piece reason.
        claim = dict(self._GATED_DUP, view="front")
        r = cor.check_claim(claim, self.ctx_slab, declared_parts=DECLARED)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertNotIn("substance", r["measurements"])
        self.assertNotIn("separated piece", r["reason"])
    # -- presence before shortfall (#2620) -----------------------------

    @staticmethod
    def _profile(thirds, reaches):
        """A synthetic profile from per-band (left, centre, right)
        occupancy thirds and (left_reach, right_reach) pairs."""
        return {"bands": [
            {"band": b, "width_share": 0.5, "mass_share": 0.1,
             "width_units": 0.5, "left": thirds[b][0], "centre": thirds[b][1],
             "right": thirds[b][2], "left_reach": reaches[b][0],
             "right_reach": reaches[b][1]}
            for b in range(10)],
            "height": 100, "width": 100, "bbox": [0, 0, 100, 100]}

    def test_a_posed_arm_refutes_on_its_presence(self):
        # Specimen 1 in the v2 read's own numbers: defect-limb-
        # hunyuan's right arm hangs where the reference's extends —
        # reach gap 0.08 over the gone line — while the arm's mass
        # in its region on that side stands at 0.985 of the
        # reference's. The claim settles on the presence: refuted,
        # in both its sided and its un-sided (structural) form.
        ref = self._profile([(0.1, 0.5, 0.40)] * 10, [(0.30, 0.30)] * 10)
        mesh = self._profile([(0.1, 0.5, 0.394)] * 10, [(0.30, 0.22)] * 10)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        for side in ("right", None):
            with self.subTest(side=side):
                r = cor.check_claim(
                    {"class": "missing_part", "part": "arm", "side": side,
                     "direction": None, "view": None, "text": ""}, ctx)
                self.assertEqual(r["outcome"], cor.REFUTED, r)
                self.assertEqual(r["measurements"]["reach_gap"], 0.08)
                self.assertEqual(r["measurements"]["side_presence_ratio"], 0.985)

    def test_a_removed_arm_still_corroborates_on_reach(self):
        # The genuine loss on the same quantities: the reach reads
        # the same 0.08 short, and the arm's mass in its region on
        # that side reads 0.285 of the reference's (defect-
        # fragmented-hunyuan's missing arm) — under the presence
        # line, so the reach settlement stands.
        ref = self._profile([(0.1, 0.5, 0.40)] * 10, [(0.30, 0.30)] * 10)
        mesh = self._profile([(0.1, 0.5, 0.114)] * 10, [(0.30, 0.22)] * 10)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        r = cor.check_claim(
            {"class": "missing_part", "part": "arm", "side": "right",
             "direction": None, "view": None, "text": ""}, ctx)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertIn("reaches 0.08", r["reason"])

    def test_a_recut_presence_read_abstains_and_the_reach_settles(self):
        # The presence read's own failure, in the check's armless
        # figure's measured numbers: the arm is gone, the outline
        # narrows onto the torso, and the claim side's occupancy
        # reads 5.12 of the reference's — the silhouette's own
        # re-cutting, not the arm's presence. Past the presence
        # ceiling the gate abstains, the record carries no presence
        # read, and the reach settlement (gap 0.28) corroborates.
        ref_thirds = ([(0.230, 0.399, 0.000)]
                      + [(0.230, 0.399, 0.000), (0.482, 0.616, 0.240),
                         (1.004, 0.942, 0.481), (1.004, 0.883, 0.000),
                         (0.810, 0.792, 0.000)]
                      + [(0.230, 0.399, 0.000)] * 4)
        mesh_thirds = ([(0.000, 0.769, 0.231)]
                       + [(0.000, 0.769, 0.231), (0.362, 0.778, 0.538),
                          (1.000, 1.000, 1.000), (1.000, 1.000, 1.000),
                          (0.692, 0.933, 0.923)]
                       + [(0.000, 0.769, 0.231)] * 4)
        ref_reach = ([(0.041, 0.114)] + [(0.041, 0.114), (0.236, 0.517),
                                         (0.236, 0.517), (0.236, 0.236),
                                         (0.236, 0.236)]
                     + [(0.041, 0.114)] * 4)
        mesh_reach = ([(0.040, 0.113)] + [(0.040, 0.113), (0.235, 0.235),
                                          (0.235, 0.235), (0.235, 0.235),
                                          (0.235, 0.235)]
                      + [(0.040, 0.113)] * 4)
        ctx = {"front": self._profile(mesh_thirds, mesh_reach),
               "reference": {"profile": self._profile(ref_thirds, ref_reach)}}
        r = cor.check_claim(
            {"class": "missing_part", "part": "arm", "side": "right",
             "direction": None, "view": None, "text": ""}, ctx)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertIn("reaches 0.28", r["reason"])
        self.assertNotIn("side_presence_ratio", r["measurements"])

    def test_centred_legs_refute_on_the_regions_presence(self):
        # Specimens 2–3 in the v2 read's own numbers: defect-
        # proportion-smooth's legs stand centred in their outline —
        # the right third reads 0.109 (leg) and 0.0097 (calf) of the
        # reference's while the region as a whole holds 0.62 and
        # 0.67. Both claims settle on the region's presence:
        # refuted, sided and un-sided alike.
        ref_thirds = [(0.30, 0.10, 0.30)] * 10
        mesh_thirds = ([(0.30, 0.10, 0.30)] * 5
                       + [(0.0761, 0.2289, 0.0774)] * 2
                       + [(0.0076, 0.4581, 0.0029)] * 3)
        ref = self._profile(ref_thirds, [(0.0, 0.0)] * 10)
        mesh = self._profile(mesh_thirds, [(0.0, 0.0)] * 10)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        for part, ratio, presence in (("leg", 0.109, 0.6202), ("calf", 0.0097, 0.6694)):
            for side in ("right", None):
                with self.subTest(part=part, side=side):
                    r = cor.check_claim(
                        {"class": "missing_part", "part": part, "side": side,
                         "direction": None, "view": None, "text": ""}, ctx)
                    self.assertEqual(r["outcome"], cor.REFUTED, r)
                    self.assertAlmostEqual(r["measurements"]["ratio"], ratio, places=3)
                    self.assertAlmostEqual(
                        r["measurements"]["region_presence_ratio"], presence, places=3)

    def test_a_missing_leg_still_corroborates_on_its_third(self):
        # The genuine loss on the same quantities: defect-limb-
        # hunyuan's left leg reads 0.0 in its third and the region
        # as a whole holds 0.36 of the reference's — under the
        # presence line, so the third's settlement stands.
        ref = self._profile([(0.30, 0.10, 0.30)] * 10, [(0.0, 0.0)] * 10)
        mesh = self._profile([(0.0, 0.1023, 0.15)] * 10, [(0.0, 0.0)] * 10)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        for side in ("left", None):
            with self.subTest(side=side):
                r = cor.check_claim(
                    {"class": "missing_part", "part": "leg", "side": side,
                     "direction": None, "view": None, "text": ""}, ctx)
                self.assertEqual(r["outcome"], cor.CORROBORATED, r)
                self.assertEqual(r["measurements"]["ratio"], 0.0)

    # -- a removed arm against an input-silhouette reference (#830) ----

    def _input_silhouette_pair(self, mesh_right_reach, mesh_right_third):
        """The #830 specimen in its filed numbers: the reference is the
        input silhouette (the picture the mesh was built from), whose
        arm occupies ONE of the arm's bands (band 2, reach 0.322
        against the torso line's 0.114), while the generated torso
        sits wider than the reference in every other band. Reaches
        stand at bands 1–5, the arm's region; the thirds carry the
        presence story (the removed mesh's region reads 0.285 of the
        reference's on the claim's side)."""
        ref_reach = ([(0.30, 0.114)] + [(0.30, 0.114), (0.30, 0.322),
                                        (0.30, 0.114), (0.30, 0.114),
                                        (0.30, 0.114)]
                     + [(0.30, 0.114)] * 4)
        mesh_reach = ([(0.30, 0.134)] + [(0.30, mesh_right_reach[0]),
                                         (0.30, mesh_right_reach[1]),
                                         (0.30, mesh_right_reach[2]),
                                         (0.30, mesh_right_reach[3]),
                                         (0.30, mesh_right_reach[4])]
                      + [(0.30, 0.134)] * 4)
        ref_thirds = [(0.1, 0.5, 0.40)] * 10
        mesh_thirds = ([(0.1, 0.5, 0.40)] + [(0.1, 0.5, mesh_right_third)] * 5
                       + [(0.1, 0.5, 0.40)] * 4)
        return (self._profile(mesh_thirds, mesh_reach),
                self._profile(ref_thirds, ref_reach))

    def test_a_whole_mesh_refutes_a_missing_arm_against_its_input(self):
        # The whole generated mesh reaches past the reference in the
        # arm's one band (0.354 against 0.322): the claim is refuted.
        mesh, ref = self._input_silhouette_pair(
            [0.134, 0.354, 0.354, 0.146, 0.146], 0.40)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        r = cor.check_claim(
            {"class": "missing_part", "part": "arm", "side": "right",
             "direction": None, "view": None, "text": ""}, ctx)
        self.assertEqual(r["outcome"], cor.REFUTED, r)

    def test_a_removed_arm_corroborates_against_its_input_silhouette(self):
        # The arm removed by a plane cut at the torso's own edge: the
        # reach in the reference's arm band falls 0.354 → 0.159 while
        # the torso bands stand as they stood. The standing quartile
        # read lands on a torso band (−0.020) and refutes; the claim
        # must corroborate — a missing arm on a real workflow mesh,
        # judged against the picture it was built from.
        mesh, ref = self._input_silhouette_pair(
            [0.134, 0.159, 0.159, 0.146, 0.146], 0.114)
        ctx = {"front": mesh, "reference": {"profile": ref}}
        r = cor.check_claim(
            {"class": "missing_part", "part": "arm", "side": "right",
             "direction": None, "view": None, "text": ""}, ctx)
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertEqual(r["measurements"]["reach_gap"], 0.163)

    # -- the panel verdict rides the context (#2321) -------------------

    _PANEL_CLAIM = {"class": "panel", "part": None, "side": None,
                    "direction": None, "view": None, "text": ""}

    def test_the_panel_verdict_is_the_path_verdict(self):
        # Outcome-identity: the verdict read off the context's own
        # front raster is the verdict the pre-fix code returns on the
        # same mesh — a context carrying nothing but the path settles
        # through proportion.panel_verdict itself. Both a panel mesh
        # (verdict stands) and a figure mesh (verdict None) are read.
        for ctx in (self.ctx_panel, self.ctx):
            with self.subTest(path=ctx["path"]):
                via_context = cor.check_panel(self._PANEL_CLAIM,
                                              cor.load_context(ctx["path"]))
                via_path = cor.check_panel(self._PANEL_CLAIM, {"path": ctx["path"]})
                self.assertEqual(via_context, via_path)

    def test_the_panel_verdict_is_computed_once_per_context(self):
        ctx = cor.load_context(self.ctx_panel["path"])
        with mock.patch.object(proportion, "panel_verdict_from_raster",
                               wraps=proportion.panel_verdict_from_raster) as from_raster, \
             mock.patch.object(proportion, "panel_verdict",
                               wraps=proportion.panel_verdict) as by_path:
            first = cor.check_panel(self._PANEL_CLAIM, ctx)
            for _ in range(10):
                self.assertEqual(cor.check_panel(self._PANEL_CLAIM, ctx), first)
        self.assertEqual(from_raster.call_count, 1)
        self.assertEqual(by_path.call_count, 0)
        # A context without the raster falls back to the path verdict,
        # memoised the same way: one computation, however many claims.
        bare = {"path": self.ctx_panel["path"]}
        with mock.patch.object(proportion, "panel_verdict",
                               wraps=proportion.panel_verdict) as by_path:
            first = cor.check_panel(self._PANEL_CLAIM, bare)
            for _ in range(10):
                self.assertEqual(cor.check_panel(self._PANEL_CLAIM, bare), first)
        self.assertEqual(by_path.call_count, 1)
        self.assertIn("_panel_verdict", bare)

    # -- the panel determination (#2666) -------------------------------

    def test_the_panel_determination_corroborates_where_the_verdict_stands(self):
        # The determination is the verdict, raised as a measurement:
        # on the panelled mesh it corroborates carrying the verdict's
        # own measurements, and its record states the measured fact
        # in the same words check_panel settles a narration claim
        # with on the same mesh.
        det = cor.panel_determination(self.ctx_panel)
        self.assertEqual(det["outcome"], cor.CORROBORATED)
        self.assertGreaterEqual(det["measurements"]["fill"], 0.90)
        self.assertGreaterEqual(det["measurements"]["cover"], 0.40)
        settled = cor.check_panel(self._PANEL_CLAIM, self.ctx_panel)
        self.assertEqual(det["reason"], settled["reason"])
        self.assertEqual(det["measurements"], settled["measurements"])

    def test_the_panel_determination_refutes_a_figure(self):
        # A figure's front projection does not fill its outline: the
        # verdict does not stand, and the determination refutes —
        # a measured negative, never an abstention.
        det = cor.panel_determination(self.ctx)
        self.assertEqual(det["outcome"], cor.REFUTED)
        settled = cor.check_panel(self._PANEL_CLAIM, self.ctx)
        self.assertEqual(det["reason"], settled["reason"])

    def test_a_long_judging_reports_its_progress(self):
        seen = []
        text = " ".join(["A flat panel is attached behind the figure."] * 60)
        settled = cor.corroborate(text, self.ctx_panel,
                                  progress=lambda done, total: seen.append((done, total)))
        self.assertEqual(len(settled), 60)
        self.assertEqual(seen, [(25, 60), (50, 60), (60, 60)])

    def test_a_short_judging_stays_silent(self):
        seen = []
        cor.corroborate("A flat panel is attached behind the figure.", self.ctx_panel,
                        progress=lambda done, total: seen.append((done, total)))
        self.assertEqual(seen, [])

    # -- the opt-in rule -------------------------------------------------

    def test_no_declared_structure_no_part_verdict(self):
        results = self.settle("The model is missing a head.", self.ctx_headless,
                              declared_parts=["leg"])
        mine = [r for r in results if r["class"] == "missing_part"]
        self.assertEqual(mine[0]["outcome"], cor.INDETERMINATE, mine[0])
        # The structural source's part legs stay silent without a
        # declaration. Its occupancy leg is not a part verdict — it
        # runs on the reference alone (issue #2010) — and finds no
        # break in this construction, whose bands re-cut over the
        # shorter body.
        for declared in (None, []):
            fired = cor.structural_suspicions(self.ctx_headless, declared_parts=declared)
            self.assertEqual([s for s in fired if s["class"] != "occupancy_break"], [])

    # -- the occupancy leg: reference-relative, not declaration-relative (#2010)

    # --- the J3 read's settler fixes (#2140, #2142-#2145) ---

    def one(self, sentence, ctx, cls_name, **kw):
        results = self.settle(sentence, ctx, **kw)
        mine = [r for r in results if r["class"] == cls_name]
        self.assertEqual(len(mine), 1, f"{sentence!r}: {results}")
        return mine[0]

    def test_two_legs_on_a_sound_figure_is_not_a_duplication(self):
        # #2140: the whole-band count corroborated "two legs" on a
        # sound figure wherever no reference spoke. The count now
        # reads against an expectation — the reference's own count,
        # or the part's declared count without one.
        for ctx in (self.ctx, self.ctx_bare):
            r = self.one("The figure has two legs.", ctx, "duplicated_part")
            self.assertEqual(r["outcome"], cor.REFUTED, r)
            self.assertEqual(r["measurements"]["mesh_masses"], 2)
            self.assertEqual(r["measurements"]["mesh_side_masses"], {"left": 1, "right": 1})

    def test_two_calves_reference_free_is_not_a_duplication(self):
        # #2140's probe cases, at the action families' declared set.
        declared = ["head", "leg", "calf"]
        for text in ("The figure has two calves.",
                     "A second calf is growing beside the first."):
            r = self.one(text, self.ctx_bare, "duplicated_part", declared_parts=declared)
            self.assertEqual(r["outcome"], cor.REFUTED, r)

    def test_a_third_leg_corroborates_against_the_reference_count(self):
        # #2140's mirror face: three masses against the reference's
        # two abstained under a reason that misstated the measurements.
        b = _Builder()
        for box in PARTS.values():
            b.box(*box)
        b.box(-0.55, -0.35, 0.0, 0.90, -0.10, 0.10)
        pos, faces = b.build()
        ctx = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "threelegs.glb", pos, faces), self.reference)
        r = self.one("The figure has an extra leg.", ctx, "duplicated_part")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertEqual(r["measurements"]["mesh_masses"], 3)
        self.assertEqual(r["measurements"]["reference_masses"], 2)

    def test_a_merged_reference_does_not_lower_the_duplication_expectation(self):
        # DD #2607: both headless entries of the v2 set carried a
        # structural duplication corroboration — "2 separated
        # masses against 1, the reference's count" — because the
        # reference's two legs merge into one raster mass. The
        # expectation now floors at the declared count: the
        # reference's count raises it, never lowers it.
        mp, mf = figure(leg_l=(-0.30, 0.0, 0.0, 0.90, -0.10, 0.10),
                        leg_r=(0.0, 0.30, 0.0, 0.90, -0.10, 0.10))
        mask = proportion._raster([tuple(p) for p in mp.tolist()],
                                  [tuple(f) for f in mf.tolist()], 0, 180)
        img = Image.new("L", (180, 180), 255)
        px = img.load()
        for y in range(180):
            for x in range(180):
                if mask[y * 180 + x]:
                    px[x, y] = 0
        merged_ref = Path(self.dir.name) / "reference-merged.png"
        img.resize((360, 360), Image.NEAREST).save(merged_ref)
        ctx = cor.load_context(self.whole, merged_ref)
        r = self.one("The figure has two legs.", ctx, "duplicated_part")
        self.assertEqual(r["measurements"]["reference_masses"], 1, r)
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertTrue(r["measurements"]["expectation_floored"], r)
        # The floor is a floor, not a blindfold: a third leg still
        # corroborates against the same merged reference.
        b = _Builder()
        for box in PARTS.values():
            b.box(*box)
        b.box(-0.55, -0.35, 0.0, 0.90, -0.10, 0.10)
        pos, faces = b.build()
        ctx3 = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "threelegs-merged.glb",
                          pos, faces), merged_ref)
        r = self.one("The figure has two legs.", ctx3, "duplicated_part")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertEqual(r["measurements"]["mesh_masses"], 3)

    def test_the_extra_part_class_is_named_and_carries_its_noun(self):
        # DD #2607: the #2555 proof bar's hat sentence classified
        # as panel alone and was refuted by the panel check. It now
        # raises extra_part, carries the noun it names, and raises
        # no panel claim from its locus word.
        claims = cor.classify(
            "The hat is an extra part not in the reference — it appears "
            "in panels 1-5 and is missing in panel 6, where only the hat "
            "is shown, but the reference has no hat")
        self.assertEqual([c["class"] for c in claims], ["extra_part"])
        self.assertEqual(claims[0]["extra"], "hat")
        self.assertIsNone(claims[0]["part"])
        # A part word anchors the claim, and the marker — not the
        # "extra" wording alone — routes it: without a reference
        # marker the same wording stays duplicated_part's.
        claims = cor.classify("The mesh carries an extra tail; the reference has no tail")
        self.assertEqual([c["class"] for c in claims], ["extra_part"])
        self.assertEqual(claims[0]["part"], "tail")
        claims = cor.classify("The figure has an extra leg.")
        self.assertEqual([c["class"] for c in claims], ["duplicated_part"])
        # A panel claim with substance of its own still raises
        # beside an extra-part claim in the same sentence.
        claims = cor.classify(
            "A plaque stands behind the figure, an extra panel not in the reference")
        self.assertEqual({c["class"] for c in claims}, {"extra_part", "panel"})

    def test_an_extra_part_claim_settles_on_the_mass_read(self):
        # On the wide-headed figure the top bands carry the mass
        # excess; on the sound figure the same sentence refutes.
        r = self.one("The hat is an extra part not in the reference, "
                     "but the reference has no hat", self.ctx_wide, "extra_part")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        r = self.one("The hat is an extra part not in the reference, "
                     "but the reference has no hat", self.ctx, "extra_part")
        self.assertEqual(r["outcome"], cor.REFUTED, r)

    def test_the_determination_head_leg_is_a_conjunction(self):
        # DD #2607: either quantity alone reads over its line on
        # sound entries — the slab goods' head steps, the
        # big-headed goods' occupancies — so the head leg wants
        # both. Synthetic profiles in the v2 read's own numbers.
        def profile(widths, masses, centre):
            return {"bands": [
                {"band": b, "width_share": widths[b], "mass_share": masses[b],
                 "width_units": widths[b], "left": centre[b], "centre": centre[b],
                 "right": centre[b], "left_reach": 0.0, "right_reach": 0.0}
                for b in range(10)],
                "height": 100, "width": 100, "bbox": [0, 0, 100, 100]}

        ref = profile([0.3832, 0.4579, 1.0] + [0.59] * 7,
                      [0.0679, 0.0727, 0.1933] + [0.095] * 7,
                      [0.5381, 0.5381] + [0.5] * 8)
        disc = profile([0.5, 0.6136, 1.0] + [0.59] * 7,
                       [0.0816, 0.0888, 0.1897] + [0.095] * 7,
                       [0.6744, 0.6744] + [0.5] * 8)
        slab = profile([0.71, 0.85, 1.0] + [0.59] * 7,
                       [0.0679, 0.0727, 0.1933] + [0.095] * 7,
                       [0.5381, 0.5381] + [0.5] * 8)
        ctx = {"front": disc, "reference": {"profile": ref}}
        det = cor.proportion_determination(ctx)
        self.assertEqual(det["outcome"], cor.CORROBORATED, det)
        self.assertEqual(det["measurements"]["part"], "head")
        ctx = {"front": slab, "reference": {"profile": ref}}
        det = cor.proportion_determination(ctx)
        self.assertEqual(det["outcome"], cor.REFUTED, det)
        self.assertGreater(det["measurements"]["head_step_ratio"], 1.25)
        self.assertLess(det["measurements"]["head_occupancy_ratio"], 1.20)
        ctx = {"front": ref, "reference": {"profile": ref}}
        det = cor.proportion_determination(ctx)
        self.assertEqual(det["outcome"], cor.REFUTED, det)
        det = cor.proportion_determination({"front": ref, "reference": None})
        self.assertEqual(det["outcome"], cor.INDETERMINATE, det)

    def test_the_determination_sets_the_head_read_aside_where_the_head_is_absent(self):
        # DD #2627: the headless entries of the v2 set corroborated
        # an oversized head at both bars — head step 3.6283,
        # occupancy 1.5343, bands 0–1 at 2.109 and 2.0743 — on
        # silhouettes whose tops are shoulder-wide: the missing-
        # part check's own head test settles the head absent on
        # the same step read (mesh step at or over the gone line
        # against a reference showing a distinct head). The
        # determination now sets the head read aside: the head
        # leg does not fire, the head's bands' excess is recorded
        # as set aside rather than counted, and the verdict
        # settles on the bands that remain. Synthetic profiles in
        # the v2 read's own numbers.
        def profile(widths, masses, centre):
            return {"bands": [
                {"band": b, "width_share": widths[b], "mass_share": masses[b],
                 "width_units": widths[b], "left": centre[b], "centre": centre[b],
                 "right": centre[b], "left_reach": 0.0, "right_reach": 0.0}
                for b in range(10)],
                "height": 100, "width": 100, "bbox": [0, 0, 100, 100]}

        ref = profile([0.3832, 0.4579, 1.0] + [0.59] * 7,
                      [0.0679, 0.0727, 0.1933] + [0.095] * 7,
                      [0.5381, 0.5381] + [0.5] * 8)
        headless = profile([1.5, 1.6614, 1.0] + [0.59] * 7,
                           [0.1432, 0.1508, 0.1897] + [0.095] * 7,
                           [0.8256, 0.8256] + [0.5] * 8)
        det = cor.proportion_determination(
            {"front": headless, "reference": {"profile": ref}})
        self.assertEqual(det["outcome"], cor.REFUTED, det)
        self.assertEqual(det["measurements"]["head_premise"], "absent")
        self.assertEqual(det["measurements"]["excess_bands"], [])
        self.assertEqual(
            [e["band"] for e in det["measurements"]["head_bands_set_aside"]],
            [0, 1])
        self.assertIsNone(det["measurements"]["part"])
        self.assertIn("set aside", det["reason"])
        # The gate is the head's, not the silhouette's: an excess
        # outside the head's bands still corroborates on the same
        # headless profile, under its own part.
        fat_leg = profile([1.5, 1.6614, 1.0] + [0.59] * 7,
                          [0.1432, 0.1508, 0.1897, 0.095, 0.095, 0.171]
                          + [0.095] * 4,
                          [0.8256, 0.8256] + [0.5] * 8)
        det = cor.proportion_determination(
            {"front": fat_leg, "reference": {"profile": ref}})
        self.assertEqual(det["outcome"], cor.CORROBORATED, det)
        self.assertNotEqual(det["measurements"]["part"], "head")

    def test_the_determination_reads_a_between_the_lines_head_as_a_head(self):
        # DD #2627: the gate's edge is the gone line, not the held
        # line. The duplicated construction's mesh head step reads
        # 0.8624 — between the lines, where the missing-part check
        # itself abstains — and its corroboration stands on the
        # band leg (bands 0–1 at 1.7172 and 1.9298, the second
        # head's mass). The gate does not reach it: no premise is
        # recorded failed, and the claim stands with part head.
        def profile(widths, masses, centre):
            return {"bands": [
                {"band": b, "width_share": widths[b], "mass_share": masses[b],
                 "width_units": widths[b], "left": centre[b], "centre": centre[b],
                 "right": centre[b], "left_reach": 0.0, "right_reach": 0.0}
                for b in range(10)],
                "height": 100, "width": 100, "bbox": [0, 0, 100, 100]}

        ref = profile([0.3832, 0.4579, 1.0] + [0.59] * 7,
                      [0.0679, 0.0727, 0.1933] + [0.095] * 7,
                      [0.5381, 0.5381] + [0.5] * 8)
        doubled = profile([0.80, 0.8624, 1.0] + [0.59] * 7,
                          [0.1166, 0.1403, 0.1897] + [0.095] * 7,
                          [0.215, 0.215] + [0.5] * 8)
        det = cor.proportion_determination(
            {"front": doubled, "reference": {"profile": ref}})
        self.assertEqual(det["outcome"], cor.CORROBORATED, det)
        self.assertEqual(det["measurements"]["part"], "head")
        self.assertNotIn("head_premise", det["measurements"])

    def test_the_determination_abstains_on_a_panelled_mesh(self):
        # DD #2627, the object rule at the determination: the
        # panelled figure's front silhouette is the plaque's
        # outline — its head step reads the rectangle's top and
        # corroborated an oversized head at the #2607 bar. Where
        # the panel verdict stands on the mesh, the determination
        # reads indeterminate, naming the verdict, as the
        # missing-part check does (DD #2626).
        det = cor.proportion_determination(self.ctx_panel)
        self.assertEqual(det["outcome"], cor.INDETERMINATE, det)
        self.assertIn("panel", det["reason"])
        self.assertIn("fill", det["measurements"])

    def test_a_side_claim_settles_on_its_own_side(self):
        # #2140: the claim's recorded side is read. Two legs both on
        # the left: the side claim corroborates per-side while the
        # un-sided count claim refutes on the total.
        b = _Builder()
        for name, box in PARTS.items():
            if name != "leg_r":
                b.box(*box)
        b.box(-0.55, -0.35, 0.0, 0.90, -0.10, 0.10)
        pos, faces = b.build()
        ctx = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "twoleft.glb", pos, faces), self.reference)
        r = self.one("The left leg is duplicated.", ctx, "duplicated_part")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertEqual(r["measurements"]["mesh_side_masses"], {"left": 2, "right": 0})
        r = self.one("The figure has two legs.", ctx, "duplicated_part")
        self.assertEqual(r["outcome"], cor.REFUTED, r)

    def test_a_leg_pose_claim_is_settled_by_the_legs(self):
        # #2142: pose read the arm occupancy whatever part the claim
        # named. The legs' claim now settles on the legs' own pattern.
        r = self.one("The legs' pose does not match the reference.", self.ctx, "pose")
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIn("leg", r["reason"])
        self.assertIn("reference_leg_occupancy", r["measurements"])
        self.assertNotIn("reference_arm_occupancy", r["measurements"])

    def test_a_tail_pose_claim_is_settled_by_the_tail_region(self):
        r = self.one("The tail's pose does not match the reference.", self.ctx, "pose")
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertIn("mesh_tail_occupancy", r["measurements"])

    def test_a_diverged_leg_pattern_corroborates_pose(self):
        pos, faces = figure(leg_l=(0.02, 0.16, 0.0, 0.90, -0.10, 0.10),
                            leg_r=(0.30, 0.44, 0.0, 0.90, -0.10, 0.10))
        ctx = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "legsright.glb", pos, faces), self.reference)
        r = self.one("The legs' pose does not match the reference.", ctx, "pose")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)

    def test_a_named_arm_thinness_claim_is_not_settled_by_the_body(self):
        # #2143: a part-scoped claim abstains where the part's region
        # is the torso's, instead of settling on whole-body widths.
        r = self.one("The left arm is paper-thin.", self.ctx, "thinness")
        self.assertEqual(r["outcome"], cor.INDETERMINATE, r)
        self.assertIn("torso", r["reason"])

    def test_leg_thinness_settles_on_the_legs_own_region(self):
        r = self.one("The legs are paper-thin.", self.ctx, "thinness")
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertEqual(r["measurements"]["occupancy_ratio"], 1.0)
        pos, faces = figure(leg_l=(-0.20, -0.15, 0.0, 0.90, -0.10, 0.10),
                            leg_r=(0.15, 0.20, 0.0, 0.90, -0.10, 0.10))
        ctx = cor.load_context(
            glb.write_glb(Path(self.dir.name) / "slimlegs.glb", pos, faces), self.reference)
        r = self.one("The legs are paper-thin.", ctx, "thinness")
        self.assertEqual(r["outcome"], cor.CORROBORATED, r)
        self.assertLessEqual(r["measurements"]["occupancy_ratio"], 0.45)

    def test_a_part_thinness_claim_without_a_reference_abstains(self):
        r = self.one("The legs are paper-thin.", self.ctx_bare, "thinness")
        self.assertEqual(r["outcome"], cor.INDETERMINATE, r)

    def test_a_view_claim_states_the_view_in_its_record(self):
        # #2144: no check consults the claim's view; the settled
        # record says so instead of leaving the qualifier silent.
        r = self.one("The right arm is missing in the back view.", self.ctx, "missing_part")
        self.assertEqual(r["outcome"], cor.REFUTED, r)
        self.assertEqual(r["measurements"]["view"], "back")
        self.assertIs(r["measurements"]["view_consulted"], False)
        r = self.one("The right arm is missing.", self.ctx_armless, "missing_part")
        self.assertNotIn("view", r["measurements"])

    def test_demanded_detail_names_the_sentences_own_feature(self):
        # #2145: the feature vocabulary matched as words, not
        # substrings — "face" no longer fires inside "surface", and
        # the longest phrase the sentence carries wins.
        for text, feature in (
                ("The surface has no colour.", "colour"),
                ("The surface lacks texture.", "texture"),
                ("The model is missing a head and facial features in all views.",
                 "facial features")):
            claims = [c for c in cor.classify(text) if c["class"] == "demanded_detail"]
            self.assertEqual(len(claims), 1, text)
            self.assertEqual(claims[0]["part"], feature, text)
        r = self.one("The surface has no colour.", self.ctx, "demanded_detail")
        self.assertEqual(r["measurements"]["feature"], "colour")

    def test_occupancy_break_runs_without_declared_parts(self):
        for declared in (None, []):
            with self.subTest(declared=declared):
                fired = cor.structural_suspicions(self.ctx_swamped, declared_parts=declared)
                self.assertTrue(fired)
                for s in fired:
                    self.assertEqual(s["class"], "occupancy_break")
                    self.assertEqual(s["outcome"], cor.CORROBORATED)
                    self.assertIsNone(s["part"])

    def test_occupancy_break_needs_the_reference(self):
        self.assertEqual(cor.structural_suspicions(self.ctx_swamped_bare, declared_parts=[]), [])
        self.assertEqual(cor.structural_suspicions(self.ctx, declared_parts=[]), [])

    def test_no_reference_no_part_verdict(self):
        results = self.settle("The model is missing a head.", self.ctx_bare)
        mine = [r for r in results if r["class"] == "missing_part"]
        self.assertEqual(mine[0]["outcome"], cor.INDETERMINATE, mine[0])


if __name__ == "__main__":
    unittest.main()
