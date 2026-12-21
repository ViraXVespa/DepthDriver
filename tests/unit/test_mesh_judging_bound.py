"""The mesh judging bound (#2092): the corroboration context is built
once per entry, its expensive measurements are computed once per
context, and the geometry is bounded at multi-million faces.

Three pins, matching the issue's three legs:

  * identity — the slice-1 figure's full measurement battery (context
    profiles, every claim class settled with gates, the structural
    source, the gates verdict, the piece labels, both judge states)
    equals the values captured from the tree before the fix, held in
    tests/fixtures/mesh-judging-2092-before.json. The fix changes how
    often and how fast the numbers are computed, never the numbers.
    The capture was refreshed once, for the corroboration settler
    batch (#2140, #2142-#2145): the diff was audited record by record
    and every moved value is one of that batch's stated changes
    (the duplicated-part count read and the view statement) — no
    outcome moved, and the profiles, the structural source, the gates
    verdict, the piece labels and the pass state are byte-identical.
    Refreshed a second time, for the proportion settle fix (#2176):
    the audit found exactly one of the fourteen settled records
    moved — the head proportion claim, whose refutation now rests
    on the cited view's own measure, so its reason names the front
    view and its measurements record the views consulted. Its
    outcome and direction are unchanged, and every other pin in
    this battery — profiles, structural source, gates verdict,
    piece labels, both judged states — is byte-identical.
    Refreshed again for #2321 (the panel verdict riding the context,
    the judging progress record, the claim count in the judged
    record): the diff was audited the same way, and the only moved
    values are the two judged records gaining their claim_count
    (14 on the fail reading, 0 on the pass) — every settled claim,
    profile and state is byte-identical.
    Refreshed a fourth time, for the mesh protocol batch (#2526:
    grounded absence, per-view observation, the detachment pass):
    the diff was audited record by record, and the only moved
    values are that batch's stated changes — both judged records
    gain the voided list and the detachment verdict slot (None on
    these recorded readings, which judge without the live pass),
    and the fail record's suspicions lose exactly the three
    ungrounded missing_part claims to voided, each standing there
    with its measurements and settled fields preserved, its outcome
    restated ungrounded, its original settlement kept under
    settled_outcome, and its reason restated as the grounding
    failure. The eleven surviving settled claims are byte-identical,
    and every other pin in this battery — profiles, settled claims,
    structural source, gates verdict, piece labels, both judged
    states, the claim counts — is unchanged.
    Refreshed a fifth time, for the detachment re-homing (#2599):
    the diff was audited the same way, and the only moved values
    are that batch's stated change — both judged records gain the
    detachment_check record (the determination over this battery's
    figure: refuted, its count standing at the declaration the
    enrolment read resolves, the view components beside it). No
    suspicion, state, claim count or voided record moved: the
    battery's figure stands at its declaration, so the
    determination adds its record and nothing else.
    Refreshed again, for the panel determination (#2666): the
    diff was audited the same way, and the only moved values are
    that build's stated change — both judged records gain the
    panel_check record (the determination over this battery's
    figure: refuted, its front projection a figure, not a
    panel). No suspicion, state, claim count or voided record
    moved: the battery's figure carries no panel, so the
    determination adds its record and nothing else.
  * reuse — the meshset harness builds an entry's context once for
    all its rows, and a context build that fails still reports
    not_run per row in the same words.
  * bound — an oversized synthetic mesh (past the raster's face
    limit) judges to completion inside the stated bound, the welded
    raster keeps the true silhouette at grid resolution, and the
    piece labeller stays exact under adversarial vertex orders.
"""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

from depthdriver.drivers import proportion
from depthdriver.mesh import corroborate as cor
from depthdriver.mesh import glb
from tests.unit.test_mesh_corroborate import DECLARED, figure, fragmented
from tests.unit.test_meshset import _entry, _fail_review, _front_reference, _pass_review
from tools.meshset import run, setlib

BEFORE = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "mesh-judging-2092-before.json")
    .read_text(encoding="utf-8"))

SENTENCES = [
    "The left arm appears to be a separate, detached piece.",
    "The body is fragmented and falling apart.",
    "The right arm is missing in the front view.",
    "The head is missing.",
    "There are two heads.",
    "The head is oversized and too wide.",
    "The mesh appears collapsed and paper-thin in the side views.",
    "The results are flat, 2D silhouettes, not solid 3D meshes.",
    "The model is missing a head and facial features in all views.",
    "The arms are not symmetrically attached.",
    "A backing panel sits behind the figure as a plaque.",
    "The left leg is detached.",
    "The back view shows both arms extended.",
]

# The stated bound for one oversized entry's full judging (context +
# a 200-claim corroboration + the structural source). Measured on the
# #2092 diagnosis bench at the good-hi3d-int8 enrolment counts
# (2,036,154 verts / 4,068,280 faces, a 73 MB GLB): about 41 seconds
# end to end. The bound is stated for a loaded CI machine, not the
# bench; what it refuses is the old shape's hours.
OVERSIZED_BOUND_SECONDS = 600


def _sphere(lat: int, lon: int):
    """A lat/long sphere: (lat+1)*lon verts, lat*lon*2 faces."""
    rows = []
    for i in range(lat + 1):
        th = np.pi * i / lat
        rows.append(np.stack([
            np.sin(th) * np.cos(2 * np.pi * np.arange(lon) / lon),
            np.full(lon, np.cos(th)),
            np.sin(th) * np.sin(2 * np.pi * np.arange(lon) / lon)], axis=1))
    pts = np.vstack(rows).astype(np.float32)
    idx = np.arange(len(pts)).reshape(lat + 1, lon)
    a, c = idx[:-1], idx[1:]
    b, d = np.roll(a, -1, axis=1), np.roll(c, -1, axis=1)
    faces = np.concatenate([
        np.stack([a, c, b], -1).reshape(-1, 3),
        np.stack([b, c, d], -1).reshape(-1, 3)]).astype(np.int64)
    return pts, faces


class BeforeIdentity(unittest.TestCase):
    """The small-mesh battery, byte for byte against the pre-fix tree."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        d = Path(cls.dir.name)
        pts, faces = figure()
        cls.whole = glb.write_glb(d / "whole.glb", pts, faces)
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
        cls.gates = proportion.gates_for(
            {"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]})
        cls.ctx = cor.load_context(cls.whole, cls.reference)
        cls.pts, cls.faces = pts, faces
        fp, ff = fragmented(pts, faces)
        cls.frag = glb.write_glb(d / "frag.glb", fp, ff)
        cls.frag_pts, cls.frag_faces = fp, ff
        home = d / "home"
        (home / "meshes").mkdir(parents=True)
        (home / "refs").mkdir(parents=True)
        (home / "meshes" / "good-figure.glb").write_bytes(Path(cls.whole).read_bytes())
        (home / "refs" / "good-figure.png").write_bytes(Path(cls.reference).read_bytes())
        cls.home = home

    def test_settled_claims_are_unchanged(self):
        settled = cor.corroborate(" ".join(SENTENCES), self.ctx,
                                  declared_parts=DECLARED, gates=self.gates)
        self.assertEqual(settled, BEFORE["settled"])

    def test_structural_source_is_unchanged(self):
        self.assertEqual(
            cor.structural_suspicions(self.ctx, declared_parts=DECLARED),
            BEFORE["structural"])

    def test_gates_verdict_is_unchanged(self):
        self.assertEqual(proportion.check_glb(self.whole, self.gates),
                         BEFORE["check_glb"])

    def test_piece_labels_are_unchanged(self):
        for name, pts, faces in (("whole", self.pts, self.faces),
                                 ("frag", self.frag_pts, self.frag_faces)):
            labels = glb.pieces(faces, len(pts))
            self.assertEqual([int(v) for v in labels], BEFORE[f"pieces_{name}"]["labels"])
            self.assertEqual(glb.largest_share(faces, len(pts)),
                             tuple(BEFORE[f"pieces_{name}"]["share"]))

    def test_judged_states_are_unchanged(self):
        entry = _entry()
        fail = _fail_review(" ".join(SENTENCES))
        self.assertEqual(run.judge_reading(entry, fail, self.home), BEFORE["judged_fail"])
        self.assertEqual(run.judge_reading(entry, _pass_review(), self.home),
                         BEFORE["judged_pass"])


class ContextReuse(unittest.TestCase):
    """One context build per entry, however many rows the entry has."""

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

    def _recorded(self, rows: int) -> Path:
        path = Path(self.dir.name) / "recorded.jsonl"
        lines = []
        for i in range(rows):
            lines.append(json.dumps({
                "entry": "good-figure", "model": "m", "rep": "old",
                "reading": i + 1, "outcome": "fail",
                "explanation": "The left arm appears to be a separate, detached piece."}))
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def _main(self, recorded: Path):
        import io
        from contextlib import redirect_stdout

        out_path = Path(self.dir.name) / "out.json"
        with mock.patch.object(setlib, "load_manifest",
                               return_value={"entries": [self.entry]}), \
             mock.patch.object(setlib, "verify_manifest", return_value=[]):
            with redirect_stdout(io.StringIO()):
                code = run.main(["--home", str(self.home),
                                 "--manifest", str(Path(self.dir.name) / "m.yaml"),
                                 "--recorded", str(recorded),
                                 "--out", str(out_path)])
        return code, json.loads(out_path.read_text(encoding="utf-8"))

    def test_three_rows_build_the_context_once(self):
        with mock.patch.object(cor, "load_context", wraps=cor.load_context) as spy:
            code, report = self._main(self._recorded(3))
        self.assertEqual(code, 0)
        self.assertEqual(spy.call_count, 1)
        fresh = run.judge_reading(self.entry,
                                  _fail_review("The left arm appears to be a "
                                               "separate, detached piece."),
                                  self.home)
        for row in report["readings"]:
            self.assertEqual(row["judged"], fresh)

    def test_a_shared_context_judges_identically_to_a_fresh_one(self):
        ctx = run._entry_context(self.entry, self.home)
        review = _fail_review(" ".join(SENTENCES))
        self.assertEqual(run.judge_reading(self.entry, review, self.home, ctx=ctx),
                         run.judge_reading(self.entry, review, self.home))

    def test_a_failed_build_reports_not_run_per_row(self):
        broken = _entry("broken-figure")
        with mock.patch.object(cor, "load_context",
                               side_effect=ValueError("no such mesh")) as stub:
            with mock.patch.object(setlib, "load_manifest",
                                   return_value={"entries": [broken]}), \
                 mock.patch.object(setlib, "verify_manifest", return_value=[]):
                import io
                from contextlib import redirect_stdout

                recorded = Path(self.dir.name) / "broken.jsonl"
                recorded.write_text(
                    "\n".join(json.dumps({
                        "entry": "broken-figure", "model": "m", "rep": "old",
                        "reading": i + 1, "outcome": "pass", "explanation": ""})
                        for i in range(3)) + "\n", encoding="utf-8")
                out_path = Path(self.dir.name) / "broken-out.json"
                with redirect_stdout(io.StringIO()):
                    code = run.main(["--home", str(self.home),
                                     "--manifest", str(Path(self.dir.name) / "m.yaml"),
                                     "--recorded", str(recorded),
                                     "--out", str(out_path)])
        self.assertEqual(code, 0)
        self.assertEqual(stub.call_count, 1)
        report = json.loads(out_path.read_text(encoding="utf-8"))
        for row in report["readings"]:
            self.assertEqual(row["judged"]["state"], "not_run")
            self.assertIn("corroboration could not run (ValueError: no such mesh)",
                          row["judged"]["problems"][0])


class OversizedBound(unittest.TestCase):
    """The geometry bound, on a mesh past the raster's face limit."""

    def test_the_weld_keeps_the_silhouette(self):
        pts, faces = _sphere(150, 300)  # 90k faces: the true raster is cheap
        points = [tuple(p) for p in pts.tolist()]
        face_list = [tuple(f) for f in faces.tolist()]
        true_mask = proportion._raster(points, face_list, 0, 180)
        with mock.patch.object(proportion, "_RASTER_FACE_LIMIT", 10_000):
            welded_mask = proportion._raster(points, face_list, 0, 180)
        filled = sum(true_mask)
        self.assertGreater(filled, 0)
        self.assertAlmostEqual(sum(welded_mask) / filled, 1.0, delta=0.03)
        differ = sum(1 for a, b in zip(true_mask, welded_mask) if a != b)
        self.assertLessEqual(differ / filled, 0.06)

    def test_an_oversized_mesh_judges_inside_the_bound(self):
        d = Path(tempfile.mkdtemp())
        pts, faces = _sphere(424, 849)  # ~720k faces, past the limit
        self.assertGreater(len(faces), proportion._RASTER_FACE_LIMIT)
        path = glb.write_glb(d / "big.glb", pts, faces)
        started = time.monotonic()
        ctx = cor.load_context(path)
        claims = " ".join(
            ["The head is oversized and too wide."] * 70
            + ["The left arm appears to be a separate, detached piece."] * 70
            + ["The mesh appears collapsed and paper-thin in the side views."] * 60)
        settled = cor.corroborate(
            claims, ctx, declared_parts=DECLARED,
            gates=proportion.gates_for(
                {"measures": [{"id": "head", "view": "front", "min": 0.2, "max": 0.6}]}))
        cor.structural_suspicions(ctx, declared_parts=DECLARED)
        elapsed = time.monotonic() - started
        self.assertEqual(len(settled), 200)
        self.assertLess(elapsed, OVERSIZED_BOUND_SECONDS,
                        f"oversized judging took {elapsed:.0f}s")

    def test_pieces_stay_exact_under_adversarial_vertex_order(self):
        rng = np.random.default_rng(7)
        n = 60_000
        chain = np.array([[i, i + 1, i + 2] for i in range(n - 2)], dtype=np.int64)
        permuted = rng.permutation(n)[chain]
        labels = glb.pieces(permuted, n)
        used = np.unique(permuted)
        self.assertTrue((labels[used] == 0).all())
        two = np.vstack([chain, chain + n])
        permuted_two = rng.permutation(2 * n)[two]
        share, count = glb.largest_share(permuted_two, 2 * n)
        self.assertEqual(count, 2)
        self.assertAlmostEqual(share, 0.5, places=6)


if __name__ == "__main__":
    unittest.main()
