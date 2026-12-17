from tests.helpers import TempDirCase
"""Mesh corroboration in the review path (#799): slice 2 of the #791 build.

The review phase runs against a fake asker, over ledger entries whose
kept mesh is the welded-box figure slice 1's tests built (imported
from there — one connected body in an asymmetric pose, its own front
silhouette as the reference). The recorded pinned-case replies from
the #709 proofs replay through the new path: every manufactured claim
must end recorded as an unverified suspicion with the true
measurements, and no flag may be written. The headless construction
must flag with the reviewer silent — the structural source speaking —
and a machine-failed case must record corroboration's agreement
without gaining a second flag.
"""
import re
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import proportion
from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb
from depthdriver.smoke import artifacts as artifacts_mod
from depthdriver.smoke import cases as cases_mod
from depthdriver.smoke import ledger as ledger_mod
from depthdriver.smoke import notes as notes_mod
from depthdriver.smoke import review as review_mod
from tests.unit.test_mesh_corroborate import _Builder, figure, fragmented, headless
from tests.unit.test_mesh_corroborate import PARTS as FIGURE_BOXES

ALL_YES = "1. Yes\n2. Yes\n3. Yes"

# The recorded pinned-case charges (#709 proofs 1–4 and the #718 fresh
# reading), carried in replies of the #716 contract's shape so each
# parses on the first ask. Every one was measured false on the mesh it
# condemned.
PINNED_REPLIES = [
    "Final Answer: Yes, No, Yes\nThe arms are not symmetrically attached.",
    "Final Answer: Yes, No, Yes\nThe top-view arm does not match the reference. "
    "The left view shows collapsed geometry.",
    "Final Answer: No, No, No\nThe back view shows both arms extended. "
    "The left view is paper-thin and the top view is flat and collapsed.",
    "Final Answer: Yes, No, Yes\nThe hanging arm is a separate, detached piece.",
]


class MeshReview(TempDirCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        pts, faces = figure()
        cls.whole = glb.write_glb(d / "whole.glb", pts, faces)
        hp, hf = headless(pts, faces)
        cls.headless = glb.write_glb(d / "headless.glb", hp, hf)
        fp, ff = fragmented(pts, faces)
        cls.fragmented = glb.write_glb(d / "fragmented.glb", fp, ff)
        # The figure swamped by a base block: a gross occupancy break
        # (the upper bands hold a fraction of the reference's mass
        # there) that names no part — the #2010 construction.
        b = _Builder()
        for _name, box in FIGURE_BOXES.items():
            b.box(*box)
        b.box(-2.0, 2.0, 0.0, 1.0, -2.0, 2.0)
        sp, sf = b.build()
        cls.swamped = glb.write_glb(d / "swamped.glb", sp, sf)
        # The reference picture: the figure's own front silhouette, the
        # way the pinned case's reference matches its mesh.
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

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def setUp(self):
        super().setUp()
        self.base = Path(self.td.name)
        self.ledger_file = self.base / "smoke.json"
        self.notes_file = self.base / "smoke-notes.json"
        self.cases = {c.id: c for c in cases_mod.derive_cases()}

    def _record(self, case_id: str, glb_path: Path, *, verdict: str = "pass") -> dict:
        case = self.cases[case_id]
        key = artifacts_mod.case_key(case_id)
        kept = self.base / "smoke-artifacts" / key / "latest"
        kept.mkdir(parents=True, exist_ok=True)
        (kept / "out.glb").write_bytes(Path(glb_path).read_bytes())
        inputs = self.base / "smoke-artifacts" / key / "inputs"
        inputs.mkdir(parents=True, exist_ok=True)
        (inputs / "ref.png").write_bytes(self.reference.read_bytes())
        entry = {"at": "2026-12-09T10:00:00+00:00", "machine": "testbox", "by": None,
                 "verdict": verdict, "fingerprint": case.fingerprint,
                 "problems": [], "measurements": {}, "notProven": [],
                 "profile": "profile-16gb", "vram_mib": None, "seconds": 1.0,
                 "request": {"prompt": "a standing figure", "negative": None,
                             "seed": cases_mod.SEED, "size": [512, 512],
                             "workflow": "fake", "settings": {}, "models": []},
                 "artifacts": [{"name": "out.glb", "kind": "mesh", "slot": "latest",
                                "path": f"smoke-artifacts/{key}/latest/out.glb"}],
                 "inputs": [{"name": "ref.png", "kind": "image", "slot": "inputs",
                             "path": f"smoke-artifacts/{key}/inputs/ref.png",
                             "role": "The picture it built from"}],
                 "fail_artifacts": [], "fail_at": None, "fail_request": None}
        ledger_mod.record(case_id, entry, self.ledger_file)
        return entry

    def _reviews(self, case_id, ask):
        return review_mod.run_reviews([self.cases[case_id]], client=object(),
                                      ledger_file=self.ledger_file,
                                      notes_file=self.notes_file, progress=lambda s: None,
                                      scratch_base=self.base / "run", ask=ask)

    def _entry(self, case_id):
        return ledger_mod.load(self.ledger_file)["cases"][case_id]

    def _notes(self, case_id):
        return notes_mod.for_case(notes_mod.load(self.notes_file), case_id)

    # -- the declared structure a case carries

    def test_declared_structure_comes_from_the_cases_own_data(self):
        gates, declared = review_mod._mesh_expectations(self.cases["action:body"])
        self.assertIsNotNone(gates)
        self.assertEqual(declared, ["head", "leg", "calf"])
        gates, declared = review_mod._mesh_expectations(self.cases["workflow:hunyuan-2.0-mv"])
        self.assertIsNone(gates)
        self.assertEqual(declared, [])

    # -- the pinned-case replay: zero flags, refutations on the record

    def test_the_pinned_replies_replay_to_zero_flags(self):
        case_id = "workflow:hunyuan-2.0-mv"
        for reply in PINNED_REPLIES:
            with self.subTest(reply=reply):
                self._record(case_id, self.whole)
                outcome = self._reviews(case_id, ask=lambda p, t, r=reply: r)
                row = outcome["results"][0]
                self.assertEqual(row["outcome"], "fail")
                self.assertFalse(row["flagged"])
                self.assertEqual(row["corroboration"], "unverified")
                self.assertEqual(self._notes(case_id), [])
                block = self._entry(case_id)["review"]["corroboration"]
                self.assertEqual(block["state"], "unverified")
                self.assertFalse(block["flag_written"])
                self.assertTrue(block["suspicions"])
                for suspicion in block["suspicions"]:
                    self.assertEqual(suspicion["source"], "vl")
                    self.assertIn(suspicion["outcome"], (cor.REFUTED, cor.INDETERMINATE),
                                  suspicion)
                # A fresh notes file per replay: one run's notes must
                # not leak into the next replay's count.
                self.notes_file.unlink(missing_ok=True)

    def test_the_replay_refutations_carry_the_true_measurements(self):
        case_id = "workflow:hunyuan-2.0-mv"
        self._record(case_id, self.whole)
        self._reviews(case_id, ask=lambda p, t: PINNED_REPLIES[3])
        block = self._entry(case_id)["review"]["corroboration"]
        mine = [s for s in block["suspicions"] if s["class"] == "detachment"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["outcome"], cor.REFUTED)
        self.assertEqual(mine[0]["measurements"]["pieces"], 1)

    def test_a_missing_head_charge_on_a_headed_body_is_refuted_with_its_step(self):
        # The #709 diagnosis charge (body@boss), on the case whose data
        # declares the head: the suspicion record carries the head step
        # the mesh actually measures.
        case_id = "action:body"
        self._record(case_id, self.whole)
        reply = ("Final Answer: No, No, Yes\n"
                 "The model is missing a head and facial features in all views.")
        outcome = self._reviews(case_id, ask=lambda p, t: reply)
        self.assertFalse(outcome["results"][0]["flagged"])
        self.assertEqual(self._notes(case_id), [])
        block = self._entry(case_id)["review"]["corroboration"]
        mine = [s for s in block["suspicions"] if s["class"] == "missing_part"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["outcome"], cor.REFUTED)
        self.assertLessEqual(mine[0]["measurements"]["mesh_head_step"], 0.85)
        detail = [s for s in block["suspicions"] if s["class"] == "demanded_detail"]
        self.assertEqual(detail[0]["outcome"], cor.REFUTED)

    # -- the structural source: a flag with the reviewer silent

    def test_the_headless_mesh_flags_with_the_reviewer_silent(self):
        case_id = "action:body"
        self._record(case_id, self.headless)
        outcome = self._reviews(case_id, ask=lambda p, t: ALL_YES)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "pass")
        self.assertTrue(row["flagged"])
        self.assertEqual(row["corroboration"], "flagged")
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertTrue(block["flag_written"])
        structural = [s for s in block["suspicions"] if s["source"] == "structural"]
        self.assertTrue(any(s["class"] == "missing_part" and s["part"] == "head"
                            and s["outcome"] == cor.CORROBORATED for s in structural),
                        block["suspicions"])
        notes = self._notes(case_id)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["by"], review_mod.CORROBORATION_AUTHOR)
        self.assertTrue(notes[0]["flagged"])
        self.assertIn("Structural check", notes[0]["text"])
        self.assertIn("mesh_head_step", notes[0]["text"])

    def test_a_workflow_case_flags_an_occupancy_break_with_the_reviewer_silent(self):
        # Issue #2010: the workflow routes declare no structure, so
        # the structural source's part legs stay silent for them —
        # but the occupancy-break leg names no part and reads only
        # the reference profile, so a gross break flags even on this
        # family, with the reviewer answering all Yes.
        case_id = "workflow:hunyuan-2.0-mv"
        _gates, declared = review_mod._mesh_expectations(self.cases[case_id])
        self.assertEqual(declared, [])
        self._record(case_id, self.swamped)
        outcome = self._reviews(case_id, ask=lambda p, t: ALL_YES)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "pass")
        self.assertTrue(row["flagged"])
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertEqual(block["state"], "flagged")
        structural = [s for s in block["suspicions"] if s["source"] == "structural"]
        self.assertTrue(any(s["class"] == "occupancy_break"
                            and s["outcome"] == cor.CORROBORATED for s in structural),
                        block["suspicions"])
        self.assertEqual([s for s in structural if s["class"] != "occupancy_break"], [])
        notes = self._notes(case_id)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["by"], review_mod.CORROBORATION_AUTHOR)
        self.assertIn("occupancy_break", notes[0]["text"])

    def test_the_inventory_charge_names_the_corroboration_vocabulary(self):
        # Issue #2008: the prompt's inventory and the corroboration
        # checks name the same parts — one vocabulary, two readers.
        # Issue #2046: the charge's list IS that vocabulary — every
        # part a check can name is charged (the calf included), in
        # the vocabulary's own order, so no settleable part stands
        # uncharged and no charged part is foreign to the court.
        charged = review_mod._INVENTORY_PARTS + review_mod._INVENTORY_WHERE_SHOWN
        self.assertEqual(set(charged), set(cor.PARTS))
        self.assertEqual(charged, tuple(cor.PARTS))
        self.assertIn("calf", review_mod._INVENTORY_PARTS)

    def test_the_inventory_charge_counts_against_the_reference(self):
        # Issue #2045: the first wording demanded each part present
        # "exactly once" and called a part "present twice"
        # duplicated — a rule that fails every sound body, whose
        # paired parts are present twice by design. The charge now
        # counts each kind against the reference figure's own count,
        # and counts copies on the body, not sightings in the
        # panels — the clay note's own distinction, in the charge's
        # own words.
        for declared in ([], ["head", "leg", "calf"]):
            charge = review_mod._inventory_charge(declared)
            self.assertNotIn("exactly once", charge)
            self.assertNotIn("present twice is duplicated", charge)
            self.assertIn("the count the reference figure shows", charge)
            self.assertIn("not sightings in the panels", charge)
            self.assertIn("calves", charge)

    def test_the_charge_names_what_settles_for_this_case(self):
        # Issue #2046: one fixed charge pretended a uniform
        # enforcement no family has. Assembled per case, the charge
        # names the parts this case declares — the ones a check
        # settles against the mesh itself — and says the rest rest
        # on the reviewer's count; a case declaring nothing says no
        # part claim settles at all.
        _gates, declared = review_mod._mesh_expectations(self.cases["action:body"])
        self.assertEqual(declared, ["head", "leg", "calf"])
        charge = review_mod._inventory_charge(declared)
        self.assertIn("declares measures for heads, legs and calves", charge)
        self.assertIn("settled against the mesh itself", charge)
        self.assertIn("your count against the reference figure is the only record", charge)
        _gates, declared = review_mod._mesh_expectations(self.cases["workflow:hunyuan-2.1"])
        self.assertEqual(declared, [])
        charge = review_mod._inventory_charge(declared)
        self.assertIn("declares no part measures", charge)
        self.assertIn("recorded suspicions the measurements do not settle", charge)

    def test_the_charge_leaves_the_second_questions_other_leg_standing(self):
        # Issue #2046: the charge once declared the second question
        # "answered by a part inventory", narrowing it against the
        # scenario, whose standard also judges the body's form and
        # proportions. The inventory now settles the completeness
        # leg only, and says so.
        charge = review_mod._inventory_charge([])
        self.assertIn("two legs", charge)
        self.assertIn("the same overall form and proportions", charge)
        self.assertNotIn("is answered by a part inventory", charge)

    def test_the_proportion_leg_is_charged_wherever_declared_parts_stand(self):
        # Issue #2176: the charge asked only for a count, so a
        # proportion defect no reviewer was asked to name could
        # never be raised — the #2042 aggregate measured both
        # proportion entries uncaught while the settle side stood
        # armed. The first fix charged the leg only where declared
        # bands stood behind the parts; the diagnosis then measured
        # a subject whose enrolment declared the parts without the
        # bands reaching the charge, and its charge never asked —
        # zero proportion claims, the break named as missing parts
        # instead. The leg now stands wherever declared parts
        # stand, in both presentation variants, its No-trigger in
        # the count's own sentence family; the bands decide only
        # what the settlement sentence may promise, and each
        # shape's sentence names its settlement exactly.
        declared = ["head", "leg", "calf"]
        for charge in (review_mod._inventory_charge(declared),
                       review_mod._inventory_charge(declared, reference=False),
                       review_mod._inventory_charge(declared, bands=False),
                       review_mod._inventory_charge(declared, bands=False,
                                                    reference=False)):
            self.assertIn("compare the size of each declared part", charge)
            self.assertIn("heads, legs and calves", charge)
            self.assertIn("reads clearly off-size", charge)
            self.assertIn("makes the answer to the second question No", charge)
        # The reference variant charges the comparison against the
        # reference figure; the reference-less variant charges it
        # against the figure's own frame, where the gates leg
        # settles it without a reference.
        self.assertIn("against the reference figure",
                      review_mod._inventory_charge(declared))
        self.assertIn("against the figure's own frame",
                      review_mod._inventory_charge(declared, reference=False))
        # The settlement sentence stays honest per shape: bands
        # promise the declared bands; no bands with a reference
        # promise only the reference reading; no bands and no
        # reference promise nothing — the claims stand as recorded
        # suspicions, under their own class.
        self.assertIn("their proportions against the declared bands",
                      review_mod._inventory_charge(declared))
        self.assertIn("settles only where a check reads the mesh against the reference",
                      review_mod._inventory_charge(declared, bands=False))
        self.assertIn("stand as recorded suspicions",
                      review_mod._inventory_charge(declared, bands=False,
                                                   reference=False))
        # Without declared parts there is nothing for the leg to
        # name: it stands in neither variant.
        for charge in (review_mod._inventory_charge([]),
                       review_mod._inventory_charge([], reference=False)):
            self.assertNotIn("compare the size of each declared part", charge)

    def test_the_proportion_leg_names_a_diminished_part_as_off_size(self):
        # Issue #2176: the diagnosis's smooth subject had its
        # proportion break raised as missing parts — a part at a
        # fraction of its size reads as absent. The leg now tells
        # the reviewer to name a drastically diminished part in the
        # size words, and a defect named in that form classifies
        # to the proportion claim, not to missing_part.
        leg = review_mod._proportion_leg("heads, legs and calves",
                                         reference=True)
        self.assertIn("drastically diminished", leg)
        self.assertIn("rather than missing", leg)
        claims = cor.classify("The calf is far too small for the figure.")
        self.assertEqual(
            [(c["class"], c["part"], c["direction"]) for c in claims],
            [("proportion", "calf", "low")])

    def test_the_proportion_leg_speaks_the_courts_vocabulary(self):
        # Issue #2176: the leg instructs the size words classify()
        # reads as a proportion claim, so a defect named in the
        # instructed form lands on the proportion check that
        # settles it — one sentence per instructed word, each
        # classifying to the claim with its direction. And the leg
        # never instructs "thin": that word names the thinness
        # class, a different claim with its own check.
        leg = review_mod._proportion_leg("heads, legs and calves",
                                         reference=True)
        self.assertNotIn("thin", re.findall(r"[a-z]+", leg))
        for word in ("wide", "thick", "big", "large", "oversized",
                     "broad", "long"):
            claims = cor.classify(f"The head is too {word} for the figure.")
            self.assertEqual(
                [(c["class"], c["part"], c["direction"]) for c in claims],
                [("proportion", "head", "high")], word)
        for word in ("narrow", "small", "short"):
            claims = cor.classify(f"The head is too {word} for the figure.")
            self.assertEqual(
                [(c["class"], c["part"], c["direction"]) for c in claims],
                [("proportion", "head", "low")], word)

    def test_a_whole_body_passes_clean_and_raises_nothing(self):
        case_id = "action:body"
        self._record(case_id, self.whole)
        outcome = self._reviews(case_id, ask=lambda p, t: ALL_YES)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "pass")
        self.assertFalse(row["flagged"])
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertEqual(block["state"], "clean")
        self.assertEqual(block["suspicions"], [])
        self.assertEqual(block["claim_count"], 0)
        self.assertEqual(self._notes(case_id), [])

    # -- a corroborated VL claim flags, exactly once

    def test_a_corroborated_claim_flags_once_with_its_measurement(self):
        case_id = "workflow:hunyuan-2.0-mv"
        entry = self._record(case_id, self.fragmented)
        reply = ("Final Answer: No, No, Yes\n"
                 "The mesh is fragmented into separate pieces.")
        outcome = self._reviews(case_id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertTrue(row["flagged"])
        notes = self._notes(case_id)
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["by"], review_mod.CORROBORATION_AUTHOR)
        self.assertIn("pieces", notes[0]["text"])
        review = self._entry(case_id)["review"]
        self.assertEqual(review["corroboration"]["state"], "flagged")
        # The block states the claim count the reading raised (#2321).
        self.assertEqual(review["corroboration"]["claim_count"], 1)
        # The same review flagged again adds no second note.
        self.assertIsNone(review_mod.flag_corroborated(
            self.cases[case_id], entry, review, notes_file=self.notes_file))
        self.assertEqual(len(self._notes(case_id)), 1)

    # -- the boundary rules

    def test_a_machine_failed_case_records_agreement_without_a_second_flag(self):
        case_id = "workflow:hunyuan-2.0-mv"
        self._record(case_id, self.fragmented, verdict="fail")
        reply = ("Final Answer: No, No, Yes\n"
                 "The mesh is fragmented into separate pieces.")
        outcome = self._reviews(case_id, ask=lambda p, t: reply)
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertFalse(row["flagged"])
        self.assertEqual(self._notes(case_id), [])
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertEqual(block["state"], "flagged")
        self.assertFalse(block["flag_written"])
        mine = [s for s in block["suspicions"] if s["class"] == "detachment"]
        self.assertEqual(mine[0]["outcome"], cor.CORROBORATED)

    def test_a_claim_free_no_is_an_unverified_suspicion_and_no_flag(self):
        case_id = "workflow:hunyuan-2.0-mv"
        self._record(case_id, self.whole)
        outcome = self._reviews(case_id, ask=lambda p, t: "No.\n\nThe body is wrong in every view.")
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "fail")
        self.assertFalse(row["flagged"])
        self.assertEqual(self._notes(case_id), [])
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertEqual(block["state"], "unverified")
        self.assertEqual(len(block["suspicions"]), 1)
        self.assertIsNone(block["suspicions"][0]["class"])
        self.assertEqual(block["suspicions"][0]["outcome"], cor.INDETERMINATE)

    def test_an_unparseable_mesh_review_records_no_suspicions_and_no_flag(self):
        case_id = "workflow:hunyuan-2.0-mv"
        self._record(case_id, self.whole)
        outcome = self._reviews(case_id, ask=lambda p, t: "The image is interesting.")
        row = outcome["results"][0]
        self.assertEqual(row["outcome"], "unparseable")
        self.assertFalse(row["flagged"])
        block = self._entry(case_id)["review"]["corroboration"]
        self.assertEqual(block["state"], "no_suspicions")
        self.assertEqual(block["suspicions"], [])
        self.assertEqual(self._notes(case_id), [])


if __name__ == "__main__":
    unittest.main()
