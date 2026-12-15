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
from tests.unit.test_mesh_corroborate import figure
from tools.meshset import construct, run, setlib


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

    def test_a_construction_round_trips_through_the_glb_writer(self):
        d = Path(self.dir.name)
        out = construct.build("headless", self.base, d / "roundtrip.glb")
        points, faces = glb.load(out)
        base_points, base_faces = glb.load(self.base)
        self.assertLess(len(faces), len(base_faces))
        self.assertGreater(len(points), 0)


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

    def test_the_bar_requires_a_defect_caught_in_two_of_three(self):
        caught = {"state": "flagged", "suspicions": [
            {"outcome": cor.CORROBORATED, "class": "missing_part", "source": "structural"}],
            "flag_written": True}
        missed = {"state": "clean", "suspicions": [], "flag_written": False}
        rows = [self._row(self.defect, _pass_review(), caught),
                self._row(self.defect, _pass_review(), caught),
                self._row(self.defect, _pass_review(), missed)]
        self.assertTrue(run.score_configuration(rows, [self.defect])["bar_passed"])
        rows[1] = self._row(self.defect, _pass_review(), missed)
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
        rows = [self._row(entry, _fail_review("The part is detached."), only_detachment)
                for _ in range(3)]
        score = run.score_configuration(rows, [entry])
        self.assertFalse(score["bar_passed"])
        self.assertEqual(score["classes"]["detachment"][0]["caught"], 3)
        self.assertEqual(score["classes"]["duplicated_part"][0]["caught"], 0)
        self.assertTrue(any("class duplicated_part" in line and "unflagged" in line
                            for line in score["bar_failures"]))
        self.assertFalse(any("class detachment" in line for line in score["bar_failures"]))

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


class GuardTool(unittest.TestCase):
    """The check_pr guard (issue #944): the committed manifest is
    judged by the set's own validation, in the gate."""

    def test_the_committed_manifest_holds(self):
        from tools import meshset_check
        self.assertEqual(meshset_check.main([]), 0)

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
                              ledger_file=None, model=None):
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
                                      lambda case, entry_dict, references, result_count=0: "p"):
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
                              ledger_file=None, model=None):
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
                                  result_count=0: "sprite prompt"):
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


if __name__ == "__main__":
    unittest.main()
