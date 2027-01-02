"""The known-verdict mesh set's machinery (#801): the manifest model
and its validation, the construction recipes verified by their own
checks, and the harness's judging and bar scoring — all on the
slice-1 box figure, no live meshes."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from depthdriver.drivers import proportion
from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb
from tests.helpers import derived_cases
from tests.unit.test_mesh_corroborate import PARTS, _Builder, figure
from tools.meshset import construct, harvest, protocol, recreate, run, setlib


def _front_reference(points, faces, path: Path) -> Path:
    """The figure's own front silhouette, as the slice-1 tests build it."""
    mask = proportion._raster([tuple(p) for p in points.tolist()],
                              [tuple(f) for f in faces.tolist()], 0, 180)
    img = Image.new("L", (180, 180), 255)
    px = img.load()
    for y in range(180):
        for x in range(180):
            if mask[y * 180 + x]:
                px[x, y] = 0
    img.resize((360, 360), Image.NEAREST).save(path)
    return path


def _entry(entry_id="good-figure", **overrides):
    entry = {"id": entry_id, "kind": "good",
             "source": {"case": "workflow:figure", "run_at": "2026-12-09T00:00:00-06:00",
                        "slot": "latest"},
             "mesh": f"meshes/{entry_id}.glb", "reference": f"refs/{entry_id}.png",
             "sha256": "0" * 64, "machine_verdict": "pass",
             "expected": {"verdict": "clean", "claims": []},
             "declared_parts": ["head", "arm", "leg"],
             "declared_source": "the case's own measures",
             "gates": None,
             "enrolment": {"verts": 8, "faces": 12, "pieces": 1, "largest_share": 1.0},
             "note": "test entry"}
    entry.update(overrides)
    return entry


def _doc(*entries, **extra):
    doc = {"schema": setlib.SCHEMA, "entries": list(entries)}
    doc.update(extra)
    return doc


def _fail_review(explanation):
    return {"outcome": "fail",
            "answers": {"performed": True, "looks_correct": False, "clear": True},
            "explanation": explanation}


def _pass_review():
    return {"outcome": "pass",
            "answers": {"performed": True, "looks_correct": True, "clear": True},
            "explanation": ""}


class Measure(unittest.TestCase):
    def test_a_point_cloud_enrols_with_its_share_unmeasured(self):
        # Issue #1459: a vertex-only GLB enrolled as faces 0 / pieces 0 /
        # largest_share 1.0 — a body with no pieces reading as perfectly
        # unified, self-consistent under verify_entry's recompute.
        points, _faces = figure()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cloud.glb"
            glb.write_glb(path, points, None)
            out = setlib.measure_glb(path)
        self.assertEqual(out["faces"], 0)
        self.assertEqual(out["pieces"], 0)
        self.assertIsNone(out["largest_share"])

    def test_largest_share_refuses_an_empty_face_array(self):
        import numpy as np
        with self.assertRaisesRegex(ValueError, "no triangles"):
            glb.largest_share(np.zeros((0, 3), int), 8)


class Manifest(unittest.TestCase):
    def test_a_well_formed_set_validates(self):
        self.assertEqual(setlib.validate_manifest(_doc(_entry())), [])

    def test_an_unknown_claim_class_is_named(self):
        bad = _entry("defect-x", kind="defect", machine_verdict="fail",
                     expected={"verdict": "flagged", "claims": ["nonsense"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("nonsense" in p for p in problems), problems)

    def test_a_kind_verdict_mismatch_is_named(self):
        bad = _entry("good-x", expected={"verdict": "flagged", "claims": ["panel"]})
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("must expect clean" in p for p in problems), problems)

    def test_duplicate_ids_and_undeclared_parts_are_named(self):
        problems = setlib.validate_manifest(
            _doc(_entry(), _entry(), _entry("alien", declared_parts=["antenna"])))
        self.assertTrue(any("duplicate id" in p for p in problems), problems)
        self.assertTrue(any("antenna" in p for p in problems), problems)

    def test_a_pending_row_needs_a_case_and_a_reason(self):
        doc = _doc(_entry(), pending=[{"claims": ["proportion"]}])
        problems = setlib.validate_manifest(doc)
        self.assertTrue(any("pending" in p for p in problems), problems)
        doc = _doc(_entry(), pending=[{"case": "action:x/model", "reason": "no mesh kept"}])
        self.assertEqual(setlib.validate_manifest(doc), [])

    def test_enrolled_references_lead_with_the_primary(self):
        # Issue #2156: the presented pictures are a contract fact —
        # the list, when an entry carries one, leads with the entry's
        # primary reference, the one the settlement reads.
        good = _entry(references=[
            {"path": "refs/good-figure.png", "role": "The front view"},
            {"path": "refs/good-figure-view_left.png", "role": "The left view"}])
        self.assertEqual(setlib.validate_manifest(_doc(good)), [])
        bad = _entry(references=[{"path": "refs/other.png", "role": "The front view"}])
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("not the first" in p for p in problems), problems)
        bad = _entry(references=[])
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("non-empty list" in p for p in problems), problems)

    def test_a_non_text_source_prompt_is_named(self):
        # Issue #2158: the prompt an entry presents is recorded in its
        # source; a non-text one is a contract break, named as one.
        bad = _entry()
        bad["source"] = {**bad["source"], "prompt": 42}
        problems = setlib.validate_manifest(_doc(bad))
        self.assertTrue(any("source.prompt" in p for p in problems), problems)
        good = _entry()
        good["source"] = {**good["source"], "prompt": ""}
        self.assertEqual(setlib.validate_manifest(_doc(good)), [])


class Constructions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        points, faces = figure()
        cls.base = glb.write_glb(d / "base.glb", points, faces)
        cls.reference = _front_reference(points, faces, d / "reference.png")
        cls.gates = proportion.gates_for(
            {"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]})

    def test_every_recipe_verifies_at_enrolment(self):
        d = Path(self.dir.name)
        for recipe in construct.RECIPES:
            with self.subTest(recipe=recipe):
                # The figure's leg mass stands on its left; the limb
                # construction names the side it cuts, as harvest does.
                side = "left" if recipe == "limb_removed" else None
                out = construct.build(recipe, self.base, d / f"{recipe}.glb",
                                      gates=self.gates, side=side or "right")
                settled = construct.verify_construction(
                    recipe, out, self.reference,
                    declared_parts=["head", "arm", "leg"], gates=self.gates,
                    side=side)
                self.assertEqual(settled["outcome"], cor.CORROBORATED,
                                 (recipe, settled))


class Harness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        points, faces = figure()
        cls.home = d / "home"
        (cls.home / "meshes").mkdir(parents=True)
        (cls.home / "refs").mkdir(parents=True)
        mesh = glb.write_glb(d / "figure.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference.png")
        (cls.home / "meshes" / "good-figure.glb").write_bytes(Path(mesh).read_bytes())
        (cls.home / "refs" / "good-figure.png").write_bytes(Path(reference).read_bytes())
        cls.entry = _entry()
        cls.headless_home = d / "home-headless"
        (cls.headless_home / "meshes").mkdir(parents=True)
        (cls.headless_home / "refs").mkdir(parents=True)
        built = construct.build("headless", mesh, d / "headless.glb")
        (cls.headless_home / "meshes" / "defect-headless.glb").write_bytes(
            Path(built).read_bytes())
        (cls.headless_home / "refs" / "defect-headless.png").write_bytes(
            Path(reference).read_bytes())
        cls.defect = _entry("defect-headless", kind="defect",
                            expected={"verdict": "flagged", "claims": ["missing_part"]})

    def _row(self, entry, review, judged):
        return {"entry": entry["id"], "model": "m", "rep": "old", "reading": 1,
                "review": review, "judged": judged}

    def test_a_manufactured_charge_is_refuted_not_flagged(self):
        judged = run.judge_reading(
            self.entry,
            _fail_review("The left arm appears to be a separate, detached piece."),
            self.home)
        self.assertEqual(judged["state"], "unverified")
        self.assertEqual(judged["suspicions"][0]["outcome"], cor.REFUTED)
        self.assertFalse(judged["flag_written"])

    def test_the_judged_record_states_the_claim_count(self):
        # Issue #2321: the count of claims a reading raised stands in
        # the judged record — a count in the hundreds is a signal
        # about the explanation itself, and it was invisible here.
        judged = run.judge_reading(
            self.entry,
            _fail_review("The left arm appears to be a separate, detached piece. "
                         "The head is missing."),
            self.home)
        self.assertEqual(judged["claim_count"], 2)
        judged = run.judge_reading(self.entry, _pass_review(), self.home)
        self.assertEqual(judged["claim_count"], 0)

    def test_an_instructed_proportion_fail_flags_a_gated_entry(self):
        # Issue #2176: the judging path end to end — a fail
        # explanation in the charge's instructed form ("too wide
        # for the figure") classifies to a proportion claim and
        # settles corroborated against the entry's declared bands,
        # flagging the gated entry whose head the proportion_break
        # construction drove past its band. The diagnosis proved
        # this shape by hand on the enrolled entries; this pins it.
        d = Path(self.dir.name)
        home = d / "home-proportion"
        (home / "meshes").mkdir(parents=True)
        (home / "refs").mkdir(parents=True)
        points, faces = figure()
        base = glb.write_glb(d / "prop-base.glb", points, faces)
        reference = _front_reference(points, faces, d / "prop-reference.png")
        gates = proportion.gates_for(
            {"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]})
        built = construct.build("proportion_break", base, d / "prop-broken.glb",
                                gates=gates)
        entry = _entry("defect-proportion", kind="defect",
                       expected={"verdict": "flagged", "claims": ["proportion"]},
                       gates=gates)
        (home / "meshes" / "defect-proportion.glb").write_bytes(
            Path(built).read_bytes())
        (home / "refs" / "defect-proportion.png").write_bytes(
            Path(reference).read_bytes())
        judged = run.judge_reading(
            entry, _fail_review("The head is too wide for the figure."), home)
        self.assertEqual(judged["state"], "flagged")
        self.assertTrue(any(
            s["source"] == "vl" and s["class"] == "proportion"
            and s["outcome"] == cor.CORROBORATED
            for s in judged["suspicions"]), judged["suspicions"])

    def test_the_structural_source_flags_a_headless_mesh_with_the_reviewer_silent(self):
        judged = run.judge_reading(self.defect, _pass_review(), self.headless_home)
        self.assertEqual(judged["state"], "flagged")
        self.assertTrue(any(s["source"] == "structural"
                            and s["outcome"] == cor.CORROBORATED
                            for s in judged["suspicions"]))

    def test_the_bar_passes_a_clean_configuration(self):
        rows = [self._row(self.entry, _pass_review(),
                          run.judge_reading(self.entry, _pass_review(), self.home))
                for _ in range(3)]
        score = run.score_configuration(rows, [self.entry])
        self.assertTrue(score["bar_passed"], score["bar_failures"])

    def test_the_bar_fails_a_flag_on_a_good_entry(self):
        flagged = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "panel", "source": "vl"}],
            "flag_written": True}
        rows = [self._row(self.entry,
                          _fail_review("A flat panel stands behind the figure."), flagged)]
        score = run.score_configuration(rows, [self.entry])
        self.assertFalse(score["bar_passed"])
        self.assertTrue(any("good-set flags" in line for line in score["bar_failures"]))

    def test_refuted_suspicions_do_not_price_into_the_allowance(self):
        # Issue #2690, act 3 (main's ruling on #2666): a counted
        # refuted suspicion does not price into the suspicion
        # allowance. A good entry heavy only with refuted suspicions
        # is not suspicion-heavy — the counted count stands on the
        # record beside the priced count, and the bar passes.
        refuted = {"state": "unverified", "suspicions": [
            {"outcome": cor.REFUTED, "class": "missing_part", "source": "vl"}],
            "flag_written": False}
        rows = [self._row(self.entry,
                          _fail_review(f"The head is missing. ({i})"), refuted)
                for i in range(3)]
        score = run.score_configuration(rows, [self.entry])
        record = score["entries"][self.entry["id"]]
        self.assertEqual(record["with_suspicions"], 3)
        self.assertEqual(record["with_priced_suspicions"], 0)
        self.assertEqual(score["suspicion_heavy"], [])
        self.assertTrue(score["bar_passed"], score["bar_failures"])

    def test_unrefuted_suspicions_price_into_the_allowance(self):
        # The other half: a counted suspicion that stands unrefuted
        # prices in — including beside a refuted one in the same
        # reading — and priced suspicions in a majority of an
        # entry's readings stand the entry suspicion-heavy.
        mixed = {"state": "unverified", "suspicions": [
            {"outcome": cor.REFUTED, "class": "missing_part", "source": "vl"},
            {"outcome": cor.INDETERMINATE, "class": "proportion", "source": "vl"}],
            "flag_written": False}
        clean = {"state": "clean", "suspicions": [], "flag_written": False}
        rows = [self._row(self.entry,
                          _fail_review("The head is missing. (0)"), mixed),
                self._row(self.entry,
                          _fail_review("The head is missing. (1)"), mixed),
                self._row(self.entry, _pass_review(), clean)]
        score = run.score_configuration(rows, [self.entry])
        record = score["entries"][self.entry["id"]]
        self.assertEqual(record["with_suspicions"], 2)
        self.assertEqual(record["with_priced_suspicions"], 2)
        self.assertEqual(score["suspicion_heavy"], [self.entry["id"]])

    def test_the_bar_requires_a_defect_caught_in_two_of_three(self):
        caught = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "missing_part", "source": "structural"}],
            "flag_written": True}
        missed = {"state": "clean", "suspicions": [], "flag_written": False}
        # Three distinct readings (issue #2326: byte-identical
        # reviews are one reading recorded three times, so a set
        # denominated as three readings carries three texts).
        reviews = [{**_pass_review(), "explanation": f"reading {i}"}
                   for i in range(3)]
        rows = [self._row(self.defect, reviews[0], caught),
                self._row(self.defect, reviews[1], caught),
                self._row(self.defect, reviews[2], missed)]
        self.assertTrue(run.score_configuration(rows, [self.defect])["bar_passed"])
        rows[1] = self._row(self.defect, reviews[1], missed)
        score = run.score_configuration(rows, [self.defect])
        self.assertFalse(score["bar_passed"])
        self.assertTrue(any("missing_part" in line for line in score["bar_failures"]))

    def test_each_expected_class_is_counted_on_its_own(self):
        # A reading that corroborates one expected class must not be
        # scored as catching the other. Harvest enrols constructions
        # whose claims are duplicated_part and detachment together.
        entry = _entry(
            "defect-both", kind="defect",
            expected={"verdict": "flagged",
                      "claims": ["duplicated_part", "detachment"]})
        only_detachment = {
            "state": "flagged",
            "suspicions": [{"outcome": cor.CORROBORATED, "class": "detachment",
                            "source": "structural"}],
            "flag_written": True}
        rows = [self._row(entry, _fail_review(text), only_detachment)
                for text in ("The part is detached.",
                             "The part hangs detached from the body.",
                             "Detachment: one part stands separate.")]
        score = run.score_configuration(rows, [entry])
        self.assertFalse(score["bar_passed"])
        self.assertEqual(score["classes"]["detachment"][0]["caught"], 3)
        self.assertEqual(score["classes"]["duplicated_part"][0]["caught"], 0)
        self.assertTrue(any("class duplicated_part" in line and "unflagged" in line
                            for line in score["bar_failures"]))
        self.assertFalse(any("class detachment" in line for line in score["bar_failures"]))

    def test_a_planted_identical_rep_set_reads_non_independent(self):
        # Issue #2326's acceptance, planted: three denominated
        # readings carrying one byte-identical review are recorded
        # as non-independent in the summary — the set's evidence
        # weight is one distinct reading, and the bar reads it so.
        caught = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "missing_part", "source": "vl"}],
            "flag_written": True}
        review = _fail_review("The head is missing.")
        rows = [self._row(self.defect, review, caught) for _ in range(3)]
        score = run.score_configuration(rows, [self.defect])
        record = score["entries"][self.defect["id"]]
        self.assertEqual(record["readings"], 3)
        self.assertEqual(record["distinct_readings"], 1)
        self.assertFalse(record["independent"])
        self.assertEqual(record["duplicate_groups"], [3])
        self.assertEqual(record["caught"], 1)
        self.assertEqual(record["required"], 1)
        self.assertEqual(score["non_independent_entries"], [self.defect["id"]])
        self.assertTrue(score["bar_passed"], score["bar_failures"])

    def test_a_duplicated_catch_does_not_carry_the_bar(self):
        # The weighting is the record's: one caught reading recorded
        # twice plus one distinct miss is one catch of two distinct
        # readings — under the nominal count (2 of 3) the bar would
        # pass on a single draw's evidence.
        caught = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "missing_part", "source": "vl"}],
            "flag_written": True}
        missed = {"state": "clean", "suspicions": [], "flag_written": False}
        review = _fail_review("The head is missing.")
        rows = [self._row(self.defect, review, caught),
                self._row(self.defect, review, caught),
                self._row(self.defect,
                           _fail_review("The figure stands whole."),
                           missed)]
        score = run.score_configuration(rows, [self.defect])
        record = score["entries"][self.defect["id"]]
        self.assertEqual(record["distinct_readings"], 2)
        self.assertEqual(record["caught"], 1)
        self.assertEqual(record["required"], 2)
        self.assertFalse(score["bar_passed"])
        self.assertTrue(any("flagged in 1 of 2 readings" in line
                            for line in score["bar_failures"]))

    def test_an_independent_set_is_unaffected(self):
        # Issue #2326's acceptance, other half: a genuinely
        # independent set — three distinct readings — scores
        # exactly as it did before the count stood.
        rows = [self._row(self.entry,
                          {**_pass_review(), "explanation": f"reading {i}"},
                          run.judge_reading(
                              self.entry,
                              {**_pass_review(), "explanation": f"reading {i}"},
                              self.home))
                for i in range(3)]
        score = run.score_configuration(rows, [self.entry])
        record = score["entries"][self.entry["id"]]
        self.assertEqual(record["readings"], 3)
        self.assertEqual(record["distinct_readings"], 3)
        self.assertTrue(record["independent"])
        self.assertEqual(record["duplicate_groups"], [])
        self.assertEqual(score["non_independent_entries"], [])
        self.assertTrue(score["bar_passed"], score["bar_failures"])

    def test_a_recorded_review_uses_the_stored_parse(self):
        row = {"outcome": "fail", "answers": {"performed": True},
               "explanation": "The head is missing.", "replies": ["raw"]}
        review = run.review_from_recorded(row)
        self.assertEqual(review["outcome"], "fail")
        self.assertEqual(review["explanation"], "The head is missing.")

    def test_recorded_rows_resolve_to_the_harvested_entry_not_a_construction(self):
        # A construction's source names its base's case; with the
        # construction listed first, a row naming the case must still
        # land on the entry harvested from the case, and a
        # constructed: row on the construction.
        construction = _entry(
            "defect-headless-figure", kind="defect",
            source={"case": "workflow:figure", "recipe": "headless",
                    "base": "good-figure"},
            expected={"verdict": "flagged", "claims": ["missing_part"]})
        recorded = Path(self.dir.name) / "rows.jsonl"
        recorded.write_text(
            '{"case": "workflow:figure", "model": "m", "rep": "old",'
            ' "reading": 1, "outcome": "pass", "explanation": ""}\n'
            '{"case": "constructed:figure-headless", "model": "m",'
            ' "rep": "old", "reading": 1, "outcome": "pass",'
            ' "explanation": ""}\n', encoding="utf-8")
        rows, unmatched = run.load_recorded(recorded, [construction, self.entry])
        self.assertEqual([r["entry"] for r in rows],
                         ["good-figure", "defect-headless-figure"])
        self.assertEqual(unmatched, [])

    def test_an_unmatched_recorded_row_is_named(self):
        recorded = Path(self.dir.name) / "unmatched.jsonl"
        recorded.write_text(
            '{"entry": "no-such-entry", "model": "m", "rep": "old",'
            ' "reading": 1, "outcome": "pass", "explanation": ""}\n',
            encoding="utf-8")
        rows, unmatched = run.load_recorded(recorded, [self.entry])
        self.assertEqual(rows, [])
        self.assertEqual(unmatched, ["no-such-entry"])

    def test_unmatched_or_empty_recorded_files_fail_the_run(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock
        d = Path(self.dir.name)
        manifest = d / "manifest-unmatched.yaml"
        manifest.write_text(
            f"schema: {setlib.SCHEMA}\nentries:\n- id: good-figure\n",
            encoding="utf-8")
        recorded = d / "unmatched-run.jsonl"
        recorded.write_text(
            '{"entry": "no-such", "model": "m", "rep": "old", "reading": 1}\n',
            encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(setlib, "verify_manifest", return_value=[]):
            with redirect_stdout(out):
                code = run.main([
                    "--home", str(self.home),
                    "--manifest", str(manifest),
                    "--recorded", str(recorded),
                ])
        self.assertEqual(code, 1)
        self.assertIn("no-such", out.getvalue())
        empty = d / "empty-run.jsonl"
        empty.write_text("", encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(setlib, "verify_manifest", return_value=[]):
            with redirect_stdout(out):
                code = run.main([
                    "--home", str(self.home),
                    "--manifest", str(manifest),
                    "--recorded", str(empty),
                ])
        self.assertEqual(code, 1)
        self.assertIn("no readings", out.getvalue())


class ProtocolGroundedAbsence(unittest.TestCase):
    """Fix 1 (DD #2526): an absence claim counts only with its
    per-panel grounding. The audited specimens are the class's own:
    the absence claims the pilot's and the bar's companion image
    audits refuted on their sheets, which must all read ungrounded,
    and the prescribed grounded form, which must count and settle."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        points, faces = figure()
        cls.home = d / "home"
        (cls.home / "meshes").mkdir(parents=True)
        (cls.home / "refs").mkdir(parents=True)
        mesh = glb.write_glb(d / "figure.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference.png")
        (cls.home / "meshes" / "good-figure.glb").write_bytes(Path(mesh).read_bytes())
        (cls.home / "refs" / "good-figure.png").write_bytes(Path(reference).read_bytes())
        cls.entry = _entry()
        cls.headless_home = d / "home-headless"
        (cls.headless_home / "meshes").mkdir(parents=True)
        (cls.headless_home / "refs").mkdir(parents=True)
        built = construct.build("headless", mesh, d / "headless.glb")
        (cls.headless_home / "meshes" / "defect-headless.glb").write_bytes(
            Path(built).read_bytes())
        (cls.headless_home / "refs" / "defect-headless.png").write_bytes(
            Path(reference).read_bytes())
        cls.defect = _entry("defect-headless", kind="defect",
                            expected={"verdict": "flagged", "claims": ["missing_part"]})

    def test_the_audited_absence_specimens_read_ungrounded(self):
        specimens = [
            # The pilot's good-body-character claim (audit-pilot.json).
            "The head is missing in the left, right, back, and top panels "
            "(panels 3, 4, 5, 6)",
            # The bar's good-hunyuan-2.1 claim (audit-bar.json).
            "The body is missing a head, which is present in the reference",
            "The head is missing from all views, including the top-down view "
            "which should show the head as a round shape",
            # The bar's good-smooth-npc claim.
            "The head is missing in all panels (1-6), including the top-down "
            "view (panel 6)",
            # A locus alone grounds nothing.
            "The head is missing in panel 6",
        ]
        for text in specimens:
            claim = {"class": "missing_part", "part": "head", "text": text}
            self.assertFalse(protocol.absence_grounded(claim), text)

    def test_the_prescribed_grounded_forms_read_grounded(self):
        forms = [
            "The head is missing — in panel 6, where the head should appear, "
            "the shoulders and the top of the torso stand",
            "The head is missing — in the front view, where the head should "
            "appear, the neck ends at the shoulders",
            "The head is missing — in panel 6, where the head should appear, "
            "nothing stands above the shoulders",
        ]
        for text in forms:
            claim = {"class": "missing_part", "part": "head", "text": text}
            self.assertTrue(protocol.absence_grounded(claim), text)

    def test_an_ungrounded_absence_claim_does_not_count(self):
        judged = run.judge_reading(
            self.entry,
            _fail_review("The head is missing in the top view (panel 6)."),
            self.home)
        # The sentence raises two claims (the absence, and a panel
        # claim on the word "panel"); only the absence is the rule's.
        self.assertEqual(judged["claim_count"], 2)
        self.assertFalse(any(s["class"] == "missing_part"
                             for s in judged["suspicions"]))
        self.assertEqual(len(judged["voided"]), 1)
        self.assertEqual(judged["voided"][0]["class"], "missing_part")
        self.assertEqual(judged["voided"][0]["outcome"], "ungrounded")
        self.assertEqual(judged["voided"][0]["settled_outcome"], cor.REFUTED)
        self.assertEqual(judged["state"], "unverified")

    def test_a_grounded_absence_claim_counts_and_settles(self):
        judged = run.judge_reading(
            self.entry,
            _fail_review("The head is missing — in panel 6, where the head "
                         "should appear, the shoulders and the top of the "
                         "torso stand."),
            self.home)
        self.assertEqual(judged["voided"], [])
        absence = [s for s in judged["suspicions"]
                   if s["class"] == "missing_part"]
        self.assertEqual(len(absence), 1)
        self.assertEqual(absence[0]["outcome"], cor.REFUTED)
        self.assertEqual(judged["state"], "unverified")

    def test_a_grounded_absence_on_a_headless_mesh_still_flags(self):
        judged = run.judge_reading(
            self.defect,
            _fail_review("The head is missing — in the front view, where the "
                         "head should appear, the neck ends at the shoulders."),
            self.headless_home)
        self.assertEqual(judged["voided"], [])
        self.assertEqual(judged["state"], "flagged")
        self.assertTrue(any(
            s["class"] == "missing_part" and s["outcome"] == cor.CORROBORATED
            for s in judged["suspicions"]), judged["suspicions"])

    def test_the_synthesis_prompt_carries_the_block_once_before_no_think(self):
        prompt = protocol.synthesis_prompt("The charge.\n/no_think", None)
        self.assertIn(protocol.GROUNDING_BLOCK, prompt)
        self.assertLess(prompt.index(protocol.GROUNDING_BLOCK),
                        prompt.index("/no_think"))
        self.assertEqual(protocol.synthesis_prompt(prompt, None), prompt)


_OBSERVATIONS_PLAIN = (
    "Panel 1 — the mesh from the front three-quarter: one head, two arms, "
    "two legs.\n"
    "Panel 2 — the mesh from the front: one head, two arms, two legs.\n"
    "Panel 3 — the mesh from the left: one head, one arm, two legs.\n"
    "Panel 4 — the mesh from the right: one head, one arm, two legs.\n"
    "Panel 5 — the mesh from the back: one head, two arms, two legs.\n"
    "Panel 6 — the mesh from above: one head, two arms, two legs.")

_OBSERVATIONS_TWO_HEADS = _OBSERVATIONS_PLAIN.replace(
    "Panel 2 — the mesh from the front: one head, two arms, two legs.",
    "Panel 2 — the mesh from the front: two heads, two arms, two legs.")


class ProtocolPerViewObservation(unittest.TestCase):
    """Fix 2 (DD #2526): observations are recorded per view, and the
    synthesis may not sum a part's appearances across views into a
    duplication claim. The audited specimens are the class's own:
    the bar's view-pair duplication claims, and a claim outrunning
    its cited view's plain observation."""

    @classmethod
    def setUpClass(cls):
        ProtocolGroundedAbsence.setUpClass.__func__(cls)

    def test_observations_parse_into_panel_segments(self):
        segments = protocol.parse_observations(_OBSERVATIONS_PLAIN)
        self.assertEqual([s["panel"] for s in segments], [1, 2, 3, 4, 5, 6])
        self.assertIn("two arms", segments[1]["text"])
        self.assertEqual(protocol.parse_observations("no panels here"), [])
        self.assertEqual(protocol.parse_observations(None), [])

    def test_the_audited_duplication_specimens_read_as_cross_view_sums(self):
        specimens = [
            # The bar's good-hunyuan-2.0-mv form: a view PAIR cited.
            {"class": "duplicated_part", "part": "arm", "view": "front",
             "text": "The body has a duplicated arm in the front view "
                     "(panel 2) and the back view (panel 5)"},
            # The bar's good-smooth-npc form: panel 6 records one head.
            {"class": "duplicated_part", "part": "head", "view": "top",
             "text": "The head is duplicated in the top-down view (panel 6)"},
            # No view cited at all: no observation to rest on.
            {"class": "duplicated_part", "part": "arm", "view": None,
             "text": "The body has a duplicated arm"},
        ]
        for claim in specimens:
            self.assertFalse(
                protocol.duplication_grounded(claim, _OBSERVATIONS_PLAIN),
                claim["text"])

    def test_a_within_view_multiplicity_grounds_a_duplication_claim(self):
        claim = {"class": "duplicated_part", "part": "head", "view": "front",
                 "text": "The body has a duplicated head in the front view "
                         "(panel 2)"}
        self.assertTrue(
            protocol.duplication_grounded(claim, _OBSERVATIONS_TWO_HEADS))
        self.assertFalse(
            protocol.duplication_grounded(claim, _OBSERVATIONS_PLAIN))

    def test_a_cross_view_sum_does_not_count(self):
        review = {**_fail_review(
            "The body has a duplicated arm in the front view (panel 2) "
            "and the back view (panel 5)."),
            "observations": _OBSERVATIONS_PLAIN}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertFalse(any(s["class"] == "duplicated_part"
                             for s in judged["suspicions"]))
        # DD #2555 amendment, stated on the issue's Understand: the
        # sentence's panel locus twin falls with its cross-view-voided
        # sibling, so the voided list carries the twin behind the sum
        # itself. Before this batch the twin stood counted; the sum's
        # own voiding is unchanged.
        self.assertEqual(len(judged["voided"]), 2)
        self.assertEqual(judged["voided"][0]["class"], "duplicated_part")
        self.assertEqual(judged["voided"][0]["outcome"], "voided")
        self.assertEqual(judged["voided"][0]["settled_outcome"], cor.REFUTED)
        self.assertEqual(judged["voided"][1]["class"], "panel")
        self.assertEqual(judged["voided"][1]["outcome"], "voided")
        self.assertEqual(judged["voided"][1]["settled_outcome"], cor.REFUTED)

    def test_a_within_view_duplication_counts_and_settles(self):
        review = {**_fail_review(
            "The body has a duplicated head in the front view (panel 2)."),
            "observations": _OBSERVATIONS_TWO_HEADS}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertEqual(judged["voided"], [])
        duplication = [s for s in judged["suspicions"]
                       if s["class"] == "duplicated_part"]
        self.assertEqual(len(duplication), 1)
        self.assertEqual(duplication[0]["outcome"], cor.REFUTED)

    def test_a_recorded_reading_without_observations_scores_as_incumbent(self):
        judged = run.judge_reading(
            self.entry,
            _fail_review("The body has a duplicated arm in the front view "
                         "(panel 2) and the back view (panel 5)."),
            self.home)
        self.assertEqual(judged["voided"], [])
        self.assertTrue(any(s["class"] == "duplicated_part"
                            for s in judged["suspicions"]))

    def test_the_protocol_ask_observes_once_then_synthesises(self):
        calls = []

        def fake_ask(picture, prompt):
            calls.append(prompt)
            if prompt == protocol.OBSERVATION_PROMPT:
                return _OBSERVATIONS_PLAIN
            return "a reply"

        pask = protocol.ProtocolAsk(fake_ask)
        pask(b"sheet", "The charge.\n/no_think")
        pask(b"sheet", "The charge.\n/no_think")
        self.assertEqual(calls[0], protocol.OBSERVATION_PROMPT)
        self.assertEqual(calls[1], protocol.DETACHMENT_PROMPT)
        self.assertEqual(len(calls), 4)
        self.assertEqual(pask.observations, _OBSERVATIONS_PLAIN)
        synthesis = calls[2]
        self.assertIn("Per-view observations", synthesis)
        self.assertIn(protocol.SYNTHESIS_RULE, synthesis)
        self.assertIn(protocol.GROUNDING_BLOCK, synthesis)
        self.assertLess(synthesis.index(protocol.GROUNDING_BLOCK),
                        synthesis.index("/no_think"))


class ProtocolSubstanceRescue(unittest.TestCase):
    """DD #2640: the voiding leg prefers the counted,
    misclassification-named settlement wherever a claim's
    substance can be named. The specimen sentence — the
    duplicated-arm claim the #2607 and #2626 bars recorded on
    good-hi3d-int8 — is judged over an entry declaring no parts:
    where a separated piece carries the arm, the claim settles
    counted and refuted with its substance recorded, and its
    panel locus twin counts with it; where no piece carries the
    part, the claim voids off its indeterminate settlement
    exactly as before. At the counting rules themselves, the
    rescue keys on the substance mark in the settlement's
    measurements: a bare count refutation still voids."""

    _SPECIMEN = ("The body has a duplicated arm — two arms are shown in "
                 "panel 3 (the left side view), but the reference shows "
                 "only one arm, so this is a duplication.")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def _home(self, name, slab):
        d = Path(self.tmp.name) / name
        if slab:
            b = _Builder()
            for part_name, box in PARTS.items():
                b.box(*box)
            b.box(-1.00, -0.85, 0.95, 1.40, -0.05, 0.05)
            points, faces = b.build()
        else:
            points, faces = figure()
        home = d / "home"
        (home / "meshes").mkdir(parents=True)
        (home / "refs").mkdir(parents=True)
        mesh = glb.write_glb(d / "fig.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference.png")
        (home / "meshes" / "fig.glb").write_bytes(Path(mesh).read_bytes())
        (home / "refs" / "fig.png").write_bytes(Path(reference).read_bytes())
        entry = _entry("fig", declared_parts=[],
                       enrolment={"verts": 8, "faces": 12,
                                  "pieces": 2 if slab else 1,
                                  "largest_share": 1.0},
                       mesh="meshes/fig.glb", reference="refs/fig.png")
        return home, entry

    def _review(self):
        return {**_fail_review(self._SPECIMEN),
                "observations": _OBSERVATIONS_PLAIN}

    def test_the_specimen_settles_counted_with_its_substance_recorded(self):
        home, entry = self._home("slab", slab=True)
        judged = run.judge_reading(entry, self._review(), home)
        self.assertEqual(judged["voided"], [], judged)
        dup = [s for s in judged["suspicions"]
               if s["class"] == "duplicated_part"]
        self.assertEqual(len(dup), 1, judged)
        self.assertEqual(dup[0]["outcome"], cor.REFUTED, dup[0])
        self.assertEqual(dup[0]["measurements"]["substance"]["form"],
                         "separated_piece", dup[0])
        panel = [s for s in judged["suspicions"] if s["class"] == "panel"]
        self.assertEqual(len(panel), 1, judged)
        self.assertEqual(judged["state"], "unverified", judged)

    def test_the_specimen_still_voids_where_no_piece_carries_the_part(self):
        home, entry = self._home("whole", slab=False)
        judged = run.judge_reading(entry, self._review(), home)
        self.assertEqual(judged["suspicions"], [], judged)
        self.assertEqual(len(judged["voided"]), 2, judged)
        dup = [s for s in judged["voided"]
               if s["class"] == "duplicated_part"]
        self.assertEqual(dup[0]["settled_outcome"], cor.INDETERMINATE, dup[0])
        self.assertEqual(judged["state"], "no_suspicions", judged)

    def _counted(self, measurements):
        suspicion = {"source": "vl", "class": "duplicated_part",
                     "part": "arm", "side": None, "view": "side",
                     "outcome": cor.REFUTED, "reason": "a settlement",
                     "measurements": measurements,
                     "text": "two arms are shown in the side view"}
        return protocol.apply_counting_rules(
            [suspicion], {"observations": _OBSERVATIONS_PLAIN})

    def test_a_substance_named_refutation_counts(self):
        counted, voided = self._counted(
            {"view": "side",
             "substance": {"form": "separated_piece", "pieces": 4}})
        self.assertEqual(len(counted), 1)
        self.assertEqual(voided, [])

    def test_a_bare_count_refutation_still_voids(self):
        counted, voided = self._counted({"view": "side"})
        self.assertEqual(counted, [])
        self.assertEqual(len(voided), 1)


class ProtocolDetachmentPass(unittest.TestCase):
    """Fix 3 (DD #2526): the dedicated detachment pass — a separate
    read asking only whether every part is connected. As built it
    settled its claims through the standing check and merged them
    under source "vl-detachment"; since the re-homing (DD #2599)
    the pass stands advisory — its verdict and the count of claims
    its enumeration raised stand on the record, and its claims
    settle nothing. The determination's own tests are
    DetachmentDetermination below."""

    @classmethod
    def setUpClass(cls):
        ProtocolGroundedAbsence.setUpClass.__func__(cls)
        d = Path(cls.dir.name)
        points, faces = figure()
        mesh = glb.write_glb(d / "figure-frag.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference-frag.png")
        cls.fragmented_home = d / "home-fragmented"
        (cls.fragmented_home / "meshes").mkdir(parents=True)
        (cls.fragmented_home / "refs").mkdir(parents=True)
        built = construct.build("fragmented", mesh, d / "fragmented.glb")
        (cls.fragmented_home / "meshes" / "defect-fragmented.glb").write_bytes(
            Path(built).read_bytes())
        (cls.fragmented_home / "refs" / "defect-fragmented.png").write_bytes(
            Path(reference).read_bytes())
        cls.fragmented = _entry(
            "defect-fragmented", kind="defect",
            expected={"verdict": "flagged", "claims": ["detachment"]})

    def test_the_verdict_line_parses(self):
        self.assertEqual(protocol.parse_detachment_verdict(
            "Connected: Yes"), "connected")
        self.assertEqual(protocol.parse_detachment_verdict(
            "Connected: No\nA fragment is detached."), "detached")
        self.assertEqual(protocol.parse_detachment_verdict(
            "The body looks fine to me."), "unreadable")
        self.assertEqual(protocol.parse_detachment_verdict(None), "unreadable")

    def test_only_a_detached_verdict_raises_claims_and_only_its_own(self):
        claims = protocol.detachment_claims(
            "Connected: No\nA small fragment at the figure's left side is "
            "detached from the body.")
        self.assertTrue(claims)
        self.assertTrue(all(c["class"] == "detachment" for c in claims))
        self.assertEqual(protocol.detachment_claims("Connected: Yes"), [])
        # The pass speaking out of turn raises nothing: a missing
        # head is not the pass's question.
        self.assertEqual(protocol.detachment_claims(
            "Connected: No\nThe head is missing."), [])

    def test_a_pass_crying_detachment_settles_nothing_and_stands_advisory(self):
        # DD #2599: the pass's claims no longer settle and no longer
        # merge — on a whole body its cry stands on the record as
        # the advisory specimen it is, and the reading stays clean
        # on the determination's refutation.
        review = {**_pass_review(),
                  "detachment_reply": "Connected: No\nA small fragment at "
                                      "the figure's left side is detached "
                                      "from the body."}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertEqual(judged["detachment"],
                         {"verdict": "detached", "standing": "advisory",
                          "claims_raised": 1})
        self.assertEqual(judged["claim_count"], 0)
        self.assertFalse(any(s["source"] == "vl-detachment"
                             for s in judged["suspicions"]))
        self.assertEqual(judged["detachment_check"]["outcome"], cor.REFUTED)
        self.assertEqual(judged["state"], "clean")

    def test_the_determination_corroborates_on_a_fragmented_construction(self):
        # DD #2599: the flag on the fragmented construction comes
        # from the determination, not the pass — here the pass even
        # agrees with the geometry, and its agreement settles
        # nothing either way.
        review = {**_pass_review(),
                  "detachment_reply": "Connected: No\nThe mesh is fragmented "
                                      "into separate pieces."}
        judged = run.judge_reading(self.fragmented, review,
                                   self.fragmented_home)
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "detachment-check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["outcome"], cor.CORROBORATED)
        self.assertEqual(judged["state"], "flagged")

    def test_a_connected_verdict_merges_nothing(self):
        review = {**_pass_review(), "detachment_reply": "Connected: Yes"}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertEqual(judged["detachment"],
                         {"verdict": "connected", "standing": "advisory",
                          "claims_raised": 0})
        self.assertFalse(any(s["source"] == "vl-detachment"
                             for s in judged["suspicions"]))
        self.assertEqual(judged["state"], "clean")

    def test_an_unreadable_pass_is_named_and_contributes_nothing(self):
        review = {**_pass_review(),
                  "detachment_reply": "Everything looks fine to me."}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertEqual(judged["detachment"],
                         {"verdict": "unreadable", "standing": "advisory",
                          "claims_raised": 0})
        self.assertFalse(any(s["source"] == "vl-detachment"
                             for s in judged["suspicions"]))

    def test_the_protocol_ask_takes_the_pass_once_per_presentation(self):
        calls = []

        def fake_ask(picture, prompt):
            calls.append(prompt)
            if prompt == protocol.OBSERVATION_PROMPT:
                return _OBSERVATIONS_PLAIN
            if prompt == protocol.DETACHMENT_PROMPT:
                return "Connected: Yes"
            return "a reply"

        pask = protocol.ProtocolAsk(fake_ask)
        pask(b"sheet", "The charge.\n/no_think")
        pask(b"sheet", "The charge.\n/no_think")
        self.assertEqual(calls[:2], [protocol.OBSERVATION_PROMPT,
                                     protocol.DETACHMENT_PROMPT])
        self.assertEqual(len(calls), 4)
        self.assertEqual(pask.detachment_reply, "Connected: Yes")


_OBSERVATIONS_NO_HEAD_6 = _OBSERVATIONS_PLAIN.replace(
    "Panel 6 — the mesh from above: one head, two arms, two legs.",
    "Panel 6 — the mesh from above: two arms, two legs.")

_GROUNDED_HEAD = ("The head is missing — in panel 6, where the head "
                  "should appear, the shoulders and the top of the "
                  "torso stand.")


class ProtocolSecondIteration(unittest.TestCase):
    """DD #2555: the second iteration — fix 1's content checked both
    ways (the observation contradiction and the corroboration
    rescue), the locus twin's shared fate, the degeneration guard,
    and the detachment pass's enumerating second form. The specimens
    are the proof bar's own: body-character's contradicted absence
    claims, headless-body's corroborated form voids, hunyuan-2.1's
    loop, and the bare "Connected: Yes" the old pass answered 54
    times."""

    @classmethod
    def setUpClass(cls):
        ProtocolDetachmentPass.setUpClass.__func__(cls)

    # -- Count 2: the contradiction rule -----------------------------

    def test_the_contradiction_reads_the_cited_panels_observation(self):
        claim = {"class": "missing_part", "part": "head", "view": None,
                 "text": _GROUNDED_HEAD}
        self.assertTrue(
            protocol.absence_contradicted(claim, _OBSERVATIONS_PLAIN))
        self.assertFalse(
            protocol.absence_contradicted(claim, _OBSERVATIONS_NO_HEAD_6))
        self.assertFalse(protocol.absence_contradicted(claim, None))
        self.assertFalse(protocol.absence_contradicted(claim, ""))

    def test_a_contradicted_absence_claim_does_not_count(self):
        review = {**_fail_review(_GROUNDED_HEAD),
                  "observations": _OBSERVATIONS_PLAIN}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertFalse(any(s["class"] == "missing_part"
                             for s in judged["suspicions"]))
        absence = [v for v in judged["voided"]
                   if v["class"] == "missing_part"]
        self.assertEqual(len(absence), 1)
        self.assertEqual(absence[0]["outcome"], "contradicted")
        self.assertEqual(absence[0]["settled_outcome"], cor.REFUTED)

    def test_the_locus_twin_falls_with_its_contradicted_sentence(self):
        review = {**_fail_review(_GROUNDED_HEAD),
                  "observations": _OBSERVATIONS_PLAIN}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertFalse(any(s["class"] == "panel"
                             for s in judged["suspicions"]))
        twin = [v for v in judged["voided"] if v["class"] == "panel"]
        self.assertEqual(len(twin), 1)
        self.assertEqual(twin[0]["outcome"], "voided")
        self.assertEqual(judged["state"], "no_suspicions")

    def test_a_substance_panel_claim_is_no_twin(self):
        review = {**_fail_review(
            "The head is missing — in panel 6, where the head should "
            "appear, the shoulders stand against the backing plaque."),
            "observations": _OBSERVATIONS_PLAIN}
        judged = run.judge_reading(self.entry, review, self.home)
        self.assertTrue(any(v["class"] == "missing_part"
                            and v["outcome"] == "contradicted"
                            for v in judged["voided"]))
        self.assertTrue(any(s["class"] == "panel"
                            for s in judged["suspicions"]))

    def test_the_rescue_keeps_a_corroborated_claim_its_form_would_void(self):
        judged = run.judge_reading(
            self.defect, _fail_review("The head is missing."),
            self.headless_home)
        self.assertEqual(judged["voided"], [])
        self.assertTrue(any(
            s["class"] == "missing_part" and s["outcome"] == cor.CORROBORATED
            for s in judged["suspicions"]), judged["suspicions"])
        self.assertEqual(judged["state"], "flagged")

    # -- Count 3: the degeneration guard -----------------------------

    def _claims(self, n, *, outcome=cor.REFUTED, source="vl",
                cls="missing_part", part="head", text=_GROUNDED_HEAD):
        return [{"source": source, "class": cls, "part": part,
                 "side": None, "direction": None, "view": None,
                 "text": text, "outcome": outcome, "reason": "",
                 "measurements": {}} for _ in range(n)]

    def test_a_loop_counts_once(self):
        counted, voided = protocol.apply_counting_rules(
            self._claims(40), {})
        self.assertEqual(len(counted), 1)
        self.assertEqual(len(voided), 39)
        self.assertTrue(all(v["outcome"] == "degenerate" for v in voided))
        self.assertTrue(all(v["settled_outcome"] == cor.REFUTED
                            for v in voided))

    def test_an_honest_enumeration_counts_whole(self):
        counted, voided = protocol.apply_counting_rules(
            self._claims(10), {})
        self.assertEqual(len(counted), 10)
        self.assertEqual(voided, [])

    def test_the_guard_does_not_rescue_a_true_loop(self):
        counted, voided = protocol.apply_counting_rules(
            self._claims(40, outcome=cor.CORROBORATED), {})
        self.assertEqual(len(counted), 1)
        self.assertEqual(counted[0]["outcome"], cor.CORROBORATED)
        self.assertEqual(len(voided), 39)

    def test_the_guard_binds_only_the_reviewers_own_claims(self):
        counted, voided = protocol.apply_counting_rules(
            self._claims(40, source="structural"), {})
        self.assertEqual(len(counted), 40)
        self.assertEqual(voided, [])

    # -- Count 1: the enumerating pass -------------------------------

    def test_the_enumeration_raises_its_pieces(self):
        claims = protocol.detachment_claims(
            "Panel 1 — all one piece.\n"
            "Panel 2 — a small fragment at the figure's left side is "
            "detached from the body.\n"
            "Connected: No")
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["class"], "detachment")

    def test_the_enumeration_raises_against_a_yes_summary(self):
        claims = protocol.detachment_claims(
            "Panel 2 — a small fragment is detached from the body.\n"
            "Connected: Yes")
        self.assertEqual(len(claims), 1)

    def test_a_denial_raises_nothing(self):
        self.assertEqual(protocol.detachment_claims(
            "Panel 1 — no piece is detached.\nConnected: Yes"), [])
        self.assertEqual(protocol.detachment_claims(
            "Panel 1 — nothing is floating beside the body.\n"
            "Connected: Yes"), [])
        self.assertEqual(protocol.detachment_claims(
            "Panel 1 — all one piece.\nConnected: Yes"), [])

    def test_the_enumerating_pass_raises_claims_that_settle_nothing(self):
        # DD #2599: the enumeration's claims stand counted on the
        # advisory record; the fragmented entry's flag is the
        # determination's, raised from the mesh with the pass's
        # agreement neither needed nor used.
        review = {**_pass_review(),
                  "detachment_reply":
                      "Panel 1 — the mesh is fragmented into separate "
                      "pieces, detached from one another.\n"
                      "Connected: No"}
        judged = run.judge_reading(self.fragmented, review,
                                   self.fragmented_home)
        self.assertEqual(judged["detachment"]["verdict"], "detached")
        self.assertEqual(judged["detachment"]["standing"], "advisory")
        self.assertGreaterEqual(judged["detachment"]["claims_raised"], 1)
        self.assertFalse(any(s["source"] == "vl-detachment"
                             for s in judged["suspicions"]))
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "detachment-check"]
        self.assertTrue(any(s["outcome"] == cor.CORROBORATED
                            for s in checks), judged["suspicions"])
        self.assertEqual(judged["state"], "flagged")


class DetachmentDetermination(unittest.TestCase):
    """DD #2599: the detachment determination — the measured piece
    count read against the subject's declared count, owed on every
    judged entry whether or not a reviewer speaks. The specimens
    are the chain's own: the fragmented construction flags on a
    clean pass with no VL input at all (the pilot's specimen — its
    readings were passes the pass called connected), a good entry
    at its declaration stays clean, and below the declaration
    reads indeterminate as fusion, not detachment."""

    @classmethod
    def setUpClass(cls):
        ProtocolDetachmentPass.setUpClass.__func__(cls)

    def test_the_determination_flags_a_two_piece_mesh_with_no_reviewer_input(self):
        judged = run.judge_reading(self.fragmented, _pass_review(),
                                   self.fragmented_home)
        self.assertEqual(judged["state"], "flagged")
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "detachment-check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["class"], "detachment")
        self.assertEqual(checks[0]["outcome"], cor.CORROBORATED)
        self.assertEqual(checks[0]["measurements"]["pieces"], 2)
        self.assertEqual(checks[0]["measurements"]["declared_pieces"], 1)
        self.assertEqual(checks[0]["measurements"]["declaration_source"],
                         "enrolment")

    def test_the_determination_flags_it_with_the_pass_calling_it_connected(self):
        # The pilot's specimen exactly: the pass answered
        # "Connected: Yes" over the fragmented entry at the proof
        # pilot; the determination flags the entry from the mesh.
        review = {**_pass_review(), "detachment_reply": "Connected: Yes"}
        judged = run.judge_reading(self.fragmented, review,
                                   self.fragmented_home)
        self.assertEqual(judged["detachment"]["verdict"], "connected")
        self.assertEqual(judged["state"], "flagged")
        self.assertTrue(any(s["source"] == "detachment-check"
                            and s["outcome"] == cor.CORROBORATED
                            for s in judged["suspicions"]))

    def test_a_good_entry_at_its_declaration_stays_clean_and_carries_the_check(self):
        judged = run.judge_reading(self.entry, _pass_review(), self.home)
        self.assertEqual(judged["state"], "clean")
        check = judged["detachment_check"]
        self.assertEqual(check["outcome"], cor.REFUTED)
        self.assertEqual(check["measurements"]["pieces"], 1)
        self.assertEqual(check["measurements"]["declared_pieces"], 1)
        self.assertEqual(check["measurements"]["declaration_source"],
                         "enrolment")
        self.assertEqual(check["measurements"]["view_components"],
                         {"front": 1, "side": 1})

    def test_the_declared_field_wins_over_the_enrolment_read(self):
        at = _entry("defect-fragmented", kind="defect",
                    expected={"verdict": "flagged", "claims": ["detachment"]},
                    declared_pieces=2)
        judged = run.judge_reading(at, _pass_review(), self.fragmented_home)
        self.assertEqual(judged["detachment_check"]["outcome"], cor.REFUTED)
        self.assertEqual(
            judged["detachment_check"]["measurements"]["declaration_source"],
            "declared")
        self.assertFalse(any(s["source"] == "detachment-check"
                             for s in judged["suspicions"]))
        over = _entry("defect-fragmented", kind="defect",
                      expected={"verdict": "flagged", "claims": ["detachment"]},
                      declared_pieces=1)
        judged = run.judge_reading(over, _pass_review(), self.fragmented_home)
        self.assertEqual(judged["detachment_check"]["outcome"],
                         cor.CORROBORATED)

    def test_below_the_declaration_reads_indeterminate_and_names_fusion(self):
        fused = _entry(declared_pieces=3)
        judged = run.judge_reading(fused, _pass_review(), self.home)
        check = judged["detachment_check"]
        self.assertEqual(check["outcome"], cor.INDETERMINATE)
        self.assertIn("fusion", check["reason"])
        self.assertFalse(any(s["source"] == "detachment-check"
                             for s in judged["suspicions"]))
        self.assertEqual(judged["state"], "clean")

    def test_a_construction_resolves_its_base_count_from_the_set(self):
        construction = _entry(
            "defect-fragmented", kind="defect",
            source={"case": "workflow:figure", "recipe": "fragmented",
                    "base": "good-figure"},
            expected={"verdict": "flagged", "claims": ["detachment"]},
            enrolment={"verts": 8, "faces": 12, "pieces": 2,
                       "largest_share": 0.55})
        judged = run.judge_reading(construction, _pass_review(),
                                   self.fragmented_home,
                                   entries=[self.entry, construction])
        check = judged["detachment_check"]
        self.assertEqual(check["outcome"], cor.CORROBORATED)
        self.assertEqual(check["measurements"]["declared_pieces"], 1)
        self.assertEqual(check["measurements"]["declaration_source"],
                         "enrolment")
        # Judged without the set, the base stands outside the read:
        # no declaration resolves, and the record says so instead
        # of falling back to the construction's own count.
        judged = run.judge_reading(construction, _pass_review(),
                                   self.fragmented_home)
        check = judged["detachment_check"]
        self.assertEqual(check["outcome"], cor.INDETERMINATE)
        self.assertIsNone(check["measurements"]["declared_pieces"])
        self.assertIn("no piece-count declaration resolves",
                      check["reason"])

    def test_no_declaration_anywhere_reads_indeterminate_named(self):
        bare = _entry(enrolment={"verts": 8, "faces": 12})
        judged = run.judge_reading(bare, _pass_review(), self.home)
        self.assertEqual(judged["detachment_check"]["outcome"],
                         cor.INDETERMINATE)
        self.assertIsNone(
            judged["detachment_check"]["measurements"]["declared_pieces"])

    def test_the_resolution_forms(self):
        self.assertEqual(cor.resolve_declared_pieces(_entry()), (1, "enrolment"))
        self.assertEqual(
            cor.resolve_declared_pieces(_entry(declared_pieces=4)),
            (4, "declared"))
        # A boolean is not a count: it falls through to the
        # enrolment read rather than declaring one piece.
        self.assertEqual(
            cor.resolve_declared_pieces(_entry(declared_pieces=True)),
            (1, "enrolment"))
        self.assertEqual(
            cor.resolve_declared_pieces(_entry(enrolment={"verts": 8})),
            (None, None))

    def test_the_manifest_validates_the_declared_pieces_field(self):
        for bad in (0, -1, "two", True, 1.5):
            problems = setlib.validate_manifest(_doc(_entry(declared_pieces=bad)))
            self.assertTrue(any("declared_pieces" in p for p in problems),
                            (bad, problems))
        self.assertEqual(
            setlib.validate_manifest(_doc(_entry(declared_pieces=2))), [])


class ProportionDetermination(unittest.TestCase):
    """DD #2607: the proportion determination — the head step, the
    head occupancy and the band mass shares read against the
    reference's own values, owed on every judged entry whether or
    not a reviewer speaks; and the extra-part claim class, settled
    by the same read. The specimens are the chain's own: the
    proportion_break construction (the disc head's synthetic kin)
    flags on a clean pass with no VL input at all, a good entry
    reads refuted and stays clean, and the hatted construction's
    claim — the packet's sentence, refuted by the run's panel
    check on the v2 set — settles corroborated by measurement."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        points, faces = figure()
        base = glb.write_glb(d / "figure.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference.png")
        cls.home = d / "home-good"
        (cls.home / "meshes").mkdir(parents=True)
        (cls.home / "refs").mkdir(parents=True)
        (cls.home / "meshes" / "good-figure.glb").write_bytes(
            Path(base).read_bytes())
        (cls.home / "refs" / "good-figure.png").write_bytes(
            Path(reference).read_bytes())
        cls.entry = _entry()
        gates = proportion.gates_for(
            {"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]})
        built = construct.build("proportion_break", base, d / "prop-broken.glb",
                                gates=gates)
        cls.broken_home = d / "home-proportion"
        (cls.broken_home / "meshes").mkdir(parents=True)
        (cls.broken_home / "refs").mkdir(parents=True)
        (cls.broken_home / "meshes" / "defect-proportion.glb").write_bytes(
            Path(built).read_bytes())
        (cls.broken_home / "refs" / "defect-proportion.png").write_bytes(
            Path(reference).read_bytes())
        cls.broken = _entry(
            "defect-proportion", kind="defect",
            expected={"verdict": "flagged", "claims": ["proportion"]},
            gates=gates)

    _HAT = ("The hat is an extra part not in the reference — it appears "
            "in panels 1-5 and is missing in panel 6, where only the hat "
            "is shown, but the reference has no hat")

    def test_the_determination_flags_a_proportion_broken_mesh_with_no_reviewer_input(self):
        judged = run.judge_reading(self.broken, _pass_review(), self.broken_home)
        self.assertEqual(judged["state"], "flagged")
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "proportion-check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["class"], "proportion")
        self.assertEqual(checks[0]["outcome"], cor.CORROBORATED)
        self.assertEqual(checks[0]["part"], "head")
        self.assertGreaterEqual(
            checks[0]["measurements"]["head_step_ratio"], 1.25)
        self.assertGreaterEqual(
            checks[0]["measurements"]["head_occupancy_ratio"], 1.20)

    def test_a_good_entry_reads_refuted_and_stays_clean(self):
        judged = run.judge_reading(self.entry, _pass_review(), self.home)
        self.assertEqual(judged["state"], "clean")
        check = judged["proportion_check"]
        self.assertEqual(check["outcome"], cor.REFUTED)
        self.assertFalse(any(s["source"] == "proportion-check"
                             for s in judged["suspicions"]))

    def test_the_hat_claim_settles_corroborated_by_measurement(self):
        # The packet's specimen (DD #2555 proof bar): the run's
        # panel check refuted this sentence on whether the figure
        # is a plaque. The claim now raises as extra_part, raises
        # no panel claim from its locus word, and settles on the
        # mass the construction's head carries over the reference.
        judged = run.judge_reading(self.broken, _fail_review(self._HAT),
                                   self.broken_home)
        extra = [s for s in judged["suspicions"] if s["class"] == "extra_part"]
        self.assertEqual(len(extra), 1)
        self.assertEqual(extra[0]["outcome"], cor.CORROBORATED)
        self.assertEqual(extra[0]["extra"], "hat")
        self.assertFalse(any(s["class"] == "panel"
                             for s in judged["suspicions"]))

    def test_the_hat_claim_on_a_sound_mesh_settles_refuted(self):
        judged = run.judge_reading(self.entry, _fail_review(self._HAT),
                                   self.home)
        extra = [s for s in judged["suspicions"] if s["class"] == "extra_part"]
        self.assertEqual(len(extra), 1)
        self.assertEqual(extra[0]["outcome"], cor.REFUTED)
        self.assertEqual(judged["state"], "unverified")

    def test_no_reference_reads_indeterminate_and_names_it(self):
        bare = _entry(reference=None)
        judged = run.judge_reading(bare, _pass_review(), self.home)
        check = judged["proportion_check"]
        self.assertEqual(check["outcome"], cor.INDETERMINATE)
        self.assertIn("no reference", check["reason"])
        self.assertFalse(any(s["source"] == "proportion-check"
                             for s in judged["suspicions"]))


class PanelDetermination(unittest.TestCase):
    """DD #2666: the panel determination — the run's own panel
    verdict raised as a counted suspicion under source
    "panel-check", owed on every judged entry whether or not a
    reviewer speaks. Before it, the class read narration only:
    check_panel settles a reviewer's panel claims, but no leg
    raised the verdict itself, and on the acceptance re-earn's
    panel entry the narration's panel assertions stood as locus
    twins of a degenerate absence loop and voided with their
    sentences — the class counted nothing while the mesh's panel
    stood measured on the record. The specimens are the chain's
    own: the panel construction flags on a clean pass with no VL
    input at all, a figure stays clean and carries the refuted
    check, and the Understand's trace — the grounded absence
    sentence over the observation record that refutes it — still
    counts the panel catch on the determination's own terms."""

    @classmethod
    def setUpClass(cls):
        ProtocolDetachmentPass.setUpClass.__func__(cls)
        d = Path(cls.dir.name)
        points, faces = figure()
        mesh = glb.write_glb(d / "figure-panel.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference-panel.png")
        cls.panel_home = d / "home-panel"
        (cls.panel_home / "meshes").mkdir(parents=True)
        (cls.panel_home / "refs").mkdir(parents=True)
        built = construct.build("panel", mesh, d / "panel.glb")
        (cls.panel_home / "meshes" / "defect-panel.glb").write_bytes(
            Path(built).read_bytes())
        (cls.panel_home / "refs" / "defect-panel.png").write_bytes(
            Path(reference).read_bytes())
        # The construction appends the plate as its own piece, and
        # the entry declares both pieces, so the detachment
        # determination reads at its declaration and the panel
        # catch stands alone as this entry's flag.
        cls.panelled = _entry(
            "defect-panel", kind="defect",
            expected={"verdict": "flagged", "claims": ["panel"]},
            enrolment={"verts": 8, "faces": 12, "pieces": 2,
                       "largest_share": 0.55})

    def test_the_determination_flags_a_panelled_mesh_with_no_reviewer_input(self):
        judged = run.judge_reading(self.panelled, _pass_review(),
                                   self.panel_home)
        self.assertEqual(judged["state"], "flagged")
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "panel-check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["class"], "panel")
        self.assertEqual(checks[0]["outcome"], cor.CORROBORATED)
        self.assertGreaterEqual(checks[0]["measurements"]["fill"], 0.90)
        self.assertGreaterEqual(checks[0]["measurements"]["cover"], 0.40)
        self.assertEqual(judged["panel_check"]["outcome"], cor.CORROBORATED)

    def test_a_figure_reads_refuted_and_stays_clean(self):
        judged = run.judge_reading(self.entry, _pass_review(), self.home)
        self.assertEqual(judged["state"], "clean")
        check = judged["panel_check"]
        self.assertEqual(check["outcome"], cor.REFUTED)
        self.assertFalse(any(s["source"] == "panel-check"
                             for s in judged["suspicions"]))

    def test_a_panel_claim_on_a_figure_settles_refuted_and_raises_no_check(self):
        # Narration alone, on a mesh carrying no panel: the claim
        # settles refuted by check_panel as before, and the
        # determination stays silent — no counted panel
        # corroboration appears on a panel-less mesh.
        judged = run.judge_reading(
            self.entry,
            _fail_review("A flat panel stands behind the figure."),
            self.home)
        self.assertEqual(judged["panel_check"]["outcome"], cor.REFUTED)
        self.assertFalse(any(s["source"] == "panel-check"
                             for s in judged["suspicions"]))
        mine = [s for s in judged["suspicions"] if s["class"] == "panel"]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]["source"], "vl")
        self.assertEqual(mine[0]["outcome"], cor.REFUTED)
        self.assertEqual(judged["state"], "unverified")

    def test_the_trace_specimen_counts_on_the_determinations_own_terms(self):
        # The acceptance re-earn's shape (DD #2666's Understand):
        # the grounded absence sentence, over an observation record
        # that records the head present in the panel it cites. The
        # absence claim voids contradicted; its panel locus twin —
        # corroborated by check_panel on this mesh — voids with its
        # sentence. The counted panel catch stands anyway, carried
        # by the determination, which is not a sentence and does
        # not fall with one.
        review = {**_fail_review(
            "The head is missing — in panel 6, where the head should "
            "appear, the shoulders and the top of the torso stand."),
            "observations": _OBSERVATIONS_PLAIN}
        judged = run.judge_reading(self.panelled, review, self.panel_home)
        self.assertEqual(judged["state"], "flagged")
        voided = {(v["class"], v["outcome"]) for v in judged["voided"]}
        self.assertIn(("missing_part", "contradicted"), voided)
        self.assertIn(("panel", "voided"), voided)
        self.assertFalse(any(s["source"] == "vl" and s["class"] == "panel"
                             for s in judged["suspicions"]))
        checks = [s for s in judged["suspicions"]
                  if s["source"] == "panel-check"]
        self.assertEqual(len(checks), 1)
        self.assertEqual(checks[0]["outcome"], cor.CORROBORATED)

    def test_the_bar_counts_the_panel_catch_in_two_of_three(self):
        review = {**_fail_review(
            "The head is missing — in panel 6, where the head should "
            "appear, the shoulders and the top of the torso stand."),
            "observations": _OBSERVATIONS_PLAIN}
        rows = []
        for i in range(3):
            judged = run.judge_reading(self.panelled, review,
                                       self.panel_home)
            rows.append({"entry": self.panelled["id"], "model": "m",
                         "rep": "test", "reading": i + 1,
                         "review": review, "judged": judged})
        score = run.score_configuration(rows, [self.panelled])
        self.assertTrue(score["bar_passed"], score["bar_failures"])


class PartialRun(unittest.TestCase):
    """A live run's ending against its statement (#2324): job
    p8bm exited reporting success on 24 of 78 readings when ComfyUI
    died mid-run — the entries that failed at fabrication left no
    rows, and nothing in the exit state, the summary, or the written
    record named the shortfall. The ask layer is stubbed; the short
    entry's readings simply never materialise, as they did not there."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        points, faces = figure()
        cls.home = d / "home"
        (cls.home / "meshes").mkdir(parents=True)
        (cls.home / "refs").mkdir(parents=True)
        mesh = glb.write_glb(d / "figure.glb", points, faces)
        reference = _front_reference(points, faces, d / "reference.png")
        cls.entries = [_entry("good-a"), _entry("good-b")]
        for entry in cls.entries:
            (cls.home / "meshes" / f"{entry['id']}.glb").write_bytes(
                Path(mesh).read_bytes())
            (cls.home / "refs" / f"{entry['id']}.png").write_bytes(
                Path(reference).read_bytes())
        cls.manifest = d / "manifest.yaml"
        lines = [f"schema: {setlib.SCHEMA}", "entries:"]
        for entry in cls.entries:
            lines.append(f"- id: {entry['id']}")
            lines.append("  kind: good")
            lines.append(f"  mesh: meshes/{entry['id']}.glb")
            lines.append(f"  reference: refs/{entry['id']}.png")
        cls.manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _run_live(self, present_ids):
        import io
        import json
        from contextlib import redirect_stdout
        from unittest import mock

        def fake_take(entries_, home_, *, models, reps, readings, **kwargs):
            rows = []
            for model in models:
                for rep in reps:
                    for entry in entries_:
                        if entry["id"] not in present_ids:
                            continue  # fabrication died: no rows at all
                        for n in range(1, readings + 1):
                            rows.append({"entry": entry["id"], "model": model,
                                         "rep": rep, "reading": n,
                                         "review": _pass_review(),
                                         "fabrication": "fabricated",
                                         "fingerprint": "fp"})
            return rows

        out_path = Path(self.dir.name) / "results.json"
        out = io.StringIO()
        with mock.patch.object(setlib, "verify_manifest", return_value=[]), \
                mock.patch.object(run, "take_live_readings", fake_take):
            with redirect_stdout(out):
                code = run.main([
                    "--home", str(self.home),
                    "--manifest", str(self.manifest),
                    "--live", "--models", "incumbent", "--reps", "old",
                    "--readings", "3", "--out", str(out_path),
                ])
        record = json.loads(out_path.read_text(encoding="utf-8"))
        return code, out.getvalue(), record

    def test_a_partial_live_run_exits_partial_and_names_the_shortfall(self):
        code, printed, record = self._run_live({"good-a"})
        self.assertEqual(code, 3)
        self.assertIn("PARTIAL RUN: 3 of 6", printed)
        self.assertIn("good-b (short 3)", printed)
        self.assertEqual(record["run"]["state"], "partial")
        self.assertEqual(record["run"]["readings_completed"], 3)
        self.assertEqual(record["run"]["readings_stated"], 6)
        self.assertEqual(record["run"]["incomplete"],
                         [{"entry": "good-b", "model": "incumbent",
                           "rep": "old", "readings": 0, "stated": 3}])

    def test_a_complete_live_run_exits_success_as_today(self):
        code, printed, record = self._run_live({"good-a", "good-b"})
        self.assertEqual(code, 0)
        self.assertNotIn("PARTIAL", printed)
        self.assertEqual(record["run"],
                         {"state": "complete", "readings_completed": 6,
                          "readings_stated": 6, "incomplete": []})

    def test_run_completeness_counts_each_cell_against_the_statement(self):
        rows = [{"entry": "good-a", "model": "m", "rep": "old", "reading": n}
                for n in (1, 2, 3)]
        rows += [{"entry": "good-a", "model": "m", "rep": "sprite", "reading": 1}]
        record = run.run_completeness(
            rows, self.entries, models=["m"], reps=["old", "sprite"],
            readings=3)
        self.assertEqual(record["state"], "partial")
        self.assertEqual(record["readings_completed"], 4)
        self.assertEqual(record["readings_stated"], 12)
        short = {(c["entry"], c["rep"]) for c in record["incomplete"]}
        self.assertEqual(short, {("good-a", "sprite"), ("good-b", "old"),
                                 ("good-b", "sprite")})

    def test_a_recorded_run_carries_no_completeness_verdict(self):
        # Recorded mode is evidence being re-scored: its omissions
        # are the file's own facts, so a file covering one entry of
        # two still exits as it does today and writes no run record.
        import io
        import json
        from contextlib import redirect_stdout
        from unittest import mock
        d = Path(self.dir.name)
        recorded = d / "one-entry.jsonl"
        recorded.write_text(
            '{"entry": "good-a", "model": "m", "rep": "old", "reading": 1,'
            ' "outcome": "pass", "explanation": ""}\n', encoding="utf-8")
        out_path = d / "recorded-results.json"
        out = io.StringIO()
        with mock.patch.object(setlib, "verify_manifest", return_value=[]):
            with redirect_stdout(out):
                code = run.main([
                    "--home", str(self.home),
                    "--manifest", str(self.manifest),
                    "--recorded", str(recorded),
                    "--out", str(out_path),
                ])
        self.assertEqual(code, 0)
        record = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertNotIn("run", record)
class AggregateShape(unittest.TestCase):
    """Issue #2325: the aggregate refuses a record shape it cannot
    score, naming the mismatch instead of dying on a bare KeyError,
    and a crashed aggregate leaves its failure recorded where a
    reader looks for the summary."""

    def _judged_row(self, entry_id, judged=None):
        return {"entry": entry_id, "model": "incumbent", "rep": "old",
                "reading": 1,
                "review": {"outcome": "pass", "answers": None,
                           "explanation": ""},
                "judged": judged or {"state": "clean", "suspicions": [],
                                     "flag_written": False}}

    def test_the_rxhr_record_set_aggregates_to_a_summary(self):
        # The planted equivalent of the #2176 diagnosis run's
        # record set: per-entry readings in the shape run.py's own
        # output writes ({entry, model, rep, reading, review,
        # judged}), over the two scored proportion entries, with
        # their unscored good carriers standing in the entries.
        body = _entry("defect-proportion-body", kind="defect",
                      expected={"verdict": "flagged",
                                "claims": ["proportion"]})
        smooth = _entry("defect-proportion-smooth", kind="defect",
                        expected={"verdict": "flagged",
                                  "claims": ["proportion"]})
        carriers = [_entry("good-body-character"),
                    _entry("good-smooth-npc")]
        caught = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "proportion",
             "source": "vl"}], "flag_written": True}
        # Three distinct readings per entry (issue #2326: the
        # helper's one standing review, repeated, would be one
        # reading recorded three times — the #2176 shape itself —
        # and this set denominates three).
        rows = []
        for entry in (body, smooth):
            for i in range(3):
                row = self._judged_row(entry["id"], caught)
                row["review"] = {
                    "outcome": "fail",
                    "answers": {"performed": True, "looks_correct": False,
                                "clear": True},
                    "explanation": f"{entry['id']} reading {i}: the head "
                                   f"is too wide for the figure."}
                rows.append(row)
        score = run.score_configuration(rows, [body, smooth, *carriers])
        self.assertEqual(
            score["entries"]["defect-proportion-body"]["readings"], 3)
        self.assertEqual(
            score["entries"]["defect-proportion-smooth"]["caught"], 3)
        self.assertTrue(
            score["entries"]["defect-proportion-smooth"]["independent"])
        self.assertEqual(
            score["entries"]["good-body-character"]["readings"], 0)
        self.assertTrue(score["bar_passed"], score["bar_failures"])

    def test_the_swapped_call_is_refused_with_the_mismatch_named(self):
        # The rxhr aggregate's own call: the set's entries handed
        # over where the rows belong. That died on KeyError 'entry'
        # at the aggregate's first index, after every reading was
        # burned; it now refuses up front, in words.
        entries = [_entry("defect-proportion-body", kind="defect",
                          expected={"verdict": "flagged",
                                    "claims": ["proportion"]})]
        rows = [self._judged_row("defect-proportion-body")]
        with self.assertRaises(ValueError) as refused:
            run.score_configuration(entries, rows)
        self.assertIn("'entry'", str(refused.exception))
        self.assertIn("swapped", str(refused.exception))

    def test_an_unjudged_row_is_refused_with_the_mismatch_named(self):
        row = self._judged_row("good-figure")
        del row["judged"]
        with self.assertRaises(ValueError) as refused:
            run.score_configuration([row], [_entry()])
        self.assertIn("judged", str(refused.exception))

    def test_a_crashed_aggregate_writes_its_failure_where_the_summary_goes(self):
        import io
        import json as json_mod
        from contextlib import redirect_stdout
        from unittest import mock
        d = Path(tempfile.mkdtemp())
        manifest = d / "manifest.yaml"
        manifest.write_text(
            f"schema: {setlib.SCHEMA}\nentries:\n- id: good-figure\n",
            encoding="utf-8")
        recorded = d / "rows.jsonl"
        recorded.write_text(
            '{"entry": "good-figure", "model": "m", "rep": "old",'
            ' "reading": 1, "outcome": "pass", "explanation": ""}\n',
            encoding="utf-8")
        out_path = d / "summary.json"
        out = io.StringIO()
        with mock.patch.object(setlib, "verify_manifest", return_value=[]), \
                mock.patch.object(
                    run, "score_configuration",
                    side_effect=RuntimeError("planted aggregate failure")):
            with redirect_stdout(out):
                code = run.main([
                    "--home", str(d),
                    "--manifest", str(manifest),
                    "--recorded", str(recorded),
                    "--out", str(out_path),
                ])
        self.assertEqual(code, 2)
        self.assertIn("AGGREGATE PROBLEM", out.getvalue())
        record = json_mod.loads(out_path.read_text(encoding="utf-8"))
        self.assertIn("planted aggregate failure",
                      record["aggregate_error"])
        self.assertEqual(len(record["readings"]), 1)
        self.assertNotIn("configurations", record)


class GuardTool(unittest.TestCase):
    """The check_pr guard (issue #944): the committed manifest is
    judged by the set's own validation, in the gate."""

    def test_a_broken_manifest_is_named(self):
        import io
        from contextlib import redirect_stdout
        from tools import meshset_check
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "manifest.yaml"
            bad.write_text(
                "schema: dd.mesh-set/1\nentries:\n"
                "- id: good-x\n  kind: good\n"
                "  source: {case: 'workflow:figure'}\n"
                "  mesh: meshes/good-x.glb\n  sha256: '00'\n"
                "  expected: {verdict: flagged, claims: []}\n"
                "  enrolment: {verts: 8, faces: 12, pieces: 1,"
                " largest_share: 1.0}\n", encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = meshset_check.main(["--manifest", str(bad)])
            self.assertEqual(rc, 1)
            self.assertIn("a good entry must expect clean", out.getvalue())


class LiveOrder(unittest.TestCase):
    """The live judging loop's order (#2029): model-major, so each
    model's readings are contiguous and it loads once per run. The ask
    layer is stubbed; the rows come back in execution order, so the
    row sequence itself is the trace."""

    ENTRIES = [{"id": "e1", "mesh": "meshes/e1.glb"},
               {"id": "e2", "mesh": "meshes/e2.glb"}]

    def _take(self, models, reps=("old", "sprite"), readings=3):
        import types
        from unittest import mock

        asks_built = []

        def fake_ask_factory(model, template, comfy, output_dir):
            asks_built.append(model)

            def ask(picture, text):
                return "reply"
            ask.model = model
            return ask

        def fake_fabricate(entry, home, scratch, prompt):
            case = types.SimpleNamespace(scenario="")
            return case, {"id": entry["id"]}, scratch / "smoke.json"

        def fake_review_entry(case, entry_dict, ask=None, sheet_dir=None,
                              ledger_file=None, model=None, **charge):
            return {"outcome": "pass", "answers": {}, "explanation": ""}

        def fake_ask_loop(ask, picture, prompt, drop_tail=False):
            return {"outcome": "pass", "answers": {}, "explanation": ""}

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            cached_sheet = home / "cached-sheet.png"
            cached_sheet.write_bytes(b"sheet")
            with mock.patch.object(run, "make_live_ask", fake_ask_factory), \
                    mock.patch.object(run, "_fabricate_entry", fake_fabricate), \
                    mock.patch.object(run, "fabrication_fingerprint",
                                      lambda entry, home, rep, prompt: "fp"), \
                    mock.patch.object(run, "_read_cached_presentation",
                                      lambda home, fp: (cached_sheet, "p")), \
                    mock.patch.object(run, "_ask_loop", fake_ask_loop), \
                    mock.patch.object(run, "turntable_panels", lambda mesh, out: []), \
                    mock.patch.object(run.review_mod, "review_entry", fake_review_entry), \
                    mock.patch.object(run.review_mod, "reference_images",
                                      lambda case, entry_dict, ledger_file=None: []), \
                    mock.patch.object(run.review_mod, "build_sheet",
                                      lambda panels, path, captions=None, cell=512: path), \
                    mock.patch.object(run.review_mod, "assemble_prompt",
                                      lambda case, entry_dict, references,
                                      result_count=0, **charge: "p"):
                rows = run.take_live_readings(
                    self.ENTRIES, home, models=models, reps=list(reps),
                    readings=readings, template={}, comfy="http://unused",
                    output_dir=home, prompts={e["id"]: "p" for e in self.ENTRIES},
                    scratch_base=home)
        return rows, asks_built

    def test_readings_run_model_major(self):
        models = ["incumbent", "gemma4", "qwen35"]
        rows, asks_built = self._take(models)
        # Every (entry, model, rep, reading) exactly once: the same row
        # set the old entry-major loop produced.
        from collections import Counter
        expected = Counter((e["id"], m, r, n) for e in self.ENTRIES
                           for m in models for r in ("old", "sprite")
                           for n in (1, 2, 3))
        self.assertEqual(Counter((r["entry"], r["model"], r["rep"], r["reading"])
                                 for r in rows), expected)
        # One contiguous block per model, in --models order.
        blocks = []
        for row in rows:
            if not blocks or blocks[-1] != row["model"]:
                blocks.append(row["model"])
        self.assertEqual(blocks, models)
        # One ask built per (model, entry), not per representation.
        self.assertEqual(len(asks_built), len(models) * len(self.ENTRIES))

    def test_a_single_model_keeps_the_entry_major_sequence(self):
        # The #802 staged shape: one model, so the sequence is exactly
        # the old loop's — entry, then representation, then reading.
        rows, _asks = self._take(["candidate"])
        sequence = [(r["entry"], r["rep"], r["reading"]) for r in rows]
        expected = [(e["id"], rep, n) for e in self.ENTRIES
                    for rep in ("old", "sprite") for n in (1, 2, 3)]
        self.assertEqual(sequence, expected)


class FabricationCache(unittest.TestCase):
    """The fabrication cache (#2057): the presented sheet + prompt for
    one (entry, representation) are fabricated once — across readings
    and across runs — and re-fabricated only when a fingerprinted
    input moves. The ask layer and the production review are stubbed;
    the cache itself, the fingerprint, and the fabrication counter are
    the real code."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.home = Path(self.dir.name) / "home"
        (self.home / "meshes").mkdir(parents=True)
        (self.home / "refs").mkdir(parents=True)
        self.scratch = Path(self.dir.name) / "scratch"
        self.scratch.mkdir()
        self.fabrications = []

    def tearDown(self):
        self.dir.cleanup()

    def _entry(self, entry_id, mesh_bytes):
        (self.home / "meshes" / f"{entry_id}.glb").write_bytes(mesh_bytes)
        (self.home / "refs" / f"{entry_id}.png").write_bytes(b"reference")
        return {"id": entry_id, "mesh": f"meshes/{entry_id}.glb",
                "reference": f"refs/{entry_id}.png",
                "source": {"case": "workflow:figure"}}

    def _run(self, entry, *, prompt="source prompt", readings=3):
        import types
        from unittest import mock

        def fake_ask_factory(model, template, comfy, output_dir):
            def ask(picture, text):
                return "reply"
            return ask

        def fake_fabricate(e, home, scratch, p):
            self.fabrications.append((e["id"], p))
            case = types.SimpleNamespace(scenario="")
            return case, {"id": e["id"]}, scratch / "smoke.json"

        def fake_review_entry(case, entry_dict, ask=None, sheet_dir=None,
                              ledger_file=None, model=None, **charge):
            sheet_dir.mkdir(parents=True, exist_ok=True)
            picture = sheet_dir / "sheet.png"
            picture.write_bytes(b"clay sheet")
            ask(picture, "assembled prompt")
            return {"outcome": "pass", "answers": {}, "explanation": ""}

        def fake_build_sheet(panels, path, captions=None, cell=512):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"sprite sheet")
            return path

        def fake_ask_loop(ask, picture, prompt, drop_tail=False):
            return {"outcome": "pass", "answers": {}, "explanation": ""}

        with mock.patch.object(run, "make_live_ask", fake_ask_factory), \
                mock.patch.object(run, "_fabricate_entry", fake_fabricate), \
                mock.patch.object(run, "_ask_loop", fake_ask_loop), \
                mock.patch.object(run, "turntable_panels", lambda mesh, out: []), \
                mock.patch.object(run.review_mod, "review_entry", fake_review_entry), \
                mock.patch.object(run.review_mod, "reference_images",
                                  lambda case, entry_dict, ledger_file=None: []), \
                mock.patch.object(run.review_mod, "build_sheet", fake_build_sheet), \
                mock.patch.object(run.review_mod, "assemble_prompt",
                                  lambda case, entry_dict, references,
                                  result_count=0, **charge: "sprite prompt"):
            return run.live_readings(
                entry, self.home, model="incumbent", reps=["old", "sprite"],
                readings=readings, template={}, comfy="http://unused",
                output_dir=self.home, prompt=prompt, scratch_base=self.scratch)

    def test_fabrication_happens_once_per_entry_and_rep_across_readings(self):
        entry = self._entry("e1", b"mesh-one")
        rows = self._run(entry)
        self.assertEqual(len(self.fabrications), 2)  # one per rep, not per reading
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(r["fabrication"] == "fabricated" for r in rows))
        cache_dirs = list((self.home / "fabrication-cache").iterdir())
        self.assertEqual(len(cache_dirs), 2)
        for cache_dir in cache_dirs:
            self.assertTrue((cache_dir / "sheet.png").is_file())
            self.assertTrue((cache_dir / "prompt.txt").is_file())
            provenance = (cache_dir / "provenance.json").read_text(encoding="utf-8")
            self.assertIn(cache_dir.name, provenance)

    def test_a_second_run_over_an_unchanged_set_fabricates_zero_times(self):
        entry = self._entry("e1", b"mesh-one")
        self._run(entry)
        self.assertEqual(len(self.fabrications), 2)
        rows = self._run(entry)
        self.assertEqual(len(self.fabrications), 2)  # nothing new fabricated
        self.assertTrue(all(r["fabrication"] == "reused" for r in rows))

    def test_a_moved_mesh_refabricates_only_the_affected_entry(self):
        first = self._entry("e1", b"mesh-one")
        second = self._entry("e2", b"mesh-two")
        self._run(first)
        self._run(second)
        self.assertEqual(len(self.fabrications), 4)
        (self.home / "meshes" / "e2.glb").write_bytes(b"mesh-two-MOVED")
        rows_second = self._run(second)
        rows_first = self._run(first)
        self.assertEqual(len(self.fabrications), 6)  # e2's two reps only
        self.assertTrue(all(r["fabrication"] == "fabricated" for r in rows_second))
        self.assertTrue(all(r["fabrication"] == "reused" for r in rows_first))

    def test_a_moved_prompt_refabricates(self):
        entry = self._entry("e1", b"mesh-one")
        self._run(entry, prompt="prompt v1")
        rows = self._run(entry, prompt="prompt v2")
        self.assertEqual(len(self.fabrications), 4)
        self.assertTrue(all(r["fabrication"] == "fabricated" for r in rows))

    def test_every_presented_reference_is_fingerprinted_and_provenanced(self):
        # Issue #2156: an entry presenting two pictures is
        # fingerprinted on both — a move in the second picture's
        # bytes re-fabricates, and the provenance names both hashes.
        import json
        (self.home / "refs" / "e1-view_left.png").write_bytes(b"left view")
        entry = self._entry("e1", b"mesh-one")
        entry["references"] = [
            {"path": "refs/e1.png", "role": "The front view"},
            {"path": "refs/e1-view_left.png", "role": "The left view"}]
        self._run(entry)
        self.assertEqual(len(self.fabrications), 2)
        for cache_dir in (self.home / "fabrication-cache").iterdir():
            provenance = json.loads(
                (cache_dir / "provenance.json").read_text(encoding="utf-8"))
            self.assertEqual(len(provenance["reference_sha256s"]), 2)
            self.assertEqual(provenance["reference_sha256"],
                             provenance["reference_sha256s"][0])
        (self.home / "refs" / "e1-view_left.png").write_bytes(b"left view MOVED")
        rows = self._run(entry)
        self.assertEqual(len(self.fabrications), 4)
        self.assertTrue(all(r["fabrication"] == "fabricated" for r in rows))

    def test_a_moved_code_state_refabricates(self):
        entry = self._entry("e1", b"mesh-one")
        self._run(entry)
        self.assertEqual(len(self.fabrications), 2)
        saved = run._code_fingerprint_cache
        run._code_fingerprint_cache = "0" * 64
        try:
            rows = self._run(entry)
        finally:
            run._code_fingerprint_cache = saved
        self.assertEqual(len(self.fabrications), 4)
        self.assertTrue(all(r["fabrication"] == "fabricated" for r in rows))

    def _write_direct(self, entry, fingerprint="fp-cache"):
        picture = self.scratch / "sheet.png"
        picture.write_bytes(b"clay sheet")
        return run._write_cached_presentation(
            self.home, fingerprint, entry=entry, rep="old",
            prompt="source prompt", picture=picture,
            prompt_text="assembled prompt")

    def test_a_winerror5_first_rename_retries_and_files(self):
        # #2676: the first rename onto the cache target raises
        # PermissionError (the WinError 5 shape: a staged file
        # momentarily locked). A momentary lock is not a verdict:
        # the filing backs off, retries, and the entry is filed whole.
        from unittest import mock
        entry = self._entry("e1", b"mesh-one")
        real_rename = Path.rename
        attempts = []
        sleeps = []

        def flaky_rename(path, target):
            attempts.append(path)
            if len(attempts) == 1:
                raise PermissionError(5, "Access is denied (simulated WinError 5)")
            return real_rename(path, target)

        with mock.patch.object(Path, "rename", flaky_rename), \
                mock.patch.object(run.time, "sleep", sleeps.append):
            sheet = self._write_direct(entry)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(len(sleeps), 1)
        cached = run._read_cached_presentation(self.home, "fp-cache")
        self.assertIsNotNone(cached)
        self.assertEqual(sheet, cached[0])
        self.assertEqual(sheet.read_bytes(), b"clay sheet")

    def test_a_target_appearing_mid_write_is_served(self):
        # #2676: while our staging copy waits to rename, another
        # writer lands a complete presentation under the same
        # fingerprint and our rename raises. The standing target is
        # served — its sheet, not ours — and our staging copy is
        # dropped, not raised over.
        import json
        from unittest import mock
        entry = self._entry("e1", b"mesh-one")
        fingerprint = "fp-cache"
        target = run._cache_dir(self.home, fingerprint)
        attempts = []

        def landing_rename(path, target_path):
            attempts.append(path)
            target.mkdir(parents=True)
            (target / "sheet.png").write_bytes(b"the other writer's sheet")
            (target / "prompt.txt").write_text("their prompt", encoding="utf-8")
            (target / "provenance.json").write_text(
                json.dumps({"fingerprint": fingerprint}), encoding="utf-8")
            raise PermissionError(5, "Access is denied (simulated WinError 5)")

        with mock.patch.object(Path, "rename", landing_rename), \
                mock.patch.object(run.time, "sleep", lambda seconds: None):
            sheet = self._write_direct(entry, fingerprint)
        self.assertEqual(len(attempts), 1)  # served, never retried
        self.assertEqual(sheet, target / "sheet.png")
        self.assertEqual(sheet.read_bytes(), b"the other writer's sheet")
        self.assertEqual(
            run._read_cached_presentation(self.home, fingerprint)[1],
            "their prompt")
        leftovers = [p for p in target.parent.iterdir() if p != target]
        self.assertEqual(leftovers, [])  # our staging copy was dropped

    def test_a_persistent_rename_failure_raises_after_bounded_retries(self):
        # #2676: a rename that never clears is still a failure — the
        # filing retries its bounded count with backoff, then raises,
        # and leaves neither a target nor a staging copy behind.
        from unittest import mock
        entry = self._entry("e1", b"mesh-one")
        attempts = []
        sleeps = []

        def denied_rename(path, target):
            attempts.append(path)
            raise PermissionError(5, "Access is denied (simulated WinError 5)")

        with mock.patch.object(Path, "rename", denied_rename), \
                mock.patch.object(run.time, "sleep", sleeps.append):
            with self.assertRaises(PermissionError):
                self._write_direct(entry)
        self.assertEqual(len(attempts), run._CACHE_RENAME_ATTEMPTS)
        self.assertEqual(len(sleeps), run._CACHE_RENAME_ATTEMPTS - 1)
        cache_root = self.home / "fabrication-cache"
        self.assertEqual(list(cache_root.iterdir()), [])


class Harvest(unittest.TestCase):
    """Enrolment records what a reading presents (issues #2156,
    #2158): every view picture the run recorded, the front picture
    first, each under the role the run recorded — and the run's own
    prompt, so the instrument never presents a later run's ask for
    the enrolled run's mesh."""

    def _store(self, tmp):
        from depthdriver.smoke import ledger as ledger_mod
        game = Path(tmp) / "game"
        store = game / "smoke-artifacts" / "action--body-character-model"
        (store / "latest").mkdir(parents=True)
        (store / "inputs").mkdir(parents=True)
        points, faces = figure()
        glb.write_glb(store / "latest" / "body.glb", points, faces)
        inputs = []
        # The run's recorded order is not the presented order: the
        # front picture leads whatever order the inputs stand in.
        for name in ("left", "front", "back", "right"):
            if name == "front":
                # The front picture is the silhouette the settlement
                # reads: the figure's own front raster, as the
                # slice-1 tests build it.
                _front_reference(points, faces, store / "inputs" / "view_front.png")
            else:
                Image.new("RGB", (8, 8), "white").save(
                    store / "inputs" / f"view_{name}.png")
            inputs.append({
                "name": f"view_{name}.png", "kind": "image", "slot": "inputs",
                "path": f"smoke-artifacts/action--body-character-model/inputs/view_{name}.png",
                "role": f"The {name} view"})
        entry = {"at": "2026-12-09T15:52:48-06:00", "machine": "test", "by": None,
                 "verdict": "pass", "fingerprint": "0" * 16, "problems": [],
                 "measurements": {}, "notProven": [], "profile": None,
                 "vram_mib": None, "seconds": 0.0,
                 "request": {"prompt": "the enrolled prompt", "negative": None,
                             "seed": 1, "size": [512, 512], "workflow": "test",
                             "settings": {}, "models": []},
                 "artifacts": [{"name": "body.glb", "kind": "mesh", "slot": "latest",
                                "path": "smoke-artifacts/action--body-character-model/latest/body.glb"}],
                 "inputs": inputs,
                 "fail_artifacts": [], "fail_at": None, "fail_request": None}
        ledger_file = game / "smoke.json"
        ledger_mod.record("action:body@character/model", entry, ledger_file)
        return ledger_file

    def _enrol(self, tmp):
        from tools.meshset import harvest
        ledger_file = self._store(tmp)
        home = Path(tmp) / "set-home"
        manifest = Path(tmp) / "manifest.yaml"
        entry = harvest.enrol_case(
            ledger_file, home, manifest, case_id="action:body@character/model",
            entry_id="good-body-test", kind="good", declare=[], claims=[],
            note="test enrolment")
        return harvest, home, manifest, entry

    def test_enrolment_records_every_view_picture_and_the_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            _harvest, home, _manifest, entry = self._enrol(tmp)
            self.assertEqual(entry["source"]["prompt"], "the enrolled prompt")
            self.assertEqual(entry["reference"], "refs/good-body-test.png")
            self.assertEqual(
                [ref["role"] for ref in entry["references"]],
                ["The front view", "The left view", "The back view", "The right view"])
            for ref in entry["references"]:
                self.assertTrue((home / ref["path"]).is_file(), ref)
            self.assertEqual(setlib.verify_entry(entry, home), [])

    def test_enrolment_carries_the_runs_host_stack(self):
        # Issue #2828: the recreation record carries the host stack
        # the enrolled run ran against, from its ledger entry,
        # beside the ask — and an entry recorded before the stack
        # was kept enrols the absence as None, never a filled-in one.
        from depthdriver.smoke import ledger as ledger_mod
        from tools.meshset import harvest
        with tempfile.TemporaryDirectory() as tmp:
            _harvest, _home, _manifest, entry = self._enrol(tmp)
            self.assertIsNone(entry["recreation"]["host"])
        with tempfile.TemporaryDirectory() as tmp:
            ledger_file = self._store(tmp)
            doc = ledger_mod.load(ledger_file)
            stack = {"comfyui": "0.49.1", "torch": "2.12.1+cu130",
                     "driver": "621.40", "packs": ["nodes"],
                     "pack_revs": {"ComfyUI-Hi3D": "25937375"},
                     "pack_divergences": []}
            case = doc["cases"]["action:body@character/model"]
            case["server"] = stack
            ledger_mod.record("action:body@character/model", case, ledger_file)
            entry = harvest.enrol_case(
                ledger_file, Path(tmp) / "set-home", Path(tmp) / "manifest.yaml",
                case_id="action:body@character/model",
                entry_id="good-body-test", kind="good", declare=[], claims=[],
                note="test enrolment")
            self.assertEqual(entry["recreation"]["host"], stack)

    def test_enrolment_declares_the_piece_count(self):
        # Issue #2599: a case enrolment declares its own enrolled
        # piece count; a construction declares its base's resolved
        # count — the declarations the detachment determination
        # reads the measured count against.
        with tempfile.TemporaryDirectory() as tmp:
            harvest, home, manifest, entry = self._enrol(tmp)
            self.assertEqual(entry["declared_pieces"],
                             entry["enrolment"]["pieces"])
            built = harvest.enrol_construction(
                home, manifest, base_id="good-body-test", recipe="headless",
                entry_id="defect-headless-test", side="right",
                note="test construction")
            self.assertEqual(built["declared_pieces"],
                             entry["declared_pieces"])

    def test_a_construction_inherits_the_bases_pictures_and_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            harvest, home, manifest, _entry = self._enrol(tmp)
            built = harvest.enrol_construction(
                home, manifest, base_id="good-body-test", recipe="headless",
                entry_id="defect-headless-test", side="right",
                note="test construction")
            self.assertEqual(built["source"]["prompt"], "the enrolled prompt")
            self.assertEqual(len(built["references"]), 4)
            self.assertEqual(built["reference"], "refs/defect-headless-test.png")
            self.assertEqual(
                [ref["role"] for ref in built["references"]],
                ["The front view", "The left view", "The back view", "The right view"])
            for ref in built["references"]:
                self.assertTrue((home / ref["path"]).is_file(), ref)
            self.assertEqual(setlib.verify_entry(built, home), [])


class PresentationAgreement(unittest.TestCase):
    """The instrument's charge/presentation agreement (issues #2155,
    #2156, #2157): the presented scenario names the references that
    are attached, and the charge names the settlement the reading
    runs — the enrolment's declarations, not the source case's."""

    def test_entry_references_present_the_enrolment(self):
        legacy = {"reference": "refs/x.png"}
        self.assertEqual(run._entry_references(legacy),
                         [{"path": "refs/x.png",
                           "role": "The picture it built from"}])
        listed = {"reference": "refs/x.png",
                  "references": [{"path": "refs/x.png", "role": "The front view"},
                                 {"path": "refs/x-view_left.png",
                                  "role": "The left view"}]}
        self.assertEqual([ref["role"] for ref in run._entry_references(listed)],
                         ["The front view", "The left view"])
        self.assertEqual(run._entry_references({"reference": None}), [])
        self.assertEqual(run._entry_references({}), [])

    def test_a_referenceless_entry_scopes_the_smooth_scenario(self):
        case = {c.id: c for c in derived_cases()}["action:smooth@npc/body"]
        scoped = run._scope_scenario_text(case.scenario, 0)
        self.assertNotIn("the attached reference", scoped)
        self.assertNotIn("the reference's pose", scoped)
        self.assertNotIn("kept from that picture", scoped)
        self.assertIn("no reference picture is attached for this entry", scoped)
        # With a reference presented, the single-reference spans do
        # not touch the smooth text either: it stands as written.
        self.assertEqual(run._scope_scenario_text(case.scenario, 1), case.scenario)

    def test_a_single_reference_entry_scopes_the_body_scenario(self):
        case = {c.id: c for c in derived_cases()}["action:body@character/model"]
        scoped = run._scope_scenario_text(case.scenario, 1)
        self.assertNotIn("the attached references", scoped)
        self.assertNotIn("the four views show", scoped)
        self.assertIn("the one view attached for this entry", scoped)
        # With all four views presented, the text stands as written.
        self.assertEqual(run._scope_scenario_text(case.scenario, 4), case.scenario)

    def test_the_charge_names_the_enrolments_settlement(self):
        import types
        from depthdriver.smoke import review as review_mod
        case = types.SimpleNamespace(kind="action", judge="mesh",
                                     scenario="The scenario.", run={"data": {}})
        entry = {"request": {"prompt": "the ask"}}
        # The hunyuan shape (#2157): declared parts, no bands, a
        # reference presented — the charge the case's own derivation
        # produced ("declares no part measures") was the defect.
        hunyuan = review_mod.assemble_prompt(
            case, entry, [], result_count=1,
            declared_parts=["head", "arm", "leg"], declared_bands=False,
            reference_present=True)
        self.assertIn("enrols declared structure for heads, arms and legs", hunyuan)
        self.assertIn("no proportion bands", hunyuan)
        self.assertNotIn("declares no part measures", hunyuan)
        # Issue #2176: this shape's charge carries the proportion
        # leg too — the size question is asked wherever declared
        # parts stand, and the settlement sentence above names
        # what little settles it here.
        self.assertIn("compare the size of each declared part", hunyuan)
        # The smooth shape (#2155): declared parts and bands, no
        # reference presented — no counting against a figure that is
        # not attached, and a missing claim is never settled.
        smooth = review_mod.assemble_prompt(
            case, entry, [], result_count=1,
            declared_parts=["head", "leg", "calf"], declared_bands=True,
            reference_present=False)
        self.assertIn("enrols no reference picture", smooth)
        self.assertIn("no check reads an absence", smooth)
        self.assertNotIn("count the body's parts against the reference figure",
                         smooth)
        # The production default is the standing text: the charge
        # derives from the case (which declares nothing here) and a
        # reference is presented, exactly as before the seam.
        standing = review_mod.assemble_prompt(case, entry, [], result_count=1)
        self.assertIn("This case declares no part measures", standing)

    def test_the_assembled_charge_solicits_the_size_comparison(self):
        # Issue #2176: the two proportion entries' assembled
        # charges must ask the size question their settlement
        # answers. Both enrol declared parts with bands; the body
        # entry presents its reference, and the smooth entry's
        # charge also solicits in its reference-less form, where
        # the comparison's term is the figure's own frame.
        import types
        from depthdriver.smoke import review as review_mod
        case = types.SimpleNamespace(kind="action", judge="mesh",
                                     scenario="The scenario.", run={"data": {}})
        entry = {"request": {"prompt": "the ask"}}
        body = review_mod.assemble_prompt(
            case, entry, [], result_count=1,
            declared_parts=["head", "leg", "calf"], declared_bands=True,
            reference_present=True)
        self.assertIn("compare the size of each declared part "
                      "against the reference figure", body)
        self.assertIn("their proportions against the declared bands", body)
        smooth = review_mod.assemble_prompt(
            case, entry, [], result_count=1,
            declared_parts=["head", "leg", "calf"], declared_bands=True,
            reference_present=False)
        self.assertIn("compare the size of each declared part "
                      "against the figure's own frame", smooth)
        self.assertIn("settled against the mesh itself, "
                      "against the declared bands", smooth)


class Recreation(unittest.TestCase):
    """The recreation record and the recreation path (issue #945):
    enrolment records the enrolled run's full ask and its inputs'
    provenance; the record backfills from the enrolled run's ledger
    entry or not at all; plan names what the record cannot recreate;
    build reproduces a set's constructions byte-for-byte in a clean
    home."""

    def _store(self, tmp):
        return Harvest._store(self, tmp)

    def _enrol(self, tmp):
        ledger_file = self._store(tmp)
        home = Path(tmp) / "set-home"
        manifest = Path(tmp) / "manifest.yaml"
        entry = harvest.enrol_case(
            ledger_file, home, manifest, case_id="action:body@character/model",
            entry_id="good-body-test", kind="good", declare=[], claims=[],
            note="test enrolment")
        return ledger_file, home, manifest, entry

    def test_enrolment_records_the_recreation_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ledger, home, manifest, entry = self._enrol(tmp)
            rec = entry["recreation"]
            self.assertEqual(rec["ask"]["prompt"], "the enrolled prompt")
            self.assertEqual(rec["ask"]["seed"], 1)
            self.assertEqual(rec["ask"]["workflow"], "test")
            self.assertEqual(
                rec["mesh_source"],
                "smoke-artifacts/action--body-character-model/latest/body.glb")
            self.assertEqual([row["path"] for row in rec["inputs"]],
                             [ref["path"] for ref in entry["references"]])
            self.assertEqual(
                rec["inputs"][0]["store"],
                "smoke-artifacts/action--body-character-model/inputs/view_front.png")
            for row in rec["inputs"]:
                self.assertEqual(row["sha256"],
                                 setlib.sha256_of(home / row["path"]))
            doc = setlib.load_manifest(manifest)
            self.assertEqual(setlib.validate_manifest(doc), [])

    def test_record_recreation_backfills_an_enrolled_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger_file, home, manifest, entry = self._enrol(tmp)
            doc = setlib.load_manifest(manifest)
            standing = doc["entries"][0].pop("recreation")
            harvest._save_doc(manifest, doc)
            backfilled = harvest.record_recreation(
                ledger_file, home, manifest, entry_id="good-body-test")
            self.assertEqual(backfilled["recreation"], standing)
            doc = setlib.load_manifest(manifest)
            self.assertEqual([e["id"] for e in doc["entries"]],
                             ["good-body-test"])
            self.assertEqual(setlib.validate_manifest(doc), [])

    def test_record_recreation_names_a_moved_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger_file, home, manifest, _entry = self._enrol(tmp)
            from depthdriver.smoke import ledger as ledger_mod
            doc = ledger_mod.load(ledger_file)
            moved = dict(doc["cases"]["action:body@character/model"])
            moved["at"] = "2026-12-10T00:00:00-06:00"
            ledger_mod.record("action:body@character/model", moved, ledger_file)
            with self.assertRaises(SystemExit):
                harvest.record_recreation(
                    ledger_file, home, manifest, entry_id="good-body-test")

    def test_a_malformed_recreation_block_is_named(self):
        short_ask = _entry(recreation={
            "ask": {"prompt": "x"}, "mesh_source": None,
            "inputs": [{"path": "refs/good-figure.png",
                        "store": "smoke-artifacts/x/inputs/view.png",
                        "sha256": "0" * 64}]})
        problems = setlib.validate_manifest(_doc(short_ask))
        self.assertTrue(any("recreation.ask lacks seed" in p
                            for p in problems), problems)
        wrong_inputs = _entry(recreation={
            "ask": {"prompt": "x", "negative": None, "seed": 1,
                    "size": [512, 512], "workflow": "w", "settings": {},
                    "models": []},
            "mesh_source": None,
            "inputs": [{"path": "refs/other.png",
                        "store": "smoke-artifacts/x/inputs/view.png",
                        "sha256": "0" * 64}]})
        problems = setlib.validate_manifest(_doc(wrong_inputs))
        self.assertTrue(any("do not name the entry's reference pictures" in p
                            for p in problems), problems)
        built = _entry("defect-x", kind="defect", machine_verdict="fail",
                       expected={"verdict": "flagged", "claims": ["panel"]},
                       recreation={"ask": None, "inputs": [],
                                   "mesh_source": None})
        built["source"] = {"case": "workflow:figure", "recipe": "panel",
                           "base": "good-figure"}
        problems = setlib.validate_manifest(_doc(_entry(), built))
        self.assertTrue(any("a construction carries a recreation block" in p
                            for p in problems), problems)

    def test_plan_names_the_committed_sets_unrecorded_entries(self):
        doc = setlib.load_manifest(
            Path(setlib.__file__).resolve().parent / "manifest.yaml")
        rows = recreate.plan_rows(
            doc, {c.id for c in derived_cases()})
        rerun = [r for r in rows if r["mode"] == "rerun"]
        built = [r for r in rows if r["mode"] == "construct"]
        self.assertEqual(len(rerun), 8)
        self.assertEqual(len(built), 8)
        for row in rerun:
            self.assertFalse(row["ready"], row)
            self.assertTrue(any("no recreation record" in p
                                for p in row["problems"]), row)
        for row in built:
            self.assertTrue(row["ready"], row)

    def test_plan_reads_a_complete_set_ready(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ledger, _home, manifest, _entry = self._enrol(tmp)
            harvest.enrol_construction(
                _home, manifest, base_id="good-body-test",
                recipe="headless", entry_id="defect-headless-test",
                side="right", note="test construction")
            doc = setlib.load_manifest(manifest)
            rows = recreate.plan_rows(doc, {"action:body@character/model"})
            self.assertTrue(all(r["ready"] for r in rows), rows)

    def test_build_reproduces_a_construction_in_a_clean_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ledger, home, manifest, _entry = self._enrol(tmp)
            built = harvest.enrol_construction(
                home, manifest, base_id="good-body-test",
                recipe="headless", entry_id="defect-headless-test",
                side="right", note="test construction")
            doc = setlib.load_manifest(manifest)
            clean = Path(tmp) / "clean-home"
            problems, owed = recreate.build(doc, home, clean)
            self.assertEqual(problems, [])
            self.assertEqual(owed, ["good-body-test"])
            self.assertFalse((clean / "meshes/good-body-test.glb").exists())
            self.assertEqual(setlib.verify_entry(built, clean), [])
            self.assertEqual(
                setlib.sha256_of(clean / built["mesh"]), built["sha256"])

    def _variant(self, home, base_entry, *, factor=0.75, target=1.85,
                 entry_id="good-variant-head-185"):
        """Fabricate a corpus v2 variant entry the way the harvest did
        (#945): the base's head region scaled at a stated factor, the
        reference the base's own picture copied, the source in the
        variant form the harvest wrote."""
        import copy
        import shutil
        mesh_rel = f"meshes/{entry_id}.glb"
        construct.build("head_scaled", home / base_entry["mesh"],
                        home / mesh_rel, factor=factor)
        ref_rel = f"refs/{entry_id}.png"
        shutil.copyfile(home / base_entry["reference"], home / ref_rel)
        entry = copy.deepcopy(base_entry)
        entry["id"] = entry_id
        entry["mesh"] = mesh_rel
        entry["reference"] = ref_rel
        entry["sha256"] = setlib.sha256_of(home / mesh_rel)
        entry["source"] = {"case": base_entry["source"]["case"],
                           "constructed": "good-variant",
                           "base": base_entry["id"],
                           "target_side_head_ratio": target,
                           "construction_factor": factor}
        entry["enrolment"] = setlib.measure_glb(home / mesh_rel,
                                                home / ref_rel)
        entry.pop("recreation", None)
        if entry.get("references"):
            first = dict(entry["references"][0])
            first["path"] = ref_rel
            entry["references"] = [first]
        return entry

    def test_plan_reads_a_variant_entry_ready_by_derivation(self):
        base = _entry()
        variant = _entry("good-variant-head-185")
        variant["source"] = {"case": "workflow:figure",
                             "constructed": "good-variant",
                             "base": "good-figure",
                             "target_side_head_ratio": 1.85,
                             "construction_factor": 0.75}
        rows = recreate.plan_rows(_doc(base, variant), {"workflow:figure"})
        row = [r for r in rows if r["id"] == "good-variant-head-185"][0]
        self.assertEqual(row["mode"], "construct")
        self.assertTrue(row["ready"], row)

    def test_plan_names_a_variant_whose_derivation_is_incomplete(self):
        base = _entry()
        no_factor = _entry("good-variant-head-185")
        no_factor["source"] = {"case": "workflow:figure",
                               "constructed": "good-variant",
                               "base": "good-figure",
                               "target_side_head_ratio": 1.85}
        rows = recreate.plan_rows(_doc(base, no_factor), {"workflow:figure"})
        row = [r for r in rows if r["id"] == "good-variant-head-185"][0]
        self.assertFalse(row["ready"])
        self.assertTrue(any("construction factor" in p
                            for p in row["problems"]), row)
        no_base = _entry("good-variant-head-210")
        no_base["source"] = {"case": "workflow:figure",
                             "constructed": "good-variant",
                             "base": "not-in-the-set",
                             "target_side_head_ratio": 2.1,
                             "construction_factor": 0.87}
        rows = recreate.plan_rows(_doc(base, no_base), {"workflow:figure"})
        row = [r for r in rows if r["id"] == "good-variant-head-210"][0]
        self.assertFalse(row["ready"])
        self.assertTrue(any("not in the set" in p
                            for p in row["problems"]), row)

    def test_a_recreation_block_on_a_variant_is_named(self):
        variant = _entry("good-variant-head-185", recreation={
            "ask": None, "inputs": [], "mesh_source": None})
        variant["source"] = {"case": "workflow:figure",
                             "constructed": "good-variant",
                             "base": "good-figure",
                             "target_side_head_ratio": 1.85,
                             "construction_factor": 0.75}
        problems = setlib.validate_manifest(_doc(_entry(), variant))
        self.assertTrue(any("a construction carries a recreation block" in p
                            for p in problems), problems)

    def test_build_reproduces_a_variant_in_a_clean_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ledger, home, manifest, base = self._enrol(tmp)
            variant = self._variant(home, base)
            doc = setlib.load_manifest(manifest)
            doc["entries"].append(variant)
            clean = Path(tmp) / "clean-home"
            problems, owed = recreate.build(doc, home, clean)
            self.assertEqual(problems, [])
            self.assertEqual(owed, ["good-body-test"])
            self.assertEqual(setlib.verify_entry(variant, clean), [])
            self.assertEqual(
                setlib.sha256_of(clean / variant["mesh"]), variant["sha256"])


class RecreationForms(unittest.TestCase):
    """The recreation forms (issue #2829): a generation class proved
    byte-nondeterministic is judged on its measures inside stated
    bands, under a record the manifest states per workflow case;
    every other class stands under byte-identity. The verdict record
    names the form that judged it."""

    BANDS = {"verts": 0.05, "faces": 0.05, "pieces": 1,
             "largest_share": 0.02}
    RECORD = {"workflow:hi3d-int8": {
        "form": "measures-tolerance", "bands": BANDS,
        "earned_by": "a determinism read of the #945 shape"}}

    def _store(self, tmp):
        return Harvest._store(self, tmp)

    def _hi3d(self, **overrides):
        entry = _entry("good-hi3d-int8", **overrides)
        entry["source"] = {"case": "workflow:hi3d-int8",
                           "run_at": "2026-12-08T19:53:48-06:00",
                           "slot": "latest"}
        entry["enrolment"] = {"verts": 1000, "faces": 2000,
                              "pieces": 4, "largest_share": 0.85}
        return entry

    def test_an_in_band_rerun_passes_and_names_the_form(self):
        doc = _doc(self._hi3d(), recreation_forms=self.RECORD)
        verdict = setlib.recreation_verdict(
            doc, self._hi3d(), "f" * 64,
            {"verts": 1040, "faces": 2080, "pieces": 3,
             "largest_share": 0.86})
        self.assertEqual(verdict["form"], "measures-tolerance")
        self.assertTrue(verdict["passed"], verdict)
        self.assertFalse(verdict["sha_held"])
        self.assertEqual(verdict["sha256"], "f" * 64)
        for key in setlib.MEASURES:
            self.assertTrue(verdict["measures"][key]["within"],
                            verdict["measures"][key])

    def test_an_out_of_band_rerun_fails_and_names_the_measure(self):
        doc = _doc(self._hi3d(), recreation_forms=self.RECORD)
        heavy = setlib.recreation_verdict(
            doc, self._hi3d(), "f" * 64,
            {"verts": 1200, "faces": 2080, "pieces": 3,
             "largest_share": 0.86})
        self.assertFalse(heavy["passed"])
        self.assertTrue(any(p.startswith("verts reads")
                            for p in heavy["problems"]), heavy)
        shifted = setlib.recreation_verdict(
            doc, self._hi3d(), "f" * 64,
            {"verts": 1040, "faces": 2080, "pieces": 3,
             "largest_share": 0.90})
        self.assertFalse(shifted["passed"])
        self.assertTrue(any(p.startswith("largest_share reads")
                            for p in shifted["problems"]), shifted)
        scattered = setlib.recreation_verdict(
            doc, self._hi3d(), "f" * 64,
            {"verts": 1040, "faces": 2080, "pieces": 2,
             "largest_share": 0.86})
        self.assertFalse(scattered["passed"])
        self.assertTrue(any(p.startswith("pieces reads")
                            for p in scattered["problems"]), scattered)

    def test_an_unrecorded_class_stands_under_byte_identity(self):
        doc = _doc(self._hi3d())
        exact = {"verts": 1000, "faces": 2000, "pieces": 4,
                 "largest_share": 0.85}
        verdict = setlib.recreation_verdict(
            doc, self._hi3d(), "0" * 64, exact)
        self.assertEqual(verdict["form"], "byte-identity")
        self.assertTrue(verdict["passed"], verdict)
        self.assertTrue(verdict["sha_held"])
        moved = setlib.recreation_verdict(
            doc, self._hi3d(), "f" * 64, exact)
        self.assertFalse(moved["passed"])
        self.assertTrue(any("sha256 moved" in p
                            for p in moved["problems"]), moved)

    def test_the_record_shape_is_validated(self):
        def problems(record):
            return setlib.validate_manifest(
                _doc(self._hi3d(), recreation_forms=record))

        self.assertEqual(problems(self.RECORD), [])
        unknown = problems({"workflow:hi3d-int8": {"form": "close-enough"}})
        self.assertTrue(any("form is 'close-enough'" in p
                            for p in unknown), unknown)
        short = {"workflow:hi3d-int8": {
            "form": "measures-tolerance",
            "bands": {"verts": 0.05, "pieces": 1, "largest_share": 0.02},
            "earned_by": "a determinism read"}}
        self.assertTrue(any("bands state no faces band" in p
                            for p in problems(short)), problems(short))
        flat = {"workflow:hi3d-int8": {
            "form": "measures-tolerance",
            "bands": dict(self.BANDS, verts=0),
            "earned_by": "a determinism read"}}
        self.assertTrue(any("the verts band is 0" in p
                            for p in problems(flat)), problems(flat))
        fractional = {"workflow:hi3d-int8": {
            "form": "measures-tolerance",
            "bands": dict(self.BANDS, pieces=1.5),
            "earned_by": "a determinism read"}}
        self.assertTrue(any("the pieces band is 1.5" in p
                            for p in problems(fractional)),
                        problems(fractional))
        unearned = {"workflow:hi3d-int8": {
            "form": "measures-tolerance", "bands": self.BANDS}}
        self.assertTrue(any("names no determinism read" in p
                            for p in problems(unearned)),
                        problems(unearned))
        self.assertTrue(any("is not a mapping" in p
                            for p in problems(["workflow:hi3d-int8"])))

    def test_plan_states_each_case_entrys_form(self):
        recorded = self._hi3d()
        standing = _entry("good-figure")
        doc = _doc(recorded, standing, recreation_forms=self.RECORD)
        rows = {r["id"]: r for r in recreate.plan_rows(
            doc, {"workflow:hi3d-int8", "workflow:figure"})}
        self.assertEqual(rows["good-hi3d-int8"]["form"],
                         "measures-tolerance")
        self.assertEqual(rows["good-figure"]["form"], "byte-identity")

    def test_judge_reads_a_home_under_each_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            _ledger, home, _manifest, entry = Recreation._enrol(
                self, tmp)
            doc = setlib.load_manifest(_manifest)
            verdicts = recreate.judge(doc, home)
            self.assertEqual(len(verdicts), 1)
            self.assertEqual(verdicts[0]["form"], "byte-identity")
            self.assertTrue(verdicts[0]["passed"], verdicts)
            record = {"action:body@character/model": {
                "form": "measures-tolerance", "bands": self.BANDS,
                "earned_by": "a determinism read of the #945 shape"}}
            doc["recreation_forms"] = record
            enrolled = dict(doc["entries"][0]["enrolment"])
            doc["entries"][0]["enrolment"] = dict(
                enrolled, verts=int(enrolled["verts"] * 1.03))
            verdicts = recreate.judge(doc, home)
            self.assertEqual(verdicts[0]["form"], "measures-tolerance")
            self.assertTrue(verdicts[0]["passed"], verdicts)
            doc["entries"][0]["enrolment"] = dict(
                enrolled, verts=enrolled["verts"] * 2)
            verdicts = recreate.judge(doc, home)
            self.assertFalse(verdicts[0]["passed"])
            self.assertTrue(any(p.startswith("verts reads")
                                for p in verdicts[0]["problems"]),
                            verdicts)


if __name__ == "__main__":
    unittest.main()
